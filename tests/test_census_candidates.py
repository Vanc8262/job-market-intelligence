"""The 2026-12-panel candidate list is valid, disabled, and separate from current targets."""

from pathlib import Path

import yaml

from utils.config import (
    AshbyTarget,
    Config,
    ExtractorTargetsConfig,
    GreenhouseTarget,
    LeverTarget,
    validate_target_industries,
)

ROOT = Path(__file__).resolve().parents[1]
CANDIDATES = ROOT / "config" / "census" / "2026-12-panel-candidates.yaml"
CURRENT = ROOT / "config" / "extractors.yaml"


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


def test_candidates_are_disabled_census_boards_in_the_panel_cohort() -> None:
    candidates = load(CANDIDATES)
    validate_target_industries(candidates, Config().collection, CANDIDATES.name)

    assert len(candidates.targets) >= 150
    for target in candidates.targets:
        assert target.cohort == "2026-12-panel"
        assert target.enabled is False
        assert target.company_name
        token(target)  # Greenhouse, Lever or Ashby only


def test_candidates_do_not_repeat_current_targets_or_each_other() -> None:
    candidates = [token(target) for target in load(CANDIDATES).targets]
    current = {
        token(target)
        for target in load(CURRENT).targets
        if isinstance(target, GreenhouseTarget | LeverTarget | AshbyTarget)
    }

    assert len(candidates) == len(set(candidates))
    assert not current & set(candidates)


def test_candidate_company_names_are_unique_and_not_source_labels() -> None:
    names = [str(target.company_name) for target in load(CANDIDATES).targets]

    assert len(names) == len({name.lower() for name in names})
    for name in names:
        assert not name.lower().endswith((" greenhouse", " lever", " ashby")), name
