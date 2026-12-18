"""Configurable, deduplicated multi-query candidate collection."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx

from extractors.base_extractor import (
    BaseExtractor,
    BudgetStopped,
    ExtractionResult,
    SearchRequest,
    is_not_found,
    is_rate_limited,
)
from extractors.registry import ExtractorRegistry
from pipeline.board_health import (
    BOARD_HEALTH_KEY,
    LOCAL_BOARD_HEALTH_KEY,
    BoardHealth,
    BoardStatus,
)
from storage import GoldStorage
from utils.config import CandidateQueryConfig, Config, WatchlistBudgetConfig
from utils.logger import log_event

# Per-reference target fields kept in ``collection/latest`` but not in archived runs.
_REFERENCE_LISTS = frozenset({"discovered_references", "observations"})


def _number(value: float) -> str:
    """Format a config number for a message: ``95`` rather than ``95.0``."""
    return f"{value:g}"


def _run_budget_reason(config: WatchlistBudgetConfig) -> str:
    """Return the reason recorded when the watchlist run budget has passed."""
    return f"watchlist run budget of {_number(config.stop_after_minutes)} minutes reached"


# Where the local run saves its summary; the next local run reads ``deferred_targets`` there.
_LOCAL_LATEST_KEY = "collection/local/latest"


def _local_run_budget_reason(minutes: float) -> str:
    """Return the reason recorded when the local run's time cap has passed."""
    return f"local run budget of {_number(minutes)} minutes reached"


def _throttle_reason(config: WatchlistBudgetConfig) -> str:
    """Return the reason recorded when a target hit the throttled-request streak."""
    return f"{config.throttled_request_limit} throttled requests in a row"


class _WatchlistBudget:
    """Stop rule for one watchlist-only target: run deadline, target time, throttling.

    Called before each search and each fetch; returns why the target must stop, or None.
    Once it has returned a reason it keeps returning it, so a target that stopped never
    starts again within the run.
    """

    def __init__(
        self,
        config: WatchlistBudgetConfig,
        clock: Callable[[], float],
        run_started: float,
        extractor: BaseExtractor,
        *,
        clock_limits: bool = True,
        local_run_minutes: float | None = None,
    ) -> None:
        self.config = config
        # False in the local run: the watchlist run deadline and per-target minutes do not
        # apply, only the throttled-request streak and the local run cap do.
        self.clock_limits = clock_limits
        # The local run's own cap (``local_collection.stop_after_minutes``); None: no cap.
        self.local_run_minutes = local_run_minutes
        self.clock = clock
        self.run_started = run_started
        self.target_started = clock()
        self.extractor = extractor
        self.reason: str | None = None

    def __call__(self) -> str | None:
        if self.reason is None:
            self.reason = self._reason()
        return self.reason

    def _reason(self) -> str | None:
        if self.clock_limits:
            now = self.clock()
            if now - self.run_started >= self.config.stop_after_minutes * 60:
                return _run_budget_reason(self.config)
            if now - self.target_started >= self.config.target_minutes * 60:
                return (
                    f"watchlist target budget of {_number(self.config.target_minutes)} "
                    "minutes reached"
                )
        elif (
            self.local_run_minutes is not None
            and self.clock() - self.run_started >= self.local_run_minutes * 60
        ):
            return _local_run_budget_reason(self.local_run_minutes)
        if self.extractor.throttled_streak >= self.config.throttled_request_limit:
            return _throttle_reason(self.config)
        return None


@dataclass(frozen=True)
class CandidateQueryOutcome:
    """Search result for one query against one configured target."""

    query_name: str
    query: str
    location: str | None
    references_found: int
    new_references: int
    error: str | None = None
    skipped: bool = False

    @property
    def succeeded(self) -> bool:
        """Return whether the source search completed."""
        return self.error is None

    def summary(self) -> dict[str, object]:
        """Return a JSON-serializable query outcome."""
        return {
            "query_name": self.query_name,
            "query": self.query,
            "location": self.location,
            "succeeded": self.succeeded,
            "skipped": self.skipped,
            "references_found": self.references_found,
            "new_references": self.new_references,
            "error": self.error,
        }


@dataclass(frozen=True)
class CandidateTargetOutcome:
    """Multi-query collection outcome for one extractor target."""

    target_name: str
    source_name: str
    references_discovered: int
    references_selected: int
    discovered_references: list[str] = field(default_factory=list)
    queries: list[CandidateQueryOutcome] = field(default_factory=list)
    result: ExtractionResult | None = None
    error: str | None = None
    # The board answered 404 (every failed search, or the target-level error, was a 404).
    not_found: bool = False
    # Skipped without a request because board health disabled the target.
    disabled: bool = False
    # A watchlist-only target not started (or with every search cut) because the watchlist
    # run budget was spent; not attempted, not failed, and no board-health record.
    budget_skipped: bool = False
    # Why the watchlist budget cut this target's searches or fetches (None when it did not).
    budget_stop: str | None = None
    # The target's only reason to be collected is the private watchlist (the registry says
    # so); its failures are reported apart from the market's.
    watchlist_only: bool = False
    # ``census`` boards list every posting; ``queried`` targets answer the role queries.
    collection_mode: str = "queried"
    # A census board listed more postings than the cap, so only the first by reference stay.
    capped: bool = False
    # The run searched the whole board (census) or every enabled market query (no --query
    # subset), so its evidence covers every entry of the target, whatever query set
    # recorded it (the private watchlist queries can change between runs).
    full_scope: bool = False

    @property
    def succeeded(self) -> bool:
        """Return whether target construction and detail collection completed."""
        return self.result is not None and self.error is None

    @property
    def outcome(self) -> str:
        """Return ``succeeded``, ``failed``, ``skipped: disabled`` or ``skipped: budget``."""
        if self.disabled:
            return "skipped: disabled"
        if self.budget_skipped:
            return "skipped: budget"
        return "succeeded" if self.succeeded else "failed"

    @property
    def board_attempted(self) -> bool:
        """Return whether board health records this outcome as an attempt.

        Skipped targets (disabled, or budget-skipped) were never asked. Neither was a target
        the watchlist budget stopped before any search or listing answered: what it sent
        failed or was cut, so the board gave no answer to judge. A budget-stopped target
        whose searches answered is a normal attempt (a success, empty when it found nothing).
        """
        if self.disabled or self.budget_skipped:
            return False
        return not (self.budget_stop and not any(query.succeeded for query in self.queries))

    @property
    def board_status(self) -> BoardStatus:
        """Return the board-health status this attempt records."""
        if self.succeeded:
            return "ok"
        return "not_found" if self.not_found else "error"

    def summary(self) -> dict[str, object]:
        """Return a JSON-serializable target outcome."""
        observations = []
        if self.result is not None:
            observations = [
                {
                    "reference": reference,
                    "job_id": posting.metadata.job_id,
                    "external_id": posting.source.external_id,
                }
                for reference, posting in zip(
                    self.result.successful_references,
                    self.result.postings,
                    strict=True,
                )
            ]
        return {
            "target": self.target_name,
            "source": self.source_name,
            "outcome": self.outcome,
            "succeeded": self.succeeded,
            "not_found": self.not_found,
            "collection_mode": self.collection_mode,
            "capped": self.capped,
            "full_scope": self.full_scope,
            "references_discovered": self.references_discovered,
            "references_selected": self.references_selected,
            "discovered_references": self.discovered_references,
            "observations": observations,
            "postings_extracted": self.result.succeeded if self.result else 0,
            "posting_failures": self.result.failed if self.result else 0,
            "postings_skipped": self.result.skipped if self.result else 0,
            "raw_records_saved": self.result.raw_records_saved if self.result else 0,
            "queries": [query.summary() for query in self.queries],
            "error": self.error,
            "budget_stop": self.budget_stop,
            "watchlist_only": self.watchlist_only,
        }


def _failed_operations(operations: dict[str, Any]) -> int:
    """Return failed target, search and detail operations in an operations block."""
    return int(
        operations["targets_failed"]
        + operations["search_failures"]
        + operations["posting_failures"]
    )


def _operations(outcomes: Iterable[CandidateTargetOutcome]) -> dict[str, Any]:
    """Return operation counts and the failure rate over one group of target outcomes.

    Skipped searches and skipped detail fetches were never sent, so they count as neither
    attempts nor failures; disabled and budget-skipped targets are not attempted.
    """
    group = list(outcomes)
    results = [outcome.result for outcome in group if outcome.result is not None]
    queries = [query for outcome in group for query in outcome.queries]
    attempted_targets = [
        outcome for outcome in group if not outcome.disabled and not outcome.budget_skipped
    ]
    targets_failed = sum(not outcome.succeeded for outcome in attempted_targets)
    search_attempts = sum(not query.skipped for query in queries)
    search_failures = sum(not query.succeeded and not query.skipped for query in queries)
    references_selected = sum(outcome.references_selected for outcome in group)
    posting_failures = sum(result.failed for result in results)
    postings_skipped = sum(result.skipped for result in results)
    failed = targets_failed + search_failures + posting_failures
    attempted = len(attempted_targets) + search_attempts + references_selected - postings_skipped
    return {
        "targets_attempted": len(attempted_targets),
        "targets_failed": targets_failed,
        "targets_skipped_budget": sum(outcome.budget_skipped for outcome in group),
        "search_attempts": search_attempts,
        "search_failures": search_failures,
        "searches_skipped": sum(query.skipped for query in queries),
        "references_selected": references_selected,
        "postings_extracted": sum(result.succeeded for result in results),
        "posting_failures": posting_failures,
        "postings_skipped": postings_skipped,
        "extraction_failure_rate": round(failed / attempted, 4) if attempted else 0.0,
    }


@dataclass(frozen=True)
class CandidateCollectionResult:
    """Aggregate result for one configured candidate collection run."""

    run_id: str
    profile_name: str
    started_at: datetime
    finished_at: datetime
    per_target_limit: int
    per_target_limits: dict[str, int]
    query_names: list[str]
    outcomes: list[CandidateTargetOutcome]
    output_paths: dict[str, Path] = field(default_factory=dict)
    # Probe-only targets this run skipped because their weekly probe was not due.
    disabled_targets: list[str] = field(default_factory=list)
    # Log names of the probe-only targets this run asked (their weekly probe).
    probed_targets: list[str] = field(default_factory=list)
    # Board state of every target of this run: counts per state, the targets' log names
    # (watchlist-only targets as ``watchlist#<hash>``) and the revived ones, see
    # ``BoardHealth.states_block``.
    board_states: dict[str, object] = field(default_factory=dict)
    # Log names of local targets this run left to the laptop run (never attempted here).
    local_targets: list[str] = field(default_factory=list)
    # Requests per minute the local run used for every extractor; None outside local mode.
    request_rate_per_minute: int | None = None
    # Cool-downs the local run waited after a target stopped on the throttled streak, and the
    # configured minutes of each; the minutes are None outside local mode.
    throttle_cooldowns: int = 0
    throttle_cooldown_minutes: int | None = None
    # The local run's time cap in minutes (None: no cap, or not a local run).
    local_run_budget_minutes: float | None = None
    # Earlier deferred targets a --target subset run did not select; they stay deferred.
    carried_deferred: list[str] = field(default_factory=list)
    # "market" for the GitHub run, "local" for the laptop run of local targets.
    mode: str = "market"

    @property
    def targets_attempted(self) -> int:
        """Return configured targets attempted (disabled and budget-skipped ones are not)."""
        return sum(not outcome.disabled and not outcome.budget_skipped for outcome in self.outcomes)

    @property
    def targets_failed(self) -> int:
        """Return targets that failed construction or detail collection."""
        return sum(
            not outcome.succeeded and not outcome.disabled and not outcome.budget_skipped
            for outcome in self.outcomes
        )

    @property
    def targets_skipped_disabled(self) -> int:
        """Return targets skipped because board health disabled them."""
        return sum(outcome.disabled for outcome in self.outcomes)

    @property
    def budget_skipped_targets(self) -> list[str]:
        """Return watchlist-only targets the run budget kept from being collected."""
        return [outcome.target_name for outcome in self.outcomes if outcome.budget_skipped]

    @property
    def deferred_targets(self) -> list[str]:
        """Return local targets the local run cap kept from starting or stopped mid-way.

        The next local run starts with them, in this order (see ``run``). Earlier deferred
        targets a ``--target`` subset run did not select follow, so they keep their place.
        """
        cut: list[str] = []
        if self.local_run_budget_minutes is not None:
            reason = _local_run_budget_reason(self.local_run_budget_minutes)
            cut = [
                outcome.target_name for outcome in self.outcomes if outcome.budget_stop == reason
            ]
        return [*cut, *(name for name in self.carried_deferred if name not in cut)]

    @property
    def capped_targets(self) -> list[str]:
        """Return census targets that listed more postings than the cap."""
        return [outcome.target_name for outcome in self.outcomes if outcome.capped]

    @property
    def search_attempts(self) -> int:
        """Return query-target searches attempted (skipped searches were never sent)."""
        return sum(not query.skipped for outcome in self.outcomes for query in outcome.queries)

    @property
    def search_failures(self) -> int:
        """Return attempted query-target searches that failed."""
        return sum(
            not query.succeeded and not query.skipped
            for outcome in self.outcomes
            for query in outcome.queries
        )

    @property
    def searches_skipped(self) -> int:
        """Return searches not sent (the target kept answering 429, or its budget ran out)."""
        return sum(query.skipped for outcome in self.outcomes for query in outcome.queries)

    @property
    def references_discovered(self) -> int:
        """Return unique references discovered within each target."""
        return sum(outcome.references_discovered for outcome in self.outcomes)

    @property
    def references_selected(self) -> int:
        """Return references retained after per-target caps."""
        return sum(outcome.references_selected for outcome in self.outcomes)

    @property
    def postings_extracted(self) -> int:
        """Return references fetched and parsed successfully."""
        return sum(
            outcome.result.succeeded for outcome in self.outcomes if outcome.result is not None
        )

    @property
    def posting_failures(self) -> int:
        """Return selected references that failed fetch or parsing."""
        return sum(outcome.result.failed for outcome in self.outcomes if outcome.result is not None)

    @property
    def postings_skipped(self) -> int:
        """Return selected references not fetched because their target kept answering 429."""
        return sum(
            outcome.result.skipped for outcome in self.outcomes if outcome.result is not None
        )

    @property
    def raw_records_saved(self) -> int:
        """Return new immutable Bronze versions written."""
        return sum(
            outcome.result.raw_records_saved
            for outcome in self.outcomes
            if outcome.result is not None
        )

    @property
    def unique_postings(self) -> int:
        """Return distinct canonical job identifiers across all targets."""
        return len(
            {
                posting.metadata.job_id
                for outcome in self.outcomes
                if outcome.result is not None
                for posting in outcome.result.postings
            }
        )

    @property
    def extraction_failure_rate(self) -> float:
        """Return the market's failed target, search, and detail operations as a share.

        Watchlist-only targets are reported apart (``watchlist_operations``), so a throttled
        private board cannot fail the run or the data-quality gate.
        """
        return float(self.market_operations["extraction_failure_rate"])

    @property
    def market_operations(self) -> dict[str, Any]:
        """Return operation counts over targets that are not watchlist-only."""
        return _operations(outcome for outcome in self.outcomes if not outcome.watchlist_only)

    @property
    def watchlist_operations(self) -> dict[str, Any]:
        """Return operation counts over watchlist-only targets."""
        return _operations(outcome for outcome in self.outcomes if outcome.watchlist_only)

    def summary(self) -> dict[str, object]:
        """Return a persisted operational collection summary."""
        rate = (
            {"request_rate_per_minute": self.request_rate_per_minute}
            if self.request_rate_per_minute is not None
            else {}
        )
        cooldown = (
            {
                "throttle_cooldowns": self.throttle_cooldowns,
                "throttle_cooldown_minutes": self.throttle_cooldown_minutes,
            }
            if self.throttle_cooldown_minutes is not None
            else {}
        )
        local_budget = (
            {
                "local_run_budget_minutes": self.local_run_budget_minutes,
                "deferred_targets": self.deferred_targets,
            }
            if self.mode == "local"
            else {}
        )
        return {
            "mode": self.mode,
            **rate,
            **cooldown,
            **local_budget,
            "run_id": self.run_id,
            "profile_name": self.profile_name,
            "started_at": self.started_at.isoformat(),
            "finished_at": self.finished_at.isoformat(),
            "per_target_limit": self.per_target_limit,
            "per_target_limits": self.per_target_limits,
            "query_names": self.query_names,
            "targets_attempted": self.targets_attempted,
            "targets_succeeded": self.targets_attempted - self.targets_failed,
            "targets_failed": self.targets_failed,
            "targets_skipped_disabled": self.targets_skipped_disabled,
            "disabled_targets": self.disabled_targets,
            "probed_targets": self.probed_targets,
            "board_states": self.board_states,
            "budget_skipped_targets": self.budget_skipped_targets,
            "local_targets": self.local_targets,
            "capped_targets": self.capped_targets,
            "search_attempts": self.search_attempts,
            "search_failures": self.search_failures,
            "searches_skipped": self.searches_skipped,
            "references_discovered": self.references_discovered,
            "references_selected": self.references_selected,
            "postings_extracted": self.postings_extracted,
            "unique_postings": self.unique_postings,
            "posting_failures": self.posting_failures,
            "postings_skipped": self.postings_skipped,
            "raw_records_saved": self.raw_records_saved,
            "extraction_failure_rate": self.extraction_failure_rate,
            "market_operations": self.market_operations,
            "watchlist_operations": self.watchlist_operations,
            "targets": [outcome.summary() for outcome in self.outcomes],
        }


class CandidateCollectionRunner:
    """Search configured role queries and fetch each target reference once."""

    def __init__(
        self,
        registry: ExtractorRegistry | None = None,
        *,
        gold_storage: GoldStorage | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        """Initialize shared configuration, extractors, and operational storage.

        ``clock`` (seconds) times the watchlist run and target budgets. ``sleep`` (seconds)
        waits out the local run's cool-down after a throttled target. ``now`` gives the run's
        start and finish times; the start's date is the run date board health records.
        """
        self.registry = registry or ExtractorRegistry()
        self.config: Config = self.registry.config
        self.profile = self.config.collection
        self.gold_storage = gold_storage or GoldStorage(self.config.settings.paths.gold_dir)
        self.clock = clock
        self.sleep = sleep
        self.now = now

    def run(
        self,
        *,
        query_names: list[str] | None = None,
        target_names: list[str] | None = None,
        per_target_limit: int | None = None,
        client: httpx.Client | None = None,
        run_id: str | None = None,
        local: bool = False,
    ) -> CandidateCollectionResult:
        """Run selected profile queries with per-target union deduplication.

        Local targets (watchlist-only targets of ``local_collection.sources``) are collected
        only by the local run; otherwise they are left out and listed under ``local_targets``.
        """
        active_run_id = run_id or uuid4().hex
        started_at = self.now()
        run_date = started_at.date()
        run_started = self.clock()
        queries = self._selected_queries(query_names)
        full_scope = {query.name for query in queries} == {
            query.name for query in self._selected_queries(None)
        }
        if local:
            selected = self._selected_local_targets(target_names)
            local_targets = []
        else:
            selected = self._selected_targets(target_names)
            local_targets = sorted(
                self.registry.log_name(name) for name in selected if self.registry.is_local(name)
            )
            selected = [name for name in selected if not self.registry.is_local(name)]
        health = BoardHealth(
            self.gold_storage,
            settings=self.profile.board_status,
            key=LOCAL_BOARD_HEALTH_KEY if local else BOARD_HEALTH_KEY,
        )
        probe_only = {name for name in selected if self._probe_only(health, name)}
        targets = self._probes_after_market(self._ordered_targets(selected, run_date), probe_only)
        previous_deferred = self._previous_deferred() if local else []
        targets = self._deferred_first(targets, previous_deferred)
        request_rate = self.profile.local_collection.rate_limit_per_minute if local else None
        cooldown_minutes = (
            self.profile.local_collection.throttle_cooldown_minutes if local else None
        )
        local_run_minutes = self.profile.local_collection.stop_after_minutes if local else None
        cooldowns = 0
        queried_limit = per_target_limit or self.profile.per_target_limit.queried
        census_limit = per_target_limit or self.profile.per_target_limit.census
        limit = queried_limit
        if min(queried_limit, census_limit) < 1:
            raise ValueError("per_target_limit must be greater than zero")

        log_event(
            "INFO",
            "Starting candidate collection for {targets} targets and {queries} queries",
            component="candidate_collection",
            event="candidate_collection_started",
            run_id=active_run_id,
            targets=len(targets),
            queries=len(queries),
        )

        outcomes: list[CandidateTargetOutcome] = []
        probed: list[str] = []
        revived: set[str] = set()
        for index, target in enumerate(targets):
            added_on = self.registry.target(target).added_on
            dead_since = self.registry.target(target).dead_since
            watchlist_only = self.registry.is_watchlist_only(target)
            probe = target in probe_only
            if probe and not health.probe_due(target, run_date):
                outcomes.append(
                    replace(
                        self._disabled_outcome(target, active_run_id),
                        watchlist_only=watchlist_only,
                    )
                )
                continue
            if watchlist_only and not local and self._run_budget_spent(run_started):
                outcomes.append(
                    replace(
                        self._budget_skipped_outcome(
                            target, active_run_id, _run_budget_reason(self.profile.watchlist_budget)
                        ),
                        watchlist_only=watchlist_only,
                    )
                )
                continue
            if (
                local_run_minutes is not None
                and self._minutes_left(run_started, local_run_minutes) <= 0
            ):
                outcomes.append(
                    replace(
                        self._budget_skipped_outcome(
                            target, active_run_id, _local_run_budget_reason(local_run_minutes)
                        ),
                        watchlist_only=watchlist_only,
                    )
                )
                continue
            target_limit = census_limit if self._is_census(target) else queried_limit
            before = health.state(target, run_date, dead_since)
            outcome = self._collect_target(
                target,
                queries,
                target_limit,
                client,
                active_run_id,
                full_scope=full_scope,
                run_started=run_started if watchlist_only else None,
                clock_limits=not local,
                local_run_minutes=local_run_minutes,
                request_rate=request_rate,
                probe=probe,
            )
            outcome = replace(outcome, watchlist_only=watchlist_only)
            # A budget-skipped outcome, or one the budget stopped before any search answered,
            # gives no answer to judge, so board health records nothing.
            if outcome.board_attempted:
                if probe:
                    probed.append(self.registry.log_name(target))
                entry = health.record(
                    target,
                    outcome.board_status,
                    added_on,
                    run_date,
                    references_found=outcome.references_discovered,
                )
                if (
                    outcome.board_status == "not_found"
                    and entry.consecutive_404s == self.profile.board_status.dead_after_404_runs
                ):
                    log_event(
                        "WARNING",
                        "Target {target} is a dead candidate after {count} runs answering 404; "
                        "probed weekly from now on",
                        component="candidate_collection",
                        event="candidate_target_disabled",
                        run_id=active_run_id,
                        target=self.registry.log_name(target),
                        count=entry.consecutive_404s,
                    )
                if (probe or before in ("dead", "dead_candidate")) and health.state(
                    target, run_date, dead_since
                ) == "ok":
                    revived.add(target)
                    log_event(
                        "WARNING",
                        "Target {target} revived: back to ok from {previous_state}",
                        component="candidate_collection",
                        event="candidate_target_revived",
                        run_id=active_run_id,
                        target=self.registry.log_name(target),
                        previous_state=before,
                    )
            outcomes.append(outcome)
            if (
                cooldown_minutes
                and outcome.budget_stop == _throttle_reason(self.profile.watchlist_budget)
                and any(
                    name not in probe_only or health.probe_due(name, run_date)
                    for name in targets[index + 1 :]
                )
            ):
                # Workday throttles the laptop's address across employers for a while, so a
                # board started at once would be cut too (2026-12-08 run). No wait when the
                # local run cap would pass during it: no target could start afterwards.
                if (
                    local_run_minutes is not None
                    and self._minutes_left(run_started, local_run_minutes) <= cooldown_minutes
                ):
                    continue
                log_event(
                    "WARNING",
                    "Throttled target {target}: waiting {minutes} minutes before the next",
                    component="candidate_collection",
                    event="local_throttle_cooldown",
                    run_id=active_run_id,
                    target=self.registry.log_name(target),
                    minutes=cooldown_minutes,
                )
                self.sleep(cooldown_minutes * 60)
                cooldowns += 1
        health.save()
        result = CandidateCollectionResult(
            run_id=active_run_id,
            profile_name=self.profile.profile_name,
            started_at=started_at,
            finished_at=self.now(),
            per_target_limit=limit,
            per_target_limits={"census": census_limit, "queried": queried_limit},
            query_names=[query.name for query in queries],
            outcomes=outcomes,
            disabled_targets=[outcome.target_name for outcome in outcomes if outcome.disabled],
            probed_targets=probed,
            board_states=health.states_block(
                targets,
                run_date,
                lambda name: self.registry.target(name).dead_since,
                self.registry.log_name,
                revived=revived,
            ),
            local_targets=local_targets,
            mode="local" if local else "market",
            request_rate_per_minute=request_rate,
            throttle_cooldowns=cooldowns,
            throttle_cooldown_minutes=cooldown_minutes,
            local_run_budget_minutes=local_run_minutes,
            # A --target subset run keeps the earlier deferred targets it did not select.
            carried_deferred=[name for name in previous_deferred if name not in selected],
        )
        summary = result.summary()
        # ``latest`` keeps the per-reference evidence lifecycle reads; the archived run keeps
        # counts only, so storage grows with runs rather than with postings.
        prefix = "collection/local" if local else "collection"
        run_path = self.gold_storage.save(
            f"{prefix}/runs/{active_run_id}", self._without_references(summary)
        )
        latest_path = self.gold_storage.save(f"{prefix}/latest", summary)
        if run_path is None or latest_path is None:
            raise RuntimeError("Gold storage did not return candidate collection paths")
        result = replace(
            result,
            output_paths={"run": run_path, "latest": latest_path},
        )

        log_event(
            "SUCCESS" if result.extraction_failure_rate == 0 else "WARNING",
            "Candidate collection finished: {postings} postings, "
            "{failed} failed market operations, {watchlist_failed} failed watchlist operations",
            component="candidate_collection",
            event="candidate_collection_finished",
            run_id=active_run_id,
            postings=result.postings_extracted,
            failed=_failed_operations(result.market_operations),
            watchlist_failed=_failed_operations(result.watchlist_operations),
        )
        return result

    def _probe_only(self, health: BoardHealth, target_name: str) -> bool:
        """Return whether a target is asked only by its weekly probe (see ``BoardHealth``)."""
        target = self.registry.target(target_name)
        return health.probe_only(target_name, target.added_on, target.dead_since)

    def _probes_after_market(self, targets: list[str], probe_only: set[str]) -> list[str]:
        """Move probe-only market targets after the other market targets, keeping each order.

        They still run before every watchlist-only target, so the watchlist budget never cuts
        them; probe-only watchlist targets keep their place in the watchlist groups.
        """
        market = [name for name in targets if not self.registry.is_watchlist_only(name)]
        watchlist = [name for name in targets if self.registry.is_watchlist_only(name)]
        return (
            [name for name in market if name not in probe_only]
            + [name for name in market if name in probe_only]
            + watchlist
        )

    def _disabled_outcome(self, target_name: str, run_id: str) -> CandidateTargetOutcome:
        target = self.registry.target(target_name)
        log_event(
            "WARNING",
            "Skipping target {target}: waiting for its weekly probe (dead or answering 404)",
            component="candidate_collection",
            event="candidate_target_skipped_disabled",
            source=target.source,
            run_id=run_id,
            target=self.registry.log_name(target_name),
        )
        return CandidateTargetOutcome(
            target_name=target_name,
            source_name=target.source,
            references_discovered=0,
            references_selected=0,
            disabled=True,
        )

    def _ordered_targets(self, targets: list[str], run_date: date) -> list[str]:
        """Order targets: market first, then census watchlist boards, then queried ones.

        Market targets keep their order and always run first, so the watchlist budget can
        only ever cut watchlist-only targets. Census watchlist boards (Greenhouse, Lever,
        Ashby) cost one listing request, so they come before queried boards (Workday,
        Phenom, NextEra): a slow, throttled queried board must never push them past the
        run budget. Each group rotates by the run date on its own, so a different target
        runs last (and is the first to be cut) each day.
        """
        market = [name for name in targets if not self.registry.is_watchlist_only(name)]
        watchlist = [name for name in targets if self.registry.is_watchlist_only(name)]
        census = [name for name in watchlist if self._is_census(name)]
        queried = [name for name in watchlist if not self._is_census(name)]
        return market + self._rotated(census, run_date) + self._rotated(queried, run_date)

    @staticmethod
    def _rotated(group: list[str], run_date: date) -> list[str]:
        """Return the group rotated by the run date's ordinal."""
        if not group:
            return group
        shift = run_date.toordinal() % len(group)
        return group[shift:] + group[:shift]

    def _previous_deferred(self) -> list[str]:
        """Return the previous local run's ``deferred_targets`` (``collection/local/latest``).

        A missing summary, or an older one without the key, gives an empty list.
        """
        if not self.gold_storage.exists(_LOCAL_LATEST_KEY):
            return []
        previous = self.gold_storage.load(_LOCAL_LATEST_KEY)
        deferred = previous.get("deferred_targets") if isinstance(previous, dict) else None
        if not isinstance(deferred, list):
            return []
        return list(dict.fromkeys(name for name in deferred if isinstance(name, str)))

    @staticmethod
    def _deferred_first(targets: list[str], deferred: list[str]) -> list[str]:
        """Move the targets the previous local run's cap cut to the front, in that run's order.

        So a board the cap cut yesterday is not cut again today. Names not selected now are
        left out of the order (a subset run carries them over in its summary).
        """
        first = [name for name in deferred if name in targets]
        return first + [name for name in targets if name not in first]

    def _minutes_left(self, run_started: float, minutes: float) -> float:
        """Return the minutes left before a cap of ``minutes`` since the run started."""
        return minutes - (self.clock() - run_started) / 60

    def _run_budget_spent(self, run_started: float) -> bool:
        """Return whether the watchlist run budget has passed since collection started."""
        budget = self.profile.watchlist_budget
        return self.clock() - run_started >= budget.stop_after_minutes * 60

    def _budget_skipped_outcome(
        self, target_name: str, run_id: str, reason: str
    ) -> CandidateTargetOutcome:
        target = self.registry.target(target_name)
        log_event(
            "WARNING",
            "Skipping target {target}: {reason}",
            component="candidate_collection",
            event="candidate_target_skipped_budget",
            source=target.source,
            run_id=run_id,
            target=self.registry.log_name(target_name),
            reason=reason,
        )
        return CandidateTargetOutcome(
            target_name=target_name,
            source_name=target.source,
            references_discovered=0,
            references_selected=0,
            budget_skipped=True,
            budget_stop=reason,
        )

    def _log_budget_stop(
        self, target_name: str, source_name: str, run_id: str, reason: str
    ) -> None:
        log_event(
            "WARNING",
            "Watchlist budget stopped target {target}: {reason}",
            component="candidate_collection",
            event="candidate_target_budget_stop",
            source=source_name,
            run_id=run_id,
            target=self.registry.log_name(target_name),
            reason=reason,
        )

    @staticmethod
    def _without_references(summary: dict[str, object]) -> dict[str, object]:
        """Return a summary copy whose targets drop the per-reference lists."""
        targets = summary.get("targets")
        slim = [
            {key: value for key, value in target.items() if key not in _REFERENCE_LISTS}
            for target in targets  # type: ignore[attr-defined]
        ]
        return {**summary, "targets": slim}

    def _is_census(self, target_name: str) -> bool:
        """Return whether a target's source lists its whole board instead of answering queries."""
        return self.registry.target(target_name).source in self.profile.census_sources

    def _collect_target(
        self,
        target_name: str,
        queries: list[CandidateQueryConfig],
        limit: int,
        client: httpx.Client | None,
        run_id: str,
        *,
        full_scope: bool = False,
        run_started: float | None = None,
        clock_limits: bool = True,
        local_run_minutes: float | None = None,
        request_rate: int | None = None,
        probe: bool = False,
    ) -> CandidateTargetOutcome:
        """Search and fetch one target; ``run_started`` set applies the watchlist budget.

        A ``probe`` of a queried target sends only the first query the target would run and
        is never full scope; a census probe is the board's normal listing.
        """
        extractor = None
        budget: _WatchlistBudget | None = None
        query_outcomes: list[CandidateQueryOutcome] = []
        references: list[str] = []
        query_reference_sets: list[list[str]] = []
        seen: set[str] = set()
        source_name = "-"
        search_errors: list[Exception] = []
        census = self._is_census(target_name)
        mode = "census" if census else "queried"
        capped = False
        run_full_scope = full_scope
        if probe and not census:
            full_scope = False
        try:
            extractor = self.registry.create(
                target_name, client=client, request_rate_per_minute=request_rate
            )
            source_name = extractor.source_name
            if run_started is not None:
                budget = _WatchlistBudget(
                    self.profile.watchlist_budget,
                    self.clock,
                    run_started,
                    extractor,
                    clock_limits=clock_limits,
                    local_run_minutes=local_run_minutes,
                )
                # Also checked before every HTTP attempt, so a paginated search or a slow
                # retry stops mid-request; market targets never get this hook.
                extractor.request_stop = budget
            if census:
                try:
                    found = extractor.search_jobs("")
                except BudgetStopped as exc:
                    # The budget ran out while the board was being listed: nothing to fetch,
                    # so the target counts as not started, not failed.
                    self._log_budget_stop(target_name, source_name, run_id, exc.reason)
                    return CandidateTargetOutcome(
                        target_name=target_name,
                        source_name=source_name,
                        references_discovered=0,
                        references_selected=0,
                        queries=[
                            CandidateQueryOutcome(
                                "census", "", None, 0, 0, f"Skipped: {exc.reason}", skipped=True
                            )
                        ],
                        collection_mode=mode,
                        full_scope=True,
                        budget_skipped=True,
                        budget_stop=exc.reason,
                    )
                except Exception as exc:
                    search_errors.append(exc)
                    query_outcomes.append(CandidateQueryOutcome("census", "", None, 0, 0, str(exc)))
                    log_event(
                        "ERROR",
                        "Candidate query {query} failed for {target}: {error}",
                        component="candidate_collection",
                        event="candidate_query_failed",
                        source=source_name,
                        run_id=run_id,
                        query="census",
                        target=self.registry.log_name(target_name),
                        error=self.registry.log_error(target_name, exc),
                    )
                    raise
                # Sorted, so which postings a capped board keeps does not depend on the order
                # the board lists them in.
                references = sorted(set(found))
                query_outcomes.append(
                    CandidateQueryOutcome("census", "", None, len(found), len(references))
                )
                selected = references[:limit]
                capped = len(references) > limit
                if capped:
                    log_event(
                        "WARNING",
                        "Census cap hit for {target}: {found} postings listed, {cap} kept",
                        component="candidate_collection",
                        event="candidate_census_capped",
                        source=source_name,
                        run_id=run_id,
                        target=self.registry.log_name(target_name),
                        found=len(references),
                        cap=limit,
                    )
                request = SearchRequest(
                    query=f"census:{self.profile.profile_name}",
                    filters={"query_names": ["census"]},
                )
                extraction = extractor.extract_references(
                    request, selected, preserve_raw=True, stop=budget
                )
                budget_stop = budget.reason if budget is not None else None
                if budget_stop is not None:
                    self._log_budget_stop(target_name, source_name, run_id, budget_stop)
                return CandidateTargetOutcome(
                    target_name=target_name,
                    source_name=source_name,
                    references_discovered=len(references),
                    references_selected=len(selected),
                    discovered_references=references,
                    queries=query_outcomes,
                    result=extraction,
                    collection_mode=mode,
                    capped=capped,
                    full_scope=True,
                    budget_stop=budget_stop,
                )
            applicable = [
                query
                for query in queries
                if not query.targets
                or target_name.casefold() in {name.casefold() for name in query.targets}
            ]
            applicable.extend(self._watchlist_queries(target_name, full_scope=run_full_scope))
            if probe:
                applicable = applicable[:1]
            rate_limit = self.config.settings.scraping.rate_limited_search_limit
            rate_limited_streak = 0
            rate_limited: str | None = None
            for query in applicable:
                stopped = budget() if budget is not None else None
                if stopped is not None:
                    query_reference_sets.append([])
                    query_outcomes.append(
                        CandidateQueryOutcome(
                            query.name,
                            query.query,
                            query.location,
                            0,
                            0,
                            f"Skipped: {stopped}",
                            skipped=True,
                        )
                    )
                    continue
                if rate_limited_streak >= rate_limit:
                    query_reference_sets.append([])
                    query_outcomes.append(
                        CandidateQueryOutcome(
                            query.name,
                            query.query,
                            query.location,
                            0,
                            0,
                            f"Skipped: target rate limited {rate_limited_streak} searches in a "
                            f"row ({rate_limited})",
                            skipped=True,
                        )
                    )
                    continue
                try:
                    found = extractor.search_jobs(query.query, query.location)
                    rate_limited_streak = 0
                    new = [reference for reference in found if reference not in seen]
                    references.extend(new)
                    seen.update(new)
                    query_reference_sets.append(new)
                    query_outcomes.append(
                        CandidateQueryOutcome(
                            query.name,
                            query.query,
                            query.location,
                            len(found),
                            len(new),
                        )
                    )
                except BudgetStopped as exc:
                    # Cut mid-search (e.g. between result pages): skipped, not failed; the
                    # budget keeps its reason, so the remaining searches are skipped too.
                    query_reference_sets.append([])
                    query_outcomes.append(
                        CandidateQueryOutcome(
                            query.name,
                            query.query,
                            query.location,
                            0,
                            0,
                            f"Skipped: {exc.reason}",
                            skipped=True,
                        )
                    )
                except Exception as exc:
                    search_errors.append(exc)
                    if is_rate_limited(exc):
                        # Each failure already waited out the retry backoff; past the limit,
                        # more searches only collect 429s and stretch the run toward its
                        # timeout.
                        rate_limited_streak += 1
                        rate_limited = str(exc).splitlines()[0]
                    else:
                        rate_limited_streak = 0
                    query_reference_sets.append([])
                    query_outcomes.append(
                        CandidateQueryOutcome(
                            query.name,
                            query.query,
                            query.location,
                            0,
                            0,
                            str(exc),
                        )
                    )
                    log_event(
                        "ERROR",
                        "Candidate query {query} failed for {target}: {error}",
                        component="candidate_collection",
                        event="candidate_query_failed",
                        source=source_name,
                        run_id=run_id,
                        query=self.registry.query_log_name(target_name, query.name),
                        target=self.registry.log_name(target_name),
                        error=self.registry.log_error(target_name, exc),
                    )
            if budget is not None and budget.reason is not None:
                self._log_budget_stop(target_name, source_name, run_id, budget.reason)
                if applicable and all(outcome.skipped for outcome in query_outcomes):
                    # The budget cut every search before one was sent: same as not started.
                    return CandidateTargetOutcome(
                        target_name=target_name,
                        source_name=source_name,
                        references_discovered=0,
                        references_selected=0,
                        queries=query_outcomes,
                        collection_mode=mode,
                        full_scope=full_scope,
                        budget_skipped=True,
                        budget_stop=budget.reason,
                    )
            if applicable and all(not outcome.succeeded for outcome in query_outcomes):
                raise RuntimeError("All applicable candidate searches failed")
            selected = self._round_robin_references(query_reference_sets, limit)
            request = SearchRequest(
                query=f"profile:{self.profile.profile_name}",
                filters={"query_names": [query.name for query in applicable]},
            )
            searches_stopped = budget is not None and budget.reason is not None
            extraction = extractor.extract_references(
                request, selected, preserve_raw=True, stop=budget
            )
            budget_stop = budget.reason if budget is not None else None
            if budget_stop is not None and not searches_stopped:
                self._log_budget_stop(target_name, source_name, run_id, budget_stop)
            return CandidateTargetOutcome(
                target_name=target_name,
                source_name=source_name,
                references_discovered=len(references),
                references_selected=len(selected),
                discovered_references=references,
                queries=query_outcomes,
                result=extraction,
                collection_mode=mode,
                full_scope=full_scope,
                budget_stop=budget_stop,
            )
        except Exception as exc:
            # A dead board answers 404 to every search; one 404 among other errors is not that.
            searches_404 = (
                bool(search_errors)
                and not any(query.succeeded for query in query_outcomes)
                and all(is_not_found(error) for error in search_errors)
            )
            return CandidateTargetOutcome(
                target_name=target_name,
                source_name=source_name,
                references_discovered=len(references),
                references_selected=0,
                discovered_references=references,
                queries=query_outcomes,
                error=str(exc),
                not_found=is_not_found(exc) or searches_404,
                collection_mode=mode,
                full_scope=census or full_scope,
                budget_stop=budget.reason if budget is not None else None,
            )
        finally:
            if extractor is not None:
                close = getattr(extractor, "close", None)
                if callable(close):
                    close()

    def _watchlist_queries(
        self, target_name: str, *, full_scope: bool
    ) -> list[CandidateQueryConfig]:
        """Return the private watchlist queries a target also searches (usually none).

        Only a watchlist-only target of a queried source gets them: a public board that is
        also watchlisted does not, so no query outside the market queries ever adds postings
        to a market target. They share the target's cap and 429 rules with the market queries.
        A ``--query-name`` subset run (``full_scope`` False) is a debugging tool and searches
        only the queries it names, so it gets none.
        """
        target = self.registry.target(target_name)
        if (
            not full_scope
            or not self.registry.is_watchlist_only(target_name)
            or target.source not in self.profile.queried_sources
        ):
            return []
        return [query for query in self.registry.watchlist_queries if query.enabled]

    def _selected_queries(self, requested: list[str] | None) -> list[CandidateQueryConfig]:
        enabled = {query.name.casefold(): query for query in self.profile.queries if query.enabled}
        if requested is None:
            return list(enabled.values())
        selected: list[CandidateQueryConfig] = []
        for name in requested:
            query = enabled.get(name.casefold())
            if query is None:
                raise ValueError(f"Unknown or disabled candidate query: {name}")
            if query not in selected:
                selected.append(query)
        if not selected:
            raise ValueError("At least one candidate query must be selected")
        return selected

    def _selected_local_targets(self, requested: list[str] | None) -> list[str]:
        """Return the enabled local targets, narrowed by ``requested``; others are an error."""
        enabled = {name.casefold(): name for name in self.registry.enabled_names}
        local = [name for name in self.registry.enabled_names if self.registry.is_local(name)]
        # Local mode ignores profile.target_names on purpose: it collects every local target.
        if not requested:
            return local
        by_name = {name.casefold(): name for name in local}
        selected: list[str] = []
        for name in requested:
            target = by_name.get(name.casefold())
            if target is None:
                # A known target is named by its log name (watchlist#<hash>); only a name the
                # registry does not know is echoed as typed.
                known = enabled.get(name.casefold())
                shown = self.registry.log_name(known) if known is not None else name
                raise ValueError(f"Not an enabled local candidate target: {shown}")
            if target not in selected:
                selected.append(target)
        return selected

    def _selected_targets(self, requested: list[str] | None) -> list[str]:
        configured = {name.casefold(): name for name in self.registry.enabled_names}
        names = requested if requested is not None else self.profile.target_names
        if not names:
            return self.registry.enabled_names
        selected: list[str] = []
        for name in names:
            target = configured.get(name.casefold())
            if target is None:
                raise ValueError(f"Unknown or disabled candidate target: {name}")
            if target not in selected:
                selected.append(target)
        return selected

    @staticmethod
    def _round_robin_references(reference_sets: list[list[str]], limit: int) -> list[str]:
        """Select references fairly across role queries while preserving order."""
        selected: list[str] = []
        position = 0
        while len(selected) < limit:
            added = False
            for references in reference_sets:
                if position < len(references):
                    selected.append(references[position])
                    added = True
                    if len(selected) == limit:
                        break
            if not added:
                break
            position += 1
        return selected


__all__ = [
    "CandidateCollectionResult",
    "CandidateCollectionRunner",
    "CandidateQueryOutcome",
    "CandidateTargetOutcome",
]
