"""A review queue over any labeled item: seeded strata, the head of each, and the next one.

Items are grouped by ``group()`` and ordered within a group by ``sample_rank`` of the seed
and their ``key()``. A group's head is its first item without an active sampled label; the
queue serves the head of the least-complete open group. A caller accepts a sampled label
only when ``is_queue_head`` says the item is a current head: that check, not anything a
browser sends, is what makes the label a random draw.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping, Sequence

from labeling.sampling import sample_rank, stratified_heads
from labeling.store import LabelAction, LabelItem, LabelRecord, newest


def sampled_labels[Record: LabelRecord](
    labels: Sequence[Record],
) -> dict[tuple[str, ...], Record]:
    """Return the items whose newest entry is an active, sampled queue label."""
    return {
        key: label
        for key, label in newest(labels).items()
        if label.action is LabelAction.LABEL and label.sampled
    }


def build_queue[Item: LabelItem](
    items: Sequence[Item],
    labels: Sequence[LabelRecord],
    *,
    seed: int,
    target_per_group: int,
    group_fields: Sequence[str] | None = None,
    describe: Callable[[Item], dict[str, object]] | None = None,
) -> dict[str, object]:
    """Return group progress, the head item of each open group, and the next one to label.

    A group's sampled count includes labels on items that have since gone away: they were
    drawn at random and stay valid. A group's target is capped at the items it can offer.
    Each group row names its stratum with ``group_fields`` (e.g. ``("kind", "status")``),
    or as a ``group`` list without them; ``describe`` turns the next item into JSON. The
    ``heads`` entry is the set of head keys, for ``is_queue_head``; drop it with
    ``public_queue`` before sending the queue anywhere.
    """
    pools: dict[tuple[str, ...], list[Item]] = {}
    for item in items:
        pools.setdefault(item.group(), []).append(item)
    for pool in pools.values():
        pool.sort(key=lambda item: sample_rank(seed, *item.key()))
    sampled = sampled_labels(labels)
    labeled = Counter(label.group() for label in sampled.values())
    progress, heads = stratified_heads(
        pools, labeled, lambda item: item.key() in sampled, target_per_group
    )
    groups: list[dict[str, object]] = []
    for key, stratum in progress.items():
        named: dict[str, object] = (
            dict(zip(group_fields, key, strict=True)) if group_fields else {"group": list(key)}
        )
        groups.append(
            {
                **named,
                "labeled": stratum.labeled,
                "target": stratum.target,
                "population": stratum.population,
            }
        )
    open_groups = sorted(
        heads, key=lambda key: (labeled.get(key, 0) / max(1, target_per_group), key)
    )
    head = heads[open_groups[0]] if open_groups else None
    show = describe or _describe
    return {
        "seed": seed,
        "target_per_group": target_per_group,
        "labeled": sum(stratum.labeled for stratum in progress.values()),
        "target": sum(stratum.target for stratum in progress.values()),
        "groups": groups,
        "heads": {item.key() for item in heads.values()},
        "next": show(head) if head is not None else None,
        "complete": head is None,
    }


def is_queue_head(queue: Mapping[str, object], key: tuple[str, ...]) -> bool:
    """Return whether the item is currently first in an open group (so it may be sampled)."""
    heads = queue.get("heads")
    return isinstance(heads, set) and key in heads


def public_queue(queue: Mapping[str, object]) -> dict[str, object]:
    """Return the queue without the internal head set, ready for JSON."""
    return {key: value for key, value in queue.items() if key != "heads"}


def _describe(item: LabelItem) -> dict[str, object]:
    return {"key": list(item.key()), "group": list(item.group())}


__all__ = ["build_queue", "is_queue_head", "public_queue", "sampled_labels"]
