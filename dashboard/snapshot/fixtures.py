"""Invented snapshots for tests and for building the web site, and the files they generate.

``write_generated_files`` rewrites the committed fixtures and JSON Schema under
``dashboard/web``; run it after changing the models or the dashboard limits notes.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Literal

from dashboard.snapshot.models import (
    SECTION_NAMES,
    BoardWatch,
    BuildInfo,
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
    ProjectItem,
    QualityMetric,
    Roles,
    RunSummary,
    SkillByFamily,
    Skills,
    SkillShare,
    Snapshot,
    Stage,
    TitleRow,
)
from utils.config import Config

_BUILT_AT = datetime(2026, 12, 27, 11, 26, 13, tzinfo=UTC)
_MARKET = 1000
_GOLD_AT = datetime(2026, 12, 27, 11, 25, tzinfo=UTC)


def _group(label: str, postings: int, total: int = _MARKET) -> CountShare:
    return CountShare(label=label, postings=postings, share=postings / total)


def _interval(share: float, margin: float) -> Interval:
    return Interval(mean=share, low=round(share - margin, 4), high=round(share + margin, 4))


def _cell(family: str, family_postings: int, skill_postings: int) -> FamilyCell:
    return FamilyCell(
        family=family,
        family_postings=family_postings,
        skill_postings=skill_postings,
        interval=_interval(round(skill_postings / family_postings, 4), 0.04),
    )


def _skill(name: str, postings: int, explicit: int, category: str) -> SkillShare:
    return SkillShare(
        skill=name,
        postings=postings,
        share=postings / _MARKET,
        interval=_interval(postings / _MARKET, 0.02),
        explicit=explicit,
        inferred=postings - explicit,
        categories=[category],
    )


def _overview() -> Overview:
    return Overview(
        lead="Python is named in 31% of 1,000 market postings from 4 employers.",
        market_postings=_MARKET,
        employers=4,
        distinct_skills=3,
        remote_or_hybrid_share=0.35,
        usd_median_midpoint=165000.0,
        usd_postings=180,
        pay_disclosed_share=0.2,
    )


def _skills() -> Skills:
    families = ["data_science", "software_engineering"]
    return Skills(
        market_postings=_MARKET,
        distinct_skills=3,
        coverage_share=0.72,
        credible_level=0.9,
        model_stage="B1",
        model_version="1",
        top=[
            _skill("Python", 310, 280, "programming"),
            _skill("SQL", 240, 230, "data"),
            _skill("Kubernetes", 110, 90, "infrastructure"),
        ],
        by_family=[
            SkillByFamily(
                skill="Python",
                cells=[_cell(families[0], 120, 90), _cell(families[1], 380, 140)],
            ),
            SkillByFamily(
                skill="SQL",
                cells=[_cell(families[0], 120, 66), _cell(families[1], 380, 57)],
            ),
        ],
        families=families,
        categories=[_group("programming", 420), _group("data", 300)],
    )


def _roles() -> Roles:
    return Roles(
        families=[
            _group("software_engineering", 380),
            _group("data_science", 120),
            _group("security", 100),
        ],
        unclassified=_group("Not classified", 400),
        seniority=[_group("senior", 430), _group("mid", 420), _group("entry", 150)],
        distinct_titles=620,
        titles=[
            TitleRow(title="Software Engineer", postings=140, share=0.14, variants=35),
            TitleRow(title="Data Scientist", postings=60, share=0.06, variants=12),
        ],
    )


def _employers() -> Employers:
    rows = [
        ("Example Robotics", 420, 60, 110),
        ("Sample Analytics", 300, 60, 60),
        ("Placeholder Health", 180, 20, 30),
        ("Fictional Grid", 100, 10, 0),
    ]
    return Employers(
        distinct_employers=len(rows),
        employers=[
            EmployerRow(
                employer=name,
                postings=postings,
                share=postings / _MARKET,
                remote=remote,
                salary_listed=salary_listed,
            )
            for name, postings, remote, salary_listed in rows
        ],
    )


def _locations_pay() -> LocationsPay:
    return LocationsPay(
        workplace=[
            _group("Onsite or not stated", 500),
            _group("hybrid", 200),
            _group("remote", 150),
            _group("unknown", 150),
        ],
        regions=[_group("California", 300), _group("New York", 180), _group("Texas", 120)],
        cities=[_group("San Francisco", 160), _group("New York", 150), _group("Austin", 80)],
        postings_with_salary=200,
        postings_without_salary=800,
        pay_disclosed_share=0.2,
        currencies=[
            CurrencyPay(
                currency="USD",
                postings=180,
                median=165000.0,
                average=171500.0,
                minimum=62000.0,
                maximum=340000.0,
            ),
            CurrencyPay(
                currency="CAD",
                postings=20,
                median=130000.0,
                average=134000.0,
                minimum=90000.0,
                maximum=190000.0,
            ),
        ],
        employer_pay=[
            EmployerPay(
                employer="Example Robotics",
                currency="USD",
                postings=110,
                median=172000.0,
                minimum=80000.0,
                maximum=340000.0,
            )
        ],
    )


def _metric(
    name: str,
    comparison: Literal["minimum", "maximum", "informational"],
    numerator: int,
    denominator: int | None,
    threshold: float | None,
    verdict: Literal["pass", "estimate"] | None,
) -> QualityMetric:
    value = numerator if denominator is None else numerator / denominator
    return QualityMetric(
        name=name,
        value=round(value, 4),
        threshold=threshold,
        comparison=comparison,
        blocking=comparison != "informational",
        numerator=numerator,
        denominator=denominator,
        passed=True,
        verdict=verdict,
    )


def _run(day: int, conclusion: Literal["success", "failure"]) -> RunSummary:
    started = datetime(2026, 12, day, 10, 17, tzinfo=UTC)
    return RunSummary(
        run_id=f"10000000{day}",
        started_at=started,
        finished_at=started + timedelta(minutes=63),
        conclusion=conclusion,
        url=f"https://github.com/example/example/actions/runs/10000000{day}",
    )


def _pipeline() -> Pipeline:
    finished = datetime(2026, 12, 27, 11, 20, tzinfo=UTC)
    return Pipeline(
        status="amber",
        reasons=["1 of 6 boards failed.", "2 boards are stale."],
        run_started_at=datetime(2026, 12, 27, 10, 17, tzinfo=UTC),
        run_finished_at=finished,
        targets_attempted=6,
        targets_succeeded=5,
        targets_failed=1,
        stages=[
            Stage(name=name, status="passed", finished_at=finished, detail=detail)
            for name, detail in (
                ("Collection", "5 of 6 boards collected"),
                ("Lifecycle", "0 failures"),
                ("Gold", "1,000 market records, 0 invalid records"),
                ("Feed", "1,012 postings in the feed"),
                ("Quality gate", "3 of 3 checks passed"),
            )
        ],
        quality_passed=True,
        quality=[
            _metric("minimum_records", "minimum", 1180, None, 50.0, None),
            _metric("skill_coverage", "minimum", 290, 360, 0.5, "pass"),
            _metric("salary_coverage", "informational", 236, 1180, None, "estimate"),
        ],
        decision_basis="rules",
        run_history=[_run(27, "success"), _run(26, "failure")],
        lifecycle_events={
            "changed": 17,
            "discovered": 42,
            "missing": 20,
            "reactivated": 4,
            "removed": 23,
            "superseded": 1,
        },
        # The two stale boards include a watchlist board, listed only by its hash.
        board_counts={"ok": 4, "stale": 2, "suspicious": 0, "dead_candidate": 0, "dead": 0},
        boards_to_watch=[
            BoardWatch(target="example-greenhouse", state="stale"),
            BoardWatch(target="watchlist#0a1b2c3d", state="stale"),
        ],
        excluded_watchlist=12,
        excluded_inactive=168,
        excluded_dead_board=0,
        next_run_at=datetime(2026, 12, 28, 10, 17, tzinfo=UTC),
    )


def _project() -> Project:
    return Project(
        items=[
            ProjectItem(
                name="Example collection",
                status="done",
                progress=1.0,
                note=None,
                date=date(2026, 12, 16),
            ),
            ProjectItem(
                name="Example labels",
                status="in_progress",
                progress=0.24,
                note=None,
                date=None,
            ),
            ProjectItem(
                name="Example review",
                status="waiting",
                progress=None,
                note="Waiting for more labels",
                date=None,
            ),
            ProjectItem(
                name="Example trends",
                status="not_started",
                progress=None,
                note=None,
                date=None,
            ),
        ],
        labels_done=120,
        labels_target=500,
    )


def full_fixture() -> Snapshot:
    """Return a snapshot with every section filled with invented values."""
    return Snapshot(
        schema_version="1",
        built_at=_BUILT_AT,
        built_by=_build_info(),
        gold_generated_at=_GOLD_AT,
        stale_after_hours=Config().dashboard.stale_after_hours,
        issues=[],
        limits=Config().dashboard.limits,
        overview=_overview(),
        skills=_skills(),
        roles=_roles(),
        employers=_employers(),
        locations_pay=_locations_pay(),
        pipeline=_pipeline(),
        project=_project(),
    )


def empty_fixture() -> Snapshot:
    """Return a snapshot in which no section could be built."""
    return Snapshot(
        schema_version="1",
        built_at=_BUILT_AT,
        built_by=_build_info(),
        gold_generated_at=None,
        stale_after_hours=Config().dashboard.stale_after_hours,
        issues=[
            f"Section {name} could not be built: no data in this fixture." for name in SECTION_NAMES
        ],
        limits=Config().dashboard.limits,
        overview=None,
        skills=None,
        roles=None,
        employers=None,
        locations_pay=None,
        pipeline=None,
        project=None,
    )


def _build_info() -> BuildInfo:
    return BuildInfo(
        run_id="1000000001",
        run_url="https://github.com/example/example/actions/runs/1000000001",
        jmip_commit="0000000",
        data_commit="1111111",
    )


def schema_text() -> str:
    """Return the JSON Schema of snapshot.json as it is committed."""
    return json.dumps(Snapshot.model_json_schema(), indent=2, sort_keys=True) + "\n"


def generated_contents() -> dict[str, str]:
    """Return the text of each committed generated file, keyed by its repository path."""
    return {
        "dashboard/web/src/fixtures/full.json": full_fixture().model_dump_json(indent=2) + "\n",
        "dashboard/web/src/fixtures/empty.json": empty_fixture().model_dump_json(indent=2) + "\n",
        "dashboard/web/snapshot.schema.json": schema_text(),
    }


def write_generated_files(root: Path) -> list[Path]:
    """Write the fixtures and the schema under the repository root and return their paths."""
    written: list[Path] = []
    for relative, content in generated_contents().items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8", newline="\n")
        written.append(path)
    return written
