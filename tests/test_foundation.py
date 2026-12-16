"""Tests for Phase 1 foundation infrastructure."""

from io import StringIO
from pathlib import Path
from typing import Any

import pytest

from extractors import BaseExtractor
from models.job_posting import (
    CompanyInfo,
    ExperienceInfo,
    ExperienceLevel,
    JobPosting,
    PositionInfo,
    PostingMetadata,
    PostingStatus,
    SalaryInfo,
    SourceInfo,
    SourceType,
)
from storage import BronzeStorage, GoldStorage, SilverStorage
from storage.base import BaseStorage
from utils.checkpoint import Checkpoint, CheckpointManager
from utils.config import Config, SourceAccessPolicy, SourcesConfig
from utils.hashing import content_hash, duplicate_detection_hash, generate_job_id
from utils.logger import bind_context, log_event, logger


class MemoryStorage(BaseStorage):
    """In-memory storage backend for extractor contract tests."""

    def __init__(self) -> None:
        self.root = Path()
        self.records: dict[str, Any] = {}

    def save(self, key: str, payload: Any) -> Path | None:
        self.records[key] = payload
        return Path(key)

    def load(self, key: str) -> Any:
        return self.records[key]

    def exists(self, key: str) -> bool:
        return key in self.records

    def delete(self, key: str) -> None:
        self.records.pop(key, None)


class FakeExtractor(BaseExtractor):
    """Minimal concrete extractor used to validate the shared interface."""

    def search_jobs(self, query: str, location: str | None = None, **filters: object) -> list[str]:
        assert query == "data scientist"
        assert location == "Remote"
        assert filters == {"seniority": "senior"}
        return ["job-1", "job-2"]

    def fetch_job(self, job_reference: str) -> dict[str, Any]:
        return {
            "id": job_reference,
            "company": "Example Corp",
            "title": "Senior Data Scientist",
            "location": "Remote",
        }

    def parse_job(self, raw_job: dict[str, Any]) -> JobPosting:
        return JobPosting(
            metadata=PostingMetadata(job_id=raw_job["id"]),
            source=SourceInfo(
                name=self.source_name,
                source_type=SourceType.OTHER,
                external_id=raw_job["id"],
            ),
            company=CompanyInfo(name=raw_job["company"]),
            position=PositionInfo(title=raw_job["title"]),
        )


def test_config_loads_settings_and_sources() -> None:
    config = Config()

    assert config.settings.scraping.max_retries == 5
    assert "greenhouse" in config.sources.enabled_sources
    assert config.sources.sources["greenhouse"].access_policy == SourceAccessPolicy.PUBLIC_API
    assert config.sources.sources["workday"].access_policy == SourceAccessPolicy.PUBLIC_FEED
    assert config.sources.sources["indeed"].access_policy == SourceAccessPolicy.MANUAL_IMPORT
    assert (
        config.sources.sources["linkedin"].access_policy
        == SourceAccessPolicy.UNSUPPORTED_AUTOMATION
    )
    assert config.sources.sources["handshake"].access_policy == SourceAccessPolicy.PARTNER_API
    assert config.sources.sources["icims"].access_policy == SourceAccessPolicy.PARTNER_API
    assert (
        config.sources.sources["oracle_recruiting"].access_policy
        == SourceAccessPolicy.UNSUPPORTED_AUTOMATION
    )
    assert config.sources.sources["successfactors"].access_policy == SourceAccessPolicy.PARTNER_API
    assert "programming_languages" in config.skills.categories
    assert config.skills.aliases["Go"] == ["Golang"]
    assert config.collection.per_target_limit.queried == 50
    assert len(config.collection.queries) == 9
    assert config.data_quality.thresholds.valid_title_coverage == 0.99
    assert "usajobs" not in config.sources.sources


def test_source_access_policies_gate_enabled_automation() -> None:
    assert {policy.value for policy in SourceAccessPolicy} == {
        "public_api",
        "partner_api",
        "public_feed",
        "manual_import",
        "unsupported_automation",
    }
    assert SourceAccessPolicy.PUBLIC_API.allows_automated_collection is True
    assert SourceAccessPolicy.PARTNER_API.allows_automated_collection is True
    assert SourceAccessPolicy.PUBLIC_FEED.allows_automated_collection is True
    assert SourceAccessPolicy.MANUAL_IMPORT.allows_automated_collection is False
    assert SourceAccessPolicy.UNSUPPORTED_AUTOMATION.allows_automated_collection is False

    try:
        SourcesConfig.model_validate(
            {
                "enabled_sources": ["manual"],
                "sources": {
                    "manual": {
                        "enabled": True,
                        "type": "job_board",
                        "access_policy": "manual_import",
                        "base_url": "https://example.com/jobs",
                        "rate_limit_per_minute": 1,
                    }
                },
            }
        )
    except ValueError as exc:
        assert "does not permit automated collection" in str(exc)
    else:
        raise AssertionError("manual-import sources must not enable automated collection")


def test_job_posting_model_validates_minimal_record() -> None:
    posting = JobPosting(
        metadata=PostingMetadata(job_id="job-123"),
        source=SourceInfo(name="greenhouse", source_type=SourceType.ATS),
        company=CompanyInfo(name="Example Corp"),
        position=PositionInfo(title="Data Scientist"),
    )

    assert posting.company.name == "Example Corp"
    assert posting.position.title == "Data Scientist"
    assert posting.source.source_type == SourceType.ATS


def test_job_posting_model_refines_status_compensation_and_experience() -> None:
    posting = JobPosting(
        metadata=PostingMetadata(job_id="", status=PostingStatus.ACTIVE),
        source=SourceInfo(name="greenhouse", source_type=SourceType.ATS, external_id="123"),
        company=CompanyInfo(name="Example Corp"),
        position=PositionInfo(title="Senior Data Scientist"),
        salary=SalaryInfo(min_amount=120000, max_amount=150000, currency="usd"),
        experience=ExperienceInfo(level=ExperienceLevel.SENIOR, min_years=5, max_years=8),
    ).with_derived_metadata()

    assert posting.metadata.is_active is True
    assert posting.salary.currency == "USD"
    assert posting.metadata.job_id
    assert posting.metadata.content_hash
    assert posting.metadata.duplicate_hash


def test_checkpoint_round_trip(tmp_path: Path) -> None:
    manager = CheckpointManager(tmp_path)
    checkpoint = Checkpoint(name="greenhouse-search", position=10, state={"page": 2})

    manager.save(checkpoint)
    loaded = manager.load("greenhouse-search")

    assert loaded is not None
    assert loaded.position == 10
    assert loaded.state == {"page": 2}


def test_hashes_are_deterministic() -> None:
    first = generate_job_id("greenhouse", "Example", "ML Engineer", "Remote", "123")
    second = generate_job_id("greenhouse", "Example", "ML Engineer", "Remote", "123")

    assert first == second
    assert content_hash("Build models", "ML Engineer", "Example")
    assert duplicate_detection_hash("Example", "ML Engineer", "Remote")


def test_base_extractor_runs_shared_extraction_workflow(tmp_path: Path) -> None:
    storage = MemoryStorage()
    checkpoints = CheckpointManager(tmp_path)
    extractor = FakeExtractor(
        "greenhouse",
        bronze_storage=storage,
        checkpoint_manager=checkpoints,
    )

    result = extractor.extract("data scientist", "Remote", seniority="senior")

    assert result.source_name == "greenhouse"
    assert result.references_found == 2
    assert result.succeeded == 2
    assert result.failed == 0
    assert result.raw_records_saved == 2
    assert list(storage.records) == ["greenhouse/job-1", "greenhouse/job-2"]
    assert [posting.metadata.job_id for posting in result.postings] == ["job-1", "job-2"]

    checkpoint = extractor.load_checkpoint()
    assert checkpoint is not None
    assert checkpoint.position == 2
    assert checkpoint.state["succeeded"] == 2


def test_bronze_storage_preserves_raw_records_immutably(tmp_path: Path) -> None:
    storage = BronzeStorage(tmp_path)
    payload = {"id": "job-1", "nested": {"title": "Data Scientist"}}

    path = storage.save("greenhouse/job-1", payload)

    assert path == tmp_path.resolve() / "greenhouse" / "job-1.json"
    assert storage.exists("greenhouse/job-1")
    assert storage.load("greenhouse/job-1") == payload

    try:
        storage.save("greenhouse/job-1", {"id": "job-1", "changed": True})
    except FileExistsError:
        pass
    else:
        raise AssertionError("bronze storage must not overwrite raw records")


def test_silver_storage_validates_canonical_postings(tmp_path: Path) -> None:
    storage = SilverStorage(tmp_path)
    posting = JobPosting(
        metadata=PostingMetadata(job_id="job-123"),
        source=SourceInfo(name="greenhouse", source_type=SourceType.ATS),
        company=CompanyInfo(name="Example Corp"),
        position=PositionInfo(title="Data Scientist"),
    )

    storage.save(posting.metadata.job_id, posting)
    loaded = storage.load(posting.metadata.job_id)

    assert loaded == posting
    assert loaded.source.name == "greenhouse"


def test_gold_storage_round_trips_analytics_payloads(tmp_path: Path) -> None:
    storage = GoldStorage(tmp_path)
    payload = [
        {"month": "2026-07", "skill": "Python", "posting_count": 10},
        {"month": "2026-07", "skill": "SQL", "posting_count": 8},
    ]

    storage.save("skills/monthly_counts", payload)

    assert storage.exists("skills/monthly_counts")
    assert storage.load("skills/monthly_counts") == payload


def test_storage_rejects_unsafe_keys(tmp_path: Path) -> None:
    storage = GoldStorage(tmp_path)

    try:
        storage.save("../outside", {"bad": True})
    except ValueError:
        pass
    else:
        raise AssertionError("storage keys must not escape the storage root")


def test_logger_binds_standard_context_fields() -> None:
    sink = StringIO()
    logger.remove()
    logger.add(
        sink,
        format="{extra[component]}|{extra[source]}|{extra[job_id]}|{extra[event]}|{message}",
    )

    bind_context(component="extractor", source="greenhouse", job_id="job-1").info("Fetched")
    log_event("INFO", "Saved", component="storage", event="silver_save", source="greenhouse")
    log_event("INFO", "Saved {count} records", component="storage", count=2)

    output = sink.getvalue()
    assert "extractor|greenhouse|job-1|-|Fetched" in output
    assert "storage|greenhouse|-|silver_save|Saved" in output
    assert "storage|-|-|-|Saved 2 records" in output
    logger.remove()


def test_pipeline_data_dir_moves_only_pipeline_layers(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("JMIP_PIPELINE_DATA_DIR", str(tmp_path / "jmip-data"))
    data = Config()._apply_settings_overrides(
        {"paths": {"bronze_dir": "data/bronze", "private_dir": "data/private"}}
    )

    paths = data["paths"]
    assert paths["bronze_dir"] == str(tmp_path / "jmip-data" / "bronze")
    assert paths["gold_dir"] == str(tmp_path / "jmip-data" / "gold")
    assert paths["checkpoint_dir"] == str(tmp_path / "jmip-data" / "checkpoints")
    assert paths["private_dir"] == "data/private"


def test_collection_config_round_trips_and_names_disjoint_sources() -> None:
    from utils.config import CollectionConfig

    collection = Config().collection
    again = CollectionConfig.model_validate(collection.model_dump())
    assert again == collection
    assert collection.profile_name == "us-technical-market"
    assert collection.census_sources == ["greenhouse", "lever", "ashby"]
    assert collection.queried_sources == ["workday", "phenom", "nextera"]
    assert collection.per_target_limit.census == 2000


@pytest.mark.parametrize(
    ("update", "message"),
    [
        ({"census_sources": ["greenhouse", "nowhere"]}, "not families in sources.yaml"),
        ({"queried_sources": ["workday", "linkedin"]}, "do not allow automated collection"),
    ],
)
def test_collection_sources_must_exist_and_allow_automation(
    update: dict[str, list[str]], message: str
) -> None:
    from utils.config import ConfigError, validate_collection_sources

    config = Config()
    collection = config.collection.model_copy(update=update)
    with pytest.raises(ConfigError, match=message):
        validate_collection_sources(collection, config.sources)
    validate_collection_sources(config.collection, config.sources)


def test_collection_config_rejects_unknown_keys_and_overlapping_sources() -> None:
    import pytest
    from pydantic import ValidationError

    from utils.config import CollectionConfig

    data = Config().collection.model_dump()
    with pytest.raises(ValidationError):
        CollectionConfig.model_validate({**data, "surprise": 1})
    with pytest.raises(ValidationError, match="disjoint"):
        CollectionConfig.model_validate({**data, "queried_sources": ["lever", "workday"]})


def test_board_status_thresholds_are_validated() -> None:
    from pydantic import ValidationError

    from utils.config import BoardStatusConfig, CollectionConfig

    settings = Config().collection.board_status
    assert settings == BoardStatusConfig(
        stale_after_runs=3,
        dead_after_days=14,
        dead_after_404_runs=3,
        suspicious_zero_days=7,
        probe_every_days=7,
    )
    data = Config().collection.model_dump()
    assert "disable_after_404s" not in data
    for field in (
        "stale_after_runs",
        "dead_after_days",
        "dead_after_404_runs",
        "suspicious_zero_days",
        "probe_every_days",
    ):
        with pytest.raises(ValidationError, match=field):
            BoardStatusConfig.model_validate({field: 0})
    with pytest.raises(ValidationError, match="surprise"):
        CollectionConfig.model_validate({**data, "board_status": {"surprise": 1}})
    with pytest.raises(ValidationError, match="disable_after_404s"):
        CollectionConfig.model_validate({**data, "disable_after_404s": 3})


def test_labels_config_loads_and_rejects_unknown_keys() -> None:
    from pydantic import ValidationError

    from utils.config import LabelsConfig

    labels = Config().labels
    assert labels.version == "1.0.0"
    assert labels.queue.seed == 20261215
    assert labels.queue.target_per_group == 10
    assert labels.scorecard.replay_changes_limit == 50
    assert labels.scorecard.minimum_labels == 5
    assert LabelsConfig.model_validate(labels.model_dump()) == labels

    data = labels.model_dump()
    data["surprise"] = 1
    with pytest.raises(ValidationError):
        LabelsConfig.model_validate(data)
    data = labels.model_dump()
    data["queue"]["surprise"] = 1
    with pytest.raises(ValidationError):
        LabelsConfig.model_validate(data)


def test_labels_dir_rebases_to_pipeline_data_dir(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    assert Config().settings.paths.labels_dir.name == "labels"
    monkeypatch.setenv("JMIP_PIPELINE_DATA_DIR", str(tmp_path / "jmip-data"))
    data = Config()._apply_settings_overrides({"paths": {"labels_dir": "data/labels"}})
    assert data["paths"]["labels_dir"] == str(tmp_path / "jmip-data" / "labels")


def test_labels_config_rejects_bad_queue_size() -> None:
    from pydantic import ValidationError

    from utils.config import LabelsConfig

    data = Config().labels.model_dump()
    data["queue"]["target_per_group"] = 0
    with pytest.raises(ValidationError):
        LabelsConfig.model_validate(data)
