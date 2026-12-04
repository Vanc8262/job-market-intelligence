"""Pull the latest collected data and rebuild Gold on your computer.

Collection runs in GitHub Actions and commits Bronze, Silver, and Gold to the private
data repository. On your computer, set ``JMIP_PIPELINE_DATA_DIR`` (in ``.env``) to your
clone of that repository and run:

  python scripts/sync_data.py

It discards local edits in the data clone (Gold files rebuilt here are derived outputs),
fast-forwards it to the collector's latest commit, then rebuilds the Gold market
summaries and the current-postings mart from the pulled Silver records. Nothing under
``data/private`` is read or written.
"""

# ruff: noqa: E402

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from analytics import SilverToGoldRunner
from utils.config import Config
from utils.logger import configure_logging


def _git(data_root: Path, *args: str) -> str:
    git = shutil.which("git")
    if git is None:
        raise RuntimeError("git is not installed or not on PATH")
    result = subprocess.run(  # noqa: S603
        [git, "-C", str(data_root), *args],
        check=True,
        capture_output=True,
        text=True,
        timeout=600,
    )
    return result.stdout.strip()


def build_parser() -> argparse.ArgumentParser:
    """Build command-line arguments for syncing collected data."""
    parser = argparse.ArgumentParser(description="Pull collected data and rebuild Gold")
    parser.add_argument("--branch", default="main", help="Data repository branch")
    parser.add_argument("--skip-pull", action="store_true", help="Only rebuild Gold")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Update the data clone, then rebuild Gold."""
    args = build_parser().parse_args(argv)
    config = Config()
    configure_logging(config)
    if not os.getenv("JMIP_PIPELINE_DATA_DIR", "").strip():
        print(
            json.dumps(
                {
                    "error": "Set JMIP_PIPELINE_DATA_DIR in .env to your jmip-data clone "
                    "(for example JMIP_PIPELINE_DATA_DIR=../jmip-data)."
                }
            )
        )
        return 1
    data_root = Path(config.settings.paths.gold_dir).parent
    output: dict[str, object] = {"data_dir": str(data_root)}
    try:
        if not args.skip_pull:
            if not (data_root / ".git").exists():
                raise RuntimeError(f"{data_root} is not a git clone of the data repository")
            _git(data_root, "fetch", "--quiet", "origin", args.branch)
            _git(data_root, "reset", "--quiet", "--hard", f"origin/{args.branch}")
            _git(data_root, "clean", "--quiet", "-fd")
            output["data_commit"] = _git(data_root, "log", "-1", "--format=%h %s")
    except (RuntimeError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        detail = getattr(exc, "stderr", None) or str(exc)
        print(json.dumps({**output, "error": str(detail).strip()}, indent=2))
        return 1
    gold = SilverToGoldRunner(config).run()
    output["gold"] = gold.summary()
    print(json.dumps(output, indent=2, sort_keys=True, default=str))
    return 1 if gold.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
