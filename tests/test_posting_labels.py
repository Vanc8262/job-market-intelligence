"""Posting items and label records: the population, item snapshots and answer validation."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from labeling import LabelAction, LabelSource
from labeling.postings import (
    PostingAnswers,
    PostingItem,
    PostingLabel,
    is_label_population,
    model_versions,
    posting_items,
    posting_label_store,
    validate_answers,
)
from models.job_posting import (
    CompanyInfo,
    DescriptionInfo,
    JobPosting,
    LocationInfo,
    PositionInfo,
    PostingMetadata,
    PostingStatus,
    SkillInfo,
    SourceInfo,
    SourceType,
)
from utils.config import Config

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)


def make_posting(
    job_id: str = "job-1",
    *,
    title: str = "Data Engineer",
    family: str | None = "data_engineering",
    source: str = "greenhouse",
    status: PostingStatus = PostingStatus.ACTIVE,
    watchlist: bool = False,
    is_active: bool = True,
    country: str | None = "United States",
    country_source: str | None = "stated",
    explicit: list[str] | None = None,
    inferred: list[str] | None = None,
    description: str = "Build  pipelines\n with Python.",
) -> JobPosting:
    """Return a synthetic normalized posting."""
    return JobPosting(
        metadata=PostingMetadata(
            job_id=job_id,
            content_hash=f"hash-{job_id}",
            status=status,
            watchlist=watchlist,
            is_active=is_active,
        ),
        source=SourceInfo(
            name=source,
            source_type=SourceType.ATS,
            external_id=job_id,
            url=f"https://jobs.example.com/{job_id}",
        ),
        company=CompanyInfo(name="Acme Analytics"),
        position=PositionInfo(title=title, family=family, seniority="mid"),
        location=LocationInfo(
            raw="Austin, TX",
            city="Austin",
            region="TX",
            country=country,
            country_source=country_source,  # type: ignore[arg-type]
        ),
        description=DescriptionInfo(clean_text=description),
        skills=SkillInfo(explicit=explicit or [], inferred=inferred or []),
    )


@pytest.fixture
def config() -> Config:
    return Config()


def item_for(config: Config, **kwargs: object) -> PostingItem:
    return posting_items([make_posting(**kwargs)], config)[0]  # type: ignore[arg-type]


def test_population_keeps_only_active_us_market_non_watchlist_postings() -> None:
    kept = make_posting("kept")
    others = [
        make_posting("inactive", status=PostingStatus.UNKNOWN, is_active=False),
        make_posting("duplicate", status=PostingStatus.DUPLICATE),
        make_posting("removed", status=PostingStatus.REMOVED),
        make_posting("watch", watchlist=True),
        make_posting("abroad", country="Canada"),
        make_posting("guess", country_source="default"),
    ]
    assert is_label_population(kept)
    assert not any(is_label_population(item) for item in others)


def test_item_group_is_family_by_source(config: Config) -> None:
    item = item_for(config, source="lever", family="data_analytics")
    assert item.key() == ("job-1",)
    assert item.group() == ("data_analytics", "lever")
    assert item.company == "Acme Analytics"
    assert item.predicted_country == "United States"
    assert item.location == "Austin, TX"
    assert item.url == "https://jobs.example.com/job-1"
    assert item.description_excerpt == "Build pipelines with Python."


def test_item_excerpt_is_capped(config: Config) -> None:
    item = item_for(config, description="word " * 1000)
    assert len(item.description_excerpt) == 1500


def test_missing_family_uses_fallback(config: Config) -> None:
    item = item_for(config, family=None)
    assert item.predicted_family == config.titles.fallback_family
    assert item.group()[0] == config.titles.fallback_family


def test_item_skills_are_explicit_then_inferred_unique(config: Config) -> None:
    item = item_for(config, explicit=["SQL", "Python"], inferred=["Python", "dbt", "SQL", "Spark"])
    assert item.predicted_skills == ("SQL", "Python", "dbt", "Spark")


def test_posting_items_filters_population_and_stamps_versions(config: Config) -> None:
    items = posting_items([make_posting("a"), make_posting("b", watchlist=True)], config)
    assert [item.job_id for item in items] == ["a"]
    versions = model_versions(config)
    assert items[0].titles_version == config.titles.version == versions.titles_version
    assert items[0].locations_version == config.locations.version
    assert items[0].skills_sha == versions.skills_sha
    assert len(versions.skills_sha) == 12


def answers(**kwargs: object) -> PostingAnswers:
    base: dict[str, object] = {
        "family_correct": True,
        "seniority": "correct",
        "country_correct": True,
    }
    return PostingAnswers.model_validate(base | kwargs)


def label(config: Config, **kwargs: object) -> PostingLabel:
    item = item_for(config, explicit=["SQL", "Python"])
    return PostingLabel.from_item(
        item, answers(**kwargs), sampled=True, sample_seed=7, note=None, labeled_at=NOW
    )


def test_wrong_family_needs_a_known_correct_family(config: Config) -> None:
    with pytest.raises(ValidationError):
        answers(family_correct=False)
    unknown = label(config, family_correct=False, correct_family="astrology")
    with pytest.raises(ValueError, match="astrology"):
        validate_answers(unknown, config)
    same = label(config, family_correct=False, correct_family="data_engineering")
    with pytest.raises(ValueError, match="predicted"):
        validate_answers(same, config)
    good = label(config, family_correct=False, correct_family="data_analytics")
    validate_answers(good, config)


def test_correct_family_must_not_name_a_correction(config: Config) -> None:
    with pytest.raises(ValidationError):
        answers(family_correct=True, correct_family="data_analytics")


def test_wrong_seniority_needs_a_level_or_none(config: Config) -> None:
    with pytest.raises(ValidationError):
        answers(seniority="wrong")
    bad = label(config, seniority="wrong", correct_seniority="wizard")
    with pytest.raises(ValueError, match="wizard"):
        validate_answers(bad, config)
    validate_answers(label(config, seniority="wrong", correct_seniority="senior"), config)
    validate_answers(label(config, seniority="wrong", correct_seniority="none"), config)


def test_wrong_skills_must_be_predicted_skills(config: Config) -> None:
    with pytest.raises(ValidationError, match="Rust"):
        label(config, wrong_skills=["Rust"])
    assert label(config, wrong_skills=["SQL"]).wrong_skills == ["SQL"]


def test_missed_skills_are_cleaned_and_capped(config: Config) -> None:
    messy = [" Airflow ", "airflow", "", "Data   Vault", "x" * 80] + [f"s{i}" for i in range(30)]
    cleaned = label(config, missed_skills=messy).missed_skills
    assert cleaned[:2] == ["Airflow", "Data Vault"]
    assert cleaned[2] == "x" * 60
    assert len(cleaned) == 20
    assert len(set(item.casefold() for item in cleaned)) == 20


def test_wrong_country_needs_a_country(config: Config) -> None:
    with pytest.raises(ValidationError):
        answers(country_correct=False)
    assert answers(country_correct=False, correct_country="Canada").correct_country == "Canada"


def test_correct_country_is_capped_at_80_characters(config: Config) -> None:
    assert len(answers(country_correct=False, correct_country="C" * 80).correct_country or "") == 80
    with pytest.raises(ValidationError, match="correct_country"):
        answers(country_correct=False, correct_country="C" * 81)
    # The stored record enforces the same cap when the log is read back.
    data = label(config, country_correct=False, correct_country="Canada").model_dump()
    with pytest.raises(ValidationError, match="correct_country"):
        PostingLabel.model_validate(data | {"correct_country": "C" * 81})


def test_label_round_trips_through_the_store(
    config: Config, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config.settings.paths, "labels_dir", tmp_path)
    store = posting_label_store(config)
    assert store.path == tmp_path / "postings.jsonl"
    entry = label(config, wrong_skills=["SQL"], missed_skills=["dbt"])
    store.append(entry)
    (read,) = store.read()
    assert read == entry
    assert read.source is LabelSource.QUEUE
    assert read.sampled and read.sample_seed == 7
    assert read.key() == ("job-1",)
    assert read.group() == ("data_engineering", "greenhouse")
    assert read.predicted_skills == ["SQL", "Python"]
    line = store.path.read_text(encoding="utf-8")
    assert line.rstrip().endswith('"labeled_at":"2026-12-15T12:00:00Z"}')
    assert "\n" not in line.rstrip("\n")


def test_withdraw_entry_skips_answer_validation(config: Config) -> None:
    entry = PostingLabel.from_item(
        item_for(config),
        answers(),
        sampled=False,
        sample_seed=None,
        note=" gone ",
        labeled_at=NOW,
    )
    withdrawn = entry.model_copy(update={"action": LabelAction.WITHDRAW})
    assert withdrawn.withdrawn
    assert entry.note == "gone"
    # Default answers plus a wrong skill is invalid for a label but ignored on a withdrawal.
    data = withdrawn.model_dump() | {"wrong_skills": ["Rust"]}
    assert PostingLabel.model_validate(data).wrong_skills == ["Rust"]


def test_model_versions_change_when_skills_config_changes(
    config: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = model_versions(config)
    assert model_versions(config) == before
    edited = config.skills.model_copy(deep=True)
    edited.categories["test_only"] = ["Zork"]
    monkeypatch.setattr(config, "_skills", edited)
    after = model_versions(config)
    assert after.skills_sha != before.skills_sha
    assert after.titles_version == before.titles_version


def test_correct_seniority_must_not_accompany_a_correct_answer(config: Config) -> None:
    with pytest.raises(ValidationError, match="correct_seniority"):
        answers(seniority="correct", correct_seniority="senior")
    with pytest.raises(ValidationError, match="correct_seniority"):
        answers(seniority="unclear", correct_seniority="senior")


def test_correct_country_must_not_accompany_a_correct_answer() -> None:
    with pytest.raises(ValidationError, match="correct_country"):
        answers(country_correct=True, correct_country="Canada")


def _cli_fixture(tmp_path: Path) -> tuple[Path, Path]:
    """Write synthetic Silver (one stratum of two, one broken file) and a one-label log."""
    silver = tmp_path / "silver"
    silver.mkdir()
    for job_id in ("a", "b"):
        (silver / f"{job_id}.json").write_text(
            make_posting(job_id, title="Secret Title").model_dump_json(), encoding="utf-8"
        )
    (silver / "broken.json").write_text("{not json", encoding="utf-8")
    config = Config()
    log = tmp_path / "labels" / "postings.jsonl"
    store = posting_label_store(config)
    store.path = log
    item = posting_items([make_posting("a", title="Secret Title")], config)[0]
    store.append(
        PostingLabel.from_item(
            item,
            PostingAnswers(family_correct=True, seniority="correct", country_correct=True),
            sampled=True,
            sample_seed=1,
            note=None,
            labeled_at=NOW,
        )
    )
    return silver, log


def test_cli_scorecard_on_synthetic_log(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from scripts.posting_labels import main

    silver, log = _cli_fixture(tmp_path)
    flags = ["--silver-dir", str(silver), "--log", str(log)]
    assert main(["scorecard", *flags]) == 0
    card = json.loads(capsys.readouterr().out)
    assert card["sampled"] == 1
    assert card["population"] == 2
    assert card["invalid_silver"] == 1
    assert card["publish_ready"] is False
    # "Secret Title" no longer reads as data engineering, so the replay lists a regression;
    # the CLI keeps its id and families but drops the title.
    (row,) = card["replay"]["regressed"]
    assert row["job_id"] == "a"
    assert row["then"] == "data_engineering"
    assert "title" not in row
    assert "Secret Title" not in json.dumps(card)
    assert "Acme Analytics" not in json.dumps(card)
    assert main(["queue", *flags]) == 0
    queue = json.loads(capsys.readouterr().out)
    assert queue["strata"] == 1
    assert queue["population"] == 2
    assert queue["labeled"] == 1
    assert "next" not in queue
    assert "Secret Title" not in json.dumps(queue)


def test_snapshot_details_hold_no_titles(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from scripts.posting_labels import main

    silver, log = _cli_fixture(tmp_path)
    assert main(["snapshot", "--silver-dir", str(silver), "--log", str(log)]) == 0
    manifest = json.loads(capsys.readouterr().out)
    assert manifest["log_lines"] == 1
    assert manifest["sampled_labels"] == 1
    assert manifest["sampled_by_family"] == {"data_engineering": 1}
    assert manifest["strata_population"] == {"data_engineering|greenhouse": 2}
    current = model_versions(Config())
    assert manifest["model_versions"] == {
        "titles_version": current.titles_version,
        "locations_version": current.locations_version,
        "skills_sha": current.skills_sha,
    }
    family = manifest["family"]
    assert family["total"] == 1
    assert family["coverage"] == 1.0
    assert family["publish_ready"] is False
    # One label is below minimum_labels, so the interval is recorded as not estimated.
    assert family["mean"] is None and family["low"] is None and family["high"] is None
    written = (log.parent / "snapshots" / f"{manifest['snapshot_id']}.json").read_text("utf-8")
    assert "Secret Title" not in written
    assert "Acme Analytics" not in written


@pytest.mark.parametrize("contents", [None, "", "torn line without newline"])
def test_snapshot_of_missing_or_empty_log_fails_and_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], contents: str | None
) -> None:
    from scripts.posting_labels import main

    silver, log = _cli_fixture(tmp_path)
    if contents is None:
        log.unlink()
    else:
        log.write_text(contents, encoding="utf-8")
    assert main(["snapshot", "--silver-dir", str(silver), "--log", str(log)]) == 1
    assert "error" in json.loads(capsys.readouterr().out)
    assert not (log.parent / "snapshots").exists()
