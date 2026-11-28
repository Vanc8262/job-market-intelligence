"""Seeded, stratified random sampling for unbiased labels.

Each item's place in its stratum is a hash of the seed and the item's key. That order is
reproducible, does not depend on which other items exist, and drops new items into random
positions, so the sample stays random as the underlying data is rebuilt every day. The
head of a stratum is its first unlabeled item; a caller accepts a sampled label only for
a current head, which is what makes the label a random draw.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass


def sample_rank(seed: int, *key: str) -> str:
    """Return an item's fixed random position key within its stratum."""
    return hashlib.sha256("\0".join([str(seed), *key]).encode()).hexdigest()


@dataclass(frozen=True)
class StratumProgress:
    """How far one stratum's sample has got."""

    labeled: int
    target: int
    population: int


def stratified_heads[Group: tuple[str, ...], Item](
    pools: Mapping[Group, Sequence[Item]],
    labeled: Mapping[Group, int],
    is_labeled: Callable[[Item], bool],
    target_per_group: int,
) -> tuple[dict[Group, StratumProgress], dict[Group, Item]]:
    """Return progress for every stratum and the head item of each open one.

    ``pools`` must already be in rank order. A stratum's labeled count may include items
    no longer in its pool (labels stay valid after the item goes away). Its target is
    capped at the items it can still offer.
    """
    progress: dict[Group, StratumProgress] = {}
    heads: dict[Group, Item] = {}
    for key in sorted(set(pools) | set(labeled)):
        pool = pools.get(key, [])
        unlabeled = [item for item in pool if not is_labeled(item)]
        done = labeled.get(key, 0)
        target = min(target_per_group, done + len(unlabeled))
        if done < target:
            heads[key] = unlabeled[0]
        progress[key] = StratumProgress(labeled=done, target=target, population=len(pool))
    return progress, heads


__all__ = ["StratumProgress", "sample_rank", "stratified_heads"]
