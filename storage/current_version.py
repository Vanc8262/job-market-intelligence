"""Record which Bronze version of a posting the source serves now.

A posting's Bronze folder holds one JSON file per version, named by its version hash.
When a fetch returns a version that is already stored (an unchanged posting, or a
revert to an older version), nothing new is written, so file times cannot say which
version is current; in CI every file also has the checkout time as its mtime. Each
folder therefore keeps a small pointer file, ``_current.txt``, holding the stem of the
version last fetched. It is rewritten only when its content would change, so an
unchanged rerun writes nothing, and it is not a ``.json`` file, so Bronze discovery never
reads it as a snapshot. Processing replays the pointed version last.
"""

from __future__ import annotations

from pathlib import Path

from storage.base import BaseStorage

CURRENT_VERSION_FILE = "_current.txt"


def is_current_version_file(path: Path) -> bool:
    """Return whether ``path`` is a pointer file rather than a Bronze snapshot."""
    return path.stem == Path(CURRENT_VERSION_FILE).stem


def read_current_version(folder: Path) -> str | None:
    """Return the version stem a posting folder points at, if it has a pointer."""
    pointer = folder / CURRENT_VERSION_FILE
    if not pointer.is_file():
        return None
    stem = pointer.read_text(encoding="utf-8").strip()
    return stem or None


def mark_current_version(storage: BaseStorage, key: str) -> Path | None:
    """Point the posting folder of ``key`` at ``key``'s version; write only on change.

    ``key`` is a Bronze storage key whose last segment is the version (the file stem).
    Returns the pointer path when it was written, ``None`` when it already pointed there.
    """
    version_path = storage.path_for(key, ".json")
    folder = version_path.parent
    if read_current_version(folder) == version_path.stem:
        return None
    folder.mkdir(parents=True, exist_ok=True)
    pointer = folder / CURRENT_VERSION_FILE
    pointer.write_text(f"{version_path.stem}\n", encoding="utf-8", newline="\n")
    return pointer


__all__ = [
    "CURRENT_VERSION_FILE",
    "is_current_version_file",
    "mark_current_version",
    "read_current_version",
]
