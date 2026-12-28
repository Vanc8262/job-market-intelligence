"""Snapshot section builders: synthetic Gold in, snapshot sections out."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from dashboard.app import OPERATIONS_PATHS
from dashboard.snapshot import sections
from dashboard.snapshot.fixtures import full_fixture
from dashboard.snapshot.models import Snapshot
from labeling.postings import PostingAnswers, PostingItem, PostingLabel, posting_label_store
from tests.support.gold import Edit, gold_part, pay_stats, snapshot_config, write_gold
from utils.config import Config

NOW = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
BUILDERS = [
    sections.build_overview,
    sections.build_skills,
    sections.build_roles,
    sections.build_employers,
    sections.build_locations_pay,
    sections.build_pipeline,
]


@pytest.fixture
def config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Config:
    return snapshot_config(tmp_path, monkeypatch)


def test_overview_mapping(tmp_path: Path, config: Config) -> None:
    overview = sections.build_overview(write_gold(tmp_path), config, NOW)
    assert overview.market_postings == 1000  # market_records, not records_analyzed
    assert overview.employers == 2
    assert overview.distinct_skills == 3
    assert overview.remote_or_hybrid_share == 0.327
    assert (overview.usd_median_midpoint, overview.usd_postings) == (180000.0, 124)
    assert overview.pay_disclosed_share == 0.124
    assert overview.lead == (
        "Python is asked for in 21% of market postings, and in 78% of data science roles."
    )


def _small_families(gold: dict[str, dict[str, Any]]) -> None:
    for row in gold_part(gold, "skills")["bayesian"]["families"]:
        row["postings"] = 99


def _no_usd(gold: dict[str, dict[str, Any]]) -> None:
    gold_part(gold, "salaries")["currencies"][0]["currency"] = "CAD"


def test_lead_ends_after_first_clause_without_a_qualifying_family(
    tmp_path: Path, config: Config
) -> None:
    overview = sections.build_overview(write_gold(tmp_path, _small_families), config, NOW)
    assert overview.lead == "Python is asked for in 21% of market postings."


def test_overview_without_usd_pay(tmp_path: Path, config: Config) -> None:
    overview = sections.build_overview(write_gold(tmp_path, _no_usd), config, NOW)
    assert (overview.usd_median_midpoint, overview.usd_postings) == (None, 0)


def test_skills_mapping(tmp_path: Path, config: Config) -> None:
    skills = sections.build_skills(write_gold(tmp_path), config, NOW)
    assert skills.market_postings == 1000
    assert (skills.distinct_skills, skills.coverage_share) == (3, 0.7)
    assert (skills.credible_level, skills.model_stage, skills.model_version) == (0.9, "B1", "1.0.0")
    python, _, rust = skills.top
    assert (python.postings, python.share, python.explicit, python.inferred) == (212, 0.212, 1, 211)
    assert python.interval is not None and python.interval.mean == 0.212
    assert rust.interval is None
    assert skills.families == config.dashboard.heat_families
    cells = {cell.family: cell for cell in skills.by_family[0].cells}
    # Heat families the model reports, in column order; `sales` is not a heat family.
    assert list(cells) == ["data_science", "software_engineering", "security"]
    assert (cells["data_science"].family_postings, cells["data_science"].skill_postings) == (
        120,
        94,
    )
    assert cells["data_science"].interval.mean == 0.779
    assert skills.categories[0].label == "programming"


def test_skills_needs_the_bayesian_block(tmp_path: Path, config: Config) -> None:
    def drop(gold: dict[str, dict[str, Any]]) -> None:
        gold_part(gold, "skills")["bayesian"] = None

    with pytest.raises(KeyError, match="bayesian"):
        sections.build_skills(write_gold(tmp_path, drop), config, NOW)


def test_roles_splits_out_unclassified(tmp_path: Path, config: Config) -> None:
    roles = sections.build_roles(write_gold(tmp_path), config, NOW)
    assert [row.label for row in roles.families] == ["software_engineering", "data_science"]
    assert (roles.unclassified.label, roles.unclassified.postings) == ("Not classified", 400)
    assert [row.label for row in roles.seniority] == ["senior", "mid"]
    assert roles.distinct_titles == 9
    assert roles.titles[0].variants == 2


def test_employers_and_locations_mapping(tmp_path: Path, config: Config) -> None:
    gold = write_gold(tmp_path)
    employers = sections.build_employers(gold, config, NOW)
    assert employers.distinct_employers == 2
    first = employers.employers[0]
    assert (first.employer, first.postings, first.remote, first.salary_listed) == (
        "Example Robotics",
        600,
        5,
        7,
    )
    pay = sections.build_locations_pay(gold, config, NOW)
    assert [row.label for row in pay.workplace] == ["Onsite or not stated", "remote", "hybrid"]
    for place in ("overview.where_pay", "locations_pay.salary"):
        assert any("count as onsite" in note for note in config.dashboard.limits[place])
    assert (pay.postings_with_salary, pay.postings_without_salary) == (124, 876)
    assert pay.currencies[0].median == 180000.0
    assert pay.currencies[0].minimum == 130000.0
    assert [(row.employer, row.currency) for row in pay.employer_pay] == [
        ("Example Robotics", "USD"),
        ("Sample Analytics", "USD"),
    ]
    assert not sections.employer_pay_withheld(gold)


def test_employer_pay_is_withheld_when_gold_pools_currencies(
    tmp_path: Path, config: Config
) -> None:
    def add(gold: dict[str, dict[str, Any]]) -> None:
        gold_part(gold, "salaries")["currencies"].append({"currency": "KRW", **pay_stats(1, 9e7)})

    gold = write_gold(tmp_path, add)
    pay = sections.build_locations_pay(gold, config, NOW)
    assert pay.employer_pay == []
    assert [row.currency for row in pay.currencies] == ["USD", "KRW"]
    assert sections.employer_pay_withheld(gold)


def test_top_n_cuts(tmp_path: Path, config: Config, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in type(config.dashboard.top_n).model_fields:
        monkeypatch.setattr(config.dashboard.top_n, name, 1)
    gold = write_gold(tmp_path)
    skills = sections.build_skills(gold, config, NOW)
    pay = sections.build_locations_pay(gold, config, NOW)
    lists = (
        skills.top,
        skills.by_family,
        sections.build_roles(gold, config, NOW).titles,
        sections.build_employers(gold, config, NOW).employers,
        pay.regions,
        pay.cities,
        pay.employer_pay,
    )
    assert [len(rows) for rows in lists] == [1] * len(lists)


def test_pipeline_green(tmp_path: Path, config: Config) -> None:
    pipeline = sections.build_pipeline(write_gold(tmp_path), config, NOW)
    assert (pipeline.status, pipeline.reasons) == ("green", [])
    assert [(stage.name, stage.status) for stage in pipeline.stages] == [
        ("Collection", "passed"),
        ("Lifecycle", "passed"),
        ("Gold", "passed"),
        ("Feed", "passed"),
        ("Quality gate", "passed"),
    ]
    assert pipeline.run_started_at == datetime(2026, 12, 27, 10, 17, tzinfo=UTC)
    assert pipeline.run_finished_at == datetime(2026, 12, 27, 11, 4, tzinfo=UTC)
    assert (pipeline.targets_attempted, pipeline.targets_succeeded) == (3, 3)
    assert [metric.threshold for metric in pipeline.quality] == [50.0, None]
    assert pipeline.lifecycle_events == {"discovered": 24, "removed": 10}
    assert pipeline.board_counts["ok"] == 3
    assert (pipeline.excluded_watchlist, pipeline.excluded_inactive) == (100, 50)
    assert pipeline.excluded_dead_board == 7
    assert pipeline.decision_basis == "rules"
    assert pipeline.run_history is None  # the workflow adds GitHub runs later
    # salary_coverage is reported only, so it is not counted as a passed check.
    assert pipeline.stages[-1].detail == "1 of 1 check passed"


def test_quality_metric_mapping(tmp_path: Path, config: Config) -> None:
    pipeline = sections.build_pipeline(write_gold(tmp_path), config, NOW)
    assert [metric.model_dump() for metric in pipeline.quality] == [
        {
            "name": "minimum_records",
            "value": 1000.0,
            "threshold": 50.0,
            "comparison": "minimum",
            "blocking": True,
            "numerator": 1000,
            "denominator": None,
            "passed": True,
            "verdict": None,
        },
        {
            "name": "salary_coverage",
            "value": 0.124,
            "threshold": None,
            "comparison": "informational",
            "blocking": False,
            "numerator": 124,
            "denominator": 1000,
            "passed": True,
            "verdict": "estimate",
        },
    ]


@pytest.mark.parametrize("verdict", ["pass", "fail", "uncertain"])
def test_bayesian_verdict_is_matched_by_name(tmp_path: Path, config: Config, verdict: str) -> None:
    def edit(gold: dict[str, dict[str, Any]]) -> None:
        checks = [{"name": "minimum_records", "verdict": verdict}]
        gold_part(gold, "quality")["bayesian"] = {"checks": checks}

    pipeline = sections.build_pipeline(write_gold(tmp_path, edit), config, NOW)
    assert [metric.verdict for metric in pipeline.quality] == [verdict, None]


def test_quality_without_bayesian_block_or_basis(tmp_path: Path, config: Config) -> None:
    def edit(gold: dict[str, dict[str, Any]]) -> None:
        del gold_part(gold, "quality")["bayesian"]
        del gold_part(gold, "quality")["decision_basis"]

    pipeline = sections.build_pipeline(write_gold(tmp_path, edit), config, NOW)
    assert [metric.verdict for metric in pipeline.quality] == [None, None]
    assert pipeline.decision_basis is None


def _one_failed(gold: dict[str, dict[str, Any]]) -> None:
    gold_part(gold, "collection").update(targets_succeeded=2, targets_failed=1)


def _one_skipped(gold: dict[str, dict[str, Any]]) -> None:
    gold_part(gold, "collection")["targets"][0]["outcome"] = "skipped: budget"


def _watch(state: str, *names: str) -> Edit:
    def edit(gold: dict[str, dict[str, Any]]) -> None:
        states = gold_part(gold, "collection")["board_states"]
        states["counts"][state] = len(names)
        states["targets"][state] = list(names)

    return edit


@pytest.mark.parametrize(
    ("edit", "reason"),
    [
        (_one_failed, "1 of 3 boards failed in the latest run."),
        (_one_skipped, "1 board was skipped in the latest run."),
        (_watch("stale", "example-lever"), "1 board is stale."),
        (_watch("suspicious", "example-lever"), "1 board is suspicious."),
        (
            _watch("dead_candidate", "example-lever", "example-greenhouse"),
            "2 boards are dead candidates.",
        ),
    ],
)
def test_pipeline_amber(tmp_path: Path, config: Config, edit: Edit, reason: str) -> None:
    pipeline = sections.build_pipeline(write_gold(tmp_path, edit), config, NOW)
    assert (pipeline.status, pipeline.reasons) == ("amber", [reason])


def test_pipeline_amber_when_the_collection_is_old(tmp_path: Path, config: Config) -> None:
    gold = write_gold(tmp_path)
    on_time = datetime(2026, 12, 28, 13, 4, tzinfo=UTC)  # exactly 26 hours
    assert sections.build_pipeline(gold, config, on_time).status == "green"
    late = sections.build_pipeline(gold, config, on_time.replace(minute=5))
    assert late.status == "amber"
    assert late.reasons == ["The latest collection finished more than 26 hours ago."]


def _quality_failed(gold: dict[str, dict[str, Any]]) -> None:
    quality = gold_part(gold, "quality")
    quality["passed"] = False
    quality["metrics"][0].update(passed=False, value=None)


def _lifecycle_failed(gold: dict[str, dict[str, Any]]) -> None:
    gold_part(gold, "lifecycle")["failures"] = [{"target": "secret-corp-workday"}]


def _gold_failed(gold: dict[str, dict[str, Any]]) -> None:
    gold_part(gold, "manifest")["failures"] = [{"record": "x.json", "error": "bad"}]


def _collected_nothing(gold: dict[str, dict[str, Any]]) -> None:
    gold_part(gold, "collection").update(targets_succeeded=0, targets_failed=3)


@pytest.mark.parametrize(
    ("edit", "stage", "reason"),
    [
        (_quality_failed, "Quality gate", "The quality gate failed: 0 of 1 check passed."),
        (_lifecycle_failed, "Lifecycle", "The lifecycle stage reported 1 failure."),
        (_gold_failed, "Gold", "The Gold build could not read 1 record."),
        (_collected_nothing, "Collection", "The collection run collected no board."),
    ],
)
def test_pipeline_red(tmp_path: Path, config: Config, edit: Edit, stage: str, reason: str) -> None:
    pipeline = sections.build_pipeline(write_gold(tmp_path, edit), config, NOW)
    assert pipeline.status == "red"
    assert reason in pipeline.reasons
    assert [item.name for item in pipeline.stages if item.status == "failed"] == [stage]


def test_pipeline_unknown_without_a_collection_summary(tmp_path: Path, config: Config) -> None:
    gold = write_gold(tmp_path)
    (gold / OPERATIONS_PATHS["collection"]).unlink()
    pipeline = sections.build_pipeline(gold, config, NOW)
    assert pipeline.status == "unknown"
    assert pipeline.reasons == ["The latest collection summary is missing."]
    assert pipeline.stages[0].status == "unknown"
    assert (pipeline.targets_attempted, pipeline.boards_to_watch) == (0, [])


def test_privacy_guard_drops_names_that_are_not_public_targets(
    tmp_path: Path, config: Config
) -> None:
    edit = _watch(
        "stale",
        "secret-corp-workday",
        "watchlist#abcd1234",
        "watchlist#secret-corp",
        "example-lever",
    )
    gold = write_gold(tmp_path, edit)
    pipeline = sections.build_pipeline(gold, config, NOW)
    assert [board.target for board in pipeline.boards_to_watch] == [
        "example-lever",
        "watchlist#abcd1234",
    ]
    assert "secret" not in pipeline.model_dump_json()
    assert sections.pipeline_dropped_names(gold, config) == 2


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (datetime(2026, 12, 27, 10, 16, tzinfo=UTC), datetime(2026, 12, 27, 10, 17, tzinfo=UTC)),
        (datetime(2026, 12, 27, 10, 17, tzinfo=UTC), datetime(2026, 12, 28, 10, 17, tzinfo=UTC)),
        (datetime(2026, 12, 31, 23, 0, tzinfo=UTC), datetime(2027, 1, 1, 10, 17, tzinfo=UTC)),
    ],
)
def test_next_run_at(tmp_path: Path, config: Config, now: datetime, expected: datetime) -> None:
    assert sections.build_pipeline(write_gold(tmp_path), config, now).next_run_at == expected


def test_project_counts_active_labels(tmp_path: Path, config: Config) -> None:
    project = sections.build_project(tmp_path, config, NOW)
    assert (project.labels_done, project.labels_target) == (None, 500)
    assert project.items == config.dashboard.project_status

    store = posting_label_store(config)
    for job_id in ("a", "b", "a"):  # a relabel counts once
        item = PostingItem(
            job_id=job_id,
            content_hash=None,
            source="greenhouse",
            company="Example Robotics",
            title="Data Engineer",
            predicted_family="data_engineering",
            predicted_seniority=None,
            predicted_country="United States",
            predicted_skills=(),
            titles_version="1.0.0",
            locations_version="1.0.0",
            skills_sha="0",
            url=None,
            location="Remote",
            description_excerpt="",
        )
        answers = PostingAnswers.model_validate(
            {
                "family_correct": True,
                "seniority": "correct",
                "country_correct": True,
                "wrong_skills": [],
                "missed_skills": [],
            }
        )
        store.append(
            PostingLabel.from_item(
                item, answers, sampled=False, sample_seed=None, note="private", labeled_at=NOW
            )
        )
    project = sections.build_project(tmp_path, config, NOW)
    assert project.labels_done == 2
    assert "private" not in project.model_dump_json()


@pytest.mark.parametrize("build", BUILDERS)
def test_missing_input_raises(tmp_path: Path, config: Config, build: Any) -> None:
    with pytest.raises(FileNotFoundError):
        build(tmp_path, config, NOW)


@pytest.mark.parametrize(
    ("build", "name", "key"),
    [
        (sections.build_overview, "manifest", "market_records"),
        (sections.build_skills, "skills", "coverage"),
        (sections.build_roles, "titles", "families"),
        (sections.build_employers, "employers", "employers"),
        (sections.build_locations_pay, "locations", "regions"),
        (sections.build_pipeline, "quality", "passed"),
    ],
)
def test_malformed_input_raises(
    tmp_path: Path, config: Config, build: Any, name: str, key: str
) -> None:
    def drop(gold: dict[str, dict[str, Any]]) -> None:
        del gold_part(gold, name)[key]

    with pytest.raises(KeyError, match=key):
        build(write_gold(tmp_path, drop), config, NOW)


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("built_at",), "2026-12-27T11:26:13"),
        (("pipeline", "next_run_at"), "2026-12-28T10:17:00"),
        (("locations_pay", "currencies", 0, "median"), float("nan")),
        (("overview", "usd_median_midpoint"), float("inf")),
    ],
)
def test_models_reject_naive_times_and_non_finite_numbers(
    path: tuple[Any, ...], value: object
) -> None:
    data = full_fixture().model_dump(mode="json")
    target: Any = data
    for step in path[:-1]:
        target = target[step]
    target[path[-1]] = value
    with pytest.raises(ValidationError, match=str(path[-1])):
        Snapshot.model_validate(data)


def test_fixture_remote_counts_fit_the_workplace_breakdown() -> None:
    snapshot = full_fixture()
    assert snapshot.employers is not None and snapshot.locations_pay is not None
    remote = next(r.postings for r in snapshot.locations_pay.workplace if r.label == "remote")
    assert sum(row.remote for row in snapshot.employers.employers) <= remote


def _feed_failed(gold: dict[str, dict[str, Any]]) -> None:
    gold["feed/manifest.json"]["quality_gate"] = {"passed": False, "failed_checks": ["x"]}


def test_pipeline_red_when_the_feed_gate_failed(tmp_path: Path, config: Config) -> None:
    pipeline = sections.build_pipeline(write_gold(tmp_path, _feed_failed), config, NOW)
    assert pipeline.status == "red"
    assert pipeline.reasons == ["The feed was built from data that failed the quality gate."]
    assert [item.name for item in pipeline.stages if item.status == "failed"] == ["Feed"]


def _no_feed(gold: dict[str, dict[str, Any]]) -> None:
    del gold["feed/manifest.json"]


def _no_feed_gate(gold: dict[str, dict[str, Any]]) -> None:
    gold["feed/manifest.json"]["quality_gate"] = None


@pytest.mark.parametrize(
    ("edit", "reason"),
    [
        (_no_feed, "The feed output is missing."),
        (_no_feed_gate, "The feed records no quality gate result."),
    ],
)
def test_pipeline_feed_unknown(tmp_path: Path, config: Config, edit: Edit, reason: str) -> None:
    pipeline = sections.build_pipeline(write_gold(tmp_path, edit), config, NOW)
    assert (pipeline.status, pipeline.reasons) == ("amber", [reason])
    assert [item.name for item in pipeline.stages if item.status == "unknown"] == ["Feed"]


@pytest.mark.parametrize(
    ("relative", "stage"),
    [
        (str(OPERATIONS_PATHS["lifecycle"]), "Lifecycle"),
        (str(OPERATIONS_PATHS["quality"]), "Quality gate"),
        ("feed/manifest.json", "Feed"),
    ],
)
def test_output_of_an_earlier_run_is_unknown(
    tmp_path: Path, config: Config, relative: str, stage: str
) -> None:
    def edit(gold: dict[str, dict[str, Any]]) -> None:
        gold[relative]["collection_run_id"] = "run-0"

    pipeline = sections.build_pipeline(write_gold(tmp_path, edit), config, NOW)
    assert pipeline.status == "amber"
    assert pipeline.reasons == [
        f"{stage} output is from an earlier run than the latest collection."
    ]
    assert [item.name for item in pipeline.stages if item.status == "unknown"] == [stage]


@pytest.mark.parametrize("status", ["red", "amber"])
def test_pipeline_model_needs_a_reason(status: str) -> None:
    data = full_fixture().model_dump(mode="json")
    data["pipeline"].update(status=status, reasons=[])
    with pytest.raises(ValidationError, match="reason"):
        Snapshot.model_validate(data)
