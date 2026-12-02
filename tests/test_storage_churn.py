"""Unchanged postings must not rewrite Bronze or Silver files (refocus Part A, review R1)."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path

import httpx

from extractors import WorkdayExtractor
from extractors.ats_common import PublicATSExtractor
from extractors.greenhouse import GreenhouseExtractor
from models.job_posting import JobPosting, PostingStatus
from pipeline import BronzeToSilverRunner, PostingLifecycleRunner
from storage import BronzeStorage, GoldStorage, SilverStorage
from storage.current_version import CURRENT_VERSION_FILE, read_current_version
from tests.test_ats_extractors import workday_detail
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
    """Every file under ``root`` (Bronze version pointers included) with its bytes."""
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file()
    }


def _touch_all(root: Path, when: datetime) -> None:
    """A fresh git checkout gives every file the checkout time as its mtime."""
    stamp = when.timestamp()
    for path in root.rglob("*"):
        if path.is_file():
            os.utime(path, (stamp, stamp))


def _lever(runner: BronzeToSilverRunner) -> PublicATSExtractor:
    extractor = runner.registry.create("example-primary")
    assert isinstance(extractor, PublicATSExtractor)
    return extractor


def _only_silver(silver: SilverStorage) -> JobPosting:
    (path,) = list(silver.root.rglob("*.json"))
    return silver.load(path.relative_to(silver.root).with_suffix("").as_posix())


def _lever_summary(
    run_id: str, at: datetime, job_id: str, *, seen: bool = True
) -> dict[str, object]:
    """Complete collection evidence for the ``example-primary`` Lever target.

    ``seen=False`` is a successful run in which job-1 is neither discovered nor observed.
    """
    observation = {"reference": "job-1", "job_id": job_id, "external_id": "job-1"}
    return {
        "run_id": run_id,
        "profile_name": "fixture-profile",
        "finished_at": at.isoformat(),
        "targets": [
            {
                "target": "example-primary",
                "source": "lever",
                "succeeded": True,
                "queries": [{"query_name": "data-engineering", "succeeded": True}],
                "discovered_references": ["job-1"] if seen else [],
                "observations": [observation] if seen else [],
            }
        ],
    }


def test_without_volatile_drops_top_level_and_dotted_fields() -> None:
    payload = {"id": 1, "raw_html": "<html>", "info": {"postedOn": "today", "title": "DE"}}

    stripped = without_volatile(payload, ["raw_html", "info.postedOn", "missing.path"])

    assert stripped == {"id": 1, "info": {"title": "DE"}}
    assert payload["raw_html"] == "<html>"  # the input is not modified


def test_volatile_fields_config_is_pinned() -> None:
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


def test_unchanged_payload_finds_its_legacy_file_by_name(tmp_path: Path) -> None:
    extractor, storage = _greenhouse(tmp_path)
    job = greenhouse_job()
    key = extractor.raw_storage_key(job)
    legacy_key = f"greenhouse/acme/101/{stable_json_hash(job)}"
    storage.save(legacy_key, job)

    assert extractor.legacy_version_key(key, job) == legacy_key
    assert extractor.save_raw(job) is None
    assert len(list(storage.root.rglob("*.json"))) == 1
    assert read_current_version(storage.path_for(key, ".json").parent) == stable_json_hash(job)


def test_malformed_file_in_a_posting_folder_is_skipped_by_the_legacy_check(
    tmp_path: Path,
) -> None:
    extractor, storage = _greenhouse(tmp_path)
    job = greenhouse_job()
    folder = storage.root / "greenhouse" / "acme" / "101"
    folder.mkdir(parents=True)
    (folder / "broken.json").write_text("{not json", encoding="utf-8")
    storage.save(f"greenhouse/acme/101/{stable_json_hash(job)}", job)

    assert extractor.save_raw({**job, "updated_at": "2026-08-22T08:00:00Z"}) is None
    assert sorted(path.name for path in folder.glob("*.json")) == sorted(
        ["broken.json", f"{stable_json_hash(job)}.json"]
    )


def test_workday_dotted_volatile_fields_and_legacy_file_through_shared_save_raw(
    tmp_path: Path,
) -> None:
    storage = BronzeStorage(tmp_path / "bronze")
    client = httpx.Client(transport=httpx.MockTransport(lambda _request: httpx.Response(500)))
    extractor = WorkdayExtractor(
        "https://acme.wd5.myworkdayjobs.com",
        "acme",
        "External",
        bronze_storage=storage,
        client=client,
    )
    first = workday_detail()
    first["jobPostingInfo"]["postedOn"] = "Posted Today"
    first["similarJobs"] = [{"title": "Analyst"}]
    restamped = workday_detail()
    restamped["jobPostingInfo"]["postedOn"] = "Posted 3 Days Ago"
    restamped["similarJobs"] = [{"title": "Statistician"}]

    # Only volatile fields differ: same key, nothing new written.
    assert extractor.raw_storage_key(first) == extractor.raw_storage_key(restamped)
    assert extractor.save_raw(first) is not None
    assert extractor.save_raw(restamped) is None
    assert len(list(storage.root.rglob("*.json"))) == 1

    # A file named by the old full-payload hash still counts as this version.
    legacy_root = tmp_path / "legacy"
    legacy = BronzeStorage(legacy_root)
    key = extractor.raw_storage_key(first)
    folder_key = key.rsplit("/", 1)[0]
    legacy.save(f"{folder_key}/{stable_json_hash(first)}", first)
    extractor.bronze_storage = legacy
    assert extractor.save_raw(restamped) is None
    assert len(list(legacy_root.rglob("*.json"))) == 1
    folder = legacy.path_for(key, ".json").parent
    assert read_current_version(folder) == stable_json_hash(first)


def test_unchanged_fetch_rerun_writes_no_bronze_or_silver_files(tmp_path: Path) -> None:
    runner, bronze, silver = build_runner(tmp_path)
    lever = _lever(runner)
    assert lever.save_raw(lever_job("job-1")) is not None
    runner.run(run_id="run-1")
    folder = next(bronze.root.rglob("*.json")).parent
    assert (folder / CURRENT_VERSION_FILE).is_file()
    bronze_before, silver_before = _snapshot(bronze.root), _snapshot(silver.root)
    mtimes = {path: path.stat().st_mtime_ns for path in bronze.root.rglob("*") if path.is_file()}

    assert lever.save_raw(lever_job("job-1")) is None
    second = runner.run(run_id="run-2")

    assert _snapshot(bronze.root) == bronze_before
    assert {path: path.stat().st_mtime_ns for path in mtimes} == mtimes  # pointer untouched
    assert second.silver_files_written == 0
    assert _snapshot(silver.root) == silver_before


def test_discovery_never_reads_the_version_pointer_as_a_snapshot(tmp_path: Path) -> None:
    runner, bronze, _silver = build_runner(tmp_path)
    lever = _lever(runner)
    lever.save_raw(lever_job("job-1"))
    folder = next(bronze.root.rglob("*.json")).parent
    # Even a pointer saved with a .json suffix is not a snapshot.
    (folder / "_current.json").write_text('"not a snapshot"', encoding="utf-8")

    result = runner.run(run_id="run-1")

    assert result.records_found == 1
    assert result.failed == 0


def test_revert_a_b_a_ends_with_silver_on_a(tmp_path: Path) -> None:
    runner, bronze, silver = build_runner(tmp_path)
    lever = _lever(runner)
    version_a = lever_job("job-1", description="Build APIs with Python and SQL.")
    version_b = lever_job("job-1", description="Build APIs with Python, SQL, and Spark.")
    checkout = datetime(2026, 8, 1, tzinfo=UTC)

    for run, payload in enumerate([version_a, version_b, version_a], start=1):
        lever.save_raw(payload)
        # Each CI run starts from a fresh checkout: every Bronze file has the same mtime.
        _touch_all(bronze.root, checkout)
        runner.run(run_id=f"run-{run}")
        assert _only_silver(silver).description.clean_text == payload["descriptionPlain"]

    assert len(list(bronze.root.rglob("*.json"))) == 2  # the revert stored nothing new


def test_identical_mtimes_replay_the_pointed_version_last(tmp_path: Path) -> None:
    runner, bronze, silver = build_runner(tmp_path)
    lever = _lever(runner)
    payloads = [
        lever_job("job-1", description="Build APIs with Python and SQL."),
        lever_job("job-1", description="Build APIs with Python, SQL, and Spark."),
    ]
    keys = [lever.raw_storage_key(payload) for payload in payloads]
    # Point at the version that sorts first by path, so path order alone would lose it.
    pointed = min(range(2), key=lambda index: keys[index].casefold())
    for index in sorted(range(2), key=lambda index: index == pointed):
        lever.save_raw(payloads[index])  # the pointed version is fetched last
    _touch_all(bronze.root, datetime(2026, 8, 1, tzinfo=UTC))

    runner.run(run_id="run-1")

    assert _only_silver(silver).description.clean_text == payloads[pointed]["descriptionPlain"]


def test_observed_posting_with_removed_silver_is_reactivated_without_lifecycle_entry(
    tmp_path: Path,
) -> None:
    t1 = datetime(2026, 8, 1, tzinfo=UTC)
    silver = SilverStorage(tmp_path / "silver")
    gold = GoldStorage(tmp_path / "gold")
    removed = posting(t1)
    removed.metadata.status = PostingStatus.REMOVED
    removed.metadata.is_active = False
    silver.save("lever/job-1", removed)
    runner = PostingLifecycleRunner(
        silver_storage=silver, gold_storage=gold, lifecycle_config=LifecycleConfig()
    )
    assert not gold.exists("lifecycle/state")  # e.g. a renamed target or a rebuilt state

    runner.run(collection_summary=collection_summary("run-1", t1))

    record = silver.load("lever/job-1")
    assert record.metadata.status == PostingStatus.ACTIVE
    assert record.metadata.is_active is True


def test_processing_and_lifecycle_rerun_change_no_silver_files(tmp_path: Path) -> None:
    runner, bronze, silver = build_runner(tmp_path)
    gold = GoldStorage(tmp_path / "gold")
    lifecycle = PostingLifecycleRunner(
        silver_storage=silver, gold_storage=gold, lifecycle_config=LifecycleConfig()
    )
    bronze.save("lever/example-primary/job-1/version-1", lever_job("job-1"))
    t1, t2 = datetime(2026, 8, 1, tzinfo=UTC), datetime(2026, 8, 2, tzinfo=UTC)
    _touch_all(bronze.root, t1)
    runner.run(run_id="run-1")
    job_id = _only_silver(silver).metadata.job_id
    lifecycle.run(collection_summary=_lever_summary("collect-1", t1, job_id))
    silver_before = _snapshot(silver.root)
    first_seen = gold.load("lifecycle/state")["entries"]
    (entry,) = first_seen.values()
    assert entry["last_seen_at"].startswith("2026-08-01")

    # Next day: fresh checkout restamps Bronze, new run ids, the same observations.
    _touch_all(bronze.root, t2)
    processed = runner.run(run_id="run-2")
    lifecycle.run(collection_summary=_lever_summary("collect-2", t2, job_id))

    assert processed.silver_files_written == 0
    assert _snapshot(silver.root) == silver_before
    (entry,) = gold.load("lifecycle/state")["entries"].values()
    assert entry["last_seen_at"].startswith("2026-08-02")


def test_removed_posting_rerun_writes_silver_only_on_the_removal_run(tmp_path: Path) -> None:
    runner, bronze, silver = build_runner(tmp_path)
    gold = GoldStorage(tmp_path / "gold")
    config = LifecycleConfig()
    lifecycle = PostingLifecycleRunner(
        silver_storage=silver, gold_storage=gold, lifecycle_config=config
    )
    bronze.save("lever/example-primary/job-1/version-1", lever_job("job-1"))
    day = 1
    _touch_all(bronze.root, datetime(2026, 8, day, tzinfo=UTC))
    runner.run(run_id="run-1")
    job_id = _only_silver(silver).metadata.job_id
    lifecycle.run(
        collection_summary=_lever_summary("collect-1", datetime(2026, 8, day, tzinfo=UTC), job_id)
    )

    snapshots: list[dict[str, bytes]] = []
    statuses: list[str] = []
    for _ in range(config.missing_runs_before_removed + 2):
        day += 1
        at = datetime(2026, 8, day, tzinfo=UTC)
        _touch_all(bronze.root, at)
        runner.run(run_id=f"run-{day}")
        lifecycle.run(collection_summary=_lever_summary(f"collect-{day}", at, job_id, seen=False))
        snapshots.append(_snapshot(silver.root))
        (entry,) = gold.load("lifecycle/state")["entries"].values()
        statuses.append(entry["status"])

    removal_run = config.missing_runs_before_removed - 1
    assert statuses[removal_run:] == ["removed"] * 3
    assert _only_silver(silver).metadata.status == PostingStatus.REMOVED
    # Silver is written once, on the removal run; later misses leave its bytes alone.
    assert snapshots[removal_run] != snapshots[removal_run - 1]
    assert snapshots[removal_run + 1] == snapshots[removal_run]
    assert snapshots[removal_run + 2] == snapshots[removal_run]


def test_reprocessing_keeps_superseded_record_inactive(tmp_path: Path) -> None:
    # Review Focus 3: processing replays the pre-edit Bronze version every run.
    runner, bronze, silver = build_runner(tmp_path)
    gold = GoldStorage(tmp_path / "gold")
    lifecycle = PostingLifecycleRunner(
        silver_storage=silver, gold_storage=gold, lifecycle_config=LifecycleConfig()
    )
    t1, t2, t3 = (datetime(2026, 8, day, tzinfo=UTC) for day in (1, 2, 3))
    bronze.save("lever/example-primary/job-1/version-1", lever_job("job-1"))
    _touch_all(bronze.root, t1)
    runner.run(run_id="run-1")
    old_id = _only_silver(silver).metadata.job_id
    lifecycle.run(collection_summary=_lever_summary("collect-1", t1, old_id))
    # The board retitles the posting: a new Bronze version with a new job_id.
    bronze.save(
        "lever/example-primary/job-1/version-2",
        {**lever_job("job-1"), "text": "Staff Data Scientist"},
    )
    _touch_all(bronze.root, t2)
    runner.run(run_id="run-2")
    (new_id,) = {
        silver.load(path.relative_to(silver.root).with_suffix("").as_posix()).metadata.job_id
        for path in silver.root.rglob("*.json")
    } - {old_id}
    lifecycle.run(collection_summary=_lever_summary("collect-2", t2, new_id))
    before = _snapshot(silver.root)

    _touch_all(bronze.root, t3)
    replayed = runner.run(run_id="run-3")

    old = silver.load(f"lever/{old_id}")
    assert old.metadata.status == PostingStatus.DUPLICATE
    assert old.metadata.superseded_by == new_id
    assert silver.load(f"lever/{new_id}").metadata.first_seen_at == t1
    assert replayed.silver_updated == 0
    assert replayed.silver_files_written == 0
    assert _snapshot(silver.root) == before


def test_target_stamp_does_not_count_as_update(tmp_path: Path) -> None:
    runner, bronze, silver = build_runner(tmp_path)
    bronze.save("lever/example-primary/job-1/version-1", lever_job("job-1"))
    runner.run(run_id="run-1")
    path = next(silver.root.rglob("*.json"))
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert stored["metadata"]["target"] == "example-primary"
    # Silver written before the field existed.
    del stored["metadata"]["target"]
    path.write_text(json.dumps(stored), encoding="utf-8")

    rerun = runner.run(run_id="run-2")

    assert rerun.silver_updated == 0
    assert rerun.silver_files_written == 1
    assert json.loads(path.read_text(encoding="utf-8"))["metadata"]["target"] == "example-primary"
    third = runner.run(run_id="run-3")
    assert (third.silver_updated, third.silver_files_written) == (0, 0)


def test_posted_salary_fields_do_not_count_as_update(tmp_path: Path) -> None:
    runner, bronze, silver = build_runner(tmp_path)
    payload = {
        **lever_job("job-1"),
        "salaryRange": {"min": 40, "max": 50, "currency": "USD", "interval": "per-hour-wage"},
    }
    bronze.save("lever/example-primary/job-1/version-1", payload)
    runner.run(run_id="run-1")
    path = next(silver.root.rglob("*.json"))
    stored = json.loads(path.read_text(encoding="utf-8"))
    posted = ("posted_min_amount", "posted_max_amount", "posted_pay_period")
    assert [stored["salary"][field] for field in posted] == [40, 50, "hourly"]
    # Silver written before the fields existed.
    for field in posted:
        del stored["salary"][field]
    path.write_text(json.dumps(stored), encoding="utf-8")

    rerun = runner.run(run_id="run-2")

    assert rerun.silver_updated == 0
    assert rerun.silver_files_written == 1
    rewritten = json.loads(path.read_text(encoding="utf-8"))["salary"]
    assert [rewritten[field] for field in posted] == [40, 50, "hourly"]
    assert (rewritten["min_amount"], rewritten["max_amount"]) == (83200, 104000)
    third = runner.run(run_id="run-3")
    assert (third.silver_updated, third.silver_files_written) == (0, 0)


def test_replayed_superseded_record_never_owns_a_duplicate_hash(tmp_path: Path) -> None:
    # A superseded record is inactive, so its replayed Bronze copy must not claim its
    # duplicate_hash for the run: a same-hash copy on another board stays ACTIVE whatever
    # order the snapshots are replayed in.
    runner, bronze, silver = build_runner(tmp_path)
    gold = GoldStorage(tmp_path / "gold")
    lifecycle = PostingLifecycleRunner(
        silver_storage=silver, gold_storage=gold, lifecycle_config=LifecycleConfig()
    )
    t1, t2, t3 = (datetime(2026, 8, day, tzinfo=UTC) for day in (1, 2, 3))
    bronze.save("lever/example-primary/job-1/version-1", lever_job("job-1"))
    _touch_all(bronze.root, t1)
    runner.run(run_id="run-1")
    old_id = _only_silver(silver).metadata.job_id
    lifecycle.run(collection_summary=_lever_summary("collect-1", t1, old_id))
    bronze.save(
        "lever/example-primary/job-1/version-2",
        {**lever_job("job-1"), "text": "Staff Data Scientist"},
    )
    _touch_all(bronze.root, t2)
    runner.run(run_id="run-2")
    (new_id,) = {
        silver.load(path.relative_to(silver.root).with_suffix("").as_posix()).metadata.job_id
        for path in silver.root.rglob("*.json")
    } - {old_id}
    lifecycle.run(collection_summary=_lever_summary("collect-2", t2, new_id))
    # Another board lists a copy with the old title, so it shares job-A's duplicate_hash.
    bronze.save("lever/example-secondary/job-9/version-1", lever_job("job-9"))

    _touch_all(bronze.root, t3)
    runner.run(run_id="run-3")

    copies = [
        silver.load(path.relative_to(silver.root).with_suffix("").as_posix())
        for path in silver.root.rglob("*.json")
    ]
    (copy,) = [item for item in copies if item.source.external_id == "job-9"]
    assert copy.metadata.duplicate_hash == silver.load(f"lever/{old_id}").metadata.duplicate_hash
    assert copy.metadata.status == PostingStatus.ACTIVE
    assert silver.load(f"lever/{old_id}").metadata.status == PostingStatus.DUPLICATE
