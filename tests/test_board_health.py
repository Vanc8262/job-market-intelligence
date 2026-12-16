"""Tests for board health: per-target states and skipping boards that answer 404 on runs."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from extractors import ExtractorRegistry
from extractors.base_extractor import http_status, is_not_found
from pipeline import CandidateCollectionRunner
from pipeline.board_health import BOARD_STATES, BoardHealth, BoardHealthEntry, evaluate, is_revived
from storage import BronzeStorage, GoldStorage
from tests.support.targets import COHORT_FIELDS
from utils.checkpoint import CheckpointManager
from utils.config import BoardStatusConfig, ExtractorTargetsConfig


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
    today = datetime.now(UTC).date().isoformat()
    assert health(tmp_path)["example-lever"] == {
        "added_on": "2026-10-21",
        "first_attempt_on": today,
        "last_attempt_on": today,
        "last_success_on": None,
        "last_nonempty_on": None,
        "consecutive_failed_or_empty": 1,
        "consecutive_404s": 1,
        "last_status": "not_found",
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
    assert third["board_states"]["targets"]["dead_candidate"] == ["example-lever"]  # type: ignore[index]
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
        "added_on": "2026-12-01",
        "first_attempt_on": today,
        "last_attempt_on": today,
        "last_success_on": today,
        "last_nonempty_on": today,
        "consecutive_failed_or_empty": 0,
        "consecutive_404s": 0,
        "last_status": "ok",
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
    assert entry["consecutive_failed_or_empty"] == 4
    assert (
        runner.run(
            query_names=["data"],
            client=httpx.Client(transport=httpx.MockTransport(server_error)),
            run_id="forbidden-5",
        ).summary()["disabled_targets"]
        == []
    )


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
    assert health(tmp_path)[secret_name]["consecutive_404s"] == 3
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


# --- Board states (docs/design/2026-12-15-dead-board-rule.md) -------------------------------

SETTINGS = BoardStatusConfig()
ADDED_ON = date(2026, 10, 21)
DAY_0 = date(2026, 12, 1)


def day(offset: int) -> date:
    """Return the run date ``offset`` days after DAY_0."""
    return DAY_0 + timedelta(days=offset)


def board_health(tmp_path: Path) -> BoardHealth:
    """Return board health over an empty Gold folder with the default thresholds."""
    return BoardHealth(GoldStorage(tmp_path / "gold"), settings=SETTINGS)


def fail(health: BoardHealth, offset: int, *, not_found: bool = False) -> BoardHealthEntry:
    """Record one failed attempt (a 404 when ``not_found``) on DAY_0 + offset."""
    status = "not_found" if not_found else "error"
    return health.record("example-lever", status, ADDED_ON, day(offset), references_found=0)


def answer(health: BoardHealth, offset: int, references: int) -> BoardHealthEntry:
    """Record one successful attempt that found ``references`` postings."""
    return health.record("example-lever", "ok", ADDED_ON, day(offset), references_found=references)


def state(health: BoardHealth, offset: int, dead_since: date | None = None) -> str:
    return health.state("example-lever", day(offset), dead_since)


def test_three_failed_runs_make_a_board_stale(tmp_path: Path) -> None:
    health = board_health(tmp_path)
    fail(health, 0)
    fail(health, 1)
    assert state(health, 1) == "ok"
    entry = fail(health, 2)
    assert entry.consecutive_failed_or_empty == 3
    assert entry.consecutive_404s == 0
    assert entry.first_attempt_on == day(0).isoformat()
    assert entry.last_attempt_on == day(2).isoformat()
    assert entry.last_success_on is None
    assert state(health, 2) == "stale"
    assert not health.is_disabled("example-lever", ADDED_ON)  # errors are not 404s


def test_three_empty_runs_make_a_board_stale(tmp_path: Path) -> None:
    health = board_health(tmp_path)
    answer(health, 0, 0)
    answer(health, 1, 0)
    assert state(health, 1) == "ok"
    entry = answer(health, 2, 0)
    assert entry.consecutive_failed_or_empty == 3
    assert entry.last_success_on == day(2).isoformat()
    assert entry.last_nonempty_on is None
    assert entry.last_status == "ok"
    assert state(health, 2) == "stale"


def test_a_skipped_run_neither_extends_nor_resets_a_streak(tmp_path: Path) -> None:
    health = board_health(tmp_path)
    fail(health, 0)
    fail(health, 1)
    before = health.entries["example-lever"]
    snapshot = BoardHealthEntry(**vars(before))
    # A skipped run (budget, throttle stop, disabled) only checks the board, records nothing.
    assert not health.is_disabled("example-lever", ADDED_ON)
    assert health.entries["example-lever"] == snapshot
    assert state(health, 2) == "ok"
    entry = fail(health, 3)
    assert entry.consecutive_failed_or_empty == 3
    assert state(health, 3) == "stale"


def test_seven_days_of_empty_answers_make_a_board_suspicious_not_dead(tmp_path: Path) -> None:
    health = board_health(tmp_path)
    answer(health, 0, 105)
    for offset in range(1, 7):
        answer(health, offset, 0)
    assert state(health, 6) == "stale"  # six straight empty runs, six days of zero
    answer(health, 7, 0)
    assert state(health, 7) == "suspicious"
    for offset in range(8, 31):
        answer(health, offset, 0)
    # The board keeps answering, so it is never a dead candidate on zero postings alone.
    assert state(health, 30) == "suspicious"
    # A failed run after the empty ones: the last answer was not ok, so it is only stale.
    fail(health, 31)
    assert state(health, 31) == "stale"


def test_fourteen_days_without_success_make_a_dead_candidate(tmp_path: Path) -> None:
    health = board_health(tmp_path)
    answer(health, 0, 12)
    fail(health, 1)
    fail(health, 5)
    fail(health, 10)
    assert state(health, 13) == "stale"
    # Calendar days count even without an attempt (skipped runs).
    assert state(health, 14) == "dead_candidate"
    fail(health, 14)
    assert state(health, 14) == "dead_candidate"
    assert not health.is_disabled("example-lever", ADDED_ON)  # still collected every run

    # A board that never succeeded counts from its first attempt.
    never = BoardHealth(GoldStorage(tmp_path / "other"), settings=SETTINGS)
    fail(never, 0)
    assert state(never, 13) == "ok"  # one failure, 13 days
    assert state(never, 14) == "dead_candidate"


def test_three_404_runs_make_a_dead_candidate(tmp_path: Path) -> None:
    health = board_health(tmp_path)
    fail(health, 0, not_found=True)
    fail(health, 1, not_found=True)
    assert state(health, 1) == "ok"
    assert not health.is_disabled("example-lever", ADDED_ON)
    entry = fail(health, 2, not_found=True)
    assert entry.consecutive_404s == 3
    assert state(health, 2) == "dead_candidate"
    # Until weekly probing (Task 2), a 404 dead candidate is skipped as before.
    assert health.is_disabled("example-lever", ADDED_ON)
    assert health.disabled_targets(["example-lever", "unknown"]) == ["example-lever"]

    # Another failure in between ends the 404 streak.
    other = BoardHealth(GoldStorage(tmp_path / "other"), settings=SETTINGS)
    fail(other, 0, not_found=True)
    fail(other, 1, not_found=True)
    fail(other, 2)
    entry = fail(other, 3, not_found=True)
    assert entry.consecutive_404s == 1
    assert state(other, 3) == "stale"


def test_success_with_postings_returns_to_ok(tmp_path: Path) -> None:
    health = board_health(tmp_path)
    for offset in range(3):
        fail(health, offset, not_found=True)
    assert state(health, 2) == "dead_candidate"
    entry = answer(health, 3, 4)
    assert entry.consecutive_404s == 0
    assert entry.consecutive_failed_or_empty == 0
    assert entry.last_success_on == entry.last_nonempty_on == day(3).isoformat()
    assert state(health, 3) == "ok"
    assert not health.is_disabled("example-lever", ADDED_ON)

    for offset in range(4, 11):
        answer(health, offset, 0)
    assert state(health, 10) == "suspicious"
    answer(health, 11, 1)
    assert state(health, 11) == "ok"


def test_dead_since_makes_a_board_dead_until_it_revives(tmp_path: Path) -> None:
    health = board_health(tmp_path)
    answer(health, 0, 10)
    dead_since = day(2)
    assert state(health, 1) == "ok"
    assert state(health, 3, dead_since) == "dead"
    # A target with no record yet is dead once confirmed.
    assert health.state("never-run", day(3), dead_since) == "dead"
    # A success with postings on the confirmed day itself does not revive it; an empty
    # answer afterwards does not either.
    answer(health, 2, 3)
    answer(health, 5, 0)
    assert not is_revived(health.entries["example-lever"], dead_since)
    assert state(health, 5, dead_since) == "dead"
    # A success with postings after dead_since revives it: the state machine takes over.
    entry = answer(health, 6, 2)
    assert is_revived(entry, dead_since)
    assert state(health, 6, dead_since) == "ok"
    assert evaluate(entry, SETTINGS, day(6), None) == "ok"


def test_readded_board_starts_fresh(tmp_path: Path) -> None:
    health = board_health(tmp_path)
    for offset in range(3):
        fail(health, offset, not_found=True)
    assert health.is_disabled("example-lever", ADDED_ON)
    readded = date(2026, 12, 10)
    assert not health.is_disabled("example-lever", readded)
    assert health.entries["example-lever"] == BoardHealthEntry(added_on=readded.isoformat())
    assert state(health, 3) == "ok"
    entry = health.record("example-lever", "ok", readded, day(10), references_found=1)
    assert entry.first_attempt_on == day(10).isoformat()


def test_old_board_health_file_loads_and_migrates(tmp_path: Path) -> None:
    gold = GoldStorage(tmp_path / "gold")
    gold.save(
        "collection/board_health",
        {
            "example-lever": {
                "consecutive_404s": 3,
                "last_status": "not_found",
                "disabled_since": "2026-12-01",
                "added_on": "2026-10-21",
            },
            "example-ashby": {"consecutive_404s": 0, "last_status": "ok", "added_on": None},
        },
    )
    health = BoardHealth(gold, settings=SETTINGS)
    old = health.entries["example-lever"]
    assert old.consecutive_404s == 3
    assert old.first_attempt_on is None
    assert old.consecutive_failed_or_empty == 0
    assert health.is_disabled("example-lever", ADDED_ON)  # still skipped, as before
    assert health.state("example-lever", day(3), None) == "dead_candidate"
    assert health.state("example-ashby", day(3), None) == "ok"

    health.record("example-ashby", "ok", None, day(3), references_found=7)
    health.save()
    saved = gold.load("collection/board_health")
    assert saved["example-ashby"] == {
        "added_on": None,
        "first_attempt_on": day(3).isoformat(),
        "last_attempt_on": day(3).isoformat(),
        "last_success_on": day(3).isoformat(),
        "last_nonempty_on": day(3).isoformat(),
        "consecutive_failed_or_empty": 0,
        "consecutive_404s": 0,
        "last_status": "ok",
    }
    assert "disabled_since" not in saved["example-lever"]
    assert saved["example-lever"]["consecutive_404s"] == 3


class StateBoards:
    """Mock Lever boards keyed by site: postings, an empty list, 403 or 404."""

    answers: dict[str, int | list[str]] = {
        "exampleok": ["job-1"],
        "exampleempty": [],
        "examplebroken": 403,
        "examplewatchboard": 404,
        "examplegone": 404,
    }

    def handler(self, request: httpx.Request) -> httpx.Response:
        parts = request.url.path.rstrip("/").split("/")
        if parts[-1] in self.answers:
            answer = self.answers[parts[-1]]
            if isinstance(answer, int):
                return httpx.Response(answer, json={"ok": False})
            return httpx.Response(200, json=[lever_job(job_id) for job_id in answer])
        return httpx.Response(200, json=lever_job(parts[-1]))


def test_run_summary_lists_board_states(tmp_path: Path) -> None:
    from utils.config import parse_watchlist, watchlist_label

    secret_name = "example-watch-co"
    today = datetime.now(UTC).date()
    public = [
        {**COHORT_FIELDS, "name": name, "source": "lever", "site": site}
        for name, site in [
            ("example-ok", "exampleok"),
            ("example-empty", "exampleempty"),
            ("example-broken", "examplebroken"),
        ]
    ]
    public.append(
        {
            **COHORT_FIELDS,
            "name": "example-gone",
            "source": "lever",
            "site": "examplegone",
            "dead_since": (today - timedelta(days=3)).isoformat(),
            "dead_reason": "board removed",
        }
    )
    registry = ExtractorRegistry(
        targets=ExtractorTargetsConfig.model_validate({"targets": public}),
        watchlist=parse_watchlist(
            {"targets": [{"name": secret_name, "source": "lever", "site": "examplewatchboard"}]}
        ),
        bronze_storage=BronzeStorage(tmp_path / "bronze"),
        checkpoint_manager=CheckpointManager(tmp_path / "checkpoints"),
    )
    gold = GoldStorage(tmp_path / "gold")

    def ago(days: int) -> str:
        return (today - timedelta(days=days)).isoformat()

    added = COHORT_FIELDS["added_on"]
    gold.save(
        "collection/board_health",
        {
            # Answered with postings 10 days ago, empty since: suspicious after today's empty.
            "example-empty": {
                "added_on": added,
                "first_attempt_on": ago(20),
                "last_attempt_on": ago(1),
                "last_success_on": ago(1),
                "last_nonempty_on": ago(10),
                "consecutive_failed_or_empty": 0,
                "consecutive_404s": 0,
                "last_status": "ok",
            },
            # Two failed runs: stale after today's third.
            "example-broken": {
                "added_on": added,
                "first_attempt_on": ago(3),
                "last_attempt_on": ago(1),
                "last_success_on": ago(3),
                "last_nonempty_on": ago(3),
                "consecutive_failed_or_empty": 2,
                "consecutive_404s": 0,
                "last_status": "error",
            },
            # Two 404 runs: a dead candidate after today's third.
            secret_name: {
                "added_on": None,
                "first_attempt_on": ago(2),
                "last_attempt_on": ago(1),
                "consecutive_failed_or_empty": 2,
                "consecutive_404s": 2,
                "last_status": "not_found",
            },
        },
    )
    runner = CandidateCollectionRunner(registry, gold_storage=gold)
    result = runner.run(
        query_names=["data"],
        client=httpx.Client(transport=httpx.MockTransport(StateBoards().handler)),
        run_id="states-run",
    )
    summary = result.summary()
    label = watchlist_label(secret_name)
    assert summary["board_states"] == {
        "counts": {"ok": 1, "stale": 1, "suspicious": 1, "dead_candidate": 1, "dead": 1},
        "targets": {
            "ok": ["example-ok"],
            "stale": ["example-broken"],
            "suspicious": ["example-empty"],
            "dead_candidate": [label],
            "dead": ["example-gone"],
        },
    }
    assert list(summary["board_states"]["counts"]) == list(BOARD_STATES)  # type: ignore[index]
    assert secret_name not in json.dumps(summary["board_states"])
    archived = gold.load("collection/runs/states-run")
    assert archived["board_states"] == summary["board_states"]
