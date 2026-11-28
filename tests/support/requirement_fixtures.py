"""Synthetic postings whose requirement lines are frozen in requirement_golden.json."""

from __future__ import annotations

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

COMPARISON_POSTING = """About the Role
We build data products for healthcare clinics and patients.
What You'll Do
Build Airflow pipelines that feed our clinical analytics.
To thrive in this role, you have
2+ years of experience building data pipelines
Strong Python and SQL skills
Experience with Spark or Kafka
Bachelor's degree in Computer Science, Statistics, or a related field
Excellent communication with clinical stakeholders
Nice to have
Experience with Snowflake
Benefits
Medical, dental, and vision insurance for you and your family
"""

WORKDAY_TAIL = """What You'll Bring
3+ years of experience with SQL
Primary Location Base Pay Range: $100,000 USD - $150,000 USD
Customer service obsession, with a desire to go
above and beyond
to satisfy customer needs.
If you need an accommodation during the hiring process, please let us know
as far in advance as possible.
Our Approach to Flexible Work
With Flex Work, we spend at least half of our time each quarter in the office
with our customers, prospects, and partners (depending on role).
Pursuant to applicable Fair Chance law, we consider applicants with arrest and conviction records.
Are you being referred to one of our roles? Ask about our Employee Referral process!
In addition, Example Health will never ask candidates to pay a recruiting fee.
"""

CONTINUATION = (
    "Requirements:\n"
    "experience with dbt and Airflow\n"
    "Strong SQL skills.\n"
    "familiarity with Looker or Tableau\n"
)

YEARS_ON_SKILLS = (
    "What We're Looking For\n"
    "8+ years of Python experience\n"
    "At Example Health, we know great candidates come from many backgrounds\n"
    "Please be ready to discuss a project you led\n"
)

# name -> (description text, Lever-style qualifications)
FIXTURES: dict[str, tuple[str, list[str]]] = {
    "comparison_posting": (COMPARISON_POSTING, []),
    "lever_qualifications": (
        COMPARISON_POSTING,
        ["Python and SQL", "Kubernetes is a plus"],
    ),
    "lever_boilerplate": (
        COMPARISON_POSTING,
        ["Python and SQL", "We will never ask applicants to pay a recruiting fee"],
    ),
    "flat_text": (
        "We are hiring. Candidates need 3+ years of experience with Python. Lunch is free.",
        [],
    ),
    "flat_boilerplate": (
        "Candidates need 3+ years of experience with Python. "
        "Applicants with arrest and conviction records will be considered under Fair Chance law.",
        [],
    ),
    "no_requirements": ("Description forthcoming.", []),
    "repeated_qualifications": (
        COMPARISON_POSTING,
        ["Python and SQL"] * 3 + [f"Skill line {i} with SQL" for i in range(50)],
    ),
    "workday_tail": (WORKDAY_TAIL, []),
    "continuation": (CONTINUATION, []),
    "years_on_skills": (YEARS_ON_SKILLS, []),
    "keyword_only": ("We use Python and SQL every day.", []),
    "trait_understanding": (
        COMPARISON_POSTING.replace(
            "Excellent communication with clinical stakeholders",
            "Understanding of how technical decisions impact the user of what you're building",
        ),
        [],
    ),
    "comparable_platforms": (
        COMPARISON_POSTING.replace(
            "Experience with Spark or Kafka",
            "Hands-on experience with Foundry, Contour, or comparable analytics platforms",
        ),
        [],
    ),
    "graduation_and_fields": (
        "What you'll need\n"
        "3+ years of experience with Python and SQL\n"
        "Bachelor's degree in Computer Science, Statistics, or a related field\n"
        "Comfort with APIs, data pipelines, and cloud infrastructure\n"
        "You approach problems with curiosity\n"
        "Must be graduating in December 2027 or Spring 2028\n"
        "A track record of owning projects from start to finish\n"
        "Nice to have\n"
        "Experience with Airflow or dbt is a plus\n",
        [],
    ),
}


def build_posting(text: str, qualifications: list[str]) -> JobPosting:
    """A normalized synthetic posting for ``text`` and ``qualifications``."""
    raw = JobPosting(
        metadata=PostingMetadata(job_id="job-1"),
        source=SourceInfo(name="fixture", source_type=SourceType.ATS, external_id="job-1"),
        company=CompanyInfo(name="Example Health", normalized_name="Example Health"),
        position=PositionInfo(title="Data Engineer"),
        description=DescriptionInfo(clean_text=text, qualifications=qualifications),
        skills=SkillInfo(),
    )
    return JobPostingNormalizer().normalize(raw)
