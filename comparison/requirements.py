"""Compatibility re-export of ``processors.requirements`` until Task 15 removes it.

Requirement line finding moved to the processors package so the market side can use it
without the resume comparison. New code imports from ``processors.requirements``.
"""

from processors.requirements import (
    Requirement,
    classify,
    content_text,
    extract_requirements,
    named_items,
    requirement_lines,
)

__all__ = [
    "Requirement",
    "classify",
    "content_text",
    "extract_requirements",
    "named_items",
    "requirement_lines",
]
