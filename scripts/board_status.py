"""Print every configured target's board state as JSON (docs/design/2026-12-15-dead-board-rule.md).

Usage:

  python scripts/board_status.py                     # states as of today (UTC)
  python scripts/board_status.py --as-of 2026-12-16

Reads ``gold/collection/board_health.json`` and the laptop run's
``gold/collection/local/board_health.json``. Watchlist-only targets appear only as
``watchlist#<hash>``. ``awaiting_confirmation`` lists the dead candidates: a person confirms one
by adding ``dead_since`` to its target, or leaves it to recover.
"""

# ruff: noqa: E402

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, date, datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from extractors.registry import ExtractorRegistry
from pipeline.board_health import (
    BOARD_HEALTH_KEY,
    LOCAL_BOARD_HEALTH_KEY,
    BoardHealth,
    BoardHealthEntry,
    configured_board_states,
)
from storage import GoldStorage
from utils.config import Config


def board_status(
    registry: ExtractorRegistry, gold_storage: GoldStorage, as_of: date
) -> dict[str, object]:
    """Return the states, dates and counters of every configured target, sorted by name."""
    config = registry.config
    states = configured_board_states(config, gold_storage, as_of, registry=registry)
    settings = config.collection.board_status
    shared = BoardHealth(gold_storage, settings=settings, key=BOARD_HEALTH_KEY)
    local = BoardHealth(gold_storage, settings=settings, key=LOCAL_BOARD_HEALTH_KEY)
    rows: list[dict[str, object]] = []
    for name, state in states.items():
        health = local if registry.is_local(name) else shared
        entry = health.entries.get(name) or BoardHealthEntry()
        dead_since = registry.target(name).dead_since
        rows.append(
            {
                "name": registry.log_name(name),
                "state": state,
                "last_success_on": entry.last_success_on,
                "last_nonempty_on": entry.last_nonempty_on,
                "consecutive_failed_or_empty": entry.consecutive_failed_or_empty,
                "consecutive_404s": entry.consecutive_404s,
                "dead_since": dead_since.isoformat() if dead_since is not None else None,
            }
        )
    rows.sort(key=lambda row: str(row["name"]))
    return {
        "as_of": as_of.isoformat(),
        "targets": rows,
        "awaiting_confirmation": [row["name"] for row in rows if row["state"] == "dead_candidate"],
    }


def build_parser() -> argparse.ArgumentParser:
    """Build command-line arguments for the board status report."""
    parser = argparse.ArgumentParser(
        description="Print each configured target's board state (ok, stale, suspicious, "
        "dead_candidate, dead) as JSON"
    )
    parser.add_argument(
        "--as-of",
        type=date.fromisoformat,
        help="Evaluate the states on this date (YYYY-MM-DD; default: today, UTC)",
    )
    return parser


def main(
    argv: list[str] | None = None,
    *,
    registry: ExtractorRegistry | None = None,
    gold_storage: GoldStorage | None = None,
) -> int:
    """Print the board status JSON and exit 0."""
    args = build_parser().parse_args(argv)
    registry = registry or ExtractorRegistry(config=Config())
    gold = gold_storage or GoldStorage(registry.config.settings.paths.gold_dir)
    as_of = args.as_of or datetime.now(UTC).date()
    print(json.dumps(board_status(registry, gold, as_of), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
