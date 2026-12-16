"""Per-board health across collection runs: counters, dates and the per-target board state.

``gold/collection/board_health.json`` (the laptop run keeps its own copy under
``collection/local/``) maps each target name to its :class:`BoardHealthEntry`: the dates of
its first, last, last successful and last non-empty attempts, and its streaks of failed or
empty runs and of HTTP 404 runs. :func:`evaluate` turns an entry, the ``board_status``
thresholds of ``config/collection.yaml`` and a person's ``dead_since`` confirmation into one of
the states ``ok``, ``stale``, ``suspicious``, ``dead_candidate`` and ``dead``
(docs/design/2026-12-15-dead-board-rule.md).

An attempt is a run that got an answer to judge; skipped runs, and runs the watchlist budget
stopped before any search or listing answered, record nothing, so they neither extend nor
reset a streak, while calendar days still count. A *probe-only* board (confirmed ``dead``,
or answering 404 on ``dead_after_404_runs`` runs in a row) is asked only when its weekly probe
is due, ``probe_every_days`` after its last attempt; other runs skip it (``skipped:
disabled``, not a failure). A probe that succeeds with postings revives the board. A changed
``added_on`` marks a re-added board and resets its entry, so it is collected again at once;
readers (Gold, the feed, ``scripts/board_status.py``) see such an entry as fresh without
writing, and read a malformed file as empty with a warning, so confirmed dead boards stay dead.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Collection, Iterable, Iterator
from dataclasses import asdict, dataclass, fields
from datetime import date
from typing import Literal, get_args

from extractors.registry import ExtractorRegistry
from storage import GoldStorage
from utils.config import BoardStatusConfig, Config
from utils.logger import log_event

BOARD_HEALTH_KEY = "collection/board_health"
LOCAL_BOARD_HEALTH_KEY = "collection/local/board_health"

BoardStatus = Literal["ok", "not_found", "error"]
BoardState = Literal["ok", "stale", "suspicious", "dead_candidate", "dead"]
BOARD_STATES: tuple[BoardState, ...] = ("ok", "stale", "suspicious", "dead_candidate", "dead")

_COUNTERS = ("consecutive_failed_or_empty", "consecutive_404s")


@dataclass
class BoardHealthEntry:
    """Health of one target's board as of its last attempted run (dates are ISO strings)."""

    added_on: str | None = None
    first_attempt_on: str | None = None
    last_attempt_on: str | None = None
    last_success_on: str | None = None
    last_nonempty_on: str | None = None
    consecutive_failed_or_empty: int = 0
    consecutive_404s: int = 0
    last_status: BoardStatus | None = None


def _day(value: str | None) -> date | None:
    return date.fromisoformat(value) if value is not None else None


_DATE_FIELDS = (
    "added_on",
    "first_attempt_on",
    "last_attempt_on",
    "last_success_on",
    "last_nonempty_on",
)
_STATUSES: tuple[str, ...] = get_args(BoardStatus)
_KNOWN_FIELDS = frozenset(field.name for field in fields(BoardHealthEntry))


def _parse_entry(raw: object, where: str) -> BoardHealthEntry:
    """Return one validated entry; ``where`` names it in errors (never by target name)."""
    if not isinstance(raw, dict):
        raise ValueError(f"{where} must be a mapping")
    # Unknown keys (such as an older file's ``disabled_since``) are ignored and missing keys
    # default, so files written before the board states load unchanged.
    values = {key: value for key, value in raw.items() if key in _KNOWN_FIELDS}
    for key in _DATE_FIELDS:
        value = values.get(key)
        if value is not None and not _is_iso_date(value):
            raise ValueError(f"{where}: {key} must be an ISO date (YYYY-MM-DD) or null")
    for counter in _COUNTERS:
        value = values.get(counter)
        if value is None:
            values[counter] = 0
        elif isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"{where}: {counter} must be a whole number of 0 or more")
    status = values.get("last_status")
    if status is not None and status not in _STATUSES:
        raise ValueError(f"{where}: last_status must be one of {list(_STATUSES)} or null")
    return BoardHealthEntry(**values)


def _is_iso_date(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def is_revived(entry: BoardHealthEntry, dead_since: date | None) -> bool:
    """Return whether a confirmed dead board succeeded with postings after ``dead_since``."""
    last_nonempty = _day(entry.last_nonempty_on)
    return dead_since is not None and last_nonempty is not None and last_nonempty > dead_since


def evaluate(
    entry: BoardHealthEntry,
    settings: BoardStatusConfig,
    run_date: date,
    dead_since: date | None,
) -> BoardState:
    """Return a board's state on ``run_date``; the first matching rule wins."""
    if dead_since is not None and not is_revived(entry, dead_since):
        return "dead"
    first_attempt = _day(entry.first_attempt_on)
    since_success = _day(entry.last_success_on) or first_attempt
    if entry.consecutive_404s >= settings.dead_after_404_runs or (
        since_success is not None and (run_date - since_success).days >= settings.dead_after_days
    ):
        return "dead_candidate"
    since_nonempty = _day(entry.last_nonempty_on) or first_attempt
    if (
        entry.last_status == "ok"
        and entry.last_nonempty_on != entry.last_success_on
        and since_nonempty is not None
        and (run_date - since_nonempty).days >= settings.suspicious_zero_days
    ):
        return "suspicious"
    if entry.consecutive_failed_or_empty >= settings.stale_after_runs:
        return "stale"
    return "ok"


class BoardHealth:
    """Load, check, update and save the board health record in Gold storage."""

    def __init__(
        self,
        storage: GoldStorage,
        *,
        settings: BoardStatusConfig,
        key: str = BOARD_HEALTH_KEY,
        strict: bool = True,
    ) -> None:
        """Bind the Gold storage that holds ``collection/board_health.json``.

        A malformed file raises ``ValueError`` (the collection run stops before it writes
        over it); with ``strict`` off it reads as having no entries and logs a warning.
        """
        self.storage = storage
        self.key = key
        self.settings = settings
        try:
            self.entries: dict[str, BoardHealthEntry] = self._load()
        except (OSError, ValueError) as exc:
            if strict:
                raise
            # Gold, the feed and the reports must not stop on a bad file: read it as empty,
            # so every target is ok apart from the confirmed dead ones, and say so.
            log_event(
                "WARNING",
                "Board health file {key} is unreadable, read as having no entries: {error}",
                component="board_health",
                event="board_health_unreadable",
                key=self.key,
                error=str(exc),
            )
            self.entries = {}

    def _load(self) -> dict[str, BoardHealthEntry]:
        if not self.storage.exists(self.key):
            return {}
        try:
            payload = self.storage.load(self.key)
        except ValueError as exc:
            where = (
                f" (line {exc.lineno}, column {exc.colno})"
                if isinstance(exc, json.JSONDecodeError)
                else ""
            )
            raise ValueError(f"{self.key}.json is not valid JSON{where}") from None
        if not isinstance(payload, dict):
            raise ValueError(f"{self.key}.json must hold a mapping of target names")
        # Errors name an entry by its position, never by its target name: the file holds
        # private watchlist names, and these messages reach logs and CI output.
        return {
            str(name): _parse_entry(raw, f"{self.key}.json entry {index}")
            for index, (name, raw) in enumerate(payload.items(), start=1)
        }

    def probe_only(self, target_name: str, added_on: date | None, dead_since: date | None) -> bool:
        """Return whether a target is asked only by its weekly probe.

        True for a confirmed dead board (not revived) and for a 404 dead candidate. A target
        re-added with a new ``added_on`` is first reset, so it is collected again at once.
        """
        entry = self._entry(target_name, added_on)
        dead = dead_since is not None and not is_revived(entry, dead_since)
        return dead or entry.consecutive_404s >= self.settings.dead_after_404_runs

    def probe_due(self, target_name: str, run_date: date) -> bool:
        """Return whether a probe-only target's weekly probe is due on ``run_date``."""
        entry = self.entries.get(target_name)
        last_attempt = _day(entry.last_attempt_on) if entry is not None else None
        return (
            last_attempt is None or (run_date - last_attempt).days >= self.settings.probe_every_days
        )

    def record(
        self,
        target_name: str,
        status: BoardStatus,
        added_on: date | None,
        run_date: date,
        *,
        references_found: int,
    ) -> BoardHealthEntry:
        """Record one attempted run's result and return the updated entry."""
        entry = self._entry(target_name, added_on)
        today = run_date.isoformat()
        if entry.first_attempt_on is None:
            entry.first_attempt_on = today
        entry.last_attempt_on = today
        entry.last_status = status
        if status == "ok":
            entry.last_success_on = today
            entry.consecutive_404s = 0
            if references_found > 0:
                entry.last_nonempty_on = today
                entry.consecutive_failed_or_empty = 0
            else:
                entry.consecutive_failed_or_empty += 1
        else:
            entry.consecutive_failed_or_empty += 1
            entry.consecutive_404s = entry.consecutive_404s + 1 if status == "not_found" else 0
        return entry

    def view(self, target_name: str, added_on: date | None) -> BoardHealthEntry:
        """Return a target's entry as the next run would see it, without changing the record.

        An entry recorded under another ``added_on`` belongs to the board before it was
        re-added, so it reads as a fresh entry.
        """
        configured = added_on.isoformat() if added_on is not None else None
        entry = self.entries.get(target_name)
        if entry is None or entry.added_on != configured:
            return BoardHealthEntry(added_on=configured)
        return entry

    def state(self, target_name: str, run_date: date, dead_since: date | None) -> BoardState:
        """Return a target's state on ``run_date`` (``ok`` for a target never attempted)."""
        entry = self.entries.get(target_name) or BoardHealthEntry()
        return evaluate(entry, self.settings, run_date, dead_since)

    def states_block(
        self,
        target_names: Iterable[str],
        run_date: date,
        dead_since_of: Callable[[str], date | None],
        log_name: Callable[[str], str],
        revived: Collection[str] = (),
    ) -> dict[str, object]:
        """Return counts and sorted log names per state for the given targets.

        ``revived`` lists the targets with a ``dead_since`` that a success with postings has
        since revived (the YAML line is left for a person to tidy), plus the ``revived`` ones
        given: targets that left a probe-only, dead or dead-candidate state in this run.
        """
        names: dict[BoardState, list[str]] = {state: [] for state in BOARD_STATES}
        back: list[str] = []
        for name in target_names:
            dead_since = dead_since_of(name)
            names[self.state(name, run_date, dead_since)].append(log_name(name))
            entry = self.entries.get(name)
            if name in revived or (entry is not None and is_revived(entry, dead_since)):
                back.append(log_name(name))
        return {
            "counts": {state: len(names[state]) for state in BOARD_STATES},
            "targets": {state: sorted(names[state]) for state in BOARD_STATES},
            "revived": sorted(back),
        }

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


def configured_board_entries(
    config: Config,
    gold_storage: GoldStorage,
    *,
    registry: ExtractorRegistry | None = None,
) -> Iterator[tuple[str, BoardHealthEntry, date | None]]:
    """Yield every configured target with its entry, as the next run sees it, and dead_since.

    Every target of the extractor registry (public and watchlist, enabled or not) is listed.
    Local targets read ``collection/local/board_health``, the rest ``collection/board_health``.
    A missing file holds no entries, and so does an unreadable or malformed one (a warning
    without target names is logged), so confirmed dead boards stay dead. An entry recorded
    under another ``added_on`` reads as fresh (see :meth:`BoardHealth.view`); nothing is
    written.
    """
    registry = registry or ExtractorRegistry(config=config)
    settings = config.collection.board_status
    shared = BoardHealth(gold_storage, settings=settings, key=BOARD_HEALTH_KEY, strict=False)
    local = BoardHealth(gold_storage, settings=settings, key=LOCAL_BOARD_HEALTH_KEY, strict=False)
    for name in registry.configured_names:
        health = local if registry.is_local(name) else shared
        target = registry.target(name)
        yield name, health.view(name, target.added_on), target.dead_since


def configured_board_states(
    config: Config,
    gold_storage: GoldStorage,
    as_of: date,
    *,
    registry: ExtractorRegistry | None = None,
) -> dict[str, BoardState]:
    """Return every configured target's state on ``as_of``, keyed by target name.

    A target with no board health entry is ``ok``, or ``dead`` when its ``dead_since`` is set.
    The registry defaults to the one built from ``config``.
    """
    settings = config.collection.board_status
    return {
        name: evaluate(entry, settings, as_of, dead_since)
        for name, entry, dead_since in configured_board_entries(
            config, gold_storage, registry=registry
        )
    }


def dead_targets(
    config: Config,
    gold_storage: GoldStorage,
    *,
    registry: ExtractorRegistry | None = None,
) -> set[str]:
    """Return the configured targets whose state is ``dead``: confirmed and not revived.

    Revival compares only dates already recorded with ``dead_since``, so no ``as_of`` is
    needed. Gold leaves these targets out of market records and the feed out of its files.
    """
    return {
        name
        for name, entry, dead_since in configured_board_entries(
            config, gold_storage, registry=registry
        )
        if dead_since is not None and not is_revived(entry, dead_since)
    }


__all__ = [
    "BOARD_HEALTH_KEY",
    "BOARD_STATES",
    "LOCAL_BOARD_HEALTH_KEY",
    "BoardHealth",
    "BoardHealthEntry",
    "BoardState",
    "BoardStatus",
    "configured_board_entries",
    "configured_board_states",
    "dead_targets",
    "evaluate",
    "is_revived",
]
