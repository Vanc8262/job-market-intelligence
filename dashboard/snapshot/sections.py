"""Build each section of snapshot.json from Gold (design sections 3 and 4).

One builder per section, all ``build_<name>(gold_root, config, now)``. A builder raises
(FileNotFoundError, KeyError or ValueError) when its input is missing or malformed and
never returns a half-filled section; the export turns that into an issue.

The five market summaries in Gold count market records only (active, not duplicate, not
watchlist, not a dead board), so every market share's denominator is the manifest's
``market_records``. Lifecycle event counts and run target counts also cover watchlist
postings and boards; they appear only as counts on the Pipeline page, never with a name.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal, get_args

from dashboard.app import (
    MARKET_SUMMARY_PATHS,
    OPERATIONS_PATHS,
    load_gold_manifest,
    load_pipeline_operations,
)
from dashboard.snapshot.models import (
    BoardWatch,
    CountShare,
    CurrencyPay,
    EmployerPay,
    EmployerRow,
    Employers,
    FamilyCell,
    Interval,
    LocationsPay,
    Overview,
    Pipeline,
    Project,
    QualityMetric,
    Roles,
    SkillByFamily,
    Skills,
    SkillShare,
    Stage,
    TitleRow,
)
from labeling.postings import posting_label_store
from utils.config import Config

WATCH_STATES: tuple[Literal["stale", "suspicious", "dead_candidate", "dead"], ...] = get_args(
    BoardWatch.model_fields["state"].annotation
)
_WATCHLIST_LABEL = re.compile(r"watchlist#[0-9a-f]{8}")
_UNCLASSIFIED_FAMILY = "other"
_UNCLASSIFIED_LABEL = "Not classified"
_PAY_CURRENCY: Literal["USD"] = "USD"
# The normalizer calls a location onsite when it has no remote or hybrid word.
_WORKPLACE_LABELS = {"onsite": "Onsite or not stated"}

Data = Mapping[str, Any]
StageStatus = Literal["passed", "failed", "unknown"]


class SnapshotInputError(ValueError):
    """An input problem whose message is safe to publish.

    The message may name inputs, keys, paths and limits, never a value read from a file.
    The export withholds the text of other errors, which may quote the bad value.
    """


class MissingInputError(SnapshotInputError, KeyError):
    """A required value is not in its input."""


def _get(data: Data, key: str, where: str) -> Any:  # noqa: ANN401
    """Return a required, non-null value, naming the input when it is missing."""
    value = data.get(key)
    if value is None:
        raise MissingInputError(f"{where} has no '{key}'")
    return value


def _object(data: Data, key: str, where: str) -> Data:
    value = _get(data, key, where)
    if not isinstance(value, dict):
        raise SnapshotInputError(f"{where} '{key}' must be an object")
    return value


def _rows(data: Data, key: str, where: str) -> list[Data]:
    value = _get(data, key, where)
    if not isinstance(value, list) or not all(isinstance(row, dict) for row in value):
        raise SnapshotInputError(f"{where} '{key}' must be a list of objects")
    return value


def _json_object(path: Path) -> Data:
    if not path.exists():
        raise FileNotFoundError(f"Pipeline output not found: {path}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise SnapshotInputError(f"Pipeline output must be a JSON object: {path}")
    return payload


def _summary(gold_root: Path, name: str) -> Data:
    """Load one market summary, so a broken one only fails the sections that read it."""
    return _json_object(gold_root / MARKET_SUMMARY_PATHS[name])


def _market_records(gold_root: Path) -> int:
    """Return the market denominator (not ``records_analyzed``, which has the watchlist)."""
    return int(_get(load_gold_manifest(gold_root), "market_records", "Gold manifest"))


def _count_shares(data: Data, key: str, label: str, where: str) -> list[CountShare]:
    return [
        CountShare(
            label=_get(row, label, where),
            postings=_get(row, "posting_count", where),
            share=_get(row, "posting_share", where),
        )
        for row in _rows(data, key, where)
    ]


def _workplace_rows(locations: Data) -> list[CountShare]:
    """Return the workplace shares under the labels the site shows."""
    rows = _count_shares(locations, "workplace_types", "workplace_type", "locations summary")
    return [
        row.model_copy(update={"label": _WORKPLACE_LABELS.get(row.label, row.label)})
        for row in rows
    ]


def _interval(data: Data, where: str) -> Interval:
    return Interval(**{key: _get(data, key, where) for key in ("mean", "low", "high")})


def _percent(share: float) -> str:
    return f"{round(share * 100)}%"


def _lead(skills: Data, config: Config) -> str:
    """Say what the most asked-for skill's share is, overall and in its strongest family."""
    where = "skills summary"
    rows = _rows(skills, "skills", where)
    if not rows:
        raise SnapshotInputError("skills summary lists no skills")
    skill = str(_get(rows[0], "skill", where))
    # "market postings", not "US technical": Gold's market is every active public posting.
    lead = f"{skill} is asked for in {_percent(_get(rows[0], 'posting_share', where))} "
    lead += "of market postings"

    bayesian = skills.get("bayesian")
    if not bayesian:
        return f"{lead}."
    postings = {row["family"]: row["postings"] for row in _rows(bayesian, "families", where)}
    by_family: Data = next(
        (row["by_family"] for row in _rows(bayesian, "skills", where) if row["skill"] == skill),
        {},
    )
    shares = {
        family: float(by_family[family]["mean"])
        for family in config.dashboard.heat_families
        if family in by_family
        and postings.get(family, 0) >= config.dashboard.lead_min_family_postings
    }
    if not shares:
        return f"{lead}."
    family = max(shares, key=lambda name: shares[name])
    return f"{lead}, and in {_percent(shares[family])} of {family.replace('_', ' ')} roles."


def build_overview(gold_root: Path, config: Config, now: datetime) -> Overview:
    """Build the Home figures."""
    skills = _summary(gold_root, "skills")
    locations = _summary(gold_root, "locations")
    salaries = _summary(gold_root, "salaries")
    workplace = {row.label: row.share for row in _workplace_rows(locations)}
    usd: Data = next(
        (
            row
            for row in _rows(salaries, "currencies", "salaries summary")
            if row.get("currency") == _PAY_CURRENCY
        ),
        {},
    )
    return Overview(
        lead=_lead(skills, config),
        market_postings=_market_records(gold_root),
        employers=_get(_summary(gold_root, "employers"), "distinct_employers", "employers summary"),
        distinct_skills=_get(
            _object(skills, "coverage", "skills summary"), "distinct_skills", "skills coverage"
        ),
        remote_or_hybrid_share=min(
            1.0, round(workplace.get("remote", 0.0) + workplace.get("hybrid", 0.0), 4)
        ),
        usd_median_midpoint=usd.get("median_annual_midpoint"),
        usd_postings=usd.get("posting_count", 0),
        pay_disclosed_share=_get(
            _object(salaries, "coverage", "salaries summary"), "posting_share", "salary coverage"
        ),
    )


def build_skills(gold_root: Path, config: Config, now: datetime) -> Skills:
    """Build the Skills section; raises without the Bayesian block, which has the intervals."""
    where = "skills summary"
    summary = _summary(gold_root, "skills")
    bayesian = _object(summary, "bayesian", where)
    model = _object(bayesian, "model", "skills bayesian block")
    coverage = _object(summary, "coverage", where)
    modelled = _rows(bayesian, "skills", where)
    intervals = {
        str(_get(row, "skill", where)): _interval(_object(row, "interval", where), where)
        for row in modelled
    }
    family_postings = {row["family"]: row["postings"] for row in _rows(bayesian, "families", where)}
    top_n = config.dashboard.top_n
    families = config.dashboard.heat_families

    by_family = []
    for row in modelled[: top_n.by_family_skills]:
        shares = _object(row, "by_family", where)
        # A family below the model's posting minimum is not reported, so it has no cell.
        cells = [
            FamilyCell(
                family=family,
                family_postings=_get(family_postings, family, "skills bayesian families"),
                skill_postings=_get(shares[family], "count", where),
                interval=_interval(shares[family], where),
            )
            for family in families
            if family in shares
        ]
        by_family.append(SkillByFamily(skill=row["skill"], cells=cells))

    return Skills(
        market_postings=_market_records(gold_root),
        distinct_skills=_get(coverage, "distinct_skills", "skills coverage"),
        coverage_share=_get(coverage, "posting_share", "skills coverage"),
        credible_level=_get(bayesian, "credible_level", "skills bayesian block"),
        model_stage=_get(model, "stage", "skills model card"),
        model_version=_get(model, "version", "skills model card"),
        top=[
            SkillShare(
                skill=_get(row, "skill", where),
                postings=_get(row, "posting_count", where),
                share=_get(row, "posting_share", where),
                interval=intervals.get(row["skill"]),
                explicit=_get(row, "explicit_count", where),
                inferred=_get(row, "inferred_count", where),
                categories=_get(row, "categories", where),
            )
            for row in _rows(summary, "skills", where)[: top_n.skills]
        ],
        by_family=by_family,
        families=families,
        categories=_count_shares(summary, "categories", "category", where),
    )


def build_roles(gold_root: Path, config: Config, now: datetime) -> Roles:
    """Build the Roles section, with unclassified titles as their own row."""
    where = "titles summary"
    summary = _summary(gold_root, "titles")
    families = _count_shares(summary, "families", "family", where)
    unclassified = next(
        (row for row in families if row.label == _UNCLASSIFIED_FAMILY),
        CountShare(label=_UNCLASSIFIED_FAMILY, postings=0, share=0.0),
    )
    return Roles(
        families=[row for row in families if row.label != _UNCLASSIFIED_FAMILY],
        unclassified=unclassified.model_copy(update={"label": _UNCLASSIFIED_LABEL}),
        seniority=_count_shares(summary, "seniority", "level", where),
        distinct_titles=_get(summary, "distinct_titles", where),
        titles=[
            TitleRow(
                title=_get(row, "title", where),
                postings=_get(row, "posting_count", where),
                share=_get(row, "posting_share", where),
                variants=len(_get(row, "raw_variants", where)),
            )
            for row in _rows(summary, "titles", where)[: config.dashboard.top_n.titles]
        ],
    )


def build_employers(gold_root: Path, config: Config, now: datetime) -> Employers:
    """Build the Employers section from market employers."""
    where = "employers summary"
    summary = _summary(gold_root, "employers")
    return Employers(
        distinct_employers=_get(summary, "distinct_employers", where),
        employers=[
            EmployerRow(
                employer=_get(row, "employer", where),
                postings=_get(row, "posting_count", where),
                share=_get(row, "posting_share", where),
                remote=_get(row, "remote_count", where),
                salary_listed=_get(row, "salary_posting_count", where),
            )
            for row in _rows(summary, "employers", where)[: config.dashboard.top_n.employers]
        ],
    )


def employer_pay_withheld(gold_root: Path) -> bool:
    """Return whether by-employer pay is left out because it cannot be shown as USD.

    Gold's by-employer salary rows pool every currency an employer states pay in, so they
    are USD figures only when USD is the only currency in the whole summary.
    """
    rows = _rows(_summary(gold_root, "salaries"), "currencies", "salaries summary")
    return any(row.get("currency") != _PAY_CURRENCY for row in rows)


def build_locations_pay(gold_root: Path, config: Config, now: datetime) -> LocationsPay:
    """Build the Locations & pay section; currencies are listed, never converted."""
    where = "salaries summary"
    locations = _summary(gold_root, "locations")
    salaries = _summary(gold_root, "salaries")
    coverage = _object(salaries, "coverage", where)
    top_n = config.dashboard.top_n
    places = "locations summary"
    pay_rows = [] if employer_pay_withheld(gold_root) else _rows(salaries, "employers", where)
    return LocationsPay(
        workplace=_workplace_rows(locations),
        regions=_count_shares(locations, "regions", "region", places)[: top_n.regions],
        cities=_count_shares(locations, "cities", "city", places)[: top_n.cities],
        postings_with_salary=_get(coverage, "postings_with_salary", "salary coverage"),
        postings_without_salary=_get(coverage, "postings_without_salary", "salary coverage"),
        pay_disclosed_share=_get(coverage, "posting_share", "salary coverage"),
        currencies=[
            CurrencyPay(
                currency=_get(row, "currency", where),
                postings=_get(row, "posting_count", where),
                median=_get(row, "median_annual_midpoint", where),
                average=_get(row, "average_annual_midpoint", where),
                minimum=_get(row, "annual_minimum_observed", where),
                maximum=_get(row, "annual_maximum_observed", where),
            )
            for row in _rows(salaries, "currencies", where)
        ],
        employer_pay=[
            EmployerPay(
                employer=_get(row, "employer", where),
                currency=_PAY_CURRENCY,
                postings=_get(row, "posting_count", where),
                median=_get(row, "median_annual_midpoint", where),
                minimum=_get(row, "annual_minimum_observed", where),
                maximum=_get(row, "annual_maximum_observed", where),
            )
            for row in pay_rows[: top_n.employer_pay]
        ],
    )


def _operations(gold_root: Path) -> Data:
    """Return the operations payload; without a collection summary, the other outputs."""
    if (gold_root / OPERATIONS_PATHS["collection"]).exists():
        return load_pipeline_operations(gold_root)
    outputs: dict[str, Any] = {"collection": None, "board_states": None}
    for name, key in (("quality", "quality"), ("lifecycle", "lifecycle"), ("gold", "manifest")):
        outputs[name] = _json_object(gold_root / OPERATIONS_PATHS[key])
    return outputs


def _watched_boards(operations: Data, config: Config) -> tuple[list[BoardWatch], int]:
    """Return the boards to watch that may be named, and how many names were dropped.

    Only configured public market targets and hashed watchlist labels may be named: any
    other name could be a private employer's board.
    """
    states = operations["board_states"]
    if states is None:
        return [], 0
    public = {target.name for target in config.extractor_targets.targets}
    boards: list[BoardWatch] = []
    dropped = 0
    for state in WATCH_STATES:
        for name in states["targets"][state]:
            if name in public or _WATCHLIST_LABEL.fullmatch(name):
                boards.append(BoardWatch(target=name, state=state))
            else:
                dropped += 1
    return boards, dropped


def pipeline_dropped_names(gold_root: Path, config: Config) -> int:
    """Return how many boards to watch the privacy guard left unnamed (never which)."""
    return _watched_boards(_operations(gold_root), config)[1]


def _time(value: object, where: str) -> datetime:
    if not isinstance(value, str):
        raise SnapshotInputError(f"{where} has no time")
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise SnapshotInputError(f"{where} time has no UTC offset")
    return parsed


def _stage(name: str, failed: bool, finished_at: datetime, detail: str) -> Stage:
    status: StageStatus = "failed" if failed else "passed"
    return Stage(name=name, status=status, finished_at=finished_at, detail=detail)


def _plural(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


def _next_run(collection_time_utc: str, now: datetime) -> datetime:
    hour, minute = (int(part) for part in collection_time_utc.split(":"))
    run = now.astimezone(UTC).replace(hour=hour, minute=minute, second=0, microsecond=0)
    return run if run > now else run + timedelta(days=1)


def _feed_stage(feed: Data | None) -> tuple[Stage, str | None, str | None]:
    """Return the Feed stage with its red reason and its amber reason, if any."""
    if feed is None:
        stage = Stage(name="Feed", status="unknown", finished_at=None, detail="No feed manifest")
        return stage, None, "The feed output is missing."
    finished_at = _time(feed.get("generated_at"), "feed manifest")
    gate = feed.get("quality_gate")
    passed = gate.get("passed") if isinstance(gate, dict) else None
    if not isinstance(passed, bool):
        detail = "No quality gate result"
        stage = Stage(name="Feed", status="unknown", finished_at=finished_at, detail=detail)
        return stage, None, "The feed records no quality gate result."
    rows = int(_get(feed, "row_count", "feed manifest"))
    stage = _stage("Feed", not passed, finished_at, f"{rows:,} postings in the feed")
    red = None if passed else "The feed was built from data that failed the quality gate."
    return stage, red, None


def _earlier_runs(
    stages: list[Stage], collection: Data | None, outputs: Mapping[str, Data | None]
) -> list[str]:
    """Mark stages whose output names another collection run as unknown.

    A partial run leaves the previous run's outputs in place; they must not show as passed.
    Returns one amber reason per such stage.
    """
    run_id = None if collection is None else collection.get("run_id")
    reasons: list[str] = []
    for index, stage in enumerate(stages):
        output = outputs.get(stage.name)
        named = None if output is None else output.get("collection_run_id")
        if run_id is None or named is None or named == run_id:
            continue
        stages[index] = stage.model_copy(
            update={"status": "unknown", "detail": "From an earlier run"}
        )
        reasons.append(f"{stage.name} output is from an earlier run than the latest collection.")
    return reasons


def gold_generated_at(gold_root: Path) -> datetime | None:
    """Return when Gold was built, or None when the manifest cannot say."""
    try:
        return _time(load_gold_manifest(gold_root).get("generated_at"), "Gold manifest")
    except Exception:  # the time is extra information; it never fails the export
        return None


def _bayesian_verdicts(quality: Data) -> dict[str, Any]:
    """Return the advisory verdict of each Bayesian check, by metric name."""
    if quality.get("bayesian") is None:
        return {}
    where = "quality bayesian block"
    checks = _rows(_object(quality, "bayesian", "quality report"), "checks", where)
    return {str(_get(check, "name", where)): _get(check, "verdict", where) for check in checks}


def build_pipeline(gold_root: Path, config: Config, now: datetime) -> Pipeline:
    """Build the Pipeline section and its status light (design section 3).

    Status reasons and stage details hold counts only: no board names or error text.
    """
    operations = _operations(gold_root)
    collection: Data | None = operations["collection"]
    quality: Data = operations["quality"]
    lifecycle: Data = operations["lifecycle"]
    manifest: Data = operations["gold"]
    red: list[str] = []
    amber: list[str] = []
    stages: list[Stage] = []
    started_at = finished_at = None
    attempted = succeeded = failed = 0

    if collection is None:
        stages.append(
            Stage(
                name="Collection",
                status="unknown",
                finished_at=None,
                detail="No collection summary",
            )
        )
    else:
        where = "collection summary"
        started_at = _time(collection.get("started_at"), where)
        finished_at = _time(collection.get("finished_at"), where)
        attempted = int(_get(collection, "targets_attempted", where))
        succeeded = int(_get(collection, "targets_succeeded", where))
        failed = int(_get(collection, "targets_failed", where))
        run_failed = attempted > 0 and succeeded == 0
        detail = f"{succeeded} of {_plural(attempted, 'board')} collected"
        stages.append(_stage("Collection", run_failed, finished_at, detail))
        if run_failed:
            red.append("The collection run collected no board.")

    lifecycle_failures = len(lifecycle.get("failures") or [])
    stages.append(
        _stage(
            "Lifecycle",
            lifecycle_failures > 0,
            _time(lifecycle.get("observed_at"), "lifecycle output"),
            _plural(lifecycle_failures, "failure"),
        )
    )
    if lifecycle_failures:
        red.append(f"The lifecycle stage reported {_plural(lifecycle_failures, 'failure')}.")

    gold_failures = len(manifest.get("failures") or [])
    market_records = int(_get(manifest, "market_records", "Gold manifest"))
    stages.append(
        _stage(
            "Gold",
            gold_failures > 0,
            _time(manifest.get("generated_at"), "Gold manifest"),
            f"{market_records:,} market records, {_plural(gold_failures, 'invalid record')}",
        )
    )
    if gold_failures:
        red.append(f"The Gold build could not read {_plural(gold_failures, 'record')}.")

    feed_path = gold_root / config.feed.output_dir / "manifest.json"
    feed = _json_object(feed_path) if feed_path.exists() else None
    feed_stage, feed_red, feed_amber = _feed_stage(feed)
    stages.append(feed_stage)
    if feed_red:
        red.append(feed_red)
    if feed_amber:
        amber.append(feed_amber)

    quality_passed = bool(_get(quality, "passed", "quality report"))
    verdicts = _bayesian_verdicts(quality)
    metrics = [
        QualityMetric(
            name=_get(metric, "name", "quality metric"),
            value=metric.get("value"),
            # An informational metric's stored threshold means nothing.
            threshold=None
            if metric.get("comparison") == "informational"
            else metric.get("threshold"),
            comparison=_get(metric, "comparison", "quality metric"),
            blocking=_get(metric, "blocking", "quality metric"),
            numerator=metric.get("numerator"),
            denominator=metric.get("denominator"),
            passed=_get(metric, "passed", "quality metric"),
            verdict=verdicts.get(metric["name"]),
        )
        for metric in _rows(quality, "metrics", "quality report")
    ]
    # Reported-only metrics are not checks: there is nothing for them to pass.
    gates = [m for m in metrics if m.comparison != "informational"]
    checks = f"{sum(m.passed for m in gates)} of {_plural(len(gates), 'check')} passed"
    stages.append(
        _stage(
            "Quality gate",
            not quality_passed,
            _time(quality.get("generated_at"), "quality report"),
            checks,
        )
    )
    if not quality_passed:
        red.append(f"The quality gate failed: {checks}.")
    outputs = {"Lifecycle": lifecycle, "Feed": feed, "Quality gate": quality}
    amber.extend(_earlier_runs(stages, collection, outputs))

    if finished_at is not None:
        hours = config.dashboard.stale_after_hours
        if now - finished_at > timedelta(hours=hours):
            amber.append(f"The latest collection finished more than {hours} hours ago.")
    if failed:
        amber.append(f"{failed} of {_plural(attempted, 'board')} failed in the latest run.")
    # A disabled target is a choice (dead boards show in the board counts), so only the
    # watchlist budget counts as skipping.
    targets = [] if collection is None else _rows(collection, "targets", "collection summary")
    skipped = sum(target.get("outcome") == "skipped: budget" for target in targets)
    if skipped:
        verb = "was" if skipped == 1 else "were"
        amber.append(f"{_plural(skipped, 'board')} {verb} skipped in the latest run.")

    states = operations["board_states"]
    board_counts: dict[str, int] = {} if states is None else states["counts"]
    for state, one, many in (
        ("stale", "is stale", "are stale"),
        ("suspicious", "is suspicious", "are suspicious"),
        ("dead_candidate", "is a dead candidate", "are dead candidates"),
    ):
        count = board_counts.get(state, 0)
        if count:
            amber.append(f"{_plural(count, 'board')} {one if count == 1 else many}.")

    status: Literal["green", "amber", "red", "unknown"]
    reasons = red + amber
    if red:
        status = "red"
    elif collection is None:
        status = "unknown"
        reasons = ["The latest collection summary is missing.", *reasons]
    else:
        status = "amber" if amber else "green"

    return Pipeline(
        status=status,
        reasons=reasons,
        run_started_at=started_at,
        run_finished_at=finished_at,
        targets_attempted=attempted,
        targets_succeeded=succeeded,
        targets_failed=failed,
        stages=stages,
        quality_passed=quality_passed,
        quality=metrics,
        decision_basis=quality.get("decision_basis"),
        run_history=None,
        lifecycle_events=dict(_object(lifecycle, "event_counts", "lifecycle output")),
        board_counts=board_counts,
        boards_to_watch=_watched_boards(operations, config)[0],
        excluded_watchlist=_get(manifest, "excluded_watchlist", "Gold manifest"),
        excluded_inactive=_get(manifest, "excluded_inactive", "Gold manifest"),
        excluded_dead_board=_get(manifest, "excluded_dead_board", "Gold manifest"),
        next_run_at=_next_run(config.dashboard.collection_time_utc, now),
    )


def build_project(gold_root: Path, config: Config, now: datetime) -> Project:
    """Build the Project section; from the label log it takes a count and nothing else."""
    store = posting_label_store(config)
    return Project(
        items=config.dashboard.project_status,
        labels_done=len(store.latest()) if store.path.exists() else None,
        labels_target=config.dashboard.labels_target,
    )
