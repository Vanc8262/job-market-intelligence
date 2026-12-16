"""Posting items and label records: what the owner sees and what a posting label stores.

A ``PostingItem`` is a Silver posting as the queue serves it: the model's predictions
(family, seniority, country, skills) next to the posting text the owner needs to judge
them. A ``PostingLabel`` is one entry of the append-only log: the item snapshot as the
server saw it (never what the browser sends), the model versions that made the
predictions, and the owner's answers to four questions (family, seniority, skills,
country).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from labeling.store import LabelRecord, LabelSource, LabelStore, clean_note
from models.job_posting import JobPosting, PostingStatus
from processors.market import is_us_market
from utils.config import Config

EXCERPT_CHARS = 1500
MAX_MISSED_SKILLS = 20
MAX_MISSED_SKILL_CHARS = 60
MAX_COUNTRY_CHARS = 80
NO_SENIORITY = "none"
DEFAULT_FALLBACK_FAMILY = "other"

Seniority = Literal["correct", "wrong", "unclear"]


@dataclass(frozen=True)
class ModelVersions:
    """The configs behind a prediction, so a label can be replayed against newer ones."""

    titles_version: str
    locations_version: str
    skills_sha: str


def model_versions(config: Config) -> ModelVersions:
    """Return the titles and locations versions and a short hash of the skills config.

    ``skills.yaml`` has no version field, so its identity is the first 12 hex characters of
    the SHA-256 of its canonical (sorted-key) JSON dump.
    """
    dump = json.dumps(config.skills.model_dump(mode="json"), sort_keys=True)
    return ModelVersions(
        titles_version=config.titles.version,
        locations_version=config.locations.version,
        skills_sha=hashlib.sha256(dump.encode("utf-8")).hexdigest()[:12],
    )


def is_label_population(posting: JobPosting) -> bool:
    """Return whether a posting may be drawn for labeling.

    Mirrors the market filter Gold uses (active, not duplicate, expired or removed, not a
    watchlist employer) and keeps only postings known to be in the US market.
    """
    metadata = posting.metadata
    return (
        metadata.is_active
        and metadata.status
        not in {PostingStatus.DUPLICATE, PostingStatus.EXPIRED, PostingStatus.REMOVED}
        and not metadata.watchlist
        and is_us_market(posting)
    )


def _unique(values: Iterable[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(values))


def _location_text(posting: JobPosting) -> str:
    location = posting.location
    if location.raw:
        return location.raw
    return ", ".join(part for part in (location.city, location.region, location.country) if part)


@dataclass(frozen=True)
class PostingItem:
    """A posting as the label queue serves it: predictions plus the text to judge them."""

    job_id: str
    content_hash: str | None
    source: str
    company: str
    title: str
    predicted_family: str
    predicted_seniority: str | None
    predicted_country: str | None
    predicted_skills: tuple[str, ...]
    titles_version: str
    locations_version: str
    skills_sha: str
    url: str | None
    location: str
    description_excerpt: str

    @classmethod
    def from_posting(
        cls, posting: JobPosting, versions: ModelVersions, fallback_family: str
    ) -> PostingItem:
        """Snapshot a posting; a missing family reads as ``fallback_family``."""
        url = posting.source.url or posting.raw.raw_url
        text = posting.description.clean_text or posting.description.raw_text or ""
        return cls(
            job_id=posting.metadata.job_id,
            content_hash=posting.metadata.content_hash,
            source=posting.source.name,
            company=posting.company.name,
            title=posting.position.title,
            predicted_family=posting.position.family or fallback_family,
            predicted_seniority=posting.position.seniority,
            predicted_country=posting.location.country,
            # Explicit then inferred, as the Gold skill shares count them.
            predicted_skills=_unique([*posting.skills.explicit, *posting.skills.inferred]),
            titles_version=versions.titles_version,
            locations_version=versions.locations_version,
            skills_sha=versions.skills_sha,
            url=str(url) if url else None,
            location=_location_text(posting),
            description_excerpt=" ".join(text.split())[:EXCERPT_CHARS],
        )

    def key(self) -> tuple[str, ...]:
        """Return what identifies the posting across rebuilds."""
        return (self.job_id,)

    def group(self) -> tuple[str, ...]:
        """Return the stratum: predicted family by source."""
        return (self.predicted_family, self.source)


def posting_items(postings: Iterable[JobPosting], config: Config) -> list[PostingItem]:
    """Return the label population as items, in input order."""
    versions = model_versions(config)
    fallback = config.titles.fallback_family or DEFAULT_FALLBACK_FAMILY
    return [
        PostingItem.from_posting(posting, versions, fallback)
        for posting in postings
        if is_label_population(posting)
    ]


def clean_missed_skills(values: Iterable[str]) -> list[str]:
    """Trim, collapse, drop blanks and case-insensitive repeats; cap length and count."""
    cleaned: dict[str, str] = {}
    for value in values:
        text = " ".join(value.split())[:MAX_MISSED_SKILL_CHARS].strip()
        if text:
            cleaned.setdefault(text.casefold(), text)
    return list(cleaned.values())[:MAX_MISSED_SKILLS]


def _check_answers(
    *,
    family_correct: bool,
    correct_family: str | None,
    seniority: Seniority,
    correct_seniority: str | None,
    country_correct: bool,
    correct_country: str | None,
) -> None:
    """Raise ValueError for answers that contradict themselves (no taxonomy needed)."""
    if family_correct and correct_family is not None:
        raise ValueError("correct_family must be empty when family_correct is true")
    if not family_correct and not correct_family:
        raise ValueError("correct_family is required when family_correct is false")
    if seniority == "wrong" and not correct_seniority:
        raise ValueError("correct_seniority is required when seniority is wrong")
    if seniority != "wrong" and correct_seniority is not None:
        raise ValueError("correct_seniority must be empty unless seniority is wrong")
    if not country_correct and not correct_country:
        raise ValueError("correct_country is required when country_correct is false")
    if country_correct and correct_country is not None:
        raise ValueError("correct_country must be empty when country_correct is true")


class PostingAnswers(BaseModel):
    """The owner's answers to the four questions, as sent by the Labels view."""

    model_config = ConfigDict(extra="forbid")

    family_correct: bool
    correct_family: str | None = None
    seniority: Seniority
    correct_seniority: str | None = None
    wrong_skills: list[str] = Field(default_factory=list)
    missed_skills: list[str] = Field(default_factory=list)
    country_correct: bool
    correct_country: str | None = Field(default=None, max_length=MAX_COUNTRY_CHARS)

    @field_validator("missed_skills")
    @classmethod
    def _clean_missed(cls, value: list[str]) -> list[str]:
        return clean_missed_skills(value)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        _check_answers(
            family_correct=self.family_correct,
            correct_family=self.correct_family,
            seniority=self.seniority,
            correct_seniority=self.correct_seniority,
            country_correct=self.country_correct,
            correct_country=self.correct_country,
        )
        return self


class PostingLabel(LabelRecord):
    """One posting label log entry: item snapshot, model versions and the owner's answers.

    The posting's source board is ``posting_source`` because ``source`` is the header's
    "where the label was made". A ``withdraw`` entry carries the item snapshot with default
    answers and skips answer validation.
    """

    job_id: str
    content_hash: str | None = None
    posting_source: str
    company: str
    title: str
    predicted_family: str
    predicted_seniority: str | None = None
    predicted_country: str | None = None
    predicted_skills: list[str] = Field(default_factory=list)
    titles_version: str
    locations_version: str
    skills_sha: str
    family_correct: bool = True
    correct_family: str | None = None
    seniority: Seniority = "unclear"
    correct_seniority: str | None = None
    wrong_skills: list[str] = Field(default_factory=list)
    missed_skills: list[str] = Field(default_factory=list)
    country_correct: bool = True
    correct_country: str | None = Field(default=None, max_length=MAX_COUNTRY_CHARS)

    @field_validator("missed_skills")
    @classmethod
    def _clean_missed(cls, value: list[str]) -> list[str]:
        return clean_missed_skills(value)

    @model_validator(mode="after")
    def _consistent_answers(self) -> Self:
        if self.withdrawn:
            return self
        _check_answers(
            family_correct=self.family_correct,
            correct_family=self.correct_family,
            seniority=self.seniority,
            correct_seniority=self.correct_seniority,
            country_correct=self.country_correct,
            correct_country=self.correct_country,
        )
        unpredicted = sorted(set(self.wrong_skills) - set(self.predicted_skills))
        if unpredicted:
            raise ValueError(f"wrong_skills must be predicted skills: {unpredicted}")
        return self

    @classmethod
    def from_item(
        cls,
        item: PostingItem,
        answers: PostingAnswers,
        *,
        sampled: bool,
        sample_seed: int | None,
        note: str | None,
        labeled_at: datetime,
    ) -> Self:
        """Build a queue label from the server's item and the owner's answers."""
        return cls(
            source=LabelSource.QUEUE,
            sampled=sampled,
            sample_seed=sample_seed,
            note=clean_note(note),
            labeled_at=labeled_at,
            job_id=item.job_id,
            content_hash=item.content_hash,
            posting_source=item.source,
            company=item.company,
            title=item.title,
            predicted_family=item.predicted_family,
            predicted_seniority=item.predicted_seniority,
            predicted_country=item.predicted_country,
            predicted_skills=list(item.predicted_skills),
            titles_version=item.titles_version,
            locations_version=item.locations_version,
            skills_sha=item.skills_sha,
            **answers.model_dump(),
        )

    def key(self) -> tuple[str, ...]:
        """Return the labeled posting's key."""
        return (self.job_id,)

    def group(self) -> tuple[str, ...]:
        """Return the stratum the posting was labeled in: predicted family by source."""
        return (self.predicted_family, self.posting_source)


def validate_answers(label: PostingLabel, config: Config) -> None:
    """Raise ValueError when a label's corrections do not fit the current taxonomy.

    Needs the config, so it is separate from the record's own checks. Withdrawals carry no
    answers and are not checked.
    """
    if label.withdrawn:
        return
    families = set(config.titles.families)
    if config.titles.fallback_family:
        families.add(config.titles.fallback_family)
    if not label.family_correct:
        if label.correct_family not in families:
            raise ValueError(f"correct_family {label.correct_family!r} is not a known family")
        if label.correct_family == label.predicted_family:
            raise ValueError("correct_family must differ from the predicted family")
    if label.seniority == "wrong":
        levels = {*config.titles.seniority_keywords, NO_SENIORITY}
        if label.correct_seniority not in levels:
            raise ValueError(
                f"correct_seniority {label.correct_seniority!r} is not a known level or 'none'"
            )


def posting_label_store(config: Config) -> LabelStore[PostingLabel]:
    """Return the posting label log under the configured labels directory."""
    return LabelStore(
        config.settings.paths.labels_dir / "postings.jsonl", PostingLabel, name="posting label"
    )


__all__ = [
    "ModelVersions",
    "PostingAnswers",
    "PostingItem",
    "PostingLabel",
    "is_label_population",
    "model_versions",
    "posting_items",
    "posting_label_store",
    "validate_answers",
]
