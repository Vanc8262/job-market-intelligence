"""Snapshots of an append-only label log: a line count plus the SHA-256 of those lines.

Because the log only grows, a snapshot is its first ``log_lines`` complete lines; the
manifest stores their SHA-256 so the exact set can be re-read and checked later, and a
snapshot whose prefix no longer matches (the log was edited by hand) reads as unverified.
A manifest holds counts and hashes plus whatever item-agnostic summary the caller adds,
never the labeled text itself.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path


def complete_lines(path: Path) -> list[bytes]:
    """Return a log's complete lines (a torn final line is not part of any snapshot)."""
    if not path.exists():
        return []
    data = path.read_bytes()
    end = data.rfind(b"\n")
    return data[: end + 1].splitlines(keepends=True) if end >= 0 else []


def prefix_hash(lines: Sequence[bytes], count: int) -> str:
    """Return the SHA-256 of a log's first ``count`` lines."""
    digest = hashlib.sha256()
    for line in lines[:count]:
        digest.update(line)
    return digest.hexdigest()


def manifest_lines(manifest: Mapping[str, object]) -> int | None:
    """Return how many log lines a manifest froze, or None when it does not say."""
    count = manifest.get("log_lines")
    return count if isinstance(count, int) and not isinstance(count, bool) else None


def prefix_matches(lines: Sequence[bytes], manifest: Mapping[str, object]) -> bool:
    """Return whether the log still starts with exactly the lines a manifest froze."""
    count = manifest_lines(manifest)
    return (
        count is not None
        and count <= len(lines)
        and prefix_hash(lines, count) == manifest.get("log_sha256")
    )


def read_manifests(folder: Path, lines: Sequence[bytes]) -> list[dict[str, object]]:
    """Return the snapshot manifests in ``folder``, newest first, checked against ``lines``."""
    if not folder.is_dir():
        return []
    manifests: list[dict[str, object]] = []
    for path in sorted(folder.glob("*.json"), reverse=True):
        try:
            manifest = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(manifest, dict):
            continue
        manifest["verified"] = prefix_matches(lines, manifest)
        manifests.append(manifest)
    return manifests


def matching_snapshot(path: Path, folder: Path) -> dict[str, object] | None:
    """Return the saved snapshot of exactly the log as it is now, if there is one."""
    lines = complete_lines(path)
    digest = prefix_hash(lines, len(lines))
    return next(
        (item for item in read_manifests(folder, lines) if item.get("log_sha256") == digest),
        None,
    )


def create_snapshot(
    path: Path,
    folder: Path,
    *,
    details: Mapping[str, object] | None = None,
    now: datetime | None = None,
) -> dict[str, object]:
    """Freeze the log at ``path`` as a manifest in ``folder`` and return the manifest.

    The manifest names the snapshot by time and hash, records the line count and SHA-256,
    and adds ``details`` (summary counts the caller computed from the same lines). Saving
    again without new lines returns the existing snapshot instead of writing a copy.
    Callers that append concurrently should hold the log's lock around this call.
    """
    existing = matching_snapshot(path, folder)
    if existing is not None:
        return existing
    lines = complete_lines(path)
    digest = prefix_hash(lines, len(lines))
    created = now or datetime.now(UTC)
    manifest: dict[str, object] = {
        "snapshot_id": f"{created:%Y%m%d-%H%M%S}-{digest[:12]}",
        "created_at": created.isoformat(),
        "log_lines": len(lines),
        "log_sha256": digest,
        **(details or {}),
    }
    folder.mkdir(parents=True, exist_ok=True)
    write_json_atomic(folder / f"{manifest['snapshot_id']}.json", manifest)
    return manifest


def snapshot_lines(path: Path, manifest: Mapping[str, object]) -> list[bytes]:
    """Return the log lines a snapshot froze, or raise if the log no longer matches it."""
    lines = complete_lines(path)
    count = manifest_lines(manifest)
    if count is None or not prefix_matches(lines, manifest):
        raise ValueError("The label log no longer matches this snapshot")
    return lines[:count]


def write_json_atomic(path: Path, payload: Mapping[str, object]) -> None:
    """Write a JSON document by replacing the file, so readers never see half of it."""
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, indent=2, sort_keys=True)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


__all__ = [
    "complete_lines",
    "create_snapshot",
    "manifest_lines",
    "matching_snapshot",
    "prefix_hash",
    "prefix_matches",
    "read_manifests",
    "snapshot_lines",
    "write_json_atomic",
]
