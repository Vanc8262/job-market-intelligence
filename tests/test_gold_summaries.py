"""Tests for analytics-ready Silver-to-Gold summaries."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from analytics import SilverToGoldRunner
from models.job_posting import (
    CompanyInfo,
    DescriptionInfo,
    JobPosting,
    LocationInfo,
    PayPeriod,
    PositionInfo,
    PostingMetadata,
    PostingStatus,
    SalaryInfo,
    SkillInfo,
    SourceInfo,
    SourceType,
    WorkplaceType,
)
from models.lifecycle import LifecycleEntry, LifecycleState, LifecycleStatus
from storage import GoldStorage, SilverStorage
from utils.config import Config


def posting(
    job_id: str,
    *,
    title: str,
    normalized_title: str,
    family: str,
    employer: str,
    location: str,
    region: str,
    workplace: WorkplaceType,
    skills: list[str],
    salary: tuple[float, float] | None = None,
    status: PostingStatus = PostingStatus.ACTIVE,
) -> JobPosting:
    """Return a compact normalized Silver fixture."""
    salary_info = (
        SalaryInfo(
            min_amount=salary[0],
            max_amount=salary[1],
            currency="USD",
            pay_period=PayPeriod.YEARLY,
        )
        if salary
        else SalaryInfo()
    )
    return JobPosting(
        metadata=PostingMetadata(job_id=job_id, status=status),
        source=SourceInfo(
            name="fixture",
            source_type=SourceType.ATS,
            external_id=job_id,
            url=f"https://jobs.example.com/{job_id}",
        ),
        company=CompanyInfo(name=employer, normalized_name=employer),
        position=PositionInfo(
            title=title,
            normalized_title=normalized_title,
            family=family,
            seniority="mid" if "Engineer" in normalized_title else None,
        ),
        location=LocationInfo(
            raw=location,
            region=region,
            country="United States",
            workplace_type=workplace,
        ),
        salary=salary_info,
        description=DescriptionInfo(clean_text=f"Use {' and '.join(skills)}."),
        skills=SkillInfo(inferred=skills, categories={"fixture": skills}),
    ).with_derived_metadata()


# Per-person scoring fields Gold used to write (retired in Milestone 4). None may come back.
RELEVANCE_KEYS = {
    "rank",
    "score",
    "match_band",
    "matched_skills",
    "skill_match_details",
    "matched_title_signals",
    "title_match_type",
    "family_match",
    "home_region_match",
    "home_base",
    "home_base_miles",
    "title_tier",
    "avoided_title_keywords",
    "employment_preferred",
    "pre_cap_score",
    "score_cap",
    "score_cap_reason",
    "score_components",
    "profile_name",
    "profile_source",
}


def _keys(value: object) -> set[str]:
    """Every dictionary key anywhere in a JSON payload."""
    if isinstance(value, dict):
        return set(value).union(*(_keys(item) for item in value.values()))
    if isinstance(value, list):
        return set().union(*(_keys(item) for item in value))
    return set()


def _scoring_keys(payload: object) -> set[str]:
    return {
        key
        for key in _keys(payload)
        if key in RELEVANCE_KEYS or "relevance" in key or key.startswith("score_")
    }


def build_runner(
    tmp_path: Path,
) -> tuple[SilverToGoldRunner, SilverStorage, GoldStorage]:
    """Build a Gold runner with isolated local layers."""
    silver = SilverStorage(tmp_path / "silver")
    gold = GoldStorage(tmp_path / "gold")
    runner = SilverToGoldRunner(Config(), silver_storage=silver, gold_storage=gold)
    return runner, silver, gold


def test_gold_runner_builds_all_summaries_and_the_posting_mart(tmp_path: Path) -> None:
    runner, silver, gold = build_runner(tmp_path)
    silver.save(
        "fixture/data-engineer",
        posting(
            "data-engineer",
            title="Data Engineer II",
            normalized_title="Data Engineer",
            family="data_engineering",
            employer="Example Data",
            location="Remote - United States",
            region="United States",
            workplace=WorkplaceType.REMOTE,
            skills=["Python", "SQL", "AWS"],
            salary=(100_000, 140_000),
        ),
    )
    gold.save(
        "lifecycle/state",
        LifecycleState(
            updated_at=datetime(2026, 8, 25, tzinfo=UTC),
            last_collection_run_id="collection-test",
            entries={
                "data-engineer": LifecycleEntry(
                    target_name="example-data",
                    source_name="fixture",
                    source_reference="data-engineer",
                    job_id="data-engineer",
                    external_id="data-engineer",
                    title="Data Engineer",
                    employer="Example Data",
                    profile_name="fixture-profile",
                    query_names=["data-engineering"],
                    status=LifecycleStatus.ACTIVE,
                    first_seen_at=datetime(2026, 8, 20, tzinfo=UTC),
                    last_seen_at=datetime(2026, 8, 25, tzinfo=UTC),
                    last_changed_at=datetime(2026, 8, 21, tzinfo=UTC),
                    content_hash="fixture-hash",
                    observation_count=2,
                )
            },
        ).model_dump(mode="json"),
    )
    veterinarian = posting(
        "veterinarian",
        title="Veterinarian",
        normalized_title="Veterinarian",
        family="Veterinary",
        employer="Example Health",
        location="Orlando, FL",
        region="Florida",
        workplace=WorkplaceType.ONSITE,
        skills=["patient care"],
    )
    veterinarian.metadata.first_seen_at = datetime(2026, 8, 22, tzinfo=UTC)
    silver.save("fixture/veterinarian", veterinarian)
    silver.save(
        "fixture/duplicate",
        posting(
            "duplicate",
            title="Software Engineer",
            normalized_title="Software Engineer",
            family="software_engineering",
            employer="Example Data",
            location="Remote",
            region="Florida",
            workplace=WorkplaceType.REMOTE,
            skills=["Java"],
            status=PostingStatus.DUPLICATE,
        ),
    )

    result = runner.run(
        run_id="gold-test",
        generated_at=datetime(2026, 8, 25, tzinfo=UTC),
    )

    assert result.silver_records_found == 3
    assert result.records_analyzed == 2
    assert result.excluded_inactive == 1
    assert result.failed == 0
    assert set(result.outputs) == {
        "skills",
        "titles",
        "employers",
        "locations",
        "salaries",
        "current_opportunities",
        "manifest",
    }
    # Only these datasets (and lifecycle state written above) exist: no relevance folder.
    assert {path.name for path in (tmp_path / "gold").iterdir()} == {
        "skills",
        "titles",
        "employers",
        "locations",
        "salaries",
        "current_opportunities",
        "manifest",
        "lifecycle",
    }

    skills = gold.load("skills/summary")
    assert skills["coverage"]["postings_with_skills"] == 2
    shrinkage = skills["bayesian"]
    assert shrinkage["model"]["name"] == "skill_shares" and shrinkage["postings"] == 2
    assert all(row["interval"]["low"] <= row["share"] for row in shrinkage["skills"])
    assert skills["skills"][0]["posting_count"] == 1
    assert {row["skill"] for row in skills["skills"]} == {
        "AWS",
        "Python",
        "SQL",
        "patient care",
    }

    employers = gold.load("employers/summary")
    assert employers["distinct_employers"] == 2
    assert employers["employers"][0]["employer"] == "Example Data"

    locations = gold.load("locations/summary")
    workplace = {
        row["workplace_type"]: row["posting_count"] for row in locations["workplace_types"]
    }
    assert workplace == {"onsite": 1, "remote": 1}

    salaries = gold.load("salaries/summary")
    assert salaries["coverage"] == {
        "postings_with_salary": 1,
        "posting_share": 0.5,
        "postings_without_salary": 1,
    }
    assert salaries["currencies"][0]["median_annual_midpoint"] == 120_000

    mart = gold.load("current_opportunities/mart")
    assert mart["row_count"] == 2
    assert mart["grain"] == "one row per active nonduplicate canonical job posting"
    assert mart["schema_version"] == 2
    assert mart["coverage"]["lifecycle_tracked"] == 1
    # Newest first seen first: the veterinarian (Aug 22) before the data engineer (Aug 20).
    assert [row["job_id"] for row in mart["opportunities"]] == ["veterinarian", "data-engineer"]
    opportunity = mart["opportunities"][1]
    assert opportunity["job_id"] == "data-engineer"
    assert opportunity["first_seen_at"] == "2026-08-20T00:00:00+00:00"
    assert opportunity["lifecycle_status"] == "active"
    assert opportunity["lifecycle_target"] == "example-data"
    assert opportunity["age_days"] == 5
    # Silver keeps the run that wrote the version; last seen comes from lifecycle state.
    assert opportunity["last_seen_at"] == "2026-08-25T00:00:00+00:00"
    assert opportunity["salary_midpoint"] == 120_000
    assert opportunity["skills"] == ["Python", "SQL", "AWS"]
    assert opportunity["url"] == "https://jobs.example.com/data-engineer"

    # No output carries a per-person score, rank, match band or profile, and no key that
    # names relevance (the titles/employers averages and the manifest's dataset entry).
    for name in result.outputs:
        payload = json.loads(result.outputs[name].read_text(encoding="utf-8"))
        assert _scoring_keys(payload) == set(), name
    assert set(gold.load("manifest/latest")["datasets"]) == set(result.outputs) - {"manifest"}


def test_mart_rows_sort_by_first_seen_newest_first_then_job_id(tmp_path: Path) -> None:
    runner, silver, gold = build_runner(tmp_path)
    # Silver is read in path order. The tied pair is stored so path order is the reverse of
    # job ID order (0-a holds z-tie, 1-z holds a-tie): only the job ID tie-break puts a-tie
    # first.
    seen = {
        "fixture/2-b": ("b-older", datetime(2026, 8, 1, tzinfo=UTC)),
        "fixture/3-c": ("c-newest", datetime(2026, 8, 10, tzinfo=UTC)),
        "fixture/0-a": ("z-tie", datetime(2026, 8, 5, tzinfo=UTC)),
        "fixture/1-z": ("a-tie", datetime(2026, 8, 5, tzinfo=UTC)),
    }
    for key, (job_id, first_seen) in seen.items():
        record = posting(
            job_id,
            title="Data Engineer",
            normalized_title="Data Engineer",
            family="data_engineering",
            employer="Example Data",
            location="Remote",
            region="United States",
            workplace=WorkplaceType.REMOTE,
            skills=["Python"],
        )
        record.metadata.first_seen_at = first_seen
        silver.save(key, record)

    runner.run(run_id="gold-test", generated_at=datetime(2026, 8, 25, tzinfo=UTC))

    rows = gold.load("current_opportunities/mart")["opportunities"]
    assert [row["job_id"] for row in rows] == ["c-newest", "a-tie", "z-tie", "b-older"]


def test_gold_reports_last_seen_from_lifecycle(tmp_path: Path) -> None:
    """Silver's last_seen_at is when its version was written; lifecycle state is current."""
    runner, silver, gold = build_runner(tmp_path)
    record = posting(
        "data-engineer",
        title="Data Engineer",
        normalized_title="Data Engineer",
        family="data_engineering",
        employer="Example Data",
        location="Remote - United States",
        region="United States",
        workplace=WorkplaceType.REMOTE,
        skills=["Python", "SQL"],
    )
    record.metadata.first_seen_at = datetime(2026, 8, 1, tzinfo=UTC)
    record.metadata.last_seen_at = datetime(2026, 8, 3, tzinfo=UTC)
    silver.save("fixture/data-engineer", record)
    gold.save(
        "lifecycle/state",
        LifecycleState(
            updated_at=datetime(2026, 8, 25, tzinfo=UTC),
            last_collection_run_id="collection-test",
            entries={
                "data-engineer": LifecycleEntry(
                    target_name="example-data",
                    source_name="fixture",
                    source_reference="data-engineer",
                    job_id="data-engineer",
                    external_id="data-engineer",
                    title="Data Engineer",
                    employer="Example Data",
                    profile_name="fixture-profile",
                    query_names=["data-engineering"],
                    status=LifecycleStatus.ACTIVE,
                    first_seen_at=datetime(2026, 8, 1, tzinfo=UTC),
                    last_seen_at=datetime(2026, 8, 24, tzinfo=UTC),
                    last_changed_at=datetime(2026, 8, 3, tzinfo=UTC),
                    content_hash="fixture-hash",
                    observation_count=20,
                )
            },
        ).model_dump(mode="json"),
    )

    runner.run(run_id="gold-test", generated_at=datetime(2026, 8, 25, tzinfo=UTC))

    (row,) = gold.load("current_opportunities/mart")["opportunities"]
    assert row["last_seen_at"] == "2026-08-24T00:00:00+00:00"
    assert row["days_since_last_seen"] == 1


def test_gold_runner_isolates_invalid_silver_and_has_stable_fingerprint(
    tmp_path: Path,
) -> None:
    runner, silver, gold = build_runner(tmp_path)
    silver.save(
        "fixture/valid",
        posting(
            "valid",
            title="Software Engineer",
            normalized_title="Software Engineer",
            family="software_engineering",
            employer="Example",
            location="Remote",
            region="Florida",
            workplace=WorkplaceType.REMOTE,
            skills=["Java"],
        ),
    )
    invalid = silver.path_for("fixture/invalid", ".json")
    invalid.parent.mkdir(parents=True, exist_ok=True)
    invalid.write_text(json.dumps({"not": "a posting"}), encoding="utf-8")

    first = runner.run(generated_at=datetime(2026, 8, 25, tzinfo=UTC))
    second = runner.run(generated_at=datetime(2026, 8, 26, tzinfo=UTC))
    manifest = gold.load("manifest/latest")

    assert first.silver_records_found == 2
    assert first.records_analyzed == 1
    assert first.failed == 1
    assert first.input_fingerprint == second.input_fingerprint
    assert manifest["invalid_silver_records"] == 1
    assert manifest["failures"][0]["record"] == "fixture/invalid.json"


def test_gold_runner_handles_empty_silver_layer(tmp_path: Path) -> None:
    runner, _, gold = build_runner(tmp_path)

    result = runner.run(generated_at=datetime(2026, 8, 25, tzinfo=UTC))

    assert result.records_analyzed == 0
    assert result.failed == 0
    assert gold.load("skills/summary")["coverage"]["posting_share"] == 0.0
    assert not any("relevance" in name for name in result.outputs)
    mart = gold.load("current_opportunities/mart")
    assert mart["opportunities"] == []
    assert mart["coverage"]["lifecycle_tracking_share"] == 0.0


def test_watchlist_postings_stay_out_of_market_summaries(tmp_path: Path) -> None:
    runner, silver, gold = build_runner(tmp_path)
    for name in ("one", "two"):
        silver.save(
            f"fixture/{name}",
            posting(
                name,
                title="Data Engineer",
                normalized_title="Data Engineer",
                family="data_engineering",
                employer="Example Data",
                location="Remote - United States",
                region="United States",
                workplace=WorkplaceType.REMOTE,
                skills=["Python", "SQL"],
                salary=(100_000, 140_000),
            ),
        )
    watched = posting(
        "watched",
        title="Quantum Widget Wrangler",
        normalized_title="Quantum Widget Wrangler",
        family="widgets",
        employer="Example Watch Co",
        location="Reykjavik",
        region="Iceland",
        workplace=WorkplaceType.ONSITE,
        skills=["Zymurgy"],
        salary=(900_000, 990_000),
    )
    watched.metadata.watchlist = True
    silver.save("fixture/watched", watched)

    result = runner.run(run_id="gold-test", generated_at=datetime(2026, 8, 25, tzinfo=UTC))

    for name in ("skills", "titles", "employers", "locations", "salaries"):
        text = json.dumps(gold.load(f"{name}/summary"))
        for marker in ("Zymurgy", "Quantum Widget", "Example Watch Co", "Reykjavik", "990000"):
            assert marker not in text, (name, marker)
    opportunities = gold.load("current_opportunities/mart")["opportunities"]
    assert "watched" in {row["job_id"] for row in opportunities}
    manifest = gold.load("manifest/latest")
    assert manifest["excluded_watchlist"] == 1
    assert manifest["market_records"] == 2
    assert manifest["records_analyzed"] == 3
    assert result.summary()["excluded_watchlist"] == 1
    assert result.summary()["market_records"] == 2
