"""Tests for the check_board.py dry-run script (mocked HTTP, nothing written)."""

import importlib.util
import json
from pathlib import Path

import httpx
import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_board.py"
spec = importlib.util.spec_from_file_location("check_board_script", SCRIPT)
assert spec is not None and spec.loader is not None
check_board = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_board)


def greenhouse_job(job_id: int, location: str, title: str = "Data Engineer") -> dict:
    return {
        "id": job_id,
        "title": title,
        "updated_at": "2026-08-20T12:00:00Z",
        "location": {"name": location},
        "absolute_url": f"https://boards.greenhouse.io/acme/jobs/{job_id}",
        "content": "Build data pipelines.",
    }


def lever_job(job_id: str, location: str, country: str) -> dict:
    return {
        "id": job_id,
        "text": "Data Engineer",
        "createdAt": 1787227200000,
        "categories": {"location": location},
        "country": country,
        "descriptionPlain": "Build data pipelines.",
        "hostedUrl": f"https://jobs.lever.co/acme/{job_id}",
    }


def ashby_job(job_id: str, location: str, country: str) -> dict:
    return {
        "id": job_id,
        "title": "Data Engineer",
        "location": location,
        "isListed": True,
        "descriptionPlain": "Build data pipelines.",
        "publishedAt": "2026-08-20T12:00:00Z",
        "address": {"postalAddress": {"addressCountry": country}},
        "jobUrl": f"https://jobs.ashbyhq.com/acme/{job_id}",
    }


def run(
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
    handler,
) -> tuple[int, dict, list[httpx.Request]]:
    requests: list[httpx.Request] = []

    def recording(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return handler(request)

    client = httpx.Client(transport=httpx.MockTransport(recording))
    code = check_board.main(argv, client=client)
    return code, json.loads(capsys.readouterr().out), requests


@pytest.fixture(autouse=True)
def data_dirs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setenv("JMIP_PIPELINE_DATA_DIR", str(data))
    monkeypatch.chdir(tmp_path)
    return data


def test_ok_greenhouse_board_passes_with_one_request(
    capsys: pytest.CaptureFixture[str], data_dirs: Path
) -> None:
    jobs = [
        greenhouse_job(1, "New York, NY, United States"),
        greenhouse_job(2, "London, United Kingdom"),
    ]
    code, report, requests = run(
        capsys,
        ["greenhouse", "acme"],
        lambda _r: httpx.Response(200, json={"jobs": jobs}),
    )

    assert code == 0
    assert report == {
        "source": "greenhouse",
        "token": "acme",
        "answers": True,
        "http_status": 200,
        "posting_count": 2,
        "us_posting_count": 1,
        "us_technical_posting_count": 1,
        "passed": True,
        "reasons": [],
    }
    assert len(requests) == 1
    assert list(data_dirs.rglob("*")) == []


def test_lever_and_ashby_boards_pass(capsys: pytest.CaptureFixture[str]) -> None:
    code, report, _ = run(
        capsys,
        ["lever", "acme"],
        lambda _r: httpx.Response(200, json=[lever_job("l1", "New York, NY", "US")]),
    )
    assert code == 0
    assert report["us_posting_count"] == 1

    code, report, _ = run(
        capsys,
        ["ashby", "acme"],
        lambda _r: httpx.Response(
            200, json={"jobs": [ashby_job("a1", "Austin, TX", "United States")]}
        ),
    )
    assert code == 0
    assert report["us_posting_count"] == 1


def test_missing_board_fails_with_404(capsys: pytest.CaptureFixture[str], data_dirs: Path) -> None:
    code, report, _ = run(
        capsys, ["lever", "nope"], lambda _r: httpx.Response(404, json={"error": "x"})
    )

    assert code == 1
    assert report["answers"] is False
    assert report["http_status"] == 404
    assert report["passed"] is False
    assert report["reasons"] == ["board did not answer"]
    assert list(data_dirs.rglob("*")) == []


def test_empty_board_fails(capsys: pytest.CaptureFixture[str]) -> None:
    code, report, _ = run(
        capsys, ["greenhouse", "acme"], lambda _r: httpx.Response(200, json={"jobs": []})
    )

    assert code == 1
    assert report["answers"] is True
    assert report["posting_count"] == 0
    assert report["reasons"] == ["no postings"]


def test_board_without_us_postings_fails(capsys: pytest.CaptureFixture[str]) -> None:
    jobs = [greenhouse_job(1, "London, United Kingdom"), greenhouse_job(2, "Berlin, Germany")]
    code, report, _ = run(
        capsys,
        ["greenhouse", "acme", "--company-name", "Acme"],
        lambda _r: httpx.Response(200, json={"jobs": jobs}),
    )

    assert code == 1
    assert report["posting_count"] == 2
    assert report["us_posting_count"] == 0
    assert report["reasons"] == ["no US postings"]


def test_default_country_is_not_counted_as_us(capsys: pytest.CaptureFixture[str]) -> None:
    # "Lagos" names no configured country, so the US comes only from default_country.
    jobs = [greenhouse_job(1, "Lagos"), greenhouse_job(2, "Austin, US")]
    code, report, _ = run(
        capsys,
        ["greenhouse", "acme", "--company-name", "Acme"],
        lambda _r: httpx.Response(200, json={"jobs": jobs}),
    )

    assert code == 0
    assert report["posting_count"] == 2
    assert report["us_posting_count"] == 1


def test_us_technical_count_needs_us_market_and_a_technical_family(
    capsys: pytest.CaptureFixture[str],
) -> None:
    jobs = [
        greenhouse_job(1, "New York, NY, United States"),
        greenhouse_job(2, "Austin, TX, United States", title="Account Executive"),
        greenhouse_job(3, "London, United Kingdom"),
        greenhouse_job(4, "Lagos"),
    ]
    code, report, _ = run(
        capsys,
        ["greenhouse", "acme", "--company-name", "Acme"],
        lambda _r: httpx.Response(200, json={"jobs": jobs}),
    )

    assert code == 0
    assert report["posting_count"] == 4
    assert report["us_posting_count"] == 2
    assert report["us_technical_posting_count"] == 1


def test_board_without_us_technical_postings_still_passes(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # The technical count is informational: passing needs only one US posting.
    jobs = [greenhouse_job(1, "Austin, TX, United States", title="Account Executive")]
    code, report, _ = run(
        capsys,
        ["greenhouse", "acme", "--company-name", "Acme"],
        lambda _r: httpx.Response(200, json={"jobs": jobs}),
    )

    assert code == 0
    assert report["us_posting_count"] == 1
    assert report["us_technical_posting_count"] == 0
    assert report["passed"] is True
    assert report["reasons"] == []


def test_failed_board_reports_zero_us_technical_postings(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, report, _ = run(
        capsys, ["lever", "nope"], lambda _r: httpx.Response(404, json={"error": "x"})
    )

    assert code == 1
    assert report["us_technical_posting_count"] == 0
