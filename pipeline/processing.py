"""Idempotent Bronze-to-Silver processing orchestration."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from extractors.base_extractor import BaseExtractor
from extractors.registry import ExtractorRegistry, bronze_route
from models.job_posting import JobPosting, PostingStatus
from processors import JobPostingNormalizer, JobPostingValidator
from storage import SilverStorage
from storage.current_version import is_current_version_file, read_current_version
from utils.logger import log_event
from utils.volatile import without_volatile

# Fields that change with every run without the posting changing (dotted paths into the
# stored JSON): when the record was replayed (``updated_at``), the run id, when it was
# seen, and when the Bronze record was parsed (``fetched_at`` is set at parse time).
PER_RUN_FIELDS: tuple[str, ...] = (
    "updated_at",
    "metadata.last_seen_at",
    "metadata.ingestion_batch_id",
    "source.fetched_at",
)


@dataclass(frozen=True)
class ProcessingFailure:
    """One Bronze snapshot or existing Silver record that could not be processed."""

    record: str
    error: str
    target_name: str = "unmapped"

    def summary(self) -> dict[str, str]:
        """Return a JSON-serializable failure summary."""
        return {"record": self.record, "target": self.target_name, "error": self.error}


@dataclass
class TargetProcessingStats:
    """Mutable processing counters for one configured extraction target."""

    records_found: int = 0
    records_processed: int = 0
    silver_created: int = 0
    silver_updated: int = 0
    unchanged: int = 0
    duplicates_marked: int = 0
    failed: int = 0

    def summary(self) -> dict[str, int]:
        """Return a JSON-serializable target summary."""
        return {
            "records_found": self.records_found,
            "records_processed": self.records_processed,
            "silver_created": self.silver_created,
            "silver_updated": self.silver_updated,
            "unchanged": self.unchanged,
            "duplicates_marked": self.duplicates_marked,
            "failed": self.failed,
        }


@dataclass(frozen=True)
class BronzeToSilverResult:
    """Aggregate result from one Bronze-to-Silver processing run."""

    run_id: str
    started_at: datetime
    finished_at: datetime
    targets: dict[str, TargetProcessingStats]
    failures: list[ProcessingFailure] = field(default_factory=list)
    # Silver files actually rewritten. A record whose content and status match the file
    # on disk is left alone, so an unchanged rerun writes nothing (no daily git churn).
    silver_files_written: int = 0

    @property
    def records_found(self) -> int:
        """Return the number of routed Bronze snapshots discovered."""
        return sum(stats.records_found for stats in self.targets.values())

    @property
    def records_processed(self) -> int:
        """Return the number of snapshots parsed, normalized, and validated."""
        return sum(stats.records_processed for stats in self.targets.values())

    @property
    def silver_created(self) -> int:
        """Return the number of new Silver records created."""
        return sum(stats.silver_created for stats in self.targets.values())

    @property
    def silver_updated(self) -> int:
        """Return the number of existing Silver records changed."""
        return sum(stats.silver_updated for stats in self.targets.values())

    @property
    def unchanged(self) -> int:
        """Return the number of semantically unchanged Silver records observed."""
        return sum(stats.unchanged for stats in self.targets.values())

    @property
    def duplicates_marked(self) -> int:
        """Return the number of cross-source duplicate observations marked."""
        return sum(stats.duplicates_marked for stats in self.targets.values())

    @property
    def failed(self) -> int:
        """Return the number of records that failed processing."""
        return len(self.failures)

    def summary(self) -> dict[str, object]:
        """Return a JSON-serializable processing summary."""
        return {
            "run_id": self.run_id,
            "started_at": self.started_at.isoformat(),
            "finished_at": self.finished_at.isoformat(),
            "records_found": self.records_found,
            "records_processed": self.records_processed,
            "silver_created": self.silver_created,
            "silver_updated": self.silver_updated,
            "unchanged": self.unchanged,
            "duplicates_marked": self.duplicates_marked,
            "failed": self.failed,
            "silver_files_written": self.silver_files_written,
            "targets": {name: stats.summary() for name, stats in self.targets.items()},
            "failures": [failure.summary() for failure in self.failures],
        }


@dataclass(frozen=True)
class _BronzeSnapshot:
    path: Path
    relative_path: str
    target_name: str
    source_name: str
    observed_at: datetime
    priority: int


class BronzeToSilverRunner:
    """Parse immutable Bronze snapshots into normalized canonical Silver records."""

    def __init__(
        self,
        registry: ExtractorRegistry | None = None,
        *,
        silver_storage: SilverStorage | None = None,
        normalizer: JobPostingNormalizer | None = None,
        validator: JobPostingValidator | None = None,
    ) -> None:
        """Initialize processing dependencies from project configuration."""
        self.registry = registry or ExtractorRegistry()
        self.silver_storage = silver_storage or SilverStorage(
            self.registry.config.settings.paths.silver_dir
        )
        self.normalizer = normalizer or JobPostingNormalizer(self.registry.config)
        self.validator = validator or JobPostingValidator()

    def run(
        self,
        *,
        target_names: list[str] | None = None,
        limit: int | None = None,
        run_id: str | None = None,
    ) -> BronzeToSilverResult:
        """Process configured Bronze routes while isolating record-level failures."""
        if limit is not None and limit < 1:
            raise ValueError("limit must be greater than zero")

        active_run_id = run_id or uuid4().hex
        started_at = datetime.now(UTC)
        selected_names = self._selected_target_names(target_names)
        target_stats = {name: TargetProcessingStats() for name in selected_names}
        snapshots, failures = self._discover_snapshots(selected_names)
        if limit is not None:
            snapshots = snapshots[:limit]

        for snapshot in snapshots:
            target_stats[snapshot.target_name].records_found += 1
        for failure in failures:
            stats = target_stats.get(failure.target_name)
            if stats is not None:
                stats.failed += 1

        existing, healed, silver_failures = self._load_existing_silver()
        failures.extend(silver_failures)
        # A healed record differs from its file, so it is left out of the on-disk view and
        # queued: it is saved even when this run replays none of its Bronze.
        on_disk = {job_id: item for job_id, item in existing.items() if job_id not in healed}
        pending: dict[str, JobPosting] = {job_id: existing[job_id] for job_id in healed}
        duplicate_owners = self._duplicate_owners(existing)
        extractors: dict[str, BaseExtractor] = {}

        log_event(
            "INFO",
            "Starting Bronze-to-Silver processing for {count} snapshots",
            component="processing_pipeline",
            event="bronze_to_silver_started",
            run_id=active_run_id,
            count=len(snapshots),
        )

        try:
            for snapshot in snapshots:
                stats = target_stats[snapshot.target_name]
                try:
                    extractor = extractors.get(snapshot.target_name)
                    if extractor is None:
                        extractor = self.registry.create(
                            snapshot.target_name,
                            allow_disabled=True,
                        )
                        extractors[snapshot.target_name] = extractor
                    raw_payload = self._load_bronze_mapping(snapshot.path)
                    parsed = extractor.parse_job(raw_payload)
                    posting = self.normalizer.normalize(parsed).with_derived_metadata()
                    posting = self._apply_observation(posting, snapshot.observed_at, active_run_id)
                    posting = self._stamp_target(posting, snapshot.target_name)

                    job_id = posting.metadata.job_id
                    previous = existing.get(job_id)
                    self._release_changed_duplicate_owner(previous, posting, duplicate_owners)
                    duplicate_owner = duplicate_owners.get(posting.metadata.duplicate_hash or "")
                    if duplicate_owner is not None and duplicate_owner != job_id:
                        posting = posting.model_copy(
                            update={
                                "metadata": posting.metadata.model_copy(
                                    update={
                                        "status": PostingStatus.DUPLICATE,
                                        "is_active": False,
                                    }
                                )
                            },
                            deep=True,
                        )
                        stats.duplicates_marked += 1
                    else:
                        duplicate_hash = posting.metadata.duplicate_hash
                        # A superseded record is retired by _merge_existing below; like at
                        # run start (_duplicate_owners), it never owns a hash, so the result
                        # does not depend on the order snapshots are replayed in.
                        superseded = previous is not None and previous.metadata.superseded_by
                        if duplicate_hash and not superseded:
                            duplicate_owners[duplicate_hash] = job_id

                    posting = self._merge_existing(posting, previous)
                    validated = self.validator.validate(posting.model_dump())
                    pending[job_id] = validated
                    stats.records_processed += 1

                    if previous is None:
                        stats.silver_created += 1
                    elif self._semantic_signature(previous) != self._semantic_signature(validated):
                        stats.silver_updated += 1
                    else:
                        stats.unchanged += 1
                    existing[job_id] = validated
                except Exception as exc:
                    stats.failed += 1
                    failure = ProcessingFailure(
                        record=snapshot.relative_path,
                        target_name=snapshot.target_name,
                        error=str(exc),
                    )
                    failures.append(failure)
                    log_event(
                        "ERROR",
                        "Bronze record failed processing: {record}: {error}",
                        component="processing_pipeline",
                        event="bronze_record_failed",
                        source=snapshot.source_name,
                        run_id=active_run_id,
                        target=self.registry.log_name(snapshot.target_name),
                        record=self._log_record(snapshot),
                        error=self.registry.log_error(snapshot.target_name, exc),
                    )
            written = self._write_changed(pending, on_disk)
        finally:
            for extractor in extractors.values():
                close = getattr(extractor, "close", None)
                if callable(close):
                    close()

        result = BronzeToSilverResult(
            run_id=active_run_id,
            started_at=started_at,
            finished_at=datetime.now(UTC),
            targets=target_stats,
            failures=failures,
            silver_files_written=written,
        )
        log_event(
            "SUCCESS" if result.failed == 0 else "WARNING",
            "Bronze-to-Silver finished: {processed} processed, {failed} failed",
            component="processing_pipeline",
            event="bronze_to_silver_finished",
            run_id=active_run_id,
            processed=result.records_processed,
            failed=result.failed,
            created=result.silver_created,
            updated=result.silver_updated,
            unchanged=result.unchanged,
            duplicates=result.duplicates_marked,
            written=result.silver_files_written,
        )
        return result

    def _write_changed(self, pending: dict[str, JobPosting], on_disk: dict[str, JobPosting]) -> int:
        """Save each processed record whose stored view differs from its Silver file.

        Every Bronze version is replayed each run, so the per-run fields (``PER_RUN_FIELDS``)
        differ even when nothing else did. Those are left out of the
        comparison; current last-seen lives in the lifecycle state.
        """
        written = 0
        for job_id, posting in pending.items():
            previous = on_disk.get(job_id)
            if previous is not None and self._stored_view(previous) == self._stored_view(posting):
                continue
            self.silver_storage.save(self._silver_key(posting), posting)
            written += 1
        return written

    @staticmethod
    def _stored_view(posting: JobPosting) -> dict[str, object]:
        return without_volatile(posting.model_dump(mode="json"), PER_RUN_FIELDS)

    def _selected_target_names(self, requested: list[str] | None) -> list[str]:
        configured = {name.casefold(): name for name in self.registry.configured_names}
        if requested is None:
            return self.registry.configured_names
        selected: list[str] = []
        for name in requested:
            configured_name = configured.get(name.casefold())
            if configured_name is None:
                raise ValueError(f"Unknown extractor target: {name}")
            if configured_name not in selected:
                selected.append(configured_name)
        return selected

    def _discover_snapshots(
        self, selected_names: list[str]
    ) -> tuple[list[_BronzeSnapshot], list[ProcessingFailure]]:
        routes = self._configured_routes()
        priorities = {name: index for index, name in enumerate(selected_names)}
        selected = set(selected_names)
        snapshots: list[_BronzeSnapshot] = []
        failures: list[ProcessingFailure] = []

        for path in self.registry.bronze_storage.root.rglob("*.json"):
            if is_current_version_file(path):
                continue  # a version pointer, not a snapshot (it is .txt; guard anyway)
            relative = path.relative_to(self.registry.bronze_storage.root)
            try:
                route, source_name = self._route_from_path(relative)
                target_name = routes.get(route)
                if target_name is None:
                    if selected == set(self.registry.configured_names):
                        failures.append(
                            ProcessingFailure(
                                record=relative.as_posix(),
                                error=(
                                    f"No configured extractor target matches Bronze route {route}"
                                ),
                            )
                        )
                    continue
                if target_name not in selected:
                    continue
                snapshots.append(
                    _BronzeSnapshot(
                        path=path,
                        relative_path=relative.as_posix(),
                        target_name=target_name,
                        source_name=source_name,
                        observed_at=datetime.fromtimestamp(path.stat().st_mtime, tz=UTC),
                        priority=priorities[target_name],
                    )
                )
            except Exception as exc:
                failures.append(ProcessingFailure(record=relative.as_posix(), error=str(exc)))

        snapshots.sort(
            key=lambda item: (
                item.priority,
                item.observed_at,
                item.relative_path.casefold(),
            )
        )
        return self._current_versions_last(snapshots), failures

    @staticmethod
    def _current_versions_last(snapshots: list[_BronzeSnapshot]) -> list[_BronzeSnapshot]:
        """Within each posting folder, replay the version its pointer names last.

        The last version replayed is the one Silver keeps. File times cannot say which
        version is current: a fetch that matches a stored version writes nothing (a revert
        A -> B -> A leaves A older than B), and a fresh checkout stamps every file alike.
        Folders without a pointer (``storage.current_version``) keep mtime-then-path order.
        The folder's snapshots keep their positions in the overall order; only the pointed
        one moves into the folder's last slot.
        """
        slots: dict[Path, list[int]] = {}
        for index, snapshot in enumerate(snapshots):
            slots.setdefault(snapshot.path.parent, []).append(index)
        ordered = list(snapshots)
        for folder, indices in slots.items():
            if len(indices) < 2:
                continue
            current = read_current_version(folder)
            if current is None:
                continue
            members = [snapshots[index] for index in indices]
            pointed = [item for item in members if item.path.stem == current]
            if not pointed:
                continue
            rest = [item for item in members if item.path.stem != current]
            for index, item in zip(indices, [*rest, *pointed], strict=True):
                ordered[index] = item
        return ordered

    def _configured_routes(self) -> dict[tuple[str, ...], str]:
        routes: dict[tuple[str, ...], str] = {}
        for target in self.registry.targets.targets:
            route = bronze_route(target)
            if route in routes:
                raise ValueError(f"Multiple extractor targets share Bronze route {route}")
            routes[route] = target.name
        return routes

    @staticmethod
    def _route_from_path(relative: Path) -> tuple[tuple[str, ...], str]:
        parts = relative.parts
        if len(parts) < 4:
            raise ValueError("Bronze path does not contain source, site, job, and version")
        source = parts[0].casefold()
        if source == "workday":
            if len(parts) != 5:
                raise ValueError("Workday Bronze path must contain tenant and career site")
            return (source, parts[1].casefold(), parts[2].casefold()), source
        if len(parts) != 4:
            raise ValueError("ATS Bronze path has an unexpected number of segments")
        return (source, parts[1].casefold()), source

    def _load_existing_silver(
        self,
    ) -> tuple[dict[str, JobPosting], set[str], list[ProcessingFailure]]:
        """Load every Silver record; return them, the job ids healed on load, and failures."""
        records: dict[str, JobPosting] = {}
        healed: set[str] = set()
        failures: list[ProcessingFailure] = []
        for path in self.silver_storage.root.rglob("*.json"):
            relative = path.relative_to(self.silver_storage.root).as_posix()
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                repaired = self._heal_timestamps(payload)
                posting = self.validator.validate(payload)
                records[posting.metadata.job_id] = posting
                if repaired:
                    healed.add(posting.metadata.job_id)
            except Exception as exc:
                failures.append(
                    ProcessingFailure(
                        record=f"silver/{relative}",
                        target_name="silver",
                        error=str(exc),
                    )
                )
        if healed:
            log_event(
                "WARNING",
                "Healed {count} Silver records whose updated_at preceded created_at",
                component="processing_pipeline",
                event="silver_timestamps_healed",
                count=len(healed),
            )
        return records, healed, failures

    @staticmethod
    def _heal_timestamps(payload: object) -> bool:
        """Move ``created_at`` back to ``updated_at`` when it follows it; return if it did.

        Before the lifecycle kept the order, applying an older local summary to a record
        processed later wrote such files (``PostingLifecycleRunner._stamped``). The earlier
        time is the evidence time, so ``created_at`` takes it, as the lifecycle now does.
        """
        if not isinstance(payload, dict):
            return False
        created, updated = payload.get("created_at"), payload.get("updated_at")
        if not isinstance(created, str) or not isinstance(updated, str):
            return False
        try:
            if datetime.fromisoformat(updated) >= datetime.fromisoformat(created):
                return False
        except (TypeError, ValueError):
            return False  # left to model validation, which reports it
        payload["created_at"] = updated
        return True

    @staticmethod
    def _duplicate_owners(records: dict[str, JobPosting]) -> dict[str, str]:
        owners: dict[str, str] = {}
        for job_id, posting in sorted(records.items()):
            duplicate_hash = posting.metadata.duplicate_hash
            if duplicate_hash and posting.metadata.status != PostingStatus.DUPLICATE:
                owners.setdefault(duplicate_hash, job_id)
        return owners

    @staticmethod
    def _release_changed_duplicate_owner(
        previous: JobPosting | None,
        posting: JobPosting,
        owners: dict[str, str],
    ) -> None:
        if previous is None:
            return
        old_hash = previous.metadata.duplicate_hash
        new_hash = posting.metadata.duplicate_hash
        if old_hash and old_hash != new_hash and owners.get(old_hash) == previous.metadata.job_id:
            del owners[old_hash]

    @staticmethod
    def _load_bronze_mapping(path: Path) -> dict[str, object]:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise TypeError("Bronze job payload must be a JSON object")
        return payload

    def _log_record(self, snapshot: _BronzeSnapshot) -> str:
        """Return the Bronze path to log; a watchlist-only board's path names its token."""
        label = self.registry.log_name(snapshot.target_name)
        if label == snapshot.target_name:
            return snapshot.relative_path
        return f"{snapshot.source_name}/{label}/{Path(snapshot.relative_path).name}"

    def _stamp_target(self, posting: JobPosting, target_name: str) -> JobPosting:
        """Copy the routed target's name, cohort, watchlist flag and collection mode onto it.

        None of these feeds content_hash, duplicate_hash or the semantic signature, so a
        newly stamped field rewrites a Silver file once without counting as an update.
        """
        metadata = posting.metadata.model_copy(
            update={
                "target": target_name,
                "cohort": self.registry.cohort_for(target_name),
                "watchlist": self.registry.is_watchlist(target_name),
                "collection_mode": (
                    "census"
                    if self.registry.target(target_name).source
                    in self.registry.config.collection.census_sources
                    else "queried"
                ),
            }
        )
        return posting.model_copy(update={"metadata": metadata}, deep=True)

    @staticmethod
    def _apply_observation(posting: JobPosting, observed_at: datetime, run_id: str) -> JobPosting:
        metadata = posting.metadata.model_copy(
            update={
                "ingestion_batch_id": run_id,
                "first_seen_at": observed_at,
                "last_seen_at": observed_at,
            }
        )
        return posting.model_copy(
            update={
                "metadata": metadata,
                "created_at": observed_at,
                "updated_at": observed_at,
            },
            deep=True,
        )

    @staticmethod
    def _merge_existing(posting: JobPosting, previous: JobPosting | None) -> JobPosting:
        if previous is None:
            return posting
        status_update: dict[str, object] = {}
        if (
            previous.metadata.status == PostingStatus.REMOVED
            and posting.metadata.status == PostingStatus.ACTIVE
        ):
            # Removal is the lifecycle's call, made from collection evidence; replaying an
            # old Bronze version must not flip it back (the lifecycle reactivates a
            # posting it sees again).
            status_update = {"status": PostingStatus.REMOVED, "is_active": False}
        if previous.metadata.superseded_by is not None:
            # Likewise a record the lifecycle superseded after a title or location edit:
            # replaying its pre-edit Bronze version every run must keep it retired.
            status_update = {
                "status": PostingStatus.DUPLICATE,
                "is_active": False,
                "superseded_by": previous.metadata.superseded_by,
            }
        metadata = posting.metadata.model_copy(
            update={
                **status_update,
                "first_seen_at": min(
                    previous.metadata.first_seen_at,
                    posting.metadata.first_seen_at,
                ),
                "last_seen_at": max(
                    previous.metadata.last_seen_at,
                    posting.metadata.last_seen_at,
                ),
            }
        )
        changed = BronzeToSilverRunner._semantic_signature(previous) != (
            posting.metadata.content_hash,
            posting.metadata.duplicate_hash,
            metadata.status,
        )
        return posting.model_copy(
            update={
                "metadata": metadata,
                "created_at": min(previous.created_at, posting.created_at),
                "updated_at": posting.updated_at if changed else previous.updated_at,
            },
            deep=True,
        )

    @staticmethod
    def _semantic_signature(posting: JobPosting) -> tuple[str | None, str | None, PostingStatus]:
        return (
            posting.metadata.content_hash,
            posting.metadata.duplicate_hash,
            posting.metadata.status,
        )

    @staticmethod
    def _silver_key(posting: JobPosting) -> str:
        return f"{posting.source.name}/{posting.metadata.job_id}"


__all__ = [
    "BronzeToSilverResult",
    "BronzeToSilverRunner",
    "ProcessingFailure",
    "TargetProcessingStats",
]
