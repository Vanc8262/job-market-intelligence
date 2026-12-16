"""Dry-run check of one Greenhouse, Lever, or Ashby board before it joins the census panel.

Usage:

  python scripts/check_board.py greenhouse acme --company-name "Acme"
  python scripts/check_board.py lever acme
  python scripts/check_board.py ashby acme

Downloads the whole board once, parses and normalizes every posting from that one response,
and prints JSON: ``{source, token, answers, http_status, posting_count, us_posting_count,
us_technical_posting_count, passed, reasons}``. Exits 1 when the board does not answer, has no
postings, or has no US postings. A US posting is ``processors.market.is_us_market``: a stated or
matched United States; a country filled from ``default_country`` does not count.
``us_technical_posting_count`` counts US postings whose normalized role family is one of
``technical_families`` in ``config/collection.yaml``; it is informational and never changes
``passed`` or ``reasons``. Storage and checkpoints
are throwaway temporary directories, so nothing is written to Bronze, Silver, Gold, or the
configured checkpoint directory.
"""

# ruff: noqa: E402

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

import httpx

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from extractors import AshbyExtractor, GreenhouseExtractor, LeverExtractor
from extractors.base_extractor import BaseExtractor, http_status
from processors.market import is_us_market
from processors.normalizer import JobPostingNormalizer
from storage import BronzeStorage
from utils.checkpoint import CheckpointManager
from utils.config import Config

SOURCES = ("greenhouse", "lever", "ashby")


def _build_extractor(
    source: str,
    token: str,
    company_name: str | None,
    scratch: Path,
    client: httpx.Client | None,
) -> BaseExtractor:
    common = {
        "bronze_storage": BronzeStorage(scratch / "bronze"),
        "checkpoint_manager": CheckpointManager(scratch / "checkpoints"),
        "client": client,
    }
    if source == "greenhouse":
        # A company name avoids an extra board-name request.
        return GreenhouseExtractor(token, company_name=company_name or token, **common)  # type: ignore[arg-type]
    if source == "lever":
        return LeverExtractor(token, company_name=company_name, **common)  # type: ignore[arg-type]
    if source == "ashby":
        return AshbyExtractor(token, company_name=company_name, **common)  # type: ignore[arg-type]
    raise ValueError(f"Unsupported source: {source}")


def check_board(
    source: str,
    token: str,
    company_name: str | None = None,
    *,
    client: httpx.Client | None = None,
) -> dict[str, object]:
    """Check one board and return the report dictionary."""
    result: dict[str, object] = {
        "source": source,
        "token": token,
        "answers": False,
        "http_status": None,
        "posting_count": 0,
        "us_posting_count": 0,
        "us_technical_posting_count": 0,
        "passed": False,
        "reasons": [],
    }
    reasons: list[str] = []
    with tempfile.TemporaryDirectory(prefix="jmip-check-board-") as scratch:
        extractor = _build_extractor(source, token, company_name, Path(scratch), client)
        try:
            try:
                references = extractor.search_jobs("")
            except Exception as error:  # noqa: BLE001 - any failure means the board is unusable
                result["http_status"] = http_status(error)
                reasons.append("board did not answer")
                result["reasons"] = reasons
                return result
            result["answers"] = True
            result["http_status"] = 200
            config = Config()
            technical_families = set(config.collection.technical_families)
            normalizer = JobPostingNormalizer(config)
            us_count = 0
            us_technical_count = 0
            for reference in references:
                try:
                    posting = normalizer.normalize(
                        extractor.parse_job(extractor.fetch_job(reference))
                    )
                except Exception:  # noqa: BLE001 - one unparsable posting must not hide the rest
                    continue
                if is_us_market(posting):
                    us_count += 1
                    us_technical_count += posting.position.family in technical_families
            result["posting_count"] = len(references)
            result["us_posting_count"] = us_count
            result["us_technical_posting_count"] = us_technical_count
            if not references:
                reasons.append("no postings")
            elif us_count == 0:
                reasons.append("no US postings")
        finally:
            close: Callable[[], None] | None = getattr(extractor, "close", None)
            if close is not None:
                close()
    result["passed"] = not reasons
    result["reasons"] = reasons
    return result


def build_parser() -> argparse.ArgumentParser:
    """Build command-line arguments."""
    parser = argparse.ArgumentParser(description="Dry-run check of one ATS board")
    parser.add_argument("source", choices=SOURCES)
    parser.add_argument("token", help="Board token, Lever site, or Ashby job-board name")
    parser.add_argument("--company-name", help="Company name (Greenhouse defaults to the token)")
    return parser


def main(argv: list[str] | None = None, *, client: httpx.Client | None = None) -> int:
    """Check the board, print JSON, and return 0 when it passes and 1 otherwise."""
    args = build_parser().parse_args(argv)
    report = check_board(args.source, args.token, args.company_name, client=client)
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
