"""Requirement-line finding and classification (processors/requirements.py), posting side only."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from models.job_posting import (
    CompanyInfo,
    DescriptionInfo,
    JobPosting,
    PositionInfo,
    PostingMetadata,
    SkillInfo,
    SourceInfo,
    SourceType,
)
from processors import JobPostingNormalizer
from processors.requirement_vocabulary import RequirementsVocabulary
from processors.requirements import extract_requirements
from tests.support.requirement_fixtures import FIXTURES, build_posting
from utils.config import Config, RequirementsBoilerplateConfig

POSTING = """About the team
We build data products for hospitals.
What you'll need
3+ years of experience with Python and SQL
Bachelor's degree in Computer Science, Statistics, or a related field
Comfort with APIs, data pipelines, and cloud infrastructure
You approach problems with curiosity
Must be graduating in December 2027 or Spring 2028
A track record of owning projects from start to finish
Nice to have
Experience with Airflow or dbt is a plus
Benefits
Generous paid time off and a 401(k) match
"""


def _posting(text: str = POSTING) -> JobPosting:
    raw = JobPosting(
        metadata=PostingMetadata(job_id="job-1"),
        source=SourceInfo(name="fixture", source_type=SourceType.ATS, external_id="job-1"),
        company=CompanyInfo(name="Example Health", normalized_name="Example Health"),
        position=PositionInfo(title="Data Engineer"),
        description=DescriptionInfo(clean_text=text),
        skills=SkillInfo(),
    )
    return JobPostingNormalizer().normalize(raw)


def _kinds(vocabulary: RequirementsVocabulary) -> list[tuple[str, bool, str]]:
    skills_in_text = JobPostingNormalizer().skills_in_text
    found = extract_requirements(_posting(), skills_in_text, vocabulary=vocabulary)
    return [(item.text, item.required, item.kind) for item in found]


def test_requirements_classify_from_requirements_yaml_alone() -> None:
    """Requirement lines need only config/requirements.yaml (posting side)."""
    kinds = _kinds(RequirementsVocabulary(Config().requirements))

    assert kinds == [
        ("3+ years of experience with Python and SQL", True, "skill"),
        (
            "Bachelor's degree in Computer Science, Statistics, or a related field",
            True,
            "degree",
        ),
        ("Comfort with APIs, data pipelines, and cloud infrastructure", True, "concept"),
        ("You approach problems with curiosity", True, "trait"),
        ("Must be graduating in December 2027 or Spring 2028", True, "graduation"),
        ("A track record of owning projects from start to finish", True, "text"),
        ("Experience with Airflow or dbt is a plus", False, "skill"),
    ]


def test_requirements_limit_comes_from_requirements_yaml() -> None:
    settings = Config().requirements.model_copy(update={"max_requirements": 2})
    skills_in_text = JobPostingNormalizer().skills_in_text

    found = extract_requirements(
        _posting(),
        skills_in_text,
        limit=settings.max_requirements,
        vocabulary=RequirementsVocabulary(settings),
    )

    assert len(found) == 2


def test_boilerplate_patterns_are_validated() -> None:
    with pytest.raises(ValueError, match="invalid boilerplate pattern"):
        RequirementsBoilerplateConfig(phrases=["(unclosed"])


GOLDEN = Path(__file__).parent / "support" / "requirement_golden.json"


def test_requirements_match_the_golden_output_on_fixtures() -> None:
    """Frozen requirement lines from the pre-lift commit (24eb5d4), with and without config.

    The "vocabulary" column was recorded with the old comparison vocabulary, which classified
    lines exactly like ``RequirementsVocabulary`` (it only added candidate evidence), so the
    posting-side vocabulary must still reproduce it.
    """
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    config = Config()
    skills_in_text = JobPostingNormalizer().skills_in_text
    vocabularies = {
        "plain": None,
        "vocabulary": RequirementsVocabulary(config.requirements),
    }
    assert set(golden) == set(FIXTURES)
    for name, (text, qualifications) in FIXTURES.items():
        job = build_posting(text, qualifications)
        for label, vocabulary in vocabularies.items():
            found = extract_requirements(job, skills_in_text, vocabulary=vocabulary)
            assert [[r.text, r.required, r.kind] for r in found] == golden[name][label], (
                name,
                label,
            )


def test_requirements_vocabulary_builds_from_config() -> None:
    config = Config().requirements
    vocabulary = RequirementsVocabulary.from_config(config)

    assert isinstance(vocabulary, RequirementsVocabulary)
    assert vocabulary.requirements is config
