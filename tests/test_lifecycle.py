"""Tests for posting lifecycle transitions and canonical status updates."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from models.job_posting import (
    CompanyInfo,
    DescriptionInfo,
    JobPosting,
    PositionInfo,
    PostingMetadata,
    PostingStatus,
    SourceInfo,
    SourceType,
)
from pipeline import PostingLifecycleRunner
from storage import GoldStorage, SilverStorage
from utils.config import LifecycleConfig


def posting(at: datetime, description: str = "Build data systems with Python.") -> JobPosting:
    """Return one canonical lifecycle fixture."""
    return JobPosting(
        metadata=PostingMetadata(
            job_id="job-1",
            status=PostingStatus.ACTIVE,
            first_seen_at=at,
            last_seen_at=at,
        ),
        source=SourceInfo(
            name="lever",
            source_type=SourceType.ATS,
            external_id="external-1",
            url="https://jobs.example.com/external-1",
        ),
        company=CompanyInfo(name="Example", normalized_name="Example"),
        position=PositionInfo(title="Data Engineer", normalized_title="Data Engineer"),
        description=DescriptionInfo(clean_text=description),
        created_at=at,
        updated_at=at,
    ).with_derived_metadata()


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


def numbered_posting(at: datetime, number: int, source: str = "workday") -> JobPosting:
    """Return a posting with its own job id and external id."""
    item = posting(at)
    item.metadata.job_id = f"job-{number}"
    item.source.name = source
    item.source.external_id = f"external-{number}"
    return item


def target_summary(
    run_id: str,
    at: datetime,
    *,
    query_names: list[str],
    observed: list[int],
    profile_name: str = "new-profile",
    census: bool = False,
    succeeded: bool = True,
) -> dict[str, object]:
    """Return evidence for one Workday-style target with several queries."""
    return {
        "run_id": run_id,
        "profile_name": profile_name,
        "finished_at": at.isoformat(),
        "targets": [
            {
                "target": "example-workday",
                "source": "workday",
                "succeeded": succeeded,
                "collection_mode": "census" if census else "queried",
                "queries": [{"query_name": name, "succeeded": succeeded} for name in query_names],
                "discovered_references": [f"external-{number}" for number in observed],
                "observations": [
                    {"reference": f"external-{number}", "job_id": f"job-{number}"}
                    for number in observed
                ],
            }
        ],
    }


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
