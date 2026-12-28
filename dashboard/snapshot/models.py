"""Shape of snapshot.json (design section 4).

Every object rejects unknown fields. Shares are numbers in 0..1, counts are never
negative, and a section that could not be built is ``null`` with a sentence in
``issues``. This module imports only Pydantic, so ``utils.config`` can use it.
"""

from __future__ import annotations

from datetime import date as Date  # noqa: N812 - a field is named `date`
from typing import Annotated, Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

SECTION_NAMES: tuple[str, ...] = (
    "overview",
    "skills",
    "roles",
    "employers",
    "locations_pay",
    "pipeline",
    "project",
)
# The places on the site that carry an "i Limits" note (config/dashboard.yaml `limits`).
LIMIT_PLACES: tuple[str, ...] = (
    "overview.lead",
    "overview.skills_by_family",
    "overview.roles",
    "overview.where_pay",
    "skills.top",
    "skills.by_family",
    "roles.families",
    "roles.seniority",
    "employers.list",
    "locations_pay.places",
    "locations_pay.salary",
    "pipeline.status",
)

Share = Annotated[float, Field(ge=0, le=1)]
Count = Annotated[int, Field(ge=0)]


class Strict(BaseModel):
    """Base of every snapshot object: unknown fields and non-finite numbers are errors."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Interval(Strict):
    """A posterior mean share and its credible interval."""

    mean: Share
    low: Share
    high: Share

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if not self.low <= self.mean <= self.high:
            raise ValueError("an interval needs low <= mean <= high")
        return self


class CountShare(Strict):
    """One labelled group of postings."""

    label: str
    postings: Count
    share: Share


class BuildInfo(Strict):
    """The run and commits that produced a snapshot."""

    run_id: str
    run_url: str
    jmip_commit: str | None
    data_commit: str | None


class Overview(Strict):
    """Home figures."""

    lead: str
    market_postings: Count
    employers: Count
    distinct_skills: Count
    remote_or_hybrid_share: Share
    usd_median_midpoint: float | None
    usd_postings: Count
    pay_disclosed_share: Share


class SkillShare(Strict):
    """One skill's share of market postings."""

    skill: str
    postings: Count
    share: Share
    interval: Interval | None
    explicit: Count | None
    inferred: Count | None
    categories: list[str]


class FamilyCell(Strict):
    """One skill within one role family."""

    family: str
    family_postings: Count
    skill_postings: Count
    interval: Interval


class SkillByFamily(Strict):
    """One skill's row of the heat table."""

    skill: str
    cells: list[FamilyCell]


class Skills(Strict):
    """Which skills are in demand, and how sure the estimate is."""

    market_postings: Count
    distinct_skills: Count
    coverage_share: Share
    credible_level: Share
    model_stage: str
    model_version: str
    top: list[SkillShare]
    by_family: list[SkillByFamily]
    families: list[str]  # column order of the heat table
    categories: list[CountShare]


class TitleRow(Strict):
    """One normalized title."""

    title: str
    postings: Count
    share: Share
    variants: Count


class Roles(Strict):
    """Which roles are hiring."""

    families: list[CountShare]  # classified families only
    unclassified: CountShare  # the `other` family, always shown as its own row
    seniority: list[CountShare]
    distinct_titles: Count
    titles: list[TitleRow]


class EmployerRow(Strict):
    """One market employer."""

    employer: str
    postings: Count
    share: Share
    remote: Count
    salary_listed: Count


class Employers(Strict):
    """Who is hiring."""

    distinct_employers: Count
    employers: list[EmployerRow]


class CurrencyPay(Strict):
    """Stated pay in one currency; currencies are never converted."""

    currency: str
    postings: Count
    median: float
    average: float
    minimum: float
    maximum: float


class EmployerPay(Strict):
    """Stated USD pay of one employer."""

    employer: str
    currency: Literal["USD"]
    postings: Count
    median: float
    minimum: float
    maximum: float


class LocationsPay(Strict):
    """Where the roles are and what they pay."""

    workplace: list[CountShare]
    regions: list[CountShare]
    cities: list[CountShare]
    postings_with_salary: Count
    postings_without_salary: Count
    pay_disclosed_share: Share
    currencies: list[CurrencyPay]
    employer_pay: list[EmployerPay]


class Stage(Strict):
    """One stage of the latest run."""

    name: str
    status: Literal["passed", "failed", "unknown"]
    finished_at: AwareDatetime | None
    detail: str


class QualityMetric(Strict):
    """One quality gate metric."""

    name: str
    value: float | None  # None when the run could not measure it
    threshold: float | None
    comparison: Literal["minimum", "maximum", "informational"]
    blocking: bool  # a failed blocking metric fails the quality gate
    numerator: int | None
    denominator: int | None
    passed: bool
    # The advisory Bayesian check of the same name, or None when there is none.
    # "estimate" is its verdict for informational metrics, which have no threshold to meet.
    verdict: Literal["pass", "fail", "uncertain", "estimate"] | None


class BoardWatch(Strict):
    """A board that is not collecting normally."""

    target: str
    state: Literal["stale", "suspicious", "dead_candidate", "dead"]


class RunSummary(Strict):
    """One earlier run of the collection workflow, as GitHub Actions reports it."""

    run_id: str
    started_at: AwareDatetime | None
    finished_at: AwareDatetime | None
    conclusion: Literal["success", "failure", "cancelled", "skipped", "unknown"]
    url: str | None


class Pipeline(Strict):
    """Whether today's data is healthy."""

    status: Literal["green", "amber", "red", "unknown"]
    reasons: list[str]
    run_started_at: AwareDatetime | None
    run_finished_at: AwareDatetime | None
    targets_attempted: Count
    targets_succeeded: Count
    targets_failed: Count
    stages: list[Stage]
    quality_passed: bool
    quality: list[QualityMetric]
    decision_basis: str | None  # what decided the gate: "rules" or "bayesian"
    run_history: list[RunSummary] | None  # None until the workflow passes GitHub's data
    lifecycle_events: dict[str, Count]
    board_counts: dict[str, Count]
    boards_to_watch: list[BoardWatch]
    excluded_watchlist: Count
    excluded_inactive: Count
    excluded_dead_board: Count
    next_run_at: AwareDatetime | None

    @model_validator(mode="after")
    def _explained(self) -> Self:
        if self.status in ("red", "amber") and not self.reasons:
            raise ValueError(f"a {self.status} status needs at least one reason")
        return self


class ProjectItem(Strict):
    """One phase or part of the project (also an entry of `project_status` in config)."""

    name: str
    status: Literal["done", "in_progress", "waiting", "not_started"]
    progress: Share | None
    note: str | None
    date: Date | None  # a key date: when it was finished or is due


class Project(Strict):
    """Where the work stands."""

    items: list[ProjectItem]
    labels_done: Count | None
    labels_target: Count | None


class Snapshot(Strict):
    """The whole of snapshot.json."""

    schema_version: Literal["1"]
    built_at: AwareDatetime
    built_by: BuildInfo | None
    gold_generated_at: AwareDatetime | None  # when the Gold data behind the figures was built
    stale_after_hours: Annotated[int, Field(gt=0)]  # older than this, the site shows amber
    issues: list[str]
    limits: dict[str, list[str]]
    overview: Overview | None
    skills: Skills | None
    roles: Roles | None
    employers: Employers | None
    locations_pay: LocationsPay | None
    pipeline: Pipeline | None
    project: Project | None
