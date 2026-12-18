"""Run configured candidate searches through Bronze, Silver, Gold, and quality."""

# ruff: noqa: E402

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Mapping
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
from utils.config import Config, watchlist_label
from utils.logger import configure_logging, log_event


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


def local_target_names(summary: Mapping[str, object] | None) -> list[str]:
    """Return the target names of a pending local collection summary, in order."""
    if summary is None:
        return []
    targets = summary.get("targets")
    if not isinstance(targets, list):
        return []
    names: list[str] = []
    for item in targets:
        if isinstance(item, dict) and isinstance(item.get("target"), str) and item["target"]:
            if item["target"] not in names:
                names.append(item["target"])
    return names


def configured_local_summary(
    summary: Mapping[str, object], configured_names: list[str]
) -> tuple[dict[str, object], list[str]]:
    """Keep only targets still configured; return the summary and labels of dropped ones.

    A target removed or renamed in the watchlist after the laptop run is unknown to this run:
    processing would reject it and lifecycle has no Silver for it. Its outcome is dropped and
    named only by its ``watchlist#<hash>`` label (local targets are watchlist-only).
    """
    configured = {name.casefold() for name in configured_names}
    targets = summary.get("targets")
    kept: list[object] = []
    dropped: set[str] = set()
    for item in targets if isinstance(targets, list) else []:
        name = item.get("target") if isinstance(item, dict) else None
        if isinstance(name, str) and name.casefold() in configured:
            kept.append(item)
        elif isinstance(name, str) and name:
            dropped.add(watchlist_label(name))
    return {**summary, "targets": kept}, sorted(dropped)


_LOCAL_TARGET_DROPPED = {"discovered_references", "observations", "queries", "error"}
_LOCAL_NAME_LISTS = {
    "disabled_targets",
    "probed_targets",
    "budget_skipped_targets",
    "deferred_targets",
    "local_targets",
}


def redacted_local_summary(
    summary: Mapping[str, object], log_name: Callable[[str], str]
) -> dict[str, object]:
    """Return the console form of a local collection summary: counts and labels only.

    The laptop task's transcript is a log, and local targets are watchlist employers, so the
    printed summary names each only by its ``log_name`` label and carries no references,
    observations, queries or error text. The saved ``collection/local/latest`` stays complete
    because lifecycle needs it.
    """
    redacted: dict[str, object] = {}
    for key, value in summary.items():
        if key == "targets" and isinstance(value, list):
            redacted[key] = [
                {
                    **{k: v for k, v in item.items() if k not in _LOCAL_TARGET_DROPPED},
                    "target": log_name(str(item.get("target", ""))),
                    "had_error": bool(item.get("error")),
                }
                for item in value
                if isinstance(item, dict)
            ]
        elif key in _LOCAL_NAME_LISTS and isinstance(value, list):
            redacted[key] = [log_name(str(name)) for name in value]
        elif key == "board_states" and isinstance(value, dict):
            # The run already names targets by log name here; mapping again keeps it so.
            counts, named = value.get("counts"), value.get("targets")
            revived = value.get("revived")
            redacted[key] = {
                "counts": dict(counts) if isinstance(counts, dict) else {},
                "targets": {
                    state: [log_name(str(name)) for name in names]
                    for state, names in (named.items() if isinstance(named, dict) else [])
                    if isinstance(names, list)
                },
                "revived": [
                    log_name(str(name)) for name in (revived if isinstance(revived, list) else [])
                ],
            }
        elif isinstance(value, dict):
            redacted[key] = {k: v for k, v in value.items() if not isinstance(v, (dict, list))}
        elif not isinstance(value, list):
            redacted[key] = value
    return redacted


def main(argv: list[str] | None = None) -> int:
    """Run collection and, by default, all downstream quality stages."""
    args = build_parser().parse_args(argv)
    config = Config()
    configure_logging(config)
    collection_runner = CandidateCollectionRunner()
    collection = collection_runner.run(
        query_names=args.query_names,
        target_names=args.targets,
        per_target_limit=args.limit_per_target,
        local=args.local,
    )
    output: dict[str, object] = {"collection": collection.summary()}
    if args.skip_downstream or args.local:
        if args.local:
            output = {
                "collection": redacted_local_summary(
                    collection.summary(), collection_runner.registry.log_name
                )
            }
        print(json.dumps(output, indent=2, sort_keys=True))
        if args.local:
            return 1 if collection.targets_failed > 0 else 0
        return 1 if collection.extraction_failure_rate > 0 else 0

    selected_targets = [outcome.target_name for outcome in collection.outcomes]
    lifecycle_runner = PostingLifecycleRunner()
    processing_runner = BronzeToSilverRunner()
    # The laptop's local run (--local) leaves its summary for this run to apply, once: its
    # targets are processed here, and lifecycle applies it after the GitHub summary.
    pending_local = lifecycle_runner.pending_local_summary()
    unconfigured_local: list[str] = []
    if pending_local is not None:
        pending_local, unconfigured_local = configured_local_summary(
            pending_local, processing_runner.registry.configured_names
        )
        if unconfigured_local:
            log_event(
                "WARNING",
                "Local summary names {count} targets this run does not configure",
                component="candidate_collection",
                event="local_targets_unconfigured",
                count=len(unconfigured_local),
                targets=unconfigured_local,
            )
    for name in local_target_names(pending_local):
        if name not in selected_targets:
            selected_targets.append(name)
    processing = processing_runner.run(target_names=selected_targets)
    lifecycle = lifecycle_runner.run(collection_summary=collection.summary())
    local_lifecycle_summary: dict[str, object] | None = None
    local_lifecycle_failed = False
    if pending_local is not None:
        # Like the quality gate, a crash is recorded (type name only) and fails the run, but
        # Gold and the feed are still built.
        try:
            local_lifecycle = lifecycle_runner.run(collection_summary=pending_local, local=True)
            local_lifecycle_summary = {
                **local_lifecycle.summary(),
                "unconfigured_targets": unconfigured_local,
            }
            local_lifecycle_failed = bool(local_lifecycle.failures)
        except Exception as exc:
            local_lifecycle_summary = {"failures": [f"local lifecycle: {type(exc).__name__}"]}
            local_lifecycle_failed = True
    gold = SilverToGoldRunner(config).run()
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
            "local_lifecycle": local_lifecycle_summary,
            "gold": gold.summary(),
            "feed": feed_summary,
            "quality": quality_summary,
        }
    )
    print(json.dumps(output, indent=2, sort_keys=True))
    failed = (
        processing.failed
        or lifecycle.failures
        or local_lifecycle_failed
        or gold.failed
        or feed_summary.get("failures")
        or not quality_passed
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
