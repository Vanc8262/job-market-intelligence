"""Tests for census collection (whole-board listing) versus queried collection."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from extractors import ExtractorRegistry
from pipeline import BronzeToSilverRunner, CandidateCollectionRunner
from pipeline.board_health import LOCAL_BOARD_HEALTH_KEY
from pipeline.candidate_collection import CandidateCollectionResult
from storage import BronzeStorage, GoldStorage, SilverStorage
from tests.support.targets import COHORT_FIELDS
from utils.checkpoint import CheckpointManager
from utils.config import Config, ExtractorTargetsConfig, LocalCollectionConfig


def lever_job(job_id: str) -> dict[str, object]:
    """Return one synthetic Lever posting."""
    return {
        "id": job_id,
        "text": "Marketing Coordinator",
        "categories": {"location": "Remote", "commitment": "Full-time"},
        "workplaceType": "remote",
        "description": "<p>Plans campaigns.</p>",
        "descriptionPlain": "Plans campaigns.",
        "hostedUrl": f"https://jobs.lever.co/acme/{job_id}",
    }


class Board:
    """A mock Lever board that records the requests it served."""

    def __init__(self, ids: list[str]) -> None:
        self.jobs = {job_id: lever_job(job_id) for job_id in ids}
        self.listings = 0

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/acme"):
            self.listings += 1
            return httpx.Response(200, json=list(self.jobs.values()))
        job_id = request.url.path.rsplit("/", 1)[-1]
        return httpx.Response(200, json=self.jobs[job_id])


def saved(tmp_path: Path) -> list[str]:
    """Return the references that have a Bronze folder."""
    return [path.name for path in (tmp_path / "bronze" / "lever" / "acme").iterdir()]


def build(tmp_path: Path, source: str = "lever") -> CandidateCollectionRunner:
    targets = ExtractorTargetsConfig.model_validate(
        {"targets": [{**COHORT_FIELDS, "name": "acme", "source": source, "site": "acme"}]}
    )
    registry = ExtractorRegistry(
        targets=targets,
        bronze_storage=BronzeStorage(tmp_path / "bronze"),
        checkpoint_manager=CheckpointManager(tmp_path / "checkpoints"),
    )
    return CandidateCollectionRunner(registry, gold_storage=GoldStorage(tmp_path / "gold"))


def run(runner: CandidateCollectionRunner, board: Board, **kwargs: object) -> dict[str, object]:
    result = runner.run(
        client=httpx.Client(transport=httpx.MockTransport(board.handler)),
        run_id="census-test",
        **kwargs,  # type: ignore[arg-type]
    )
    summary = result.summary()
    assert isinstance(summary, dict)
    return summary


def queried_lever_config(monkeypatch: pytest.MonkeyPatch) -> Config:
    """Return the shared config with lever moved from census to queried sources."""
    config = Config()
    collection = config.collection.model_copy(
        update={"census_sources": [], "queried_sources": ["lever"]}
    )
    monkeypatch.setattr(config, "_collection", collection)
    return config


def test_configured_census_cap_is_2000() -> None:
    limits = Config().collection.per_target_limit
    assert (limits.census, limits.queried) == (2000, 50)


def test_census_target_searches_once_with_empty_query_and_fetches_every_reference(
    tmp_path: Path,
) -> None:
    board = Board(["c", "a", "b"])
    summary = run(build(tmp_path), board)

    target = summary["targets"][0]  # type: ignore[index]
    assert board.listings == 1
    assert sorted(saved(tmp_path)) == ["a", "b", "c"]
    assert target["collection_mode"] == "census"
    assert target["capped"] is False
    assert [query["query_name"] for query in target["queries"]] == ["census"]
    assert target["queries"][0]["query"] == ""
    assert target["references_selected"] == 3
    assert summary["capped_targets"] == []
    assert summary["search_attempts"] == 1


def test_empty_census_board_succeeds_with_zero_references(tmp_path: Path) -> None:
    board = Board([])
    summary = run(build(tmp_path), board)

    target = summary["targets"][0]  # type: ignore[index]
    assert target["succeeded"] is True
    assert target["outcome"] == "succeeded"
    assert target["references_discovered"] == 0
    assert target["references_selected"] == 0
    assert summary["targets_failed"] == 0
    assert summary["extraction_failure_rate"] == 0.0


def test_census_board_over_the_cap_keeps_first_references_by_sort_and_reports_capped(
    tmp_path: Path,
) -> None:
    cap = 3
    ids = [f"job-{index:02d}" for index in range(cap + 5)]
    board = Board(list(reversed(ids)))
    summary = run(build(tmp_path), board, per_target_limit=cap)

    target = summary["targets"][0]  # type: ignore[index]
    assert target["capped"] is True
    assert target["references_discovered"] == cap + 5
    assert target["references_selected"] == cap
    assert sorted(saved(tmp_path)) == ids[:cap]
    assert summary["capped_targets"] == ["acme"]


def test_queried_target_keeps_query_search_and_is_never_capped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    targets = ExtractorTargetsConfig.model_validate(
        {"targets": [{**COHORT_FIELDS, "name": "acme", "source": "lever", "site": "acme"}]}
    )
    config = queried_lever_config(monkeypatch)
    registry = ExtractorRegistry(
        config=config,
        targets=targets,
        bronze_storage=BronzeStorage(tmp_path / "bronze"),
        checkpoint_manager=CheckpointManager(tmp_path / "checkpoints"),
    )
    runner = CandidateCollectionRunner(registry, gold_storage=GoldStorage(tmp_path / "gold"))
    board = Board(["a", "b"])
    summary = run(runner, board, query_names=["data"])

    target = summary["targets"][0]  # type: ignore[index]
    assert target["collection_mode"] == "queried"
    assert target["capped"] is False
    assert [query["query_name"] for query in target["queries"]] == ["data"]


def silver_runner(tmp_path: Path, config: Config | None = None):  # type: ignore[no-untyped-def]
    targets = ExtractorTargetsConfig.model_validate(
        {"targets": [{**COHORT_FIELDS, "name": "acme", "source": "lever", "site": "acme"}]}
    )
    bronze = BronzeStorage(tmp_path / "bronze")
    silver = SilverStorage(tmp_path / "silver")
    registry = ExtractorRegistry(
        config=config or Config(),
        targets=targets,
        bronze_storage=bronze,
        checkpoint_manager=CheckpointManager(tmp_path / "checkpoints"),
    )
    return (
        BronzeToSilverRunner(registry, silver_storage=silver),
        bronze,
        silver,
    )


def test_new_metadata_does_not_count_as_update(tmp_path: Path) -> None:
    runner, bronze, silver = silver_runner(tmp_path)
    bronze.save("lever/acme/job-1/version-1", lever_job("job-1"))
    runner.run(run_id="first")
    path = next(silver.root.rglob("*.json"))
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert stored["metadata"]["collection_mode"] == "census"
    # Silver written before the field existed.
    del stored["metadata"]["collection_mode"]
    path.write_text(json.dumps(stored), encoding="utf-8")

    rerun = runner.run(run_id="second")
    assert rerun.silver_updated == 0
    assert rerun.unchanged == 1
    # The old file reads as queried, so the stamp rewrites it once without an update.
    assert rerun.silver_files_written == 1
    assert json.loads(path.read_text(encoding="utf-8"))["metadata"]["collection_mode"] == "census"

    third = runner.run(run_id="third")
    assert (third.silver_updated, third.silver_files_written) == (0, 0)


def test_collection_mode_follows_the_routed_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner, bronze, silver = silver_runner(tmp_path, queried_lever_config(monkeypatch))
    bronze.save("lever/acme/job-1/version-1", lever_job("job-1"))
    runner.run(run_id="first")
    stored = json.loads(next(silver.root.rglob("*.json")).read_text(encoding="utf-8"))
    assert stored["metadata"]["collection_mode"] == "queried"


def test_archived_run_summary_drops_per_reference_lists_but_latest_keeps_them(
    tmp_path: Path,
) -> None:
    board = Board(["a", "b"])
    run(build(tmp_path), board)

    gold = GoldStorage(tmp_path / "gold")
    latest = gold.load("collection/latest")["targets"][0]
    archived_summary = gold.load("collection/runs/census-test")
    archived = archived_summary["targets"][0]
    assert latest["discovered_references"] == ["a", "b"]
    assert len(latest["observations"]) == 2
    assert "discovered_references" not in archived
    assert "observations" not in archived
    assert archived["references_discovered"] == 2
    assert archived["queries"][0]["query_name"] == "census"
    assert archived_summary["capped_targets"] == []


# Watchlist-only queries (refocus Part D, Task 11d).

MARKET_QUERIES = [query.query for query in Config().collection.queries if query.enabled]
WATCH_QUERIES = [{"name": "part-time", "query": "Part Time"}]


def workday_target(name: str, tenant: str, **fields: object) -> dict[str, object]:
    return {
        "name": name,
        "source": "workday",
        "company_name": "Example Co",
        "host": f"https://{tenant}.wd1.myworkdayjobs.com",
        "tenant": tenant,
        "site": "careers",
        **fields,
    }


class WorkdayBoards:
    """Mock Workday tenants that record each search text and answer from a fixed map."""

    def __init__(self, results: dict[str, list[str]] | None = None) -> None:
        self.results = results or {}
        self.searches: dict[str, list[str]] = {}

    def handler(self, request: httpx.Request) -> httpx.Response:
        tenant = request.url.host.split(".", 1)[0]
        if request.method == "POST":
            text = json.loads(request.content)["searchText"]
            self.searches.setdefault(tenant, []).append(text)
            paths = [f"/job/Remote/{reference}" for reference in self.results.get(text, [])]
            postings = [{"externalPath": path, "locationsText": "Remote"} for path in paths]
            return httpx.Response(200, json={"jobPostings": postings, "total": len(postings)})
        reference = request.url.path.rsplit("/", 1)[-1]
        return httpx.Response(
            200,
            json={
                "externalPath": f"/job/Remote/{reference}",
                "jobPostingInfo": {
                    "title": f"Lab Assistant {reference}",
                    "jobReqId": reference,
                    "jobDescription": "<p>Supports research with Python.</p>",
                    "location": "Remote",
                    "locationCountry": "United States",
                    "timeType": "Part time",
                },
            },
        )


def watch_registry(
    tmp_path: Path,
    public: list[dict[str, object]],
    watch_targets: list[dict[str, object]],
    monkeypatch: pytest.MonkeyPatch,
    local_sources: list[str] | None = None,
) -> ExtractorRegistry:
    """Return a registry over the shared config with a synthetic watchlist; no throttling.

    Nothing is local unless ``local_sources`` says so, so the watchlist budget tests keep
    exercising watchlist-only Workday targets in the GitHub run.
    """
    from utils.config import parse_watchlist

    config = Config()
    collection = config.collection.model_copy(
        update={"local_collection": LocalCollectionConfig(sources=local_sources or [])}
    )
    monkeypatch.setattr(config, "_collection", collection)
    registry = ExtractorRegistry(
        config=config,
        targets=ExtractorTargetsConfig.model_validate(
            {"targets": [{**COHORT_FIELDS, **target} for target in public]}
        ),
        watchlist=parse_watchlist({"targets": watch_targets, "queries": WATCH_QUERIES}),
        bronze_storage=BronzeStorage(tmp_path / "bronze"),
        checkpoint_manager=CheckpointManager(tmp_path / "checkpoints"),
    )
    create = registry.create

    def unthrottled(*args: object, **kwargs: object) -> object:
        extractor = create(*args, **kwargs)  # type: ignore[arg-type]
        extractor._sleep = lambda _seconds: None  # type: ignore[attr-defined]
        return extractor

    monkeypatch.setattr(registry, "create", unthrottled)
    return registry


def collect(
    tmp_path: Path, registry: ExtractorRegistry, boards: WorkdayBoards, **kwargs: object
) -> dict[str, dict[str, object]]:
    runner = CandidateCollectionRunner(registry, gold_storage=GoldStorage(tmp_path / "gold"))
    result = runner.run(
        client=httpx.Client(transport=httpx.MockTransport(boards.handler)),
        run_id="watch-test",
        **kwargs,  # type: ignore[arg-type]
    )
    return {target["target"]: target for target in result.summary()["targets"]}  # type: ignore[index, union-attr]


def test_watchlist_queries_run_only_on_watchlist_only_targets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry = watch_registry(
        tmp_path,
        [workday_target("example-public-workday", "examplepublic")],
        [workday_target("example-watch-workday", "examplewatch")],
        monkeypatch,
    )
    boards = WorkdayBoards()
    targets = collect(tmp_path, registry, boards)

    assert len(MARKET_QUERIES) == 9
    assert boards.searches["examplewatch"] == [*MARKET_QUERIES, "Part Time"]
    assert boards.searches["examplepublic"] == MARKET_QUERIES
    watch_queries = [query["query_name"] for query in targets["example-watch-workday"]["queries"]]  # type: ignore[index]
    assert watch_queries[-1] == "part-time"
    assert len(targets["example-public-workday"]["queries"]) == 9  # type: ignore[arg-type]


def test_shared_public_board_never_gets_watchlist_queries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shared = workday_target("example-public-workday", "examplepublic")
    registry = watch_registry(
        tmp_path, [shared], [{**shared, "name": "example-watch-alias"}], monkeypatch
    )
    assert registry.is_watchlist("example-public-workday")
    assert not registry.is_watchlist_only("example-public-workday")
    boards = WorkdayBoards()
    collect(tmp_path, registry, boards)

    assert boards.searches == {"examplepublic": MARKET_QUERIES}


def test_watchlist_queries_skip_census_sources(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry = watch_registry(
        tmp_path,
        [],
        [
            {
                "name": "example-watch-greenhouse",
                "source": "greenhouse",
                "company_name": "Example Watch Co",
                "board_token": "examplewatch",
            }
        ],
        monkeypatch,
    )
    searches: list[str] = []
    original = registry.create

    def recording(*args: object, **kwargs: object) -> object:
        extractor = original(*args, **kwargs)  # type: ignore[arg-type]
        search = extractor.search_jobs  # type: ignore[attr-defined]

        def search_jobs(query: str, location: str | None = None) -> list[str]:
            searches.append(query)
            return search(query, location)  # type: ignore[no-any-return]

        extractor.search_jobs = search_jobs  # type: ignore[attr-defined]
        return extractor

    monkeypatch.setattr(registry, "create", recording)
    boards = WorkdayBoards()
    original_handler = boards.handler

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/jobs"):
            return httpx.Response(200, json={"jobs": []})
        return original_handler(request)

    boards.handler = handler  # type: ignore[method-assign]
    targets = collect(tmp_path, registry, boards)

    assert searches == [""]
    target = targets["example-watch-greenhouse"]
    assert target["collection_mode"] == "census"
    assert [query["query_name"] for query in target["queries"]] == ["census"]  # type: ignore[attr-defined]


def test_watchlist_queries_share_the_queried_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry = watch_registry(
        tmp_path, [], [workday_target("example-watch-workday", "examplewatch")], monkeypatch
    )
    market = [f"D-{index}" for index in range(10)]
    watch = [f"P-{index}" for index in range(10)]
    boards = WorkdayBoards({"Data": market, "Part Time": watch})
    target = collect(tmp_path, registry, boards, per_target_limit=5)["example-watch-workday"]

    assert target["references_discovered"] == 20
    assert target["references_selected"] == 5
    fetched = [item["reference"] for item in target["observations"]]  # type: ignore[attr-defined]
    assert fetched == [f"/job/Remote/{ref}" for ref in ["D-0", "P-0", "D-1", "P-1", "D-2"]]


def test_full_scope_reported_for_complete_query_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry = watch_registry(
        tmp_path,
        [workday_target("example-public-workday", "examplepublic")],
        [workday_target("example-watch-workday", "examplewatch")],
        monkeypatch,
    )
    targets = collect(tmp_path, registry, WorkdayBoards())

    assert targets["example-public-workday"]["full_scope"] is True
    assert targets["example-watch-workday"]["full_scope"] is True
    archived = GoldStorage(tmp_path / "gold").load("collection/runs/watch-test")
    assert all(target["full_scope"] is True for target in archived["targets"])
    # A census board lists everything, so its evidence is full scope too.
    census = run(build(tmp_path / "census"), Board(["a"]))
    assert census["targets"][0]["full_scope"] is True  # type: ignore[index]


def test_query_subset_run_is_not_full_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry = watch_registry(
        tmp_path,
        [workday_target("example-public-workday", "examplepublic")],
        [workday_target("example-watch-workday", "examplewatch")],
        monkeypatch,
    )
    boards = WorkdayBoards()
    targets = collect(tmp_path, registry, boards, query_names=["data"])

    assert targets["example-public-workday"]["full_scope"] is False
    assert targets["example-watch-workday"]["full_scope"] is False
    # A subset run is a debugging tool: it searches only what was asked for, so watchlist
    # queries never spend run time or the 429 budget there.
    assert boards.searches == {"examplepublic": ["Data"], "examplewatch": ["Data"]}
    watch_queries = targets["example-watch-workday"]["queries"]
    assert [query["query_name"] for query in watch_queries] == ["data"]  # type: ignore[attr-defined]


def test_watchlist_query_postings_carry_watchlist_cohort(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry = watch_registry(
        tmp_path, [], [workday_target("example-watch-workday", "examplewatch")], monkeypatch
    )
    boards = WorkdayBoards({"Part Time": ["R-1"]})
    target = collect(tmp_path, registry, boards)["example-watch-workday"]
    found = {query["query_name"]: query["references_found"] for query in target["queries"]}  # type: ignore[attr-defined]
    assert found["part-time"] == 1
    assert sum(found.values()) == 1  # only the watchlist query found it

    silver = SilverStorage(tmp_path / "silver")
    BronzeToSilverRunner(registry, silver_storage=silver).run(run_id="watch-process")
    records = [json.loads(path.read_text("utf-8")) for path in silver.root.rglob("*.json")]
    assert len(records) == 1
    metadata = records[0]["metadata"]
    assert metadata["cohort"] == "watchlist"
    assert metadata["watchlist"] is True
    assert metadata["target"] == "example-watch-workday"


# Watchlist run budget: watchlist-only targets run last and are bounded by the clock and by
# throttling, so a throttling board cannot push the run past its timeout.

WATCH_NAME = "example-watch-workday"
WATCH_TENANT = "examplewatch"
BUDGET = Config().collection.watchlist_budget


class FakeClock:
    """A monotonic clock (seconds) that only moves when a test or a mock request moves it."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class TimedBoards(WorkdayBoards):
    """Workday boards whose searches and fetches advance a fake clock per tenant."""

    def __init__(
        self,
        clock: FakeClock,
        results: dict[str, list[str]] | None = None,
        *,
        search_seconds: dict[str, float] | None = None,
        fetch_seconds: dict[str, float] | None = None,
    ) -> None:
        super().__init__(results)
        self.clock = clock
        self.search_seconds = search_seconds or {}
        self.fetch_seconds = fetch_seconds or {}
        self.fetches: dict[str, list[str]] = {}

    def handler(self, request: httpx.Request) -> httpx.Response:
        tenant = request.url.host.split(".", 1)[0]
        if request.method == "POST":
            self.clock.now += self.search_seconds.get(tenant, 0.0)
        else:
            self.fetches.setdefault(tenant, []).append(request.url.path.rsplit("/", 1)[-1])
            self.clock.now += self.fetch_seconds.get(tenant, 0.0)
        return super().handler(request)


def budget_collect(
    tmp_path: Path,
    registry: ExtractorRegistry,
    boards: TimedBoards,
    run_id: str = "budget-test",
    run_at: datetime | None = None,
    **kwargs: object,
) -> dict[str, object]:
    runner = CandidateCollectionRunner(
        registry, gold_storage=GoldStorage(tmp_path / "gold"), clock=boards.clock
    )
    if run_at is not None:
        runner.now = lambda: run_at
    result = runner.run(
        client=httpx.Client(transport=httpx.MockTransport(boards.handler)),
        run_id=run_id,
        **kwargs,  # type: ignore[arg-type]
    )
    summary = result.summary()
    assert isinstance(summary, dict)
    return summary


def by_target(summary: dict[str, object]) -> dict[str, dict[str, object]]:
    return {target["target"]: target for target in summary["targets"]}  # type: ignore[attr-defined, index]


def test_watchlist_budget_config_defaults_and_loads_without_the_block() -> None:
    from utils.config import CollectionConfig, WatchlistBudgetConfig

    assert (BUDGET.stop_after_minutes, BUDGET.target_minutes, BUDGET.throttled_request_limit) == (
        95,
        10,
        4,
    )
    data = Config().collection.model_dump()
    del data["watchlist_budget"]
    legacy = CollectionConfig.model_validate(data)
    assert legacy.watchlist_budget == WatchlistBudgetConfig()
    data["watchlist_budget"] = {
        "stop_after_minutes": 60,
        "target_minutes": 7.5,
        "throttled_request_limit": 2,
    }
    assert CollectionConfig.model_validate(data).watchlist_budget.target_minutes == 7.5
    for bad in (
        {"stop_after_minutes": 0},
        {"target_minutes": -1},
        {"throttled_request_limit": 0},
        {"unknown": 1},
    ):
        with pytest.raises(ValueError):
            CollectionConfig.model_validate({**data, "watchlist_budget": bad})


def test_watchlist_only_targets_run_after_market_targets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry = watch_registry(
        tmp_path,
        [
            workday_target("example-public-a", "examplepublica"),
            workday_target("example-public-b", "examplepublicb"),
        ],
        [
            workday_target("example-watch-a", "examplewatcha"),
            workday_target("example-watch-b", "examplewatchb"),
        ],
        monkeypatch,
    )
    boards = TimedBoards(FakeClock())
    summary = budget_collect(
        tmp_path,
        registry,
        boards,
        target_names=["example-watch-a", "example-public-a", "example-watch-b", "example-public-b"],
    )

    order = [target["target"] for target in summary["targets"]]  # type: ignore[attr-defined, index]
    assert order[:2] == ["example-public-a", "example-public-b"]
    assert sorted(order[2:]) == ["example-watch-a", "example-watch-b"]
    assert list(boards.searches)[:2] == ["examplepublica", "examplepublicb"]
    assert summary["budget_skipped_targets"] == []


def test_watchlist_only_targets_rotate_by_run_date(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from datetime import date, timedelta

    watch = ["example-watch-a", "example-watch-b", "example-watch-c"]
    registry = watch_registry(
        tmp_path,
        [workday_target("example-public-a", "examplepublica")],
        [workday_target(name, name.replace("-", "")) for name in watch],
        monkeypatch,
    )
    runner = CandidateCollectionRunner(registry, gold_storage=GoldStorage(tmp_path / "gold"))
    targets = [watch[0], "example-public-a", watch[1], watch[2]]
    day = date(2026, 12, 2)
    for offset in range(3):
        run_date = day + timedelta(days=offset)
        shift = run_date.toordinal() % 3
        assert runner._ordered_targets(targets, run_date) == [
            "example-public-a",
            *watch[shift:],
            *watch[:shift],
        ]
    # Three consecutive days put a different watchlist target last each day.
    lasts = {runner._ordered_targets(targets, day + timedelta(days=n))[-1] for n in range(3)}
    assert lasts == set(watch)
    # One or no watchlist-only target: nothing to rotate.
    assert runner._ordered_targets([watch[0], "example-public-a"], day) == [
        "example-public-a",
        watch[0],
    ]
    assert runner._ordered_targets(["example-public-a"], day) == ["example-public-a"]


def test_census_watchlist_targets_run_before_queried_watchlist_targets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from datetime import date, timedelta

    census = ["example-watch-gh-a", "example-watch-gh-b"]
    queried = ["example-watch-wd-a", "example-watch-wd-b"]
    watch = [
        *[
            {
                "name": name,
                "source": "greenhouse",
                "company_name": "Example Watch Co",
                "board_token": name.replace("-", ""),
            }
            for name in census
        ],
        *[workday_target(name, name.replace("-", "")) for name in queried],
    ]
    registry = watch_registry(
        tmp_path, [workday_target("example-public-a", "examplepublica")], watch, monkeypatch
    )
    runner = CandidateCollectionRunner(registry, gold_storage=GoldStorage(tmp_path / "gold"))
    # Interleaved input: queried boards listed before the census ones.
    targets = [queried[0], census[0], "example-public-a", queried[1], census[1]]
    day = date(2026, 12, 2)
    for offset in range(2):
        run_date = day + timedelta(days=offset)
        shift = run_date.toordinal() % 2
        assert runner._ordered_targets(targets, run_date) == [
            "example-public-a",
            *census[shift:],
            *census[:shift],
            *queried[shift:],
            *queried[:shift],
        ]
    # The two dates differ, so the rotation is actually exercised.
    assert runner._ordered_targets(targets, day) != runner._ordered_targets(
        targets, day + timedelta(days=1)
    )


# Weekly probe (docs/design/2026-12-15-dead-board-rule.md, decision 3): a confirmed dead
# board or a 404 dead candidate is asked once every probe_every_days days, after the market.

PROBE_RUN = datetime(2026, 12, 1, 10, 17, tzinfo=UTC)
CONFIRMED_DEAD = "2026-11-20"
MARKET_QUERY_NAMES = [query.name for query in Config().collection.queries if query.enabled]


def probe_collect(
    tmp_path: Path,
    registry: ExtractorRegistry,
    boards: WorkdayBoards,
    run_at: datetime = PROBE_RUN,
    **kwargs: object,
) -> tuple[CandidateCollectionRunner, dict[str, object]]:
    """Run once on ``run_at``; return the runner and the summary."""
    runner = CandidateCollectionRunner(registry, gold_storage=GoldStorage(tmp_path / "gold"))
    runner.now = lambda: run_at
    result = runner.run(
        client=httpx.Client(transport=httpx.MockTransport(boards.handler)),
        run_id=f"probe-{run_at.date().isoformat()}",
        **kwargs,  # type: ignore[arg-type]
    )
    summary = result.summary()
    assert isinstance(summary, dict)
    return runner, summary


def test_queried_probe_runs_one_query_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from datetime import timedelta

    from utils.config import watchlist_label

    registry = watch_registry(
        tmp_path,
        [
            workday_target("example-public-dead", "examplepublicdead", dead_since=CONFIRMED_DEAD),
            workday_target("example-public-live", "examplepubliclive"),
        ],
        [workday_target(WATCH_NAME, WATCH_TENANT, dead_since=CONFIRMED_DEAD)],
        monkeypatch,
    )
    boards = WorkdayBoards()  # every search answers with an empty list: no revival
    _, summary = probe_collect(tmp_path, registry, boards)

    # The live board runs every market query; each probe only the first query it would run
    # (the watchlist-only target's own watchlist queries come after the market queries).
    assert boards.searches["examplepubliclive"] == MARKET_QUERIES
    assert boards.searches["examplepublicdead"] == MARKET_QUERIES[:1]
    assert boards.searches[WATCH_TENANT] == MARKET_QUERIES[:1]
    targets = by_target(summary)
    assert targets["example-public-live"]["full_scope"] is True
    assert targets["example-public-dead"]["full_scope"] is False
    assert targets[WATCH_NAME]["full_scope"] is False
    assert (
        [query["query"] for query in targets["example-public-dead"]["queries"]]
        == (  # type: ignore[attr-defined, index]
            MARKET_QUERIES[:1]
        )
    )
    assert summary["probed_targets"] == ["example-public-dead", watchlist_label(WATCH_NAME)]

    # A --query-name run probes with the first of the run's selected queries.
    boards = WorkdayBoards()
    later = PROBE_RUN + timedelta(days=7)
    _, subset = probe_collect(
        tmp_path,
        registry,
        boards,
        later,
        query_names=[MARKET_QUERY_NAMES[2], MARKET_QUERY_NAMES[1]],
    )
    assert boards.searches["examplepublicdead"] == [MARKET_QUERIES[2]]
    assert boards.searches[WATCH_TENANT] == [MARKET_QUERIES[2]]
    assert boards.searches["examplepubliclive"] == [MARKET_QUERIES[2], MARKET_QUERIES[1]]
    assert len(subset["probed_targets"]) == 2  # type: ignore[arg-type]


def test_probe_only_market_targets_run_after_other_market_targets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from datetime import timedelta

    from pipeline.board_health import BOARD_HEALTH_KEY

    public = [
        workday_target("example-public-a", "examplepublica", dead_since=CONFIRMED_DEAD),
        workday_target("example-public-b", "examplepublicb"),
        workday_target("example-public-c", "examplepublicc"),
        workday_target("example-public-d", "examplepublicd"),
    ]
    watch = [
        workday_target("example-watch-a", "examplewatcha"),
        workday_target("example-watch-b", "examplewatchb", dead_since=CONFIRMED_DEAD),
        workday_target("example-watch-c", "examplewatchc"),
    ]
    registry = watch_registry(tmp_path, public, watch, monkeypatch)
    probed_on = (PROBE_RUN.date() - timedelta(days=7)).isoformat()
    GoldStorage(tmp_path / "gold").save(
        BOARD_HEALTH_KEY,
        {
            # A 404 dead candidate whose weekly probe is due today.
            "example-public-d": {
                "added_on": COHORT_FIELDS["added_on"],
                "first_attempt_on": "2026-11-20",
                "last_attempt_on": probed_on,
                "consecutive_failed_or_empty": 3,
                "consecutive_404s": 3,
                "last_status": "not_found",
            }
        },
    )
    names = [
        "example-watch-a",
        "example-public-a",
        "example-watch-b",
        "example-public-b",
        "example-public-d",
        "example-watch-c",
        "example-public-c",
    ]
    boards = WorkdayBoards()
    runner, summary = probe_collect(tmp_path, registry, boards, target_names=names)

    order = [target["target"] for target in summary["targets"]]  # type: ignore[attr-defined, index]
    assert order[:4] == [
        "example-public-b",
        "example-public-c",
        "example-public-a",
        "example-public-d",
    ]
    # Watchlist targets keep their usual place, the probe-only one included.
    assert order[4:] == runner._ordered_targets(names, PROBE_RUN.date())[4:]
    assert list(boards.searches)[:4] == [
        "examplepublicb",
        "examplepublicc",
        "examplepublica",
        "examplepublicd",
    ]
    assert len(summary["probed_targets"]) == 3  # type: ignore[arg-type]


BUDGET_RUN = datetime(2026, 12, 2, 10, 17, tzinfo=UTC)


class ForbiddenWatchBoards(TimedBoards):
    """Timed boards where the watchlist tenant answers every search with HTTP 403 (no retry)."""

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.url.host.split(".", 1)[0] == WATCH_TENANT and request.method == "POST":
            self.clock.now += self.search_seconds.get(WATCH_TENANT, 0.0)
            return httpx.Response(403, json={"error": "forbidden"})
        return super().handler(request)


def test_budget_stop_before_any_answer_records_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry = watch_registry(tmp_path, [], [workday_target(WATCH_NAME, WATCH_TENANT)], monkeypatch)
    before = {
        "added_on": None,
        "first_attempt_on": "2026-11-20",
        "last_attempt_on": "2026-12-01",
        "last_success_on": "2026-11-30",
        "last_nonempty_on": "2026-11-30",
        "consecutive_failed_or_empty": 1,
        "consecutive_404s": 0,
        "last_status": "error",
    }
    GoldStorage(tmp_path / "gold").save("collection/board_health", {WATCH_NAME: before})
    # The first search fails (403, not retried) and uses the whole target budget, so every
    # other search is cut: no search answered, so the run is not an attempt.
    boards = ForbiddenWatchBoards(
        FakeClock(), search_seconds={WATCH_TENANT: BUDGET.target_minutes * 60}
    )
    watch = by_target(budget_collect(tmp_path, registry, boards, run_at=BUDGET_RUN))[WATCH_NAME]

    assert watch["budget_stop"] == "watchlist target budget of 10 minutes reached"
    assert not any(query["succeeded"] for query in watch["queries"])  # type: ignore[attr-defined]
    assert GoldStorage(tmp_path / "gold").load("collection/board_health")[WATCH_NAME] == before


def test_budget_stop_after_answers_counts_as_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    today = BUDGET_RUN.date().isoformat()
    for folder, results in (("empty", {}), ("found", {"Software Engineer": ["R-1"]})):
        root = tmp_path / folder
        registry = watch_registry(root, [], [workday_target(WATCH_NAME, WATCH_TENANT)], monkeypatch)
        # Each search takes half the target budget, so two searches answer and the rest are cut.
        boards = TimedBoards(
            FakeClock(), results, search_seconds={WATCH_TENANT: BUDGET.target_minutes * 60 / 2}
        )
        watch = by_target(budget_collect(root, registry, boards, run_at=BUDGET_RUN))[WATCH_NAME]
        assert watch["outcome"] == "succeeded"
        assert watch["budget_stop"] == "watchlist target budget of 10 minutes reached"
        entry = GoldStorage(root / "gold").load("collection/board_health")[WATCH_NAME]
        assert entry["last_status"] == "ok"
        assert entry["last_success_on"] == today
        assert entry["last_attempt_on"] == today
        assert entry["consecutive_404s"] == 0
        if folder == "empty":
            # The searches answered with nothing before the cut: an empty success.
            assert watch["references_discovered"] == 0
            assert entry["consecutive_failed_or_empty"] == 1
            assert entry["last_nonempty_on"] is None
        else:
            # With references it is a success with postings.
            assert watch["references_discovered"] == 1
            assert entry["consecutive_failed_or_empty"] == 0
            assert entry["last_nonempty_on"] == today


def test_watchlist_target_past_the_run_deadline_is_skipped_not_failed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from utils.logger import logger

    registry = watch_registry(
        tmp_path,
        [workday_target("example-public-workday", "examplepublic")],
        [workday_target(WATCH_NAME, WATCH_TENANT)],
        monkeypatch,
    )
    clock = FakeClock()
    # The market target alone uses up the whole watchlist run budget.
    per_search = BUDGET.stop_after_minutes * 60 / len(MARKET_QUERIES)
    boards = TimedBoards(clock, search_seconds={"examplepublic": per_search})
    lines: list[str] = []
    sink = logger.add(lines.append, serialize=True, level="DEBUG")
    try:
        summary = budget_collect(tmp_path, registry, boards)
    finally:
        logger.remove(sink)

    watch = by_target(summary)[WATCH_NAME]
    assert WATCH_TENANT not in boards.searches
    assert watch["outcome"] == "skipped: budget"
    assert watch["succeeded"] is False
    assert watch["budget_stop"] == "watchlist run budget of 95 minutes reached"
    assert summary["budget_skipped_targets"] == [WATCH_NAME]
    assert summary["targets_attempted"] == 1
    assert summary["targets_failed"] == 0
    assert summary["extraction_failure_rate"] == 0.0
    health = GoldStorage(tmp_path / "gold").load("collection/board_health")
    assert health["example-public-workday"]["last_status"] == "ok"
    # The disabled check keeps a blank entry for every target; no run result is recorded.
    assert health[WATCH_NAME]["last_status"] is None
    logged = "\n".join(lines)
    assert "candidate_target_skipped_budget" in logged
    assert "watchlist#" in logged
    assert WATCH_NAME not in logged
    assert WATCH_TENANT not in logged


def test_target_budget_cuts_remaining_searches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from utils.logger import logger

    registry = watch_registry(tmp_path, [], [workday_target(WATCH_NAME, WATCH_TENANT)], monkeypatch)
    clock = FakeClock()
    # Each search takes half the target budget, so the third search is never sent.
    boards = TimedBoards(
        clock,
        {"Software Engineer": ["R-1"]},
        search_seconds={WATCH_TENANT: BUDGET.target_minutes * 60 / 2},
    )
    lines: list[str] = []
    sink = logger.add(lines.append, serialize=True, level="DEBUG")
    try:
        summary = budget_collect(tmp_path, registry, boards)
    finally:
        logger.remove(sink)

    watch = by_target(summary)[WATCH_NAME]
    assert boards.searches[WATCH_TENANT] == MARKET_QUERIES[:2]
    queries = watch["queries"]
    assert [query["skipped"] for query in queries] == [False, False] + [True] * 8  # type: ignore[attr-defined]
    reason = "watchlist target budget of 10 minutes reached"
    assert all(query["error"] == f"Skipped: {reason}" for query in queries[2:])  # type: ignore[index]
    assert watch["budget_stop"] == reason
    # The budget is spent, so the reference found is not fetched either; it stays discovered.
    assert WATCH_TENANT not in boards.fetches
    assert watch["postings_skipped"] == 1
    assert watch["outcome"] == "succeeded"
    assert summary["searches_skipped"] == 8
    assert summary["targets_failed"] == 0
    assert summary["budget_skipped_targets"] == []
    logged = "\n".join(lines)
    assert "candidate_target_budget_stop" in logged
    assert WATCH_NAME not in logged
    assert WATCH_TENANT not in logged


def test_target_budget_cuts_remaining_fetches_and_keeps_fetched_postings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry = watch_registry(tmp_path, [], [workday_target(WATCH_NAME, WATCH_TENANT)], monkeypatch)
    clock = FakeClock()
    boards = TimedBoards(
        clock,
        {"Data": ["R-1", "R-2", "R-3"]},
        fetch_seconds={WATCH_TENANT: BUDGET.target_minutes * 60 / 2},
    )
    summary = budget_collect(tmp_path, registry, boards)

    watch = by_target(summary)[WATCH_NAME]
    assert len(boards.searches[WATCH_TENANT]) == 10
    assert boards.fetches[WATCH_TENANT] == ["R-1", "R-2"]
    assert watch["postings_extracted"] == 2
    assert watch["postings_skipped"] == 1
    assert watch["outcome"] == "succeeded"
    assert watch["budget_stop"] == "watchlist target budget of 10 minutes reached"
    assert summary["postings_skipped"] == 1
    assert summary["searches_skipped"] == 0


def test_run_deadline_inside_a_target_cuts_every_search_and_skips_the_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry = watch_registry(tmp_path, [], [workday_target(WATCH_NAME, WATCH_TENANT)], monkeypatch)
    clock = FakeClock()
    runner = CandidateCollectionRunner(
        registry, gold_storage=GoldStorage(tmp_path / "gold"), clock=clock
    )
    create = registry.create

    def slow_create(*args: object, **kwargs: object) -> object:
        # The deadline passes between the start check and the first search.
        clock.now += BUDGET.stop_after_minutes * 60
        return create(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(registry, "create", slow_create)
    boards = WorkdayBoards()
    result = runner.run(
        client=httpx.Client(transport=httpx.MockTransport(boards.handler)), run_id="deadline"
    )
    summary = result.summary()

    watch = by_target(summary)[WATCH_NAME]
    assert boards.searches == {}
    assert watch["outcome"] == "skipped: budget"
    assert all(query["skipped"] for query in watch["queries"])  # type: ignore[attr-defined]
    assert summary["targets_attempted"] == 0
    assert summary["targets_failed"] == 0
    assert summary["budget_skipped_targets"] == [WATCH_NAME]
    health = GoldStorage(tmp_path / "gold").load("collection/board_health")
    assert health[WATCH_NAME]["last_status"] is None


def throttling_registry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[ExtractorRegistry, dict[str, int]]:
    """Registry whose extractors report every search as throttled (a 429 retry then success)."""
    registry = watch_registry(
        tmp_path,
        [workday_target("example-public-workday", "examplepublic")],
        [workday_target(WATCH_NAME, WATCH_TENANT)],
        monkeypatch,
    )
    searches: dict[str, int] = {}
    create = registry.create

    def throttled(*args: object, **kwargs: object) -> object:
        extractor = create(*args, **kwargs)  # type: ignore[arg-type]
        search = extractor.search_jobs  # type: ignore[attr-defined]
        name = str(args[0])

        def search_jobs(query: str, location: str | None = None) -> list[str]:
            searches[name] = searches.get(name, 0) + 1
            found = search(query, location)
            # The mock's request was clean (streak 0); report it as throttled instead.
            extractor.throttled_streak = searches[name]  # type: ignore[attr-defined]
            return found  # type: ignore[no-any-return]

        extractor.search_jobs = search_jobs  # type: ignore[attr-defined]
        return extractor

    monkeypatch.setattr(registry, "create", throttled)
    return registry, searches


def test_throttled_streak_stops_a_watchlist_target_but_not_a_market_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry, searches = throttling_registry(tmp_path, monkeypatch)
    summary = budget_collect(tmp_path, registry, TimedBoards(FakeClock()))

    limit = BUDGET.throttled_request_limit
    targets = by_target(summary)
    assert searches["example-public-workday"] == 9
    assert targets["example-public-workday"]["budget_stop"] is None
    assert searches[WATCH_NAME] == limit
    watch = targets[WATCH_NAME]
    assert watch["budget_stop"] == f"{limit} throttled requests in a row"
    skipped = [query for query in watch["queries"] if query["skipped"]]  # type: ignore[attr-defined]
    assert len(skipped) == 10 - limit
    assert skipped[0]["error"] == "Skipped: 4 throttled requests in a row"
    assert watch["outcome"] == "succeeded"


class PagingBoards(TimedBoards):
    """Workday boards whose first market search pages 20 times (one posting per page).

    Every request (each page and each fetch) advances the fake clock by ``request_seconds``,
    like a slow board answering 429 then succeeding on each page.
    """

    PAGES = 20

    def __init__(self, clock: FakeClock, request_seconds: float) -> None:
        super().__init__(clock)
        self.request_seconds = request_seconds
        self.pages: dict[str, int] = {}

    def handler(self, request: httpx.Request) -> httpx.Response:
        tenant = request.url.host.split(".", 1)[0]
        self.clock.now += self.request_seconds
        if request.method == "POST":
            body = json.loads(request.content)
            if body["searchText"] == MARKET_QUERIES[0]:
                self.searches.setdefault(tenant, []).append(body["searchText"])
                self.pages[tenant] = self.pages.get(tenant, 0) + 1
                offset = body["offset"]
                posting = {"externalPath": f"/job/Remote/P-{offset}", "locationsText": "Remote"}
                return httpx.Response(200, json={"jobPostings": [posting], "total": self.PAGES})
        return super().handler(request)


def test_request_level_budget_stops_a_watchlist_search_between_pages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry = watch_registry(
        tmp_path, [], [workday_target(WATCH_NAME, WATCH_TENANT, page_size=1)], monkeypatch
    )
    # Five pages use up the target budget; the sixth is never requested.
    boards = PagingBoards(FakeClock(), BUDGET.target_minutes * 60 / 5)
    summary = budget_collect(tmp_path, registry, boards)

    assert boards.pages[WATCH_TENANT] == 5
    watch = by_target(summary)[WATCH_NAME]
    reason = "watchlist target budget of 10 minutes reached"
    queries = watch["queries"]
    assert queries[0]["skipped"] is True  # type: ignore[index]
    assert queries[0]["error"] == f"Skipped: {reason}"  # type: ignore[index]
    assert all(query["skipped"] for query in queries)  # type: ignore[attr-defined]
    assert watch["budget_stop"] == reason
    assert watch["outcome"] == "skipped: budget"
    assert watch["error"] is None
    assert summary["targets_failed"] == 0
    assert summary["search_failures"] == 0
    assert summary["budget_skipped_targets"] == [WATCH_NAME]


def test_request_level_budget_never_stops_a_market_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    public = workday_target("example-public-workday", "examplepublic", page_size=1)
    registry = watch_registry(tmp_path, [public], [], monkeypatch)
    boards = PagingBoards(FakeClock(), BUDGET.target_minutes * 60 / 5)
    summary = budget_collect(tmp_path, registry, boards)

    assert boards.pages["examplepublic"] == PagingBoards.PAGES
    market = by_target(summary)["example-public-workday"]
    assert market["budget_stop"] is None
    assert market["outcome"] == "succeeded"
    assert not any(query["skipped"] for query in market["queries"])  # type: ignore[attr-defined]
    assert market["references_discovered"] == PagingBoards.PAGES
    assert market["postings_skipped"] == 0


class RetryingFetchBoards(TimedBoards):
    """Workday boards whose detail fetches answer 429 and take the whole target budget."""

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            self.fetches.setdefault(request.url.host.split(".", 1)[0], []).append(
                request.url.path.rsplit("/", 1)[-1]
            )
            self.clock.now += BUDGET.target_minutes * 60
            return httpx.Response(429, headers={"Retry-After": "30"})
        return super().handler(request)


def test_fetch_cut_mid_retry_is_skipped_not_failed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry = watch_registry(tmp_path, [], [workday_target(WATCH_NAME, WATCH_TENANT)], monkeypatch)
    boards = RetryingFetchBoards(FakeClock(), {MARKET_QUERIES[0]: ["R-1", "R-2"]})
    summary = budget_collect(tmp_path, registry, boards)

    # The first fetch's 429 spends the budget; its retry wait and the second fetch never happen.
    assert boards.fetches[WATCH_TENANT] == ["R-1"]
    watch = by_target(summary)[WATCH_NAME]
    assert watch["posting_failures"] == 0
    assert watch["postings_skipped"] == 2
    assert watch["outcome"] == "succeeded"
    assert watch["budget_stop"] == "watchlist target budget of 10 minutes reached"
    assert summary["posting_failures"] == 0


def test_lifecycle_does_not_age_a_watchlist_target_whose_searches_were_cut(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pipeline import PostingLifecycleRunner
    from utils.config import LifecycleConfig

    registry = watch_registry(tmp_path, [], [workday_target(WATCH_NAME, WATCH_TENANT)], monkeypatch)
    silver = SilverStorage(tmp_path / "silver")
    gold = GoldStorage(tmp_path / "gold")
    lifecycle = PostingLifecycleRunner(
        silver_storage=silver,
        gold_storage=gold,
        lifecycle_config=LifecycleConfig(missing_runs_before_removed=1),
    )
    # Run 1: the whole target is searched and its one posting (found by the last query) kept.
    first = budget_collect(
        tmp_path, registry, TimedBoards(FakeClock(), {"Part Time": ["R-1"]}), run_id="run-1"
    )
    BronzeToSilverRunner(registry, silver_storage=silver).run(run_id="process-1")
    assert lifecycle.run(collection_summary=first).current_counts["active"] == 1

    # Run 2: the target budget cuts the searches before the one that finds the posting.
    clock = FakeClock()
    boards = TimedBoards(
        clock, {"Part Time": ["R-1"]}, search_seconds={WATCH_TENANT: BUDGET.target_minutes * 60}
    )
    second = budget_collect(tmp_path, registry, boards, run_id="run-2")
    assert by_target(second)[WATCH_NAME]["budget_stop"] is not None
    result = lifecycle.run(collection_summary=second)

    assert result.events == []
    assert result.current_counts["active"] == 1


class FailingWatchBoards(WorkdayBoards):
    """Workday boards where the watchlist tenant answers every search with a server error."""

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.url.host.split(".", 1)[0] == WATCH_TENANT:
            return httpx.Response(500, json={"error": "boom"})
        return super().handler(request)


def failure_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, public_fails: bool = False
) -> dict[str, object]:
    registry = watch_registry(
        tmp_path,
        [workday_target("example-public-a", "examplepublica")],
        [workday_target(WATCH_NAME, WATCH_TENANT)],
        monkeypatch,
    )
    boards = FailingWatchBoards({"Software Engineer": ["R-1"]})
    if public_fails:
        boards.handler = lambda request: httpx.Response(500)  # type: ignore[method-assign]
    runner = CandidateCollectionRunner(registry, gold_storage=GoldStorage(tmp_path / "gold"))
    with httpx.Client(transport=httpx.MockTransport(boards.handler)) as client:
        return runner.run(client=client, run_id="split-test").summary()


def test_watchlist_only_failures_stay_out_of_the_market_failure_rate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry = watch_registry(
        tmp_path,
        [workday_target("example-public-a", "examplepublica")],
        [workday_target(WATCH_NAME, WATCH_TENANT)],
        monkeypatch,
    )
    boards = FailingWatchBoards({"Software Engineer": ["R-1"]})
    runner = CandidateCollectionRunner(registry, gold_storage=GoldStorage(tmp_path / "gold"))
    result = runner.run(
        client=httpx.Client(transport=httpx.MockTransport(boards.handler)), run_id="split-test"
    )
    summary = result.summary()

    assert result.extraction_failure_rate == 0.0
    assert summary["extraction_failure_rate"] == 0.0
    market = summary["market_operations"]
    watch = summary["watchlist_operations"]
    assert market["extraction_failure_rate"] == 0.0  # type: ignore[index]
    assert market["targets_failed"] == 0  # type: ignore[index]
    assert market["targets_skipped_budget"] == 0  # type: ignore[index]
    assert watch["targets_failed"] == 1  # type: ignore[index]
    assert watch["extraction_failure_rate"] > 0  # type: ignore[index]
    # Top-level counts stay the totals over every target.
    assert summary["targets_attempted"] == 2
    assert summary["targets_failed"] == 1
    flags = {target["target"]: target["watchlist_only"] for target in summary["targets"]}  # type: ignore[index, union-attr]
    assert flags == {"example-public-a": False, WATCH_NAME: True}


def test_skip_downstream_exits_zero_when_only_a_watchlist_target_failed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from scripts import collect_candidates

    registry = watch_registry(
        tmp_path,
        [workday_target("example-public-a", "examplepublica")],
        [workday_target(WATCH_NAME, WATCH_TENANT)],
        monkeypatch,
    )
    boards = FailingWatchBoards({"Software Engineer": ["R-1"]})
    real = CandidateCollectionRunner(registry, gold_storage=GoldStorage(tmp_path / "gold"))

    class StubRunner:
        def run(self, **kwargs: object) -> object:
            return real.run(
                client=httpx.Client(transport=httpx.MockTransport(boards.handler)),
                run_id="exit-test",
            )

    monkeypatch.setattr(collect_candidates, "CandidateCollectionRunner", StubRunner)
    assert collect_candidates.main(["--skip-downstream"]) == 0
    assert '"watchlist_operations"' in capsys.readouterr().out


def test_market_failures_still_fail_the_market_rate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    summary = failure_run(tmp_path, monkeypatch, public_fails=True)

    assert summary["market_operations"]["targets_failed"] == 1  # type: ignore[index]
    assert summary["market_operations"]["extraction_failure_rate"] > 0  # type: ignore[index]
    assert (
        summary["extraction_failure_rate"]
        == summary["market_operations"]["extraction_failure_rate"]  # type: ignore[index]
    )


def test_budget_skipped_watchlist_targets_are_counted_in_the_watchlist_block(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry = watch_registry(
        tmp_path,
        [workday_target("example-public-workday", "examplepublic")],
        [workday_target(WATCH_NAME, WATCH_TENANT)],
        monkeypatch,
    )
    per_search = BUDGET.stop_after_minutes * 60 / len(MARKET_QUERIES)
    boards = TimedBoards(FakeClock(), search_seconds={"examplepublic": per_search})
    summary = budget_collect(tmp_path, registry, boards)

    watch = summary["watchlist_operations"]
    assert watch["targets_skipped_budget"] == 1  # type: ignore[index]
    assert watch["targets_attempted"] == 0  # type: ignore[index]
    assert summary["market_operations"]["targets_skipped_budget"] == 0  # type: ignore[index]
    assert by_target(summary)[WATCH_NAME]["watchlist_only"] is True


def test_quality_gate_crash_still_builds_the_feed_and_fails_the_run(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from scripts import collect_candidates

    class Done:
        failed = 0
        failures: list[object] = []

        def summary(self) -> dict[str, object]:
            return {}

    class StubCollection:
        outcomes: list[object] = []
        extraction_failure_rate = 0

        def summary(self) -> dict[str, object]:
            return {}

    class StubRunner:
        def run(self, **kwargs: object) -> object:
            return StubCollection()

    class StubStage:
        def run(self, **kwargs: object) -> Done:
            return Done()

        def pending_local_summary(self) -> None:
            return None

    class CrashingGateway:
        def run(self, **kwargs: object) -> object:
            raise RuntimeError("secret/path")

    class FeedResult:
        def summary(self) -> dict[str, object]:
            return {"failures": []}

    seen: dict[str, object] = {}

    def fake_feed(config: object, quality: object = "unset") -> FeedResult:
        seen["quality"] = quality
        return FeedResult()

    monkeypatch.setattr(collect_candidates, "CandidateCollectionRunner", StubRunner)
    monkeypatch.setattr(collect_candidates, "BronzeToSilverRunner", StubStage)
    monkeypatch.setattr(collect_candidates, "PostingLifecycleRunner", StubStage)
    monkeypatch.setattr(collect_candidates, "SilverToGoldRunner", lambda *a, **k: StubStage())
    monkeypatch.setattr(collect_candidates, "DataQualityGateway", CrashingGateway)
    monkeypatch.setattr(collect_candidates, "build_configured_feed", fake_feed)

    assert collect_candidates.main([]) == 1
    assert seen["quality"] is None
    out = capsys.readouterr().out
    assert '"quality gate: RuntimeError"' in out
    assert "secret/path" not in out


# Local targets: watchlist-only boards of local_collection.sources (design 2026-12-03).


class LocalMixBoards(WorkdayBoards):
    """Workday boards plus an empty Greenhouse board; records every host that was asked."""

    def __init__(self) -> None:
        super().__init__({"Software Engineer": ["R-1"]})
        self.hosts: set[str] = set()

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.hosts.add(request.url.host)
        if request.url.host == "boards-api.greenhouse.io":
            return httpx.Response(200, json={"jobs": []})
        return super().handler(request)


def github_run(
    tmp_path: Path, registry: ExtractorRegistry, boards: LocalMixBoards, **kwargs: object
) -> dict[str, object]:
    runner = CandidateCollectionRunner(registry, gold_storage=GoldStorage(tmp_path / "gold"))
    result = runner.run(
        client=httpx.Client(transport=httpx.MockTransport(boards.handler)),
        run_id="local-test",
        **kwargs,  # type: ignore[arg-type]
    )
    return result.summary()


def local_mix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[ExtractorRegistry, LocalMixBoards]:
    registry = watch_registry(
        tmp_path,
        [workday_target("example-public-workday", "examplepublic")],
        [
            workday_target(WATCH_NAME, WATCH_TENANT),
            {
                "name": "example-watch-greenhouse",
                "source": "greenhouse",
                "company_name": "Example Co",
                "board_token": "examplewatchgh",
            },
        ],
        monkeypatch,
        local_sources=["workday"],
    )
    return registry, LocalMixBoards()


def test_github_run_skips_local_targets_and_lists_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry, boards = local_mix(tmp_path, monkeypatch)
    assert registry.is_local(WATCH_NAME)
    assert not registry.is_local("example-watch-greenhouse")
    assert not registry.is_local("example-public-workday")
    summary = github_run(tmp_path, registry, boards)

    assert summary["local_targets"] == [registry.log_name(WATCH_NAME)]
    assert str(summary["local_targets"][0]).startswith("watchlist#")  # type: ignore[index]
    assert WATCH_NAME not in json.dumps(summary["local_targets"])
    assert sorted(by_target(summary)) == [
        "example-public-workday",
        "example-watch-greenhouse",
    ]
    assert "examplepublic.wd1.myworkdayjobs.com" in boards.hosts
    assert "boards-api.greenhouse.io" in boards.hosts
    assert f"{WATCH_TENANT}.wd1.myworkdayjobs.com" not in boards.hosts
    assert summary["targets_attempted"] == 2
    assert summary["targets_failed"] == 0
    assert summary["budget_skipped_targets"] == []
    health = GoldStorage(tmp_path / "gold").load("collection/board_health")
    assert registry.log_name(WATCH_NAME) not in json.dumps(health)
    assert WATCH_NAME not in health


def test_local_targets_named_with_target_are_left_out_not_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry, boards = local_mix(tmp_path, monkeypatch)
    summary = github_run(
        tmp_path,
        registry,
        boards,
        target_names=[WATCH_NAME, "example-public-workday"],
    )

    assert list(by_target(summary)) == ["example-public-workday"]
    assert summary["local_targets"] == [registry.log_name(WATCH_NAME)]
    assert f"{WATCH_TENANT}.wd1.myworkdayjobs.com" not in boards.hosts


def test_empty_local_sources_make_nothing_local(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry, boards = local_mix(tmp_path, monkeypatch)
    collection = registry.config.collection.model_copy(
        update={"local_collection": LocalCollectionConfig(sources=[])}
    )
    monkeypatch.setattr(registry.config, "_collection", collection)
    assert not registry.is_local(WATCH_NAME)
    summary = github_run(tmp_path, registry, boards)

    assert summary["local_targets"] == []
    assert len(by_target(summary)) == 3
    assert f"{WATCH_TENANT}.wd1.myworkdayjobs.com" in boards.hosts


def test_local_collection_config_defaults_and_rejects_unknown_keys() -> None:
    from utils.config import CollectionConfig, ConfigError, validate_collection_sources

    config = Config()
    assert config.collection.local_collection.sources == ["workday"]
    data = config.collection.model_dump()
    del data["local_collection"]
    assert CollectionConfig.model_validate(data).local_collection.sources == []
    with pytest.raises(ValueError):
        CollectionConfig.model_validate({**data, "local_collection": {"unknown": 1}})
    unknown = CollectionConfig.model_validate(
        {**data, "local_collection": {"sources": ["nowhere"]}}
    )
    with pytest.raises(ConfigError, match="local_collection"):
        validate_collection_sources(unknown, config.sources)


# Local mode (`--local`): only local targets, no clock limits, everything under collection/local.


def local_run(
    tmp_path: Path, registry: ExtractorRegistry, boards: TimedBoards, **kwargs: object
) -> tuple[dict[str, object], GoldStorage]:
    gold = GoldStorage(tmp_path / "gold")
    runner = CandidateCollectionRunner(registry, gold_storage=gold, clock=boards.clock)
    result = runner.run(
        client=httpx.Client(transport=httpx.MockTransport(boards.handler)),
        run_id="local-run",
        local=True,
        **kwargs,  # type: ignore[arg-type]
    )
    return result.summary(), gold


def timed_local_mix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, **timing: dict[str, float]
) -> tuple[ExtractorRegistry, TimedBoards]:
    registry, _ = local_mix(tmp_path, monkeypatch)
    boards = TimedBoards(FakeClock(), {"Software Engineer": ["R-1"]}, **timing)
    return registry, boards


def test_local_mode_collects_only_local_targets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry, boards = timed_local_mix(tmp_path, monkeypatch)
    summary, gold = local_run(tmp_path, registry, boards)

    assert list(by_target(summary)) == [WATCH_NAME]
    assert summary["mode"] == "local"
    assert summary["local_targets"] == []
    assert set(boards.searches) == {WATCH_TENANT}
    assert gold.exists("collection/local/latest")
    assert gold.exists("collection/local/runs/local-run")
    archived = gold.load("collection/local/runs/local-run")["targets"][0]
    assert "discovered_references" not in archived
    assert "discovered_references" in gold.load("collection/local/latest")["targets"][0]


def test_market_summary_has_market_mode(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    registry, boards = local_mix(tmp_path, monkeypatch)
    assert github_run(tmp_path, registry, boards)["mode"] == "market"


def test_local_mode_rejects_a_non_local_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry, boards = timed_local_mix(tmp_path, monkeypatch)
    for name in ("example-public-workday", "example-watch-greenhouse", "nonexistent"):
        with pytest.raises(ValueError, match="Not an enabled local candidate target: ") as caught:
            local_run(tmp_path, registry, boards, target_names=[name])
        if name == "nonexistent":
            assert str(caught.value).endswith(name)
        else:
            assert str(caught.value).endswith(registry.log_name(name))
    summary, _ = local_run(tmp_path, registry, boards, target_names=[WATCH_NAME])
    assert list(by_target(summary)) == [WATCH_NAME]


def test_local_mode_error_names_watchlist_targets_only_by_log_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry, boards = timed_local_mix(tmp_path, monkeypatch)
    assert registry.is_watchlist_only("example-watch-greenhouse")
    with pytest.raises(ValueError) as caught:
        local_run(tmp_path, registry, boards, target_names=["EXAMPLE-WATCH-GREENHOUSE"])
    message = str(caught.value)
    assert "watchlist#" in message
    assert "example-watch-greenhouse" not in message.casefold()


def test_local_mode_with_no_local_targets_writes_an_empty_summary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry = watch_registry(
        tmp_path,
        [workday_target("example-public-workday", "examplepublic")],
        [workday_target(WATCH_NAME, WATCH_TENANT)],
        monkeypatch,
    )
    boards = TimedBoards(FakeClock())
    summary, gold = local_run(tmp_path, registry, boards)

    assert summary["targets"] == []
    assert summary["mode"] == "local"
    assert gold.exists("collection/local/latest")
    assert boards.searches == {}


def test_local_mode_is_not_cut_by_the_clock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Each search takes longer than the whole 95 minute run budget and the 10 minute target
    # budget; each fetch too. The GitHub run would stop this target after one request.
    slow = BUDGET.stop_after_minutes * 60 + 1
    registry, boards = timed_local_mix(
        tmp_path,
        monkeypatch,
        search_seconds={WATCH_TENANT: slow},
        fetch_seconds={WATCH_TENANT: slow},
    )
    summary, _ = local_run(tmp_path, registry, boards)

    watch = by_target(summary)[WATCH_NAME]
    assert watch["budget_stop"] is None
    assert boards.searches[WATCH_TENANT] == [*MARKET_QUERIES, "Part Time"]
    assert boards.fetches[WATCH_TENANT] == ["R-1"]
    assert summary["budget_skipped_targets"] == []
    assert watch["outcome"] == "succeeded"


def test_local_mode_still_stops_on_throttled_streak(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry, searches = throttling_registry(tmp_path, monkeypatch)
    monkeypatch.setattr(
        registry.config,
        "_collection",
        registry.config.collection.model_copy(
            update={"local_collection": LocalCollectionConfig(sources=["workday"])}
        ),
    )
    summary, _ = local_run(tmp_path, registry, TimedBoards(FakeClock()))

    limit = BUDGET.throttled_request_limit
    assert searches == {WATCH_NAME: limit}
    assert by_target(summary)[WATCH_NAME]["budget_stop"] == f"{limit} throttled requests in a row"


def test_local_run_writes_only_under_collection_local(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry, boards = timed_local_mix(tmp_path, monkeypatch)
    gold = GoldStorage(tmp_path / "gold")
    gold.save("collection/latest", {"run_id": "market-run", "targets": []})
    latest = next((tmp_path / "gold").rglob("latest.json"))
    before = latest.read_bytes()
    summary, _ = local_run(tmp_path, registry, boards)

    assert summary["run_id"] == "local-run"
    assert latest.read_bytes() == before
    files = sorted(
        path.relative_to(tmp_path / "gold").as_posix()
        for path in (tmp_path / "gold").rglob("*")
        if path.is_file()
    )
    assert "collection/latest.json" in files
    others = [name for name in files if name != "collection/latest.json"]
    assert others
    assert all(name.startswith("collection/local/") for name in others)
    assert "collection/local/board_health.json" in others
    assert not gold.exists("collection/board_health")


def recording_registry(
    registry: ExtractorRegistry, monkeypatch: pytest.MonkeyPatch
) -> dict[str, float]:
    """Record each created extractor's request interval (seconds) by target name."""
    intervals: dict[str, float] = {}
    create = registry.create

    def recording(name: str, *args: object, **kwargs: object) -> object:
        extractor = create(name, *args, **kwargs)  # type: ignore[arg-type]
        intervals[name] = extractor._minimum_request_interval  # type: ignore[attr-defined]
        return extractor

    monkeypatch.setattr(registry, "create", recording)
    return intervals


def set_local_rate(registry: ExtractorRegistry, rate: int | None) -> None:
    collection = registry.config.collection
    registry.config._collection = collection.model_copy(  # type: ignore[attr-defined]
        update={
            "local_collection": LocalCollectionConfig(
                sources=["workday"], rate_limit_per_minute=rate
            )
        }
    )


def test_local_mode_extractors_use_the_local_request_rate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry, boards = timed_local_mix(tmp_path, monkeypatch)
    set_local_rate(registry, 10)
    intervals = recording_registry(registry, monkeypatch)
    summary, _ = local_run(tmp_path, registry, boards)

    assert intervals == {WATCH_NAME: 6.0}
    assert summary["request_rate_per_minute"] == 10


def test_local_mode_without_a_local_rate_keeps_the_source_rate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry, boards = timed_local_mix(tmp_path, monkeypatch)
    set_local_rate(registry, None)
    intervals = recording_registry(registry, monkeypatch)
    summary, _ = local_run(tmp_path, registry, boards)

    source_rate = registry.config.sources.sources["workday"].rate_limit_per_minute
    assert intervals == {WATCH_NAME: 60.0 / source_rate}
    assert "request_rate_per_minute" not in summary


def test_market_run_keeps_the_source_rate_and_has_no_request_rate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry, boards = local_mix(tmp_path, monkeypatch)
    set_local_rate(registry, 10)
    intervals = recording_registry(registry, monkeypatch)
    summary = github_run(tmp_path, registry, boards)

    workday = registry.config.sources.sources["workday"].rate_limit_per_minute
    assert intervals["example-public-workday"] == 60.0 / workday
    assert "request_rate_per_minute" not in summary


def test_local_request_rate_must_be_positive() -> None:
    assert Config().collection.local_collection.rate_limit_per_minute == 10
    assert LocalCollectionConfig().rate_limit_per_minute is None
    for bad in (0, -5):
        with pytest.raises(ValueError):
            LocalCollectionConfig(rate_limit_per_minute=bad)


def test_local_cli_summary_keeps_the_request_rate() -> None:
    from scripts.collect_candidates import redacted_local_summary

    shown = redacted_local_summary(
        {"mode": "local", "request_rate_per_minute": 10, "targets": []}, lambda name: name
    )
    assert shown["request_rate_per_minute"] == 10


# Local throttle cool-down: after a local target stops on the throttled streak, the laptop run
# waits before the next target (design 2026-12-03, "Throttle cool-down").

COOLDOWN_TARGETS = [f"example-watch-workday-{index}" for index in range(3)]


def cooldown_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    throttled: set[int],
    minutes: int = 10,
    local: bool = True,
    disabled: set[int] | None = None,
) -> tuple[CandidateCollectionResult, list[tuple[float, int]]]:
    """Run three watchlist-only Workday targets; the ``throttled`` attempts (0-based) throttle.

    Targets run in ``COOLDOWN_TARGETS`` order; the ``disabled`` ones (0-based positions) are
    disabled in the local board-health file before the run. Returns the result and each sleep
    as (seconds, targets started before it).
    """
    disabled = disabled or set()
    registry = watch_registry(
        tmp_path,
        [],
        [
            workday_target(name, f"examplewatch{index}")
            for index, name in enumerate(COOLDOWN_TARGETS)
        ],
        monkeypatch,
        local_sources=["workday"] if local else [],
    )
    local_collection = registry.config.collection.local_collection.model_copy(
        update={"throttle_cooldown_minutes": minutes}
    )
    monkeypatch.setattr(
        registry.config,
        "_collection",
        registry.config.collection.model_copy(update={"local_collection": local_collection}),
    )
    started: list[str] = []
    create = registry.create

    def creating(*args: object, **kwargs: object) -> object:
        extractor = create(*args, **kwargs)  # type: ignore[arg-type]
        started.append(str(args[0]))
        if len(started) - 1 in throttled:
            search = extractor.search_jobs  # type: ignore[attr-defined]
            count = [0]

            def search_jobs(query: str, location: str | None = None) -> list[str]:
                count[0] += 1
                found = search(query, location)
                extractor.throttled_streak = count[0]  # type: ignore[attr-defined]
                return found  # type: ignore[no-any-return]

            extractor.search_jobs = search_jobs  # type: ignore[attr-defined]
        return extractor

    monkeypatch.setattr(registry, "create", creating)
    gold = GoldStorage(tmp_path / "gold")
    if disabled:
        limit = registry.config.collection.board_status.dead_after_404_runs
        gold.save(
            LOCAL_BOARD_HEALTH_KEY,
            {
                COOLDOWN_TARGETS[position]: {
                    "added_on": None,
                    # Probed on the run's date, so the next probe is not due: the run skips them.
                    "first_attempt_on": "2026-11-29",
                    "last_attempt_on": BUDGET_RUN.date().isoformat(),
                    "consecutive_failed_or_empty": limit,
                    "consecutive_404s": limit,
                    "last_status": "not_found",
                }
                for position in disabled
            },
        )
    sleeps: list[tuple[float, int]] = []
    boards = TimedBoards(FakeClock(), {"Software Engineer": ["R-1"]})
    runner = CandidateCollectionRunner(
        registry,
        gold_storage=gold,
        clock=boards.clock,
        sleep=lambda seconds: sleeps.append((seconds, len(started))),
        now=lambda: BUDGET_RUN,
    )
    # Fix the run order (it otherwise rotates by date) so positions name the same targets.
    monkeypatch.setattr(runner, "_ordered_targets", lambda targets, run_date: list(targets))
    result = runner.run(
        client=httpx.Client(transport=httpx.MockTransport(boards.handler)),
        run_id="cooldown-test",
        local=local,
    )
    enabled = [name for index, name in enumerate(COOLDOWN_TARGETS) if index not in disabled]
    assert started == enabled
    return result, sleeps


def test_local_throttle_stop_waits_before_the_next_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    found: list[tuple[CandidateCollectionResult, list[tuple[float, int]]]] = []
    logged = _captured_warnings(
        lambda: found.append(cooldown_run(tmp_path, monkeypatch, throttled={0}))
    )
    result, sleeps = found[0]

    assert sleeps == [(600.0, 1)]
    records = [json.loads(line)["record"] for line in logged.splitlines() if line.strip()]
    waits = [
        record for record in records if record["extra"].get("event") == "local_throttle_cooldown"
    ]
    assert len(waits) == 1
    assert waits[0]["level"]["name"] == "WARNING"
    assert str(waits[0]["extra"]["target"]).startswith("watchlist#")
    assert waits[0]["extra"]["minutes"] == 10
    assert "waiting 10 minutes" in waits[0]["message"]
    assert all(name not in logged for name in COOLDOWN_TARGETS)
    first = result.outcomes[0]
    assert first.budget_stop == f"{BUDGET.throttled_request_limit} throttled requests in a row"
    assert all(outcome.budget_stop is None for outcome in result.outcomes[1:])
    summary = result.summary()
    assert summary["throttle_cooldowns"] == 1
    # Whole minutes: the summary and the log show 10, not 10.0.
    assert summary["throttle_cooldown_minutes"] == 10
    assert type(summary["throttle_cooldown_minutes"]) is int


def test_local_throttle_stop_does_not_wait_when_every_later_target_is_disabled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result, sleeps = cooldown_run(tmp_path, monkeypatch, throttled={0}, disabled={1, 2})

    assert result.outcomes[0].budget_stop is not None
    assert sleeps == []
    assert result.throttle_cooldowns == 0
    assert result.summary()["throttle_cooldowns"] == 0


def test_local_throttle_stop_waits_when_a_later_target_is_still_enabled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result, sleeps = cooldown_run(tmp_path, monkeypatch, throttled={0}, disabled={1})

    assert result.outcomes[0].budget_stop is not None
    assert sleeps == [(600.0, 1)]
    assert result.throttle_cooldowns == 1
    assert result.summary()["throttle_cooldowns"] == 1


def test_local_throttle_stop_of_the_last_target_does_not_wait(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result, sleeps = cooldown_run(tmp_path, monkeypatch, throttled={2})

    assert result.outcomes[2].budget_stop is not None
    assert sleeps == []
    assert result.summary()["throttle_cooldowns"] == 0


def test_local_throttle_cooldown_of_zero_never_waits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result, sleeps = cooldown_run(tmp_path, monkeypatch, throttled={0, 1}, minutes=0)

    assert [outcome.budget_stop is not None for outcome in result.outcomes] == [True, True, False]
    assert sleeps == []
    assert result.summary()["throttle_cooldowns"] == 0


def test_market_run_never_waits_after_a_throttled_watchlist_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result, sleeps = cooldown_run(tmp_path, monkeypatch, throttled={0}, local=False)

    assert result.mode == "market"
    assert result.outcomes[0].budget_stop is not None
    assert sleeps == []
    assert result.throttle_cooldown_minutes is None
    assert result.throttle_cooldowns == 0
    assert "throttle_cooldown_minutes" not in result.summary()


def test_local_targets_that_finish_normally_never_wait(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result, sleeps = cooldown_run(tmp_path, monkeypatch, throttled=set())

    assert all(outcome.succeeded for outcome in result.outcomes)
    assert all(outcome.budget_stop is None for outcome in result.outcomes)
    assert sleeps == []
    assert result.summary()["throttle_cooldowns"] == 0


def test_local_throttle_cooldown_config_loads_and_rejects_negative() -> None:
    assert Config().collection.local_collection.throttle_cooldown_minutes == 10
    assert LocalCollectionConfig().throttle_cooldown_minutes == 0
    with pytest.raises(ValueError):
        LocalCollectionConfig(throttle_cooldown_minutes=-1)


def test_local_cli_summary_keeps_the_throttle_cooldowns() -> None:
    from scripts.collect_candidates import redacted_local_summary

    shown = redacted_local_summary(
        {"mode": "local", "throttle_cooldowns": 2, "throttle_cooldown_minutes": 10, "targets": []},
        lambda name: name,
    )
    assert shown["throttle_cooldowns"] == 2
    assert shown["throttle_cooldown_minutes"] == 10


def test_local_cli_summary_keeps_board_states_as_log_names() -> None:
    from scripts.collect_candidates import redacted_local_summary
    from utils.config import watchlist_label

    label = watchlist_label("example-watch-workday-0")
    revived_label = watchlist_label("example-watch-workday-1")
    states = {
        "counts": {"ok": 1, "stale": 1, "suspicious": 0, "dead_candidate": 0, "dead": 0},
        "targets": {
            "ok": ["example-watch-workday-1"],
            "stale": ["example-watch-workday-0"],
            "dead": [],
        },
        "revived": ["example-watch-workday-1"],
    }
    shown = redacted_local_summary(
        {
            "mode": "local",
            "board_states": states,
            "probed_targets": ["example-watch-workday-1"],
            "disabled_targets": ["example-watch-workday-2"],
            "targets": [],
        },
        lambda name: watchlist_label(name) if name.startswith("example-watch") else name,
    )
    assert shown["board_states"] == {
        "counts": states["counts"],
        "targets": {"ok": [revived_label], "stale": [label], "dead": []},
        "revived": [revived_label],
    }
    assert shown["probed_targets"] == [revived_label]
    assert shown["disabled_targets"] == [watchlist_label("example-watch-workday-2")]
    assert "example-watch-workday" not in json.dumps(shown)


def test_local_cli_parses_flag_and_skips_downstream(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from scripts import collect_candidates

    assert collect_candidates.build_parser().parse_args(["--local"]).local is True
    assert collect_candidates.build_parser().parse_args([]).local is False
    seen: dict[str, object] = {}

    class StubRegistry:
        @staticmethod
        def log_name(name: str) -> str:
            return name

    class StubRunner:
        registry = StubRegistry()

        def run(self, **kwargs: object) -> object:
            seen.update(kwargs)

            class Result:
                targets_failed = 0
                extraction_failure_rate = 0.0

                def summary(self) -> dict[str, object]:
                    return {"mode": "local"}

            return Result()

    class Forbidden:
        def __init__(self, *args: object, **kwargs: object) -> None:
            raise AssertionError("downstream runner called in local mode")

    monkeypatch.setattr(collect_candidates, "CandidateCollectionRunner", StubRunner)
    for name in (
        "BronzeToSilverRunner",
        "PostingLifecycleRunner",
        "SilverToGoldRunner",
        "DataQualityGateway",
    ):
        monkeypatch.setattr(collect_candidates, name, Forbidden)
    monkeypatch.setattr(collect_candidates, "build_configured_feed", Forbidden)

    assert collect_candidates.main(["--local"]) == 0
    assert seen["local"] is True
    assert '"mode": "local"' in capsys.readouterr().out

    StubRunner.run = lambda self, **kw: type(  # type: ignore[method-assign, assignment]
        "R", (), {"targets_failed": 1, "summary": lambda s: {}, "extraction_failure_rate": 0.0}
    )()
    assert collect_candidates.main(["--local"]) == 1


class _LocalFlowHarness:
    """Stub every downstream stage except a real lifecycle runner over tmp storage."""

    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        from datetime import UTC, datetime

        from pipeline import PostingLifecycleRunner
        from scripts import collect_candidates
        from tests.support.lifecycle import numbered_posting
        from utils.config import LifecycleConfig

        self.main = collect_candidates.main
        self.at = datetime(2026, 8, 1, tzinfo=UTC)
        silver = SilverStorage(tmp_path / "silver")
        for number in (1, 2):
            item = numbered_posting(self.at, number)
            silver.save(f"{item.source.name}/{item.metadata.job_id}", item)
        self.lifecycle = PostingLifecycleRunner(
            silver_storage=silver,
            gold_storage=GoldStorage(tmp_path / "gold"),
            lifecycle_config=LifecycleConfig(missing_runs_before_removed=3),
        )
        self.processed: list[list[str]] = []
        self.github_runs = 0
        harness = self

        class Done:
            failed = 0

            def summary(self) -> dict[str, object]:
                return {}

        class StubCollection:
            outcomes: list[object] = []
            extraction_failure_rate = 0

            def __init__(self, run_id: str) -> None:
                self.run_id = run_id

            def summary(self) -> dict[str, object]:
                return {
                    "mode": "market",
                    "run_id": self.run_id,
                    "profile_name": "fixture-profile",
                    "finished_at": harness.at.isoformat(),
                    "targets": [],
                }

        class StubRunner:
            def run(self, **kwargs: object) -> StubCollection:
                harness.github_runs += 1
                return StubCollection(f"github-{harness.github_runs}")

        class StubRegistry:
            configured_names = ["example-public-a", "Example-Local-Workday"]

        class StubProcessing:
            registry = StubRegistry()

            def run(self, *, target_names: list[str]) -> Done:
                harness.processed.append(list(target_names))
                return Done()

        class StubStage:
            def run(self, **kwargs: object) -> Done:
                return Done()

        class Passing:
            passed = True

            def summary(self) -> dict[str, object]:
                return {}

        class StubGateway:
            def run(self, **kwargs: object) -> Passing:
                return Passing()

        class FeedResult:
            def summary(self) -> dict[str, object]:
                return {}

        monkeypatch.setattr(collect_candidates, "CandidateCollectionRunner", StubRunner)
        monkeypatch.setattr(collect_candidates, "BronzeToSilverRunner", StubProcessing)
        monkeypatch.setattr(collect_candidates, "PostingLifecycleRunner", lambda: self.lifecycle)
        monkeypatch.setattr(collect_candidates, "SilverToGoldRunner", lambda *a, **k: StubStage())
        monkeypatch.setattr(collect_candidates, "DataQualityGateway", StubGateway)
        self.feeds = 0

        def fake_feed(config: object, quality: object) -> FeedResult:
            harness.feeds += 1
            return FeedResult()

        monkeypatch.setattr(collect_candidates, "build_configured_feed", fake_feed)

    def leave_local_summary(
        self, run_id: str, observed: list[int], *, extra_targets: list[str] | None = None
    ) -> None:
        from tests.support.lifecycle import local_summary

        summary = local_summary(run_id, self.at, observed)
        targets = summary["targets"]
        assert isinstance(targets, list)
        for name in extra_targets or []:
            targets.append({**targets[0], "target": name})
        self.lifecycle.gold_storage.save("collection/local/latest", summary)

    def entries(self) -> dict[str, tuple[str, int]]:
        state = self.lifecycle.gold_storage.load("lifecycle/state")
        return {
            entry["source_reference"]: (entry["status"], entry["consecutive_missing_runs"])
            for entry in state["entries"].values()
        }


def test_normal_run_applies_a_pending_local_summary_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    harness = _LocalFlowHarness(tmp_path, monkeypatch)
    harness.leave_local_summary("local-1", [1, 2])

    assert harness.main([]) == 0
    first = json.loads(capsys.readouterr().out)
    assert harness.processed[-1] == ["example-local-workday"]
    assert first["local_lifecycle"]["collection_run_id"] == "local-1"
    assert first["lifecycle"]["collection_run_id"] == "github-1"
    applied = harness.lifecycle.gold_storage.load("lifecycle/state")
    assert applied["last_collection_run_id"] == "github-1"
    assert applied["last_local_collection_run_id"] == "local-1"
    assert harness.entries() == {"external-1": ("active", 0), "external-2": ("active", 0)}

    assert harness.main([]) == 0
    second = json.loads(capsys.readouterr().out)
    assert second["local_lifecycle"] is None
    assert harness.processed[-1] == []
    after = harness.lifecycle.gold_storage.load("lifecycle/state")
    assert after["entries"] == applied["entries"]
    assert after["last_collection_run_id"] == "github-2"


def test_a_local_miss_ages_the_posting_exactly_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    harness = _LocalFlowHarness(tmp_path, monkeypatch)
    harness.leave_local_summary("local-1", [1, 2])
    assert harness.main([]) == 0
    harness.leave_local_summary("local-2", [1])

    assert harness.main([]) == 0
    assert harness.main([]) == 0
    capsys.readouterr()

    assert harness.entries() == {"external-1": ("active", 0), "external-2": ("missing", 1)}


def test_a_local_lifecycle_crash_fails_the_run_but_still_builds_the_feed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from scripts import collect_candidates

    harness = _LocalFlowHarness(tmp_path, monkeypatch)
    harness.leave_local_summary("local-1", [1, 2])
    real_run = harness.lifecycle.run

    def crash_local(**kwargs: object) -> object:
        if kwargs.get("local"):
            raise RuntimeError("secret/path")
        return real_run(**kwargs)  # type: ignore[arg-type]

    built: list[object] = []

    class FeedResult:
        def summary(self) -> dict[str, object]:
            return {}

    def fake_feed(config: object, quality: object) -> FeedResult:
        built.append(quality)
        return FeedResult()

    monkeypatch.setattr(harness.lifecycle, "run", crash_local)
    monkeypatch.setattr(collect_candidates, "build_configured_feed", fake_feed)

    assert harness.main([]) == 1
    out = capsys.readouterr().out
    assert json.loads(out)["local_lifecycle"] == {"failures": ["local lifecycle: RuntimeError"]}
    assert "secret/path" not in out
    assert built


def test_local_summary_naming_an_unconfigured_target_is_applied_without_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from utils.config import watchlist_label

    unknown = "example-removed-watch-board"
    harness = _LocalFlowHarness(tmp_path, monkeypatch)
    harness.leave_local_summary("local-1", [1, 2], extra_targets=[unknown])

    assert harness.main([]) == 0
    captured = capsys.readouterr()
    output = json.loads(captured.out)

    assert harness.processed[-1] == ["example-local-workday"]
    assert harness.feeds == 1
    assert output["local_lifecycle"]["collection_run_id"] == "local-1"
    assert output["local_lifecycle"]["unconfigured_targets"] == [watchlist_label(unknown)]
    state = harness.lifecycle.gold_storage.load("lifecycle/state")
    assert state["last_local_collection_run_id"] == "local-1"
    assert {entry["target_name"] for entry in state["entries"].values()} == {
        "example-local-workday"
    }
    assert unknown not in captured.out + captured.err


def test_local_target_names_skips_malformed_items_and_duplicates() -> None:
    from scripts.collect_candidates import local_target_names

    assert local_target_names(None) == []
    assert local_target_names({"targets": "not-a-list"}) == []
    assert local_target_names(
        {
            "targets": [
                "not-a-dict",
                {"target": ""},
                {"target": 7},
                {"target": "example-b"},
                {"target": "example-a"},
                {"target": "example-b"},
            ]
        }
    ) == ["example-b", "example-a"]


def test_configured_local_summary_keeps_configured_targets_case_insensitively() -> None:
    from scripts.collect_candidates import configured_local_summary
    from utils.config import watchlist_label

    summary = {"run_id": "local-1", "targets": [{"target": "example-a"}, {"target": "gone"}, 3]}

    kept, dropped = configured_local_summary(summary, ["Example-A"])

    assert kept == {"run_id": "local-1", "targets": [{"target": "example-a"}]}
    assert dropped == [watchlist_label("gone")]
    assert configured_local_summary({"run_id": "x"}, ["a"]) == ({"run_id": "x", "targets": []}, [])


def test_local_cli_prints_labels_not_watchlist_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from scripts import collect_candidates

    registry, boards = timed_local_mix(tmp_path, monkeypatch)
    gold = GoldStorage(tmp_path / "gold")

    class RealRunner(CandidateCollectionRunner):
        def __init__(self) -> None:
            super().__init__(registry, gold_storage=gold, clock=boards.clock)

        def run(self, **kwargs: object) -> object:  # type: ignore[override]
            client = httpx.Client(transport=httpx.MockTransport(boards.handler))
            return super().run(client=client, run_id="local-cli", **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(collect_candidates, "CandidateCollectionRunner", RealRunner)
    assert collect_candidates.main(["--local"]) == 0
    out = capsys.readouterr().out

    assert WATCH_NAME not in out
    assert WATCH_TENANT not in out
    printed = json.loads(out)["collection"]
    assert printed["mode"] == "local"
    assert printed["run_id"] == "local-cli"
    assert printed["targets"][0]["target"] == registry.log_name(WATCH_NAME)
    assert printed["targets"][0]["target"].startswith("watchlist#")
    assert printed["targets"][0]["succeeded"] is True
    for forbidden in ("observations", "discovered_references", "queries"):
        assert forbidden not in printed["targets"][0]
    # The saved file keeps everything lifecycle needs.
    saved = gold.load("collection/local/latest")["targets"][0]
    assert saved["target"] == WATCH_NAME
    assert saved["observations"]


def test_saved_local_summary_flows_through_lifecycle_and_feed_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from analytics import build_configured_feed
    from pipeline import PostingLifecycleRunner
    from utils.config import LifecycleConfig

    registry, boards = timed_local_mix(tmp_path, monkeypatch)
    summary, gold = local_run(tmp_path, registry, boards)
    # The watched posting's Silver record, as processing would have built it.
    from datetime import UTC, datetime

    from tests.support.lifecycle import numbered_posting

    observation = gold.load("collection/local/latest")["targets"][0]["observations"][0]
    silver = SilverStorage(tmp_path / "silver")
    item = numbered_posting(datetime(2026, 12, 1, tzinfo=UTC), 1)
    item.metadata.job_id = observation["job_id"]
    item.source.external_id = observation["external_id"]
    silver.save(f"{item.source.name}/{item.metadata.job_id}", item)
    lifecycle = PostingLifecycleRunner(
        silver_storage=silver,
        gold_storage=gold,
        lifecycle_config=LifecycleConfig(missing_runs_before_removed=3),
    )

    pending = lifecycle.pending_local_summary()
    assert pending is not None
    assert pending["run_id"] == summary["run_id"]
    result = lifecycle.run(collection_summary=pending, local=True)
    assert not result.failures, result.failures
    assert gold.load("lifecycle/state")["last_local_collection_run_id"] == "local-run"
    assert lifecycle.pending_local_summary() is None

    config = Config()
    config.settings.paths.gold_dir = str(tmp_path / "gold")
    config.settings.paths.silver_dir = str(tmp_path / "silver")
    build_configured_feed(config)
    feed_dir = tmp_path / "gold" / config.feed.output_dir
    manifest = json.loads((feed_dir / "manifest.json").read_text(encoding="utf-8"))
    entry = next(item for item in manifest["targets"] if item["name"] == WATCH_NAME)
    assert entry["last_run_outcome"] == "succeeded"
    assert entry["last_successful_run"] == summary["finished_at"]


def _captured_warnings(call: object) -> str:
    from loguru import logger

    lines: list[str] = []
    sink = logger.add(lines.append, serialize=True, level="DEBUG")
    try:
        call()  # type: ignore[operator]
    finally:
        logger.remove(sink)
    return "\n".join(lines)


@pytest.mark.parametrize("bad", [[1, 2], {"mode": "github", "run_id": "x"}])
def test_an_unusable_local_summary_is_skipped_with_a_warning(tmp_path: Path, bad: object) -> None:
    from analytics import build_configured_feed
    from pipeline import PostingLifecycleRunner

    gold = GoldStorage(tmp_path / "gold")
    gold.save("collection/local/latest", bad)  # type: ignore[arg-type]
    lifecycle = PostingLifecycleRunner(
        silver_storage=SilverStorage(tmp_path / "silver"), gold_storage=gold
    )
    config = Config()
    config.settings.paths.gold_dir = str(tmp_path / "gold")
    config.settings.paths.silver_dir = str(tmp_path / "silver")

    found: list[object] = []
    logged = _captured_warnings(lambda: found.append(lifecycle.pending_local_summary()))
    assert found == [None]
    assert "local_summary_ignored" in logged
    assert "collection/local/latest" in logged
    assert str(tmp_path) not in logged

    logged = _captured_warnings(lambda: build_configured_feed(config))
    assert "local_summary_ignored" in logged
    assert "WARNING" in logged
    assert str(tmp_path) not in logged


# Local run cap (`local_collection.stop_after_minutes`): no local target starts after the cap
# and a running one stops; the targets it cut run first in the next local run (design
# 2026-12-03, "Run-time cap").

CAP_TARGETS = [f"example-watch-workday-{index}" for index in range(3)]


def cap_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    cap_minutes: float | None,
    search_seconds: float = 60.0,
    cooldown_minutes: int = 0,
    throttled: set[int] | None = None,
    local: bool = True,
    run_id: str = "cap-test",
    only: list[str] | None = None,
) -> tuple[CandidateCollectionResult, list[str], list[float]]:
    """Run three Workday watchlist targets whose every search takes ``search_seconds``.

    The run order is fixed to ``CAP_TARGETS`` before the deferred-first step, and the gold
    folder is shared between calls, so a second call sees the first one's local summary.
    Returns the result, the targets started in order, and each sleep in seconds.
    """
    throttled = throttled or set()
    registry = watch_registry(
        tmp_path,
        [],
        [workday_target(name, f"examplecap{index}") for index, name in enumerate(CAP_TARGETS)],
        monkeypatch,
        local_sources=["workday"] if local else [],
    )
    local_collection = registry.config.collection.local_collection.model_copy(
        update={"stop_after_minutes": cap_minutes, "throttle_cooldown_minutes": cooldown_minutes}
    )
    monkeypatch.setattr(
        registry.config,
        "_collection",
        registry.config.collection.model_copy(update={"local_collection": local_collection}),
    )
    started: list[str] = []
    create = registry.create

    def creating(*args: object, **kwargs: object) -> object:
        extractor = create(*args, **kwargs)  # type: ignore[arg-type]
        started.append(str(args[0]))
        if CAP_TARGETS.index(str(args[0])) in throttled:
            search = extractor.search_jobs  # type: ignore[attr-defined]
            count = [0]

            def search_jobs(query: str, location: str | None = None) -> list[str]:
                count[0] += 1
                found = search(query, location)
                extractor.throttled_streak = count[0]  # type: ignore[attr-defined]
                return found  # type: ignore[no-any-return]

            extractor.search_jobs = search_jobs  # type: ignore[attr-defined]
        return extractor

    monkeypatch.setattr(registry, "create", creating)
    sleeps: list[float] = []
    boards = TimedBoards(
        FakeClock(),
        {"Software Engineer": ["R-1"]},
        search_seconds={f"examplecap{index}": search_seconds for index in range(3)},
    )

    def sleeping(seconds: float) -> None:
        sleeps.append(seconds)
        boards.clock.now += seconds

    runner = CandidateCollectionRunner(
        registry,
        gold_storage=GoldStorage(tmp_path / "gold"),
        clock=boards.clock,
        sleep=sleeping,
        now=lambda: BUDGET_RUN,
    )
    monkeypatch.setattr(
        runner,
        "_ordered_targets",
        lambda targets, run_date: [name for name in CAP_TARGETS if name in targets],
    )
    result = runner.run(
        client=httpx.Client(transport=httpx.MockTransport(boards.handler)),
        run_id=run_id,
        local=local,
        target_names=only,
    )
    return result, started, sleeps


SEARCHES_PER_TARGET = len(MARKET_QUERIES) + len(WATCH_QUERIES)


def test_local_cap_stops_the_running_target_and_skips_the_rest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Each search takes a minute; the cap falls inside the first target's searches.
    result, started, _ = cap_run(tmp_path, monkeypatch, cap_minutes=3)

    reason = "local run budget of 3 minutes reached"
    assert started == [CAP_TARGETS[0]]
    first, second, third = result.outcomes
    assert first.budget_stop == reason
    assert not first.budget_skipped
    assert sum(not query.skipped for query in first.queries) == 3
    for outcome in (second, third):
        assert outcome.budget_skipped
        assert outcome.budget_stop == reason
        assert outcome.outcome == "skipped: budget"
    summary = result.summary()
    assert summary["local_run_budget_minutes"] == 3
    assert summary["deferred_targets"] == CAP_TARGETS
    assert summary["budget_skipped_targets"] == CAP_TARGETS[1:]
    # Cut targets are not failures.
    assert summary["targets_failed"] == 0


# The first target's searches end half a minute before the cap; the second starts, is cut
# after one search, and the third never starts.
HALF_MINUTE_AFTER_ONE_TARGET = SEARCHES_PER_TARGET + 0.5


def test_local_cap_lets_a_finished_target_stand_and_cuts_the_next(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result, started, _ = cap_run(tmp_path, monkeypatch, cap_minutes=HALF_MINUTE_AFTER_ONE_TARGET)

    assert started == CAP_TARGETS[:2]
    first, second, third = result.outcomes
    assert first.outcome == "succeeded"
    assert first.budget_stop is None
    assert sum(not query.skipped for query in second.queries) == 1
    assert not second.budget_skipped
    assert third.budget_skipped
    assert result.summary()["deferred_targets"] == CAP_TARGETS[1:]


def test_local_run_under_the_cap_defers_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result, started, _ = cap_run(tmp_path, monkeypatch, cap_minutes=300)

    assert started == CAP_TARGETS
    assert all(outcome.outcome == "succeeded" for outcome in result.outcomes)
    summary = result.summary()
    assert summary["deferred_targets"] == []
    assert summary["local_run_budget_minutes"] == 300


def test_local_run_without_a_cap_is_never_cut(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result, started, _ = cap_run(tmp_path, monkeypatch, cap_minutes=None, search_seconds=3600)

    assert started == CAP_TARGETS
    assert all(outcome.budget_stop is None for outcome in result.outcomes)
    summary = result.summary()
    assert summary["local_run_budget_minutes"] is None
    assert summary["deferred_targets"] == []


def test_targets_the_cap_cut_run_first_next_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cap_run(tmp_path, monkeypatch, cap_minutes=HALF_MINUTE_AFTER_ONE_TARGET, run_id="day-1")
    result, started, _ = cap_run(tmp_path, monkeypatch, cap_minutes=300, run_id="day-2")

    assert started == [CAP_TARGETS[1], CAP_TARGETS[2], CAP_TARGETS[0]]
    assert result.summary()["deferred_targets"] == []


def test_deferred_names_no_longer_selected_are_ignored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    GoldStorage(tmp_path / "gold").save(
        "collection/local/latest",
        {"mode": "local", "deferred_targets": ["example-removed", CAP_TARGETS[2], CAP_TARGETS[2]]},
    )
    _, started, _ = cap_run(tmp_path, monkeypatch, cap_minutes=300)

    assert started == [CAP_TARGETS[2], CAP_TARGETS[0], CAP_TARGETS[1]]


def test_a_subset_run_keeps_earlier_deferred_targets_it_did_not_select(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    GoldStorage(tmp_path / "gold").save(
        "collection/local/latest",
        {"mode": "local", "deferred_targets": [CAP_TARGETS[2], CAP_TARGETS[1]]},
    )
    result, _, _ = cap_run(tmp_path, monkeypatch, cap_minutes=300, only=[CAP_TARGETS[1]])

    assert [outcome.target_name for outcome in result.outcomes] == [CAP_TARGETS[1]]
    assert result.summary()["deferred_targets"] == [CAP_TARGETS[2]]


@pytest.mark.parametrize(
    "previous", [None, [1, 2], {"mode": "local"}, {"mode": "local", "deferred_targets": "x"}]
)
def test_missing_or_older_local_summary_keeps_the_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, previous: object
) -> None:
    if previous is not None:
        GoldStorage(tmp_path / "gold").save("collection/local/latest", previous)
    _, started, _ = cap_run(tmp_path, monkeypatch, cap_minutes=300)

    assert started == CAP_TARGETS


def test_cooldown_is_skipped_when_the_cap_would_pass_during_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The first target throttles after 4 one-minute searches. With a 14-minute cap, 10 minutes
    # are left: no wait (no target could start after it), and the next target starts at once.
    limit = BUDGET.throttled_request_limit
    result, started, sleeps = cap_run(
        tmp_path, monkeypatch, cap_minutes=limit + 10, cooldown_minutes=10, throttled={0}
    )

    assert sleeps == []
    assert started == CAP_TARGETS[:2]
    assert result.summary()["throttle_cooldowns"] == 0


def test_cooldown_waits_when_the_cap_leaves_room_after_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    limit = BUDGET.throttled_request_limit
    result, started, sleeps = cap_run(
        tmp_path, monkeypatch, cap_minutes=limit + 10.5, cooldown_minutes=10, throttled={0}
    )

    assert sleeps == [600.0]
    assert started == CAP_TARGETS[:2]
    assert result.summary()["throttle_cooldowns"] == 1


def test_a_throttle_streak_reached_at_the_cap_counts_as_the_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The streak and the cap are both reached before the fifth search: the cap wins, so the
    # target is deferred to the next run and no cool-down is waited.
    limit = BUDGET.throttled_request_limit
    result, _, sleeps = cap_run(
        tmp_path, monkeypatch, cap_minutes=limit, cooldown_minutes=10, throttled={0}
    )

    assert sleeps == []
    assert result.outcomes[0].budget_stop == f"local run budget of {limit} minutes reached"
    summary = result.summary()
    assert summary["throttle_cooldowns"] == 0
    assert summary["deferred_targets"] == CAP_TARGETS


def test_market_run_ignores_the_local_cap_and_has_no_local_keys(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Not local: the watchlist budget (95 minutes) governs, not the 1-minute local cap.
    result, started, _ = cap_run(
        tmp_path, monkeypatch, cap_minutes=1, search_seconds=10, local=False
    )

    assert started == CAP_TARGETS
    summary = result.summary()
    assert "local_run_budget_minutes" not in summary
    assert "deferred_targets" not in summary
    assert all(outcome.budget_stop is None for outcome in result.outcomes)


def test_local_cap_config_loads_and_rejects_non_positive() -> None:
    assert LocalCollectionConfig().stop_after_minutes is None
    assert Config().collection.local_collection.stop_after_minutes == 300
    for bad in (0, -5):
        with pytest.raises(ValueError):
            LocalCollectionConfig(stop_after_minutes=bad)


def test_local_cli_prints_deferred_targets_as_labels() -> None:
    from scripts.collect_candidates import redacted_local_summary

    printed = redacted_local_summary(
        {"mode": "local", "deferred_targets": [CAP_TARGETS[0]], "local_run_budget_minutes": 300},
        lambda name: "watchlist#" + str(len(name)),
    )

    assert printed["deferred_targets"] == ["watchlist#" + str(len(CAP_TARGETS[0]))]
    assert printed["local_run_budget_minutes"] == 300
