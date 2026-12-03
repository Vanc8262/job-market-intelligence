"""Resume ingestion, review rules, and the dashboard review API."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from models.candidate import (
    ExtractionStatus,
    ResumeMediaType,
    ReviewApproval,
    ReviewDraft,
    ReviewSection,
    ReviewStatus,
)
from profiles import (
    ProfileRecordNotFoundError,
    ProfileRepositoryConflictError,
    ResumeDocumentError,
    ResumeIngestionService,
)
from profiles.documents import DocumentText
from tests.support.resumes import SAMPLE_RESUME, SCANNED_LIKE_TEXT, make_docx, make_pdf

ALL_SECTIONS = [section.value for section in ReviewSection]


@pytest.fixture
def service(tmp_path: Path) -> ResumeIngestionService:
    return ResumeIngestionService(private_root=tmp_path / "private")


def _write(tmp_path: Path, name: str, content: bytes) -> Path:
    path = tmp_path / name
    path.write_bytes(content)
    return path


def test_ingest_stores_private_files_and_dedupes(
    service: ResumeIngestionService, tmp_path: Path
) -> None:
    source = _write(tmp_path, "jordan.pdf", make_pdf(SAMPLE_RESUME))

    first = service.ingest(source, label="Data science v1", activate=True)
    again = service.ingest(source)

    assert first.extraction is not None
    assert first.extraction.status == ExtractionStatus.PASSED
    assert first.activated
    assert first.extraction.facts.section_counts()["experience"] == 2
    folder = service.private_root / first.resume_version.storage_key
    assert (folder / "original.pdf").read_bytes() == source.read_bytes()
    assert "Sunshine Health Analytics" in (folder / "extracted.txt").read_text(encoding="utf-8")
    assert service.profile().active_resume_version_id == first.resume_version.resume_version_id
    assert again.duplicate and not again.activated
    assert again.resume_version.resume_version_id == first.resume_version.resume_version_id
    assert len(service.repository.list_resume_versions(service.profile_id)) == 1
    assert "SUMMARY" not in json.dumps(first.summary())


def test_failed_quality_is_stored_but_never_activated(
    service: ResumeIngestionService, tmp_path: Path
) -> None:
    result = service.ingest(
        _write(tmp_path, "scan.pdf", make_pdf(SCANNED_LIKE_TEXT)), activate=True
    )

    assert result.extraction is not None
    assert result.extraction.status == ExtractionStatus.FAILED
    assert not result.activated
    assert service.profile().active_resume_version_id is None
    with pytest.raises(ProfileRepositoryConflictError, match="failed quality"):
        service.repository.save_review_draft(
            result.extraction.extraction_id,
            ReviewDraft(revision=1, facts=result.extraction.facts),
            profile_id=service.profile_id,
        )


def test_unsupported_and_oversized_files_are_rejected(
    service: ResumeIngestionService, tmp_path: Path
) -> None:
    with pytest.raises(ResumeDocumentError, match="only PDF and DOCX"):
        service.ingest(_write(tmp_path, "resume.pdf", b"not a pdf at all"))
    huge = _write(tmp_path, "huge.pdf", b"%PDF-" + b"0" * (service.limits.max_file_size_bytes + 1))
    with pytest.raises(ResumeDocumentError, match="limit"):
        service.ingest(huge)
    assert service.repository.list_resume_versions(service.profile_id) == []


def test_review_drafts_conflicts_and_approval(
    service: ResumeIngestionService, tmp_path: Path
) -> None:
    result = service.ingest(_write(tmp_path, "jordan.docx", make_docx(SAMPLE_RESUME)))
    assert result.extraction is not None
    extraction = result.extraction
    facts = extraction.facts.model_copy(deep=True)
    facts.skills = [skill for skill in facts.skills if skill.canonical != "R"]

    saved = service.repository.save_review_draft(
        extraction.extraction_id,
        ReviewDraft(revision=1, facts=facts, approved_sections=[ReviewSection.SKILLS]),
        profile_id=service.profile_id,
    )
    assert saved.revision == 2
    assert saved.review_status == ReviewStatus.PENDING
    assert "R" not in {skill.canonical for skill in saved.facts.skills}

    with pytest.raises(ProfileRepositoryConflictError, match="out of date"):
        service.repository.save_review_draft(
            extraction.extraction_id,
            ReviewDraft(revision=1, facts=facts),
            profile_id=service.profile_id,
        )
    with pytest.raises(ValidationError, match="missing: experience"):
        ReviewApproval(revision=2, facts=facts, approved_sections=[ReviewSection.SKILLS])
    with pytest.raises(ProfileRecordNotFoundError):
        service.repository.save_review_draft(
            extraction.extraction_id,
            ReviewDraft(revision=2, facts=facts),
            profile_id="someone-else",
        )

    approved = service.repository.approve_review(
        extraction.extraction_id,
        ReviewApproval(revision=2, facts=facts, approved_sections=list(ReviewSection)),
        profile_id=service.profile_id,
    )
    assert approved.review_status == ReviewStatus.APPROVED
    assert approved.approved_at is not None
    assert service.repository.latest_approved_extraction(result.resume_version.resume_version_id)
    with pytest.raises(ProfileRepositoryConflictError, match="approved, superseded"):
        service.repository.save_review_draft(
            extraction.extraction_id,
            ReviewDraft(revision=3, facts=facts),
            profile_id=service.profile_id,
        )


def test_reextract_adds_a_new_pending_extraction(
    service: ResumeIngestionService, tmp_path: Path
) -> None:
    result = service.ingest(_write(tmp_path, "jordan.pdf", make_pdf(SAMPLE_RESUME)))
    version_id = result.resume_version.resume_version_id

    fresh = service.reextract(version_id)

    extractions = service.repository.list_extractions(version_id)
    assert len(extractions) == 2
    assert fresh.review_status == ReviewStatus.PENDING
    assert fresh.text_sha256 == extractions[1].text_sha256
    assert extractions[1].superseded  # the older pending review leaves the queue
    assert not extractions[1].can_review


def _approve(service: ResumeIngestionService, extraction_id: str) -> None:
    extraction = service.repository.get_extraction(extraction_id)
    service.repository.approve_review(
        extraction_id,
        ReviewApproval(
            revision=extraction.revision,
            facts=extraction.facts,
            approved_sections=list(ReviewSection),
        ),
        profile_id=service.profile_id,
    )


def test_supersede_hides_an_extraction_and_can_be_undone(
    service: ResumeIngestionService, tmp_path: Path
) -> None:
    result = service.ingest(_write(tmp_path, "jordan.pdf", make_pdf(SAMPLE_RESUME)))
    assert result.extraction is not None
    extraction_id = result.extraction.extraction_id
    version_id = result.resume_version.resume_version_id
    _approve(service, extraction_id)

    hidden = service.repository.set_superseded(extraction_id, True, profile_id=service.profile_id)
    assert hidden.superseded and hidden.superseded_at is not None
    assert service.repository.latest_approved_extraction(version_id) is None
    with pytest.raises(ProfileRecordNotFoundError):
        service.repository.set_superseded(extraction_id, False, profile_id="someone-else")

    restored = service.repository.set_superseded(
        extraction_id, False, profile_id=service.profile_id
    )
    assert not restored.superseded and restored.superseded_at is None
    assert restored.review_status == ReviewStatus.APPROVED
    assert service.repository.latest_approved_extraction(version_id) is not None


def test_revising_an_approved_review_replaces_it_once_approved(
    service: ResumeIngestionService, tmp_path: Path
) -> None:
    result = service.ingest(_write(tmp_path, "jordan.pdf", make_pdf(SAMPLE_RESUME)))
    assert result.extraction is not None
    original_id = result.extraction.extraction_id
    version_id = result.resume_version.resume_version_id
    _approve(service, original_id)

    revision = service.revise(original_id)

    assert revision.can_review and revision.revised_from_extraction_id == original_id
    assert revision.facts == service.repository.get_extraction(original_id).facts
    assert service.extracted_text(version_id, revision.text_sha256)
    # Until the revision is approved, the original approval still counts.
    approved = service.repository.latest_approved_extraction(version_id)
    assert approved is not None and approved.extraction_id == original_id

    _approve(service, revision.extraction_id)

    approved = service.repository.latest_approved_extraction(version_id)
    assert approved is not None and approved.extraction_id == revision.extraction_id
    assert service.repository.get_extraction(original_id).superseded


def test_edited_text_becomes_a_new_derived_version(
    service: ResumeIngestionService, tmp_path: Path
) -> None:
    result = service.ingest(_write(tmp_path, "jordan.pdf", make_pdf(SAMPLE_RESUME)))
    source_id = result.resume_version.resume_version_id
    text = service.extracted_text(source_id).replace("Apache Airflow", "Apache Airflow, Kafka")

    edited = service.create_edited_version(source_id, text)

    version = edited.resume_version
    assert not edited.duplicate and edited.extraction is not None
    assert version.media_type == ResumeMediaType.TXT
    assert version.derived_from_resume_version_id == source_id
    assert version.label.endswith("(edited)")
    assert "Kafka" in service.extracted_text(version.resume_version_id)
    assert edited.extraction.status == ExtractionStatus.PASSED
    # The original upload is untouched, and identical text is not stored twice.
    assert "Kafka" not in service.extracted_text(source_id)
    assert service.create_edited_version(source_id, text).duplicate
    # An edited version can be re-parsed like any other.
    again = service.reextract(version.resume_version_id)
    assert again.text_sha256 == edited.extraction.text_sha256
    with pytest.raises(ResumeDocumentError, match="empty"):
        service.create_edited_version(source_id, "   ")


def test_only_an_approved_version_can_be_made_active(
    service: ResumeIngestionService, tmp_path: Path
) -> None:
    result = service.ingest(_write(tmp_path, "jordan.pdf", make_pdf(SAMPLE_RESUME)))
    assert result.extraction is not None
    version_id = result.resume_version.resume_version_id
    with pytest.raises(ProfileRepositoryConflictError, match="approve"):
        service.activate_approved(version_id)

    _approve(service, result.extraction.extraction_id)
    service.activate_approved(version_id)

    assert service.profile().active_resume_version_id == version_id


def test_reextract_keeps_the_text_each_extraction_was_parsed_from(
    service: ResumeIngestionService, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = service.ingest(_write(tmp_path, "jordan.pdf", make_pdf(SAMPLE_RESUME)))
    version_id = first.resume_version.resume_version_id
    assert first.extraction is not None
    original = service.extracted_text(version_id)
    folder = service.private_root / first.resume_version.storage_key
    # Data stored before per-extraction text files existed has only extracted.txt.
    (folder / f"extracted-{first.extraction.text_sha256[:16]}.txt").unlink()
    changed = DocumentText(ResumeMediaType.PDF, original + "\nAWARDS\nDean's List", 1, False)
    monkeypatch.setattr("profiles.service.extract_document_text", lambda *_: changed)

    fresh = service.reextract(version_id)

    assert service.extracted_text(version_id, first.extraction.text_sha256) == original
    assert service.extracted_text(version_id, fresh.text_sha256) == changed.text
    assert service.extracted_text(version_id) == changed.text
    with pytest.raises(FileNotFoundError):
        service.extracted_text(version_id, "0" * 64)
