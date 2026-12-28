"""Centralized YAML configuration loader with validation and environment overrides."""

from __future__ import annotations

import hashlib
import os
import re
from collections.abc import Iterable
from datetime import UTC, date, datetime
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any, ClassVar, Literal, Self, TypeVar, cast

import yaml
from dotenv import load_dotenv
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from dashboard.snapshot.models import LIMIT_PLACES, ProjectItem

TConfigModel = TypeVar("TConfigModel", bound=BaseModel)
PIPELINE_DATA_FOLDERS = {
    "bronze_dir": "bronze",
    "silver_dir": "silver",
    "gold_dir": "gold",
    "checkpoint_dir": "checkpoints",
    "labels_dir": "labels",
}


class ConfigError(RuntimeError):
    """Raised when configuration cannot be loaded or validated."""


class ProjectConfig(BaseModel):
    """Project metadata configuration."""

    model_config = ConfigDict(extra="forbid")

    name: str
    version: str


class PathConfig(BaseModel):
    """Filesystem paths used by the platform."""

    model_config = ConfigDict(extra="forbid")

    data_dir: Path
    bronze_dir: Path
    silver_dir: Path
    gold_dir: Path
    cache_dir: Path
    checkpoint_dir: Path
    log_dir: Path
    private_dir: Path = Path("data/private")
    labels_dir: Path = Path("data/labels")

    def anchored(self, project_root: Path) -> PathConfig:
        """Return a copy with relative paths resolved against the project root.

        Scripts can then be launched from any working directory without writing
        data or logs into that directory.
        """
        values = {
            name: value if value.is_absolute() else project_root / value
            for name, value in self.model_dump().items()
        }
        return PathConfig.model_validate(values)


class StorageConfig(BaseModel):
    """Default storage behavior."""

    model_config = ConfigDict(extra="forbid")

    default: str = "parquet"
    compression: str = "zstd"
    partition_by: list[str] = Field(default_factory=list)


class LoggingLevelConfig(BaseModel):
    """Application logging level setting."""

    model_config = ConfigDict(extra="forbid")

    level: str = "INFO"


class ScrapingConfig(BaseModel):
    """Shared scraping infrastructure settings for future extractors."""

    model_config = ConfigDict(extra="forbid")

    max_retries: int = Field(default=5, ge=0)
    retry_delay_seconds: float = Field(default=2.0, ge=0)
    # Longest wait before one retry, whatever Retry-After asks. The exponential backoff tops
    # out at 32 s today (2 s doubled over 5 retries); a large Retry-After must not stall a run.
    max_retry_wait_seconds: float = Field(default=60.0, gt=0)
    checkpoint_interval: int = Field(default=100, ge=1)
    request_timeout_seconds: int = Field(default=30, ge=1)
    user_agent: str = "JMIPBot/0.1"
    # After this many consecutive searches against one target end in HTTP 429 (each after
    # the full retry backoff), skip that target's remaining searches for the run.
    rate_limited_search_limit: int = Field(default=4, ge=1)
    # After this many consecutive posting fetches from one target end in HTTP 429, skip that
    # target's remaining fetches for the run.
    rate_limited_fetch_limit: int = Field(default=4, ge=1)


class ProcessingConfig(BaseModel):
    """Batch processing behavior."""

    model_config = ConfigDict(extra="forbid")

    batch_size: int = Field(default=1000, ge=1)
    strict_validation: bool = True


class SettingsConfig(BaseModel):
    """Validated contents of settings.yaml."""

    model_config = ConfigDict(extra="forbid")

    environment: str
    project: ProjectConfig
    paths: PathConfig
    storage: StorageConfig
    logging: LoggingLevelConfig
    scraping: ScrapingConfig
    processing: ProcessingConfig


class SourceAccessPolicy(StrEnum):
    """Compliance-aware access modes for external job sources."""

    PUBLIC_API = "public_api"
    PARTNER_API = "partner_api"
    PUBLIC_FEED = "public_feed"
    MANUAL_IMPORT = "manual_import"
    UNSUPPORTED_AUTOMATION = "unsupported_automation"

    @property
    def allows_automated_collection(self) -> bool:
        """Return whether this policy can back an enabled extractor target."""
        return self in {
            SourceAccessPolicy.PUBLIC_API,
            SourceAccessPolicy.PARTNER_API,
            SourceAccessPolicy.PUBLIC_FEED,
        }


class SourceDefinition(BaseModel):
    """Configuration for an individual job source."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool
    type: str
    access_policy: SourceAccessPolicy
    base_url: str
    api_base_url: str | None = None
    rate_limit_per_minute: int = Field(ge=1)
    # Payload fields that change on nearly every fetch (page HTML, "Posted 3 Days Ago",
    # similar-jobs lists). They are kept in the Bronze file but left out of the version
    # hash, so a new Bronze version means the posting itself changed. Dotted paths reach
    # nested fields.
    volatile_fields: list[str] = Field(default_factory=list)


class SourcesConfig(BaseModel):
    """Validated contents of sources.yaml."""

    model_config = ConfigDict(extra="forbid")

    enabled_sources: list[str] = Field(default_factory=list)
    sources: dict[str, SourceDefinition] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_enabled_sources(self) -> SourcesConfig:
        """Require enabled automation sources to exist and permit collection."""
        if len(self.enabled_sources) != len(set(self.enabled_sources)):
            raise ValueError("enabled source names must be unique")
        for name in self.enabled_sources:
            definition = self.sources.get(name)
            if definition is None:
                raise ValueError(f"enabled source is not defined: {name}")
            if not definition.enabled:
                raise ValueError(f"enabled source is marked disabled: {name}")
            if not definition.access_policy.allows_automated_collection:
                raise ValueError(
                    f"source {name} does not permit automated collection under "
                    f"access policy {definition.access_policy.value}"
                )
        return self


class AmbiguousSkillRule(BaseModel):
    """Evidence a short or common-word skill name (such as Go) must have in the text."""

    model_config = ConfigDict(extra="forbid")

    case_sensitive: bool = True
    # A mention followed by one of these is not the skill ("Go-to-market", "go-live").
    reject_followed_by: list[str] = Field(default_factory=list)
    # A mention counts when one of these appears within ``context_window`` characters
    # (other skills in the same category are always included) ...
    context_terms: list[str] = Field(default_factory=list)
    context_window: int = Field(default=60, ge=0)
    # ... or when it directly follows a lead-in ("in Go") or precedes a trailing term.
    lead_in: list[str] = Field(default_factory=list)
    trailing: list[str] = Field(default_factory=list)


class SkillsConfig(BaseModel):
    """Validated contents of skills.yaml."""

    model_config = ConfigDict(extra="forbid")

    categories: dict[str, list[str]] = Field(default_factory=dict)
    aliases: dict[str, list[str]] = Field(default_factory=dict)
    ambiguous: dict[str, AmbiguousSkillRule] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_ambiguous(self) -> SkillsConfig:
        """Require ambiguity rules to name configured skills."""
        configured = {skill for skills in self.categories.values() for skill in skills}
        unknown = sorted(set(self.ambiguous) - configured)
        if unknown:
            raise ValueError(f"ambiguous-skill rules for unconfigured skills: {unknown}")
        return self

    @model_validator(mode="after")
    def validate_aliases(self) -> SkillsConfig:
        """Require unambiguous aliases for configured canonical skills."""
        canonical_by_key = {
            skill.casefold(): skill for skills in self.categories.values() for skill in skills
        }
        seen: dict[str, str] = {}
        for canonical, aliases in self.aliases.items():
            canonical_key = canonical.casefold()
            if canonical_key not in canonical_by_key:
                raise ValueError(f"skill alias target is not configured: {canonical}")
            for alias in aliases:
                alias_key = alias.strip().casefold()
                if not alias_key:
                    raise ValueError(f"skill alias cannot be blank: {canonical}")
                owner = seen.get(alias_key)
                if owner is not None and owner != canonical_key:
                    raise ValueError(
                        f"skill alias {alias!r} maps to both {owner!r} and {canonical!r}"
                    )
                conflicting_canonical = canonical_by_key.get(alias_key)
                if conflicting_canonical is not None and alias_key != canonical_key:
                    raise ValueError(
                        f"skill alias {alias!r} conflicts with canonical skill "
                        f"{conflicting_canonical!r}"
                    )
                seen[alias_key] = canonical_key
        return self


class CandidateQueryConfig(BaseModel):
    """One role-focused search in the collection profile."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
    query: str = Field(..., min_length=1)
    location: str | None = Field(default=None, min_length=1)
    enabled: bool = True
    targets: list[str] = Field(default_factory=list)


class DataQualityThresholds(BaseModel):
    """Blocking completeness and operational thresholds for the quality gate."""

    model_config = ConfigDict(extra="forbid")

    minimum_records: int = Field(default=50, ge=1)
    valid_title_coverage: float = Field(default=0.99, ge=0, le=1)
    known_location_coverage: float = Field(default=0.95, ge=0, le=1)
    description_coverage: float = Field(default=0.95, ge=0, le=1)
    source_url_coverage: float = Field(default=0.98, ge=0, le=1)
    external_id_coverage: float = Field(default=0.99, ge=0, le=1)
    skill_coverage: float = Field(default=0.50, ge=0, le=1)
    maximum_invalid_silver_rate: float = Field(default=0.01, ge=0, le=1)
    maximum_extraction_failure_rate: float = Field(default=0.05, ge=0, le=1)
    # Share of market records whose country was stated by the source or matched in the
    # location text (not filled from default_country); the US market filter needs it.
    known_country_coverage: float = Field(default=0.85, ge=0, le=1)
    # Duplicates / (market records + duplicates).
    maximum_duplicate_share: float = Field(default=0.10, ge=0, le=1)


class BayesianDiagnosticsConfig(BaseModel):
    """Convergence gate every sampled (MCMC) Phase 8 model must pass."""

    model_config = ConfigDict(extra="forbid")

    max_rhat: float = Field(default=1.01, ge=1.0)
    min_ess_bulk: float = Field(default=400, ge=1)
    min_ess_tail: float = Field(default=400, ge=1)
    max_divergences: int = Field(default=0, ge=0)


class BayesianQualityGateConfig(BaseModel):
    """B1: Beta-Binomial evaluation of the data-quality coverage thresholds."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    version: str = Field(default="1.0.0", min_length=1)
    prior_alpha: float = Field(default=0.5, gt=0)
    prior_beta: float = Field(default=0.5, gt=0)
    pass_probability: float = Field(default=0.9, gt=0.5, lt=1)
    fail_probability: float = Field(default=0.1, gt=0, lt=0.5)
    minimum_employer_postings: int = Field(default=3, ge=1)


class BayesianSkillSharesConfig(BaseModel):
    """B1: empirical-Bayes shrinkage of skill shares within role families."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    version: str = Field(default="1.0.0", min_length=1)
    top_skills: int = Field(default=40, ge=1)
    minimum_family_postings: int = Field(default=5, ge=1)
    fallback_prior_strength: float = Field(default=10, gt=0)
    max_prior_strength: float = Field(default=1000, gt=0)


class RequirementsConcept(BaseModel):
    """A broad ability postings name in plain words ("cloud infrastructure")."""

    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1)
    posting: list[str] = Field(min_length=1)
    not_with: list[str] = Field(default_factory=list)


class RequirementsGraduationConfig(BaseModel):
    """Graduation-window lines: season names and the months each covers."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    seasons: dict[str, list[int]] = Field(default_factory=dict)
    # Words after a date that leave the window open: "December 2027 or later" ...
    later_phrases: list[str] = Field(default_factory=list)
    # ... or open before it: "May 2027 or earlier".
    earlier_phrases: list[str] = Field(default_factory=list)
    # Words before a date meaning "graduate by then": "no later than May 2027".
    by_phrases: list[str] = Field(default_factory=list)
    # A start date ("can start on September 6, 2027") is met by graduating before it.
    start_phrases: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _seasons_are_month_pairs(self) -> RequirementsGraduationConfig:
        for name, months in self.seasons.items():
            if len(months) != 2 or not all(1 <= month <= 12 for month in months):
                raise ValueError(f"season {name!r} needs [first_month, last_month] in 1-12")
        return self

    def season_windows(self) -> dict[str, tuple[int, int]]:
        """Return each season (lower-cased) as (first month, last month)."""
        return {name.casefold(): (months[0], months[1]) for name, months in self.seasons.items()}


class RequirementsBoilerplateConfig(BaseModel):
    """Posting text that is never a requirement, beyond the built-in legal and perk rules."""

    model_config = ConfigDict(extra="forbid")

    phrases: list[str] = Field(default_factory=list)
    section_breaks: list[str] = Field(default_factory=list)
    join_continuations: bool = False

    @model_validator(mode="after")
    def _patterns_compile(self) -> RequirementsBoilerplateConfig:
        for pattern in [*self.phrases, *self.section_breaks]:
            try:
                re.compile(pattern)
            except re.error as exc:
                raise ValueError(f"invalid boilerplate pattern {pattern!r}: {exc}") from exc
        return self


class RequirementsConfig(BaseModel):
    """Validated contents of requirements.yaml: finding and classifying requirement lines."""

    model_config = ConfigDict(extra="forbid")

    version: str = Field(default="1.0.0", min_length=1)
    max_requirements: int = Field(default=40, ge=1)
    boilerplate: RequirementsBoilerplateConfig = Field(
        default_factory=RequirementsBoilerplateConfig
    )
    graduation: RequirementsGraduationConfig = Field(default_factory=RequirementsGraduationConfig)
    fields_of_study: dict[str, list[str]] = Field(default_factory=dict)
    concepts: dict[str, RequirementsConcept] = Field(default_factory=dict)
    traits: list[str] = Field(default_factory=list)
    synonyms: list[list[str]] = Field(default_factory=list)


class LabelScorecardConfig(BaseModel):
    """How labeled samples become agreement estimates (``labeling.agreement``, Phase 7)."""

    model_config = ConfigDict(extra="forbid")

    credible_level: float = Field(default=0.9, gt=0.5, lt=1)
    prior: tuple[float, float] = (0.5, 0.5)
    minimum_labels: int = Field(default=5, ge=1)
    draws: int = Field(default=20000, ge=1000, le=200000)
    seed: int = Field(default=1, ge=0)
    # Most changed rows listed when a label queue is replayed against a new taxonomy.
    replay_changes_limit: int = Field(default=50, ge=1)

    @model_validator(mode="after")
    def _positive_prior(self) -> LabelScorecardConfig:
        if min(self.prior) <= 0:
            raise ValueError("Beta prior parameters must be positive")
        return self


class LabelsQueueConfig(BaseModel):
    """Seeded, stratified review queue settings (labels.yaml ``queue``)."""

    model_config = ConfigDict(extra="forbid")

    seed: int = Field(..., ge=0)
    target_per_group: int = Field(..., ge=1)


class LabelsPublishConfig(BaseModel):
    """When the posting scorecard reports ready to publish (labels.yaml ``publish``)."""

    model_config = ConfigDict(extra="forbid")

    # Lower credible bound the overall family accuracy must reach.
    minimum_family_low: float = Field(default=0.90, gt=0, le=1)
    # Share of the whole pool that labeled strata must represent.
    minimum_coverage: float = Field(default=0.95, gt=0, le=1)


class LabelsConfig(BaseModel):
    """Validated contents of labels.yaml: posting labels for taxonomy accuracy (Part E)."""

    model_config = ConfigDict(extra="forbid")

    version: str = Field(..., min_length=1)
    queue: LabelsQueueConfig
    scorecard: LabelScorecardConfig
    publish: LabelsPublishConfig = Field(default_factory=LabelsPublishConfig)


class FeedConfig(BaseModel):
    """Validated contents of feed.yaml: the versioned posting feed for job-search-agent."""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(default=1, ge=1)
    # The feed contract version, "MAJOR.MINOR" (design section 9, "Feed contract v1.0").
    feed_version: str = Field(..., pattern=r"^\d+\.\d+$")
    # Folder under the Gold root that holds the feed.
    output_dir: str = Field(default="feed", min_length=1, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
    # Most requirement lines kept per feed line.
    requirement_lines_limit: int = Field(default=40, ge=1, le=200)


class DashboardTopN(BaseModel):
    """Longest each list in the dashboard snapshot may be."""

    model_config = ConfigDict(extra="forbid")

    skills: int = Field(..., ge=1)
    by_family_skills: int = Field(..., ge=1)
    titles: int = Field(..., ge=1)
    employers: int = Field(..., ge=1)
    regions: int = Field(..., ge=1)
    cities: int = Field(..., ge=1)
    employer_pay: int = Field(..., ge=1)


class DashboardConfig(BaseModel):
    """Validated contents of dashboard.yaml: the Cloudflare dashboard's snapshot.json."""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(..., ge=1)
    # A snapshot older than this is out of date (amber).
    stale_after_hours: int = Field(..., gt=0)
    # HH:MM start of the daily collection, for the next run time.
    collection_time_utc: str = Field(..., pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
    top_n: DashboardTopN
    heat_families: list[str] = Field(..., min_length=1)
    # Fewest postings a family needs to be named in the Home lead sentence.
    lead_min_family_postings: int = Field(..., ge=1)
    # Largest snapshot.json the export writes; a bigger one fails the export.
    max_snapshot_bytes: int = Field(..., gt=0)
    # Posting labels the first family accuracy estimate needs.
    labels_target: int = Field(..., ge=1)
    # "i Limits" sentences for each place in dashboard.snapshot.models.LIMIT_PLACES.
    limits: dict[str, Annotated[list[Annotated[str, Field(min_length=1)]], Field(min_length=1)]]
    # Hand-kept status of phases and parts.
    project_status: list[ProjectItem] = Field(..., min_length=1)

    @field_validator("limits")
    @classmethod
    def _every_place_once(cls, limits: dict[str, list[str]]) -> dict[str, list[str]]:
        missing = sorted(set(LIMIT_PLACES) - set(limits))
        extra = sorted(set(limits) - set(LIMIT_PLACES))
        if missing or extra:
            raise ValueError(f"limits places missing: {missing}; unknown: {extra}")
        return limits


class BayesianConfig(BaseModel):
    """Validated contents of bayesian.yaml (Phase 8)."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["advisory", "enforce"] = "advisory"
    credible_level: float = Field(default=0.9, gt=0.5, lt=1)
    diagnostics: BayesianDiagnosticsConfig = Field(default_factory=BayesianDiagnosticsConfig)
    quality_gate: BayesianQualityGateConfig = Field(default_factory=BayesianQualityGateConfig)
    skill_shares: BayesianSkillSharesConfig = Field(default_factory=BayesianSkillSharesConfig)


class DataQualityConfig(BaseModel):
    """Configuration for canonical and extraction quality evaluation."""

    model_config = ConfigDict(extra="forbid")

    description_minimum_characters: int = Field(default=50, ge=1)
    require_collection_summary: bool = True
    # Which market records skill_coverage counts: every one ("all"), or only those in a
    # collection.yaml technical family ("technical"). Census boards list whole boards (sales,
    # operations) whose postings rarely name skills, so the gate measures where skills matter.
    skill_coverage_scope: Literal["all", "technical"] = "all"
    thresholds: DataQualityThresholds = Field(default_factory=DataQualityThresholds)


class LifecycleConfig(BaseModel):
    """Posting disappearance and canonical status behavior."""

    model_config = ConfigDict(extra="forbid")

    missing_runs_before_removed: int = Field(default=2, ge=1)
    update_silver_status: bool = True


class LocationsConfig(BaseModel):
    """Location normalization: workplace keywords, configured countries and country aliases.

    ``country_aliases`` maps a canonical country name to the other forms sources use for it
    (ISO-2, ISO-3, "U.S.A."). A stated country is canonicalized by matching its whole value
    case-insensitively. In raw location text, names and dotted forms match as whole phrases,
    while letter codes (``US``, ``GBR``) match only as an entire uppercase token between
    separators. ``subdivision_codes`` maps a country to its two-letter state or province
    codes (``CA``, ``IN``, ``ON``): those are never read as a country code from raw text, and
    a "City, ST" region part that is one of them gives that country, unless the code is
    ambiguous. A code is ambiguous when it is also a country alias (``DE``, ``IL``, ``NL``) or
    is listed in ``ambiguous_subdivision_codes`` (foreign states such as Tamil Nadu ``TN``);
    an ambiguous code gives its country only when it is in ``subdivision_preferred`` or the
    "City, ST" pair is one of ``major_markets``.
    """

    model_config = ConfigDict(extra="forbid")

    version: str = Field(default="1.0.0", min_length=1, max_length=20)
    default_country: str | None = "United States"
    remote_keywords: list[str] = Field(default_factory=list)
    hybrid_keywords: list[str] = Field(default_factory=list)
    onsite_keywords: list[str] = Field(default_factory=list)
    regions: dict[str, list[str]] = Field(default_factory=dict)
    major_markets: list[str] = Field(default_factory=list)
    country_aliases: dict[str, list[str]] = Field(default_factory=dict)
    subdivision_codes: dict[str, list[str]] = Field(default_factory=dict)
    ambiguous_subdivision_codes: list[str] = Field(default_factory=list)
    subdivision_preferred: list[str] = Field(default_factory=list)
    non_country_places: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_aliases(self) -> LocationsConfig:
        """Each alias names exactly one country, and subdivision codes are two letters."""
        owners: dict[str, str] = {}
        for canonical, aliases in self.country_aliases.items():
            for value in [canonical, *aliases]:
                key = value.strip().casefold()
                if not key:
                    raise ValueError(f"country_aliases.{canonical} contains an empty alias")
                owner = owners.setdefault(key, canonical)
                if owner != canonical:
                    raise ValueError(
                        f"country alias {value!r} is listed for both {owner} and {canonical}"
                    )
        seen: dict[str, str] = {}
        for country, codes in self.subdivision_codes.items():
            if country not in self.country_aliases:
                raise ValueError(f"subdivision_codes country {country!r} is not in country_aliases")
            for code in codes:
                if len(code) != 2 or not code.isalpha() or not code.isupper():
                    raise ValueError(f"subdivision code {code!r} must be two uppercase letters")
                owner = seen.setdefault(code, country)
                if owner != country:
                    raise ValueError(f"subdivision code {code} is listed for {owner} and {country}")
        for name in ("ambiguous_subdivision_codes", "subdivision_preferred"):
            for code in getattr(self, name):
                if code not in seen:
                    raise ValueError(f"{name} code {code!r} is not in subdivision_codes")
        return self


class GenericYamlConfig(BaseModel):
    """Validated wrapper for extensible YAML configuration files."""

    model_config = ConfigDict(extra="allow")


class TitleFamilyConfig(BaseModel):
    """One governed family in the canonical title taxonomy."""

    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=500)


class CanonicalTitleConfig(BaseModel):
    """One stable occupation-level title and its observed aliases."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    title: str = Field(min_length=1, max_length=200)
    family: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    track: Literal["individual_contributor", "management"]
    aliases: list[str] = Field(default_factory=list)
    related_title_ids: list[str] = Field(default_factory=list)


class PerTargetLimitConfig(BaseModel):
    """Per-run reference caps by collection mode."""

    model_config = ConfigDict(extra="forbid")

    census: int = Field(ge=1, le=5000)
    queried: int = Field(ge=1, le=500)


class WatchlistBudgetConfig(BaseModel):
    """Run-time limits for watchlist-only targets (they run after every market target)."""

    model_config = ConfigDict(extra="forbid")

    # Minutes after the collection starts past which no watchlist-only target starts and a
    # running one stops searching and fetching.
    stop_after_minutes: float = Field(default=95, gt=0)
    # Minutes one watchlist-only target may spend before its remaining work is skipped.
    target_minutes: float = Field(default=10, gt=0)
    # Requests in a row that needed an HTTP 429 retry before a watchlist-only target stops.
    throttled_request_limit: int = Field(default=4, ge=1)


class LocalCollectionConfig(BaseModel):
    """Sources whose watchlist-only targets are collected only by the local run.

    See docs/design/2026-12-03-local-workday-watchlist.md.
    """

    model_config = ConfigDict(extra="forbid")

    sources: list[str] = Field(default_factory=list)
    # Requests per minute every extractor of the local run uses instead of its source's own
    # `rate_limit_per_minute`; None keeps the source rates.
    rate_limit_per_minute: int | None = Field(default=None, gt=0)
    # Minutes the local run waits after a target stopped on the throttled-request streak
    # before it starts the next target; 0 means no cool-down.
    throttle_cooldown_minutes: int = Field(default=0, ge=0)
    # Minutes after the local run starts past which no local target starts and a running one
    # stops, so the laptop script can still commit and push before its task time limit. The
    # targets it cut go first in the next local run. None means no cap.
    stop_after_minutes: float | None = Field(default=None, gt=0)


class BoardStatusConfig(BaseModel):
    """Thresholds of the per-target board states (`board_status` in `collection.yaml`).

    See docs/design/2026-12-15-dead-board-rule.md; ``pipeline/board_health.py`` applies them.
    """

    model_config = ConfigDict(extra="forbid")

    # Straight attempted runs that failed or found 0 postings before a board is stale.
    stale_after_runs: int = Field(default=3, ge=1)
    # Days since the last successful collect before a board is a dead candidate.
    dead_after_days: int = Field(default=14, ge=1)
    # Straight HTTP 404 (board not found) runs before a board is a dead candidate.
    dead_after_404_runs: int = Field(default=3, ge=1)
    # Days of successful but empty answers before a board is suspicious.
    suspicious_zero_days: int = Field(default=7, ge=1)
    # Days between probes of a confirmed dead board or a 404 dead candidate.
    probe_every_days: int = Field(default=7, ge=1)


class CollectionConfig(BaseModel):
    """Collection and market-filter settings (`collection.yaml`)."""

    model_config = ConfigDict(extra="forbid")

    version: int
    technical_families: list[str] = Field(min_length=1)
    profile_name: str = Field(min_length=1)
    census_sources: list[str] = Field(default_factory=list)
    queried_sources: list[str] = Field(default_factory=list)
    per_target_limit: PerTargetLimitConfig
    # Board-state thresholds (gold/collection/board_health.json; a new added_on resets a board).
    board_status: BoardStatusConfig = Field(default_factory=BoardStatusConfig)
    # Industry labels a target may carry (`industry` in extractors.yaml / watchlist.yaml).
    industries: list[Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*$")]] = Field(min_length=1)
    # Empty means every enabled extractor target. Override with --target for staged runs.
    target_names: list[str] = Field(default_factory=list)
    queries: list[CandidateQueryConfig] = Field(min_length=1)
    watchlist_budget: WatchlistBudgetConfig = Field(default_factory=WatchlistBudgetConfig)
    local_collection: LocalCollectionConfig = Field(default_factory=LocalCollectionConfig)

    @model_validator(mode="after")
    def validate_collection(self) -> Self:
        """Reject repeated families or queries, no enabled query, or overlapping modes."""
        if len(self.technical_families) != len(set(self.technical_families)):
            raise ValueError("technical_families must be unique")
        if len(self.industries) != len(set(self.industries)):
            raise ValueError("industries must be unique")
        names = [query.name.casefold() for query in self.queries]
        if len(names) != len(set(names)):
            raise ValueError("collection query names must be unique")
        if not any(query.enabled for query in self.queries):
            raise ValueError("collection requires an enabled query")
        overlap = set(self.census_sources) & set(self.queried_sources)
        if overlap:
            raise ValueError(
                f"census_sources and queried_sources must be disjoint: {sorted(overlap)}"
            )
        return self


def validate_collection_sources(collection: CollectionConfig, sources: SourcesConfig) -> None:
    """Raise ConfigError when a census or queried source is unknown or may not be automated.

    Each must be a family in sources.yaml whose access policy allows automated collection.
    """
    listed = [*collection.census_sources, *collection.queried_sources]
    unknown = [item for item in listed if item not in sources.sources]
    if unknown:
        raise ConfigError(f"collection.yaml sources are not families in sources.yaml: {unknown}")
    local_unknown = [
        item for item in collection.local_collection.sources if item not in sources.sources
    ]
    if local_unknown:
        raise ConfigError(
            f"collection.yaml local_collection sources are not families in sources.yaml: "
            f"{local_unknown}"
        )
    blocked = [
        item
        for item in listed
        if not sources.sources[item].access_policy.allows_automated_collection
    ]
    if blocked:
        raise ConfigError(
            f"collection.yaml sources do not allow automated collection in sources.yaml: {blocked}"
        )


def validate_technical_families(collection: CollectionConfig, titles: TitleTaxonomyConfig) -> None:
    """Raise ConfigError when a technical family is not a family in titles.yaml."""
    unknown = [item for item in collection.technical_families if item not in titles.families]
    if unknown:
        raise ConfigError(
            f"collection.yaml technical_families are not families in titles.yaml: {unknown}"
        )


class FamilyRuleConfig(BaseModel):
    """Keywords that place an unmatched title in a family (first matching rule wins)."""

    model_config = ConfigDict(extra="forbid")

    family: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    keywords: list[str] = Field(min_length=1)


class TitleTaxonomyConfig(BaseModel):
    """Versioned and internally consistent canonical job-title vocabulary."""

    model_config = ConfigDict(extra="forbid")

    taxonomy_id: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    families: dict[str, TitleFamilyConfig]
    canonical_titles: list[CanonicalTitleConfig] = Field(min_length=2)
    seniority_keywords: dict[str, list[str]]
    family_rules: list[FamilyRuleConfig] = Field(default_factory=list)
    fallback_family: str | None = None

    @model_validator(mode="after")
    def validate_taxonomy(self) -> Self:
        """Reject ambiguous aliases and dangling family or relationship references."""
        title_ids = [item.id for item in self.canonical_titles]
        if len(title_ids) != len(set(title_ids)):
            raise ValueError("canonical title IDs must be unique")
        known_ids = set(title_ids)
        known_families = set(self.families)
        surface_owner: dict[str, str] = {}
        used_families: set[str] = set()

        for item in self.canonical_titles:
            if item.family not in known_families:
                raise ValueError(
                    f"canonical title {item.id!r} references unknown family {item.family!r}"
                )
            used_families.add(item.family)
            if item.id in item.related_title_ids:
                raise ValueError(f"canonical title {item.id!r} cannot relate to itself")
            missing = set(item.related_title_ids) - known_ids
            if missing:
                raise ValueError(
                    f"canonical title {item.id!r} has unknown related IDs: {sorted(missing)}"
                )
            if len(item.related_title_ids) != len(set(item.related_title_ids)):
                raise ValueError(f"canonical title {item.id!r} repeats related title IDs")

            for surface in [item.title, *item.aliases]:
                key = " ".join(surface.casefold().split())
                if not key:
                    raise ValueError(f"canonical title {item.id!r} has an empty alias")
                owner = surface_owner.get(key)
                if owner is not None:
                    raise ValueError(
                        f"title surface {surface!r} is assigned to both {owner!r} and {item.id!r}"
                    )
                surface_owner[key] = item.id

        for rule in self.family_rules:
            if rule.family not in known_families:
                raise ValueError(f"family rule references unknown family {rule.family!r}")
            used_families.add(rule.family)
        if self.fallback_family is not None:
            if self.fallback_family not in known_families:
                raise ValueError(f"unknown fallback family {self.fallback_family!r}")
            used_families.add(self.fallback_family)
        unused = known_families - used_families
        if unused:
            raise ValueError(f"title families have no canonical titles: {sorted(unused)}")
        required_levels = {
            "entry",
            "mid",
            "senior",
            "staff",
            "manager",
            "director",
            "executive",
        }
        missing_levels = required_levels - set(self.seniority_keywords)
        if missing_levels:
            raise ValueError(f"seniority keywords omit required levels: {sorted(missing_levels)}")
        return self


WATCHLIST_COHORT = "watchlist"
SizeBand = Literal["<200", "200-1k", "1k-10k", "10k+"]


class ExtractorTargetBase(BaseModel):
    """Fields shared by all configured extractor targets.

    ``cohort`` names the batch a target was added in (``YYYY-MM-label``) so trend panels can
    hold the employer list fixed; ``watchlist`` marks private targets from jmip-data that never
    enter market estimates. Cohort targets need ``added_on``, ``industry`` and ``size_band``.
    """

    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
    enabled: bool = True
    company_name: str | None = Field(default=None, min_length=1)
    cohort: str = Field(..., pattern=r"^(\d{4}-\d{2}-[a-z0-9-]+|watchlist)$")
    added_on: date | None = None
    industry: str | None = Field(default=None, min_length=1)
    size_band: SizeBand | None = None
    # A person confirms a dead board by setting dead_since (and optionally a short reason);
    # see docs/design/2026-12-15-dead-board-rule.md.
    dead_since: date | None = None
    dead_reason: str | None = Field(default=None, min_length=1, max_length=200)

    @model_validator(mode="after")
    def validate_dead_board(self) -> Self:
        """Reject a dead_since after today (UTC) and a dead_reason without dead_since."""
        if self.dead_since is not None and self.dead_since > datetime.now(UTC).date():
            raise ValueError(f"target {self.name} dead_since must not be in the future")
        if self.dead_reason is not None and self.dead_since is None:
            raise ValueError(f"target {self.name} dead_reason needs dead_since")
        return self

    @model_validator(mode="after")
    def validate_cohort_metadata(self) -> Self:
        """Require added_on, industry and size_band unless the target is on the watchlist."""
        if self.cohort == WATCHLIST_COHORT:
            return self
        missing = [
            field for field in ("added_on", "industry", "size_band") if getattr(self, field) is None
        ]
        if missing:
            raise ValueError(f"target {self.name} in cohort {self.cohort} needs {missing}")
        return self


class GreenhouseTarget(ExtractorTargetBase):
    """Configuration for one Greenhouse job board."""

    source: Literal["greenhouse"]
    board_token: str = Field(..., min_length=1)


class LeverTarget(ExtractorTargetBase):
    """Configuration for one Lever site."""

    source: Literal["lever"]
    site: str = Field(..., min_length=1)


class AshbyTarget(ExtractorTargetBase):
    """Configuration for one Ashby job board."""

    source: Literal["ashby"]
    job_board_name: str = Field(..., min_length=1)
    include_unlisted: bool = False


class WorkdayTarget(ExtractorTargetBase):
    """Configuration for one Workday tenant career site."""

    source: Literal["workday"]
    host: str = Field(..., min_length=1)
    tenant: str = Field(..., min_length=1)
    site: str = Field(..., min_length=1)
    page_size: int = Field(default=20, ge=1, le=20)


class NextEraTarget(ExtractorTargetBase):
    """Configuration for one NextEra Energy public career site."""

    source: Literal["nextera"]
    host: str = Field(..., min_length=1)
    site: str = Field(default="nextera-energy", min_length=1)


class PhenomTarget(ExtractorTargetBase):
    """Configuration for one Phenom tenant career site."""

    source: Literal["phenom"]
    host: str = Field(..., min_length=1)
    tenant: str = Field(..., min_length=1)
    site: str = Field(..., min_length=1)
    locale: str = Field(default="en_us", min_length=1)
    path_prefix: str = Field(default="/us/en", min_length=1)


ExtractorTarget = Annotated[
    GreenhouseTarget | LeverTarget | AshbyTarget | WorkdayTarget | NextEraTarget | PhenomTarget,
    Field(discriminator="source"),
]


class ExtractorTargetsConfig(BaseModel):
    """Validated collection of configured company extraction targets."""

    model_config = ConfigDict(extra="forbid")

    targets: list[ExtractorTarget] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_unique_names(self) -> ExtractorTargetsConfig:
        """Require case-insensitively unique target names."""
        names = [target.name.casefold() for target in self.targets]
        if len(names) != len(set(names)):
            raise ValueError("extractor target names must be unique")
        return self


def watchlist_label(name: str) -> str:
    """Return a stable public stand-in for a watchlist target name (logs, errors).

    The CI console log is public, so a watchlist-only target is never named there; the label
    is the same on every run, so one board's failures can still be followed.
    """
    digest = hashlib.sha256(name.casefold().encode("utf-8")).hexdigest()[:8]
    return f"{WATCHLIST_COHORT}#{digest}"


class WatchlistError(ValueError):
    """A watchlist file is invalid; the message names entry indexes and fields, never values."""


class WatchlistConfig(BaseModel):
    """The private watchlist (jmip-data ``config/watchlist.yaml``): targets and their queries.

    ``queries`` run only on watchlist-only targets of queried sources, next to the market
    queries. They describe the jobs the owner looks for, so like the targets they never appear in
    this repo or in public logs (``watchlist#<hash>`` only).
    """

    model_config = ConfigDict(extra="forbid")

    targets: list[ExtractorTarget] = Field(default_factory=list)
    queries: list[CandidateQueryConfig] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_watchlist(self) -> WatchlistConfig:
        """Require unique target names, unique query names and no per-query targets."""
        names = [target.name.casefold() for target in self.targets]
        if len(names) != len(set(names)):
            raise ValueError("extractor target names must be unique")
        problems = _watchlist_query_problems([query.name for query in self.queries], ())
        problems += [
            f"queries.{index}.targets: not allowed"
            for index, query in enumerate(self.queries)
            if query.targets
        ]
        if problems:
            raise ValueError(f"invalid watchlist queries: {problems}")
        return self


def _watchlist_query_problems(names: list[str], market_query_names: Iterable[str]) -> list[str]:
    """Return index-only problems for repeated query names or names of market queries."""
    market = {name.casefold() for name in market_query_names}
    seen: set[str] = set()
    problems: list[str] = []
    for index, name in enumerate(names):
        key = name.casefold()
        if key in market:
            problems.append(f"queries.{index}.name: same as a collection.yaml query")
        elif key in seen:
            problems.append(f"queries.{index}.name: repeated")
        seen.add(key)
    return problems


def parse_watchlist(
    data: dict[str, Any], *, market_query_names: Iterable[str] = ()
) -> WatchlistConfig:
    """Validate a watchlist mapping, forcing ``cohort: watchlist`` on each target entry.

    ``queries:`` entries take the fields of ``collection.yaml`` queries except ``targets``
    (they apply to every watchlist-only queried target), and a query name may not repeat a
    market query name (``market_query_names``, case-insensitive). Errors name only the entry
    index, the field and the problem: Pydantic's own message quotes input values (target
    names, board tokens, query text), which must not reach a public log.
    """
    entries = data.get("targets") or []
    if not isinstance(entries, list):
        raise WatchlistError("watchlist targets must be a list")
    queries = data.get("queries") or []
    if not isinstance(queries, list):
        raise WatchlistError("watchlist queries must be a list")
    forced = [
        {**entry, "cohort": WATCHLIST_COHORT} if isinstance(entry, dict) else entry
        for entry in entries
    ]
    # Checked before Pydantic: a model-level error would lose the index.
    problems = [
        f"queries.{index}.targets: not allowed"
        for index, query in enumerate(queries)
        if isinstance(query, dict) and "targets" in query
    ]
    names = [str(query.get("name", "")) if isinstance(query, dict) else "" for query in queries]
    problems += _watchlist_query_problems(names, market_query_names)
    if problems:
        raise WatchlistError(f"invalid watchlist queries: {problems}")
    try:
        return WatchlistConfig.model_validate({**data, "targets": forced, "queries": queries})
    except ValidationError as exc:
        problems = [
            "{}: {}".format(".".join(str(part) for part in error["loc"]) or "file", error["type"])
            for error in exc.errors(include_url=False, include_input=False, include_context=False)
        ]
        raise WatchlistError(f"invalid watchlist entries: {problems}") from None


def validate_target_industries(
    targets: ExtractorTargetsConfig | WatchlistConfig,
    collection: CollectionConfig,
    filename: str,
    *,
    redact: bool = False,
) -> None:
    """Raise ConfigError when a target names an industry not listed in collection.yaml.

    With ``redact`` (the watchlist) the message names entry indexes instead of targets.
    """
    allowed = set(collection.industries)
    unknown = sorted(
        {
            f"targets.{index}.industry" if redact else f"{target.name}: {target.industry}"
            for index, target in enumerate(targets.targets)
            if target.industry is not None and target.industry not in allowed
        }
    )
    if unknown:
        raise ConfigError(f"{filename} targets name industries not in collection.yaml: {unknown}")


class Config:
    """Singleton configuration manager that lazily loads validated project settings."""

    _instance: ClassVar[Config | None] = None
    _initialized: bool

    def __new__(cls, config_dir: str | Path | None = None) -> Self:
        """Create or return the singleton configuration manager."""
        if cls._instance is None:
            instance = super().__new__(cls)
            instance._initialized = False
            cls._instance = instance
        return cast(Self, cls._instance)

    def __init__(self, config_dir: str | Path | None = None) -> None:
        """Initialize the manager without loading files until first access."""
        if self._initialized:
            return
        load_dotenv()
        self._config_dir = Path(config_dir or Path(__file__).resolve().parents[1] / "config")
        self._settings: SettingsConfig | None = None
        self._sources: SourcesConfig | None = None
        self._skills: SkillsConfig | None = None
        self._data_quality: DataQualityConfig | None = None
        self._bayesian: BayesianConfig | None = None
        self._requirements: RequirementsConfig | None = None
        self._feed: FeedConfig | None = None
        self._dashboard: DashboardConfig | None = None
        self._labels: LabelsConfig | None = None
        self._lifecycle: LifecycleConfig | None = None
        self._companies: GenericYamlConfig | None = None
        self._salary: GenericYamlConfig | None = None
        self._locations: LocationsConfig | None = None
        self._titles: TitleTaxonomyConfig | None = None
        self._collection: CollectionConfig | None = None
        self._logging: GenericYamlConfig | None = None
        self._extractor_targets: ExtractorTargetsConfig | None = None
        self._extractor_targets_path: Path | None = None
        self._initialized = True

    @property
    def project_root(self) -> Path:
        """Return the project directory that contains the config directory."""
        return self._config_dir.resolve().parent

    @property
    def settings(self) -> SettingsConfig:
        """Return validated project settings."""
        if self._settings is None:
            data = self._read_yaml("settings.yaml")
            data = self._apply_settings_overrides(data)
            settings = self._validate(SettingsConfig, data, "settings.yaml")
            settings.paths = settings.paths.anchored(self.project_root)
            self._settings = settings
        return self._settings

    @property
    def sources(self) -> SourcesConfig:
        """Return validated source configuration."""
        if self._sources is None:
            self._sources = self._validate(
                SourcesConfig, self._read_yaml("sources.yaml"), "sources.yaml"
            )
        return self._sources

    @property
    def skills(self) -> SkillsConfig:
        """Return validated skill taxonomy configuration."""
        if self._skills is None:
            self._skills = self._validate(
                SkillsConfig, self._read_yaml("skills.yaml"), "skills.yaml"
            )
        return self._skills

    @property
    def requirements(self) -> RequirementsConfig:
        """Return requirement-line settings (defaults when the file is absent)."""
        if self._requirements is None:
            path = self._config_dir / "requirements.yaml"
            data = self._read_yaml("requirements.yaml") if path.exists() else {}
            self._requirements = self._validate(RequirementsConfig, data, "requirements.yaml")
        return self._requirements

    @property
    def feed(self) -> FeedConfig:
        """Return the posting feed settings (``feed.yaml``)."""
        if self._feed is None:
            self._feed = self._validate(FeedConfig, self._read_yaml("feed.yaml"), "feed.yaml")
        return self._feed

    @property
    def dashboard(self) -> DashboardConfig:
        """Return the Cloudflare dashboard snapshot settings (``dashboard.yaml``)."""
        if self._dashboard is None:
            self._dashboard = self._validate(
                DashboardConfig, self._read_yaml("dashboard.yaml"), "dashboard.yaml"
            )
        return self._dashboard

    @property
    def labels(self) -> LabelsConfig:
        """Return the posting-label settings (``labels.yaml``)."""
        if self._labels is None:
            self._labels = self._validate(
                LabelsConfig, self._read_yaml("labels.yaml"), "labels.yaml"
            )
        return self._labels

    @property
    def bayesian(self) -> BayesianConfig:
        """Return Phase 8 Bayesian model settings (defaults when the file is absent)."""
        if self._bayesian is None:
            path = self._config_dir / "bayesian.yaml"
            data = self._read_yaml("bayesian.yaml") if path.exists() else {}
            self._bayesian = self._validate(BayesianConfig, data, "bayesian.yaml")
        return self._bayesian

    @property
    def data_quality(self) -> DataQualityConfig:
        """Return blocking Silver and collection quality thresholds."""
        if self._data_quality is None:
            self._data_quality = self._validate(
                DataQualityConfig,
                self._read_yaml("data_quality.yaml"),
                "data_quality.yaml",
            )
        return self._data_quality

    @property
    def lifecycle(self) -> LifecycleConfig:
        """Return posting lifecycle transition settings."""
        if self._lifecycle is None:
            self._lifecycle = self._validate(
                LifecycleConfig,
                self._read_yaml("lifecycle.yaml"),
                "lifecycle.yaml",
            )
        return self._lifecycle

    @property
    def salary(self) -> GenericYamlConfig:
        """Return salary normalization configuration."""
        if self._salary is None:
            self._salary = self._validate(
                GenericYamlConfig, self._read_yaml("salary.yaml"), "salary.yaml"
            )
        return self._salary

    @property
    def companies(self) -> GenericYamlConfig:
        """Return company-name normalization configuration."""
        if self._companies is None:
            self._companies = self._validate(
                GenericYamlConfig, self._read_yaml("companies.yaml"), "companies.yaml"
            )
        return self._companies

    @property
    def locations(self) -> LocationsConfig:
        """Return location normalization configuration."""
        if self._locations is None:
            self._locations = self._validate(
                LocationsConfig, self._read_yaml("locations.yaml"), "locations.yaml"
            )
        return self._locations

    @property
    def titles(self) -> TitleTaxonomyConfig:
        """Return title normalization configuration."""
        if self._titles is None:
            self._titles = self._validate(
                TitleTaxonomyConfig, self._read_yaml("titles.yaml"), "titles.yaml"
            )
        return self._titles

    @property
    def collection(self) -> CollectionConfig:
        """Return collection settings, checked against the title families."""
        if self._collection is None:
            collection = self._validate(
                CollectionConfig, self._read_yaml("collection.yaml"), "collection.yaml"
            )
            validate_technical_families(collection, self.titles)
            validate_collection_sources(collection, self.sources)
            self._collection = collection
        return self._collection

    @property
    def logging(self) -> GenericYamlConfig:
        """Return logging sink configuration."""
        if self._logging is None:
            self._logging = self._validate(
                GenericYamlConfig, self._read_yaml("logging.yaml"), "logging.yaml"
            )
        return self._logging

    @property
    def extractor_targets_path(self) -> Path:
        """Return the public targets file: ``JMIP_EXTRACTOR_TARGETS_FILE`` or extractors.yaml.

        A relative override resolves against the project root, like ``JMIP_PIPELINE_DATA_DIR``.
        """
        override = os.getenv("JMIP_EXTRACTOR_TARGETS_FILE", "").strip()
        if not override:
            return self._config_dir / "extractors.yaml"
        return self._anchor(Path(override).expanduser())

    @property
    def extractor_targets(self) -> ExtractorTargetsConfig:
        """Return configured company and career-site extraction targets.

        The public file may not hold watchlist targets (those live only in jmip-data), and every
        industry must be listed in collection.yaml.
        """
        path = self.extractor_targets_path
        if self._extractor_targets is None or self._extractor_targets_path != path:
            targets = self._validate(ExtractorTargetsConfig, self._read_yaml_path(path), path.name)
            watchlisted = [t.name for t in targets.targets if t.cohort == WATCHLIST_COHORT]
            if watchlisted:
                raise ConfigError(
                    f"{path.name} may not contain cohort {WATCHLIST_COHORT} targets "
                    f"(they belong in jmip-data config/watchlist.yaml): {watchlisted}"
                )
            validate_target_industries(targets, self.collection, path.name)
            self._extractor_targets = targets
            self._extractor_targets_path = path
        return self._extractor_targets

    @property
    def watchlist_path(self) -> Path | None:
        """Return ``<JMIP_PIPELINE_DATA_DIR>/config/watchlist.yaml``, or None when unset."""
        pipeline_dir = os.getenv("JMIP_PIPELINE_DATA_DIR", "").strip()
        if not pipeline_dir:
            return None
        return self._anchor(Path(pipeline_dir).expanduser()) / "config" / "watchlist.yaml"

    @property
    def watchlist_targets(self) -> WatchlistConfig:
        """Return the private watchlist targets and queries (none when unset or missing).

        Read on every access (it is small) so a changed environment never serves a stale list.
        """
        path = self.watchlist_path
        if path is None or not path.is_file():
            return WatchlistConfig()
        # Errors from this private file never quote it (no YAML snippet, no chained cause).
        try:
            data = self._read_yaml_path(path)
        except ConfigError:
            raise ConfigError(f"{path.name} is not a readable YAML mapping") from None
        try:
            targets = parse_watchlist(
                data, market_query_names=[query.name for query in self.collection.queries]
            )
        except WatchlistError as exc:
            raise ConfigError(f"Invalid configuration in {path.name}: {exc}") from None
        validate_target_industries(targets, self.collection, path.name, redact=True)
        return targets

    def _anchor(self, path: Path) -> Path:
        return path if path.is_absolute() else self.project_root / path

    def reload(self) -> None:
        """Clear cached configuration so files are loaded again on next access."""
        self._settings = None
        self._sources = None
        self._skills = None
        self._data_quality = None
        self._bayesian = None
        self._requirements = None
        self._feed = None
        self._dashboard = None
        self._labels = None
        self._lifecycle = None
        self._companies = None
        self._salary = None
        self._locations = None
        self._titles = None
        self._collection = None
        self._logging = None
        self._extractor_targets = None
        self._extractor_targets_path = None

    def _read_yaml(self, filename: str) -> dict[str, Any]:
        """Read one YAML file from the configured config directory."""
        return self._read_yaml_path(self._config_dir / filename)

    @staticmethod
    def _read_yaml_path(path: Path) -> dict[str, Any]:
        """Read one YAML mapping from a path."""
        if not path.exists():
            raise ConfigError(f"Missing configuration file: {path}")
        try:
            with path.open("r", encoding="utf-8") as file:
                data = yaml.safe_load(file) or {}
        except yaml.YAMLError as exc:
            raise ConfigError(f"Invalid YAML in {path}: {exc}") from exc
        if not isinstance(data, dict):
            raise ConfigError(f"Configuration file must contain a mapping: {path}")
        return data

    def _apply_settings_overrides(self, data: dict[str, Any]) -> dict[str, Any]:
        """Apply supported JMIP_* environment variable overrides to settings data."""
        overrides: dict[str, tuple[str, ...]] = {
            "JMIP_ENVIRONMENT": ("environment",),
            "JMIP_LOGGING_LEVEL": ("logging", "level"),
            "JMIP_STORAGE_DEFAULT": ("storage", "default"),
            "JMIP_SCRAPING_MAX_RETRIES": ("scraping", "max_retries"),
            "JMIP_SCRAPING_CHECKPOINT_INTERVAL": ("scraping", "checkpoint_interval"),
        }
        for env_name, path in overrides.items():
            value = os.getenv(env_name)
            if value is None:
                continue
            cursor: dict[str, Any] = data
            for key in path[:-1]:
                cursor = cursor.setdefault(key, {})
            cursor[path[-1]] = self._coerce_env_value(value)
        pipeline_dir = os.getenv("JMIP_PIPELINE_DATA_DIR", "").strip()
        if pipeline_dir:
            # Bronze, Silver, Gold, and checkpoints live in a separate data repository
            # (see .github/workflows/collect.yml); private and cache folders stay local.
            root = Path(pipeline_dir).expanduser()
            paths = data.setdefault("paths", {})
            for key, folder in PIPELINE_DATA_FOLDERS.items():
                paths[key] = str(root / folder)
        return data

    @staticmethod
    def _coerce_env_value(value: str) -> str | int | float | bool:
        """Coerce environment variable strings into common scalar types."""
        normalized = value.strip()
        if normalized.lower() in {"true", "false"}:
            return normalized.lower() == "true"
        try:
            return int(normalized)
        except ValueError:
            pass
        try:
            return float(normalized)
        except ValueError:
            return normalized

    @staticmethod
    def _validate(model: type[TConfigModel], data: dict[str, Any], filename: str) -> TConfigModel:
        """Validate configuration data with a Pydantic model."""
        try:
            return model.model_validate(data)
        except ValidationError as exc:
            raise ConfigError(f"Configuration validation failed for {filename}: {exc}") from exc
