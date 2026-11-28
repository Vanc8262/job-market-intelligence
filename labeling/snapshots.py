"""Snapshots of an append-only label log: a line count plus the SHA-256 of those lines.

Because the log only grows, a snapshot is its first ``log_lines`` complete lines; the
manifest stores their SHA-256 so the exact set can be re-read and checked later, and a
snapshot whose prefix no longer matches (the log was edited by hand) reads as unverified.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from collections.abc import Mapping, Sequence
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


def prefix_matches(lines: Sequence[bytes], manifest: Mapping[str, object]) -> bool:
    """Return whether the log still starts with exactly the lines a manifest froze."""
    count = manifest.get("log_lines")
    return (
        isinstance(count, int)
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
    "prefix_hash",
    "prefix_matches",
    "read_manifests",
    "write_json_atomic",
]
