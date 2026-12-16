"""Report on posting labels (Part E): scorecard, queue progress and log snapshots.

Usage:

  python scripts/posting_labels.py scorecard   # the scorecard as JSON
  python scripts/posting_labels.py queue       # queue progress, strata and build time
  python scripts/posting_labels.py snapshot    # freeze the label log (writes a manifest)

``scorecard`` and ``queue`` only read Silver and the label log. ``snapshot`` writes a
manifest next to the log and fails, writing nothing, when the log is missing or empty.
Output holds counts, ids and families, never posting titles or company names; the
scorecard's missed-skill list shows the skill text the labeler typed. The log lives under
``<JMIP_PIPELINE_DATA_DIR>/labels/postings.jsonl``.
"""

# ruff: noqa: E402

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any, cast

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from dashboard.posting_labels import PostingLabelService
from labeling.posting_scorecard import posting_scorecard
from labeling.postings import PostingItem, PostingLabel, posting_label_store
from labeling.queue import public_queue
from labeling.snapshots import complete_lines, create_snapshot
from labeling.store import LabelStore, active
from utils.config import Config

COMMANDS = ("scorecard", "queue", "snapshot")
SNAPSHOT_FOLDER = "snapshots"
FAMILY_NUMBERS = ("mean", "low", "high", "coverage", "agree", "total", "groups", "groups_used")


def build_parser() -> argparse.ArgumentParser:
    """Build command-line arguments."""
    parser = argparse.ArgumentParser(description="Posting label scorecard, queue and snapshots")
    parser.add_argument("command", choices=COMMANDS)
    parser.add_argument("--silver-dir", type=Path, help="Silver folder (default: configured)")
    parser.add_argument("--log", type=Path, help="Label log (default: configured)")
    return parser


def without_titles(card: dict[str, object]) -> dict[str, object]:
    """Return the scorecard with ``title`` dropped from the replay's fixed/regressed rows."""
    replay = dict(cast(dict[str, object], card["replay"]))
    for key in ("fixed", "regressed"):
        rows = cast(list[dict[str, object]], replay[key])
        replay[key] = [{k: v for k, v in row.items() if k != "title"} for row in rows]
    return {**card, "replay": replay}


def snapshot_details(
    labels: list[PostingLabel], card: dict[str, object], items: list[PostingItem]
) -> dict[str, object]:
    """Return counts and numbers behind a snapshot (no titles, companies or text).

    Holds the active label counts, the population of every ``family|source`` stratum, the
    current model versions and the overall family estimate, so a reported number can be
    checked against the pool and taxonomy it came from.
    """
    current = list(active(labels).values())
    sampled = [label for label in current if label.sampled]
    family = cast(dict[str, Any], card["family"])["overall"]
    versions = cast(dict[str, Any], card["model_versions"])["current"]
    population = Counter("|".join(item.group()) for item in items)
    return {
        "active_labels": len(current),
        "sampled_labels": len(sampled),
        "unsampled_labels": len(current) - len(sampled),
        "sampled_by_family": dict(
            sorted(Counter(label.predicted_family for label in sampled).items())
        ),
        "sampled_by_source": dict(
            sorted(Counter(label.posting_source for label in sampled).items())
        ),
        "population": len(items),
        "strata_population": dict(sorted(population.items())),
        "model_versions": versions,
        "family": {
            **{key: family.get(key) for key in FAMILY_NUMBERS},
            "publish_ready": card["publish_ready"],
        },
    }


def run(
    command: str, service: PostingLabelService, store: LabelStore[PostingLabel]
) -> dict[str, object]:
    """Return the JSON-ready result of one subcommand."""
    config = service.config
    started = time.perf_counter()
    items, invalid = service.items()
    if command == "queue":
        labels = store.read()
        queue = public_queue(service.queue(items, labels))
        queue.pop("next", None)
        groups = cast(list[dict[str, Any]], queue["groups"])
        return {
            **{key: value for key, value in queue.items() if key != "groups"},
            "population": len(items),
            "strata": len(groups),
            "groups": sorted(groups, key=lambda g: (-g["population"], g["family"], g["source"])),
            "invalid_silver": invalid,
            "build_seconds": round(time.perf_counter() - started, 3),
            "config_version": config.labels.version,
        }
    with store.lock:
        labels = store.read()
        if command == "scorecard":
            return {
                **without_titles(posting_scorecard(labels, items, config)),
                "population": len(items),
                "invalid_silver": invalid,
                "config_version": config.labels.version,
            }
        if not complete_lines(store.path):
            raise ValueError(f"No labels to snapshot: {store.path} is missing or empty")
        card = posting_scorecard(labels, items, config)
        manifest = create_snapshot(
            store.path,
            store.path.parent / SNAPSHOT_FOLDER,
            details={
                **snapshot_details(labels, card, items),
                "config_version": config.labels.version,
            },
        )
    return manifest


def main(argv: list[str] | None = None) -> int:
    """Run one subcommand and print its JSON; exit non-zero on failure."""
    args = build_parser().parse_args(argv)
    config = Config()
    store = posting_label_store(config)
    if args.log is not None:
        store.path = args.log
    service = PostingLabelService(config, silver_dir=args.silver_dir, store=store)
    try:
        result = run(args.command, service, store)
    except (OSError, ValueError) as exc:
        print(json.dumps({"error": str(exc)}, indent=2))
        return 1
    print(json.dumps(result, indent=2, sort_keys=True, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
