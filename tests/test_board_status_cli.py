"""Tests for the board_status.py script: every configured target's board state as JSON."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from extractors import ExtractorRegistry
from storage import BronzeStorage, GoldStorage
from tests.support.targets import COHORT_FIELDS
from utils.checkpoint import CheckpointManager
from utils.config import ExtractorTargetsConfig, parse_watchlist, watchlist_label

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "board_status.py"
spec = importlib.util.spec_from_file_location("board_status_script", SCRIPT)
assert spec is not None and spec.loader is not None
board_status = importlib.util.module_from_spec(spec)
spec.loader.exec_module(board_status)

ADDED = str(COHORT_FIELDS["added_on"])


def entry(**fields: object) -> dict[str, object]:
    """Return one board health entry with the given dates and counters."""
    return {
        "added_on": ADDED,
        "first_attempt_on": "2026-11-20",
        "last_attempt_on": "2026-12-15",
        "last_success_on": "2026-12-15",
        "last_nonempty_on": "2026-12-15",
        "consecutive_failed_or_empty": 0,
        "consecutive_404s": 0,
        "last_status": "ok",
        **fields,
    }


def test_board_status_cli_lists_states_and_hides_watchlist_names(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    secret_board, secret_local = "example-watch-co", "example-watch-workday"
    public = [
        {**COHORT_FIELDS, "name": name, "source": "lever", "site": name.replace("-", "")}
        for name in ("example-ok", "example-quiet", "example-gone")
    ]
    public[2] |= {"dead_since": "2026-12-01", "dead_reason": "board removed"}
    registry = ExtractorRegistry(
        targets=ExtractorTargetsConfig.model_validate({"targets": public}),
        watchlist=parse_watchlist(
            {
                "targets": [
                    {"name": secret_board, "source": "lever", "site": "examplewatchboard"},
                    {
                        "name": secret_local,
                        "source": "workday",
                        "company_name": "Example Watch Co",
                        "host": "https://examplewatch.wd1.myworkdayjobs.com",
                        "tenant": "examplewatch",
                        "site": "careers",
                    },
                ]
            }
        ),
        bronze_storage=BronzeStorage(tmp_path / "bronze"),
        checkpoint_manager=CheckpointManager(tmp_path / "checkpoints"),
    )
    assert registry.is_local(secret_local) and not registry.is_local(secret_board)
    gold = GoldStorage(tmp_path / "gold")
    gold.save(
        "collection/board_health",
        {
            "example-ok": entry(),
            # Three straight 404 runs: a dead candidate awaiting confirmation.
            "example-quiet": entry(
                last_success_on="2026-12-10",
                last_nonempty_on="2026-12-10",
                consecutive_failed_or_empty=3,
                consecutive_404s=3,
                last_status="not_found",
            ),
            # Three failed runs (not 404): stale.
            secret_board: entry(
                added_on=None,
                last_success_on="2026-12-12",
                last_nonempty_on="2026-12-12",
                consecutive_failed_or_empty=3,
                last_status="error",
            ),
        },
    )
    # The laptop run keeps its own file; its target has not succeeded for 14+ days.
    gold.save(
        "collection/local/board_health",
        {
            secret_local: entry(
                added_on=None,
                last_success_on="2026-11-30",
                last_nonempty_on="2026-11-30",
                consecutive_failed_or_empty=9,
                last_status="error",
            )
        },
    )

    code = board_status.main(["--as-of", "2026-12-16"], registry=registry, gold_storage=gold)

    output = capsys.readouterr().out
    assert code == 0
    assert secret_board not in output and secret_local not in output
    assert "examplewatch" not in output
    payload = json.loads(output)
    board, local = watchlist_label(secret_board), watchlist_label(secret_local)
    rows = {row["name"]: row for row in payload["targets"]}
    assert payload["as_of"] == "2026-12-16"
    assert [row["name"] for row in payload["targets"]] == sorted(rows)
    assert {name: row["state"] for name, row in rows.items()} == {
        "example-ok": "ok",
        "example-quiet": "dead_candidate",
        "example-gone": "dead",
        board: "stale",
        local: "dead_candidate",
    }
    assert rows["example-quiet"] == {
        "name": "example-quiet",
        "state": "dead_candidate",
        "last_success_on": "2026-12-10",
        "last_nonempty_on": "2026-12-10",
        "consecutive_failed_or_empty": 3,
        "consecutive_404s": 3,
        "dead_since": None,
    }
    # A confirmed board with no attempt yet has no dates and zero counters.
    assert rows["example-gone"]["dead_since"] == "2026-12-01"
    assert rows["example-gone"]["last_success_on"] is None
    assert rows["example-gone"]["consecutive_failed_or_empty"] == 0
    assert payload["awaiting_confirmation"] == sorted(["example-quiet", local])
