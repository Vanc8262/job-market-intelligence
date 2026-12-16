"""Tests for the check_boards.py batch dry run (mocked HTTP, synthetic boards)."""

import importlib.util
import json
from pathlib import Path

import httpx
import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_boards.py"
spec = importlib.util.spec_from_file_location("check_boards_script", SCRIPT)
assert spec is not None and spec.loader is not None
check_boards = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_boards)

COHORT = """    cohort: 2099-01-synthetic
    added_on: 2099-01-01
    industry: software
    size_band: "200-1k"
"""

TARGETS = f"""targets:
  - name: alpha-greenhouse
{COHORT}    source: greenhouse
    company_name: Alpha Widgets
    board_token: alphawidgets
  - name: beta-lever
{COHORT}    source: lever
    enabled: false
    company_name: Beta Gadgets
    site: betagadgets
  - name: gamma-ashby
{COHORT}    source: ashby
    company_name: Gamma Labs
    job_board_name: gammalabs
  - name: delta-greenhouse
{COHORT}    source: greenhouse
    company_name: Delta Tools
    board_token: deltatools
  - name: epsilon-workday
{COHORT}    source: workday
    company_name: Epsilon Corp
    host: https://epsilon.example.invalid
    tenant: epsilon
    site: Careers
"""


def greenhouse_job(job_id: int, location: str, title: str = "Data Engineer") -> dict:
    return {
        "id": job_id,
        "title": title,
        "updated_at": "2099-01-02T12:00:00Z",
        "location": {"name": location},
        "absolute_url": f"https://boards.greenhouse.io/synthetic/jobs/{job_id}",
        "content": "Build data pipelines.",
    }


def lever_job(job_id: str, location: str, country: str) -> dict:
    return {
        "id": job_id,
        "text": "Software Engineer",
        "createdAt": 4071312000000,
        "categories": {"location": location},
        "country": country,
        "descriptionPlain": "Build services.",
        "hostedUrl": f"https://jobs.lever.co/synthetic/{job_id}",
    }


def handler(request: httpx.Request) -> httpx.Response:
    url = str(request.url)
    if "alphawidgets" in url:
        return httpx.Response(
            200,
            json={
                "jobs": [
                    greenhouse_job(1, "New York, NY, United States"),
                    greenhouse_job(2, "Austin, TX, United States", title="Account Executive"),
                    greenhouse_job(3, "London, United Kingdom"),
                ]
            },
        )
    if "betagadgets" in url:
        return httpx.Response(200, json=[lever_job("b1", "Denver, CO", "US")])
    if "gammalabs" in url:
        return httpx.Response(404, json={"error": "not found"})
    if "deltatools" in url:
        return httpx.Response(200, json={"jobs": [greenhouse_job(4, "Berlin, Germany")]})
    raise AssertionError(f"unexpected request: {url}")


@pytest.fixture(autouse=True)
def data_dirs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setenv("JMIP_PIPELINE_DATA_DIR", str(data))
    monkeypatch.chdir(tmp_path)
    return data


def write_targets(tmp_path: Path, text: str = TARGETS) -> Path:
    path = tmp_path / "candidates.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def run(
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    extra: list[str] | None = None,
    targets: Path | None = None,
) -> tuple[int, dict, list, list[httpx.Request], list[float]]:
    requests: list[httpx.Request] = []
    sleeps: list[float] = []

    def recording(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return handler(request)

    output = tmp_path / "board-check.json"
    path = targets or write_targets(tmp_path)
    client = httpx.Client(transport=httpx.MockTransport(recording))
    code = check_boards.main(
        [str(path), "--output", str(output), *(extra or [])],
        client=client,
        sleep=sleeps.append,
    )
    out = capsys.readouterr().out
    summary = json.loads(out) if out.strip() else {}
    report = json.loads(output.read_text(encoding="utf-8")) if output.exists() else []
    return code, summary, report, requests, sleeps


def test_batch_reports_mixed_pass_and_fail_and_skips_non_census_sources(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, data_dirs: Path
) -> None:
    code, summary, report, requests, sleeps = run(capsys, tmp_path)

    assert code == 0
    assert summary == {
        "checked": 4,
        "passed": 2,
        "failed": 2,
        "failed_names": ["gamma-ashby", "delta-greenhouse"],
        "total_postings": 5,
        "total_us_postings": 3,
        "total_us_technical_postings": 2,
    }
    assert [row["name"] for row in report] == [
        "alpha-greenhouse",
        "beta-lever",
        "gamma-ashby",
        "delta-greenhouse",
    ]
    alpha = report[0]
    assert alpha["company_name"] == "Alpha Widgets"
    assert alpha["source"] == "greenhouse"
    assert alpha["token"] == "alphawidgets"
    assert alpha["industry"] == "software"
    assert alpha["size_band"] == "200-1k"
    assert alpha["answers"] is True
    assert alpha["http_status"] == 200
    assert alpha["posting_count"] == 3
    assert alpha["us_posting_count"] == 2
    assert alpha["us_technical_posting_count"] == 1
    assert alpha["passed"] is True
    assert alpha["reasons"] == []
    # A disabled target is still checked; the Ashby token is its job board name.
    assert report[1]["token"] == "betagadgets"
    assert report[1]["passed"] is True
    assert report[2]["token"] == "gammalabs"
    assert report[2]["http_status"] == 404
    assert report[2]["reasons"] == ["board did not answer"]
    assert report[3]["reasons"] == ["no US postings"]
    assert not any("epsilon" in str(request.url) for request in requests)
    # Polite: one pause between boards, none after the last.
    assert sleeps == [1.0, 1.0, 1.0]
    assert list(data_dirs.rglob("*")) == []


def test_board_that_raises_is_recorded_as_failed_and_batch_continues(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = check_boards.check_board.check_board

    def flaky(source: str, token: str, company_name: str | None = None, **kwargs: object):
        if token == "alphawidgets":
            raise RuntimeError("synthetic failure")
        return original(source, token, company_name, **kwargs)

    monkeypatch.setattr(check_boards.check_board, "check_board", flaky)
    code, summary, report, _, _ = run(capsys, tmp_path)

    assert code == 0
    assert summary["checked"] == 4
    assert summary["failed_names"] == ["alpha-greenhouse", "gamma-ashby", "delta-greenhouse"]
    alpha = report[0]
    assert alpha["name"] == "alpha-greenhouse"
    assert alpha["passed"] is False
    assert alpha["reasons"] == ["check error: RuntimeError"]
    assert alpha["posting_count"] == 0
    assert alpha["us_technical_posting_count"] == 0
    assert report[1]["passed"] is True


def test_only_checks_the_named_targets(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    code, summary, report, requests, sleeps = run(
        capsys, tmp_path, ["--only", "beta-lever", "--only", "delta-greenhouse", "--delay", "0"]
    )

    assert code == 0
    assert summary["checked"] == 2
    assert summary["failed_names"] == ["delta-greenhouse"]
    assert [row["name"] for row in report] == ["beta-lever", "delta-greenhouse"]
    assert len(requests) == 2
    assert sleeps == []


def test_only_with_an_unknown_name_is_an_error(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    code, summary, report, requests, _ = run(capsys, tmp_path, ["--only", "nobody"])

    assert code == 2
    assert "nobody" in summary["error"]
    assert report == []
    assert requests == []


@pytest.mark.parametrize(
    "text",
    [
        "targets:\n  - name: broken\n    source: greenhouse\n",
        "targets: [\n",
        TARGETS.replace("industry: software", "industry: astrology", 1),
        TARGETS + TARGETS.split("targets:\n", 1)[1],
    ],
    ids=["missing-fields", "bad-yaml", "unknown-industry", "duplicate-names"],
)
def test_invalid_targets_file_exits_2_without_checking(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, text: str
) -> None:
    code, summary, report, requests, _ = run(
        capsys, tmp_path, targets=write_targets(tmp_path, text)
    )

    assert code == 2
    assert "error" in summary
    assert report == []
    assert requests == []


def test_missing_targets_file_exits_2(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    code, summary, _, requests, _ = run(capsys, tmp_path, targets=tmp_path / "absent.yaml")

    assert code == 2
    assert "error" in summary
    assert requests == []


def test_watchlist_targets_are_rejected(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    text = TARGETS.replace(COHORT, "    cohort: watchlist\n", 1)
    code, summary, _, requests, _ = run(capsys, tmp_path, targets=write_targets(tmp_path, text))

    assert code == 2
    assert "watchlist" in summary["error"]
    assert "alpha-greenhouse" not in summary["error"]
    assert requests == []


def test_malformed_watchlist_target_is_not_echoed(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    text = (
        "targets:\n"
        "  - name: secretco-greenhouse\n"
        "    cohort: watchlist\n"
        "    source: greenhouse\n"
        "    company_name: Secret Co\n"
    )
    code, summary, _, requests, _ = run(capsys, tmp_path, targets=write_targets(tmp_path, text))

    assert code == 2
    assert "secretco" not in summary["error"]
    assert "Secret Co" not in summary["error"]
    assert requests == []
