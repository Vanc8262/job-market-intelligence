"""Tests for automatic disabling of boards that answer 404 on consecutive runs."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from extractors import ExtractorRegistry
from extractors.base_extractor import http_status, is_not_found
from pipeline import CandidateCollectionRunner
from pipeline.board_health import BoardHealth
from storage import BronzeStorage, GoldStorage
from tests.support.targets import COHORT_FIELDS
from utils.checkpoint import CheckpointManager
from utils.config import ExtractorTargetsConfig


def lever_job(job_id: str) -> dict[str, object]:
    """Return one searchable Lever fixture."""
    return {
        "id": job_id,
        "text": "Data Engineer",
        "categories": {"location": "Remote", "commitment": "Full-time"},
        "workplaceType": "remote",
        "description": "<p>Builds pipelines with Python.</p>",
        "descriptionPlain": "Builds pipelines with Python.",
        "hostedUrl": f"https://jobs.lever.co/example/{job_id}",
    }


class Board:
    """A mock Lever board that is either dead (404) or alive."""

    def __init__(self) -> None:
        self.dead = True
        self.requests = 0

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests += 1
        if self.dead:
            return httpx.Response(404, json={"ok": False})
        if request.url.path.endswith("/example"):
            return httpx.Response(200, json=[lever_job("job-1")])
        return httpx.Response(200, json=lever_job("job-1"))


def runner_for(tmp_path: Path, added_on: str = "2026-10-21") -> CandidateCollectionRunner:
    """Build a one-target runner whose Gold output lands in tmp_path."""
    targets = ExtractorTargetsConfig.model_validate(
        {
            "targets": [
                {
                    **COHORT_FIELDS,
                    "added_on": added_on,
                    "name": "example-lever",
                    "source": "lever",
                    "site": "example",
                }
            ]
        }
    )
    registry = ExtractorRegistry(
        targets=targets,
        bronze_storage=BronzeStorage(tmp_path / "bronze"),
        checkpoint_manager=CheckpointManager(tmp_path / "checkpoints"),
    )
    return CandidateCollectionRunner(registry, gold_storage=GoldStorage(tmp_path / "gold"))


def run_once(runner: CandidateCollectionRunner, board: Board, run_id: str) -> dict[str, object]:
    result = runner.run(
        query_names=["data"],
        client=httpx.Client(transport=httpx.MockTransport(board.handler)),
        run_id=run_id,
    )
    summary = result.summary()
    assert isinstance(summary, dict)
    return summary


def health(tmp_path: Path) -> dict[str, dict[str, object]]:
    payload = GoldStorage(tmp_path / "gold").load("collection/board_health")
    assert isinstance(payload, dict)
    return payload


def test_board_disabled_after_three_404s(tmp_path: Path) -> None:
    board = Board()
    runner = runner_for(tmp_path)

    first = run_once(runner, board, "run-1")
    assert first["targets_failed"] == 1
    assert first["targets"][0]["not_found"] is True  # type: ignore[index]
    assert health(tmp_path)["example-lever"] == {
        "consecutive_404s": 1,
        "last_status": "not_found",
        "disabled_since": None,
        "added_on": "2026-10-21",
    }

    # A success before the third 404 ends the streak.
    board.dead = False
    run_once(runner, board, "run-2")
    assert health(tmp_path)["example-lever"]["consecutive_404s"] == 0
    assert health(tmp_path)["example-lever"]["last_status"] == "ok"

    board.dead = True
    run_once(runner, board, "run-3")
    run_once(runner, board, "run-4")
    third = run_once(runner, board, "run-5")
    entry = health(tmp_path)["example-lever"]
    assert entry["consecutive_404s"] == 3
    assert entry["disabled_since"] == datetime.now(UTC).date().isoformat()
    assert third["disabled_targets"] == ["example-lever"]
    assert third["targets_failed"] == 1  # the third 404 run itself still failed

    # The fourth run skips the board: no request, not a failure, not in the failure rate.
    requests_before = board.requests
    fourth = run_once(runner, board, "run-6")
    assert board.requests == requests_before
    assert fourth["targets"][0]["outcome"] == "skipped: disabled"  # type: ignore[index]
    assert fourth["targets_attempted"] == 0
    assert fourth["targets_failed"] == 0
    assert fourth["targets_skipped_disabled"] == 1
    assert fourth["extraction_failure_rate"] == 0.0
    assert fourth["disabled_targets"] == ["example-lever"]
    assert health(tmp_path)["example-lever"]["consecutive_404s"] == 3

    # Re-adding the board with a new added_on clears the record and collects it again.
    board.dead = False
    readded = run_once(runner_for(tmp_path, added_on="2026-12-01"), board, "run-7")
    assert board.requests > requests_before
    assert readded["targets"][0]["outcome"] == "succeeded"  # type: ignore[index]
    assert readded["disabled_targets"] == []
    assert health(tmp_path)["example-lever"] == {
        "consecutive_404s": 0,
        "last_status": "ok",
        "disabled_since": None,
        "added_on": "2026-12-01",
    }


def test_non_404_failures_do_not_count_toward_disabling(tmp_path: Path) -> None:
    runner = runner_for(tmp_path)

    def server_error(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(403)

    for index in range(4):
        runner.run(
            query_names=["data"],
            client=httpx.Client(transport=httpx.MockTransport(server_error)),
            run_id=f"forbidden-{index}",
        )

    entry = health(tmp_path)["example-lever"]
    assert entry["last_status"] == "error"
    assert entry["consecutive_404s"] == 0
    assert entry["disabled_since"] is None


def test_not_found_walks_the_exception_chain() -> None:
    request = httpx.Request("GET", "https://boards.example.com/x")
    status_error = httpx.HTTPStatusError(
        "missing", request=request, response=httpx.Response(404, request=request)
    )
    try:
        try:
            raise status_error
        except httpx.HTTPStatusError as exc:
            raise RuntimeError("adapter wrapper") from exc
    except RuntimeError as wrapped:
        assert http_status(wrapped) == 404
        assert is_not_found(wrapped)
    assert not is_not_found(RuntimeError("no response"))


def test_board_health_rejects_a_zero_threshold(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="at least 1"):
        BoardHealth(GoldStorage(tmp_path / "gold"), disable_after_404s=0)


def test_watchlist_target_is_never_named_in_logs(tmp_path: Path) -> None:
    from loguru import logger

    from pipeline import BronzeToSilverRunner
    from storage import SilverStorage
    from utils.config import parse_watchlist, watchlist_label

    secret_name, secret_board = "example-watch-co", "examplewatchboard"
    bronze = BronzeStorage(tmp_path / "bronze")
    registry = ExtractorRegistry(
        targets=ExtractorTargetsConfig.model_validate(
            {"targets": [{**COHORT_FIELDS, "name": "public-lever", "source": "lever", "site": "p"}]}
        ),
        watchlist=parse_watchlist(
            {"targets": [{"name": secret_name, "source": "lever", "site": secret_board}]}
        ),
        bronze_storage=bronze,
        checkpoint_manager=CheckpointManager(tmp_path / "checkpoints"),
    )
    runner = CandidateCollectionRunner(registry, gold_storage=GoldStorage(tmp_path / "gold"))
    lines: list[str] = []
    sink = logger.add(lambda message: lines.append(f"{message} {message.record['extra']}"))
    try:
        for index in range(4):  # three 404 runs disable it, the fourth skips it
            runner.run(
                query_names=["data"],
                client=httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(404))),
                run_id=f"watch-{index}",
            )
        # A malformed Bronze record on the watchlist board fails processing (and is logged).
        bronze.save(f"lever/{secret_board}/job-1/version-1", {"id": "job-1"})
        BronzeToSilverRunner(registry, silver_storage=SilverStorage(tmp_path / "silver")).run()
    finally:
        logger.remove(sink)

    log = "\n".join(lines)
    label = watchlist_label(secret_name)
    assert label in log  # the label is logged, so the failures are still visible
    assert "public-lever" in log  # public targets keep their names
    assert secret_name not in log
    assert secret_board not in log.casefold()
    # The private run summary and board health keep the real name.
    assert health(tmp_path)[secret_name]["disabled_since"] is not None
    latest = GoldStorage(tmp_path / "gold").load("collection/latest")
    assert isinstance(latest, dict)
    assert secret_name in latest["disabled_targets"]


def test_watchlist_fetch_failures_never_name_the_board(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from loguru import logger

    from extractors.base_extractor import SearchRequest
    from utils.config import parse_watchlist, watchlist_label

    secret_name, secret_board = "example-watch-co", "examplewatchboard"
    registry = ExtractorRegistry(
        targets=ExtractorTargetsConfig.model_validate(
            {"targets": [{**COHORT_FIELDS, "name": "public-lever", "source": "lever", "site": "p"}]}
        ),
        watchlist=parse_watchlist(
            {
                "targets": [
                    {
                        "name": secret_name,
                        "source": "greenhouse",
                        "company_name": "Example Watch Co",
                        "board_token": secret_board,
                    },
                    {"name": "example-watch-lever", "source": "lever", "site": secret_board},
                ]
            }
        ),
        bronze_storage=BronzeStorage(tmp_path / "bronze"),
        checkpoint_manager=CheckpointManager(tmp_path / "checkpoints"),
    )
    monkeypatch.setattr(registry.config.settings.scraping, "max_retries", 0)

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith(f"/{secret_board}/jobs"):  # Greenhouse board listing: one job
            return httpx.Response(200, json={"jobs": [{"id": 1, "title": "Data Engineer"}]})
        if path.endswith("/missing-404") or path.endswith("/jobs/404"):
            return httpx.Response(404, json={"error": "not found"})
        return httpx.Response(500, json={"error": "server error"})

    lines: list[str] = []
    # serialize=True renders the whole record, extras included, as JSON.
    sink = logger.add(lines.append, serialize=True, level="DEBUG")
    try:
        client = httpx.Client(transport=httpx.MockTransport(handler))
        greenhouse = registry.create(secret_name, client=client)
        assert greenhouse.search_jobs("") == ["1"]
        greenhouse_result = greenhouse.extract_references(
            SearchRequest(query=""), ["404", "500"], preserve_raw=False
        )
        lever = registry.create("example-watch-lever", client=client)
        lever_result = lever.extract_references(
            SearchRequest(query=""), ["missing-404", "broken-500"], preserve_raw=False
        )
    finally:
        logger.remove(sink)

    assert greenhouse_result.failed == 2
    assert lever_result.failed == 2
    # The private result keeps the full error, URL and all.
    assert secret_board in " ".join(lever_result.failed_references.values())
    log = "\n".join(lines)
    assert "HTTPStatusError (HTTP 404)" in log
    assert "HTTPStatusError (HTTP 500)" in log
    assert watchlist_label(secret_name) in log
    assert secret_name not in log
    assert secret_board not in log.casefold()
    assert "missing-404" not in log and "broken-500" not in log


def test_watchlist_queries_are_never_named_in_logs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from urllib.parse import quote, quote_plus

    from loguru import logger

    from tests.test_phenom_extractor import phenom_page, search_ddo
    from utils.config import parse_watchlist, watchlist_label

    query_name, query_text = "examplewatchquery", "Examplewatch Phrase"
    registry = ExtractorRegistry(
        targets=ExtractorTargetsConfig(),
        watchlist=parse_watchlist(
            {
                # Phenom searches with GET and the query in the URL, so an unreduced
                # HTTPStatusError message would carry the query text into the log.
                "targets": [
                    {
                        "name": "example-watch-phenom",
                        "source": "phenom",
                        "company_name": "Example Watch Co",
                        "host": "https://careers.examplewatch.example",
                        "tenant": "EXAMPLEWATCH",
                        "site": "examplewatch",
                    }
                ],
                "queries": [{"name": query_name, "query": query_text}],
            }
        ),
        bronze_storage=BronzeStorage(tmp_path / "bronze"),
        checkpoint_manager=CheckpointManager(tmp_path / "checkpoints"),
    )
    monkeypatch.setattr(registry.config.settings.scraping, "max_retries", 0)
    create = registry.create

    def unthrottled(*args: object, **kwargs: object) -> object:
        extractor = create(*args, **kwargs)  # type: ignore[arg-type]
        extractor._sleep = lambda _seconds: None  # type: ignore[attr-defined]
        return extractor

    monkeypatch.setattr(registry, "create", unthrottled)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("keywords") == query_text:
            return httpx.Response(500, text="search failed")
        return httpx.Response(200, text=phenom_page(search_ddo([], 0)))

    lines: list[str] = []
    sink = logger.add(lines.append, serialize=True, level="DEBUG")
    try:
        result = CandidateCollectionRunner(
            registry, gold_storage=GoldStorage(tmp_path / "gold")
        ).run(client=httpx.Client(transport=httpx.MockTransport(handler)), run_id="watch-query")
    finally:
        logger.remove(sink)

    queries = result.outcomes[0].queries
    assert [query.query_name for query in queries][-1] == query_name
    assert not queries[-1].succeeded
    log = "\n".join(lines)
    assert watchlist_label(query_name) in log  # the failed watchlist search is still visible
    assert query_name not in log
    for form in (query_text, quote_plus(query_text), quote(query_text)):
        assert form.casefold() not in log.casefold()  # raw, or as the GET URL encodes it
    # The private run summary keeps the real query.
    latest = GoldStorage(tmp_path / "gold").load("collection/latest")
    assert latest["targets"][0]["queries"][-1]["query"] == query_text
