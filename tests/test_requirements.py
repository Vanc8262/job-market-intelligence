"""Requirement-line finding and classification (processors/requirements.py), posting side only."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import pytest

from comparison.vocabulary import RequirementVocabulary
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
from utils.config import (
    ComparisonConcept,
    ComparisonConfig,
    Config,
    RequirementsBoilerplateConfig,
    RequirementsConcept,
    RequirementsConfig,
)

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


def test_requirements_classify_without_the_comparison_settings() -> None:
    """The market side needs requirement lines with no resume or comparison.yaml at all."""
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


def test_comparison_vocabulary_classifies_exactly_like_the_processor() -> None:
    """The 6.3 comparison's vocabulary only adds resume evidence; lines read the same."""
    config = Config()
    skills_in_text = JobPostingNormalizer().skills_in_text
    plain = extract_requirements(
        _posting(), skills_in_text, vocabulary=RequirementsVocabulary(config.requirements)
    )
    resume_side = extract_requirements(
        _posting(), skills_in_text, vocabulary=RequirementVocabulary(config.comparison)
    )

    assert [dataclasses.asdict(item) for item in plain] == [
        dataclasses.asdict(item) for item in resume_side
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


def test_comparison_concepts_must_exist_in_requirements() -> None:
    requirements = RequirementsConfig(
        fields_of_study={"computing": ["computer science"]},
        concepts={"apis": RequirementsConcept(label="APIs", posting=["API"])},
    )

    ComparisonConfig(concepts={"apis": ComparisonConcept(resume=["REST"])}).check_against(
        requirements
    )
    with pytest.raises(ValueError, match="not in requirements.yaml"):
        ComparisonConfig(concepts={"cloud": ComparisonConcept()}).check_against(requirements)
    with pytest.raises(ValueError, match="unknown field groups"):
        ComparisonConfig(concepts={"apis": ComparisonConcept(fields=["physics"])}).check_against(
            requirements
        )


GOLDEN = Path(__file__).parent / "support" / "requirement_golden.json"


def test_lifted_requirements_match_comparison_on_fixtures() -> None:
    """Frozen output of comparison.requirements at the pre-lift commit (24eb5d4)."""
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    config = Config()
    skills_in_text = JobPostingNormalizer().skills_in_text
    vocabularies = {
        "plain": None,
        "vocabulary": RequirementVocabulary(config.comparison),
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


def test_comparison_requirements_import_path_still_works() -> None:
    """comparison.requirements re-exports the lifted module until Task 15."""
    from comparison import requirements as old
    from processors import requirements as new

    for name in new.__all__:
        assert getattr(old, name) is getattr(new, name)
    assert old.extract_requirements is new.extract_requirements
