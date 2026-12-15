"""Pull the latest collected data and rebuild Gold on your computer.

Collection runs in GitHub Actions and commits Bronze, Silver, and Gold to the private
data repository. On your computer, set ``JMIP_PIPELINE_DATA_DIR`` (in ``.env``) to your
clone of that repository and run:

  python scripts/sync_data.py

It discards local edits in the data clone (Gold files rebuilt here are derived outputs),
fast-forwards it to the collector's latest commit, then rebuilds the Gold market
summaries from the pulled Silver records. Nothing under
``data/private`` is read or written.

Posting labels live in the clone too (``labels/``) and are the owner's own work, so the
script refuses to reset when ``labels/`` has uncommitted changes or the clone has commits
not yet on ``origin/<branch>``: commit the labels, then ``git pull --rebase && git push``
in the clone, and run it again.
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


class SyncRefused(RuntimeError):
    """The clone holds work a reset would discard (labels or unpushed commits)."""


LABELS_FOLDER = "labels"


def _push_hint(data_root: Path) -> str:
    return (
        f"Commit and push it first: git -C {data_root} add {LABELS_FOLDER} && "
        f'git -C {data_root} commit -m "Add posting labels" && '
        f"git -C {data_root} pull --rebase && git -C {data_root} push"
    )


def update_clone(data_root: Path, branch: str) -> str:
    """Fast-forward the data clone to ``origin/<branch>`` and return the new commit line.

    Raises SyncRefused, before anything is reset, when ``labels/`` has uncommitted changes
    or the clone has commits that are not on ``origin/<branch>``.
    """
    if not (data_root / ".git").exists():
        raise RuntimeError(f"{data_root} is not a git clone of the data repository")
    if _git(data_root, "status", "--porcelain", "--untracked-files=all", "--", LABELS_FOLDER):
        raise SyncRefused(
            f"{data_root / LABELS_FOLDER} has uncommitted label changes that a reset would "
            f"discard. {_push_hint(data_root)}"
        )
    _git(data_root, "fetch", "--quiet", "origin", branch)
    ahead = int(_git(data_root, "rev-list", "--count", f"origin/{branch}..HEAD") or "0")
    if ahead > 0:
        raise SyncRefused(
            f"{data_root} has {ahead} local commit(s) not on origin/{branch} (labels "
            f"included) that a reset would discard. Push them first: git -C {data_root} "
            f"pull --rebase && git -C {data_root} push"
        )
    _git(data_root, "reset", "--quiet", "--hard", f"origin/{branch}")
    _git(data_root, "clean", "--quiet", "-fd")
    return _git(data_root, "log", "-1", "--format=%h %s")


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
            output["data_commit"] = update_clone(data_root, args.branch)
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
