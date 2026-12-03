"""Tests for owner corrections of Phase 6.3 requirement verdicts (private labels)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from comparison.labels import (
    LabelAction,
    LabelSource,
    RequirementLabel,
    RequirementLabelStore,
    RequirementVerdict,
    find_requirement,
    labels_path,
)

SQL_LINE = "3+ years of experience with SQL"
DEGREE_LINE = "Bachelor's degree in Statistics or a related field"
TRAIT_LINE = "Curious and comfortable with ambiguity"


def _comparisons() -> dict[str, object]:
    return {
        "generated_at": "2026-10-20T10:30:00+00:00",
        "model": {"name": "application_comparison", "version": "1.3.0", "settings_hash": "abc123"},
        "resume": {"resume_version_id": "resume-v1", "extraction_id": "ext-1", "years": 4},
        "jobs": {
            "job-1": {
                "fit_score": 72.0,
                "band": "moderate",
                "dimensions": {
                    "requirements": {
                        "score": 0.6,
                        "items": [
                            {"text": SQL_LINE, "required": True, "kind": "skill", "status": "met"},
                            {
                                "text": DEGREE_LINE,
                                "required": True,
                                "kind": "degree",
                                "status": "partial",
                            },
                            {
                                "text": TRAIT_LINE,
                                "required": False,
                                "kind": "trait",
                                "status": "self_assess",
                            },
                        ],
                    }
                },
            }
        },
    }


def _lines(path: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_record_takes_the_prediction_from_the_stored_comparison(tmp_path: Path) -> None:
    store = RequirementLabelStore(labels_path(tmp_path))
    labeled_at = datetime(2026, 10, 23, 17, 0, tzinfo=UTC)

    label = store.record(_comparisons(), "job-1", DEGREE_LINE, "missing", now=labeled_at)

    assert store.path == tmp_path / "labels" / "requirement_labels.jsonl"
    assert label.predicted_status == "partial"
    assert label.corrected_status == "missing"
    assert label.agrees is False
    [line] = _lines(store.path)
    assert line == {
        "schema_version": 2,
        "action": "label",
        "source": "drawer",
        "sampled": False,
        "sample_seed": None,
        "note": None,
        "job_id": "job-1",
        "requirement": DEGREE_LINE,
        "predicted_status": "partial",
        "corrected_status": "missing",
        "agrees": False,
        "kind": "degree",
        "required": True,
        "model_version": "1.3.0",
        "settings_hash": "abc123",
        "resume_version_id": "resume-v1",
        "labeled_at": "2026-10-23T17:00:00Z",
    }


def test_agreeing_records_the_predicted_status(tmp_path: Path) -> None:
    store = RequirementLabelStore(labels_path(tmp_path))

    label = store.record(_comparisons(), "job-1", SQL_LINE, "met")

    assert label.agrees is True
    assert label.corrected_status == label.predicted_status == "met"


def test_self_assess_lines_can_be_labeled(tmp_path: Path) -> None:
    store = RequirementLabelStore(labels_path(tmp_path))

    label = store.record(_comparisons(), "job-1", TRAIT_LINE, "met")

    assert label.predicted_status == "self_assess"
    assert label.kind == "trait"
    assert label.agrees is False


def test_log_is_append_only_and_the_newest_label_wins(tmp_path: Path) -> None:
    store = RequirementLabelStore(labels_path(tmp_path))
    store.record(_comparisons(), "job-1", DEGREE_LINE, "missing")
    store.record(_comparisons(), "job-1", SQL_LINE, "met")
    store.record(_comparisons(), "job-1", DEGREE_LINE, "partial")

    history = [line["corrected_status"] for line in _lines(store.path)]
    latest = store.latest_for("job-1")

    assert history == ["missing", "met", "partial"]
    assert latest[DEGREE_LINE].corrected_status == "partial"
    assert latest[DEGREE_LINE].agrees is True
    assert store.latest_for("job-2") == {}


def test_unknown_requirements_and_statuses_are_rejected(tmp_path: Path) -> None:
    store = RequirementLabelStore(labels_path(tmp_path))

    with pytest.raises(LookupError):
        store.record(_comparisons(), "job-1", "A line the model never saw", "met")
    with pytest.raises(LookupError):
        store.record(_comparisons(), "job-404", SQL_LINE, "met")
    with pytest.raises(LookupError):
        store.record(None, "job-1", SQL_LINE, "met")
    with pytest.raises(ValueError, match="met, partial, missing, or not_requirement"):
        store.record(_comparisons(), "job-1", SQL_LINE, "self_assess")
    assert not store.path.exists()


def test_lines_the_parser_should_not_have_picked_up_can_be_marked(tmp_path: Path) -> None:
    store = RequirementLabelStore(labels_path(tmp_path))

    label = store.record(_comparisons(), "job-1", SQL_LINE, "not_requirement", note="perks")

    assert label.corrected_status == "not_requirement"
    assert label.not_requirement is True
    assert label.agrees is False
    assert store.latest_for("job-1")[SQL_LINE].not_requirement is True
    # Withdrawing the mark puts the line back to unlabeled, like any other label.
    store.withdraw("job-1", SQL_LINE)
    assert store.latest_for("job-1") == {}


def test_a_torn_final_line_is_skipped_but_other_damage_is_reported(tmp_path: Path) -> None:
    store = RequirementLabelStore(labels_path(tmp_path))
    store.record(_comparisons(), "job-1", SQL_LINE, "met")
    with store.path.open("a", encoding="utf-8") as stream:
        stream.write('{"schema_version": 1, "job_id": "job-1", "requ')

    assert [label.requirement for label in store.all()] == [SQL_LINE]

    store.path.write_text('{"broken": true}\n' + store.path.read_text(), encoding="utf-8")
    with pytest.raises(ValueError, match="line 1"):
        store.all()


def test_find_requirement_matches_exact_text() -> None:
    assert find_requirement(_comparisons(), "job-1", SQL_LINE) == {
        "text": SQL_LINE,
        "required": True,
        "kind": "skill",
        "status": "met",
    }
    assert find_requirement(_comparisons(), "job-1", SQL_LINE.upper()) is None


V1_LINE = {
    "schema_version": 1,
    "job_id": "job-1",
    "requirement": SQL_LINE,
    "predicted_status": "met",
    "corrected_status": "met",
    "agrees": True,
    "kind": "skill",
    "required": True,
    "model_version": "1.3.0",
    "settings_hash": "abc123",
    "resume_version_id": "resume-v1",
    "labeled_at": "2026-10-23T17:00:00Z",
}


def test_schema_v1_lines_still_load_as_drawer_labels(tmp_path: Path) -> None:
    store = RequirementLabelStore(labels_path(tmp_path))
    store.path.parent.mkdir(parents=True)
    store.path.write_text(json.dumps(V1_LINE) + "\n", encoding="utf-8")
    store.record(_comparisons(), "job-1", DEGREE_LINE, "missing", source=LabelSource.LABELS_TAB)

    old, new = store.all()

    assert (old.schema_version, old.action, old.source, old.sampled) == (
        1,
        "label",
        "drawer",
        False,
    )
    assert (new.schema_version, new.source) == (2, "labels_tab")
    assert set(store.latest_for("job-1")) == {SQL_LINE, DEGREE_LINE}


def test_notes_are_trimmed_and_capped(tmp_path: Path) -> None:
    store = RequirementLabelStore(labels_path(tmp_path))

    label = store.record(
        _comparisons(), "job-1", DEGREE_LINE, "missing", note="  degree in\nEconomics  "
    )
    blank = store.record(_comparisons(), "job-1", SQL_LINE, "met", note="   ")

    assert label.note == "degree in Economics"
    assert blank.note is None
    with pytest.raises(ValidationError):
        store.record(_comparisons(), "job-1", SQL_LINE, "met", note="x" * 501)


def test_withdraw_hides_the_line_and_relabeling_restores_it(tmp_path: Path) -> None:
    store = RequirementLabelStore(labels_path(tmp_path))
    store.record(_comparisons(), "job-1", DEGREE_LINE, "missing")

    withdrawal = store.withdraw("job-1", DEGREE_LINE, note="misread the line")

    assert withdrawal.action == "withdraw"
    assert withdrawal.corrected_status is None and withdrawal.agrees is None
    assert withdrawal.predicted_status == "partial"
    assert withdrawal.kind == "degree"
    assert withdrawal.note == "misread the line"
    assert store.latest_for("job-1") == {}
    with pytest.raises(LookupError):
        store.withdraw("job-1", DEGREE_LINE)

    store.record(_comparisons(), "job-1", DEGREE_LINE, "partial")

    assert store.latest_for("job-1")[DEGREE_LINE].corrected_status == "partial"
    assert [line["action"] for line in _lines(store.path)] == ["label", "withdraw", "label"]


def test_withdraw_works_for_lines_missing_from_the_comparison(tmp_path: Path) -> None:
    store = RequirementLabelStore(labels_path(tmp_path))
    store.record(_comparisons(), "job-1", SQL_LINE, "met")

    # The posting closed: the label can still be withdrawn from the log.
    store.withdraw("job-1", SQL_LINE)

    assert store.latest_for("job-1") == {}
    with pytest.raises(LookupError):
        store.withdraw("job-404", SQL_LINE)


def test_label_entries_must_be_consistent() -> None:
    base = {**V1_LINE, "schema_version": 2}
    with pytest.raises(ValidationError, match="corrected_status"):
        RequirementLabel.model_validate({**base, "corrected_status": None})
    with pytest.raises(ValidationError, match="no verdict"):
        RequirementLabel.model_validate({**base, "action": "withdraw"})
    with pytest.raises(ValidationError, match="sampled"):
        RequirementLabel.model_validate({**base, "sampled": True})
    with pytest.raises(ValidationError, match="v1"):
        RequirementLabel.model_validate({**V1_LINE, "source": "queue"})
    assert RequirementLabel.model_validate({**base, "source": "queue", "sampled": True}).sampled


# The exact bytes a label and a withdrawal have on disk. Produced by the pre-lift
# ``RequirementLabel`` at 24eb5d4 and by the current ``LabelRecord`` subclass alike, so the
# log's field order (header, line fields, labeled_at last) cannot drift silently.
PINNED_LABEL_LINE = (
    '{"schema_version":2,"action":"label","source":"drawer","sampled":false,'
    '"sample_seed":null,"note":"synthetic","job_id":"job-1",'
    '"requirement":"3+ years of Python","predicted_status":"partial",'
    '"corrected_status":"met","agrees":false,"kind":"skill","required":true,'
    '"model_version":"6.3.0","settings_hash":"abc123","resume_version_id":"resume-v1",'
    '"labeled_at":"2026-08-01T12:00:00Z"}'
)
PINNED_WITHDRAW_LINE = (
    '{"schema_version":2,"action":"withdraw","source":"labels_tab","sampled":false,'
    '"sample_seed":null,"note":null,"job_id":"job-1","requirement":"3+ years of Python",'
    '"predicted_status":"partial","corrected_status":null,"agrees":null,"kind":null,'
    '"required":null,"model_version":null,"settings_hash":null,"resume_version_id":null,'
    '"labeled_at":"2026-08-02T00:00:00Z"}'
)


def test_label_log_lines_are_pinned_byte_for_byte(tmp_path: Path) -> None:
    store = RequirementLabelStore(tmp_path / "labels.jsonl")
    label = RequirementLabel(
        job_id="job-1",
        requirement="3+ years of Python",
        predicted_status="partial",
        corrected_status=RequirementVerdict.MET,
        agrees=False,
        kind="skill",
        required=True,
        model_version="6.3.0",
        settings_hash="abc123",
        resume_version_id="resume-v1",
        note="synthetic",
        labeled_at=datetime(2026, 8, 1, 12, 0, tzinfo=UTC),
    )
    withdrawal = RequirementLabel(
        action=LabelAction.WITHDRAW,
        source=LabelSource.LABELS_TAB,
        job_id="job-1",
        requirement="3+ years of Python",
        predicted_status="partial",
        labeled_at=datetime(2026, 8, 2, tzinfo=UTC),
    )

    store.append(label)
    store.append(withdrawal)

    assert store.path.read_text(encoding="utf-8") == (
        PINNED_LABEL_LINE + "\n" + PINNED_WITHDRAW_LINE + "\n"
    )
    assert store.parse([PINNED_LABEL_LINE, PINNED_WITHDRAW_LINE]) == [label, withdrawal]
