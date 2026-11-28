"""Unchanged postings must not rewrite Bronze or Silver files (refocus Part A, review R1)."""

from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path

import httpx

from extractors.greenhouse import GreenhouseExtractor
from models.job_posting import PostingStatus
from pipeline import PostingLifecycleRunner
from storage import BronzeStorage, GoldStorage, SilverStorage
from tests.test_greenhouse_extractor import greenhouse_job
from tests.test_lifecycle import collection_summary, posting
from tests.test_processing_runner import build_runner, lever_job
from utils.config import Config, LifecycleConfig
from utils.hashing import stable_json_hash
from utils.volatile import without_volatile


def _greenhouse(tmp_path: Path) -> tuple[GreenhouseExtractor, BronzeStorage]:
    storage = BronzeStorage(tmp_path / "bronze")
    client = httpx.Client(transport=httpx.MockTransport(lambda _request: httpx.Response(500)))
    return GreenhouseExtractor("acme", bronze_storage=storage, client=client), storage


def _snapshot(root: Path) -> dict[str, bytes]:
    return {path.relative_to(root).as_posix(): path.read_bytes() for path in root.rglob("*.json")}


def _touch_all(root: Path, when: datetime) -> None:
    """A fresh git checkout gives every file the checkout time as its mtime."""
    stamp = when.timestamp()
    for path in root.rglob("*.json"):
        os.utime(path, (stamp, stamp))


def test_without_volatile_drops_top_level_and_dotted_fields() -> None:
    payload = {"id": 1, "raw_html": "<html>", "info": {"postedOn": "today", "title": "DE"}}

    stripped = without_volatile(payload, ["raw_html", "info.postedOn", "missing.path"])

    assert stripped == {"id": 1, "info": {"title": "DE"}}
    assert payload["raw_html"] == "<html>"  # the input is not modified


def test_sources_name_the_volatile_fields_found_in_real_bronze() -> None:
    sources = Config().sources.sources

    assert sources["nextera"].volatile_fields == ["raw_html"]
    assert sources["phenom"].volatile_fields == ["raw_html"]
    assert sources["workday"].volatile_fields == ["jobPostingInfo.postedOn", "similarJobs"]
    assert sources["greenhouse"].volatile_fields == ["updated_at"]
    assert sources["lever"].volatile_fields == []


def test_volatile_field_change_keeps_bronze_key(tmp_path: Path) -> None:
    extractor, storage = _greenhouse(tmp_path)
    first = greenhouse_job()
    restamped = {**first, "updated_at": "2026-08-21T09:30:00Z"}

    assert extractor.raw_storage_key(first) == extractor.raw_storage_key(restamped)
    assert extractor.save_raw(first) is not None
    assert extractor.save_raw(restamped) is None  # same version: nothing written
    assert len(list(storage.root.rglob("*.json"))) == 1


def test_real_change_makes_new_bronze_version(tmp_path: Path) -> None:
    extractor, storage = _greenhouse(tmp_path)
    first = greenhouse_job()
    retitled = greenhouse_job(title="Staff Data Scientist")

    assert extractor.raw_storage_key(first) != extractor.raw_storage_key(retitled)
    extractor.save_raw(first)
    extractor.save_raw(retitled)
    assert len(list(storage.root.rglob("*.json"))) == 2


def test_unchanged_rerun_writes_no_silver_files(tmp_path: Path) -> None:
    runner, bronze, silver = build_runner(tmp_path)
    bronze.save("lever/example-primary/job-1/version-1", lever_job("job-1"))
    bronze.save(
        "lever/example-primary/job-1/version-2",
        lever_job("job-1", description="Build production APIs with Python, SQL, and AWS."),
    )
    bronze.save("lever/example-primary/job-3/version-1", lever_job("job-3", description="Go."))
    _touch_all(bronze.root, datetime(2026, 8, 1, tzinfo=UTC))
    first = runner.run(run_id="run-1")
    written = _snapshot(silver.root)

    # The next day's checkout restamps every Bronze file and replays both versions.
    _touch_all(bronze.root, datetime(2026, 8, 2, tzinfo=UTC))
    second = runner.run(run_id="run-2")

    assert first.silver_files_written == 2
    assert second.silver_files_written == 0
    assert _snapshot(silver.root) == written


def test_reprocessing_keeps_a_lifecycle_removal(tmp_path: Path) -> None:
    runner, bronze, silver = build_runner(tmp_path)
    bronze.save("lever/example-primary/job-1/version-1", lever_job("job-1"))
    runner.run(run_id="run-1")
    key = next(silver.root.rglob("*.json")).relative_to(silver.root).with_suffix("").as_posix()
    record = silver.load(key)
    record.metadata.status = PostingStatus.REMOVED
    record.metadata.is_active = False
    silver.save(key, record)
    removed = _snapshot(silver.root)

    result = runner.run(run_id="run-2")

    assert result.silver_files_written == 0
    assert _snapshot(silver.root) == removed


def test_seeing_a_posting_again_leaves_silver_alone(tmp_path: Path) -> None:
    t1, t2 = datetime(2026, 8, 1, tzinfo=UTC), datetime(2026, 8, 2, tzinfo=UTC)
    silver = SilverStorage(tmp_path / "silver")
    gold = GoldStorage(tmp_path / "gold")
    silver.save("lever/job-1", posting(t1))
    before = _snapshot(silver.root)
    runner = PostingLifecycleRunner(
        silver_storage=silver, gold_storage=gold, lifecycle_config=LifecycleConfig()
    )

    runner.run(collection_summary=collection_summary("run-1", t1))
    runner.run(collection_summary=collection_summary("run-2", t2))

    assert _snapshot(silver.root) == before
    entry = next(iter(gold.load("lifecycle/state")["entries"].values()))
    assert entry["last_seen_at"].startswith("2026-08-02")


def test_old_full_payload_file_counts_as_the_same_version(tmp_path: Path) -> None:
    """The first run after the hash change must not store every posting again."""
    extractor, storage = _greenhouse(tmp_path)
    job = greenhouse_job()
    legacy_key = f"greenhouse/acme/101/{stable_json_hash(job)}"
    storage.save(legacy_key, job)

    assert extractor.save_raw({**job, "updated_at": "2026-08-22T08:00:00Z"}) is None
    assert extractor.save_raw(greenhouse_job(title="Staff Data Scientist")) is not None
    assert len(list(storage.root.rglob("*.json"))) == 2
