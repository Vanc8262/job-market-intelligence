"""The item-agnostic labeling package: seeded strata, weighted agreement, log snapshots."""

from __future__ import annotations

import hashlib
from collections import Counter
from pathlib import Path

from labeling import (
    GroupCount,
    complete_lines,
    prefix_hash,
    prefix_matches,
    rate,
    read_manifests,
    sample_rank,
    stratified_heads,
    weighted_rate,
    write_json_atomic,
)
from utils.config import LabelScorecardConfig

# Postings stand in for whatever is labeled next: (job id, family, source).
POSTINGS = [
    (f"job-{n}", family, source)
    for n in range(12)
    for family, source in [
        ("software_engineering", "greenhouse"),
        ("data_science", "lever"),
    ]
]


def _pools(seed: int) -> dict[tuple[str, str], list[str]]:
    pools: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for job_id, family, source in POSTINGS:
        pools.setdefault((family, source), []).append(
            (sample_rank(seed, job_id + family), job_id + family)
        )
    return {key: [item for _, item in sorted(items)] for key, items in pools.items()}


def test_sample_rank_keeps_the_requirement_queue_order() -> None:
    """Existing queue labels stay valid: the two-part key hashes exactly as before."""
    old = hashlib.sha256(b"7\0job-1\0Python and SQL").hexdigest()

    assert sample_rank(7, "job-1", "Python and SQL") == old


def test_queue_is_seeded_and_stratified() -> None:
    first, second, other = _pools(3), _pools(3), _pools(4)

    assert first == second
    assert first != other
    progress, heads = stratified_heads(first, Counter(), lambda item: False, 5)
    assert set(heads) == {("data_science", "lever"), ("software_engineering", "greenhouse")}
    assert all(stratum.target == 5 and stratum.population == 12 for stratum in progress.values())


def test_head_moves_on_once_labeled_and_closes_at_target() -> None:
    pools = _pools(3)
    group = ("data_science", "lever")
    first_head = pools[group][0]

    _, heads = stratified_heads(pools, {group: 1}, lambda item: item == first_head, 2)
    assert heads[group] == pools[group][1]

    done = set(pools[group][:2])
    progress, heads = stratified_heads(pools, {group: 2}, lambda item: item in done, 2)
    assert group not in heads
    assert progress[group].labeled == 2


def test_target_is_capped_at_what_a_stratum_can_offer() -> None:
    progress, heads = stratified_heads({("security", "ashby"): ["only"]}, {}, lambda _: False, 10)

    assert progress[("security", "ashby")].target == 1
    assert heads[("security", "ashby")] == "only"


def test_rate_waits_for_minimum_labels() -> None:
    rules = LabelScorecardConfig(minimum_labels=5)

    assert rate(2, 4, rules) == {"agree": 2, "total": 4}
    summary = rate(8, 10, rules)
    assert summary["total"] == 10
    assert 0.0 < float(str(summary["low"])) < float(str(summary["high"])) < 1.0


def test_weighted_rate_weights_strata_by_population() -> None:
    """8/10 in a stratum of 100 and 3/5 in one of 20: the mean is near the weighted mean."""
    rules = LabelScorecardConfig(minimum_labels=5, prior=(0.5, 0.5), draws=50000, seed=1)
    result = weighted_rate(
        [GroupCount(agree=8, total=10, population=100), GroupCount(3, 5, 20)], rules
    )

    posterior_means = ((8 + 0.5) / 11, (3 + 0.5) / 6)
    expected = (100 * posterior_means[0] + 20 * posterior_means[1]) / 120
    assert abs(float(str(result["mean"])) - expected) < 0.005
    assert result["coverage"] == 1.0
    assert (result["agree"], result["total"]) == (11, 15)


def test_weighted_rate_reports_coverage_without_labels() -> None:
    result = weighted_rate(
        [GroupCount(4, 5, 30), GroupCount(0, 0, 70)], LabelScorecardConfig(minimum_labels=5)
    )

    assert result["coverage"] == 0.3
    assert result["groups_used"] == 1


def test_snapshot_hash_detects_edits(tmp_path: Path) -> None:
    log = tmp_path / "labels.jsonl"
    log.write_bytes(b'{"a": 1}\n{"b": 2}\n{"torn"')
    lines = complete_lines(log)
    assert len(lines) == 2

    folder = tmp_path / "snapshots"
    folder.mkdir()
    manifest = {"log_lines": 2, "log_sha256": prefix_hash(lines, 2)}
    write_json_atomic(folder / "one.json", manifest)
    assert prefix_matches(lines, manifest)

    # Appending keeps the snapshot valid; editing an earlier line does not.
    log.write_bytes(b'{"a": 1}\n{"b": 2}\n{"c": 3}\n')
    assert read_manifests(folder, complete_lines(log))[0]["verified"] is True
    log.write_bytes(b'{"a": 9}\n{"b": 2}\n{"c": 3}\n')
    assert read_manifests(folder, complete_lines(log))[0]["verified"] is False
