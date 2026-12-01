"""Synthetic cohort metadata for extractor-target fixtures."""

from __future__ import annotations

# Every public target names a cohort with added_on, industry and size_band (utils/config.py).
COHORT_FIELDS: dict[str, object] = {
    "cohort": "2026-10-original",
    "added_on": "2026-10-21",
    "industry": "software",
    "size_band": "1k-10k",
}


def public_target(**fields: object) -> dict[str, object]:
    """Return a target mapping with synthetic cohort metadata plus the given fields."""
    return {**COHORT_FIELDS, **fields}
