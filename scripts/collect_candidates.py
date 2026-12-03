"""Run configured candidate searches through Bronze, Silver, Gold, and quality."""

# ruff: noqa: E402

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from analytics import SilverToGoldRunner, build_configured_feed
from pipeline import (
    BronzeToSilverRunner,
    CandidateCollectionRunner,
    DataQualityGateway,
    PostingLifecycleRunner,
)
from profiles.profile_source import resolve_resume_profile
from utils.config import Config
from utils.logger import configure_logging


def build_parser() -> argparse.ArgumentParser:
    """Build candidate collection command-line arguments."""
    parser = argparse.ArgumentParser(
        description="Collect configured candidate searches and evaluate quality"
    )
    parser.add_argument(
        "--query-name",
        action="append",
        dest="query_names",
        help="Configured query name; repeat to select multiple searches",
    )
    parser.add_argument(
        "--target",
        action="append",
        dest="targets",
        help="Enabled target name; repeat to select multiple targets",
    )
    parser.add_argument(
        "--limit-per-target",
        type=int,
        help="Override the profile's unique-reference cap per target",
    )
    parser.add_argument(
        "--skip-downstream",
        action="store_true",
        help="Stop after Bronze collection without rebuilding Silver and Gold",
    )
    parser.add_argument(
        "--local",
        action="store_true",
        help="Collect only local targets (laptop run); implies --skip-downstream",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run collection and, by default, all downstream quality stages."""
    args = build_parser().parse_args(argv)
    config = Config()
    configure_logging(config)
    collection = CandidateCollectionRunner().run(
        query_names=args.query_names,
        target_names=args.targets,
        per_target_limit=args.limit_per_target,
        local=args.local,
    )
    output: dict[str, object] = {"collection": collection.summary()}
    if args.skip_downstream or args.local:
        print(json.dumps(output, indent=2, sort_keys=True))
        if args.local:
            return 1 if collection.targets_failed > 0 else 0
        return 1 if collection.extraction_failure_rate > 0 else 0

    selected_targets = [outcome.target_name for outcome in collection.outcomes]
    processing = BronzeToSilverRunner().run(target_names=selected_targets)
    lifecycle = PostingLifecycleRunner().run(collection_summary=collection.summary())
    profile, source = resolve_resume_profile(config)
    gold = SilverToGoldRunner(config, resume_profile=profile, profile_source=source).run()
    # Quality runs before the feed so the manifest can carry its verdict. The gateway reads
    # Silver and collection/latest only, never gold/feed/.
    # A gateway crash must not cost the feed: record it (type name only, CI logs are public),
    # publish the feed with quality_gate null, and still fail the run.
    quality_summary: dict[str, object]
    quality_passed = True
    try:
        quality = DataQualityGateway().run(collection_summary=collection.summary())
        quality_summary = quality.summary()
        quality_passed = quality.passed
        feed_quality: dict[str, object] | None = quality_summary
    except Exception as exc:
        quality_summary = {"failures": [f"quality gate: {type(exc).__name__}"]}
        quality_passed = False
        feed_quality = None
    # The feed for job-search-agent is written on the same run, so collect.yml pushes it
    # with the rest of Gold. A feed failure fails the run like any other stage.
    try:
        feed_summary = build_configured_feed(config, quality=feed_quality).summary()
    except Exception as exc:  # the type only: a message may hold a path, and CI logs are public
        feed_summary = {"failures": [f"feed build: {type(exc).__name__}"]}
    output.update(
        {
            "processing": processing.summary(),
            "lifecycle": lifecycle.summary(),
            "gold": gold.summary(),
            "feed": feed_summary,
            "quality": quality_summary,
        }
    )
    print(json.dumps(output, indent=2, sort_keys=True))
    failed = (
        processing.failed
        or lifecycle.failures
        or gold.failed
        or feed_summary.get("failures")
        or not quality_passed
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
