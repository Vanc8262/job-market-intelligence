"""Batch dry run of ``check_board.py`` over a candidate targets file.

Usage:

  python scripts/check_boards.py config/census/2026-12-panel-candidates.yaml --output out.json
  python scripts/check_boards.py candidates.yaml --output out.json --only acme-greenhouse

The targets file has the shape of ``config/extractors.yaml`` (a top-level ``targets:`` list)
and is validated with the same model (``ExtractorTargetsConfig``), so a malformed candidate
file fails loudly; industries must be listed in ``config/collection.yaml`` and watchlist
targets are refused (they never belong in this repo). Every Greenhouse, Lever and Ashby target
is checked, enabled or not; other sources are skipped. Boards are checked one after another
with ``--delay`` seconds between them, sharing one HTTP client.

Writes the per-target report to ``--output`` (a JSON list: name, company_name, source, token,
industry, size_band, then every ``check_board`` field) and prints a summary JSON:
``{checked, passed, failed, failed_names, total_postings, total_us_postings,
total_us_technical_postings}``. A board that raises is recorded as failed with reason
``check error: <ExceptionType>`` and the batch goes on. Exits 0 when the batch completed, even
with failed boards (it is a report), and 2 when the targets file or ``--only`` is invalid.
Nothing is written to Bronze, Silver, Gold, or the configured checkpoint directory.
"""

# ruff: noqa: E402

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import time
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import httpx
import yaml
from pydantic import ValidationError

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from utils.config import (
    WATCHLIST_COHORT,
    AshbyTarget,
    Config,
    ConfigError,
    ExtractorTarget,
    ExtractorTargetsConfig,
    GreenhouseTarget,
    LeverTarget,
    validate_target_industries,
)

CENSUS_TARGETS = (GreenhouseTarget, LeverTarget, AshbyTarget)


def _load_check_board() -> ModuleType:
    """Load the sibling ``check_board.py`` script (``scripts/`` is not a package)."""
    path = Path(__file__).resolve().with_name("check_board.py")
    spec = importlib.util.spec_from_file_location("check_board_script", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


check_board = _load_check_board()


def load_targets(path: Path) -> ExtractorTargetsConfig:
    """Read and validate a candidate targets file; raise ConfigError when it is invalid."""
    if not path.is_file():
        raise ConfigError(f"targets file not found: {path}")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"invalid YAML in {path.name}: {exc}") from None
    if not isinstance(data, dict):
        raise ConfigError(f"{path.name} must contain a mapping with a targets list")
    raw_targets = data.get("targets")
    raw_list = raw_targets if isinstance(raw_targets, list) else []
    # Refuse watchlist entries from the raw file, before validation, so a malformed one is
    # never echoed back by a validation message. Count only: never named in output.
    watchlisted = sum(
        isinstance(entry, dict) and entry.get("cohort") == WATCHLIST_COHORT for entry in raw_list
    )
    if watchlisted:
        raise ConfigError(
            f"{path.name} may not contain cohort {WATCHLIST_COHORT} targets ({watchlisted} found)"
        )
    try:
        targets = ExtractorTargetsConfig.model_validate(data)
    except ValidationError as exc:
        raise ConfigError(f"invalid targets in {path.name}: {exc}") from None
    validate_target_industries(targets, Config().collection, path.name)
    return targets


def board_token(target: GreenhouseTarget | LeverTarget | AshbyTarget) -> str:
    """Return the token ``check_board`` takes for this target."""
    if isinstance(target, GreenhouseTarget):
        return target.board_token
    if isinstance(target, LeverTarget):
        return target.site
    return target.job_board_name


def check_target(
    target: GreenhouseTarget | LeverTarget | AshbyTarget, client: httpx.Client | None
) -> dict[str, object]:
    """Check one target and return its report row; an unexpected error fails only this row."""
    token = board_token(target)
    row: dict[str, object] = {
        "name": target.name,
        "company_name": target.company_name,
        "source": target.source,
        "token": token,
        "industry": target.industry,
        "size_band": target.size_band,
    }
    try:
        result = check_board.check_board(target.source, token, target.company_name, client=client)
    except Exception as error:  # noqa: BLE001 - one broken board must not stop the batch
        result = {
            "source": target.source,
            "token": token,
            "answers": False,
            "http_status": None,
            "posting_count": 0,
            "us_posting_count": 0,
            "us_technical_posting_count": 0,
            "passed": False,
            "reasons": [f"check error: {type(error).__name__}"],
        }
    row.update(result)
    return row


def _count(row: dict[str, object], key: str) -> int:
    value = row.get(key, 0)
    return value if isinstance(value, int) else 0


def summarize(rows: list[dict[str, object]]) -> dict[str, object]:
    """Return the batch summary printed to stdout."""
    failed = [str(row["name"]) for row in rows if not row.get("passed")]
    return {
        "checked": len(rows),
        "passed": len(rows) - len(failed),
        "failed": len(failed),
        "failed_names": failed,
        "total_postings": sum(_count(row, "posting_count") for row in rows),
        "total_us_postings": sum(_count(row, "us_posting_count") for row in rows),
        "total_us_technical_postings": sum(
            _count(row, "us_technical_posting_count") for row in rows
        ),
    }


def _default_client() -> httpx.Client:
    """Return one client with the extractors' own timeout and User-Agent, shared by boards."""
    scraping = Config().settings.scraping
    return httpx.Client(
        timeout=scraping.request_timeout_seconds,
        headers={"Accept": "application/json", "User-Agent": scraping.user_agent},
        follow_redirects=True,
    )


def build_parser() -> argparse.ArgumentParser:
    """Build command-line arguments."""
    parser = argparse.ArgumentParser(description="Dry-run check of every census board in a file")
    parser.add_argument("targets_file", type=Path, help="Targets YAML shaped like extractors.yaml")
    parser.add_argument("--output", type=Path, required=True, help="Write the JSON report here")
    parser.add_argument(
        "--only", action="append", default=[], metavar="NAME", help="Check only this target"
    )
    parser.add_argument(
        "--delay", type=float, default=1.0, help="Seconds to wait between boards (default 1.0)"
    )
    return parser


def main(
    argv: list[str] | None = None,
    *,
    client: httpx.Client | None = None,
    sleep: Callable[[float], object] = time.sleep,
) -> int:
    """Check every census board, write the report, print the summary; 2 on invalid input."""
    args = build_parser().parse_args(argv)
    try:
        config = load_targets(args.targets_file)
    except ConfigError as error:
        print(json.dumps({"error": str(error)}))
        return 2
    targets: list[ExtractorTarget] = list(config.targets)
    if args.only:
        known = {target.name for target in targets}
        unknown = sorted(set(args.only) - known)
        if unknown:
            print(json.dumps({"error": f"--only names targets not in the file: {unknown}"}))
            return 2
        wanted = set(args.only)
        targets = [target for target in targets if target.name in wanted]
    census = [target for target in targets if isinstance(target, CENSUS_TARGETS)]
    owned = client is None
    shared = client or _default_client()
    rows: list[dict[str, object]] = []
    try:
        for index, target in enumerate(census):
            if index and args.delay > 0:
                sleep(args.delay)
            rows.append(check_target(target, shared))
    finally:
        if owned:
            shared.close()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summarize(rows), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
