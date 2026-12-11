"""Posting lifecycle tracking from complete candidate collection evidence."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import cast
from uuid import uuid4

from models.job_posting import JobPosting, PostingMetadata, PostingStatus
from models.lifecycle import (
    LifecycleEntry,
    LifecycleEvent,
    LifecycleEventType,
    LifecycleState,
    LifecycleStatus,
)
from storage import GoldStorage, SilverStorage
from utils.config import Config, LifecycleConfig
from utils.hashing import stable_json_hash
from utils.logger import log_event

# Written by the laptop's ``collect_candidates.py --local`` run (see candidate_collection).
LOCAL_COLLECTION_KEY = "collection/local/latest"


@dataclass(frozen=True)
class LifecycleResult:
    """Result of applying one candidate collection run to lifecycle state."""

    run_id: str
    collection_run_id: str
    observed_at: datetime
    tracked_postings: int
    current_counts: dict[str, int]
    events: list[LifecycleEvent] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)
    already_applied: bool = False
    # Records retired after a title or location edit: by an observation under the new
    # job_id (``superseded``), or by the orphan check for edited-then-closed postings
    # (``repaired``, see ``_repair_orphans``).
    superseded: int = 0
    repaired: int = 0
    output_paths: dict[str, Path] = field(default_factory=dict)

    @property
    def event_counts(self) -> dict[str, int]:
        """Return event totals grouped by transition type."""
        counts = Counter(event.event_type.value for event in self.events)
        return {event_type.value: counts[event_type.value] for event_type in LifecycleEventType}

    def summary(self) -> dict[str, object]:
        """Return a JSON-serializable lifecycle run report."""
        return {
            "run_id": self.run_id,
            "collection_run_id": self.collection_run_id,
            "observed_at": self.observed_at.isoformat(),
            "already_applied": self.already_applied,
            "tracked_postings": self.tracked_postings,
            "current_counts": self.current_counts,
            "event_counts": self.event_counts,
            "superseded": self.superseded,
            "repaired": self.repaired,
            "events": [event.model_dump(mode="json") for event in self.events],
            "failures": self.failures,
            "outputs": {name: str(path) for name, path in self.output_paths.items()},
        }


@dataclass(frozen=True)
class _TargetEvidence:
    """Complete search evidence for one target and query scope."""

    target_name: str
    source_name: str
    profile_name: str
    query_names: list[str]
    discovered_references: set[str]
    observations: dict[str, str]
    # Census evidence covers the whole board, so it ages every entry of the target.
    census: bool = False
    # A queried run with every enabled market query (plus the watchlist queries of a
    # watchlist-only target) covers every entry of the target, like census evidence.
    full_scope: bool = False


class PostingLifecycleRunner:
    """Track discoveries, changes, disappearances, removals, and reactivations."""

    def __init__(
        self,
        config: Config | None = None,
        *,
        silver_storage: SilverStorage | None = None,
        gold_storage: GoldStorage | None = None,
        lifecycle_config: LifecycleConfig | None = None,
    ) -> None:
        """Initialize canonical and lifecycle storage."""
        self.config = config or Config()
        self.lifecycle = lifecycle_config or self.config.lifecycle
        self.silver_storage = silver_storage or SilverStorage(self.config.settings.paths.silver_dir)
        self.gold_storage = gold_storage or GoldStorage(self.config.settings.paths.gold_dir)

    def run(
        self,
        *,
        collection_summary: Mapping[str, object] | None = None,
        run_id: str | None = None,
        local: bool = False,
    ) -> LifecycleResult:
        """Apply one persisted or supplied collection summary idempotently.

        ``local=True`` applies the laptop's local collection summary: its run id is tracked in
        ``last_local_collection_run_id``, and ``lifecycle/latest`` and ``lifecycle/summary``
        stay the GitHub run's (the report is kept under ``lifecycle/runs/<run_id>`` only).
        """
        summary = collection_summary or self._load_latest_collection()
        collection_run_id = self._required_string(summary, "run_id")
        observed_at = self._parse_datetime(summary.get("finished_at"))
        active_run_id = run_id or uuid4().hex
        state = self._load_state()

        applied_run_id = (
            state.last_local_collection_run_id if local else state.last_collection_run_id
        )
        if applied_run_id == collection_run_id:
            return LifecycleResult(
                run_id=active_run_id,
                collection_run_id=collection_run_id,
                observed_at=observed_at,
                tracked_postings=len(state.entries),
                current_counts=self._current_counts(state),
                already_applied=True,
            )

        evidence = self._complete_target_evidence(summary)
        silver, silver_failures = self._load_silver()
        events: list[LifecycleEvent] = []
        failures = list(silver_failures)

        log_event(
            "INFO",
            "Applying collection {collection_run_id} to posting lifecycle",
            component="posting_lifecycle",
            event="lifecycle_started",
            run_id=active_run_id,
            collection_run_id=collection_run_id,
            complete_targets=len(evidence),
        )

        superseded = 0
        for target in evidence:
            superseded += self._apply_target(
                state,
                target,
                silver,
                observed_at,
                collection_run_id,
                events,
                failures,
            )
        repaired = self._repair_orphans(
            state, evidence, silver, observed_at, collection_run_id, events
        )

        if local:
            state.last_local_collection_run_id = collection_run_id
            # The laptop run may have finished before the GitHub run applied just now.
            state.updated_at = max(state.updated_at, observed_at)
        else:
            state.last_collection_run_id = collection_run_id
            state.updated_at = observed_at
        result = LifecycleResult(
            run_id=active_run_id,
            collection_run_id=collection_run_id,
            observed_at=observed_at,
            tracked_postings=len(state.entries),
            current_counts=self._current_counts(state),
            events=events,
            failures=failures,
            superseded=superseded,
            repaired=repaired,
        )
        output_paths = self._persist(state, result, local=local)
        result = replace(result, output_paths=output_paths)
        log_event(
            "SUCCESS" if not failures else "WARNING",
            "Lifecycle finished with {tracked} tracked postings and {events} transitions",
            component="posting_lifecycle",
            event="lifecycle_finished",
            run_id=active_run_id,
            collection_run_id=collection_run_id,
            tracked=result.tracked_postings,
            events=len(events),
            superseded=superseded,
            repaired=repaired,
            failures=len(failures),
        )
        return result

    def _apply_target(
        self,
        state: LifecycleState,
        evidence: _TargetEvidence,
        silver: dict[str, JobPosting],
        observed_at: datetime,
        collection_run_id: str,
        events: list[LifecycleEvent],
        failures: list[str],
    ) -> int:
        """Apply one target's evidence and return how many records an edit superseded."""
        superseded = 0
        scope = sorted(evidence.query_names)
        target_entries = {
            key: entry
            for key, entry in state.entries.items()
            if entry.target_name == evidence.target_name and self._in_scope(entry, evidence, scope)
        }
        for adopted in target_entries.values():
            # Adopt entries recorded under an earlier profile or query scope, so a renamed
            # profile or query set never orphans postings that are already tracked.
            adopted.profile_name = evidence.profile_name
            adopted.query_names = scope

        for reference, job_id in evidence.observations.items():
            posting = silver.get(job_id)
            if posting is None:
                failures.append(
                    f"{evidence.target_name}:{reference}: Silver job {job_id} was not found"
                )
                continue
            if (
                posting.metadata.status == PostingStatus.DUPLICATE
                and posting.metadata.superseded_by is None
            ):
                continue  # a cross-source duplicate; its owner is tracked instead
            key = self._entry_key(evidence.target_name, reference)
            entry = state.entries.get(key)
            if entry is None:
                entry = self._rekey_edited_entry(state, evidence, reference, posting, key)
            was_inactive = entry is not None and entry.status != LifecycleStatus.ACTIVE
            if entry is not None and entry.job_id != job_id:
                # The board edited the title or location, which hashes to a new job_id:
                # move the entry and retire the record it pointed to.
                previous = silver.get(entry.job_id)
                if previous is not None:
                    retired, posting = self._supersede(
                        previous, posting, observed_at, collection_run_id
                    )
                    silver[entry.job_id] = retired
                    silver[job_id] = posting
                    superseded += 1
                    events.append(
                        self._event(
                            LifecycleEventType.SUPERSEDED,
                            entry,
                            observed_at,
                            collection_run_id,
                            previous_status=entry.status,
                            previous_content_hash=previous.metadata.content_hash,
                            current_content_hash=posting.metadata.content_hash,
                        )
                    )
                entry.job_id = job_id
            if entry is None:
                entry = LifecycleEntry(
                    target_name=evidence.target_name,
                    source_name=posting.source.name,
                    source_reference=reference,
                    job_id=job_id,
                    external_id=posting.source.external_id,
                    title=posting.position.normalized_title or posting.position.title,
                    employer=posting.company.normalized_name or posting.company.name,
                    profile_name=evidence.profile_name,
                    query_names=scope,
                    first_seen_at=posting.metadata.first_seen_at,
                    last_seen_at=observed_at,
                    last_changed_at=posting.updated_at,
                    content_hash=posting.metadata.content_hash,
                )
                state.entries[key] = entry
                events.append(
                    self._event(
                        LifecycleEventType.DISCOVERED,
                        entry,
                        observed_at,
                        collection_run_id,
                        previous_status=None,
                    )
                )
            else:
                self._observe_entry(entry, posting, observed_at, collection_run_id, events)
                entry.profile_name = evidence.profile_name
                entry.query_names = scope
            silver[job_id] = self._save_observation(
                posting,
                observed_at,
                collection_run_id,
                reactivate=was_inactive,
            )

        for entry in target_entries.values():
            if entry.source_reference in evidence.observations:
                continue
            posting = silver.get(entry.job_id)
            if entry.source_reference in evidence.discovered_references:
                was_inactive = entry.status != LifecycleStatus.ACTIVE
                if was_inactive:
                    events.append(
                        self._event(
                            LifecycleEventType.REACTIVATED,
                            entry,
                            observed_at,
                            collection_run_id,
                            previous_status=entry.status,
                            current_status=LifecycleStatus.ACTIVE,
                        )
                    )
                entry.status = LifecycleStatus.ACTIVE
                entry.query_names = scope
                entry.last_seen_at = observed_at
                entry.removed_at = None
                entry.consecutive_missing_runs = 0
                entry.observation_count += 1
                if posting is not None:
                    silver[entry.job_id] = self._save_observation(
                        posting,
                        observed_at,
                        collection_run_id,
                        reactivate=was_inactive,
                    )
                continue

            previous_status = entry.status
            entry.consecutive_missing_runs += 1
            if entry.consecutive_missing_runs >= self.lifecycle.missing_runs_before_removed:
                entry.status = LifecycleStatus.REMOVED
                entry.removed_at = observed_at
                event_type = LifecycleEventType.REMOVED
                if posting is not None and self.lifecycle.update_silver_status:
                    silver[entry.job_id] = self._save_removed(
                        posting, observed_at, collection_run_id
                    )
            else:
                entry.status = LifecycleStatus.MISSING
                event_type = LifecycleEventType.MISSING
            if entry.status != previous_status:
                events.append(
                    self._event(
                        event_type,
                        entry,
                        observed_at,
                        collection_run_id,
                        previous_status=previous_status,
                    )
                )
        return superseded

    def _rekey_edited_entry(
        self,
        state: LifecycleState,
        evidence: _TargetEvidence,
        reference: str,
        posting: JobPosting,
        key: str,
    ) -> LifecycleEntry | None:
        """Move an edited posting's entry onto its new reference, or return None.

        Workday and NextEra references embed the title and location slug, so an edit there
        changes the observed reference as well as the job_id. The entry is moved only when
        exactly one entry of the target has the posting's external id and that entry's own
        reference was not seen in this run: a requisition listed in several locations at once
        stays one entry per location. The caller then supersedes the entry's old record when
        the job_id changed too; a reference that changed alone just moves the entry.
        """
        external_id = posting.source.external_id
        if not external_id:
            return None
        matches = [
            (old_key, entry)
            for old_key, entry in state.entries.items()
            if entry.target_name == evidence.target_name and entry.external_id == external_id
        ]
        if len(matches) != 1:
            return None
        old_key, entry = matches[0]
        if (
            entry.source_reference in evidence.discovered_references
            or entry.source_reference in evidence.observations
        ):
            return None
        del state.entries[old_key]
        entry.source_reference = reference
        state.entries[key] = entry
        return entry

    def _repair_orphans(
        self,
        state: LifecycleState,
        evidence: list[_TargetEvidence],
        silver: dict[str, JobPosting],
        observed_at: datetime,
        collection_run_id: str,
        events: list[LifecycleEvent],
    ) -> int:
        """Supersede active records left behind by a posting edited and then closed.

        Such a record was processed under its new job_id but never observed by the
        lifecycle, so no entry points to it. For each target with complete evidence in this
        run, an active, unsuperseded Silver record of that target that no entry points to
        is superseded by the record of the entry with the same (target, external_id).
        Entries are matched only within their own target: external ids are unique per
        board, not per source. The rule is idempotent, so the first run is the repair.
        """
        evidenced = {item.target_name for item in evidence}
        by_identity: dict[tuple[str, str], LifecycleEntry] = {}
        ambiguous: set[tuple[str, str]] = set()
        for entry in state.entries.values():
            if entry.target_name not in evidenced or not entry.external_id:
                continue
            identity = (entry.target_name, entry.external_id)
            if identity in by_identity:
                ambiguous.add(identity)
            by_identity[identity] = entry
        pointed = {entry.job_id for entry in state.entries.values()}

        repaired = 0
        for job_id, record in sorted(silver.items()):
            metadata = record.metadata
            if (
                metadata.target not in evidenced
                or not metadata.is_active
                or metadata.superseded_by is not None
                or job_id in pointed
                or not record.source.external_id
            ):
                continue
            identity = (metadata.target, record.source.external_id)
            owner = by_identity.get(identity)
            if owner is None or identity in ambiguous or owner.job_id not in silver:
                continue
            # The entry's record keeps a removal: the repair must not reopen a closed posting.
            silver[job_id], silver[owner.job_id] = self._supersede(
                record, silver[owner.job_id], observed_at, collection_run_id, keep_removed=True
            )
            repaired += 1
            event = self._event(
                LifecycleEventType.SUPERSEDED,
                owner,
                observed_at,
                collection_run_id,
                previous_status=owner.status,
                previous_content_hash=metadata.content_hash,
            )
            events.append(event.model_copy(update={"job_id": job_id}))
        return repaired

    def _supersede(
        self,
        old: JobPosting,
        new: JobPosting,
        observed_at: datetime,
        collection_run_id: str,
        *,
        keep_removed: bool = False,
    ) -> tuple[JobPosting, JobPosting]:
        """Retire ``old`` in favour of ``new`` and save whichever Silver file changes.

        The old record becomes DUPLICATE (inactive, not removed, so survival never counts
        an edit as a closure) with ``superseded_by`` naming the new job_id. The new record
        is ACTIVE (or stays REMOVED with ``keep_removed``), and keeps the earlier
        ``first_seen_at`` of the two, so an edit never looks like a new posting.
        """
        retired = self._save_metadata(
            old,
            {
                "status": PostingStatus.DUPLICATE,
                "is_active": False,
                "superseded_by": new.metadata.job_id,
            },
            observed_at,
            collection_run_id,
        )
        removed = keep_removed and new.metadata.status == PostingStatus.REMOVED
        current = self._save_metadata(
            new,
            {
                "status": PostingStatus.REMOVED if removed else PostingStatus.ACTIVE,
                "is_active": not removed,
                "superseded_by": None,
                "first_seen_at": min(old.metadata.first_seen_at, new.metadata.first_seen_at),
            },
            observed_at,
            collection_run_id,
        )
        return retired, current

    def _save_metadata(
        self,
        posting: JobPosting,
        update: dict[str, object],
        observed_at: datetime,
        collection_run_id: str,
    ) -> JobPosting:
        """Apply a metadata update and save the Silver file, unless nothing changes."""
        if all(getattr(posting.metadata, name) == value for name, value in update.items()):
            return posting
        metadata = posting.metadata.model_copy(
            update={**update, "ingestion_batch_id": collection_run_id}
        )
        updated = self._stamped(posting, metadata, observed_at)
        self.silver_storage.save(self._silver_key(updated), updated)
        return updated

    @staticmethod
    def _stamped(
        posting: JobPosting, metadata: PostingMetadata, observed_at: datetime
    ) -> JobPosting:
        """Return ``posting`` with new metadata, changed at the evidence time ``observed_at``.

        Evidence can be older than the record: the laptop's local summary is applied by the
        next GitHub run, after that run's processing built the record from Bronze files a
        fresh checkout stamped with the run time. ``created_at`` then moves back to the
        evidence time (the earliest observation), so it never follows ``updated_at``.
        """
        return posting.model_copy(
            update={
                "metadata": metadata,
                "created_at": min(posting.created_at, observed_at),
                "updated_at": observed_at,
            },
            deep=True,
        )

    @staticmethod
    def _in_scope(entry: LifecycleEntry, evidence: _TargetEvidence, scope: list[str]) -> bool:
        """Return whether complete evidence for the entry's target covers the entry.

        Census evidence covers the whole board, and so does full-scope queried evidence (every
        enabled query ran), so an edited watchlist query set still ages entries recorded under
        the old one. Other queried evidence covers entries of its own query scope, and entries
        recorded under another profile (a renamed profile or query set), which have no other
        evidence that could ever age them. A narrower queried run (a ``--query`` subset) in the
        same profile leaves entries of other scopes alone.
        """
        if evidence.census or evidence.full_scope or entry.profile_name != evidence.profile_name:
            return True
        return sorted(entry.query_names) == scope

    def _observe_entry(
        self,
        entry: LifecycleEntry,
        posting: JobPosting,
        observed_at: datetime,
        collection_run_id: str,
        events: list[LifecycleEvent],
    ) -> None:
        previous_status = entry.status
        previous_hash = entry.content_hash
        if previous_status != LifecycleStatus.ACTIVE:
            events.append(
                self._event(
                    LifecycleEventType.REACTIVATED,
                    entry,
                    observed_at,
                    collection_run_id,
                    previous_status=previous_status,
                    current_status=LifecycleStatus.ACTIVE,
                )
            )
        if previous_hash != posting.metadata.content_hash:
            events.append(
                self._event(
                    LifecycleEventType.CHANGED,
                    entry,
                    observed_at,
                    collection_run_id,
                    previous_status=previous_status,
                    current_status=LifecycleStatus.ACTIVE,
                    previous_content_hash=previous_hash,
                    current_content_hash=posting.metadata.content_hash,
                )
            )
            entry.last_changed_at = observed_at
        entry.status = LifecycleStatus.ACTIVE
        entry.last_seen_at = observed_at
        entry.removed_at = None
        entry.consecutive_missing_runs = 0
        entry.observation_count += 1
        entry.content_hash = posting.metadata.content_hash
        entry.external_id = posting.source.external_id
        entry.title = posting.position.normalized_title or posting.position.title
        entry.employer = posting.company.normalized_name or posting.company.name

    def _save_observation(
        self,
        posting: JobPosting,
        observed_at: datetime,
        collection_run_id: str,
        *,
        reactivate: bool,
    ) -> JobPosting:
        status = posting.metadata.status
        if status == PostingStatus.REMOVED or posting.metadata.superseded_by is not None:
            # Silver keeps a removal or a supersede across reprocessing (processing never
            # flips it back), so an observed posting whose Silver file says so is
            # reactivated even when its lifecycle entry is new (renamed target, rebuilt
            # state).
            reactivate = True
        if not reactivate or (
            status == PostingStatus.DUPLICATE and posting.metadata.superseded_by is None
        ):
            # Seeing a posting again is recorded in the lifecycle state (last_seen_at);
            # rewriting its Silver file every run only churns jmip-data.
            return posting
        metadata = posting.metadata.model_copy(
            update={
                "last_seen_at": max(posting.metadata.last_seen_at, observed_at),
                "ingestion_batch_id": collection_run_id,
                "status": PostingStatus.ACTIVE,
                "is_active": True,
                "superseded_by": None,
            }
        )
        updated = self._stamped(posting, metadata, observed_at)
        self.silver_storage.save(self._silver_key(updated), updated)
        return updated

    def _save_removed(
        self,
        posting: JobPosting,
        observed_at: datetime,
        collection_run_id: str,
    ) -> JobPosting:
        if posting.metadata.status in {PostingStatus.DUPLICATE, PostingStatus.REMOVED}:
            # Silver already records the removal (written on the removal run, and kept by
            # reprocessing), so later runs that still miss the posting leave it alone
            # instead of rewriting updated_at/ingestion_batch_id into jmip-data.
            return posting
        metadata = posting.metadata.model_copy(
            update={
                "ingestion_batch_id": collection_run_id,
                "status": PostingStatus.REMOVED,
                "is_active": False,
            }
        )
        updated = self._stamped(posting, metadata, observed_at)
        self.silver_storage.save(self._silver_key(updated), updated)
        return updated

    def _complete_target_evidence(self, summary: Mapping[str, object]) -> list[_TargetEvidence]:
        profile_name = self._required_string(summary, "profile_name")
        targets = summary.get("targets")
        if not isinstance(targets, list):
            raise ValueError("Collection summary must contain target outcomes")
        evidence: list[_TargetEvidence] = []
        for item in targets:
            if not isinstance(item, dict) or item.get("succeeded") is not True:
                continue
            queries = item.get("queries")
            discovered = item.get("discovered_references")
            observations = item.get("observations")
            if (
                not isinstance(queries, list)
                or not queries
                or not all(
                    isinstance(query, dict) and query.get("succeeded") is True for query in queries
                )
                or not isinstance(discovered, list)
                or not isinstance(observations, list)
            ):
                continue
            query_names = [
                str(query["query_name"])
                for query in queries
                if isinstance(query, dict) and query.get("query_name")
            ]
            observation_map = {
                str(observation["reference"]): str(observation["job_id"])
                for observation in observations
                if isinstance(observation, dict)
                and observation.get("reference")
                and observation.get("job_id")
            }
            evidence.append(
                _TargetEvidence(
                    target_name=str(item.get("target", "")),
                    source_name=str(item.get("source", "")),
                    profile_name=profile_name,
                    query_names=query_names,
                    discovered_references={str(reference) for reference in discovered},
                    observations=observation_map,
                    census=item.get("collection_mode") == "census",
                    full_scope=item.get("full_scope") is True,
                )
            )
        return evidence

    def _load_silver(self) -> tuple[dict[str, JobPosting], list[str]]:
        records: dict[str, JobPosting] = {}
        failures: list[str] = []
        for path in self.silver_storage.root.rglob("*.json"):
            try:
                posting = JobPosting.model_validate(json.loads(path.read_text(encoding="utf-8")))
                records[posting.metadata.job_id] = posting
            except Exception as exc:
                failures.append(f"{path.relative_to(self.silver_storage.root)}: {exc}")
        return records, failures

    def _load_state(self) -> LifecycleState:
        if not self.gold_storage.exists("lifecycle/state"):
            return LifecycleState()
        return LifecycleState.model_validate(self.gold_storage.load("lifecycle/state"))

    def pending_local_summary(self) -> dict[str, object] | None:
        """Return the laptop's local collection summary if lifecycle has not applied it yet.

        Only ``collection/local/latest`` is read; the GitHub run's own summary is unaffected.
        None means no local summary is pending: that file is missing or malformed, its
        ``mode`` is not ``local``, or its run id is already ``last_local_collection_run_id``.
        """
        if not self.gold_storage.exists(LOCAL_COLLECTION_KEY):
            return None
        try:
            payload = self.gold_storage.load(LOCAL_COLLECTION_KEY)
        except (OSError, ValueError):
            self._warn_local_summary_ignored()
            return None
        if not isinstance(payload, dict) or payload.get("mode") != "local":
            self._warn_local_summary_ignored()
            return None
        summary = cast(dict[str, object], payload)
        run_id = summary.get("run_id")
        if not isinstance(run_id, str) or not run_id:
            return None
        if self._load_state().last_local_collection_run_id == run_id:
            return None
        return summary

    @staticmethod
    def _warn_local_summary_ignored() -> None:
        log_event(
            "WARNING",
            "Ignoring {key}: it is unreadable, not a JSON object, or not a local summary",
            component="posting_lifecycle",
            event="local_summary_ignored",
            key=LOCAL_COLLECTION_KEY,
        )

    def _load_latest_collection(self) -> Mapping[str, object]:
        payload = self.gold_storage.load("collection/latest")
        if not isinstance(payload, dict):
            raise TypeError("Latest collection summary must be a JSON object")
        return cast(dict[str, object], payload)

    def _persist(
        self, state: LifecycleState, result: LifecycleResult, *, local: bool = False
    ) -> dict[str, Path]:
        paths = {
            "state": self.gold_storage.path_for("lifecycle/state", ".json"),
            "run": self.gold_storage.path_for(
                f"lifecycle/runs/{result.collection_run_id}", ".json"
            ),
        }
        if not local:
            paths["latest"] = self.gold_storage.path_for("lifecycle/latest", ".json")
            paths["summary"] = self.gold_storage.path_for("lifecycle/summary", ".json")
        report = replace(result, output_paths=paths).summary()
        state_path = self.gold_storage.save("lifecycle/state", state.model_dump(mode="json"))
        run_path = self.gold_storage.save(f"lifecycle/runs/{result.collection_run_id}", report)
        if local:
            if state_path is None or run_path is None:
                raise RuntimeError("Gold storage did not return lifecycle output paths")
            return paths
        latest_path = self.gold_storage.save("lifecycle/latest", report)
        employer_events = Counter(event.employer for event in result.events)
        summary_path = self.gold_storage.save(
            "lifecycle/summary",
            {
                "generated_at": result.observed_at.isoformat(),
                "collection_run_id": result.collection_run_id,
                "tracked_postings": result.tracked_postings,
                "current_counts": result.current_counts,
                "latest_event_counts": result.event_counts,
                "employer_activity": [
                    {"employer": employer, "events": count}
                    for employer, count in employer_events.most_common()
                ],
            },
        )
        saved_paths = [state_path, run_path, latest_path, summary_path]
        if any(path is None for path in saved_paths):
            raise RuntimeError("Gold storage did not return lifecycle output paths")
        return paths

    @staticmethod
    def _event(
        event_type: LifecycleEventType,
        entry: LifecycleEntry,
        detected_at: datetime,
        collection_run_id: str,
        *,
        previous_status: LifecycleStatus | None,
        current_status: LifecycleStatus | None = None,
        previous_content_hash: str | None = None,
        current_content_hash: str | None = None,
    ) -> LifecycleEvent:
        return LifecycleEvent(
            event_type=event_type,
            detected_at=detected_at,
            collection_run_id=collection_run_id,
            target_name=entry.target_name,
            source_name=entry.source_name,
            source_reference=entry.source_reference,
            job_id=entry.job_id,
            title=entry.title,
            employer=entry.employer,
            previous_status=previous_status,
            current_status=current_status or entry.status,
            previous_content_hash=previous_content_hash,
            current_content_hash=current_content_hash or entry.content_hash,
        )

    @staticmethod
    def _entry_key(target_name: str, reference: str) -> str:
        return stable_json_hash({"target_name": target_name, "reference": reference})

    @staticmethod
    def _silver_key(posting: JobPosting) -> str:
        return f"{posting.source.name}/{posting.metadata.job_id}"

    @staticmethod
    def _current_counts(state: LifecycleState) -> dict[str, int]:
        counts = Counter(entry.status.value for entry in state.entries.values())
        return {status.value: counts[status.value] for status in LifecycleStatus}

    @staticmethod
    def _required_string(summary: Mapping[str, object], key: str) -> str:
        value = summary.get(key)
        if not isinstance(value, str) or not value:
            raise ValueError(f"Collection summary requires {key}")
        return value

    @staticmethod
    def _parse_datetime(value: object) -> datetime:
        if not isinstance(value, str):
            raise ValueError("Collection summary requires finished_at")
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


__all__ = ["LifecycleResult", "PostingLifecycleRunner"]
