"""Tests for idempotent Bronze-to-Silver processing."""

import json
from pathlib import Path

from extractors import ExtractorRegistry
from models.job_posting import PostingStatus
from pipeline import BronzeToSilverRunner
from processors import JobPostingValidator
from storage import BronzeStorage, SilverStorage
from tests.support.targets import COHORT_FIELDS
from utils.checkpoint import CheckpointManager
from utils.config import Config, ExtractorTargetsConfig


def lever_job(
    job_id: str, *, description: str = "Build APIs with Python and SQL."
) -> dict[str, object]:
    """Return a representative Lever Bronze payload."""
    return {
        "id": job_id,
        "text": "Senior Data Scientist",
        "hostedUrl": f"https://jobs.lever.co/example/{job_id}",
        "description": f"<p>{description}</p>",
        "descriptionPlain": description,
        "categories": {
            "location": "Remote",
            "department": "Data",
            "commitment": "Full-time",
        },
        "workplaceType": "remote",
    }


def build_runner(tmp_path: Path) -> tuple[BronzeToSilverRunner, BronzeStorage, SilverStorage]:
    """Build a runner with two isolated Lever routes for the same company."""
    targets = ExtractorTargetsConfig.model_validate(
        {
            "targets": [
                {
                    **COHORT_FIELDS,
                    "name": "example-primary",
                    "source": "lever",
                    "company_name": "Example Corp",
                    "site": "example-primary",
                },
                {
                    **COHORT_FIELDS,
                    "name": "example-secondary",
                    "source": "lever",
                    "company_name": "Example Corp",
                    "site": "example-secondary",
                },
            ]
        }
    )
    bronze = BronzeStorage(tmp_path / "bronze")
    silver = SilverStorage(tmp_path / "silver")
    registry = ExtractorRegistry(
        config=Config(),
        targets=targets,
        bronze_storage=bronze,
        checkpoint_manager=CheckpointManager(tmp_path / "checkpoints"),
    )
    return BronzeToSilverRunner(registry, silver_storage=silver), bronze, silver


def test_runner_normalizes_and_marks_cross_source_duplicates(tmp_path: Path) -> None:
    runner, bronze, silver = build_runner(tmp_path)
    bronze.save(
        "lever/example-primary/job-1/version-1",
        lever_job("job-1"),
    )
    bronze.save(
        "lever/example-secondary/job-2/version-1",
        lever_job("job-2"),
    )

    result = runner.run(run_id="processing-run-1")
    records = [
        silver.load(path.relative_to(silver.root).with_suffix("").as_posix())
        for path in silver.root.rglob("*.json")
    ]

    assert result.records_found == 2
    assert result.records_processed == 2
    assert result.silver_created == 2
    assert result.duplicates_marked == 1
    assert result.failed == 0
    assert len(records) == 2
    assert sum(record.metadata.status == PostingStatus.DUPLICATE for record in records) == 1
    active = next(record for record in records if record.metadata.status == PostingStatus.ACTIVE)
    assert active.company.normalized_name == "Example"
    assert active.position.normalized_title == "Data Scientist"
    assert active.position.seniority == "senior"
    assert active.skills.inferred == ["Python", "SQL"]
    assert active.metadata.ingestion_batch_id == "processing-run-1"


def test_runner_is_idempotent_and_updates_changed_content(tmp_path: Path) -> None:
    runner, bronze, silver = build_runner(tmp_path)
    bronze.save(
        "lever/example-primary/job-1/version-1",
        lever_job("job-1"),
    )

    first = runner.run(run_id="processing-run-1")
    second = runner.run(run_id="processing-run-2")
    bronze.save(
        "lever/example-primary/job-1/version-2",
        lever_job("job-1", description="Build production APIs with Python, SQL, and AWS."),
    )
    third = runner.run(run_id="processing-run-3")

    assert first.silver_created == 1
    assert second.silver_created == 0
    assert second.silver_updated == 0
    assert second.unchanged == 1
    assert third.silver_created == 0
    assert third.silver_updated == 1
    assert third.unchanged == 1
    assert len(list(silver.root.rglob("*.json"))) == 1


def test_runner_isolates_malformed_bronze_record(tmp_path: Path) -> None:
    runner, bronze, silver = build_runner(tmp_path)
    bronze.save(
        "lever/example-primary/good/version-1",
        lever_job("good"),
    )
    bronze.save(
        "lever/example-primary/bad/version-1",
        {"id": "bad"},
    )

    result = runner.run(target_names=["example-primary"])

    assert result.records_found == 2
    assert result.records_processed == 1
    assert result.silver_created == 1
    assert result.failed == 1
    assert result.targets["example-primary"].failed == 1
    assert result.failures[0].record.endswith("bad/version-1.json")
    assert len(list(silver.root.rglob("*.json"))) == 1


def test_runner_rejects_unknown_target_and_invalid_limit(tmp_path: Path) -> None:
    runner, _, _ = build_runner(tmp_path)

    for arguments in ({"target_names": ["missing"]}, {"limit": 0}):
        try:
            runner.run(**arguments)
        except ValueError:
            pass
        else:
            raise AssertionError("invalid processing arguments must fail fast")


def test_watchlist_entry_matching_public_board_collects_once(tmp_path: Path) -> None:
    from utils.config import parse_watchlist

    targets = ExtractorTargetsConfig.model_validate(
        {
            "targets": [
                {
                    **COHORT_FIELDS,
                    "name": "example-public",
                    "source": "lever",
                    "company_name": "Example Watch Co",
                    "site": "examplewatch",
                }
            ]
        }
    )
    # Same board (route compares case-insensitively), different name and no cohort.
    watchlist = parse_watchlist(
        {"targets": [{"name": "my-watch", "source": "lever", "site": "ExampleWatch"}]}
    )
    bronze = BronzeStorage(tmp_path / "bronze")
    silver = SilverStorage(tmp_path / "silver")
    registry = ExtractorRegistry(
        config=Config(),
        targets=targets,
        watchlist=watchlist,
        bronze_storage=bronze,
        checkpoint_manager=CheckpointManager(tmp_path / "checkpoints"),
    )

    assert registry.configured_names == ["example-public"]
    assert registry.cohort_for("example-public") == "2026-10-original"
    assert registry.is_watchlist("example-public")
    assert not registry.is_watchlist_only("example-public")

    bronze.save("lever/examplewatch/job-1/version-1", lever_job("job-1"))
    result = BronzeToSilverRunner(registry, silver_storage=silver).run(run_id="watch-run")
    record = silver.load(
        next(silver.root.rglob("*.json")).relative_to(silver.root).with_suffix("").as_posix()
    )

    assert result.failed == 0
    assert result.silver_created == 1
    assert record.metadata.cohort == "2026-10-original"
    assert record.metadata.watchlist is True


def test_watchlist_only_target_stamps_watchlist_cohort(tmp_path: Path) -> None:
    from utils.config import parse_watchlist

    runner, bronze, silver = build_runner(tmp_path)
    registry = ExtractorRegistry(
        config=Config(),
        targets=runner.registry.targets,
        watchlist=parse_watchlist(
            {"targets": [{"name": "watch-only", "source": "lever", "site": "watch-only"}]}
        ),
        bronze_storage=bronze,
        checkpoint_manager=CheckpointManager(tmp_path / "checkpoints"),
    )
    bronze.save("lever/watch-only/job-9/version-1", lever_job("job-9"))
    bronze.save("lever/example-primary/job-1/version-1", lever_job("job-1"))

    BronzeToSilverRunner(registry, silver_storage=silver).run()
    records = {
        record.source.external_id: record
        for record in (
            silver.load(path.relative_to(silver.root).with_suffix("").as_posix())
            for path in silver.root.rglob("*.json")
        )
    }

    assert records["job-9"].metadata.cohort == "watchlist"
    assert records["job-9"].metadata.watchlist is True
    assert records["job-1"].metadata.cohort == "2026-10-original"
    assert records["job-1"].metadata.watchlist is False


def test_new_metadata_fields_default_for_old_silver(tmp_path: Path) -> None:
    runner, bronze, silver = build_runner(tmp_path)
    bronze.save("lever/example-primary/job-1/version-1", lever_job("job-1"))
    runner.run(run_id="first")
    path = next(silver.root.rglob("*.json"))
    stored = json.loads(path.read_text(encoding="utf-8"))
    content_hash = stored["metadata"]["content_hash"]
    # A Silver file written before the fields existed.
    del stored["metadata"]["cohort"]
    del stored["metadata"]["watchlist"]
    path.write_text(json.dumps(stored), encoding="utf-8")

    old = JobPostingValidator().validate(stored)
    assert old.metadata.cohort == "2026-10-original"
    assert old.metadata.watchlist is False

    rerun = runner.run(run_id="second")
    assert rerun.silver_updated == 0
    assert rerun.unchanged == 1
    # The old file reads with the defaults, which equal the stamped values: nothing to write.
    assert rerun.silver_files_written == 0
    assert json.loads(path.read_text(encoding="utf-8"))["metadata"]["content_hash"] == (
        content_hash
    )


def test_silver_record_updated_before_created_is_healed_on_load(tmp_path: Path) -> None:
    # A Silver file the lifecycle wrote with older local evidence (updated_at before
    # created_at). Its target's Bronze is not replayed in this run (no pending local
    # summary), so the load itself must repair it instead of failing every run.
    runner, bronze, silver = build_runner(tmp_path)
    bronze.save("lever/example-primary/job-1/version-1", lever_job("job-1"))
    runner.run(run_id="first")
    path = next(silver.root.rglob("*.json"))
    stored = json.loads(path.read_text(encoding="utf-8"))
    stored["created_at"] = "2026-12-09T10:18:24.000000Z"
    stored["updated_at"] = "2026-12-08T19:17:07.000000Z"
    path.write_text(json.dumps(stored), encoding="utf-8")

    healed = runner.run(run_id="second", target_names=["example-secondary"])

    assert healed.failed == 0, healed.failures
    assert healed.silver_files_written == 1
    record = JobPostingValidator().validate(json.loads(path.read_text(encoding="utf-8")))
    assert record.created_at == record.updated_at
    assert record.updated_at.isoformat() == "2026-12-08T19:17:07+00:00"

    replayed = runner.run(run_id="third")
    assert (replayed.failed, replayed.silver_updated, replayed.silver_files_written) == (0, 0, 0)
