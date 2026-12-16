"""Census cohort 2026-12-panel in extractors.yaml: valid, census-only, no repeats."""

from pathlib import Path

import yaml

from utils.config import (
    AshbyTarget,
    ExtractorTargetsConfig,
    GreenhouseTarget,
    LeverTarget,
)

ROOT = Path(__file__).resolve().parents[1]
TARGETS = ROOT / "config" / "extractors.yaml"
PANEL = "2026-12-panel"


def load(path: Path) -> ExtractorTargetsConfig:
    return ExtractorTargetsConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def token(target: object) -> tuple[str, str]:
    if isinstance(target, GreenhouseTarget):
        return ("greenhouse", target.board_token.lower())
    if isinstance(target, LeverTarget):
        return ("lever", target.site.lower())
    if isinstance(target, AshbyTarget):
        return ("ashby", target.job_board_name.lower())
    raise AssertionError(f"not a census source: {target!r}")


def test_panel_cohort_is_enabled_census_boards() -> None:
    panel = [target for target in load(TARGETS).targets if target.cohort == PANEL]

    assert len(panel) >= 150
    for target in panel:
        assert target.enabled is True
        assert target.company_name
        token(target)  # Greenhouse, Lever or Ashby only


def test_no_census_board_is_configured_twice() -> None:
    boards = [
        token(target)
        for target in load(TARGETS).targets
        if isinstance(target, GreenhouseTarget | LeverTarget | AshbyTarget)
    ]

    assert len(boards) == len(set(boards))


def test_panel_company_names_are_unique_and_not_source_labels() -> None:
    targets = load(TARGETS).targets
    names = [str(target.company_name).lower() for target in targets if target.company_name]
    panel = [str(target.company_name) for target in targets if target.cohort == PANEL]

    assert len(names) == len(set(names))
    for name in panel:
        assert not name.lower().endswith((" greenhouse", " lever", " ashby")), name
