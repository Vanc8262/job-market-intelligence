"""Owner corrections of Phase 6.3 requirement verdicts, kept as labeled data.

Each time the owner agrees with a ✓/◐/✗ verdict, or says it should be another one, the
dashboard appends one JSON line to ``data/private/labels/requirement_labels.jsonl``. The
log is append-only: a later label for the same requirement supersedes the earlier one
when read, and a ``withdraw`` entry takes a line's label back, but nothing is rewritten,
so the full review history stays available for Phase 7 accuracy estimates. Lines hold
posting requirement text, verdicts, and the owner's optional note, never resume text.

Schema v2 adds where a label came from (``source``) and whether the line was drawn at
random by the review queue (``sampled``). Only sampled labels may feed an unbiased
accuracy estimate; drawer labels come from postings the owner chose to open. Both are
set by the server, never taken from the browser. Schema v1 lines read as drawer labels.

Besides ✓/◐/✗, the owner can say a line is ``not_requirement``: the parser picked up
text that is not a requirement at all (benefits, a company blurb). That is a verdict on
extraction, not on matching, so read models count it apart from agree/disagree, and it
points at a boilerplate or heading rule to fix in ``config/requirements.yaml``.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

from pydantic import Field, model_validator

from labeling.store import (
    MAX_NOTE_CHARS,
    LabelAction,
    LabelRecord,
    LabelSource,
    LabelStore,
    clean_note,
)

LABELS_FILE = Path("labels") / "requirement_labels.jsonl"
MAX_REQUIREMENT_CHARS = 2000
VERDICT_ERROR = "corrected_status must be met, partial, missing, or not_requirement"


class RequirementVerdict(StrEnum):
    """A status the owner can assign to one requirement line."""

    MET = "met"
    PARTIAL = "partial"
    MISSING = "missing"
    NOT_REQUIREMENT = "not_requirement"


# Sources a browser request may name. Queue labels are assigned by the server when it
# serves a sampled line (slice 3), so a request can never claim to be one.
CLIENT_SOURCES = frozenset({LabelSource.DRAWER, LabelSource.LABELS_TAB})


class RequirementLabel(LabelRecord):
    """One owner judgment of one requirement line in one posting, or its withdrawal.

    The schema v2 header (action, source, sampled, sample seed, note, time) and its rules
    come from ``LabelRecord``; the line's identity and verdict fields are declared here.
    """

    job_id: str = Field(min_length=1, max_length=200)
    requirement: str = Field(min_length=1, max_length=MAX_REQUIREMENT_CHARS)
    predicted_status: str = Field(min_length=1, max_length=32)
    corrected_status: RequirementVerdict | None = None
    agrees: bool | None = None
    kind: str | None = None
    required: bool | None = None
    model_version: str | None = None
    settings_hash: str | None = None
    resume_version_id: str | None = None

    @model_validator(mode="after")
    def _consistent(self) -> RequirementLabel:
        if self.action is LabelAction.LABEL and (
            self.corrected_status is None or self.agrees is None
        ):
            raise ValueError("a label needs corrected_status and agrees")
        if self.action is LabelAction.WITHDRAW and (
            self.corrected_status is not None or self.agrees is not None
        ):
            raise ValueError("a withdrawal carries no verdict")
        return self

    def key(self) -> tuple[str, str]:
        """Return the labeled line: job id and requirement text."""
        return (self.job_id, self.requirement)

    def group(self) -> tuple[str, str]:
        """Return the queue group: kind and the model's verdict when the line was labeled."""
        return (self.kind or "unknown", self.predicted_status)

    @property
    def not_requirement(self) -> bool:
        """True when the owner says the parser should not have picked this line up."""
        return self.corrected_status is RequirementVerdict.NOT_REQUIREMENT


def labels_path(private_root: Path) -> Path:
    """Return where requirement labels are appended."""
    return private_root / LABELS_FILE


def find_requirement(
    comparisons: Mapping[str, object] | None, job_id: str, requirement: str
) -> dict[str, object] | None:
    """Return the stored comparison item for ``requirement`` in ``job_id``, if present."""
    jobs = comparisons.get("jobs") if comparisons else None
    detail = jobs.get(job_id) if isinstance(jobs, dict) else None
    dimensions = detail.get("dimensions") if isinstance(detail, dict) else None
    section = dimensions.get("requirements") if isinstance(dimensions, dict) else None
    items = section.get("items") if isinstance(section, dict) else None
    for item in items if isinstance(items, list) else []:
        if isinstance(item, dict) and item.get("text") == requirement:
            return item
    return None


class RequirementLabelStore(LabelStore[RequirementLabel]):
    """Append owner labels to a private JSON Lines log and read the latest ones back."""

    def __init__(self, path: Path) -> None:
        """Configure the log location; the file is created on the first label."""
        super().__init__(path, RequirementLabel, name="requirement label")

    def record(
        self,
        comparisons: Mapping[str, object] | None,
        job_id: str,
        requirement: str,
        corrected_status: str,
        *,
        source: LabelSource = LabelSource.DRAWER,
        note: str | None = None,
        sample_seed: int | None = None,
        now: datetime | None = None,
    ) -> RequirementLabel:
        """Label one requirement from the stored comparison and append it to the log.

        ``sample_seed`` marks a review-queue label as randomly sampled; only the queue
        endpoint passes it, after checking the line is the one the sampler drew.

        The predicted status comes from the stored comparison, not from the request, so
        a label always pairs the owner's verdict with what the model actually said.
        """
        try:
            verdict = RequirementVerdict(corrected_status)
        except ValueError as exc:
            raise ValueError(VERDICT_ERROR) from exc
        item = find_requirement(comparisons, job_id, requirement)
        if item is None:
            raise LookupError("This requirement is not in the latest comparison for the posting")
        model = comparisons.get("model") if comparisons else None
        resume = comparisons.get("resume") if comparisons else None
        model = model if isinstance(model, dict) else {}
        resume = resume if isinstance(resume, dict) else {}
        predicted = str(item.get("status"))
        required = item.get("required")
        label = RequirementLabel(
            source=source,
            sampled=sample_seed is not None,
            sample_seed=sample_seed,
            note=clean_note(note),
            job_id=job_id,
            requirement=requirement,
            predicted_status=predicted,
            corrected_status=verdict,
            agrees=predicted == verdict.value,
            kind=_optional_str(item.get("kind")),
            required=required if isinstance(required, bool) else None,
            model_version=_optional_str(model.get("version")),
            settings_hash=_optional_str(model.get("settings_hash")),
            resume_version_id=_optional_str(resume.get("resume_version_id")),
            labeled_at=now or datetime.now(UTC),
        )
        self.append(label)
        return label

    def withdraw(
        self,
        job_id: str,
        requirement: str,
        *,
        source: LabelSource = LabelSource.LABELS_TAB,
        note: str | None = None,
        now: datetime | None = None,
    ) -> RequirementLabel:
        """Take back the active label on one line by appending a withdrawal.

        Works from the log rather than the comparison, so labels on lines that were
        reworded or postings that closed can be withdrawn too. The withdrawal repeats
        the label's prediction and model details so the history stays self-describing.
        """
        with self.lock:
            entries = self.history().get((job_id, requirement), [])
            if not entries or entries[-1].withdrawn:
                raise LookupError("There is no active label on this requirement to withdraw")
            previous = entries[-1]
            entry = RequirementLabel(
                action=LabelAction.WITHDRAW,
                source=source,
                note=clean_note(note),
                job_id=job_id,
                requirement=requirement,
                predicted_status=previous.predicted_status,
                kind=previous.kind,
                required=previous.required,
                model_version=previous.model_version,
                settings_hash=previous.settings_hash,
                resume_version_id=previous.resume_version_id,
                labeled_at=now or datetime.now(UTC),
            )
            self.append(entry)
        return entry

    def all(self) -> list[RequirementLabel]:
        """Return every label in write order (``read``; a torn final line is skipped)."""
        return self.read()

    def latest_for(self, job_id: str) -> dict[str, RequirementLabel]:
        """Return the newest active label per requirement text for one posting.

        A line whose newest entry is a withdrawal is left out, so it reads as unlabeled.
        """
        latest = {label.requirement: label for label in self.all() if label.job_id == job_id}
        return {text: label for text, label in latest.items() if not label.withdrawn}


def _optional_str(value: object) -> str | None:
    return value if isinstance(value, str) else None


__all__ = [
    "CLIENT_SOURCES",
    "MAX_NOTE_CHARS",
    "LabelAction",
    "LabelSource",
    "RequirementLabel",
    "RequirementLabelStore",
    "RequirementVerdict",
    "VERDICT_ERROR",
    "find_requirement",
    "labels_path",
]
