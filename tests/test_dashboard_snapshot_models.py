"""The snapshot.json contract: models, committed fixtures and schema, dashboard config."""

import copy
import json
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from dashboard.snapshot.fixtures import (
    empty_fixture,
    full_fixture,
    generated_contents,
    write_generated_files,
)
from dashboard.snapshot.models import (
    LIMIT_PLACES,
    SECTION_NAMES,
    Interval,
    Snapshot,
)
from utils.config import Config, DashboardConfig

ROOT = Path(__file__).resolve().parents[1]
# Mappings with free keys, not models.
MAPPINGS = {"limits", "lifecycle_events", "board_counts"}


def _full() -> dict[str, Any]:
    return full_fixture().model_dump(mode="json")


def _object_paths(value: Any, path: tuple[Any, ...] = ()) -> Iterator[tuple[Any, ...]]:
    """Yield the path of every model object in a dumped snapshot."""
    if isinstance(value, dict):
        yield path
        for key, child in value.items():
            if key not in MAPPINGS:
                yield from _object_paths(child, (*path, key))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from _object_paths(child, (*path, index))


def _config_data() -> dict[str, Any]:
    text = (ROOT / "config" / "dashboard.yaml").read_text(encoding="utf-8")
    data: dict[str, Any] = yaml.safe_load(text)
    return data


@pytest.mark.parametrize("build", [full_fixture, empty_fixture])
def test_fixtures_round_trip(build):
    snapshot = build()
    assert Snapshot.model_validate_json(snapshot.model_dump_json()) == snapshot


def test_full_fixture_fills_every_section_and_limit():
    snapshot = full_fixture()
    assert all(getattr(snapshot, name) is not None for name in SECTION_NAMES)
    assert set(snapshot.limits) == set(LIMIT_PLACES)
    assert snapshot.issues == []


def test_empty_fixture_has_no_sections_and_says_why():
    snapshot = empty_fixture()
    assert all(getattr(snapshot, name) is None for name in SECTION_NAMES)
    assert len(snapshot.issues) == len(SECTION_NAMES)
    for name, issue in zip(SECTION_NAMES, snapshot.issues, strict=True):
        assert issue.startswith(f"Section {name} could not be built: ")


@pytest.mark.parametrize("relative", sorted(generated_contents()))
def test_committed_generated_files_are_current(relative):
    committed = (ROOT / relative).read_text(encoding="utf-8")
    assert committed == generated_contents()[relative], (
        f"{relative} is out of date: run dashboard.snapshot.fixtures.write_generated_files"
    )


def test_write_generated_files_writes_all_three(tmp_path):
    written = write_generated_files(tmp_path)
    assert sorted(path.relative_to(tmp_path).as_posix() for path in written) == [
        "dashboard/web/snapshot.schema.json",
        "dashboard/web/src/fixtures/empty.json",
        "dashboard/web/src/fixtures/full.json",
    ]
    assert all(b"\r\n" not in path.read_bytes() for path in written)


def test_extra_field_is_rejected_on_every_object():
    original = _full()
    paths = list(_object_paths(original))
    assert len(paths) > len(SECTION_NAMES)
    for path in paths:
        data = copy.deepcopy(original)
        target: Any = data
        for step in path:
            target = target[step]
        target["surprise"] = 1
        with pytest.raises(ValidationError, match="surprise"):
            Snapshot.model_validate(data)


def test_every_schema_object_forbids_extra_fields():
    schema = Snapshot.model_json_schema()
    for name, definition in {"Snapshot": schema, **schema["$defs"]}.items():
        assert definition["additionalProperties"] is False, name


@pytest.mark.parametrize("version", ["2", 1])
def test_other_schema_version_is_rejected(version):
    with pytest.raises(ValidationError, match="schema_version"):
        Snapshot.model_validate({**_full(), "schema_version": version})


@pytest.mark.parametrize(("mean", "low", "high"), [(0.2, 0.3, 0.4), (0.5, 0.3, 0.4)])
def test_interval_out_of_order_is_rejected(mean, low, high):
    with pytest.raises(ValidationError, match="low <= mean <= high"):
        Interval(mean=mean, low=low, high=high)


@pytest.mark.parametrize("share", [1.01, -0.01])
def test_share_outside_unit_range_is_rejected(share):
    data = _full()
    data["skills"]["top"][0]["share"] = share
    with pytest.raises(ValidationError, match="share"):
        Snapshot.model_validate(data)


def test_negative_count_is_rejected():
    data = _full()
    data["pipeline"]["board_counts"]["ok"] = -1
    with pytest.raises(ValidationError, match="board_counts"):
        Snapshot.model_validate(data)


def test_real_dashboard_config_loads():
    config = Config().dashboard
    assert set(config.limits) == set(LIMIT_PLACES)
    assert config.stale_after_hours == 26
    assert config.collection_time_utc == "10:17"
    assert "other" not in config.heat_families
    assert set(config.heat_families) <= set(Config().collection.technical_families)


def _missing_place(data: dict[str, Any]) -> None:
    del data["limits"]["overview.lead"]


def _extra_place(data: dict[str, Any]) -> None:
    data["limits"]["overview.unknown"] = ["A sentence."]


def _empty_list(data: dict[str, Any]) -> None:
    data["limits"]["overview.lead"] = []


def _empty_sentence(data: dict[str, Any]) -> None:
    data["limits"]["overview.lead"] = [""]


@pytest.mark.parametrize("change", [_missing_place, _extra_place, _empty_list, _empty_sentence])
def test_bad_limits_are_rejected(change):
    data = _config_data()
    change(data)
    with pytest.raises(ValidationError, match="limits"):
        DashboardConfig.model_validate(data)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("collection_time_utc", "24:00"),
        ("collection_time_utc", "9:17"),
        ("collection_time_utc", "10:60"),
        ("stale_after_hours", 0),
        ("top_n", {"skills": 0}),
    ],
)
def test_bad_values_are_rejected(key, value):
    data = _config_data()
    data[key] = {**data[key], **value} if isinstance(value, dict) else value
    with pytest.raises(ValidationError, match=key):
        DashboardConfig.model_validate(data)


def test_project_item_takes_a_date():
    data = _config_data()
    data["project_status"][0]["date"] = "2026-12-16"
    assert DashboardConfig.model_validate(data).project_status[0].date == date(2026, 12, 16)


def test_full_fixture_lists_a_watchlist_board_only_by_hash():
    pipeline = full_fixture().pipeline
    assert pipeline is not None
    boards = {board.target: board.state for board in pipeline.boards_to_watch}
    assert boards["watchlist#0a1b2c3d"] == "stale"
    assert pipeline.board_counts["stale"] == len(boards)


def test_generated_schema_is_sorted_json():
    text = generated_contents()["dashboard/web/snapshot.schema.json"]
    assert text == json.dumps(json.loads(text), indent=2, sort_keys=True) + "\n"
