"""Invented Gold outputs, and a config to read them, for the dashboard snapshot tests."""

from __future__ import annotations

import copy
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

from dashboard.app import MARKET_SUMMARY_PATHS, OPERATIONS_PATHS
from tests.support.targets import public_target
from utils.config import Config


def _rows(label: str, *values: tuple[str, int]) -> list[dict[str, Any]]:
    return [
        {label: name, "posting_count": count, "posting_share": count / 1000}
        for name, count in values
    ]


def _family_share(count: int, mean: float) -> dict[str, Any]:
    return {"count": count, "mean": mean, "low": mean - 0.01, "high": mean + 0.01}


def _bayesian_skill(name: str, share: float, families: dict[str, Any]) -> dict[str, Any]:
    interval = {"mean": share, "low": share - 0.01, "high": share + 0.01}
    return {"skill": name, "interval": interval, "by_family": families}


def _skill(name: str, count: int) -> dict[str, Any]:
    return {
        "skill": name,
        "posting_count": count,
        "posting_share": count / 1000,
        "explicit_count": 1,
        "inferred_count": count - 1,
        "categories": ["programming"],
    }


def pay_stats(count: int, median: float) -> dict[str, Any]:
    return {
        "posting_count": count,
        "median_annual_midpoint": median,
        "average_annual_midpoint": median + 1000,
        "annual_minimum_observed": median - 50000,
        "annual_maximum_observed": median + 50000,
    }


def synthetic_gold() -> dict[str, dict[str, Any]]:
    """Return every Gold output the builders read, keyed by relative path."""
    market = {
        "skills": {
            "coverage": {"distinct_skills": 3, "posting_share": 0.7},
            "skills": [_skill("Python", 212), _skill("SQL", 150), _skill("Rust", 20)],
            "categories": _rows("category", ("programming", 300)),
            "bayesian": {
                "credible_level": 0.9,
                "model": {"stage": "B1", "version": "1.0.0"},
                "families": [
                    {"family": "data_science", "postings": 120},
                    {"family": "software_engineering", "postings": 400},
                    {"family": "security", "postings": 40},
                    {"family": "sales", "postings": 200},
                ],
                "skills": [
                    _bayesian_skill(
                        "Python",
                        0.212,
                        {
                            "data_science": _family_share(94, 0.779),
                            "software_engineering": _family_share(120, 0.3),
                            # Higher, but too small a family for the lead.
                            "security": _family_share(39, 0.95),
                            # Higher, but not a heat family.
                            "sales": _family_share(190, 0.94),
                        },
                    ),
                    _bayesian_skill("SQL", 0.15, {"data_science": _family_share(60, 0.5)}),
                ],
            },
        },
        "titles": {
            "distinct_titles": 9,
            "titles": [
                {
                    "title": "Data Scientist",
                    "posting_count": 60,
                    "posting_share": 0.06,
                    "raw_variants": ["Data Scientist", "Data Scientist II"],
                },
                {
                    "title": "Analyst",
                    "posting_count": 40,
                    "posting_share": 0.04,
                    "raw_variants": ["Analyst"],
                },
            ],
            "families": _rows(
                "family", ("other", 400), ("software_engineering", 400), ("data_science", 120)
            ),
            "seniority": _rows("level", ("senior", 600), ("mid", 400)),
        },
        "employers": {
            "distinct_employers": 2,
            "employers": [
                {
                    "employer": name,
                    "posting_count": count,
                    "posting_share": count / 1000,
                    "remote_count": 5,
                    "salary_posting_count": 7,
                }
                for name, count in (("Example Robotics", 600), ("Sample Analytics", 400))
            ],
        },
        "locations": {
            "workplace_types": _rows(
                "workplace_type", ("onsite", 673), ("remote", 188), ("hybrid", 139)
            ),
            "regions": _rows("region", ("Texas", 300), ("Ohio", 100)),
            "cities": _rows("city", ("Austin", 200), ("Columbus", 50)),
        },
        "salaries": {
            "coverage": {
                "postings_with_salary": 124,
                "postings_without_salary": 876,
                "posting_share": 0.124,
            },
            "currencies": [{"currency": "USD", **pay_stats(124, 180000.0)}],
            "employers": [
                {"employer": "Example Robotics", **pay_stats(100, 190000.0)},
                {"employer": "Sample Analytics", **pay_stats(24, 150000.0)},
            ],
        },
        "lifecycle": {},
        "data_quality": {
            "generated_at": "2026-12-27T11:26:00+00:00",
            "passed": True,
            "metrics": [
                {
                    "name": "minimum_records",
                    "value": 1000.0,
                    "threshold": 50.0,
                    "comparison": "minimum",
                    "blocking": True,
                    "numerator": 1000,
                    "denominator": None,
                    "passed": True,
                },
                {
                    "name": "salary_coverage",
                    "value": 0.124,
                    "threshold": 0.0,
                    "comparison": "informational",
                    "blocking": False,
                    "numerator": 124,
                    "denominator": 1000,
                    "passed": True,
                },
            ],
            "decision_basis": "rules",
            # minimum_records has no Bayesian check, as in real Gold.
            "bayesian": {"checks": [{"name": "salary_coverage", "verdict": "estimate"}]},
        },
    }
    outputs = {str(MARKET_SUMMARY_PATHS[name]): payload for name, payload in market.items()}
    market["data_quality"]["collection_run_id"] = "run-1"
    outputs["feed/manifest.json"] = {
        "generated_at": "2026-12-27T11:27:00Z",
        "collection_run_id": "run-1",
        "row_count": 1100,
        "quality_gate": {"passed": True, "failed_checks": []},
    }
    operations = {
        "collection": {
            "run_id": "run-1",
            "started_at": "2026-12-27T10:17:00+00:00",
            "finished_at": "2026-12-27T11:04:00+00:00",
            "targets_attempted": 3,
            "targets_succeeded": 3,
            "targets_failed": 0,
            "targets": [
                {"target": "example-greenhouse", "outcome": "succeeded"},
                {"target": "example-lever", "outcome": "skipped: disabled"},
            ],
            "board_states": {
                "counts": {"ok": 3, "stale": 0, "suspicious": 0, "dead_candidate": 0, "dead": 0},
                "targets": {"ok": ["example-greenhouse"]},
            },
        },
        "lifecycle": {
            "collection_run_id": "run-1",
            "observed_at": "2026-12-27T11:05:00+00:00",
            "event_counts": {"discovered": 24, "removed": 10},
            "failures": [],
        },
        "manifest": {
            "generated_at": "2026-12-27T11:25:00+00:00",
            "records_analyzed": 1100,
            "market_records": 1000,
            "excluded_watchlist": 100,
            "excluded_inactive": 50,
            "excluded_dead_board": 7,
            "failures": [],
        },
    }
    for name, payload in operations.items():
        outputs[str(OPERATIONS_PATHS[name])] = payload
    return outputs


Edit = Callable[[dict[str, dict[str, Any]]], None]


def write_gold(root: Path, edit: Edit | None = None) -> Path:
    gold = copy.deepcopy(synthetic_gold())
    if edit is not None:
        edit(gold)
    for relative, payload in gold.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload), encoding="utf-8")
    return root


def gold_part(gold: dict[str, dict[str, Any]], name: str) -> dict[str, Any]:
    paths = {**MARKET_SUMMARY_PATHS, **OPERATIONS_PATHS}
    return gold[str(paths[name])]


def snapshot_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Config:
    """Return the real config with invented public targets and an empty label directory."""
    targets = tmp_path / "targets.yaml"
    targets.write_text(
        yaml.safe_dump(
            {
                "targets": [
                    public_target(
                        name="example-greenhouse",
                        source="greenhouse",
                        company_name="Example Robotics",
                        board_token="example",
                    ),
                    public_target(
                        name="example-lever",
                        source="lever",
                        company_name="Example Robotics",
                        site="example",
                    ),
                ]
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("JMIP_EXTRACTOR_TARGETS_FILE", str(targets))
    config = Config()
    monkeypatch.setattr(config.settings.paths, "labels_dir", tmp_path / "labels")
    return config
