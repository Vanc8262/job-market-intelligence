"""Write snapshot.json for the Cloudflare dashboard from Gold.

Usage:

  python scripts/export_dashboard_snapshot.py --out snapshot.json
  python scripts/export_dashboard_snapshot.py --out PATH --schema-out PATH --gold-root PATH \
      --run-id ID --run-url URL --jmip-commit SHA --data-commit SHA

Prints one JSON object. Exit 0 when ``--out`` was written: at least one section was built
from Gold, and any missing section shows on the page as Not available. Exit 1 with
``{"error": ...}`` and no new ``--out`` when no section could be built from Gold (Project,
which reads no Gold, does not count) or on any other failure. ``--schema-out`` is written
first, so a failed schema write leaves no new snapshot.
See docs/design/2026-12-27-cloudflare-dashboard-design.md.
"""

# ruff: noqa: E402

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from dashboard.app import configured_gold_root
from dashboard.snapshot.export import build_snapshot, describe_error, serialize
from dashboard.snapshot.fixtures import schema_text
from dashboard.snapshot.models import SECTION_NAMES, BuildInfo
from dashboard.snapshot.sections import SnapshotInputError
from utils.config import Config


def build_parser() -> argparse.ArgumentParser:
    """Build command-line arguments for the snapshot export."""
    parser = argparse.ArgumentParser(description="Write the dashboard's snapshot.json from Gold")
    parser.add_argument("--out", type=Path, required=True, help="Where to write snapshot.json")
    parser.add_argument("--schema-out", type=Path, help="Also write the JSON Schema here")
    parser.add_argument("--gold-root", type=Path, help="Gold folder (default: from settings)")
    parser.add_argument("--run-id", help="Workflow run that builds the snapshot")
    parser.add_argument("--run-url", help="Link to that run (needed with --run-id)")
    parser.add_argument("--jmip-commit", help="Commit of JMIP the snapshot was built with")
    parser.add_argument("--data-commit", help="Commit of jmip-data the snapshot was built from")
    return parser


def _build_info(args: argparse.Namespace) -> BuildInfo | None:
    if args.run_id is None:
        return None
    if args.run_url is None:
        raise SnapshotInputError("--run-id needs --run-url")
    return BuildInfo(
        run_id=args.run_id,
        run_url=args.run_url,
        jmip_commit=args.jmip_commit,
        data_commit=args.data_commit,
    )


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def main(argv: list[str] | None = None) -> int:
    """Export the snapshot and print a JSON summary."""
    args = build_parser().parse_args(argv)
    gold_root = args.gold_root or Path()
    try:
        built_by = _build_info(args)
        gold_root = args.gold_root or configured_gold_root()
        snapshot = build_snapshot(gold_root, Config(), datetime.now(UTC), built_by)
        built = [name for name in SECTION_NAMES if getattr(snapshot, name) is not None]
        # Project needs no Gold, so it builds even from a wrong --gold-root.
        if not set(built) - {"project"}:
            raise SnapshotInputError(
                "No section could be built from the Gold folder; no snapshot was written."
            )
        text = serialize(snapshot)
        if args.schema_out is not None:
            _write(args.schema_out, schema_text())
        _write(args.out, text)
    except Exception as exc:  # every failure is reported as JSON with exit 1
        # The workflow log is public: describe_error withholds text that may quote data.
        print(json.dumps({"error": describe_error(exc, gold_root)}))
        return 1
    summary = {
        "out": str(args.out),
        "bytes": len(text.encode("utf-8")),
        "sections_built": built,
        "sections_missing": [name for name in SECTION_NAMES if name not in built],
        "issues": len(snapshot.issues),
        "pipeline_status": None if snapshot.pipeline is None else snapshot.pipeline.status,
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
