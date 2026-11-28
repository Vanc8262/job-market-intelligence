"""Leave out payload fields that change on every fetch when versioning raw records.

Some sources return fields that change with nearly every request without the posting
changing: the full page HTML (NextEra, Phenom), Workday's "Posted 3 Days Ago" text and
its list of similar jobs, Greenhouse's ``updated_at`` stamp. Hashing them would store a
new Bronze version almost every run. ``config/sources.yaml`` names them per source
(``volatile_fields``), and the version hash is taken over the payload without them. The
saved Bronze file still holds the whole payload.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping, Sequence
from typing import Any

from utils.hashing import stable_json_hash


def without_volatile(payload: Mapping[str, Any], fields: Sequence[str]) -> dict[str, Any]:
    """Return a copy of ``payload`` without the named fields.

    A field is a top-level key or a dotted path into nested objects
    (``jobPostingInfo.postedOn``). Missing fields are ignored.
    """
    result: dict[str, Any] = copy.deepcopy(dict(payload))
    for field in fields:
        *parents, leaf = field.split(".")
        node: Any = result
        for part in parents:
            node = node.get(part) if isinstance(node, dict) else None
        if isinstance(node, dict):
            node.pop(leaf, None)
    return result


def version_hash(payload: Mapping[str, Any], fields: Sequence[str]) -> str:
    """Hash the payload for Bronze versioning, ignoring the volatile fields."""
    return stable_json_hash(without_volatile(payload, fields))


def same_version(stored: object, payload: Mapping[str, Any], fields: Sequence[str]) -> bool:
    """Return whether a stored Bronze payload is the same version as ``payload``."""
    if not isinstance(stored, Mapping):
        return False
    return without_volatile(stored, fields) == without_volatile(payload, fields)
