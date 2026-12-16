"""Tests for configuration-driven extractor construction."""

import time
from collections import Counter
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from extractors import (
    AshbyExtractor,
    ExtractorRegistry,
    ExtractorRegistryError,
    GreenhouseExtractor,
    LeverExtractor,
    NextEraExtractor,
    PhenomExtractor,
    WorkdayExtractor,
)
from storage import BronzeStorage
from tests.support.targets import COHORT_FIELDS
from utils.checkpoint import CheckpointManager
from utils.config import (
    Config,
    ConfigError,
    ExtractorTargetsConfig,
    SourceAccessPolicy,
    SourcesConfig,
)


def configured_targets() -> ExtractorTargetsConfig:
    """Return one enabled target for every supported extractor plugin."""
    return ExtractorTargetsConfig.model_validate(
        {
            "targets": [
                {
                    **COHORT_FIELDS,
                    "name": "acme-greenhouse",
                    "source": "greenhouse",
                    "company_name": "Acme, Inc.",
                    "board_token": "acme",
                },
                {
                    **COHORT_FIELDS,
                    "name": "acme-lever",
                    "source": "lever",
                    "company_name": "Acme, Inc.",
                    "site": "acme",
                },
                {
                    **COHORT_FIELDS,
                    "name": "acme-ashby",
                    "source": "ashby",
                    "company_name": "Acme, Inc.",
                    "job_board_name": "Acme",
                    "include_unlisted": True,
                },
                {
                    **COHORT_FIELDS,
                    "name": "acme-workday",
                    "source": "workday",
                    "company_name": "Acme, Inc.",
                    "host": "https://acme.wd5.myworkdayjobs.com",
                    "tenant": "acme",
                    "site": "External",
                    "page_size": 10,
                },
                {
                    **COHORT_FIELDS,
                    "name": "acme-nextera",
                    "source": "nextera",
                    "company_name": "Acme Energy",
                    "host": "https://jobs.example-energy.com",
                    "site": "acme-energy",
                },
                {
                    **COHORT_FIELDS,
                    "name": "acme-phenom",
                    "source": "phenom",
                    "company_name": "Acme, Inc.",
                    "host": "https://careers.acme.example",
                    "tenant": "ACMEUS",
                    "site": "acme",
                    "locale": "en_us",
                    "path_prefix": "/us/en",
                },
            ]
        }
    )


def build_registry(tmp_path: Path, targets: ExtractorTargetsConfig) -> ExtractorRegistry:
    """Build a registry with isolated filesystem dependencies."""
    return ExtractorRegistry(
        targets=targets,
        bronze_storage=BronzeStorage(tmp_path / "bronze"),
        checkpoint_manager=CheckpointManager(tmp_path / "checkpoints"),
    )


def test_default_configuration_documents_all_target_shapes() -> None:
    targets = Config().extractor_targets.targets

    assert {target.source for target in targets} == {
        "greenhouse",
        "lever",
        "ashby",
        "workday",
        "nextera",
        "phenom",
    }
    original = [target for target in targets if target.cohort == "2026-10-original"]
    assert [target.name for target in original if target.enabled] == [
        "palantir-lever",
        "modmed-workday",
        "nextera-energy",
        "chewy-phenom",
        "cloudflare-greenhouse",
        "datadog-greenhouse",
        "ramp-ashby",
        "workday-careers",
        "chime-greenhouse",
        "spotify-lever",
        "owner-ashby",
        "voloridge-greenhouse",
        "wurl-greenhouse",
        "guidepoint-greenhouse",
        "fti-consulting-workday",
        "workiva-workday",
        "chemours-workday",
        "athena-workday",
    ]
    # The census panel is checked in tests/test_census_candidates.py.
    assert {target.cohort for target in targets} == {"2026-10-original", "2026-12-panel"}
    targets_by_name = {target.name: target.model_dump() for target in targets}
    assert targets_by_name["palantir-lever"]["site"] == "palantir"
    assert targets_by_name["modmed-workday"]["host"] == "https://modmed.wd501.myworkdayjobs.com"
    assert targets_by_name["modmed-workday"]["tenant"] == "modmed"
    assert targets_by_name["modmed-workday"]["site"] == "ModMed12"
    assert targets_by_name["nextera-energy"]["host"] == "https://jobs.nexteraenergy.com"
    assert targets_by_name["nextera-energy"]["site"] == "nextera-energy"
    assert targets_by_name["chewy-phenom"]["tenant"] == "CHINUS"
    assert targets_by_name["chewy-phenom"]["site"] == "chewy"
    assert targets_by_name["cloudflare-greenhouse"]["board_token"] == "cloudflare"
    assert targets_by_name["datadog-greenhouse"]["board_token"] == "datadog"
    assert targets_by_name["ramp-ashby"]["job_board_name"] == "ramp"

    registry = ExtractorRegistry()
    assert registry.access_policy_for("palantir-lever").value == "public_api"
    assert registry.access_policy_for("chewy-phenom").value == "public_feed"


def test_registry_instantiates_every_configured_extractor(tmp_path: Path) -> None:
    registry = build_registry(tmp_path, configured_targets())
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _request: (_ for _ in ()).throw(AssertionError("unexpected network request"))
        )
    )

    extractors = registry.create_enabled(client=client)

    assert isinstance(extractors["acme-greenhouse"], GreenhouseExtractor)
    assert isinstance(extractors["acme-lever"], LeverExtractor)
    assert isinstance(extractors["acme-ashby"], AshbyExtractor)
    assert isinstance(extractors["acme-workday"], WorkdayExtractor)
    assert isinstance(extractors["acme-nextera"], NextEraExtractor)
    assert isinstance(extractors["acme-phenom"], PhenomExtractor)
    assert extractors["acme-ashby"].include_unlisted is True
    assert extractors["acme-workday"].page_size == 10
    assert extractors["acme-nextera"].site == "acme-energy"
    assert extractors["acme-phenom"].tenant == "ACMEUS"
    assert all(
        extractor.bronze_storage is registry.bronze_storage for extractor in extractors.values()
    )
    assert all(
        extractor.checkpoint_manager is registry.checkpoint_manager
        for extractor in extractors.values()
    )


def test_checkpoint_names_are_scoped_to_company_sites(tmp_path: Path) -> None:
    registry = build_registry(tmp_path, configured_targets())

    extractors = registry.create_enabled()
    checkpoint_names = [extractor.checkpoint_name for extractor in extractors.values()]

    assert len(checkpoint_names) == len(set(checkpoint_names))
    assert "greenhouse-acme-extractor" in checkpoint_names
    assert "workday-acme/External-extractor" in checkpoint_names
    assert "nextera-acme-energy-extractor" in checkpoint_names
    assert "phenom-acme-extractor" in checkpoint_names
    for extractor in extractors.values():
        close = getattr(extractor, "close", None)
        if callable(close):
            close()


def test_registry_rejects_disabled_and_unknown_targets(tmp_path: Path) -> None:
    targets = ExtractorTargetsConfig.model_validate(
        {
            "targets": [
                {
                    **COHORT_FIELDS,
                    "name": "disabled-lever",
                    "source": "lever",
                    "enabled": False,
                    "site": "acme",
                }
            ]
        }
    )
    registry = build_registry(tmp_path, targets)

    try:
        registry.create("disabled-lever")
    except ExtractorRegistryError as exc:
        assert "disabled" in str(exc).casefold()
    else:
        raise AssertionError("disabled targets must not be created implicitly")

    extractor = registry.create("disabled-lever", allow_disabled=True)
    assert isinstance(extractor, LeverExtractor)
    extractor.close()

    try:
        registry.create("missing")
    except ExtractorRegistryError as exc:
        assert "unknown" in str(exc).casefold()
    else:
        raise AssertionError("unknown target names must fail fast")


def test_registry_never_automates_a_disallowed_source_policy(tmp_path: Path) -> None:
    targets = ExtractorTargetsConfig.model_validate(
        {
            "targets": [
                {
                    **COHORT_FIELDS,
                    "name": "manual-greenhouse",
                    "source": "greenhouse",
                    "enabled": False,
                    "board_token": "manual",
                }
            ]
        }
    )
    source_config = SourcesConfig.model_validate(
        {
            "enabled_sources": [],
            "sources": {
                "greenhouse": {
                    "enabled": False,
                    "type": "ats",
                    "access_policy": "manual_import",
                    "base_url": "https://example.com/jobs",
                    "api_base_url": "https://example.com/api",
                    "rate_limit_per_minute": 1,
                }
            },
        }
    )
    registry = ExtractorRegistry(
        targets=targets,
        source_config=source_config,
        bronze_storage=BronzeStorage(tmp_path / "bronze"),
        checkpoint_manager=CheckpointManager(tmp_path / "checkpoints"),
    )

    try:
        registry.create("manual-greenhouse", allow_disabled=True)
    except ExtractorRegistryError as exc:
        assert "automation is prohibited" in str(exc).casefold()
        assert "manual_import" in str(exc)
    else:
        raise AssertionError("allow_disabled must not bypass source access policy")


def test_target_names_must_be_unique_case_insensitively() -> None:
    try:
        ExtractorTargetsConfig.model_validate(
            {
                "targets": [
                    {**COHORT_FIELDS, "name": "Acme", "source": "lever", "site": "acme"},
                    {**COHORT_FIELDS, "name": "acme", "source": "ashby", "job_board_name": "acme"},
                ]
            }
        )
    except ValidationError as exc:
        assert "unique" in str(exc).casefold()
    else:
        raise AssertionError("target names must be unique")


def write_yaml(path: Path, data: object) -> Path:
    """Write one YAML fixture file, creating its folder."""
    import yaml

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


def test_default_targets_carry_cohort_metadata() -> None:
    targets = Config().extractor_targets.targets
    industries = set(Config().collection.industries)

    cohorts = Counter(target.cohort for target in targets)
    assert cohorts["2026-10-original"] == 18
    assert cohorts["2026-12-panel"] == 170
    assert set(cohorts) == {"2026-10-original", "2026-12-panel"}
    for target in targets:
        assert target.added_on is not None
        assert target.industry in industries
        assert target.size_band in {"<200", "200-1k", "1k-10k", "10k+"}


def test_watchlist_targets_merge_with_cohort_watchlist(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data_dir = tmp_path / "jmip-data"
    write_yaml(
        data_dir / "config" / "watchlist.yaml",
        {
            "targets": [
                # No cohort (forced to watchlist) and no added_on/industry/size_band.
                {
                    "name": "example-watch-greenhouse",
                    "source": "greenhouse",
                    "company_name": "Example Watch Co",
                    "board_token": "examplewatch",
                }
            ]
        },
    )
    monkeypatch.setenv("JMIP_PIPELINE_DATA_DIR", str(data_dir))
    config = Config()

    assert config.watchlist_path == data_dir / "config" / "watchlist.yaml"
    registry = ExtractorRegistry(
        config=config,
        targets=configured_targets(),
        bronze_storage=BronzeStorage(tmp_path / "bronze"),
        checkpoint_manager=CheckpointManager(tmp_path / "checkpoints"),
    )

    assert registry.configured_names[-1] == "example-watch-greenhouse"
    assert len(registry.configured_names) == len(configured_targets().targets) + 1
    assert registry.cohort_for("example-watch-greenhouse") == "watchlist"
    assert registry.is_watchlist_only("example-watch-greenhouse")
    assert registry.is_watchlist("example-watch-greenhouse")
    assert registry.cohort_for("acme-lever") == "2026-10-original"
    assert not registry.is_watchlist_only("acme-lever")
    assert not registry.is_watchlist("acme-lever")
    assert isinstance(registry.create("example-watch-greenhouse"), GreenhouseExtractor)


def test_missing_or_unset_watchlist_means_no_watchlist_targets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert Config().watchlist_path is None
    assert Config().watchlist_targets.targets == []
    monkeypatch.setenv("JMIP_PIPELINE_DATA_DIR", str(tmp_path / "empty-data"))
    assert Config().watchlist_targets.targets == []


def test_watchlist_cohort_entries_still_need_cohort_metadata_if_not_watchlist() -> None:
    with pytest.raises(ValidationError, match="added_on"):
        ExtractorTargetsConfig.model_validate(
            {
                "targets": [
                    {
                        "name": "acme-lever",
                        "source": "lever",
                        "site": "acme",
                        "cohort": "2026-11-census",
                    }
                ]
            }
        )
    with pytest.raises(ValidationError, match="cohort"):
        ExtractorTargetsConfig.model_validate(
            {"targets": [{"name": "acme-lever", "source": "lever", "site": "acme"}]}
        )


def test_watchlist_targets_obey_source_access_policy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data_dir = tmp_path / "jmip-data"
    write_yaml(
        data_dir / "config" / "watchlist.yaml",
        {"targets": [{"name": "watch-lever", "source": "lever", "site": "examplewatch"}]},
    )
    monkeypatch.setenv("JMIP_PIPELINE_DATA_DIR", str(data_dir))
    source_config = Config().sources.model_copy(deep=True)
    source_config.sources["lever"].access_policy = SourceAccessPolicy.MANUAL_IMPORT

    with pytest.raises(
        ExtractorRegistryError, match="watchlist#[0-9a-f]{8} cannot use access policy"
    ):
        ExtractorRegistry(
            targets=ExtractorTargetsConfig(),
            source_config=source_config,
            bronze_storage=BronzeStorage(tmp_path / "bronze"),
            checkpoint_manager=CheckpointManager(tmp_path / "checkpoints"),
        )


def test_public_targets_reject_watchlist_cohort(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    targets_file = write_yaml(
        tmp_path / "targets.yaml",
        {
            "targets": [
                {
                    "name": "example-watch-lever",
                    "source": "lever",
                    "site": "examplewatch",
                    "cohort": "watchlist",
                }
            ]
        },
    )
    monkeypatch.setenv("JMIP_EXTRACTOR_TARGETS_FILE", str(targets_file))

    with pytest.raises(ConfigError, match="watchlist"):
        _ = Config().extractor_targets


def test_public_targets_reject_unknown_industry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    targets_file = write_yaml(
        tmp_path / "targets.yaml",
        {
            "targets": [
                {
                    **COHORT_FIELDS,
                    "name": "x",
                    "source": "lever",
                    "site": "x",
                    "industry": "alchemy",
                }
            ]
        },
    )
    monkeypatch.setenv("JMIP_EXTRACTOR_TARGETS_FILE", str(targets_file))

    with pytest.raises(ConfigError, match="alchemy"):
        _ = Config().extractor_targets


def test_extractor_targets_file_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    targets_file = write_yaml(
        tmp_path / "staged.yaml",
        {"targets": [{**COHORT_FIELDS, "name": "staged-lever", "source": "lever", "site": "s"}]},
    )
    assert len(Config().extractor_targets.targets) == 188

    monkeypatch.setenv("JMIP_EXTRACTOR_TARGETS_FILE", str(targets_file))
    assert Config().extractor_targets_path == targets_file
    assert [target.name for target in Config().extractor_targets.targets] == ["staged-lever"]

    monkeypatch.setenv("JMIP_EXTRACTOR_TARGETS_FILE", "")
    assert len(Config().extractor_targets.targets) == 188


def test_no_watchlist_cohort_in_repo_config() -> None:
    import re

    config_dir = Path(__file__).resolve().parents[1] / "config"
    pattern = re.compile(r"""cohort\s*:\s*["']?watchlist""", re.IGNORECASE)
    offenders = [
        path.relative_to(config_dir).as_posix()
        for path in sorted(config_dir.rglob("*"))
        if path.is_file() and pattern.search(path.read_text(encoding="utf-8", errors="ignore"))
    ]
    assert offenders == []
    assert not (config_dir / "watchlist.yaml").exists()
    # Watchlist queries describe the jobs the owner looks for: they live only in jmip-data.
    query_list = re.compile(r"^\s*queries\s*:", re.MULTILINE)
    with_queries = [
        path.relative_to(config_dir).as_posix()
        for path in sorted(config_dir.rglob("watchlist.yaml"))
        if query_list.search(path.read_text(encoding="utf-8", errors="ignore"))
    ]
    assert with_queries == []


@pytest.mark.parametrize(
    "entry",
    [
        # Unknown field, bad page size, unknown industry: each error must not quote values.
        {
            "name": "example-watch-co",
            "source": "greenhouse",
            "board_token": "examplewatchtoken",
            "nickname": "examplewatchnick",
        },
        {
            "name": "example-watch-co",
            "source": "workday",
            "host": "https://examplewatchtoken.example",
            "tenant": "examplewatchtoken",
            "site": "examplewatchtoken",
            "page_size": 99,
        },
        {
            "name": "example-watch-co",
            "source": "greenhouse",
            "board_token": "examplewatchtoken",
            "industry": "examplewatchindustry",
        },
    ],
)
def test_watchlist_config_errors_never_quote_entries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, entry: dict[str, object]
) -> None:
    data_dir = tmp_path / "jmip-data"
    write_yaml(data_dir / "config" / "watchlist.yaml", {"targets": [entry]})
    monkeypatch.setenv("JMIP_PIPELINE_DATA_DIR", str(data_dir))

    with pytest.raises(ConfigError) as caught:
        _ = Config().watchlist_targets

    message = str(caught.value)
    assert "targets.0" in message
    assert "example-watch-co" not in message
    assert "examplewatch" not in message
    # No chained Pydantic error (which quotes input values) rides along in a traceback.
    assert caught.value.__cause__ is None
    assert caught.value.__context__ is None or caught.value.__suppress_context__


def test_watchlist_name_clash_and_yaml_errors_never_quote_entries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from utils.config import parse_watchlist

    clash = parse_watchlist(
        {"targets": [{"name": "acme-lever", "source": "lever", "site": "examplewatchboard"}]}
    )
    with pytest.raises(ExtractorRegistryError) as caught:
        ExtractorRegistry(
            targets=configured_targets(),
            watchlist=clash,
            bronze_storage=BronzeStorage(tmp_path / "bronze"),
            checkpoint_manager=CheckpointManager(tmp_path / "checkpoints"),
        )
    assert "acme-lever" not in str(caught.value)
    assert "examplewatch" not in str(caught.value)

    data_dir = tmp_path / "jmip-data"
    path = data_dir / "config" / "watchlist.yaml"
    path.parent.mkdir(parents=True)
    path.write_text("targets: [{name: example-watch-co, board_token: examplewatch", "utf-8")
    monkeypatch.setenv("JMIP_PIPELINE_DATA_DIR", str(data_dir))
    with pytest.raises(ConfigError) as yaml_error:
        _ = Config().watchlist_targets
    assert "examplewatch" not in str(yaml_error.value)
    assert "example-watch-co" not in str(yaml_error.value)


# Watchlist-only queries (refocus Part D, Task 11d): extra searches from the private watchlist
# file that run only on watchlist-only targets of queried sources.

WATCH_WORKDAY = {
    "name": "example-watch-workday",
    "source": "workday",
    "company_name": "Example Watch Co",
    "host": "https://examplewatch.wd1.myworkdayjobs.com",
    "tenant": "examplewatch",
    "site": "careers",
}


def test_watchlist_queries_parse_and_reject_targets_field(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from utils.config import WatchlistConfig, WatchlistError, parse_watchlist

    parsed = parse_watchlist(
        {
            "targets": [WATCH_WORKDAY],
            "queries": [
                {"name": "part-time", "query": "Part Time"},
                {"name": "lab", "query": "Research Assistant", "location": "Remote"},
            ],
        }
    )
    assert isinstance(parsed, WatchlistConfig)
    assert [query.name for query in parsed.queries] == ["part-time", "lab"]
    assert parsed.queries[1].location == "Remote"
    assert parse_watchlist({"targets": [WATCH_WORKDAY]}).queries == []

    with pytest.raises(WatchlistError) as caught:
        parse_watchlist(
            {
                "targets": [WATCH_WORKDAY],
                "queries": [
                    {"name": "part-time", "query": "Part Time"},
                    {"name": "examplewatchquery", "query": "Watch Phrase", "targets": ["x"]},
                ],
            }
        )
    message = str(caught.value)
    assert "queries.1" in message and "targets" in message
    assert "examplewatchquery" not in message and "Watch Phrase" not in message

    with pytest.raises(WatchlistError) as unknown_field:
        parse_watchlist({"queries": [{"name": "q", "query": "Watch Phrase", "extra": "x"}]})
    assert "queries.0" in str(unknown_field.value)
    assert "Watch Phrase" not in str(unknown_field.value)

    # The same rules hold when the private file is read through Config.
    data_dir = tmp_path / "jmip-data"
    write_yaml(
        data_dir / "config" / "watchlist.yaml",
        {"targets": [WATCH_WORKDAY], "queries": [{"name": "part-time", "query": "Part Time"}]},
    )
    monkeypatch.setenv("JMIP_PIPELINE_DATA_DIR", str(data_dir))
    loaded = Config().watchlist_targets
    assert [query.query for query in loaded.queries] == ["Part Time"]
    registry = ExtractorRegistry(
        targets=configured_targets(),
        bronze_storage=BronzeStorage(tmp_path / "bronze"),
        checkpoint_manager=CheckpointManager(tmp_path / "checkpoints"),
    )
    assert [query.name for query in registry.watchlist_queries] == ["part-time"]


def test_watchlist_query_name_clash_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from utils.config import WatchlistError, parse_watchlist, watchlist_label

    market = [query.name for query in Config().collection.queries]
    assert "data" in market
    clashing = {
        "targets": [WATCH_WORKDAY],
        "queries": [
            {"name": "part-time", "query": "Part Time"},
            {"name": "DATA", "query": "Examplewatch Phrase"},
        ],
    }
    with pytest.raises(WatchlistError) as caught:
        parse_watchlist(clashing, market_query_names=market)
    message = str(caught.value)
    assert "queries.1" in message
    assert "DATA" not in message and "Examplewatch Phrase" not in message

    repeated = {"queries": [{"name": "lab", "query": "One"}, {"name": "Lab", "query": "Two"}]}
    with pytest.raises(WatchlistError) as twice:
        parse_watchlist(repeated)
    assert "queries.1" in str(twice.value)
    assert "Lab" not in str(twice.value) and "Two" not in str(twice.value)

    data_dir = tmp_path / "jmip-data"
    write_yaml(data_dir / "config" / "watchlist.yaml", clashing)
    monkeypatch.setenv("JMIP_PIPELINE_DATA_DIR", str(data_dir))
    with pytest.raises(ConfigError) as config_error:
        _ = Config().watchlist_targets
    assert "queries.1" in str(config_error.value)
    assert "Examplewatch Phrase" not in str(config_error.value)
    assert "DATA" not in str(config_error.value)

    # Query log names: a label for a watchlist query, the name for a market query.
    write_yaml(
        data_dir / "config" / "watchlist.yaml",
        {"targets": [WATCH_WORKDAY], "queries": [{"name": "part-time", "query": "Part Time"}]},
    )
    registry = ExtractorRegistry(
        targets=configured_targets(),
        bronze_storage=BronzeStorage(tmp_path / "bronze"),
        checkpoint_manager=CheckpointManager(tmp_path / "checkpoints"),
    )
    target = "example-watch-workday"
    assert registry.query_log_name(target, "part-time") == watchlist_label("part-time")
    assert registry.query_log_name(target, "data") == "data"


def test_dead_since_in_the_future_is_rejected() -> None:
    from datetime import UTC, date, datetime, timedelta

    from utils.config import parse_watchlist

    base = {**COHORT_FIELDS, "name": "example-lever", "source": "lever", "site": "example"}
    today = datetime.now(UTC).date()
    confirmed = ExtractorTargetsConfig.model_validate(
        {"targets": [{**base, "dead_since": today.isoformat(), "dead_reason": "board removed"}]}
    )
    assert confirmed.targets[0].dead_since == today
    assert confirmed.targets[0].dead_reason == "board removed"
    assert ExtractorTargetsConfig.model_validate({"targets": [base]}).targets[0].dead_since is None
    tomorrow = (today + timedelta(days=1)).isoformat()
    with pytest.raises(ValidationError, match="dead_since"):
        ExtractorTargetsConfig.model_validate({"targets": [{**base, "dead_since": tomorrow}]})
    with pytest.raises(ValidationError, match="dead_since"):
        ExtractorTargetsConfig.model_validate({"targets": [{**base, "dead_since": "soon"}]})
    # Watchlist targets share the model, so the private file accepts the same fields.
    watch = {"name": "example-watch-lever", "source": "lever", "site": "examplewatch"}
    parsed = parse_watchlist({"targets": [{**watch, "dead_since": "2026-12-01"}]})
    assert parsed.targets[0].dead_since == date(2026, 12, 1)


def test_dead_reason_needs_dead_since() -> None:
    base = {**COHORT_FIELDS, "name": "example-lever", "source": "lever", "site": "example"}
    with pytest.raises(ValidationError, match="dead_reason needs dead_since"):
        ExtractorTargetsConfig.model_validate({"targets": [{**base, "dead_reason": "gone"}]})
    with pytest.raises(ValidationError, match="dead_reason"):
        ExtractorTargetsConfig.model_validate(
            {"targets": [{**base, "dead_since": "2026-12-01", "dead_reason": ""}]}
        )
    with pytest.raises(ValidationError, match="dead_reason"):
        ExtractorTargetsConfig.model_validate(
            {"targets": [{**base, "dead_since": "2026-12-01", "dead_reason": "x" * 201}]}
        )


@pytest.mark.skipif(not hasattr(time, "tzset"), reason="needs time.tzset (POSIX)")
def test_dead_since_future_check_uses_the_utc_date(monkeypatch: pytest.MonkeyPatch) -> None:
    from datetime import UTC, datetime, timedelta

    base = {**COHORT_FIELDS, "name": "example-lever", "source": "lever", "site": "example"}
    utc_today = datetime.now(UTC).date()
    # A local zone whose date differs from the UTC date right now: 12 hours behind before
    # noon UTC (local yesterday), 14 hours ahead after (local tomorrow). POSIX TZ names
    # invert the sign.
    behind = datetime.now(UTC).hour < 12
    monkeypatch.setenv("TZ", "Etc/GMT+12" if behind else "Etc/GMT-14")
    time.tzset()
    try:
        if behind:
            # The UTC date is today, though the local calendar has not reached it yet.
            parsed = ExtractorTargetsConfig.model_validate(
                {"targets": [{**base, "dead_since": utc_today.isoformat()}]}
            )
            assert parsed.targets[0].dead_since == utc_today
        else:
            # The local calendar has reached tomorrow, but the UTC date has not.
            tomorrow = (utc_today + timedelta(days=1)).isoformat()
            with pytest.raises(ValidationError, match="dead_since"):
                ExtractorTargetsConfig.model_validate(
                    {"targets": [{**base, "dead_since": tomorrow}]}
                )
    finally:
        monkeypatch.undo()
        time.tzset()
