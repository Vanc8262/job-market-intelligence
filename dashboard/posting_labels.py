"""Posting label service behind the dashboard's label API (Part E).

The service owns everything the browser must not decide: which postings may be labeled,
which one is next, what the stored record says about the posting and how it was drawn.
The browser sends a job id, its answers to the four questions and an optional note; the
record is built from the server's own item, and a sampled label is accepted only for a
current queue head, checked under the log's lock so two requests cannot both take a head.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import UTC, datetime
from http import HTTPStatus
from pathlib import Path
from threading import RLock

from pydantic import ValidationError

from labeling.posting_scorecard import posting_scorecard
from labeling.postings import (
    PostingAnswers,
    PostingItem,
    PostingLabel,
    posting_items,
    posting_label_store,
    validate_answers,
)
from labeling.queue import build_queue, is_queue_head, public_queue
from labeling.store import LabelAction, LabelSource, LabelStore, active
from models.job_posting import JobPosting
from utils.config import Config

PROJECT_ROOT = Path(__file__).resolve().parents[1]
NO_SENIORITY = "none"
SilverStamp = tuple[tuple[str, int, int], ...]


class LabelRequestError(Exception):
    """A request the label API refuses, with the HTTP status to answer it with."""

    def __init__(self, status: HTTPStatus, message: str) -> None:
        """Keep the status and the message shown to the owner."""
        super().__init__(message)
        self.status = status
        self.message = message


def describe_item(item: PostingItem) -> dict[str, object]:
    """Return every item field as JSON-safe values (tuples become lists)."""
    return {
        name: list(value) if isinstance(value, tuple) else value
        for name, value in asdict(item).items()
    }


class PostingLabelService:
    """Serve the posting label queue and scorecard, and append labels and withdrawals."""

    def __init__(
        self,
        config: Config,
        *,
        silver_dir: Path | None = None,
        store: LabelStore[PostingLabel] | None = None,
    ) -> None:
        """Bind to Silver and the label log (defaulting to the configured paths)."""
        self.config = config
        self.silver_dir = silver_dir or Path(config.settings.paths.silver_dir)
        self.store = store or posting_label_store(config)
        self._cache_lock = RLock()
        self._stamp: SilverStamp | None = None
        self._items: list[PostingItem] = []
        self._invalid = 0

    def items(self) -> tuple[list[PostingItem], int]:
        """Return the label population and the count of unreadable Silver files.

        Cached until the set of Silver files, their sizes or modification times change.
        """
        with self._cache_lock:
            stamp = self._silver_stamp()
            if stamp != self._stamp:
                postings: list[JobPosting] = []
                invalid = 0
                for name, _mtime, _size in stamp:
                    try:
                        payload = json.loads(Path(name).read_text(encoding="utf-8"))
                        postings.append(JobPosting.model_validate(payload))
                    except (OSError, ValueError):
                        invalid += 1
                self._items = posting_items(postings, self.config)
                self._invalid = invalid
                self._stamp = stamp
            return list(self._items), self._invalid

    def _silver_stamp(self) -> SilverStamp:
        if not self.silver_dir.exists():
            return ()
        stamp: list[tuple[str, int, int]] = []
        for path in sorted(self.silver_dir.rglob("*.json")):
            try:
                info = path.stat()
            except OSError:
                continue
            stamp.append((str(path), info.st_mtime_ns, info.st_size))
        return tuple(stamp)

    def queue(self, items: list[PostingItem], labels: list[PostingLabel]) -> dict[str, object]:
        """Return the stratified queue for these items and labels (with its head set)."""
        rules = self.config.labels.queue
        return build_queue(
            items,
            labels,
            seed=rules.seed,
            target_per_group=rules.target_per_group,
            group_fields=("family", "source"),
            describe=describe_item,
        )

    def _display_path(self) -> str:
        try:
            return self.store.path.relative_to(PROJECT_ROOT).as_posix()
        except ValueError:
            return self.store.path.name

    def _log_lines(self) -> int:
        if not self.store.path.exists():
            return 0
        text = self.store.path.read_text(encoding="utf-8")
        return sum(1 for line in text.splitlines() if line.strip())

    def payload(self) -> dict[str, object]:
        """Return the queue, scorecard, log summary and the pickers' vocabularies."""
        items, invalid = self.items()
        with self.store.lock:
            labels = self.store.read()
            lines = self._log_lines()
        titles = self.config.titles
        families = set(titles.families)
        if titles.fallback_family:
            families.add(titles.fallback_family)
        return {
            "queue": public_queue(self.queue(items, labels)),
            "scorecard": posting_scorecard(labels, items, self.config),
            "log": {"path": self._display_path(), "lines": lines},
            "invalid_silver": invalid,
            "config_version": self.config.labels.version,
            "families": sorted(families),
            "seniority_levels": list(titles.seniority_keywords),
            "no_seniority_value": NO_SENIORITY,
        }

    def label(self, body: dict[str, object]) -> dict[str, object]:
        """Append a sampled queue label for a current head; return the new payload."""
        fields = dict(body)
        job_id = fields.pop("job_id", None)
        note = fields.pop("note", None)
        if not isinstance(job_id, str) or not job_id:
            raise LabelRequestError(HTTPStatus.BAD_REQUEST, "job_id is required")
        if note is not None and not isinstance(note, str):
            raise LabelRequestError(HTTPStatus.BAD_REQUEST, "note must be text")
        try:
            answers = PostingAnswers.model_validate(fields)
        except ValidationError as exc:
            raise LabelRequestError(HTTPStatus.BAD_REQUEST, _first_error(exc)) from exc
        items, _invalid = self.items()
        with self.store.lock:
            labels = self.store.read()
            queue = self.queue(items, labels)
            item = next((entry for entry in items if entry.job_id == job_id), None)
            if item is None or not is_queue_head(queue, item.key()):
                raise LabelRequestError(
                    HTTPStatus.CONFLICT, "This posting is not a current queue head"
                )
            try:
                record = PostingLabel.from_item(
                    item,
                    answers,
                    sampled=True,
                    sample_seed=self.config.labels.queue.seed,
                    note=note,
                    labeled_at=datetime.now(UTC),
                )
                validate_answers(record, self.config)
            except ValueError as exc:
                raise LabelRequestError(HTTPStatus.BAD_REQUEST, _first_error(exc)) from exc
            self.store.append(record)
        return self.payload()

    def withdraw(self, body: dict[str, object]) -> dict[str, object]:
        """Take a posting's active label back; return the new payload."""
        job_id = body.get("job_id")
        if not isinstance(job_id, str) or not job_id:
            raise LabelRequestError(HTTPStatus.BAD_REQUEST, "job_id is required")
        with self.store.lock:
            current = active(self.store.read()).get((job_id,))
            if current is None:
                raise LabelRequestError(HTTPStatus.NOT_FOUND, "No active label for this posting")
            self.store.append(
                PostingLabel(
                    action=LabelAction.WITHDRAW,
                    source=LabelSource.QUEUE,
                    labeled_at=datetime.now(UTC),
                    job_id=current.job_id,
                    content_hash=current.content_hash,
                    posting_source=current.posting_source,
                    company=current.company,
                    title=current.title,
                    predicted_family=current.predicted_family,
                    predicted_seniority=current.predicted_seniority,
                    predicted_country=current.predicted_country,
                    predicted_skills=list(current.predicted_skills),
                    titles_version=current.titles_version,
                    locations_version=current.locations_version,
                    skills_sha=current.skills_sha,
                )
            )
        return self.payload()


def _first_error(exc: ValueError) -> str:
    """Return a short message for a validation failure (pydantic or plain)."""
    if isinstance(exc, ValidationError):
        error = exc.errors()[0]
        where = ".".join(str(part) for part in error["loc"])
        message = str(error["msg"]).removeprefix("Value error, ")
        return f"{where}: {message}" if where else message
    return str(exc)


__all__ = ["LabelRequestError", "PostingLabelService", "describe_item"]
