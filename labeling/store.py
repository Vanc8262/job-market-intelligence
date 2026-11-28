"""Append-only JSON Lines logs of owner labels, whatever the labeled item is.

A label log never rewrites a line: a later entry for the same item supersedes the earlier
one when read, and a ``withdraw`` entry takes an item's label back, so the full review
history stays available for Phase 7 accuracy estimates and snapshots stay verifiable.

Every entry carries the schema v2 header: what it does (``action``), where it was made
(``source``), and whether the item was drawn at random by a review queue (``sampled``,
with the queue's ``sample_seed``), plus the owner's optional ``note`` and the time.
Schema v1 entries predate the header and read as drawer labels. What identifies the item
and what the owner said about it are fields of the subclass for that kind of item; a
subclass also says how to find its item's key and stratum.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from threading import RLock
from typing import Literal, Protocol

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    ValidationError,
    model_serializer,
    model_validator,
)

MAX_NOTE_CHARS = 500


class LabelItem(Protocol):
    """Something that can be labeled: a stable identity and the stratum it is sampled in."""

    def key(self) -> tuple[str, ...]:
        """Return what identifies the item across rebuilds (e.g. job id, requirement)."""
        ...

    def group(self) -> tuple[str, ...]:
        """Return the stratum the item is sampled and scored in."""
        ...


class LabelAction(StrEnum):
    """What one log entry does to its item."""

    LABEL = "label"
    WITHDRAW = "withdraw"


class LabelSource(StrEnum):
    """Where a label was made."""

    DRAWER = "drawer"
    LABELS_TAB = "labels_tab"
    QUEUE = "queue"


class LabelRecord(BaseModel):
    """One log entry: the schema v2 header shared by every kind of labeled item.

    Subclasses add the item's fields and implement ``key`` and ``group``. When written,
    the item's fields sit between the header and ``labeled_at``, the order every label
    log line has had, so new lines match the lines already on disk byte for byte.
    """

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1, 2] = 2
    action: LabelAction = LabelAction.LABEL
    source: LabelSource = LabelSource.DRAWER
    sampled: bool = False
    sample_seed: int | None = None
    note: str | None = Field(default=None, max_length=MAX_NOTE_CHARS)
    labeled_at: datetime

    @model_validator(mode="after")
    def _consistent_header(self) -> LabelRecord:
        if self.sampled and self.source is not LabelSource.QUEUE:
            raise ValueError("only review-queue labels can be sampled")
        if self.schema_version == 1 and (
            self.action is not LabelAction.LABEL or self.source is not LabelSource.DRAWER
        ):
            raise ValueError("schema v1 labels are drawer labels")
        return self

    @model_serializer(mode="wrap")
    def _timestamp_last(self, handler: SerializerFunctionWrapHandler) -> dict[str, object]:
        data: dict[str, object] = handler(self)
        if "labeled_at" in data:
            data["labeled_at"] = data.pop("labeled_at")
        return data

    def key(self) -> tuple[str, ...]:
        """Return the labeled item's key; subclasses name the fields that form it."""
        raise NotImplementedError

    def group(self) -> tuple[str, ...]:
        """Return the stratum the item was labeled in; subclasses define it."""
        raise NotImplementedError

    @property
    def withdrawn(self) -> bool:
        """True when this entry takes the item's label back."""
        return self.action is LabelAction.WITHDRAW


class LabelStore[Record: LabelRecord]:
    """Append labels to a private JSON Lines log and read them back in write order."""

    def __init__(self, path: Path, record_type: type[Record], *, name: str = "label") -> None:
        """Configure the log location and entry type; the file is created on first append.

        ``name`` describes an entry in error messages ("Invalid {name} on line 3").
        """
        self.path = path
        self.record_type = record_type
        self.name = name
        self._lock = RLock()

    @property
    def lock(self) -> RLock:
        """Re-entrant lock held while appending; hold it to check-then-append atomically."""
        return self._lock

    def append(self, label: Record) -> None:
        """Write one label as a single durable JSON line."""
        line = label.model_dump_json() + "\n"
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8", newline="\n") as stream:
                stream.write(line)
                stream.flush()
                os.fsync(stream.fileno())

    def read(self) -> list[Record]:
        """Return every entry in write order.

        A torn final line (the process stopped mid-write) is skipped; any other invalid
        line is an error, because silently dropping labels would bias Phase 7 estimates.
        """
        with self._lock:
            if not self.path.exists():
                return []
            lines = self.path.read_text(encoding="utf-8").splitlines()
        return self.parse(lines)

    def parse(self, lines: Sequence[str]) -> list[Record]:
        """Parse log lines, skipping blanks and a torn final line."""
        labels: list[Record] = []
        for number, line in enumerate(lines, start=1):
            if not line.strip():
                continue
            try:
                labels.append(self.record_type.model_validate_json(line))
            except ValidationError as exc:
                if number == len(lines):
                    break
                raise ValueError(f"Invalid {self.name} on line {number}") from exc
        return labels

    def history(self) -> dict[tuple[str, ...], list[Record]]:
        """Return every entry per item key, oldest first."""
        return history(self.read())

    def latest(self) -> dict[tuple[str, ...], Record]:
        """Return the newest active label per item key (withdrawn items are left out)."""
        return active(self.read())


def newest[Record: LabelRecord](labels: Sequence[Record]) -> dict[tuple[str, ...], Record]:
    """Return the newest entry per item key, labels and withdrawals alike."""
    result: dict[tuple[str, ...], Record] = {}
    for label in labels:
        result[label.key()] = label
    return result


def active[Record: LabelRecord](labels: Sequence[Record]) -> dict[tuple[str, ...], Record]:
    """Return the newest entry per item key when it is a label, not a withdrawal."""
    return {key: label for key, label in newest(labels).items() if not label.withdrawn}


def history[Record: LabelRecord](labels: Sequence[Record]) -> dict[tuple[str, ...], list[Record]]:
    """Return every entry per item key, oldest first."""
    grouped: dict[tuple[str, ...], list[Record]] = {}
    for label in labels:
        grouped.setdefault(label.key(), []).append(label)
    return grouped


def clean_note(note: str | None) -> str | None:
    """Collapse whitespace in an optional note; an empty note is no note."""
    text = " ".join(note.split()) if note else ""
    return text or None


__all__ = [
    "MAX_NOTE_CHARS",
    "LabelAction",
    "LabelItem",
    "LabelRecord",
    "LabelSource",
    "LabelStore",
    "active",
    "clean_note",
    "history",
    "newest",
]
