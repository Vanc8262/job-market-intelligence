"""The item-agnostic labeling package: store, seeded queue, weighted agreement, snapshots."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from labeling import (
    GroupCount,
    LabelAction,
    LabelRecord,
    LabelSource,
    LabelStore,
    build_queue,
    complete_lines,
    create_snapshot,
    is_queue_head,
    prefix_hash,
    prefix_matches,
    public_queue,
    rate,
    read_manifests,
    sample_rank,
    snapshot_lines,
    stratified_heads,
    weighted_rate,
    write_json_atomic,
)
from utils.config import LabelScorecardConfig

WHEN = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)


@dataclass(frozen=True)
class ToyPosting:
    """A posting as Part E will label it: keyed by job id, sampled by family and source."""

    job_id: str
    family: str
    source: str

    def key(self) -> tuple[str, ...]:
        return (self.job_id,)

    def group(self) -> tuple[str, ...]:
        return (self.family, self.source)


class ToyLabel(LabelRecord):
    """A posting label: the schema v2 header plus the posting's fields."""

    job_id: str
    family: str
    source_name: str
    verdict: str | None = None

    def key(self) -> tuple[str, ...]:
        return (self.job_id,)

    def group(self) -> tuple[str, ...]:
        return (self.family, self.source_name)


def _toy_label(posting: ToyPosting, **header: object) -> ToyLabel:
    fields: dict[str, object] = {
        "job_id": posting.job_id,
        "family": posting.family,
        "source_name": posting.source,
        "verdict": "correct",
        "labeled_at": WHEN,
        **header,
    }
    return ToyLabel.model_validate(fields)


TOY_FAMILIES = [("software_engineering", "greenhouse"), ("data_science", "lever")]
TOY_POSTINGS = [ToyPosting(f"job-{n}", *TOY_FAMILIES[n % 2]) for n in range(12)]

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


def test_weighted_agreement_matches_hand_computation() -> None:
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


def test_only_group_head_is_accepted() -> None:
    queue = build_queue(TOY_POSTINGS, [], seed=3, target_per_group=2)
    head = queue["next"]
    assert isinstance(head, dict)
    group = ("software_engineering", "greenhouse")
    pool = sorted(
        (p for p in TOY_POSTINGS if p.group() == group),
        key=lambda p: sample_rank(3, *p.key()),
    )
    assert is_queue_head(queue, pool[0].key())
    assert not is_queue_head(queue, pool[1].key())
    assert "heads" not in public_queue(queue)

    # Once the head carries a sampled label, the next item in its group becomes the head.
    labeled = [_toy_label(pool[0], source=LabelSource.QUEUE, sampled=True, sample_seed=3)]
    queue = build_queue(TOY_POSTINGS, labeled, seed=3, target_per_group=2)
    assert not is_queue_head(queue, pool[0].key())
    assert is_queue_head(queue, pool[1].key())
    rows = {tuple(row["group"]): row for row in queue["groups"]}  # type: ignore[attr-defined]
    assert rows[group]["labeled"] == 1
    assert rows[group]["population"] == 6
    # A drawer label is not a random draw, so it does not move the head.
    drawer = [_toy_label(pool[0])]
    assert is_queue_head(
        build_queue(TOY_POSTINGS, drawer, seed=3, target_per_group=2), pool[0].key()
    )


def test_store_round_trips_labels_and_withdrawals(tmp_path: Path) -> None:
    store = LabelStore(tmp_path / "labels" / "postings.jsonl", ToyLabel, name="posting label")
    first, second = TOY_POSTINGS[0], TOY_POSTINGS[1]
    label = _toy_label(first, note="family looks right")
    store.append(label)
    store.append(_toy_label(second))
    store.append(_toy_label(first, action=LabelAction.WITHDRAW, verdict=None))

    entries = store.read()
    assert entries[0] == label
    assert [entry.withdrawn for entry in entries] == [False, False, True]
    assert set(store.latest()) == {second.key()}
    assert [len(v) for v in store.history().values()] == [2, 1]
    # The item's fields sit between the header and the timestamp, as in existing logs.
    keys = list(json.loads(store.path.read_text(encoding="utf-8").splitlines()[0]))
    assert keys[:6] == ["schema_version", "action", "source", "sampled", "sample_seed", "note"]
    assert keys[-1] == "labeled_at"

    with store.path.open("a", encoding="utf-8") as stream:
        stream.write('{"schema_version": 2, "job_id": "job-9", "fam')
    assert len(store.read()) == 3
    store.path.write_text('{"broken": true}\n' + store.path.read_text(), encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid posting label on line 1"):
        store.read()


def test_schema_v1_lines_read_as_drawer_labels(tmp_path: Path) -> None:
    path = tmp_path / "postings.jsonl"
    path.write_text(
        '{"schema_version": 1, "job_id": "job-1", "family": "data_science",'
        ' "source_name": "lever", "verdict": "correct", "labeled_at": "2026-11-01T12:00:00Z"}\n',
        encoding="utf-8",
    )
    (entry,) = LabelStore(path, ToyLabel).read()

    assert (entry.action, entry.source, entry.sampled) == (
        LabelAction.LABEL,
        LabelSource.DRAWER,
        False,
    )
    with pytest.raises(ValidationError, match="v1"):
        _toy_label(TOY_POSTINGS[0], schema_version=1, source=LabelSource.QUEUE)
    with pytest.raises(ValidationError, match="sampled"):
        _toy_label(TOY_POSTINGS[0], sampled=True)


def test_create_snapshot_writes_a_manifest_that_verifies(tmp_path: Path) -> None:
    store = LabelStore(tmp_path / "postings.jsonl", ToyLabel)
    for posting in TOY_POSTINGS[:3]:
        store.append(_toy_label(posting))
    folder = tmp_path / "snapshots"

    manifest = create_snapshot(store.path, folder, details={"active_labels": 3}, now=WHEN)
    assert manifest["log_lines"] == 3
    assert manifest["active_labels"] == 3
    assert str(manifest["snapshot_id"]).startswith("20261101-120000-")
    (saved,) = read_manifests(folder, complete_lines(store.path))
    assert saved["verified"] is True
    assert saved["log_sha256"] == manifest["log_sha256"]
    # Saving again without new lines returns the same snapshot instead of a copy.
    assert create_snapshot(store.path, folder)["snapshot_id"] == manifest["snapshot_id"]
    assert len(list(folder.glob("*.json"))) == 1

    store.append(_toy_label(TOY_POSTINGS[3]))
    frozen = snapshot_lines(store.path, manifest)
    assert store.parse([line.decode() for line in frozen]) == store.read()[:3]
    store.path.write_text("\n".join(store.path.read_text().splitlines()[1:]) + "\n")
    with pytest.raises(ValueError, match="no longer matches"):
        snapshot_lines(store.path, manifest)
