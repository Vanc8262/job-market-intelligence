"""Report on posting labels (Part E): scorecard, queue progress and log snapshots.

Usage:

  python scripts/posting_labels.py scorecard   # the scorecard as JSON
  python scripts/posting_labels.py queue       # queue progress, strata and build time
  python scripts/posting_labels.py snapshot    # freeze the label log (writes a manifest)

``scorecard`` and ``queue`` only read Silver and the label log. ``snapshot`` writes a
manifest next to the log. Output holds counts and ids, never posting titles, companies or
text. The log lives under ``<JMIP_PIPELINE_DATA_DIR>/labels/postings.jsonl``.
"""

# ruff: noqa: E402

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from dashboard.posting_labels import PostingLabelService
from labeling.posting_scorecard import posting_scorecard
from labeling.postings import PostingLabel, posting_label_store
from labeling.queue import public_queue
from labeling.snapshots import create_snapshot
from labeling.store import LabelStore, active
from utils.config import Config

COMMANDS = ("scorecard", "queue", "snapshot")
SNAPSHOT_FOLDER = "snapshots"


def build_parser() -> argparse.ArgumentParser:
    """Build command-line arguments."""
    parser = argparse.ArgumentParser(description="Posting label scorecard, queue and snapshots")
    parser.add_argument("command", choices=COMMANDS)
    parser.add_argument("--silver-dir", type=Path, help="Silver folder (default: configured)")
    parser.add_argument("--log", type=Path, help="Label log (default: configured)")
    return parser


def snapshot_details(labels: list[PostingLabel]) -> dict[str, object]:
    """Return summary counts of the log's active labels (no titles, companies or text)."""
    current = list(active(labels).values())
    sampled = [label for label in current if label.sampled]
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
        groups = queue["groups"]
        assert isinstance(groups, list)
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
                **posting_scorecard(labels, items, config),
                "population": len(items),
                "invalid_silver": invalid,
                "config_version": config.labels.version,
            }
        manifest = create_snapshot(
            store.path,
            store.path.parent / SNAPSHOT_FOLDER,
            details={**snapshot_details(labels), "config_version": config.labels.version},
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
