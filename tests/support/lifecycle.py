"""Synthetic postings and collection summaries shared by lifecycle and CLI tests."""

from __future__ import annotations

from datetime import datetime

from models.job_posting import (
    CompanyInfo,
    DescriptionInfo,
    JobPosting,
    PositionInfo,
    PostingMetadata,
    PostingStatus,
    SourceInfo,
    SourceType,
)


def posting(at: datetime, description: str = "Build data systems with Python.") -> JobPosting:
    """Return one canonical lifecycle fixture."""
    return JobPosting(
        metadata=PostingMetadata(
            job_id="job-1",
            status=PostingStatus.ACTIVE,
            first_seen_at=at,
            last_seen_at=at,
        ),
        source=SourceInfo(
            name="lever",
            source_type=SourceType.ATS,
            external_id="external-1",
            url="https://jobs.example.com/external-1",
        ),
        company=CompanyInfo(name="Example", normalized_name="Example"),
        position=PositionInfo(title="Data Engineer", normalized_title="Data Engineer"),
        description=DescriptionInfo(clean_text=description),
        created_at=at,
        updated_at=at,
    ).with_derived_metadata()


def numbered_posting(at: datetime, number: int, source: str = "workday") -> JobPosting:
    """Return a posting with its own job id and external id."""
    item = posting(at)
    item.metadata.job_id = f"job-{number}"
    item.source.name = source
    item.source.external_id = f"external-{number}"
    return item


def target_summary(
    run_id: str,
    at: datetime,
    *,
    query_names: list[str],
    observed: list[int],
    profile_name: str = "new-profile",
    census: bool = False,
    succeeded: bool = True,
    full_scope: bool | None = None,
) -> dict[str, object]:
    """Return evidence for one Workday-style target with several queries."""
    return {
        "run_id": run_id,
        "profile_name": profile_name,
        "finished_at": at.isoformat(),
        "targets": [
            {
                "target": "example-workday",
                "source": "workday",
                "succeeded": succeeded,
                "collection_mode": "census" if census else "queried",
                **({} if full_scope is None else {"full_scope": full_scope}),
                "queries": [{"query_name": name, "succeeded": succeeded} for name in query_names],
                "discovered_references": [f"external-{number}" for number in observed],
                "observations": [
                    {"reference": f"external-{number}", "job_id": f"job-{number}"}
                    for number in observed
                ],
            }
        ],
    }


def local_summary(run_id: str, at: datetime, observed: list[int]) -> dict[str, object]:
    """Return a laptop-run collection summary for one local Workday-style target."""
    summary = target_summary(
        run_id, at, query_names=["software"], observed=observed, profile_name="fixture-profile"
    )
    summary["mode"] = "local"
    summary["targets"][0]["target"] = "example-local-workday"  # type: ignore[index]
    return summary
