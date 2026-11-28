"""Item-agnostic labeling machinery for Phase 7 accuracy estimates.

The review queue, the Scorecard and label snapshots were built for 6.3 requirement lines.
The market refocus labels postings instead (role family, seniority, skills), so the parts
that do not care what is being labeled live here:

- ``sampling``: seeded random order within strata, and which line heads each open stratum.
- ``agreement``: Beta-Binomial rates and a population-weighted rate across strata.
- ``snapshots``: freezing an append-only log by line count and SHA-256, and checking it.
"""

from labeling.agreement import GroupCount, rate, weighted_rate
from labeling.sampling import StratumProgress, sample_rank, stratified_heads
from labeling.snapshots import (
    complete_lines,
    prefix_hash,
    prefix_matches,
    read_manifests,
    write_json_atomic,
)

__all__ = [
    "GroupCount",
    "StratumProgress",
    "complete_lines",
    "prefix_hash",
    "prefix_matches",
    "rate",
    "read_manifests",
    "sample_rank",
    "stratified_heads",
    "weighted_rate",
    "write_json_atomic",
]
