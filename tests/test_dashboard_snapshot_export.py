"""The snapshot export and its CLI: synthetic Gold in, one checked file out."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from dashboard.app import MARKET_SUMMARY_PATHS, OPERATIONS_PATHS
from dashboard.snapshot.export import build_snapshot, describe_error, serialize
from dashboard.snapshot.fixtures import schema_text
from dashboard.snapshot.models import LIMIT_PLACES, SECTION_NAMES, BuildInfo, Snapshot
from labeling.postings import PostingAnswers, PostingItem, PostingLabel, posting_label_store
from scripts.export_dashboard_snapshot import main
from tests.support.gold import gold_part, snapshot_config, write_gold
from utils.config import Config

NOW = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
PRIVATE_NAME = "secret-corp-workday"
Gold = dict[str, dict[str, Any]]


@pytest.fixture
def config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Config:
    return snapshot_config(tmp_path, monkeypatch)


def _built(snapshot: Snapshot) -> list[str]:
    return [name for name in SECTION_NAMES if getattr(snapshot, name) is not None]


def test_full_gold_builds_every_section(tmp_path: Path, config: Config) -> None:
    info = BuildInfo(run_id="1", run_url="https://example.test/1", jmip_commit="a", data_commit="b")
    snapshot = build_snapshot(write_gold(tmp_path), config, NOW, info)
    assert _built(snapshot) == list(SECTION_NAMES)
    assert snapshot.issues == []
    assert (snapshot.schema_version, snapshot.built_at, snapshot.built_by) == ("1", NOW, info)
    assert set(snapshot.limits) == set(LIMIT_PLACES)
    assert snapshot.gold_generated_at == datetime(2026, 12, 27, 11, 25, tzinfo=UTC)
    assert snapshot.stale_after_hours == config.dashboard.stale_after_hours
    assert snapshot.pipeline is not None and snapshot.pipeline.status == "green"
    assert Snapshot.model_validate_json(serialize(snapshot)) == snapshot


@pytest.mark.parametrize(("name", "section"), [("titles", "roles"), ("employers", "employers")])
def test_one_broken_input_costs_only_its_section(
    tmp_path: Path, config: Config, name: str, section: str
) -> None:
    gold = write_gold(tmp_path)
    (gold / MARKET_SUMMARY_PATHS[name]).unlink()
    snapshot = build_snapshot(gold, config, NOW, None)
    # The overview also reads the employer count.
    lost = ["overview", section] if name == "employers" else [section]
    assert _built(snapshot) == [item for item in SECTION_NAMES if item not in lost]
    assert len(snapshot.issues) == len(lost)
    assert any(
        issue.startswith(f"Section {section} could not be built: FileNotFoundError: ")
        for issue in snapshot.issues
    )
    assert str(tmp_path) not in serialize(snapshot)
    assert snapshot.pipeline is not None
    if name == "titles":
        assert snapshot.pipeline.status == "red"
        assert "Home section could not be built: roles." in snapshot.pipeline.reasons


def test_a_missing_section_outside_home_leaves_the_status(tmp_path: Path, config: Config) -> None:
    def drop(gold: Gold) -> None:
        del gold_part(gold, "employers")["employers"]

    snapshot = build_snapshot(write_gold(tmp_path, drop), config, NOW, None)
    assert snapshot.employers is None
    assert snapshot.pipeline is not None and snapshot.pipeline.status == "green"


def test_stale_after_hours_comes_from_config(
    tmp_path: Path, config: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config.dashboard, "stale_after_hours", 30)
    assert build_snapshot(write_gold(tmp_path), config, NOW, None).stale_after_hours == 30


@pytest.mark.parametrize(
    "text",
    [
        None,
        "not json",
        "[]",
        "{}",
        '{"generated_at": 5}',
        '{"generated_at": "soon"}',
        '{"generated_at": "2026-12-27T11:25:00"}',
    ],
)
def test_broken_manifest_leaves_no_gold_time(
    tmp_path: Path, config: Config, text: str | None
) -> None:
    gold = write_gold(tmp_path)
    manifest = gold / OPERATIONS_PATHS["manifest"]
    manifest.unlink() if text is None else manifest.write_text(text, encoding="utf-8")
    snapshot = build_snapshot(gold, config, NOW, None)
    assert snapshot.gold_generated_at is None
    assert snapshot.employers is not None


def test_nothing_to_read(tmp_path: Path, config: Config) -> None:
    # Project needs no Gold, so it is broken through its label log.
    log = posting_label_store(config).path
    log.parent.mkdir(parents=True)
    log.write_text("not a label\nnot a label\n", encoding="utf-8")
    snapshot = build_snapshot(tmp_path / "gold", config, NOW, None)
    assert _built(snapshot) == []
    assert [issue.split(" could not")[0] for issue in snapshot.issues] == [
        f"Section {name}" for name in SECTION_NAMES
    ]


def test_invalid_values_are_not_quoted_in_issues(tmp_path: Path, config: Config) -> None:
    def spoil(gold: Gold) -> None:
        gold_part(gold, "employers")["employers"][0]["remote_count"] = PRIVATE_NAME

    snapshot = build_snapshot(write_gold(tmp_path, spoil), config, NOW, None)
    assert snapshot.issues == [
        "Section employers could not be built: ValidationError: EmployerRow is invalid at remote"
    ]


@pytest.mark.parametrize(
    ("relative", "key"),
    [(str(OPERATIONS_PATHS["collection"]), "finished_at"), ("feed/manifest.json", "row_count")],
)
def test_unreadable_values_are_not_quoted(
    tmp_path: Path, config: Config, capsys: pytest.CaptureFixture[str], relative: str, key: str
) -> None:
    def spoil(gold: Gold) -> None:
        gold[relative][key] = PRIVATE_NAME

    gold = write_gold(tmp_path / "gold", spoil)
    snapshot = build_snapshot(gold, config, NOW, None)
    assert "Section pipeline could not be built: ValueError (details withheld)" in snapshot.issues
    assert PRIVATE_NAME not in serialize(snapshot)
    out = tmp_path / "snapshot.json"
    assert main(["--out", str(out), "--gold-root", str(gold)]) == 0
    assert PRIVATE_NAME not in capsys.readouterr().out + out.read_text(encoding="utf-8")


def test_cli_error_does_not_quote_the_bad_value(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "scripts.export_dashboard_snapshot.build_snapshot", lambda *args: int(PRIVATE_NAME)
    )
    assert main(["--out", str(tmp_path / "out.json"), "--gold-root", str(tmp_path)]) == 1
    assert json.loads(capsys.readouterr().out) == {"error": "ValueError (details withheld)"}


def test_keys_read_from_a_file_are_not_quoted(tmp_path: Path, config: Config) -> None:
    def spoil(gold: Gold) -> None:
        gold_part(gold, "lifecycle")["event_counts"] = {PRIVATE_NAME: "many"}

    snapshot = build_snapshot(write_gold(tmp_path, spoil), config, NOW, None)
    assert snapshot.pipeline is None
    assert PRIVATE_NAME not in serialize(snapshot)


def test_local_folders_are_not_named(tmp_path: Path) -> None:
    error = FileNotFoundError(f"not found: {Path.home() / 'x'} and {tmp_path / 'y'}")
    text = describe_error(error, tmp_path)
    assert str(Path.home()) not in text and str(tmp_path) not in text


@pytest.mark.parametrize("label_log_broken", [True, False])
def test_cli_writes_nothing_without_a_gold_section(
    tmp_path: Path, config: Config, capsys: pytest.CaptureFixture[str], label_log_broken: bool
) -> None:
    # Project needs no Gold: it is built unless its label log is broken.
    if label_log_broken:
        log = posting_label_store(config).path
        log.parent.mkdir(parents=True)
        log.write_text("not a label\nnot a label\n", encoding="utf-8")
    out, schema = tmp_path / "snapshot.json", tmp_path / "schema.json"
    out.write_text("previous", encoding="utf-8")
    args = ["--out", str(out), "--schema-out", str(schema), "--gold-root", str(tmp_path / "no")]
    assert main(args) == 1
    assert json.loads(capsys.readouterr().out) == {
        "error": "SnapshotInputError: No section could be built from the Gold folder; "
        "no snapshot was written."
    }
    assert out.read_text(encoding="utf-8") == "previous" and not schema.exists()


def test_cli_failed_schema_write_leaves_no_snapshot(
    tmp_path: Path, config: Config, capsys: pytest.CaptureFixture[str]
) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("", encoding="utf-8")
    out = tmp_path / "snapshot.json"
    args = ["--out", str(out), "--schema-out", str(blocker / "schema.json")]
    assert main([*args, "--gold-root", str(write_gold(tmp_path / "gold"))]) == 1
    assert list(json.loads(capsys.readouterr().out)) == ["error"]
    assert not out.exists()


def test_private_names_never_reach_the_snapshot(tmp_path: Path, config: Config) -> None:
    def plant(gold: Gold) -> None:
        states = gold_part(gold, "collection")["board_states"]
        states["revived"] = [PRIVATE_NAME]
        for state in ("stale", "suspicious", "dead_candidate", "dead"):
            states["counts"][state] = 1
            states["targets"][state] = [PRIVATE_NAME]
        gold_part(gold, "collection")["targets"].append(
            {"target": PRIVATE_NAME, "outcome": "skipped: budget", "error": PRIVATE_NAME}
        )
        lifecycle = gold_part(gold, "lifecycle")
        lifecycle["failures"] = [{"target": PRIVATE_NAME}]
        lifecycle["events"] = [{"target": PRIVATE_NAME, "company": PRIVATE_NAME}]
        gold_part(gold, "manifest")["failures"] = [{"record": PRIVATE_NAME}]
        gold["feed/manifest.json"]["targets"] = [{"name": PRIVATE_NAME}]
        gold["collection/local/latest.json"] = {
            "mode": "local",
            "board_states": {"counts": {"stale": 1}, "targets": {"stale": [PRIVATE_NAME]}},
        }

    item = PostingItem(
        job_id="a",
        content_hash=None,
        source="greenhouse",
        company=PRIVATE_NAME,
        title=PRIVATE_NAME,
        predicted_family="data_engineering",
        predicted_seniority=None,
        predicted_country="United States",
        predicted_skills=(),
        titles_version="1.0.0",
        locations_version="1.0.0",
        skills_sha="0",
        url=None,
        location="Remote",
        description_excerpt="",
    )
    answers = PostingAnswers.model_validate(
        {
            "family_correct": True,
            "seniority": "correct",
            "country_correct": True,
            "wrong_skills": [],
            "missed_skills": [],
        }
    )
    posting_label_store(config).append(
        PostingLabel.from_item(
            item, answers, sampled=False, sample_seed=None, note=PRIVATE_NAME, labeled_at=NOW
        )
    )
    snapshot = build_snapshot(write_gold(tmp_path, plant), config, NOW, None)
    assert _built(snapshot) == list(SECTION_NAMES)
    assert PRIVATE_NAME not in serialize(snapshot)
    assert snapshot.issues == [
        "4 board name(s) were left out because they are not configured market targets."
    ]


def test_withheld_employer_pay_is_an_issue(tmp_path: Path, config: Config) -> None:
    def add(gold: Gold) -> None:
        currencies = gold_part(gold, "salaries")["currencies"]
        currencies.append({**currencies[0], "currency": "CAD"})

    snapshot = build_snapshot(write_gold(tmp_path, add), config, NOW, None)
    assert snapshot.issues == ["Pay by employer is not shown: Gold mixes currencies per employer."]


def _long_tails(gold: Gold) -> None:
    count = 3000
    skills = gold_part(gold, "skills")
    skills["skills"] = [{**skills["skills"][0], "skill": f"skill-{i}"} for i in range(count)]
    modelled = skills["bayesian"]["skills"]
    skills["bayesian"]["skills"] = [{**modelled[0], "skill": f"skill-{i}"} for i in range(count)]
    for name, key, field in (
        ("titles", "titles", "title"),
        ("employers", "employers", "employer"),
        ("locations", "regions", "region"),
        ("locations", "cities", "city"),
        ("salaries", "employers", "employer"),
    ):
        rows = gold_part(gold, name)[key]
        gold_part(gold, name)[key] = [{**rows[0], field: f"{field}-{i}"} for i in range(count)]


def test_long_tails_stay_under_the_size_limit(tmp_path: Path, config: Config) -> None:
    gold = write_gold(tmp_path, _long_tails)
    assert sum(path.stat().st_size for path in gold.rglob("*.json")) > 2_000_000
    snapshot = build_snapshot(gold, config, NOW, None)
    assert snapshot.issues == []
    assert len(serialize(snapshot).encode("utf-8")) < config.dashboard.max_snapshot_bytes


def test_an_oversized_snapshot_fails(
    tmp_path: Path, config: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config.dashboard, "max_snapshot_bytes", 100)
    with pytest.raises(ValueError, match="max_snapshot_bytes 100"):
        build_snapshot(write_gold(tmp_path), config, NOW, None)


def test_cli_writes_snapshot_and_schema(
    tmp_path: Path, config: Config, capsys: pytest.CaptureFixture[str]
) -> None:
    gold = write_gold(tmp_path / "gold")
    (gold / OPERATIONS_PATHS["collection"]).unlink()
    out, schema = tmp_path / "site" / "snapshot.json", tmp_path / "site" / "schema.json"
    args = ["--out", str(out), "--schema-out", str(schema), "--gold-root", str(gold)]
    assert main([*args, "--run-id", "7", "--run-url", "https://example.test/7"]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary == {
        "out": str(out),
        "bytes": out.stat().st_size,
        "sections_built": list(SECTION_NAMES),
        "sections_missing": [],
        "issues": 0,
        "pipeline_status": "unknown",
    }
    data = out.read_bytes()
    assert data.endswith(b"\n") and b"\r" not in data and data.count(b"\n") == 1
    built_by = Snapshot.model_validate_json(data).built_by
    assert built_by is not None and built_by.run_id == "7"
    assert schema.read_text(encoding="utf-8") == schema_text()


@pytest.mark.parametrize("extra", [[], ["--run-id", "7"]])
def test_cli_failure_prints_an_error(
    tmp_path: Path, config: Config, capsys: pytest.CaptureFixture[str], extra: list[str]
) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("", encoding="utf-8")
    out = blocker / "snapshot.json" if not extra else tmp_path / "snapshot.json"
    args = ["--out", str(out), "--gold-root", str(write_gold(tmp_path / "gold")), *extra]
    assert main(args) == 1
    assert list(json.loads(capsys.readouterr().out)) == ["error"]
    assert not out.exists()
