"""Contract tests for Lever, Ashby, and Workday extractors."""

import json
from pathlib import Path

import httpx

from extractors import AshbyExtractor, LeverExtractor, WorkdayExtractor
from extractors.base_extractor import SearchRequest
from models.job_posting import EmploymentType, PayPeriod, WorkplaceType
from processors import JobPostingNormalizer
from storage import BronzeStorage


def lever_job() -> dict:
    return {
        "id": "lever-101",
        "text": "Senior Data Engineer",
        "createdAt": 1787227200000,
        "categories": {
            "location": "New York, NY",
            "commitment": "Full-time",
            "department": "Engineering",
            "team": "Data Platform",
        },
        "country": "US",
        "workplaceType": "hybrid",
        "description": "<p>Build reliable data products.</p>",
        "descriptionPlain": "Build reliable data products.",
        "hostedUrl": "https://jobs.lever.co/acme/lever-101",
        "applyUrl": "https://jobs.lever.co/acme/lever-101/apply",
        "salaryRange": {"currency": "USD", "interval": "year", "min": 150000, "max": 190000},
        "salaryDescriptionPlain": "$150,000-$190,000 per year",
    }


def ashby_job() -> dict:
    return {
        "id": "ashby-101",
        "title": "Machine Learning Engineer",
        "location": "Remote - United States",
        "department": "Engineering",
        "team": "Machine Learning",
        "isListed": True,
        "isRemote": True,
        "workplaceType": "Remote",
        "descriptionHtml": "<p>Deploy machine learning models.</p>",
        "descriptionPlain": "Deploy machine learning models.",
        "publishedAt": "2026-08-20T12:00:00Z",
        "employmentType": "FullTime",
        "address": {"postalAddress": {"addressCountry": "USA"}},
        "jobUrl": "https://jobs.ashbyhq.com/acme/ashby-101",
        "applyUrl": "https://jobs.ashbyhq.com/acme/ashby-101/application",
        "compensation": {
            "scrapeableCompensationSalarySummary": "$160K - $200K",
            "summaryComponents": [
                {
                    "compensationType": "Salary",
                    "interval": "1 YEAR",
                    "currencyCode": "USD",
                    "minValue": 160000,
                    "maxValue": 200000,
                }
            ],
        },
    }


def workday_summary() -> dict:
    return {
        "title": "Data Scientist",
        "externalPath": "/job/New-York/Data-Scientist_R-101",
        "locationsText": "New York, NY",
        "postedOn": "Posted Today",
    }


def workday_detail() -> dict:
    return {
        "externalPath": "/job/New-York/Data-Scientist_R-101",
        "jobPostingInfo": {
            "title": "Data Scientist",
            "jobReqId": "R-101",
            "jobDescription": "<p>Build statistical models.</p>",
            "location": "New York, NY",
            "locationCountry": "United States",
            "remoteType": "Hybrid",
            "timeType": "Full time",
            "jobFamily": "Data Science",
            "startDate": "2026-08-20",
        },
    }


def test_lever_extracts_filters_and_saves_bronze(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["mode"] == "json"
        return httpx.Response(200, json=[lever_job()])

    extractor = LeverExtractor(
        "acme",
        company_name="Acme, Inc.",
        bronze_storage=BronzeStorage(tmp_path),
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=lambda _seconds: None,
    )

    result = extractor.extract("data engineer", "New York", department="engineering")
    posting = result.postings[0]

    assert result.succeeded == 1
    assert result.raw_records_saved == 1
    assert posting.employment_type == EmploymentType.FULL_TIME
    assert posting.location.workplace_type == WorkplaceType.HYBRID
    assert posting.salary.pay_period == PayPeriod.YEARLY
    assert posting.salary.max_amount == 190000


def test_lever_reads_requirement_lists_and_closing_text() -> None:
    extractor = LeverExtractor("acme", company_name="Acme, Inc.", sleep=lambda _seconds: None)
    raw = {
        **lever_job(),
        "lists": [
            {"text": "What You'll Do", "content": "<li>Ship data pipelines</li>"},
            {
                "text": "What We Require",
                "content": "<li>3+ years of <b>Python</b> and SQL</li><li>Spark</li>",
            },
            {"text": "Technologies We Use", "content": "<li>Kubernetes</li>"},
        ],
        "additionalPlain": "Benefits include remote work.",
    }

    posting = extractor.parse_job(raw)

    text = posting.description.clean_text or ""
    assert text.startswith("Build reliable data products.")
    assert "What We Require\n- 3+ years of Python and SQL\n- Spark" in text
    assert text.endswith("Benefits include remote work.")
    assert posting.description.responsibilities == ["Ship data pipelines"]
    assert posting.description.qualifications == [
        "3+ years of Python and SQL",
        "Spark",
        "Kubernetes",
    ]


def test_ashby_extracts_compensation_and_skips_unlisted() -> None:
    hidden = {**ashby_job(), "id": "hidden", "isListed": False}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["includeCompensation"] == "true"
        return httpx.Response(200, json={"apiVersion": "1", "jobs": [ashby_job(), hidden]})

    extractor = AshbyExtractor(
        "acme",
        company_name="Acme, Inc.",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=lambda _seconds: None,
    )

    references = extractor.search_jobs("machine learning", "remote", team="machine")
    posting = extractor.parse_job(extractor.fetch_job(references[0]))

    assert references == ["ashby-101"]
    assert posting.location.workplace_type == WorkplaceType.REMOTE
    assert posting.employment_type == EmploymentType.FULL_TIME
    assert posting.salary.min_amount == 160000
    assert posting.salary.pay_period == PayPeriod.YEARLY


def test_ashby_uses_job_url_as_fallback_identifier() -> None:
    job = ashby_job()
    del job["id"]
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _request: httpx.Response(200, json={"apiVersion": "1", "jobs": [job]})
        )
    )
    extractor = AshbyExtractor("acme", client=client, sleep=lambda _seconds: None)

    assert extractor.search_jobs("") == ["ashby-101"]
    assert extractor.parse_job(job).source.external_id == "ashby-101"


def test_workday_paginates_search_and_passes_native_facets() -> None:
    bodies: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        bodies.append(body)
        offset = body["offset"]
        summary = {**workday_summary(), "externalPath": f"/job/example/R-{offset + 1}"}
        return httpx.Response(200, json={"jobPostings": [summary], "total": 2})

    extractor = WorkdayExtractor(
        "https://acme.wd5.myworkdayjobs.com",
        "acme",
        "External",
        page_size=1,
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=lambda _seconds: None,
    )

    references = extractor.search_jobs("data", facets={"jobFamilyGroup": ["abc"]})

    assert references == ["/job/example/R-1", "/job/example/R-2"]
    assert [body["offset"] for body in bodies] == [0, 1]
    assert bodies[0]["appliedFacets"] == {"jobFamilyGroup": ["abc"]}


def test_workday_extracts_detail_and_saves_bronze(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(200, json={"jobPostings": [workday_summary()], "total": 1})
        return httpx.Response(200, json=workday_detail())

    extractor = WorkdayExtractor(
        "https://acme.wd5.myworkdayjobs.com",
        "acme",
        "External",
        company_name="Acme, Inc.",
        bronze_storage=BronzeStorage(tmp_path),
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=lambda _seconds: None,
    )

    result = extractor.extract("data scientist", "New York")
    posting = result.postings[0]

    assert result.succeeded == 1
    assert result.raw_records_saved == 1
    assert posting.source.external_id == "R-101"
    assert posting.position.family == "Data Science"
    assert posting.employment_type == EmploymentType.FULL_TIME
    assert posting.location.workplace_type == WorkplaceType.HYBRID
    assert posting.description.clean_text == "Build statistical models."


def _workday_country(info: dict) -> tuple[str | None, str | None]:
    extractor = WorkdayExtractor(
        "https://acme.wd5.myworkdayjobs.com", "acme", "External", company_name="Example Corp"
    )
    posting = extractor.parse_job(
        {
            "externalPath": "/job/x/R-9",
            "jobPostingInfo": {"title": "Analyst", "jobReqId": "R-9", **info},
        }
    )
    location = JobPostingNormalizer().normalize(posting).location
    return location.country, location.country_source


def test_workday_reads_country_from_descriptor_object() -> None:
    assert _workday_country(
        {"location": "Guatemala City", "country": {"descriptor": "Guatemala", "id": "x"}}
    ) == ("Guatemala", "stated")
    assert _workday_country(
        {"location": "Wilmington", "country": {"descriptor": "United States of America"}}
    ) == ("United States", "stated")


def test_workday_location_country_wins_and_empty_descriptor_is_ignored() -> None:
    both = {
        "location": "Tokyo",
        "locationCountry": "Japan",
        "country": {"descriptor": "Guatemala"},
    }
    assert _workday_country(both) == ("Japan", "stated")
    assert _workday_country({"location": "Remote", "country": {"descriptor": " "}})[0] is None
    assert _workday_country({"location": "Remote", "country": "Guatemala"})[0] is None


def test_workday_rejects_non_https_host() -> None:
    try:
        WorkdayExtractor("http://example.com", "tenant", "site")
    except ValueError as exc:
        assert "HTTPS" in str(exc)
    else:
        raise AssertionError("Workday must reject non-HTTPS hosts")


def test_shared_ats_http_retries_transient_errors() -> None:
    attempts = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(503, json={"error": "unavailable"})
        return httpx.Response(200, json=[lever_job()])

    extractor = LeverExtractor(
        "acme",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=lambda _seconds: None,
    )

    assert extractor.search_jobs("data") == ["lever-101"]
    assert attempts == 2


def test_throttled_streak_counts_requests_that_needed_a_429_retry() -> None:
    statuses = iter([429, 200, 429, 429, 200, 200, 503, 200, 429, 200])

    def handler(_request: httpx.Request) -> httpx.Response:
        status = next(statuses)
        return httpx.Response(status, json=[lever_job()] if status == 200 else {"error": "x"})

    extractor = LeverExtractor(
        "acme",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=lambda _seconds: None,
    )
    assert extractor.throttled_streak == 0
    extractor.search_jobs("data")  # 429 then 200
    assert extractor.throttled_streak == 1
    extractor.search_jobs("data")  # 429, 429 then 200
    assert extractor.throttled_streak == 2
    extractor.search_jobs("data")  # clean request resets it
    assert extractor.throttled_streak == 0
    extractor.search_jobs("data")  # a 503 retry is not throttling
    assert extractor.throttled_streak == 0
    extractor.search_jobs("data")
    assert extractor.throttled_streak == 1


def test_throttled_streak_counts_a_request_that_fails_after_429_retries() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": "Too Many Requests"})

    extractor = LeverExtractor(
        "acme",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=lambda _seconds: None,
    )
    for expected in (1, 2):
        try:
            extractor.search_jobs("data")
        except httpx.HTTPStatusError:
            pass
        else:
            raise AssertionError("an exhausted 429 must raise")
        assert extractor.throttled_streak == expected


def test_extract_references_stop_skips_the_rest() -> None:
    fetched: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        job_id = request.url.path.rsplit("/", 1)[-1]
        fetched.append(job_id)
        return httpx.Response(200, json={**lever_job(), "id": job_id})

    extractor = LeverExtractor(
        "acme",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=lambda _seconds: None,
    )
    calls = 0

    def stop() -> str | None:
        nonlocal calls
        calls += 1
        return "budget reached" if len(fetched) >= 2 else None

    result = extractor.extract_references(
        SearchRequest(query="data"), ["a", "b", "c", "d"], preserve_raw=False, stop=stop
    )

    assert fetched == ["a", "b"]
    assert result.successful_references == ["a", "b"]
    assert result.skipped_references == {
        "c": "Skipped: budget reached",
        "d": "Skipped: budget reached",
    }
    # Asked before each fetch until it gives a reason, then not again.
    assert calls == 3


def test_large_retry_after_is_capped_at_the_configured_wait() -> None:
    from itertools import count

    from utils.config import Config

    statuses = iter([429, 200])

    def handler(_request: httpx.Request) -> httpx.Response:
        status = next(statuses)
        if status == 429:
            return httpx.Response(429, headers={"Retry-After": "900"})
        return httpx.Response(200, json=[lever_job()])

    waits: list[float] = []
    ticks = count(step=1000.0)  # far apart, so the per-request throttle never waits
    extractor = LeverExtractor(
        "acme",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=waits.append,
    )
    extractor._monotonic = lambda: next(ticks)

    assert extractor.search_jobs("data") == ["lever-101"]
    cap = Config().settings.scraping.max_retry_wait_seconds
    assert cap == 60
    assert waits == [cap]


def test_request_stop_is_checked_before_every_attempt_and_retry_wait() -> None:
    from extractors.base_extractor import BudgetStopped

    requests = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        return httpx.Response(429, headers={"Retry-After": "5"})

    waits: list[float] = []
    extractor = LeverExtractor(
        "acme",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=waits.append,
    )
    # Stop before the first attempt: nothing is sent.
    extractor.request_stop = lambda: "budget reached"
    try:
        extractor.search_jobs("data")
    except BudgetStopped as exc:
        assert exc.reason == "budget reached"
    else:
        raise AssertionError("a spent budget must stop the request")
    assert requests == 0

    # Stop once the first attempt answered 429: the retry wait is never slept.
    extractor.request_stop = lambda: "budget reached" if requests else None
    try:
        extractor.search_jobs("data")
    except BudgetStopped:
        pass
    else:
        raise AssertionError("a spent budget must stop the retry")
    assert requests == 1
    assert waits == []


def test_budget_stopped_fetch_is_skipped_not_failed() -> None:
    fetched: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        fetched.append(request.url.path.rsplit("/", 1)[-1])
        return httpx.Response(429, headers={"Retry-After": "5"})

    extractor = LeverExtractor(
        "acme",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=lambda _seconds: None,
    )
    extractor.request_stop = lambda: "budget reached" if fetched else None

    result = extractor.extract_references(
        SearchRequest(query="data"), ["a", "b", "c"], preserve_raw=False
    )

    assert fetched == ["a"]
    assert result.failed_references == {}
    assert result.skipped_references == {
        "a": "Skipped: budget reached",
        "b": "Skipped: budget reached",
        "c": "Skipped: budget reached",
    }
