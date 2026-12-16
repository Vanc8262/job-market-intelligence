"""Tests for the versioned posting feed (`gold/feed/`) read by job-search-agent."""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Iterable, Mapping
from collections.abc import Set as AbstractSet
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, get_type_hints

import pytest
from jsonschema import Draft202012Validator

import analytics.feed as feed_module
from analytics.feed import (
    FeedLine,
    FeedRequirementLine,
    FeedResult,
    build_configured_feed,
    build_feed,
    feed_line,
    schema_bytes,
    schema_hash,
)
from models.job_posting import (
    CompanyInfo,
    DescriptionInfo,
    EmploymentType,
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
from pipeline.board_health import BOARD_HEALTH_KEY, BOARD_STATES, LOCAL_BOARD_HEALTH_KEY
from processors.requirements import Requirement, RequirementKind
from storage import GoldStorage, SilverStorage
from tests.support.targets import COHORT_FIELDS
from utils.config import Config, FeedConfig

GENERATED_AT = datetime(2026, 12, 1, 18, 0, tzinfo=UTC)
FIRST_SEEN = datetime(2026, 11, 2, 10, 30, tzinfo=UTC)
CHANGELOG_SOURCE = Path(__file__).resolve().parents[1] / "config" / "feed" / "CHANGELOG.md"
COMMITTED_SCHEMA = CHANGELOG_SOURCE.parent / "schema-1.2.json"
PRIVATE_FIELDS = {"last_seen_at", "lifecycle_status", "target", "watchlist", "superseded_by"}


def silver(
    job_id: str,
    *,
    target: str | None = "example-greenhouse",
    source: str = "greenhouse",
    external_id: str | None = None,
    title: str = "Data Analyst",
    location: str = "Austin, TX",
    country: str | None = "United States",
    country_source: str | None = "matched",
    status: PostingStatus = PostingStatus.ACTIVE,
    salary: SalaryInfo | None = None,
    first_seen_at: datetime = FIRST_SEEN,
    updated_at: datetime = datetime(2026, 11, 30, tzinfo=UTC),
    superseded_by: str | None = None,
    description: str = "Requirements\n- 2+ years of experience with Python and SQL",
) -> JobPosting:
    """Return a synthetic Silver posting as processing and the lifecycle leave it."""
    return JobPosting(
        metadata=PostingMetadata(
            job_id=job_id,
            status=status,
            first_seen_at=first_seen_at,
            target=target,
            superseded_by=superseded_by,
            cohort="2026-10-original",
            collection_mode="queried",
        ),
        source=SourceInfo(
            name=source,
            source_type=SourceType.ATS,
            external_id=external_id if external_id is not None else f"ext-{job_id}",
            url=f"https://jobs.example.com/{job_id}",
        ),
        company=CompanyInfo(name="Example Co", normalized_name="example co"),
        position=PositionInfo(
            title=title, normalized_title=title, family="data_analytics", seniority="mid"
        ),
        location=LocationInfo(
            raw=location,
            city="Austin" if country else None,
            region="TX" if country else None,
            country=country,
            country_source=country_source,  # type: ignore[arg-type]
            workplace_type=WorkplaceType.HYBRID,
        ),
        salary=salary or SalaryInfo(),
        employment_type=EmploymentType.FULL_TIME,
        description=DescriptionInfo(clean_text=description),
        skills=SkillInfo(explicit=["python", "sql"]),
        created_at=datetime(2026, 11, 1, tzinfo=UTC),
        updated_at=updated_at,
    )


def summary(
    *targets: tuple[str, bool],
    finished_at: str = "2026-12-01T15:00:00+00:00",
    items: Iterable[Mapping[str, object]] = (),
) -> dict[str, object]:
    """Return a collection summary shaped like ``CandidateCollectionResult.summary()``.

    ``items`` are extra target items (``outcome``, ``budget_stop`` ...) given in full.
    """
    return {
        "run_id": "run-20261201",
        "finished_at": finished_at,
        "targets": [{"target": name, "succeeded": ok} for name, ok in targets]
        + [dict(item) for item in items],
    }


def settings() -> FeedConfig:
    return FeedConfig(version=1, feed_version="1.2", output_dir="feed", requirement_lines_limit=40)


def build(
    postings: Iterable[JobPosting],
    out: Path,
    collection: Mapping[str, object] | None = None,
    *,
    generated_at: datetime = GENERATED_AT,
    quality: Mapping[str, object] | None = None,
    dead_targets: AbstractSet[str] = frozenset(),
    board_states: Mapping[str, str] | None = None,
) -> FeedResult:
    return build_feed(
        postings,
        collection if collection is not None else summary(("example-greenhouse", True)),
        settings(),
        out,
        generated_at=generated_at,
        quality=quality,
        dead_targets=dead_targets,
        board_states=board_states,
    )


def lines(out: Path, target: str = "example-greenhouse") -> list[dict[str, Any]]:
    path = out / "postings" / f"{target}.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def all_lines(out: Path) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for path in sorted((out / "postings").glob("*.jsonl")):
        found.extend(json.loads(line) for line in path.read_text(encoding="utf-8").splitlines())
    return found


def manifest(out: Path) -> dict[str, Any]:
    return dict(json.loads((out / "manifest.json").read_text(encoding="utf-8")))


def written_schema(out: Path) -> dict[str, Any]:
    return dict(json.loads((out / "schema.json").read_text(encoding="utf-8")))


def hourly_salary() -> SalaryInfo:
    return SalaryInfo(
        min_amount=41600,
        max_amount=52000,
        currency="USD",
        pay_period=PayPeriod.YEARLY,
        raw_text="$20 - $25 per hour",
        posted_min_amount=20,
        posted_max_amount=25,
        posted_pay_period=PayPeriod.HOURLY,
    )


def test_every_line_validates_against_schema(tmp_path: Path) -> None:
    postings = [
        silver("a1"),
        silver("a2", salary=hourly_salary()),
        silver("a3", country=None, country_source=None, location="Remote"),
    ]
    build(postings, tmp_path)

    validator = Draft202012Validator(written_schema(tmp_path))
    found = all_lines(tmp_path)
    assert len(found) == 3
    for line in found:
        validator.validate(line)


def test_null_country_validates(tmp_path: Path) -> None:
    build([silver("a1", country=None, country_source=None, location="Remote")], tmp_path)

    (line,) = lines(tmp_path)
    assert line["country"] is None
    assert line["country_source"] is None
    Draft202012Validator(written_schema(tmp_path)).validate(line)


def test_country_source_on_every_line_with_a_country(tmp_path: Path) -> None:
    postings = [
        silver("a1", country_source="stated"),
        silver("a2", country_source="matched"),
        silver("a3", country_source="default"),
    ]
    build(postings, tmp_path)

    found = all_lines(tmp_path)
    assert {line["country_source"] for line in found} == {"stated", "matched", "default"}
    assert all(line["country_source"] for line in found if line["country"] is not None)


def test_manifest_row_count_matches_lines(tmp_path: Path) -> None:
    postings = [silver("a1"), silver("a2"), silver("b1", target="example-lever", source="lever")]
    result = build(
        postings, tmp_path, summary(("example-greenhouse", True), ("example-lever", True))
    )

    assert manifest(tmp_path)["row_count"] == len(all_lines(tmp_path)) == 3
    assert result.manifest["row_count"] == 3


def test_lines_sorted_by_posting_key(tmp_path: Path) -> None:
    postings = [silver("a1", external_id="300"), silver("a2", external_id="100")]
    postings.append(silver("a3", external_id="200"))
    build(postings, tmp_path)

    keys = [line["posting_key"] for line in lines(tmp_path)]
    assert keys == sorted(keys)
    assert keys == [
        "greenhouse:example-greenhouse:100",
        "greenhouse:example-greenhouse:200",
        "greenhouse:example-greenhouse:300",
    ]


def test_one_line_per_posting_key(tmp_path: Path) -> None:
    older = silver("a1", external_id="77", updated_at=datetime(2026, 11, 20, tzinfo=UTC))
    newer = silver(
        "a2",
        external_id="77",
        title="Senior Data Analyst",
        updated_at=datetime(2026, 11, 25, tzinfo=UTC),
    )
    result = build([older, newer], tmp_path)

    found = lines(tmp_path)
    assert len(found) == 1
    assert found[0]["job_id"] == "a2"
    assert found[0]["title"] == "Senior Data Analyst"
    assert result.collapsed_duplicates == 1


def test_posting_key_format(tmp_path: Path) -> None:
    posting = silver("w1", target="example-workday", source="workday", external_id="R12618")
    line = feed_line(posting, 40)

    assert line is not None
    assert line.posting_key == "workday:example-workday:R12618"


def test_same_external_id_on_two_targets_gives_two_keys(tmp_path: Path) -> None:
    postings = [
        silver("w1", target="example-workday", source="workday", external_id="R12618"),
        silver("w2", target="sample-workday", source="workday", external_id="R12618"),
    ]
    result = build(postings, tmp_path, summary(("example-workday", True), ("sample-workday", True)))

    keys = sorted(line["posting_key"] for line in all_lines(tmp_path))
    assert keys == ["workday:example-workday:R12618", "workday:sample-workday:R12618"]
    assert result.collapsed_duplicates == 0


def test_unkeyed_posting_is_counted_not_written(tmp_path: Path) -> None:
    postings = [silver("a1"), silver("a2", target=None), silver("a3", external_id="")]
    result = build(postings, tmp_path)

    assert [line["job_id"] for line in all_lines(tmp_path)] == ["a1"]
    assert result.unkeyed_postings == 2
    assert result.summary()["unkeyed_postings"] == 2
    assert feed_line(silver("a2", target=None), 40) is None


def test_no_salary_line_has_null_currency_and_period(tmp_path: Path) -> None:
    posting = silver("a1")
    assert posting.salary.currency == "USD"  # Silver's default, not stated by the posting
    build([posting], tmp_path)

    (line,) = lines(tmp_path)
    salary_fields = [
        "salary_min",
        "salary_max",
        "salary_currency",
        "salary_period",
        "salary_min_posted",
        "salary_max_posted",
        "salary_period_posted",
    ]
    assert {name: line[name] for name in salary_fields} == dict.fromkeys(salary_fields)


def test_posted_salary_fields_in_lines(tmp_path: Path) -> None:
    build([silver("a1", salary=hourly_salary())], tmp_path)

    (line,) = lines(tmp_path)
    assert line["salary_min_posted"] == 20
    assert line["salary_max_posted"] == 25
    assert line["salary_period_posted"] == "hourly"
    assert line["salary_min"] == 41600
    assert line["salary_max"] == 52000
    assert line["salary_period"] == "yearly"
    assert line["salary_currency"] == "USD"


def test_feed_has_only_public_fields(tmp_path: Path) -> None:
    postings = [silver("a1", salary=hourly_salary()), silver("a2", country=None)]
    build(postings, tmp_path)

    properties = set(written_schema(tmp_path)["properties"])
    assert properties == set(FeedLine.model_fields)
    for line in all_lines(tmp_path):
        assert set(line) == properties
        assert not set(line) & PRIVATE_FIELDS
        for requirement in line["requirement_lines"]:
            assert set(requirement) == {"text", "kind", "required"}


def test_unchanged_run_rewrites_no_feed_file(tmp_path: Path) -> None:
    postings = [silver("a1"), silver("a2", salary=hourly_salary())]
    first = build(postings, tmp_path)
    assert first.files_written > 0
    tracked = [tmp_path / "postings" / "example-greenhouse.jsonl"]
    tracked += [tmp_path / "schema.json", tmp_path / "CHANGELOG.md"]
    old_time = 1_700_000_000
    for path in tracked:
        os.utime(path, (old_time, old_time))
    before = {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in tracked}

    second = build(postings, tmp_path, generated_at=datetime(2026, 12, 2, 18, 0, tzinfo=UTC))

    assert second.files_written == 0
    assert second.files_unchanged == len(tracked)
    assert {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in tracked} == before
    assert manifest(tmp_path)["generated_at"] == "2026-12-02T18:00:00Z"


def test_feed_version_is_major_minor_string(tmp_path: Path) -> None:
    build([silver("a1")], tmp_path)

    assert manifest(tmp_path)["feed_version"] == "1.2"
    assert written_schema(tmp_path)["feed_version"] == "1.2"
    assert written_schema(tmp_path)["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert Config().feed.feed_version == "1.2"
    with pytest.raises(ValueError):
        FeedConfig(version=1, feed_version="1", output_dir="feed", requirement_lines_limit=40)


def test_schema_hash_matches_schema_file_bytes(tmp_path: Path) -> None:
    build([silver("a1")], tmp_path)

    path = tmp_path / "schema.json"
    assert path.read_bytes() == COMMITTED_SCHEMA.read_bytes()  # copied byte for byte
    expected = "sha256:" + hashlib.sha256(COMMITTED_SCHEMA.read_bytes()).hexdigest()
    assert manifest(tmp_path)["schema_hash"] == expected
    assert schema_hash(path.read_bytes()) == expected


def test_schema_bytes_are_deterministic() -> None:
    first = COMMITTED_SCHEMA.read_bytes()

    assert schema_bytes("1.2") == schema_bytes("1.2")
    assert first.endswith(b"}\n")
    assert not first.endswith(b"}\n\n")
    assert b"\r" not in first
    assert b'\n  "$schema"' in first  # 2-space indent, sorted keys ("$" sorts first)


def test_committed_schema_matches_the_line_model() -> None:
    # The feed publishes config/feed/schema-<feed_version>.json, never a schema generated
    # on the CI runner, so schema_hash moves only when this file is changed on purpose.
    version = Config().feed.feed_version
    committed = (CHANGELOG_SOURCE.parent / f"schema-{version}.json").read_bytes()

    assert schema_bytes(version) == committed, (
        "FeedLine (or pydantic's JSON Schema output) no longer matches "
        f"config/feed/schema-{version}.json. Decide the version change: a new optional "
        "field or enum value is MINOR, a removed or retyped field is MAJOR. Bump "
        "feed_version in config/feed.yaml, add a config/feed/CHANGELOG.md entry and commit "
        "the new schema file from analytics.feed.schema_bytes(). If the change is cosmetic "
        "(a docstring or pydantic upgrade), restore the old output instead."
    )


# Earlier schema files must stay byte-identical (CLAUDE.md rule 10, config/feed/CHANGELOG.md).
EARLIER_SCHEMA_SHA256 = {
    "1.0": "0c6f53b9e0029bc969c4854a57ac4773c304bf83969808fb5a04dfecec6b817a",
    "1.1": "aad88269916d5ba40659e2b4b73f10b80e43c493cc6cd9135ba340629f9ec910",
}


@pytest.mark.parametrize("version", sorted(EARLIER_SCHEMA_SHA256))
def test_earlier_schema_files_are_byte_identical(version: str) -> None:
    path = CHANGELOG_SOURCE.parent / f"schema-{version}.json"

    assert hashlib.sha256(path.read_bytes()).hexdigest() == EARLIER_SCHEMA_SHA256[version]


@pytest.mark.parametrize(("old_version", "new_version"), [("1.0", "1.1"), ("1.1", "1.2")])
def test_manifest_only_versions_keep_the_line_schema(old_version: str, new_version: str) -> None:
    # 1.1 and 1.2 changed the manifest only; each line schema is the previous one apart from
    # its version value.
    old = json.loads(
        (CHANGELOG_SOURCE.parent / f"schema-{old_version}.json").read_text(encoding="utf-8")
    )
    new = json.loads(
        (CHANGELOG_SOURCE.parent / f"schema-{new_version}.json").read_text(encoding="utf-8")
    )

    assert old.pop("feed_version") == old_version
    assert new.pop("feed_version") == new_version
    assert old == new


def test_missing_committed_schema_is_a_failure(tmp_path: Path) -> None:
    result = build_feed(
        [silver("a1")],
        summary(("example-greenhouse", True)),
        settings(),
        tmp_path / "feed",
        generated_at=GENERATED_AT,
        schema_source=tmp_path / "schema-9.9.json",
    )

    assert result.failures == ["read schema source: No such file or directory"]
    assert not (tmp_path / "feed" / "schema.json").exists()
    assert manifest(tmp_path / "feed")["schema_hash"] is None


def test_changelog_top_entry_matches_feed_version(tmp_path: Path) -> None:
    text = CHANGELOG_SOURCE.read_text(encoding="utf-8")
    headings = [line for line in text.splitlines() if line.startswith("## ")]

    assert headings, "config/feed/CHANGELOG.md has no version entry"
    assert headings[0].startswith(f"## {Config().feed.feed_version} ")
    # The 1.2 entry names the manifest's board_state field and each of its five values.
    entry_1_2 = next(part for part in text.split("\n## ") if part.startswith("1.2 "))
    assert "`board_state`" in entry_1_2
    for state in BOARD_STATES:
        assert f"`{state}`" in entry_1_2, state
    build([silver("a1")], tmp_path)
    assert (tmp_path / "CHANGELOG.md").read_bytes() == CHANGELOG_SOURCE.read_bytes()


def test_edited_posting_keeps_key_and_first_seen_in_feed(tmp_path: Path) -> None:
    # Silver as Task 11a leaves an edit: the old record superseded (DUPLICATE), the new one
    # active with the original first_seen_at carried over.
    old = silver(
        "old",
        external_id="55",
        title="Data Analyst",
        status=PostingStatus.DUPLICATE,
        superseded_by="new",
        first_seen_at=FIRST_SEEN,
        updated_at=datetime(2026, 11, 20, tzinfo=UTC),
    )
    new = silver(
        "new",
        external_id="55",
        title="Data Analyst II",
        first_seen_at=FIRST_SEEN,
        updated_at=datetime(2026, 11, 28, tzinfo=UTC),
    )
    result = build([old, new], tmp_path)

    (line,) = lines(tmp_path)
    assert line["posting_key"] == "greenhouse:example-greenhouse:55"
    assert line["job_id"] == "new"
    assert line["title"] == "Data Analyst II"
    assert datetime.fromisoformat(line["first_seen_at"]) == FIRST_SEEN
    assert result.collapsed_duplicates == 0


def test_failed_target_keeps_last_successful_run(tmp_path: Path) -> None:
    t0 = "2026-11-30T15:00:00+00:00"
    build([silver("a1", target="T1")], tmp_path, summary(("T1", True), finished_at=t0))
    assert manifest(tmp_path)["targets"] == [
        {
            "name": "T1",
            "last_successful_run": t0,
            "last_run_outcome": "succeeded",
            "board_state": None,
        }
    ]

    build(
        [silver("a1", target="T1")],
        tmp_path,
        summary(("T1", False), ("T2", False), finished_at="2026-12-01T15:00:00+00:00"),
    )

    assert manifest(tmp_path)["targets"] == [
        {
            "name": "T1",
            "last_successful_run": t0,
            "last_run_outcome": "failed",
            "board_state": None,
        },
        {
            "name": "T2",
            "last_successful_run": None,
            "last_run_outcome": "failed",
            "board_state": None,
        },
    ]


def test_budget_stopped_target_keeps_last_successful_run(tmp_path: Path) -> None:
    t0 = "2026-11-30T15:00:00+00:00"
    build([silver("a1", target="T1")], tmp_path, summary(("T1", True), finished_at=t0))
    stopped = {"succeeded": True, "outcome": "succeeded", "budget_stop": "4 throttled requests"}

    build(
        [silver("a1", target="T1")],
        tmp_path,
        summary(
            items=[{"target": "T1", **stopped}, {"target": "T2", **stopped}],
            finished_at="2026-12-01T15:00:00+00:00",
        ),
    )

    assert manifest(tmp_path)["targets"] == [
        {
            "name": "T1",
            "last_successful_run": t0,
            "last_run_outcome": "partial",
            "board_state": None,
        },
        {
            "name": "T2",
            "last_successful_run": None,
            "last_run_outcome": "partial",
            "board_state": None,
        },
    ]


def test_last_run_outcome_per_target(tmp_path: Path) -> None:
    build([silver("a1", target="T0")], tmp_path, summary(("T0", True)))

    build(
        [silver("a1", target="T0")],
        tmp_path,
        summary(
            ("ok", True),
            ("bad", False),
            items=[
                {"target": "off", "succeeded": False, "outcome": "skipped: disabled"},
                {"target": "late", "succeeded": False, "outcome": "skipped: budget"},
                {"target": "err", "succeeded": False, "outcome": "failed"},
            ],
        ),
    )

    outcomes = {item["name"]: item["last_run_outcome"] for item in manifest(tmp_path)["targets"]}
    assert outcomes == {
        "T0": None,
        "ok": "succeeded",
        "bad": "failed",
        "off": "skipped",
        "late": "skipped",
        "err": "failed",
    }


def test_manifest_reports_quality_gate(tmp_path: Path) -> None:
    build([silver("a1")], tmp_path, quality={"passed": True, "failed_metrics": []})
    assert manifest(tmp_path)["quality_gate"] == {"passed": True, "failed_checks": []}

    build(
        [silver("a1")],
        tmp_path,
        quality={"passed": False, "failed_metrics": ["known_country_coverage", "b_metric"]},
    )
    assert manifest(tmp_path)["quality_gate"] == {
        "passed": False,
        "failed_checks": ["b_metric", "known_country_coverage"],
    }

    build([silver("a1")], tmp_path)
    assert manifest(tmp_path)["quality_gate"] is None


def test_configured_feed_passes_quality_to_manifest(tmp_path: Path) -> None:
    config = Config()
    config.settings.paths.gold_dir = str(tmp_path / "gold")
    config.settings.paths.silver_dir = str(tmp_path / "silver")
    quality = {"passed": False, "failed_metrics": ["known_country_coverage"]}

    build_configured_feed(config, generated_at=GENERATED_AT, quality=quality)

    out = tmp_path / "gold" / config.feed.output_dir
    assert manifest(out)["quality_gate"] == {
        "passed": False,
        "failed_checks": ["known_country_coverage"],
    }


def test_new_target_adds_a_file_without_version_change(tmp_path: Path) -> None:
    build([silver("a1")], tmp_path)
    schema_before = (tmp_path / "schema.json").read_bytes()
    first = manifest(tmp_path)

    postings = [silver("a1"), silver("b1", target="example-ashby", source="ashby")]
    build(postings, tmp_path, summary(("example-greenhouse", True), ("example-ashby", True)))

    assert (tmp_path / "postings" / "example-ashby.jsonl").exists()
    second = manifest(tmp_path)
    assert second["feed_version"] == first["feed_version"] == "1.2"
    assert second["schema_hash"] == first["schema_hash"]
    assert (tmp_path / "schema.json").read_bytes() == schema_before
    assert [target["name"] for target in second["targets"]] == [
        "example-ashby",
        "example-greenhouse",
    ]


def test_removed_target_file_is_deleted(tmp_path: Path) -> None:
    postings = [silver("a1"), silver("b1", target="example-lever", source="lever")]
    build(postings, tmp_path, summary(("example-greenhouse", True), ("example-lever", True)))
    stale = tmp_path / "postings" / "example-lever.jsonl"
    assert stale.exists()

    closed = silver("b1", target="example-lever", source="lever", status=PostingStatus.REMOVED)
    result = build(
        [silver("a1"), closed],
        tmp_path,
        summary(("example-greenhouse", True), ("example-lever", True)),
    )

    assert not stale.exists()
    assert result.files_removed == 1
    assert manifest(tmp_path)["row_count"] == 1


def test_inactive_and_superseded_postings_are_left_out(tmp_path: Path) -> None:
    postings = [
        silver("a1"),
        silver("a2", status=PostingStatus.REMOVED),
        silver("a3", status=PostingStatus.EXPIRED),
        silver("a4", status=PostingStatus.UNKNOWN),
        silver("a5", status=PostingStatus.DUPLICATE, superseded_by="a1"),
    ]
    build(postings, tmp_path)

    assert [line["job_id"] for line in all_lines(tmp_path)] == ["a1"]


def test_requirement_lines_come_from_the_description(tmp_path: Path) -> None:
    build([silver("a1")], tmp_path)

    (line,) = lines(tmp_path)
    assert line["skills"] == ["python", "sql"]
    assert line["requirement_lines"] == [
        {"text": "2+ years of experience with Python and SQL", "kind": "skill", "required": True}
    ]


def test_first_seen_is_earliest_across_colliding_active_records(tmp_path: Path) -> None:
    # Two active records share a key (an edit the lifecycle has not superseded yet): the
    # line comes from the newer record but keeps the earliest first sighting.
    early = datetime(2026, 10, 1, tzinfo=UTC)
    old = silver(
        "old", external_id="55", first_seen_at=early, updated_at=datetime(2026, 11, 1, tzinfo=UTC)
    )
    new = silver(
        "new",
        external_id="55",
        title="Data Analyst II",
        first_seen_at=datetime(2026, 11, 5, tzinfo=UTC),
        updated_at=datetime(2026, 11, 28, tzinfo=UTC),
    )

    result = build([old, new], tmp_path)

    (line,) = lines(tmp_path)
    assert line["job_id"] == "new"
    assert datetime.fromisoformat(line["first_seen_at"]) == early
    assert result.collapsed_duplicates == 1


def test_equal_updated_at_keeps_the_highest_job_id(tmp_path: Path) -> None:
    same = datetime(2026, 11, 28, tzinfo=UTC)
    postings = [
        silver("job-b", external_id="55", title="Second", updated_at=same),
        silver("job-a", external_id="55", title="First", updated_at=same),
    ]

    build(postings, tmp_path)

    (line,) = lines(tmp_path)
    assert line["job_id"] == "job-b"


def test_unsafe_target_name_is_a_failure_not_a_file(tmp_path: Path) -> None:
    result = build([silver("a1"), silver("b1", target="../outside")], tmp_path)

    assert result.failures == ["posting b1: unsafe target name"]
    assert [path.name for path in (tmp_path / "postings").iterdir()] == ["example-greenhouse.jsonl"]
    assert not (tmp_path.parent / "outside.jsonl").exists()


def test_target_with_a_failed_posting_keeps_its_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A systematic per-posting failure (for example a requirement kind the line model does
    # not know) must never read as closures: the target's published file stays as it was.
    lever = {"target": "example-lever", "source": "lever"}
    collection = summary(("example-greenhouse", True), ("example-lever", True))
    build([silver("a1"), silver("b1", **lever), silver("b2", **lever)], tmp_path, collection)
    kept = tmp_path / "postings" / "example-lever.jsonl"
    old_time = 1_700_000_000
    os.utime(kept, (old_time, old_time))
    before = (kept.read_bytes(), kept.stat().st_mtime_ns)
    real_feed_line = feed_module.feed_line

    def failing_feed_line(posting: JobPosting, limit: int) -> FeedLine | None:
        if posting.metadata.job_id == "b1":
            raise ValueError("unknown requirement kind")
        return real_feed_line(posting, limit)

    monkeypatch.setattr(feed_module, "feed_line", failing_feed_line)
    edited = silver("b2", title="Data Analyst II", **lever)

    result = build([silver("a1"), silver("b1", **lever), edited], tmp_path, collection)

    assert result.failures == ["posting b1: ValueError"]
    assert (kept.read_bytes(), kept.stat().st_mtime_ns) == before
    assert result.files_removed == 0
    assert manifest(tmp_path)["row_count"] == 3
    assert [target["name"] for target in manifest(tmp_path)["targets"]] == [
        "example-greenhouse",
        "example-lever",
    ]


def test_target_whose_only_posting_fails_keeps_its_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lever = {"target": "example-lever", "source": "lever"}
    collection = summary(("example-greenhouse", True), ("example-lever", True))
    build([silver("a1"), silver("b1", **lever)], tmp_path, collection)
    kept = tmp_path / "postings" / "example-lever.jsonl"
    before = kept.read_bytes()
    real_feed_line = feed_module.feed_line

    def failing_feed_line(posting: JobPosting, limit: int) -> FeedLine | None:
        if posting.metadata.job_id == "b1":
            raise ValueError("unknown requirement kind")
        return real_feed_line(posting, limit)

    monkeypatch.setattr(feed_module, "feed_line", failing_feed_line)

    result = build([silver("a1"), silver("b1", **lever)], tmp_path, collection)

    assert kept.read_bytes() == before
    assert result.files_removed == 0
    assert result.failures == ["posting b1: ValueError"]
    assert manifest(tmp_path)["row_count"] == 2


def test_no_silver_postings_never_deletes_published_files(tmp_path: Path) -> None:
    build([silver("a1")], tmp_path)
    kept = tmp_path / "postings" / "example-greenhouse.jsonl"
    before = kept.read_bytes()

    result = build([], tmp_path)

    assert kept.read_bytes() == before
    assert result.files_removed == 0
    assert result.failures == ["no Silver postings: kept 1 published posting files"]


def test_requirement_kind_is_shared_with_the_feed_line() -> None:
    # One type for both: adding a kind in processors/requirements.py changes the feed schema
    # (a MINOR feed_version bump and a CHANGELOG entry), and mypy sees every use.
    hints = get_type_hints(Requirement)
    assert hints["kind"] is RequirementKind
    assert FeedRequirementLine.model_fields["kind"].annotation is RequirementKind


def test_watchlist_postings_are_still_written_to_the_feed(tmp_path: Path) -> None:
    watched = silver("w1", target="example-watch-board")
    watched.metadata.watchlist = True
    result = build(
        [silver("a1"), watched],
        tmp_path,
        summary(("example-greenhouse", True), ("example-watch-board", True)),
    )

    assert [line["job_id"] for line in lines(tmp_path, "example-watch-board")] == ["w1"]
    assert [line["job_id"] for line in lines(tmp_path)] == ["a1"]
    assert result.failures == []


def local_summary(*targets: tuple[str, bool], finished_at: str) -> dict[str, object]:
    return {
        "mode": "local",
        "run_id": "local-1",
        "finished_at": finished_at,
        "targets": [{"target": name, "succeeded": ok} for name, ok in targets],
    }


def test_local_target_outcome_and_last_run_come_from_the_local_summary(tmp_path: Path) -> None:
    t_local = "2026-12-02T08:00:00+00:00"
    build_feed(
        [silver("a1", target="T1")],
        summary(("T1", True), finished_at="2026-12-01T15:00:00+00:00"),
        settings(),
        tmp_path,
        generated_at=GENERATED_AT,
        local_summary=local_summary(("L1", True), finished_at=t_local),
    )

    assert manifest(tmp_path)["targets"] == [
        {
            "name": "L1",
            "last_successful_run": t_local,
            "last_run_outcome": "succeeded",
            "board_state": None,
        },
        {
            "name": "T1",
            "last_successful_run": "2026-12-01T15:00:00+00:00",
            "last_run_outcome": "succeeded",
            "board_state": None,
        },
    ]


def test_failed_local_run_keeps_previous_last_successful_run(tmp_path: Path) -> None:
    t0 = "2026-12-02T08:00:00+00:00"

    def run(ok: bool, finished_at: str) -> None:
        build_feed(
            [silver("a1", target="T1")],
            summary(("T1", True)),
            settings(),
            tmp_path,
            generated_at=GENERATED_AT,
            local_summary=local_summary(("L1", ok), finished_at=finished_at),
        )

    run(True, t0)
    run(False, "2026-12-03T08:00:00+00:00")

    entry = next(t for t in manifest(tmp_path)["targets"] if t["name"] == "L1")
    assert entry == {
        "name": "L1",
        "last_successful_run": t0,
        "last_run_outcome": "failed",
        "board_state": None,
    }


def test_local_summary_wins_for_a_target_in_both(tmp_path: Path) -> None:
    build_feed(
        [silver("a1", target="T1")],
        summary(("T1", True), ("T2", True)),
        settings(),
        tmp_path,
        generated_at=GENERATED_AT,
        local_summary=local_summary(("T1", False), finished_at="2026-12-02T08:00:00+00:00"),
    )

    got = {t["name"]: t["last_run_outcome"] for t in manifest(tmp_path)["targets"]}
    assert got == {"T1": "failed", "T2": "succeeded"}


def test_manifest_without_local_summary_is_unchanged(tmp_path: Path) -> None:
    build([silver("a1", target="T1")], tmp_path, summary(("T1", True)))

    assert manifest(tmp_path)["targets"] == [
        {
            "name": "T1",
            "last_successful_run": "2026-12-01T15:00:00+00:00",
            "last_run_outcome": "succeeded",
            "board_state": None,
        }
    ]
    assert set(manifest(tmp_path)) == {
        "feed_version",
        "generated_at",
        "collection_run_id",
        "row_count",
        "schema_hash",
        "targets",
        "quality_gate",
    }
    assert manifest(tmp_path)["feed_version"] == "1.2"


def _configured(tmp_path: Path) -> Config:
    config = Config()
    config.settings.paths.gold_dir = str(tmp_path / "gold")
    config.settings.paths.silver_dir = str(tmp_path / "silver")
    return config


def test_configured_feed_reads_local_summary(tmp_path: Path) -> None:
    config = _configured(tmp_path)
    t_local = "2026-12-02T08:00:00+00:00"
    GoldStorage(config.settings.paths.gold_dir).save(
        "collection/local/latest", local_summary(("L1", True), finished_at=t_local)
    )

    build_configured_feed(config, generated_at=GENERATED_AT)

    out = tmp_path / "gold" / config.feed.output_dir
    assert manifest(out)["targets"] == [
        {
            "name": "L1",
            "last_successful_run": t_local,
            "last_run_outcome": "succeeded",
            "board_state": None,
        }
    ]


def test_configured_feed_ignores_a_non_local_summary(tmp_path: Path) -> None:
    config = _configured(tmp_path)
    bad = local_summary(("L1", True), finished_at="2026-12-02T08:00:00+00:00")
    bad["mode"] = "github"
    GoldStorage(config.settings.paths.gold_dir).save("collection/local/latest", bad)

    result = build_configured_feed(config, generated_at=GENERATED_AT)

    out = tmp_path / "gold" / config.feed.output_dir
    assert manifest(out)["targets"] == []
    assert result.failures == []


def test_dead_board_file_is_deleted_and_manifest_entry_stays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lever = {"target": "example-lever", "source": "lever"}
    t0 = "2026-11-30T15:00:00+00:00"
    build(
        [silver("a1"), silver("b1", **lever)],
        tmp_path,
        summary(("example-greenhouse", True), ("example-lever", True), finished_at=t0),
    )
    dead_file = tmp_path / "postings" / "example-lever.jsonl"
    assert dead_file.exists()
    # Even a posting of the dead target that would fail to become a line (which keeps a live
    # target's file) leaves no file behind: a dead board's postings never reach a line.
    real_feed_line = feed_module.feed_line

    def failing_feed_line(posting: JobPosting, limit: int) -> FeedLine | None:
        if posting.metadata.target == "example-lever":
            raise ValueError("unknown requirement kind")
        return real_feed_line(posting, limit)

    monkeypatch.setattr(feed_module, "feed_line", failing_feed_line)

    result = build(
        [silver("a1"), silver("b1", **lever), silver("b2", **lever)],
        tmp_path,
        summary(
            ("example-greenhouse", True),
            items=[{"target": "example-lever", "succeeded": False, "outcome": "skipped: disabled"}],
        ),
        dead_targets={"example-lever"},
        board_states={"example-greenhouse": "ok", "example-lever": "dead"},
    )

    assert not dead_file.exists()
    assert result.files_removed == 1
    assert result.failures == []
    assert [line["job_id"] for line in all_lines(tmp_path)] == ["a1"]
    assert manifest(tmp_path)["row_count"] == 1
    assert manifest(tmp_path)["targets"] == [
        {
            "name": "example-greenhouse",
            "last_successful_run": "2026-12-01T15:00:00+00:00",
            "last_run_outcome": "succeeded",
            "board_state": "ok",
        },
        {
            "name": "example-lever",
            "last_successful_run": t0,
            "last_run_outcome": "skipped",
            "board_state": "dead",
        },
    ]


def test_dead_board_keeps_the_no_silver_guard(tmp_path: Path) -> None:
    lever = {"target": "example-lever", "source": "lever"}
    build([silver("b1", **lever)], tmp_path, summary(("example-lever", True)))

    result = build([], tmp_path, summary(), dead_targets={"example-lever"})

    assert (tmp_path / "postings" / "example-lever.jsonl").exists()
    assert result.failures == ["no Silver postings: kept 1 published posting files"]


def write_targets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *targets: dict[str, object]
) -> Config:
    """Point the config at synthetic public targets and its data paths at ``tmp_path``."""
    path = tmp_path / "targets.yaml"
    path.write_text(
        json.dumps({"targets": [{**COHORT_FIELDS, "source": "lever", **one} for one in targets]}),
        encoding="utf-8",
    )
    monkeypatch.setenv("JMIP_EXTRACTOR_TARGETS_FILE", str(path))
    return _configured(tmp_path)


def lever_target(name: str, **fields: object) -> dict[str, object]:
    return {"name": name, "site": name.removeprefix("example-"), **fields}


def health_entry(**fields: object) -> dict[str, object]:
    base: dict[str, object] = {
        "added_on": COHORT_FIELDS["added_on"],
        "first_attempt_on": "2026-11-01",
        "last_attempt_on": "2026-11-30",
        "last_success_on": "2026-11-30",
        "last_nonempty_on": "2026-11-30",
        "consecutive_failed_or_empty": 0,
        "consecutive_404s": 0,
        "last_status": "ok",
    }
    return {**base, **fields}


def test_every_manifest_target_carries_board_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Without board states (a plain build_feed call) every entry still has the key.
    build([silver("a1")], tmp_path / "plain")
    assert [target["board_state"] for target in manifest(tmp_path / "plain")["targets"]] == [None]

    config = write_targets(
        tmp_path,
        monkeypatch,
        lever_target("example-ok"),
        lever_target("example-stale"),
        lever_target("example-quiet"),
        lever_target("example-gone"),
        lever_target("example-dead", dead_since="2026-11-15", dead_reason="board removed"),
    )
    gold = GoldStorage(config.settings.paths.gold_dir)
    gold.save(
        BOARD_HEALTH_KEY,
        {
            "example-ok": health_entry(),
            "example-stale": health_entry(
                last_success_on="2026-11-28",
                last_nonempty_on="2026-11-28",
                consecutive_failed_or_empty=3,
                last_status="error",
            ),
            "example-quiet": health_entry(
                last_nonempty_on="2026-11-20", consecutive_failed_or_empty=2
            ),
            "example-gone": health_entry(
                last_success_on="2026-11-27",
                last_nonempty_on="2026-11-27",
                consecutive_failed_or_empty=3,
                consecutive_404s=3,
                last_status="not_found",
            ),
        },
    )
    gold.save(
        "collection/latest",
        summary(
            ("example-ok", True),
            ("example-stale", False),
            ("example-quiet", True),
            ("example-gone", False),
            ("example-retired", True),  # in this run's summary, no longer configured
            items=[{"target": "example-dead", "succeeded": False, "outcome": "skipped: disabled"}],
        ),
    )

    build_configured_feed(config, generated_at=GENERATED_AT)

    out = tmp_path / "gold" / config.feed.output_dir
    states = {target["name"]: target["board_state"] for target in manifest(out)["targets"]}
    assert states == {
        "example-dead": "dead",  # confirmed in YAML, no health entry needed
        "example-gone": "dead_candidate",
        "example-ok": "ok",
        "example-quiet": "suspicious",
        "example-retired": None,  # removed from config: no state
        "example-stale": "stale",
    }
    assert set(states.values()) == set(BOARD_STATES) | {None}


def test_revived_board_lines_return_with_original_first_seen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = write_targets(
        tmp_path,
        monkeypatch,
        lever_target("example-ok"),
        lever_target("example-lever", dead_since="2026-11-15"),
    )
    silver_store = SilverStorage(config.settings.paths.silver_dir)
    silver_store.save("lever/a1", silver("a1", target="example-ok", source="lever"))
    silver_store.save("lever/b1", silver("b1", target="example-lever", source="lever"))
    gold = GoldStorage(config.settings.paths.gold_dir)
    gold.save("collection/latest", summary(("example-ok", True), ("example-lever", True)))
    out = tmp_path / "gold" / config.feed.output_dir
    revived_file = out / "postings" / "example-lever.jsonl"

    # Confirmed dead and not revived (its last postings are older than dead_since): no lines.
    gold.save(
        BOARD_HEALTH_KEY,
        {
            "example-ok": health_entry(),
            "example-lever": health_entry(
                last_success_on="2026-11-10", last_nonempty_on="2026-11-10"
            ),
        },
    )
    build_configured_feed(config, generated_at=GENERATED_AT)
    assert not revived_file.exists()
    assert {t["name"]: t["board_state"] for t in manifest(out)["targets"]} == {
        "example-lever": "dead",
        "example-ok": "ok",
    }

    # A probe finds postings after dead_since: the board revives and its lines come back with
    # the first_seen_at Silver kept all along.
    gold.save(
        BOARD_HEALTH_KEY,
        {"example-ok": health_entry(), "example-lever": health_entry()},
    )
    build_configured_feed(config, generated_at=GENERATED_AT)

    (line,) = lines(out, "example-lever")
    assert line["job_id"] == "b1"
    assert datetime.fromisoformat(line["first_seen_at"]) == FIRST_SEEN
    assert {t["name"]: t["board_state"] for t in manifest(out)["targets"]} == {
        "example-lever": "ok",
        "example-ok": "ok",
    }


@pytest.mark.parametrize("key", [BOARD_HEALTH_KEY, LOCAL_BOARD_HEALTH_KEY])
@pytest.mark.parametrize("broken", ["bad entry", "bad json"])
def test_malformed_board_health_file_leaves_gold_and_feed_running(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, key: str, broken: str
) -> None:
    from loguru import logger

    from analytics import SilverToGoldRunner

    secret_name = "example-secret-watch"
    config = write_targets(
        tmp_path,
        monkeypatch,
        lever_target("example-live"),
        lever_target("example-dead", dead_since="2026-11-15", dead_reason="board removed"),
    )
    silver_store = SilverStorage(config.settings.paths.silver_dir)
    silver_store.save("lever/a1", silver("a1", target="example-live", source="lever"))
    silver_store.save("lever/b1", silver("b1", target="example-dead", source="lever"))
    gold = GoldStorage(config.settings.paths.gold_dir)
    gold.save("collection/latest", summary(("example-live", True), ("example-dead", True)))
    if broken == "bad entry":
        gold.save(key, {"example-live": health_entry(), secret_name: {"last_success_on": "soon"}})
    else:
        path = gold.path_for(key, ".json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f'{{"{secret_name}": {{"last_status": ', encoding="utf-8")

    records: list[str] = []
    sink = logger.add(lambda message: records.append(message), serialize=True, level="WARNING")
    try:
        gold_result = SilverToGoldRunner(
            config, silver_storage=silver_store, gold_storage=gold
        ).run(run_id="gold-broken-health", generated_at=GENERATED_AT)
        feed_result = build_configured_feed(config, generated_at=GENERATED_AT)
    finally:
        logger.remove(sink)

    # The confirmed dead board stays out of both; the unreadable file only loses its entries.
    assert gold_result.excluded_dead_board == 1
    assert gold_result.summary()["market_records"] == 1
    out = tmp_path / "gold" / config.feed.output_dir
    assert feed_result.failures == []
    assert [line["job_id"] for line in all_lines(out)] == ["a1"]
    assert {t["name"]: t["board_state"] for t in manifest(out)["targets"]} == {
        "example-dead": "dead",
        "example-live": "ok",
    }
    warnings = [json.loads(record) for record in records]
    unreadable = [
        warning
        for warning in warnings
        if warning["record"]["extra"].get("event") == "board_health_unreadable"
    ]
    assert unreadable, "an unreadable board health file is logged"
    assert all(warning["record"]["level"]["name"] == "WARNING" for warning in unreadable)
    assert secret_name not in "".join(records)
