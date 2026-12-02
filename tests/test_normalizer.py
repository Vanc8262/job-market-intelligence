"""Tests for configuration-driven job posting normalization."""

import pytest

from models.job_posting import (
    CompanyInfo,
    DescriptionInfo,
    JobPosting,
    LocationInfo,
    PayPeriod,
    PositionInfo,
    PostingMetadata,
    SalaryInfo,
    SkillInfo,
    SourceInfo,
    WorkplaceType,
)
from processors import JobPostingNormalizer
from processors.market import is_us_market


def posting_for_normalization() -> JobPosting:
    """Build a posting containing representative unnormalized values."""
    return JobPosting(
        metadata=PostingMetadata(job_id="job-101"),
        source=SourceInfo(name="lever"),
        company=CompanyInfo(name="  Google LLC  "),
        position=PositionInfo(title="  Senior   ML Engineer "),
        location=LocationInfo(raw="Hybrid - New York, NY"),
        salary=SalaryInfo(
            min_amount=70,
            max_amount=90,
            currency="usd",
            pay_period=PayPeriod.HOURLY,
            raw_text="$70-$90 per hour",
        ),
        description=DescriptionInfo(
            clean_text="Build services with python, SQL, JavaScript, PyTorch, and AWS."
        ),
        skills=SkillInfo(explicit=["python", "Custom Tool", "PYTHON"]),
    )


def test_normalize_applies_all_configured_taxonomies_without_mutating_input() -> None:
    original = posting_for_normalization()

    normalized = JobPostingNormalizer().normalize(original)

    assert original.company.normalized_name is None
    assert original.salary.min_amount == 70
    assert normalized.position.normalized_title == "Machine Learning Engineer"
    assert normalized.position.family == "machine_learning"
    assert normalized.position.seniority == "senior"
    assert normalized.company.name == "  Google LLC  "
    assert normalized.company.normalized_name == "Google"
    assert normalized.location.city == "New York"
    assert normalized.location.region == "NY"
    assert normalized.location.country == "United States"
    assert normalized.location.workplace_type == WorkplaceType.HYBRID
    assert normalized.salary.min_amount == 145600
    assert normalized.salary.max_amount == 187200
    assert normalized.salary.pay_period == PayPeriod.YEARLY


def test_skill_normalization_canonicalizes_deduplicates_and_categorizes() -> None:
    normalized = JobPostingNormalizer().normalize(posting_for_normalization())

    assert normalized.skills.explicit == ["Python", "Custom Tool"]
    # "ML" in the title is the exact-case alias of machine learning.
    assert normalized.skills.inferred == [
        "SQL",
        "JavaScript",
        "machine learning",
        "PyTorch",
        "AWS",
    ]
    assert normalized.skills.categories == {
        "programming_languages": ["Python", "SQL", "JavaScript"],
        "machine_learning": ["machine learning", "PyTorch"],
        "cloud": ["AWS"],
    }
    assert "Java" not in normalized.skills.inferred


def test_salary_normalization_parses_compact_annual_range_and_currency() -> None:
    posting = posting_for_normalization()
    posting.salary = SalaryInfo(raw_text="CAD 120K - 150K annually")

    normalized = JobPostingNormalizer().normalize(posting)

    assert normalized.salary.min_amount == 120000
    assert normalized.salary.max_amount == 150000
    assert normalized.salary.currency == "CAD"
    assert normalized.salary.pay_period == PayPeriod.YEARLY


def test_salary_normalization_annualizes_monthly_values() -> None:
    posting = posting_for_normalization()
    posting.salary = SalaryInfo(
        min_amount=10000,
        max_amount=12000,
        pay_period=PayPeriod.MONTHLY,
    )

    normalized = JobPostingNormalizer().normalize(posting)

    assert normalized.salary.min_amount == 120000
    assert normalized.salary.max_amount == 144000
    assert normalized.salary.pay_period == PayPeriod.YEARLY


def test_salary_raw_period_annualizes_structured_amounts() -> None:
    posting = posting_for_normalization()
    posting.salary = SalaryInfo(
        min_amount=50,
        max_amount=60,
        pay_period=PayPeriod.UNKNOWN,
        raw_text="$50-$60 hourly",
    )

    normalized = JobPostingNormalizer().normalize(posting)

    assert normalized.salary.min_amount == 104000
    assert normalized.salary.max_amount == 124800
    assert normalized.salary.pay_period == PayPeriod.YEARLY


def test_hourly_salary_keeps_posted_amounts_and_period() -> None:
    posting = posting_for_normalization()
    posting.salary = SalaryInfo(raw_text="$20 an hour")

    salary = JobPostingNormalizer().normalize(posting).salary

    assert salary.posted_min_amount == 20
    assert salary.posted_max_amount == 20
    assert salary.posted_pay_period == PayPeriod.HOURLY
    assert salary.min_amount == 41600
    assert salary.pay_period == PayPeriod.YEARLY


def test_monthly_salary_keeps_posted_amounts() -> None:
    posting = posting_for_normalization()
    posting.salary = SalaryInfo(raw_text="$5,000 - $6,000 per month")

    salary = JobPostingNormalizer().normalize(posting).salary

    assert (salary.posted_min_amount, salary.posted_max_amount) == (5000, 6000)
    assert salary.posted_pay_period == PayPeriod.MONTHLY
    assert (salary.min_amount, salary.max_amount) == (60000, 72000)
    assert salary.pay_period == PayPeriod.YEARLY


def test_salary_without_period_has_null_posted_period() -> None:
    posting = posting_for_normalization()
    posting.salary = SalaryInfo(raw_text="$150,000 - $180,000")

    salary = JobPostingNormalizer().normalize(posting).salary

    assert (salary.posted_min_amount, salary.posted_max_amount) == (150000, 180000)
    assert salary.posted_pay_period is None
    assert (salary.min_amount, salary.max_amount) == (150000, 180000)
    assert salary.pay_period == PayPeriod.YEARLY


def test_no_salary_has_null_posted_fields() -> None:
    posting = posting_for_normalization()
    posting.salary = SalaryInfo()

    salary = JobPostingNormalizer().normalize(posting).salary

    assert salary.posted_min_amount is None
    assert salary.posted_max_amount is None
    assert salary.posted_pay_period is None
    # Unchanged for now; the feed nulls these when no amount is stated (Task 11c).
    assert salary.currency == "USD"
    assert salary.pay_period == PayPeriod.YEARLY


def test_company_suffix_and_remote_only_location_are_normalized_safely() -> None:
    posting = posting_for_normalization()
    posting.company.name = "Example Analytics, Inc."
    posting.location = LocationInfo(raw="Remote")

    normalized = JobPostingNormalizer().normalize(posting)

    assert normalized.company.normalized_name == "Example Analytics"
    assert normalized.location.workplace_type == WorkplaceType.REMOTE
    assert normalized.location.city is None
    assert normalized.location.country is None


def test_remote_country_and_three_part_location_parse_without_city_corruption() -> None:
    remote_posting = posting_for_normalization()
    remote_posting.location = LocationInfo(raw="Remote - United States")
    onsite_posting = posting_for_normalization()
    onsite_posting.location = LocationInfo(raw="San Francisco, CA, United States")

    remote = JobPostingNormalizer().normalize(remote_posting)
    onsite = JobPostingNormalizer().normalize(onsite_posting)

    assert remote.location.city is None
    assert remote.location.country == "United States"
    assert onsite.location.city == "San Francisco"
    assert onsite.location.region == "CA"
    assert onsite.location.country == "United States"


def test_normalization_is_idempotent_and_preserves_raw_record() -> None:
    posting = posting_for_normalization()
    posting.raw.raw_payload = {"source_title": "  Senior   ML Engineer "}

    first = JobPostingNormalizer().normalize(posting)
    second = JobPostingNormalizer().normalize(first)

    assert second == first
    assert second.raw == posting.raw
    assert (first.salary.posted_min_amount, first.salary.posted_pay_period) == (
        70,
        PayPeriod.HOURLY,
    )


def _skills_for(text: str, title: str = "Software Engineer") -> list[str]:
    posting = posting_for_normalization().model_copy(
        update={
            "position": PositionInfo(title=title),
            "description": DescriptionInfo(clean_text=text),
            "skills": SkillInfo(),
        }
    )
    return JobPostingNormalizer().normalize(posting).skills.inferred


def test_go_needs_programming_context() -> None:
    real = [
        "Strong programming skills in Python, Go, Scala, Java, or similar languages.",
        "Deep experience using Go in production environments.",
        "Contribute to runtime ecosystems such as Go and tackle novel problems.",
        "Nice-to-haves include Golang, Terraform, and EKS.",
        "Systems-level programming experience in Rust, C, or C++, ideally Go.",
    ]
    everyday = [
        "Partner with our go-to-market organization on pricing.",
        "Guide customers from discovery through go-live and optimisation.",
        "A desire to go above and beyond for every customer.",
        "Speed and quality go hand in hand.",
        "The BT Go-To-Market (GTM) Platform team owns forecasting.",
        "You can expect to: Go onsite and meet with customer analysts.",
    ]
    for text in real:
        assert "Go" in _skills_for(text), text
    for text in everyday:
        assert "Go" not in _skills_for(text), text


def test_short_aliases_match_exact_case_only() -> None:
    assert "machine learning" in _skills_for("You will own ML systems end to end.")
    assert "LLMs" in _skills_for("Build LLM evaluation harnesses.")
    assert "machine learning" not in _skills_for("Tickets are 1 ml of paperwork.")


def test_single_letter_and_word_skills_need_context() -> None:
    assert "R" in _skills_for("Python or R experience for analysis and automation.")
    assert "R" in _skills_for("Statistical packages (e.g. Python, R, Matlab, SQL).")
    assert "R" not in _skills_for("Our Tel-Aviv R&D center builds conversational AI.")
    assert "C" in _skills_for("Programming experience in Go, Python, Rust, C, or C++.")
    assert "C++" in _skills_for("Programming experience in Go, Python, Rust, C, or C++.")
    for everyday in (
        "Present to C-suite executives.",
        "Engage with C‑level stakeholders.",
        "Based in Washington, D.C.",
        "Protection & Control (P&C) engineering.",
    ):
        assert "C" not in _skills_for(everyday), everyday
    assert "Excel" in _skills_for("Proficiency in MS Excel for reporting.")
    assert "Excel" not in _skills_for("Excel at planning and overseeing execution.")
    assert "Rust" in _skills_for("Strong proficiency in Python, Rust, C++, or Java.")
    assert "Rust" not in _skills_for("Inspect turbine blades for rust prevention.")
    assert "experimentation" in _skills_for("Rigorous experimentation and A/B testing.")
    assert "experimentation" not in _skills_for("Fostering a culture of experimentation.")


def _family_for(title: str, department: str | None = None) -> tuple[str | None, str | None]:
    posting = posting_for_normalization().model_copy(
        update={"position": PositionInfo(title=title, family=department)}
    )
    position = JobPostingNormalizer().normalize(posting).position
    return position.family, position.department


def test_unmatched_titles_get_governed_families_not_departments() -> None:
    assert _family_for("Manager I, Engineering - Anomaly Detection", "Leadership") == (
        "software_engineering",
        "Leadership",
    )
    assert _family_for("Associate Solar & Battery Field Engineer", "Engineering") == (
        "physical_engineering",
        "Engineering",
    )
    assert _family_for("Product Manager - Data Platform", "Data and Analytics")[0] == (
        "product_management"
    )
    assert _family_for("AI Research Engineer - DAIR", "Dev Eng")[0] == "machine_learning"
    assert _family_for("Head of Data Platform Engineering")[0] == "data_engineering"
    assert _family_for("Senior GTM Analytics Manager", "Sales Ops")[0] == "data_analytics"
    assert _family_for("Associate Veterinarian", "Veterinary") == ("healthcare", "Veterinary")
    assert _family_for("Category Specialist")[0] == "other"
    # A canonical title still wins, and an already-governed family is left alone.
    assert _family_for("Data Scientist", "Engineering") == ("data_science", "Engineering")
    assert _family_for("Software Engineering Intern", "software_engineering") == (
        "software_engineering",
        None,
    )


def _location_for(location: LocationInfo) -> LocationInfo:
    posting = posting_for_normalization()
    posting.location = location
    return JobPostingNormalizer().normalize(posting).location


@pytest.mark.parametrize(
    ("stated", "canonical"),
    [
        ("US", "United States"),
        ("USA", "United States"),
        ("us", "United States"),
        ("U.S.A.", "United States"),
        ("United States", "United States"),
        ("GB", "United Kingdom"),
        ("CA", "Canada"),
        ("KR", "South Korea"),
    ],
)
def test_stated_country_is_canonicalized_through_aliases(stated: str, canonical: str) -> None:
    location = _location_for(LocationInfo(raw="Remote", country=stated))

    assert location.country == canonical
    assert location.country_source == "stated"


def test_unknown_stated_country_is_kept_as_stated() -> None:
    location = _location_for(LocationInfo(raw="Lagos", country="Nigeria-ish"))

    assert location.country == "Nigeria-ish"
    assert location.country_source == "stated"


@pytest.mark.parametrize(
    ("raw", "country"),
    [
        ("Austin, US", "United States"),
        ("Remote - US", "United States"),
        ("Remote (USA)", "United States"),
        ("Remote US", "United States"),
        ("Denver, CO, U.S.", "United States"),
        ("Remote - United States", "United States"),
        ("Toronto, Canada", "Canada"),
        ("London, GB", "United Kingdom"),
        ("New York, NY", "United States"),
        ("Toronto, ON", "Canada"),
    ],
)
def test_country_found_in_raw_text_is_matched(raw: str, country: str) -> None:
    location = _location_for(LocationInfo(raw=raw))

    assert location.country == country
    assert location.country_source == "matched"


def test_codes_inside_words_or_in_lowercase_text_do_not_match() -> None:
    bus = _location_for(LocationInfo(raw="Bus Station"))
    lowercase = _location_for(LocationInfo(raw="Field office near us"))

    assert bus.city == "Bus Station"
    assert bus.country_source == "default"
    assert lowercase.country_source == "default"


def test_state_codes_and_us_place_names_are_not_read_as_countries() -> None:
    california = _location_for(LocationInfo(raw="San Francisco, CA"))
    new_mexico = _location_for(LocationInfo(raw="Albuquerque, New Mexico"))

    assert california.country == "United States"  # California, not Canada
    assert california.region == "CA"
    assert new_mexico.country == "United States"
    assert new_mexico.country_source == "default"  # "Mexico" inside "New Mexico" is not Mexico


def test_country_from_default_country_and_no_country() -> None:
    lagos = _location_for(LocationInfo(raw="Lagos"))
    remote = _location_for(LocationInfo(raw="Remote"))

    assert lagos.city == "Lagos"
    assert lagos.country == "United States"
    assert lagos.country_source == "default"
    assert remote.country is None
    assert remote.country_source is None


def test_country_source_survives_renormalization() -> None:
    posting = posting_for_normalization()
    posting.location = LocationInfo(raw="Lagos")

    first = JobPostingNormalizer().normalize(posting)
    second = JobPostingNormalizer().normalize(first)

    assert second.location.country_source == "default"


def test_review_focus_3_lagos_is_not_us_market() -> None:
    posting = posting_for_normalization()
    posting.location = LocationInfo(raw="Lagos")

    normalized = JobPostingNormalizer().normalize(posting)

    assert normalized.location.country_source == "default"
    assert is_us_market(normalized) is False


def test_us_market_needs_a_stated_or_matched_united_states() -> None:
    stated = posting_for_normalization()
    stated.location = LocationInfo(raw="Remote", country="USA")
    matched = posting_for_normalization()
    matched.location = LocationInfo(raw="Remote - US")
    abroad = posting_for_normalization()
    abroad.location = LocationInfo(raw="London", country="GB")

    normalizer = JobPostingNormalizer()

    assert is_us_market(normalizer.normalize(stated)) is True
    assert is_us_market(normalizer.normalize(matched)) is True
    assert is_us_market(normalizer.normalize(abroad)) is False


def test_country_source_stays_out_of_content_and_duplicate_hashes() -> None:
    posting = posting_for_normalization()
    stated = posting.model_copy(
        update={"location": LocationInfo(raw="Remote", country="United States")}
    )
    matched = posting.model_copy(update={"location": LocationInfo(raw="Remote")})
    matched.location.country = "United States"
    matched.location.country_source = "matched"
    stated.location.country_source = "stated"

    left = stated.with_derived_metadata().metadata
    right = matched.with_derived_metadata().metadata

    assert left.content_hash == right.content_hash
    assert left.duplicate_hash == right.duplicate_hash


@pytest.mark.parametrize(
    "raw",
    [
        "Berlin, DE",
        "Amsterdam, NL",
        "Tel Aviv, IL",
        "Bangalore, IN",
        "Jakarta, ID",
        "Bogota, CO",
        "Buenos Aires, AR",
        "Lima, PE",
        "Bratislava, SK",
        "Chennai, TN",
        "Curitiba, PR",
        "Lagos, LA",
    ],
)
def test_ambiguous_region_codes_do_not_match_a_country(raw: str) -> None:
    posting = posting_for_normalization()
    posting.location = LocationInfo(raw=raw)

    normalized = JobPostingNormalizer().normalize(posting)

    assert normalized.location.country_source == "default"
    assert is_us_market(normalized) is False


def test_preferred_and_configured_market_region_codes_still_match() -> None:
    san_francisco = _location_for(LocationInfo(raw="San Francisco, CA"))
    toronto_ca = _location_for(LocationInfo(raw="Toronto, CA"))
    toronto_on = _location_for(LocationInfo(raw="Toronto, ON"))
    chicago = _location_for(LocationInfo(raw="Chicago, IL"))
    seattle = _location_for(LocationInfo(raw="Seattle, WA"))

    assert (san_francisco.country, san_francisco.country_source) == ("United States", "matched")
    # CA is listed in subdivision_preferred: "City, CA" is read as California.
    assert (toronto_ca.country, toronto_ca.country_source) == ("United States", "matched")
    assert (toronto_on.country, toronto_on.country_source) == ("Canada", "matched")
    # IL is ambiguous (Israel); "Chicago, IL" is a configured major market.
    assert (chicago.country, chicago.country_source) == ("United States", "matched")
    assert (seattle.country, seattle.country_source) == ("United States", "matched")


@pytest.mark.parametrize(
    ("raw", "offices", "country"),
    [
        (
            "Hybrid",
            ["Austin, TX, United States", "Denver, Colorado, United States"],
            "United States",
        ),
        ("Distributed", ["München, Bayern, Germany", "Remote Germany"], "Germany"),
        ("Distributed; Hybrid", ["Austin, TX", "Seattle, WA"], "United States"),
    ],
)
def test_country_comes_from_office_list_when_text_names_none(
    raw: str, offices: list[str], country: str
) -> None:
    location = _location_for(LocationInfo(raw=raw, office_locations=offices))

    assert location.country == country
    assert location.country_source == "matched"
    assert location.city is None
    assert location.region is None


@pytest.mark.parametrize(
    ("raw", "offices"),
    [
        ("Hybrid", ["Austin, TX, United States", "Lisboa, Lisboa, Portugal"]),
        ("Hybrid", ["Atlantis Office"]),
        ("Hybrid", ["Austin, TX, United States", "Atlantis Office"]),
        ("Hybrid", []),
        ("In-Office", []),
    ],
)
def test_ambiguous_or_missing_office_evidence_leaves_country_null(
    raw: str, offices: list[str]
) -> None:
    location = _location_for(LocationInfo(raw=raw, office_locations=offices))

    assert location.country is None
    assert location.country_source is None
    assert location.city is None


def test_raw_text_country_wins_over_disagreeing_offices() -> None:
    location = _location_for(
        LocationInfo(raw="Austin, TX", office_locations=["Lisboa, Lisboa, Portugal"])
    )

    assert location.country == "United States"
    assert location.country_source == "matched"


@pytest.mark.parametrize("raw", ["In-Office", "On-site", "Onsite", "Office-based", "In office"])
def test_onsite_words_are_workplace_words_not_places(raw: str) -> None:
    location = _location_for(LocationInfo(raw=raw))

    assert location.city is None
    assert location.country is None
    assert location.workplace_type == WorkplaceType.ONSITE


def test_onsite_word_inside_a_place_name_is_kept() -> None:
    location = _location_for(LocationInfo(raw="Austin office"))

    assert location.city == "Austin office"


def test_separator_only_leftovers_are_workplace_words() -> None:
    location = _location_for(LocationInfo(raw="Distributed; Hybrid"))

    assert location.city is None
    assert location.workplace_type == WorkplaceType.HYBRID


def test_office_locations_do_not_change_identity_hashes() -> None:
    plain = posting_for_normalization()
    plain.location = LocationInfo(raw="Hybrid")
    with_offices = plain.model_copy(deep=True)
    with_offices.location = LocationInfo(raw="Hybrid", office_locations=["Austin, TX"])

    first = JobPostingNormalizer().normalize(plain).with_derived_metadata()
    second = JobPostingNormalizer().normalize(with_offices).with_derived_metadata()

    assert first.metadata.job_id
    assert first.metadata.content_hash
    assert first.metadata.duplicate_hash
    assert first.metadata.job_id == second.metadata.job_id
    assert first.metadata.content_hash == second.metadata.content_hash
    assert first.metadata.duplicate_hash == second.metadata.duplicate_hash


@pytest.mark.parametrize("raw", ["Austin office", "Zürich office"])
def test_places_ending_in_onsite_lookalikes_keep_their_city(raw: str) -> None:
    assert _location_for(LocationInfo(raw=raw)).city == raw
