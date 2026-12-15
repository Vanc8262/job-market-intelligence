"""Title family classification and the technical-family list for the market filter."""

import pytest

from models.job_posting import (
    CompanyInfo,
    JobPosting,
    PositionInfo,
    PostingMetadata,
    SourceInfo,
)
from processors import JobPostingNormalizer
from utils.config import Config, ConfigError, validate_technical_families


def _family(title: str) -> str | None:
    posting = JobPosting(
        metadata=PostingMetadata(job_id="job-1"),
        source=SourceInfo(name="lever"),
        company=CompanyInfo(name="Example Co"),
        position=PositionInfo(title=title),
    )
    return JobPostingNormalizer().normalize(posting).position.family


FAMILY_CASES = [
    # data_analytics
    ("Data Analyst", "data_analytics"),
    ("Senior BI Analyst", "data_analytics"),
    ("Business Intelligence Developer", "data_analytics"),
    ("Analytics Manager", "data_analytics"),
    ("GTM Analytics Manager", "data_analytics"),
    ("Financial Analyst", "finance"),
    # security
    ("Security Engineer", "security"),
    ("Application Security Engineer", "security"),
    ("Detection & Response Engineer", "security"),
    ("Cybersecurity Analyst", "security"),
    ("Penetration Tester", "security"),
    ("SOC Analyst", "security"),
    ("Security Operations Center Analyst", "security"),
    ("Security Operations Engineer", "security"),
    ("Software Engineer, Security", "security"),
    ("Software Engineer - Security", "security"),
    ("Security Guard", "operations"),
    ("Physical Security Officer", "operations"),
    # infrastructure
    ("Site Reliability Engineer", "infrastructure"),
    ("DevOps Engineer", "infrastructure"),
    ("Cloud Engineer", "infrastructure"),
    ("Platform Engineer", "infrastructure"),
    ("Systems Administrator", "infrastructure"),
    ("Network Engineer", "infrastructure"),
    ("Infrastructure Engineer", "infrastructure"),
    ("IT Systems Engineer", "infrastructure"),
    ("Systems Engineer, IT", "infrastructure"),
    ("Help Desk Technician", "it_support"),
    ("IT Support Specialist", "it_support"),
    ("Desktop Support", "it_support"),
    # software_engineering
    ("Software Engineer", "software_engineering"),
    ("Frontend Developer", "software_engineering"),
    ("iOS Engineer", "software_engineering"),
    ("QA Automation Engineer", "software_engineering"),
    ("SDET", "software_engineering"),
    # machine_learning, data_engineering, data_science, product_management
    ("Applied Scientist", "machine_learning"),
    ("Machine Learning Engineer", "machine_learning"),
    ("Data Engineer", "data_engineering"),
    ("Data Scientist", "data_science"),
    ("Technical Program Manager", "product_management"),
    ("Product Manager", "product_management"),
    # non-technical coarse families
    ("Product Designer", "design"),
    ("UX Researcher", "design"),
    ("Mechanical Engineer", "physical_engineering"),
    ("Electrical Engineer", "physical_engineering"),
    ("Field Service Technician", "physical_engineering"),
    ("Account Executive", "sales"),
    ("Sales Engineer", "sales"),
    ("Solutions Engineer", "sales"),
    ("Solutions Architect", "sales"),
    ("Accountant", "finance"),
    ("FP&A Manager", "finance"),
    ("Recruiter", "people"),
    ("HR Business Partner", "people"),
    ("Marketing Manager", "marketing"),
    ("Content Marketing Lead", "marketing"),
    ("Paralegal", "legal"),
    ("Corporate Counsel", "legal"),
    ("Registered Nurse", "healthcare"),
    ("Veterinarian", "healthcare"),
    ("Pharmacist", "healthcare"),
    ("Customer Success Manager", "operations"),
    ("Office Manager", "operations"),
    ("Warehouse Associate", "operations"),
    # technical titles with non-technical words in them
    ("Tech Lead Manager, Machine Learning, Growth and Marketing", "machine_learning"),
    ("Technical Program Manager (HR Service Delivery Optimization)", "product_management"),
    (
        "E&I Process Engineer | Recruiting in El Dorado, AR, La Porte, TX & Surrounding Areas",
        "physical_engineering",
    ),
    ("Electrical Engineering Designer", "physical_engineering"),
    ("Embedded Controller Firmware Engineer", "software_engineering"),
    ("Marketing Analytics Manager", "data_analytics"),
    ("Compounding Pharmacy Technician", "healthcare"),
    ("Financial Controller", "finance"),
    # nothing matches
    ("Category Specialist", "other"),
]


@pytest.mark.parametrize(("title", "family"), FAMILY_CASES)
def test_title_family(title: str, family: str) -> None:
    assert _family(title) == family


def test_fallback_family_is_other() -> None:
    assert Config().titles.fallback_family == "other"


def test_technical_families_exist_in_titles() -> None:
    config = Config()
    assert set(config.collection.technical_families) <= set(config.titles.families)
    validate_technical_families(config.collection, config.titles)  # shipped config passes
    broken = config.collection.model_copy(
        update={"technical_families": [*config.collection.technical_families, "astrology"]}
    )
    with pytest.raises(ConfigError, match="astrology"):
        validate_technical_families(broken, config.titles)


def test_classify_title_matches_full_normalization() -> None:
    position = JobPostingNormalizer().classify_title("Senior Data Analyst")
    assert position.family == _family("Senior Data Analyst") == "data_analytics"
    assert position.seniority == "senior"
