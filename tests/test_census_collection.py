"""Tests for census collection (whole-board listing) versus queried collection."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from extractors import ExtractorRegistry
from pipeline import BronzeToSilverRunner, CandidateCollectionRunner
from storage import BronzeStorage, GoldStorage, SilverStorage
from tests.support.targets import COHORT_FIELDS
from utils.checkpoint import CheckpointManager
from utils.config import Config, ExtractorTargetsConfig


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
) -> ExtractorRegistry:
    """Return a registry over the shared config with a synthetic watchlist; no throttling."""
    from utils.config import parse_watchlist

    registry = ExtractorRegistry(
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
