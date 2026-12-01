"""Build the versioned posting feed (`gold/feed/`) for job-search-agent from Silver."""

# ruff: noqa: E402

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from analytics import build_configured_feed
from utils.config import Config
from utils.logger import configure_logging


def build_parser() -> argparse.ArgumentParser:
    """Build command-line arguments for the feed build."""
    return argparse.ArgumentParser(
        description="Write gold/feed/ (posting lines, schema, manifest, changelog) from Silver"
    )


def main(argv: list[str] | None = None) -> int:
    """Build the feed and print a JSON summary; exit 1 when anything failed."""
    build_parser().parse_args(argv)
    config = Config()
    configure_logging(config)
    result = build_configured_feed(config)
    print(json.dumps(result.summary(), indent=2, sort_keys=True))
    return 1 if result.failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
