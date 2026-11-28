"""Resume-side vocabulary for the Phase 6.3 application comparison.

Posting-side matching (concepts, fields of study, traits, synonyms, boilerplate) lives in
``processors/requirement_vocabulary.py`` and ``config/requirements.yaml``. This module adds
the resume evidence for each concept from ``config/comparison.yaml``: the resume terms
that show it and the degree field groups that count for it.
"""

from __future__ import annotations

from dataclasses import dataclass

from processors.requirement_vocabulary import (
    STOPWORDS,
    TOKEN,
    RequirementsVocabulary,
    phrase_pattern,
    stem,
)
from utils.config import ComparisonConfig, Config, RequirementsConfig


@dataclass(frozen=True)
class ConceptHit:
    """A resume line that shows a concept."""

    concept: str
    label: str
    term: str
    line: str


class RequirementVocabulary(RequirementsVocabulary):
    """Requirement matchers plus the resume evidence each concept needs."""

    def __init__(
        self, settings: ComparisonConfig, requirements: RequirementsConfig | None = None
    ) -> None:
        """Compile the posting vocabulary and each concept's resume terms."""
        requirements = requirements if requirements is not None else Config().requirements
        super().__init__(requirements)
        settings.check_against(requirements)
        self.settings = settings
        # Resume terms are tried in the order listed, so the strongest evidence
        # ("analysis" before "SQL" for data analysis) is quoted first.
        self._resume = {
            name: [
                pattern
                for term in concept.resume
                if (pattern := phrase_pattern([term])) is not None
            ]
            for name, concept in settings.concepts.items()
        }
        self._index_cache: dict[int, dict[str, str]] = {}

    def resume_index(self, text: str) -> dict[str, str]:
        """Return ``term_index`` for the resume text, computed once per resume."""
        key = hash(text)
        if key not in self._index_cache:
            self._index_cache[key] = self.term_index(text)
        return self._index_cache[key]

    def concept_fields(self, concept: str) -> set[str]:
        """Return the field groups whose degree shows ``concept``."""
        found = self.settings.concepts.get(concept)
        return set(found.fields) if found else set()

    def resume_evidence(self, concept: str, resume_lines: tuple[str, ...]) -> ConceptHit | None:
        """Return the first resume line that shows ``concept``, if any."""
        for pattern in self._resume.get(concept, []):
            for line in resume_lines:
                match = pattern.search(line)
                if match:
                    return ConceptHit(concept, self.label(concept), match.group(0), line[:200])
        return None


__all__ = ["STOPWORDS", "TOKEN", "ConceptHit", "RequirementVocabulary", "phrase_pattern", "stem"]
