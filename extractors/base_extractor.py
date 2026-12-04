"""Shared extractor interface and orchestration primitives."""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from models.job_posting import JobPosting
from storage.base import BaseStorage
from storage.current_version import mark_current_version
from utils.checkpoint import Checkpoint, CheckpointManager
from utils.config import Config, SourceDefinition
from utils.hashing import stable_json_hash
from utils.logger import logger
from utils.volatile import same_version, version_hash


class BudgetStopped(RuntimeError):
    """Raised before a request when the extractor's ``request_stop`` hook says to stop.

    The collection runner sets that hook only for watchlist-only targets; it records the
    interrupted search or fetch as skipped (never sent to completion), not as a failure.
    """

    def __init__(self, reason: str) -> None:
        """Keep the stop reason the runner records on the skipped search or fetch."""
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class SearchRequest:
    """Source-agnostic search request accepted by extractor implementations."""

    query: str
    location: str | None = None
    filters: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class ExtractionResult:
    """Summary produced by a shared extraction run."""

    source_name: str
    request: SearchRequest
    references_found: int
    postings: list[JobPosting]
    raw_records_saved: int = 0
    successful_references: list[str] = field(default_factory=list)
    failed_references: dict[str, str] = field(default_factory=dict)
    # References not fetched (the source kept answering HTTP 429, or the caller's stop rule
    # said to stop); reason by reference.
    skipped_references: dict[str, str] = field(default_factory=dict)

    @property
    def succeeded(self) -> int:
        """Return the number of references fetched and parsed successfully."""
        return len(self.postings)

    @property
    def failed(self) -> int:
        """Return the number of references that failed during extraction."""
        return len(self.failed_references)

    @property
    def skipped(self) -> int:
        """Return the number of references not fetched because the source kept rate limiting."""
        return len(self.skipped_references)


class BaseExtractor(ABC):
    """Contract and shared workflow for every source-specific extractor.

    Concrete extractors provide source-specific search, fetch, and parse behavior.
    This class centralizes raw preservation, configuration, checkpoints, and logging.
    """

    def __init__(
        self,
        source_name: str,
        *,
        config: Config | None = None,
        bronze_storage: BaseStorage | None = None,
        checkpoint_manager: CheckpointManager | None = None,
    ) -> None:
        """Initialize an extractor for one configured source."""
        self.source_name = source_name
        self.config = config or Config()
        self.bronze_storage = bronze_storage
        self.checkpoint_manager = checkpoint_manager
        # Set by the registry for a watchlist-only target: logs then name the target only by
        # this label and leave out references, board identifiers and error text (the CI
        # console log is public). None logs everything, as for public targets.
        self.log_label: str | None = None
        # Requests in a row that needed at least one HTTP 429 retry (``PublicATSExtractor``
        # counts them; a source that never retries keeps 0). The collection runner stops a
        # watchlist-only target once this reaches its configured limit.
        self.throttled_streak = 0
        # Asked before every HTTP attempt (including before waiting for a retry) by
        # extractors with a shared retry loop; once it returns a reason the request raises
        # ``BudgetStopped``. The runner sets it only for watchlist-only targets, so a long
        # paginated search or a slow retry cannot overrun the watchlist budget.
        self.request_stop: Callable[[], str | None] | None = None

    def set_request_rate(self, requests_per_minute: int) -> None:
        """Space requests ``60 / requests_per_minute`` seconds apart instead of the source rate."""
        if requests_per_minute < 1:
            raise ValueError("requests_per_minute must be at least 1")
        self._minimum_request_interval = 60.0 / requests_per_minute

    def check_request_stop(self) -> None:
        """Raise ``BudgetStopped`` when the ``request_stop`` hook returns a reason."""
        if self.request_stop is None:
            return
        reason = self.request_stop()
        if reason is not None:
            raise BudgetStopped(reason)

    @property
    def redact_logs(self) -> bool:
        """Return whether this extractor's logs must not identify its board."""
        return self.log_label is not None

    def log_error(self, error: BaseException) -> object:
        """Return the error to log: just its type and HTTP status when logs are redacted."""
        if not self.redact_logs:
            return error
        status = http_status(error)
        return type(error).__name__ + (f" (HTTP {status})" if status is not None else "")

    def log_reference(self, reference: str, position: int) -> str:
        """Return the reference to log: its position in the batch when logs are redacted."""
        return f"#{position}" if self.redact_logs else reference

    @property
    def log_source(self) -> str:
        """Return the source to log, with the target label when logs are redacted."""
        return f"{self.source_name} {self.log_label}" if self.log_label else self.source_name

    @property
    def source_definition(self) -> SourceDefinition | None:
        """Return this extractor's configured source definition, if present."""
        return self.config.sources.sources.get(self.source_name)

    @property
    def volatile_fields(self) -> list[str]:
        """Payload fields left out of the Bronze version hash (``sources.yaml``)."""
        definition = self.source_definition
        return list(definition.volatile_fields) if definition is not None else []

    def version_hash(self, raw_job: dict[str, Any]) -> str:
        """Hash a raw payload for Bronze versioning, ignoring this source's volatile fields."""
        return version_hash(raw_job, self.volatile_fields)

    def is_same_version(self, stored: object, raw_job: dict[str, Any]) -> bool:
        """Return whether a stored Bronze payload is the same version as ``raw_job``."""
        return same_version(stored, raw_job, self.volatile_fields)

    def legacy_version_key(self, key: str, raw_job: dict[str, Any]) -> str | None:
        """Return the key of a file saved under the old full-payload hash holding this version.

        Before volatile fields were left out of the hash, a version's file name was the hash
        of the whole payload. Such a file (its name is not its own version hash) still
        counts as this version, so the first run after the change does not store every
        posting again. A file in the folder that is not valid JSON is skipped.
        """
        if self.bronze_storage is None:
            return None
        folder = self.bronze_storage.path_for(key, ".json").parent
        if not folder.is_dir():
            return None
        parent_key = key.rsplit("/", 1)[0]
        # Cheap first check: an unchanged posting's legacy file is named after the hash of
        # this very payload, so it is found without reading the folder.
        full_hash = stable_json_hash(raw_job)
        if full_hash != key.rsplit("/", 1)[-1] and (folder / f"{full_hash}.json").is_file():
            return f"{parent_key}/{full_hash}"
        # Otherwise (only volatile fields moved since the legacy save) re-hash each file.
        # The scan costs reads only, never writes, and shrinks as legacy postings close.
        for path in sorted(folder.glob("*.json")):
            try:
                stored = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                continue
            if (
                isinstance(stored, dict)
                and path.stem != self.version_hash(stored)
                and self.is_same_version(stored, raw_job)
            ):
                return f"{parent_key}/{path.stem}"
        return None

    def save_raw_version(
        self, raw_job: dict[str, Any], collision_error: type[Exception]
    ) -> Path | None:
        """Store ``raw_job`` as a new Bronze version unless that version is already stored.

        Either way the posting folder's current-version pointer
        (``storage.current_version``) ends up naming the version just fetched; it is
        written only when it changes, so an unchanged rerun writes no file at all.
        Returns the new version's path, or ``None`` when no new version was stored.
        """
        if self.bronze_storage is None:
            raise RuntimeError("bronze_storage is required to preserve raw extractor payloads")
        key = self.raw_storage_key(raw_job)
        saved: Path | None = None
        if self.bronze_storage.exists(key):
            if not self.is_same_version(self.bronze_storage.load(key), raw_job):
                raise collision_error(f"Bronze hash collision for {key}")
        else:
            legacy = self.legacy_version_key(key, raw_job)
            if legacy is not None:
                key = legacy
            else:
                saved = self.bronze_storage.save(key, raw_job)
        # A crash between the save and the pointer write self-heals: the next fetch finds
        # the version already stored and writes the pointer then.
        mark_current_version(self.bronze_storage, key)
        return saved

    @property
    def checkpoint_name(self) -> str:
        """Return the stable checkpoint name for this source."""
        return f"{self.source_name}-extractor"

    def extract(
        self,
        query: str,
        location: str | None = None,
        *,
        limit: int | None = None,
        preserve_raw: bool = True,
        **filters: object,
    ) -> ExtractionResult:
        """Run a complete source-agnostic extraction cycle.

        The workflow searches for source references, fetches each raw payload,
        optionally saves the raw record to bronze storage, parses canonical
        postings, and periodically checkpoints progress.
        """
        request = SearchRequest(query=query, location=location, filters=dict(filters))
        references = self.search_jobs(request.query, request.location, **request.filters)
        if limit is not None:
            references = references[:limit]

        return self.extract_references(
            request,
            references,
            preserve_raw=preserve_raw,
        )

    def extract_references(
        self,
        request: SearchRequest,
        references: list[str],
        *,
        preserve_raw: bool = True,
        stop: Callable[[], str | None] | None = None,
    ) -> ExtractionResult:
        """Fetch and parse a prepared set of source references.

        Multi-query collection can union and deduplicate search results before
        invoking the same preservation, parsing, failure, and checkpoint logic.
        ``stop`` is asked before each fetch; once it returns a reason, that reference and
        every remaining one are skipped with that reason and no more fetches are sent.
        """
        postings: list[JobPosting] = []
        successful_references: list[str] = []
        failed_references: dict[str, str] = {}
        skipped_references: dict[str, str] = {}
        raw_records_saved = 0
        checkpoint_interval = self.config.settings.scraping.checkpoint_interval
        rate_limit = self.config.settings.scraping.rate_limited_fetch_limit
        rate_limited_streak = 0
        rate_limited: str | None = None
        stopped: str | None = None

        logger.info(
            "Starting extraction for {source}: {count} references",
            source=self.log_source,
            count=len(references),
        )

        for position, reference in enumerate(references, start=1):
            if stopped is None and stop is not None:
                stopped = stop()
            if stopped is not None:
                skipped_references[reference] = f"Skipped: {stopped}"
                continue
            if rate_limited_streak >= rate_limit:
                # Each 429 already waited out the retry backoff (about a minute); past the
                # limit, more fetches only collect 429s and stretch the run toward its timeout.
                skipped_references[reference] = (
                    f"Skipped: source rate limited {rate_limited_streak} fetches in a row "
                    f"({rate_limited})"
                )
                continue
            try:
                raw_job = self.fetch_job(reference)
                rate_limited_streak = 0
                if preserve_raw:
                    if self.save_raw(raw_job) is not None:
                        raw_records_saved += 1
                posting = self.parse_job(raw_job)
                postings.append(posting)
                successful_references.append(reference)
            except BudgetStopped as exc:
                # The request-level hook cut this fetch (before an attempt or a retry wait):
                # it and every remaining reference are skipped, not failed.
                stopped = exc.reason
                skipped_references[reference] = f"Skipped: {stopped}"
            except Exception as exc:
                failed_references[reference] = str(exc)
                if is_rate_limited(exc):
                    rate_limited_streak += 1
                    rate_limited = str(exc).splitlines()[0]
                else:
                    rate_limited_streak = 0
                logger.error(
                    "Extractor {source} failed for reference {reference}: {error}",
                    source=self.log_source,
                    reference=self.log_reference(reference, position),
                    error=self.log_error(exc),
                )

            if position % checkpoint_interval == 0:
                self.save_checkpoint(
                    position=position,
                    state={"query": request.query, "location": request.location},
                )

        self.save_checkpoint(
            position=len(references),
            state={
                "query": request.query,
                "location": request.location,
                "references_found": len(references),
                "succeeded": len(postings),
                "failed": len(failed_references),
                "skipped": len(skipped_references),
            },
        )

        if stopped is not None:
            logger.warning(
                "Skipped {count} {source} references: {reason}",
                count=len(skipped_references),
                source=self.log_source,
                reason=stopped,
            )
        elif skipped_references:
            logger.warning(
                "Skipped {count} {source} references after {streak} rate-limited fetches in a row",
                count=len(skipped_references),
                source=self.log_source,
                streak=rate_limit,
            )

        return ExtractionResult(
            source_name=self.source_name,
            request=request,
            references_found=len(references),
            postings=postings,
            raw_records_saved=raw_records_saved,
            successful_references=successful_references,
            failed_references=failed_references,
            skipped_references=skipped_references,
        )

    def load_checkpoint(self) -> Checkpoint | None:
        """Load this extractor's last checkpoint when configured."""
        if self.checkpoint_manager is None:
            return None
        return self.checkpoint_manager.load(self.checkpoint_name)

    def save_checkpoint(self, position: str | int | None, state: dict[str, Any]) -> Path | None:
        """Persist extractor progress when checkpointing is configured."""
        if self.checkpoint_manager is None:
            return None
        return self.checkpoint_manager.save(
            Checkpoint(name=self.checkpoint_name, position=position, state=state)
        )

    def raw_storage_key(self, raw_job: dict[str, Any]) -> str:
        """Return a stable Bronze storage key for a raw source payload."""
        external_id = self._raw_external_id(raw_job)
        identity = external_id or stable_json_hash(raw_job)
        return f"{self.source_name}/{identity}"

    def save_raw(self, raw_job: dict[str, Any]) -> Path | None:
        """Persist a raw payload through the shared Bronze storage interface."""
        if self.bronze_storage is None:
            raise RuntimeError("bronze_storage is required to preserve raw extractor payloads")
        return self.bronze_storage.save(self.raw_storage_key(raw_job), raw_job)

    @abstractmethod
    def search_jobs(self, query: str, location: str | None = None, **filters: object) -> list[str]:
        """Search a source and return source-specific job references."""
        raise NotImplementedError

    @abstractmethod
    def fetch_job(self, job_reference: str) -> dict[str, Any]:
        """Fetch a raw job payload from a source-specific reference."""
        raise NotImplementedError

    @abstractmethod
    def parse_job(self, raw_job: dict[str, Any]) -> JobPosting:
        """Parse a raw source payload into the canonical posting model."""
        raise NotImplementedError

    @staticmethod
    def _raw_external_id(raw_job: dict[str, Any]) -> str | None:
        for key in ("id", "job_id", "external_id", "absolute_url", "url"):
            value = raw_job.get(key)
            if value:
                return str(value)
        return None


def is_rate_limited(error: Exception) -> bool:
    """Return whether a request failed with HTTP 429 after the shared retries."""
    return isinstance(error, httpx.HTTPStatusError) and error.response.status_code == 429


def http_status(error: BaseException) -> int | None:
    """Return the HTTP status of the first ``httpx.HTTPStatusError`` in an exception chain.

    Walks ``__cause__`` then ``__context__``, so an adapter that wraps the HTTP error in its
    own exception still reports the status. Returns None when no response status is found.
    """
    seen: set[int] = set()
    current: BaseException | None = error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, httpx.HTTPStatusError):
            return current.response.status_code
        current = current.__cause__ or current.__context__
    return None


def is_not_found(error: BaseException) -> bool:
    """Return whether a request failed because the board or page answered HTTP 404."""
    return http_status(error) == 404
