"""Item-agnostic labeling machinery for Phase 7 accuracy estimates.

The review queue, the Scorecard and label snapshots were built for 6.3 requirement lines.
The market refocus labels postings instead (role family, seniority, skills), so the parts
that do not care what is being labeled live here:

- ``store``: the ``LabelItem`` protocol, the schema v2 ``LabelRecord`` header, and the
  append-only JSON Lines ``LabelStore``.
- ``sampling``: seeded random order within strata, and which item heads each open stratum.
- ``queue``: a review queue over ``LabelItem``s and the head check that makes a label sampled.
- ``agreement``: Beta-Binomial rates and a population-weighted rate across strata.
- ``snapshots``: freezing an append-only log by line count and SHA-256, and checking it.
"""

from labeling.agreement import GroupCount, rate, weighted_rate
from labeling.queue import build_queue, is_queue_head, public_queue, sampled_labels
from labeling.sampling import StratumProgress, sample_rank, stratified_heads
from labeling.snapshots import (
    complete_lines,
    create_snapshot,
    manifest_lines,
    matching_snapshot,
    prefix_hash,
    prefix_matches,
    read_manifests,
    snapshot_lines,
    write_json_atomic,
)
from labeling.store import LabelAction, LabelItem, LabelRecord, LabelSource, LabelStore

__all__ = [
    "GroupCount",
    "LabelAction",
    "LabelItem",
    "LabelRecord",
    "LabelSource",
    "LabelStore",
    "StratumProgress",
    "build_queue",
    "complete_lines",
    "create_snapshot",
    "is_queue_head",
    "manifest_lines",
    "matching_snapshot",
    "prefix_hash",
    "prefix_matches",
    "public_queue",
    "rate",
    "read_manifests",
    "sample_rank",
    "sampled_labels",
    "snapshot_lines",
    "stratified_heads",
    "weighted_rate",
    "write_json_atomic",
]
