"""Per-board health across collection runs: count straight 404 runs and disable dead boards.

``gold/collection/board_health.json`` maps each target name to
``{consecutive_404s, last_status, disabled_since, added_on}``. A board whose search answers
HTTP 404 on ``disable_after_404s`` runs in a row is disabled: later runs skip it (reported as
``skipped: disabled``, not a failure) until its configured ``added_on`` changes, which marks a
re-added board and resets its entry.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date
from typing import Literal

from storage import GoldStorage

BOARD_HEALTH_KEY = "collection/board_health"
LOCAL_BOARD_HEALTH_KEY = "collection/local/board_health"

BoardStatus = Literal["ok", "not_found", "error"]


@dataclass
class BoardHealthEntry:
    """Health of one target's board as of its last attempted run."""

    consecutive_404s: int = 0
    last_status: BoardStatus | None = None
    disabled_since: str | None = None
    added_on: str | None = None

    @property
    def disabled(self) -> bool:
        """Return whether later runs skip this board."""
        return self.disabled_since is not None


class BoardHealth:
    """Load, check, update and save the board health record in Gold storage."""

    def __init__(
        self,
        storage: GoldStorage,
        *,
        disable_after_404s: int,
        key: str = BOARD_HEALTH_KEY,
    ) -> None:
        """Bind the Gold storage that holds ``collection/board_health.json``."""
        if disable_after_404s < 1:
            raise ValueError("disable_after_404s must be at least 1")
        self.storage = storage
        self.key = key
        self.disable_after_404s = disable_after_404s
        self.entries: dict[str, BoardHealthEntry] = self._load()

    def _load(self) -> dict[str, BoardHealthEntry]:
        if not self.storage.exists(self.key):
            return {}
        payload = self.storage.load(self.key)
        if not isinstance(payload, dict):
            raise ValueError("board_health.json must hold a mapping of target names")
        entries: dict[str, BoardHealthEntry] = {}
        for name, raw in payload.items():
            if not isinstance(raw, dict):
                raise ValueError(f"board_health.json entry for {name} must be a mapping")
            entries[str(name)] = BoardHealthEntry(
                consecutive_404s=int(raw.get("consecutive_404s", 0)),
                last_status=raw.get("last_status"),
                disabled_since=raw.get("disabled_since"),
                added_on=raw.get("added_on"),
            )
        return entries

    def is_disabled(self, target_name: str, added_on: date | None) -> bool:
        """Return whether a target is disabled, first resetting it if it was re-added."""
        entry = self._entry(target_name, added_on)
        return entry.disabled

    def record(
        self, target_name: str, status: BoardStatus, added_on: date | None, run_date: date
    ) -> BoardHealthEntry:
        """Record one attempted run's result: a 404 adds to the streak, anything else ends it."""
        entry = self._entry(target_name, added_on)
        entry.last_status = status
        if status == "not_found":
            entry.consecutive_404s += 1
            if entry.consecutive_404s >= self.disable_after_404s and not entry.disabled:
                entry.disabled_since = run_date.isoformat()
        else:
            entry.consecutive_404s = 0
        return entry

    def disabled_targets(self, target_names: list[str]) -> list[str]:
        """Return the given targets that are disabled, in the given order."""
        return [
            name
            for name in target_names
            if (entry := self.entries.get(name)) is not None and entry.disabled
        ]

    def save(self) -> None:
        """Write the record back to ``collection/board_health.json``."""
        self.storage.save(
            self.key,
            {name: asdict(entry) for name, entry in sorted(self.entries.items())},
        )

    def _entry(self, target_name: str, added_on: date | None) -> BoardHealthEntry:
        configured = added_on.isoformat() if added_on is not None else None
        entry = self.entries.get(target_name)
        if entry is None or entry.added_on != configured:
            # A new target, or one re-added with a new added_on: start its record fresh.
            entry = BoardHealthEntry(added_on=configured)
            self.entries[target_name] = entry
        return entry


__all__ = [
    "BOARD_HEALTH_KEY",
    "LOCAL_BOARD_HEALTH_KEY",
    "BoardHealth",
    "BoardHealthEntry",
    "BoardStatus",
]
