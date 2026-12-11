"""Tests for posting lifecycle transitions and canonical status updates."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from models.job_posting import (
    JobPosting,
    LocationInfo,
    PositionInfo,
    PostingStatus,
)
from models.lifecycle import LifecycleEventType
from pipeline import PostingLifecycleRunner
from storage import GoldStorage, SilverStorage
from tests.support.lifecycle import local_summary, numbered_posting, posting, target_summary
from utils.config import LifecycleConfig


def collection_summary(
    run_id: str,
    at: datetime,
    *,
    discovered: bool = True,
    observed: bool = True,
    query_name: str = "data-engineering",
    census: bool = False,
    profile_name: str = "fixture-profile",
) -> dict[str, object]:
    """Return complete target evidence for one profile run."""
    return {
        "run_id": run_id,
        "profile_name": profile_name,
        "finished_at": at.isoformat(),
        "targets": [
            {
                "target": "example-lever",
                "source": "lever",
                "succeeded": True,
                "collection_mode": "census" if census else "queried",
                "queries": [{"query_name": query_name, "succeeded": True}],
                "discovered_references": ["external-1"] if discovered else [],
                "observations": (
                    [
                        {
                            "reference": "external-1",
                            "job_id": "job-1",
                            "external_id": "external-1",
                        }
                    ]
                    if observed
                    else []
                ),
            }
        ],
    }


def test_lifecycle_tracks_change_missing_removal_and_reactivation(tmp_path: Path) -> None:
    t1 = datetime(2026, 8, 1, tzinfo=UTC)
    t2 = datetime(2026, 8, 2, tzinfo=UTC)
    t3 = datetime(2026, 8, 3, tzinfo=UTC)
    t4 = datetime(2026, 8, 4, tzinfo=UTC)
    t5 = datetime(2026, 8, 5, tzinfo=UTC)
    silver = SilverStorage(tmp_path / "silver")
    gold = GoldStorage(tmp_path / "gold")
    silver.save("lever/job-1", posting(t1))
    runner = PostingLifecycleRunner(
        silver_storage=silver,
        gold_storage=gold,
        lifecycle_config=LifecycleConfig(missing_runs_before_removed=2),
    )

    discovered = runner.run(collection_summary=collection_summary("run-1", t1))
    assert discovered.event_counts["discovered"] == 1
    assert discovered.current_counts == {"active": 1, "missing": 0, "removed": 0}

    replay = runner.run(collection_summary=collection_summary("run-1", t1))
    assert replay.already_applied is True
    assert replay.events == []

    changed_posting = posting(t1, "Build changed data systems with Python and SQL.")
    changed_posting.updated_at = t2
    silver.save("lever/job-1", changed_posting)
    changed = runner.run(collection_summary=collection_summary("run-2", t2))
    assert changed.event_counts["changed"] == 1
    # Seeing a posting again moves last_seen_at in the lifecycle state, not in Silver.
    assert silver.load("lever/job-1").metadata.last_seen_at == t1
    state_entry = next(iter(gold.load("lifecycle/state")["entries"].values()))
    assert state_entry["last_seen_at"].startswith("2026-08-02")

    missing = runner.run(
        collection_summary=collection_summary("run-3", t3, discovered=False, observed=False)
    )
    assert missing.event_counts["missing"] == 1
    assert missing.current_counts["missing"] == 1
    assert silver.load("lever/job-1").metadata.status == PostingStatus.ACTIVE

    removed = runner.run(
        collection_summary=collection_summary("run-4", t4, discovered=False, observed=False)
    )
    assert removed.event_counts["removed"] == 1
    assert removed.current_counts["removed"] == 1
    assert silver.load("lever/job-1").metadata.status == PostingStatus.REMOVED

    reactivated = runner.run(collection_summary=collection_summary("run-5", t5))
    assert reactivated.event_counts["reactivated"] == 1
    assert reactivated.current_counts["active"] == 1
    restored = silver.load("lever/job-1")
    assert restored.metadata.status == PostingStatus.ACTIVE
    assert restored.metadata.first_seen_at == t1
    assert restored.metadata.last_seen_at == t5
    state = gold.load("lifecycle/state")
    entry = next(iter(state["entries"].values()))
    assert entry["observation_count"] == 3
    assert entry["consecutive_missing_runs"] == 0


def test_failed_target_search_does_not_age_lifecycle_state(tmp_path: Path) -> None:
    at = datetime(2026, 8, 1, tzinfo=UTC)
    silver = SilverStorage(tmp_path / "silver")
    gold = GoldStorage(tmp_path / "gold")
    silver.save("lever/job-1", posting(at))
    runner = PostingLifecycleRunner(
        silver_storage=silver,
        gold_storage=gold,
        lifecycle_config=LifecycleConfig(missing_runs_before_removed=1),
    )
    runner.run(collection_summary=collection_summary("run-1", at))
    failed = collection_summary("run-2", datetime(2026, 8, 2, tzinfo=UTC))
    failed["targets"][0]["queries"][0]["succeeded"] = False

    result = runner.run(collection_summary=failed)

    assert result.events == []
    assert result.current_counts["active"] == 1
    assert silver.load("lever/job-1").metadata.status == PostingStatus.ACTIVE


def test_census_evidence_ages_entries_recorded_under_a_queried_scope(tmp_path: Path) -> None:
    times = [datetime(2026, 8, day, tzinfo=UTC) for day in range(1, 6)]
    silver = SilverStorage(tmp_path / "silver")
    gold = GoldStorage(tmp_path / "gold")
    silver.save("lever/job-1", posting(times[0]))
    runner = PostingLifecycleRunner(
        silver_storage=silver,
        gold_storage=gold,
        lifecycle_config=LifecycleConfig(missing_runs_before_removed=2),
    )
    runner.run(collection_summary=collection_summary("run-1", times[0], query_name="data"))
    entry = next(iter(gold.load("lifecycle/state")["entries"].values()))
    assert entry["query_names"] == ["data"]

    # Seen again by a census run: the entry moves to the census scope.
    runner.run(
        collection_summary=collection_summary("run-2", times[1], query_name="census", census=True)
    )
    entry = next(iter(gold.load("lifecycle/state")["entries"].values()))
    assert entry["query_names"] == ["census"]


def test_census_runs_without_the_reference_remove_a_queried_era_entry(tmp_path: Path) -> None:
    times = [datetime(2026, 8, day, tzinfo=UTC) for day in range(1, 4)]
    silver = SilverStorage(tmp_path / "silver")
    gold = GoldStorage(tmp_path / "gold")
    silver.save("lever/job-1", posting(times[0]))
    runner = PostingLifecycleRunner(
        silver_storage=silver,
        gold_storage=gold,
        lifecycle_config=LifecycleConfig(missing_runs_before_removed=2),
    )
    runner.run(collection_summary=collection_summary("run-1", times[0], query_name="data"))

    def census_run(run_id: str, at: datetime) -> object:
        return runner.run(
            collection_summary=collection_summary(
                run_id, at, discovered=False, observed=False, query_name="census", census=True
            )
        )

    assert census_run("run-2", times[1]).event_counts["missing"] == 1  # type: ignore[attr-defined]
    removed = census_run("run-3", times[2])
    assert removed.event_counts["removed"] == 1  # type: ignore[attr-defined]
    assert silver.load("lever/job-1").metadata.status == PostingStatus.REMOVED


def lifecycle_runner(tmp_path: Path, *postings: JobPosting) -> PostingLifecycleRunner:
    """Return a runner over tmp storage holding the given Silver postings."""
    silver = SilverStorage(tmp_path / "silver")
    for item in postings:
        silver.save(f"{item.source.name}/{item.metadata.job_id}", item)
    return PostingLifecycleRunner(
        silver_storage=silver,
        gold_storage=GoldStorage(tmp_path / "gold"),
        lifecycle_config=LifecycleConfig(missing_runs_before_removed=2),
    )


def entry_states(runner: PostingLifecycleRunner) -> dict[str, tuple[str, str, list[str]]]:
    """Return status, profile and query scope per source reference."""
    entries = runner.gold_storage.load("lifecycle/state")["entries"].values()
    return {
        entry["source_reference"]: (entry["status"], entry["profile_name"], entry["query_names"])
        for entry in entries
    }


def test_census_runs_under_a_new_profile_remove_an_old_profile_entry(tmp_path: Path) -> None:
    times = [datetime(2026, 8, day, tzinfo=UTC) for day in range(1, 5)]
    runner = lifecycle_runner(tmp_path, posting(times[0]))
    runner.run(collection_summary=collection_summary("run-1", times[0], profile_name="old"))

    def census_run(run_id: str, at: datetime) -> object:
        return runner.run(
            collection_summary=collection_summary(
                run_id,
                at,
                discovered=False,
                observed=False,
                query_name="census",
                census=True,
                profile_name="new",
            )
        )

    assert census_run("run-2", times[1]).event_counts["missing"] == 1  # type: ignore[attr-defined]
    assert entry_states(runner)["external-1"] == ("missing", "new", ["census"])
    assert census_run("run-3", times[2]).event_counts["removed"] == 1  # type: ignore[attr-defined]
    assert runner.silver_storage.load("lever/job-1").metadata.status == PostingStatus.REMOVED


def test_census_observation_moves_an_old_profile_entry_to_the_new_profile(
    tmp_path: Path,
) -> None:
    times = [datetime(2026, 8, day, tzinfo=UTC) for day in range(1, 3)]
    runner = lifecycle_runner(tmp_path, posting(times[0]))
    runner.run(collection_summary=collection_summary("run-1", times[0], profile_name="old"))
    runner.run(
        collection_summary=collection_summary(
            "run-2", times[1], query_name="census", census=True, profile_name="new"
        )
    )

    assert entry_states(runner)["external-1"] == ("active", "new", ["census"])


def test_queried_runs_with_new_queries_age_old_profile_entries(tmp_path: Path) -> None:
    times = [datetime(2026, 8, day, tzinfo=UTC) for day in range(1, 5)]
    runner = lifecycle_runner(
        tmp_path, numbered_posting(times[0], 1), numbered_posting(times[0], 2)
    )
    runner.run(
        collection_summary=target_summary(
            "run-1",
            times[0],
            query_names=["data-science", "data-engineering"],
            observed=[1, 2],
            profile_name="old-profile",
        )
    )

    new_queries = ["software", "data"]
    runner.run(
        collection_summary=target_summary("run-2", times[1], query_names=new_queries, observed=[1])
    )
    states = entry_states(runner)
    assert states["external-1"] == ("active", "new-profile", ["data", "software"])
    assert states["external-2"] == ("missing", "new-profile", ["data", "software"])

    removed = runner.run(
        collection_summary=target_summary("run-3", times[2], query_names=new_queries, observed=[1])
    )
    assert removed.event_counts["removed"] == 1
    assert entry_states(runner)["external-2"][0] == "removed"


def test_narrow_queried_run_in_the_same_profile_ages_only_its_own_scope(
    tmp_path: Path,
) -> None:
    times = [datetime(2026, 8, day, tzinfo=UTC) for day in range(1, 5)]
    runner = lifecycle_runner(
        tmp_path, numbered_posting(times[0], 1), numbered_posting(times[0], 2)
    )
    runner.run(
        collection_summary=target_summary(
            "run-1", times[0], query_names=["software", "data"], observed=[1]
        )
    )
    runner.run(
        collection_summary=target_summary("run-2", times[1], query_names=["data"], observed=[2])
    )
    assert entry_states(runner)["external-2"] == ("active", "new-profile", ["data"])

    for run_id, at in (("run-3", times[2]), ("run-4", times[3])):
        runner.run(collection_summary=target_summary(run_id, at, query_names=["data"], observed=[]))

    states = entry_states(runner)
    assert states["external-1"] == ("active", "new-profile", ["data", "software"])
    assert states["external-2"][0] == "removed"


def test_failed_search_under_a_new_profile_never_ages_old_entries(tmp_path: Path) -> None:
    times = [datetime(2026, 8, day, tzinfo=UTC) for day in range(1, 5)]
    runner = lifecycle_runner(tmp_path, numbered_posting(times[0], 1))
    runner.run(
        collection_summary=target_summary(
            "run-1", times[0], query_names=["data-science"], observed=[1], profile_name="old"
        )
    )
    for run_id, at in (("run-2", times[1]), ("run-3", times[2])):
        census = target_summary(
            run_id, at, query_names=["census"], observed=[], census=True, succeeded=False
        )
        queried = target_summary(run_id, at, query_names=["software"], observed=[])
        queried["targets"][0]["queries"].append(  # type: ignore[index]
            {"query_name": "data", "succeeded": False}
        )
        assert runner.run(collection_summary=census).events == []
        queried["run_id"] = f"{run_id}-queried"
        assert runner.run(collection_summary=queried).events == []

    assert entry_states(runner)["external-1"] == ("active", "old", ["data-science"])


def test_changed_watchlist_queries_still_age_old_entries(tmp_path: Path) -> None:
    times = [datetime(2026, 8, day, tzinfo=UTC) for day in range(1, 5)]
    runner = lifecycle_runner(
        tmp_path, numbered_posting(times[0], 1), numbered_posting(times[0], 2)
    )
    market = ["data", "software"]
    runner.run(
        collection_summary=target_summary(
            "run-1",
            times[0],
            query_names=[*market, "part-time"],
            observed=[1, 2],
            full_scope=True,
        )
    )
    # The owner edits the private watchlist queries: the same profile, a new query set.
    new_scope = [*market, "lab"]
    for run_id, at in (("run-2", times[1]), ("run-3", times[2])):
        runner.run(
            collection_summary=target_summary(
                run_id, at, query_names=new_scope, observed=[1], full_scope=True
            )
        )

    states = entry_states(runner)
    assert states["external-1"] == ("active", "new-profile", sorted(new_scope))
    assert states["external-2"] == ("removed", "new-profile", sorted(new_scope))
    assert runner.silver_storage.load("workday/job-2").metadata.status == PostingStatus.REMOVED


def test_subset_run_never_ages_entries_of_a_full_scope_run(tmp_path: Path) -> None:
    times = [datetime(2026, 8, day, tzinfo=UTC) for day in range(1, 5)]
    runner = lifecycle_runner(tmp_path, numbered_posting(times[0], 1))
    runner.run(
        collection_summary=target_summary(
            "run-1", times[0], query_names=["data", "software"], observed=[1], full_scope=True
        )
    )
    for run_id, at in (("run-2", times[1]), ("run-3", times[2])):
        runner.run(
            collection_summary=target_summary(
                run_id, at, query_names=["data"], observed=[], full_scope=False
            )
        )

    assert entry_states(runner)["external-1"][0] == "active"


# Stable posting identity (refocus Part D, Task 11a): a board editing a title or location
# gives the posting a new job_id; the lifecycle moves its entry and supersedes the old record.


def version(
    job_id: str,
    at: datetime,
    *,
    title: str = "Data Engineer",
    location: str | None = None,
    target: str = "example-lever",
    source: str = "lever",
    external_id: str = "external-1",
) -> JobPosting:
    """Return one Silver version of a posting stamped with its target."""
    item = posting(at)
    item.metadata.job_id = job_id
    item.metadata.target = target
    item.source.name = source
    item.source.external_id = external_id
    item.position = PositionInfo(title=title, normalized_title=title)
    if location is not None:
        item.location = LocationInfo(raw=location)
    return item.with_derived_metadata()


def target_outcome(
    job_id: str | None,
    *,
    target: str = "example-lever",
    source: str = "lever",
    reference: str = "external-1",
    succeeded: bool = True,
) -> dict[str, object]:
    """Return one target's evidence; ``job_id=None`` is a run that does not list the posting."""
    observed = job_id is not None
    return {
        "target": target,
        "source": source,
        "succeeded": succeeded,
        "collection_mode": "queried",
        "queries": [{"query_name": "data-engineering", "succeeded": succeeded}],
        "discovered_references": [reference] if observed else [],
        "observations": [{"reference": reference, "job_id": job_id}] if observed else [],
    }


def edit_summary(run_id: str, at: datetime, *outcomes: dict[str, object]) -> dict[str, object]:
    """Return a collection summary made of the given target outcomes."""
    return {
        "run_id": run_id,
        "profile_name": "fixture-profile",
        "finished_at": at.isoformat(),
        "targets": list(outcomes),
    }


def silver_record(runner: PostingLifecycleRunner, job_id: str, source: str = "lever") -> JobPosting:
    """Return the stored Silver record for one job id."""
    return runner.silver_storage.load(f"{source}/{job_id}")


def active_records(runner: PostingLifecycleRunner, external_id: str = "external-1") -> list[str]:
    """Return the job ids of active Silver records for one external id."""
    records = [
        runner.silver_storage.load(
            path.relative_to(runner.silver_storage.root).with_suffix("").as_posix()
        )
        for path in runner.silver_storage.root.rglob("*.json")
    ]
    return sorted(
        item.metadata.job_id
        for item in records
        if item.metadata.is_active and item.source.external_id == external_id
    )


def only_entry(runner: PostingLifecycleRunner) -> dict[str, object]:
    """Return the single lifecycle entry."""
    (entry,) = runner.gold_storage.load("lifecycle/state")["entries"].values()
    return entry  # type: ignore[no-any-return]


def silver_bytes(runner: PostingLifecycleRunner) -> dict[str, bytes]:
    """Return every Silver file's bytes."""
    root = runner.silver_storage.root
    return {path.relative_to(root).as_posix(): path.read_bytes() for path in root.rglob("*.json")}


DAYS = [datetime(2026, 9, day, tzinfo=UTC) for day in range(1, 8)]


def edited_runner(tmp_path: Path, edited: JobPosting) -> PostingLifecycleRunner:
    """Observe job-A on day 1, then store the edited version for day 2."""
    runner = lifecycle_runner(tmp_path, version("job-A", DAYS[0]))
    runner.run(collection_summary=edit_summary("run-1", DAYS[0], target_outcome("job-A")))
    runner.silver_storage.save(f"lever/{edited.metadata.job_id}", edited)
    return runner


def assert_moved_to_b(runner: PostingLifecycleRunner) -> None:
    """The entry points to job-B, which is the only active record."""
    old, new = silver_record(runner, "job-A"), silver_record(runner, "job-B")
    assert only_entry(runner)["job_id"] == "job-B"
    assert old.metadata.status == PostingStatus.DUPLICATE
    assert old.metadata.superseded_by == "job-B"
    assert new.metadata.status == PostingStatus.ACTIVE
    assert new.metadata.superseded_by is None
    assert active_records(runner) == ["job-B"]


def test_retitled_posting_keeps_one_active_record(tmp_path: Path) -> None:
    runner = edited_runner(tmp_path, version("job-B", DAYS[1], title="Senior Data Engineer"))

    runner.run(collection_summary=edit_summary("run-2", DAYS[1], target_outcome("job-B")))

    assert_moved_to_b(runner)


def test_relocated_posting_keeps_one_active_record(tmp_path: Path) -> None:
    runner = edited_runner(tmp_path, version("job-B", DAYS[1], location="Austin, TX"))

    runner.run(collection_summary=edit_summary("run-2", DAYS[1], target_outcome("job-B")))

    assert silver_record(runner, "job-B").position.title == "Data Engineer"
    assert_moved_to_b(runner)


def test_superseded_record_marked_duplicate_not_removed(tmp_path: Path) -> None:
    runner = edited_runner(tmp_path, version("job-B", DAYS[1], title="Senior Data Engineer"))

    result = runner.run(collection_summary=edit_summary("run-2", DAYS[1], target_outcome("job-B")))
    later = runner.run(collection_summary=edit_summary("run-3", DAYS[2], target_outcome("job-B")))

    assert result.superseded == 1
    assert result.repaired == 0
    assert result.event_counts["superseded"] == 1
    assert result.event_counts["removed"] == 0
    (event,) = [e for e in result.events if e.event_type == LifecycleEventType.SUPERSEDED]
    assert event.job_id == "job-A"  # the record that was retired
    assert result.summary()["superseded"] == 1
    assert result.summary()["repaired"] == 0
    assert later.events == []
    assert only_entry(runner)["removed_at"] is None
    assert only_entry(runner)["status"] == "active"
    assert silver_record(runner, "job-A").metadata.status == PostingStatus.DUPLICATE


def test_edited_posting_keeps_original_first_seen_at(tmp_path: Path) -> None:
    runner = edited_runner(tmp_path, version("job-B", DAYS[1], title="Senior Data Engineer"))
    entry_first_seen = only_entry(runner)["first_seen_at"]

    runner.run(collection_summary=edit_summary("run-2", DAYS[1], target_outcome("job-B")))

    assert silver_record(runner, "job-B").metadata.first_seen_at == DAYS[0]
    assert only_entry(runner)["first_seen_at"] == entry_first_seen


def test_repair_retires_existing_duplicates(tmp_path: Path) -> None:
    # Today's bug: the entry still points to job-A after job-B was observed, and both
    # records are active.
    runner = edited_runner(tmp_path, version("job-B", DAYS[1], title="Senior Data Engineer"))
    assert active_records(runner) == ["job-A", "job-B"]
    assert only_entry(runner)["job_id"] == "job-A"

    result = runner.run(collection_summary=edit_summary("run-2", DAYS[1], target_outcome("job-B")))

    assert result.superseded == 1
    assert_moved_to_b(runner)


def test_edit_then_close_leaves_no_active_record(tmp_path: Path) -> None:
    # Review Focus 1: the board retitled the posting (job-B was processed but never
    # reached the lifecycle) and then closed it.
    runner = edited_runner(tmp_path, version("job-B", DAYS[1], title="Senior Data Engineer"))

    closed = runner.run(collection_summary=edit_summary("run-2", DAYS[1], target_outcome(None)))

    assert closed.repaired == 1
    assert closed.superseded == 0
    assert closed.event_counts["superseded"] == 1
    assert silver_record(runner, "job-B").metadata.superseded_by == "job-A"
    assert silver_record(runner, "job-B").metadata.status == PostingStatus.DUPLICATE
    assert only_entry(runner)["status"] == "missing"

    misses = runner.lifecycle.missing_runs_before_removed
    for day in range(2, misses + 1):
        removed = runner.run(
            collection_summary=edit_summary(f"run-{day + 1}", DAYS[day], target_outcome(None))
        )

    assert removed.event_counts["removed"] == 1
    assert removed.repaired == 0
    assert silver_record(runner, "job-A").metadata.status == PostingStatus.REMOVED
    assert active_records(runner) == []


def test_repair_keeps_a_removed_record_removed(tmp_path: Path) -> None:
    # Data left by the bug: the entry's record was removed while the edited record it
    # never moved to stayed active. The repair retires that record and keeps the removal.
    runner = edited_runner(tmp_path, version("job-B", DAYS[1], title="Senior Data Engineer"))
    runner.silver_storage.delete("lever/job-B")
    for day, run_id in ((1, "run-2"), (2, "run-3")):
        runner.run(collection_summary=edit_summary(run_id, DAYS[day], target_outcome(None)))
    assert only_entry(runner)["status"] == "removed"
    runner.silver_storage.save(
        "lever/job-B", version("job-B", DAYS[1], title="Senior Data Engineer")
    )

    result = runner.run(collection_summary=edit_summary("run-4", DAYS[3], target_outcome(None)))

    assert result.repaired == 1
    assert result.current_counts["removed"] == 1
    assert silver_record(runner, "job-A").metadata.status == PostingStatus.REMOVED
    assert silver_record(runner, "job-B").metadata.superseded_by == "job-A"
    assert active_records(runner) == []


def test_reverted_edit_reactivates_original_record(tmp_path: Path) -> None:
    # Review Focus 2: title A -> B -> A over three runs.
    runner = edited_runner(tmp_path, version("job-B", DAYS[1], title="Senior Data Engineer"))
    runner.run(collection_summary=edit_summary("run-2", DAYS[1], target_outcome("job-B")))

    reverted = runner.run(
        collection_summary=edit_summary("run-3", DAYS[2], target_outcome("job-A"))
    )

    original, edited = silver_record(runner, "job-A"), silver_record(runner, "job-B")
    assert reverted.superseded == 1
    assert only_entry(runner)["job_id"] == "job-A"
    assert original.metadata.status == PostingStatus.ACTIVE
    assert original.metadata.superseded_by is None
    assert original.metadata.first_seen_at == DAYS[0]
    assert edited.metadata.status == PostingStatus.DUPLICATE
    assert edited.metadata.superseded_by == "job-A"
    assert active_records(runner) == ["job-A"]


def test_repair_is_idempotent(tmp_path: Path) -> None:
    runner = edited_runner(tmp_path, version("job-B", DAYS[1], title="Senior Data Engineer"))
    runner.run(collection_summary=edit_summary("run-2", DAYS[1], target_outcome("job-B")))
    before = silver_bytes(runner)

    again = runner.run(collection_summary=edit_summary("run-3", DAYS[2], target_outcome("job-B")))

    assert silver_bytes(runner) == before
    assert (again.superseded, again.repaired) == (0, 0)


def test_failed_target_is_never_repaired(tmp_path: Path) -> None:
    # Review Focus 4: the target fails on the run after the edit.
    runner = edited_runner(tmp_path, version("job-B", DAYS[1], title="Senior Data Engineer"))
    before = silver_bytes(runner)

    failed = runner.run(
        collection_summary=edit_summary("run-2", DAYS[1], target_outcome("job-B", succeeded=False))
    )

    assert (failed.superseded, failed.repaired) == (0, 0)
    assert failed.events == []
    assert silver_bytes(runner) == before
    assert only_entry(runner)["job_id"] == "job-A"


def test_orphan_check_never_matches_another_target(tmp_path: Path) -> None:
    # Review Focus 5: two Workday tenants reuse the requisition id R12618.
    first = version("job-one", DAYS[0], target="tenant-one", source="workday", external_id="R12618")
    second = version(
        "job-two",
        DAYS[0],
        title="Data Analyst",
        target="tenant-two",
        source="workday",
        external_id="R12618",
    )
    runner = lifecycle_runner(tmp_path, first, second)

    for run_id, at in (("run-1", DAYS[0]), ("run-2", DAYS[1])):
        result = runner.run(
            collection_summary=edit_summary(
                run_id,
                at,
                target_outcome(
                    "job-one", target="tenant-one", source="workday", reference="R12618"
                ),
                target_outcome(None, target="tenant-two", source="workday", reference="R12618"),
            )
        )
        assert (result.superseded, result.repaired) == (0, 0)

    assert silver_record(runner, "job-two", "workday").metadata.status == PostingStatus.ACTIVE
    assert silver_record(runner, "job-two", "workday").metadata.superseded_by is None
    assert active_records(runner, "R12618") == ["job-one", "job-two"]


def test_cross_source_duplicate_is_still_skipped(tmp_path: Path) -> None:
    duplicate = version("job-A", DAYS[0])
    duplicate.metadata.status = PostingStatus.DUPLICATE
    runner = lifecycle_runner(tmp_path, duplicate)
    before = silver_bytes(runner)

    result = runner.run(collection_summary=edit_summary("run-1", DAYS[0], target_outcome("job-A")))

    assert result.tracked_postings == 0
    assert result.events == []
    assert silver_bytes(runner) == before


# Workday and NextEra references embed the title and location slug, so an edit there also
# changes the observed reference. The lifecycle re-keys the entry with the same external id.

WD_OLD = "/job/New-York/Data-Engineer_R-101"
WD_RETITLED = "/job/New-York/Senior-Data-Engineer_R-101"
WD_RELOCATED = "/job/Austin/Data-Engineer_R-101"


def workday_version(job_id: str, at: datetime, **changes: str) -> JobPosting:
    """Return one Silver version of a Workday-style posting with requisition R-101."""
    return version(
        job_id, at, target="example-wd", source="workday", external_id="R-101", **changes
    )


def workday_outcome(*observed: tuple[str, str]) -> dict[str, object]:
    """Return one Workday-style target's evidence for (reference, job_id) observations."""
    return {
        "target": "example-wd",
        "source": "workday",
        "succeeded": True,
        "collection_mode": "queried",
        "queries": [{"query_name": "data-engineering", "succeeded": True}],
        "discovered_references": [reference for reference, _ in observed],
        "observations": [
            {"reference": reference, "job_id": job_id} for reference, job_id in observed
        ],
    }


def workday_entries(runner: PostingLifecycleRunner) -> dict[str, tuple[str, str]]:
    """Return (status, job_id) per source reference."""
    entries = runner.gold_storage.load("lifecycle/state")["entries"].values()
    return {entry["source_reference"]: (entry["status"], entry["job_id"]) for entry in entries}


def run_workday_edit(tmp_path: Path, edited: JobPosting, reference: str) -> PostingLifecycleRunner:
    """Observe job-A on day 1, then the edited record under its new reference for 3 runs."""
    runner = lifecycle_runner(tmp_path, workday_version("job-A", DAYS[0]))
    runner.run(
        collection_summary=edit_summary("run-1", DAYS[0], workday_outcome((WD_OLD, "job-A")))
    )
    runner.silver_storage.save(f"workday/{edited.metadata.job_id}", edited)
    for day in range(1, 4):
        result = runner.run(
            collection_summary=edit_summary(
                f"run-{day + 1}", DAYS[day], workday_outcome((reference, "job-B"))
            )
        )
        assert result.event_counts["removed"] == 0
    return runner


def assert_workday_moved_to_b(runner: PostingLifecycleRunner, reference: str) -> None:
    """One active entry under the new reference, pointing to job-B with the first sighting."""
    assert workday_entries(runner) == {reference: ("active", "job-B")}
    old, new = silver_record(runner, "job-A", "workday"), silver_record(runner, "job-B", "workday")
    assert old.metadata.status == PostingStatus.DUPLICATE
    assert old.metadata.superseded_by == "job-B"
    assert new.metadata.status == PostingStatus.ACTIVE
    assert new.metadata.first_seen_at == DAYS[0]
    assert only_entry(runner)["first_seen_at"] == DAYS[0].isoformat().replace("+00:00", "Z")
    assert active_records(runner, "R-101") == ["job-B"]


def test_workday_retitle_with_new_reference_keeps_one_active_record(tmp_path: Path) -> None:
    edited = workday_version("job-B", DAYS[1], title="Senior Data Engineer")

    runner = run_workday_edit(tmp_path, edited, WD_RETITLED)

    assert_workday_moved_to_b(runner, WD_RETITLED)


def test_workday_relocation_with_new_reference_keeps_one_active_record(tmp_path: Path) -> None:
    edited = workday_version("job-B", DAYS[1], location="Austin, TX")

    runner = run_workday_edit(tmp_path, edited, WD_RELOCATED)

    assert_workday_moved_to_b(runner, WD_RELOCATED)


def test_workday_requisition_listed_in_two_locations_stays_two_entries(tmp_path: Path) -> None:
    # One requisition listed in New York and Austin at once: both references are observed
    # in the same run, so neither is an edit of the other.
    runner = lifecycle_runner(
        tmp_path,
        workday_version("job-A", DAYS[0]),
        workday_version("job-B", DAYS[0], location="Austin, TX"),
    )
    runner.run(
        collection_summary=edit_summary("run-1", DAYS[0], workday_outcome((WD_OLD, "job-A")))
    )

    result = runner.run(
        collection_summary=edit_summary(
            "run-2", DAYS[1], workday_outcome((WD_OLD, "job-A"), (WD_RELOCATED, "job-B"))
        )
    )

    assert (result.superseded, result.repaired) == (0, 0)
    assert workday_entries(runner) == {
        WD_OLD: ("active", "job-A"),
        WD_RELOCATED: ("active", "job-B"),
    }
    assert active_records(runner, "R-101") == ["job-A", "job-B"]


def test_workday_edit_then_close_leaves_no_active_record(tmp_path: Path) -> None:
    # The edited record was processed under its new reference but the board closed the
    # requisition before the lifecycle observed it.
    runner = lifecycle_runner(tmp_path, workday_version("job-A", DAYS[0]))
    runner.run(
        collection_summary=edit_summary("run-1", DAYS[0], workday_outcome((WD_OLD, "job-A")))
    )
    runner.silver_storage.save(
        "workday/job-B", workday_version("job-B", DAYS[1], title="Senior Data Engineer")
    )

    for day in range(1, runner.lifecycle.missing_runs_before_removed + 1):
        runner.run(collection_summary=edit_summary(f"run-{day + 1}", DAYS[day], workday_outcome()))

    assert workday_entries(runner) == {WD_OLD: ("removed", "job-A")}
    assert silver_record(runner, "job-B", "workday").metadata.superseded_by == "job-A"
    assert active_records(runner, "R-101") == []


def test_local_run_tracks_its_own_run_id_and_keeps_the_github_latest(tmp_path: Path) -> None:
    at = datetime(2026, 8, 1, tzinfo=UTC)
    runner = lifecycle_runner(tmp_path, posting(at), numbered_posting(at, 2))
    runner.run(collection_summary=collection_summary("github-1", at))
    latest = runner.gold_storage.load("lifecycle/latest")
    summary = runner.gold_storage.load("lifecycle/summary")

    result = runner.run(collection_summary=local_summary("local-1", at, [2]), local=True)

    state = runner.gold_storage.load("lifecycle/state")
    assert state["last_collection_run_id"] == "github-1"
    assert state["last_local_collection_run_id"] == "local-1"
    assert result.events and not result.already_applied
    assert runner.gold_storage.exists("lifecycle/runs/local-1")
    assert set(result.output_paths) == {"state", "run"}
    assert runner.gold_storage.load("lifecycle/latest") == latest
    assert runner.gold_storage.load("lifecycle/summary") == summary

    assert runner.run(
        collection_summary=local_summary("local-1", at, [2]), local=True
    ).already_applied
    github = runner.run(collection_summary=collection_summary("github-2", at))
    assert not github.already_applied
    state = runner.gold_storage.load("lifecycle/state")
    assert state["last_local_collection_run_id"] == "local-1"
    assert state["last_collection_run_id"] == "github-2"


def test_pending_local_summary_is_returned_until_applied(tmp_path: Path) -> None:
    at = datetime(2026, 8, 1, tzinfo=UTC)
    runner = lifecycle_runner(tmp_path, numbered_posting(at, 2))
    assert runner.pending_local_summary() is None

    pending = local_summary("local-1", at, [2])
    runner.gold_storage.save("collection/local/latest", pending)
    assert runner.pending_local_summary() == pending

    runner.run(collection_summary=pending, local=True)
    assert runner.pending_local_summary() is None


def test_pending_local_summary_ignores_malformed_or_market_files(tmp_path: Path) -> None:
    at = datetime(2026, 8, 1, tzinfo=UTC)
    runner = lifecycle_runner(tmp_path)
    market = local_summary("local-1", at, [2])
    market["mode"] = "market"
    for payload in (["not", "a", "dict"], market, {"mode": "local"}):
        runner.gold_storage.save("collection/local/latest", payload)
        assert runner.pending_local_summary() is None
    path = runner.gold_storage.path_for("collection/local/latest", ".json")
    path.write_text("{not json", encoding="utf-8")
    assert runner.pending_local_summary() is None


def test_state_without_the_local_run_id_still_loads(tmp_path: Path) -> None:
    at = datetime(2026, 8, 1, tzinfo=UTC)
    runner = lifecycle_runner(tmp_path, numbered_posting(at, 2))
    runner.gold_storage.save(
        "lifecycle/state",
        {
            "schema_version": 1,
            "updated_at": at.isoformat(),
            "last_collection_run_id": "github-0",
            "entries": {},
        },
    )
    pending = local_summary("local-1", at, [2])
    runner.gold_storage.save("collection/local/latest", pending)

    assert runner.pending_local_summary() == pending
    result = runner.run(collection_summary=pending, local=True)
    assert result.current_counts["active"] == 1
    assert runner.gold_storage.load("lifecycle/state")["last_collection_run_id"] == "github-0"


def assert_created_before_updated(runner: PostingLifecycleRunner, job_id: str) -> JobPosting:
    """Load one Silver record (validation fails on the broken order) and check the order."""
    record = runner.silver_storage.load(f"lever/{job_id}")
    assert record.created_at <= record.updated_at
    return record


def test_older_local_evidence_on_a_newer_record_keeps_created_before_updated(
    tmp_path: Path,
) -> None:
    # The laptop observed the edit (job-B) on day 3; the GitHub run processed its Bronze on
    # day 4 (a fresh checkout stamps the file with the run time) and then applied the
    # laptop's summary, whose finished_at is the older day 3.
    runner = edited_runner(tmp_path, version("job-B", DAYS[3], title="Senior Data Engineer"))

    result = runner.run(
        collection_summary=edit_summary("local-1", DAYS[2], target_outcome("job-B")), local=True
    )

    assert result.superseded == 1
    record = assert_created_before_updated(runner, "job-B")
    assert record.updated_at == DAYS[2]
    assert record.created_at == DAYS[2]
    assert record.metadata.first_seen_at == DAYS[0]
    assert_created_before_updated(runner, "job-A")


def test_older_local_evidence_reactivating_a_newer_record_keeps_created_before_updated(
    tmp_path: Path,
) -> None:
    removed = posting(DAYS[3])
    removed.metadata.status = PostingStatus.REMOVED
    removed.metadata.is_active = False
    runner = lifecycle_runner(tmp_path, removed)

    runner.run(collection_summary=collection_summary("local-1", DAYS[2]), local=True)

    record = assert_created_before_updated(runner, "job-1")
    assert record.metadata.status == PostingStatus.ACTIVE
    assert (record.created_at, record.updated_at) == (DAYS[2], DAYS[2])


def test_older_evidence_removing_a_newer_record_keeps_created_before_updated(
    tmp_path: Path,
) -> None:
    runner = lifecycle_runner(tmp_path, posting(DAYS[0]))
    runner.run(collection_summary=collection_summary("run-1", DAYS[0]))
    # Reprocessed after the evidence below was collected.
    runner.silver_storage.save("lever/job-1", posting(DAYS[5]))

    for day in (1, 2):
        runner.run(
            collection_summary=collection_summary(
                f"run-{day + 1}", DAYS[day], discovered=False, observed=False
            )
        )

    record = assert_created_before_updated(runner, "job-1")
    assert record.metadata.status == PostingStatus.REMOVED
    assert (record.created_at, record.updated_at) == (DAYS[2], DAYS[2])


def test_market_evidence_keeps_the_record_created_at(tmp_path: Path) -> None:
    runner = edited_runner(tmp_path, version("job-B", DAYS[1], title="Senior Data Engineer"))

    runner.run(collection_summary=edit_summary("run-2", DAYS[2], target_outcome("job-B")))

    record = assert_created_before_updated(runner, "job-B")
    assert (record.created_at, record.updated_at) == (DAYS[1], DAYS[2])
