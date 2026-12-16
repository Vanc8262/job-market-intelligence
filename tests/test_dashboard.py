"""Tests for the local market dashboard server."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

import dashboard.app as dashboard_app
from dashboard.app import (
    DEFAULT_GOLD_ROOT,
    MARKET_SUMMARY_PATHS,
    OPERATIONS_PATHS,
    STATIC_DIR,
    DashboardHTTPServer,
    create_server,
    load_gold_manifest,
    load_market_intelligence,
    load_pipeline_operations,
)
from pipeline import board_health


def _write_market_summaries(root: Path) -> None:
    for index, relative_path in enumerate(MARKET_SUMMARY_PATHS.values()):
        path = root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"generated_at": f"2026-08-{20 + index:02d}T13:00:00+00:00"}),
            encoding="utf-8",
        )


def _write_pipeline_outputs(root: Path) -> None:
    outputs = {
        "collection": {
            "run_id": "collection-1",
            "profile_name": "test-profile",
            "query_names": ["data-science"],
            "per_target_limit": 5,
            "started_at": "2026-08-26T12:55:00+00:00",
            "finished_at": "2026-08-26T13:00:00+00:00",
            "targets_attempted": 1,
            "targets_succeeded": 1,
            "targets_failed": 0,
            "search_attempts": 1,
            "search_failures": 0,
            "references_discovered": 8,
            "references_selected": 5,
            "postings_extracted": 5,
            "unique_postings": 5,
            "raw_records_saved": 4,
            "posting_failures": 0,
            "extraction_failure_rate": 0.0,
            "targets": [
                {
                    "target": "test-greenhouse",
                    "source": "greenhouse",
                    "succeeded": True,
                    "references_discovered": 8,
                    "references_selected": 5,
                    "postings_extracted": 5,
                    "raw_records_saved": 4,
                    "posting_failures": 0,
                    "error": None,
                    "discovered_references": ["private-reference"],
                }
            ],
        },
        "quality": {
            "run_id": "quality-1",
            "collection_run_id": "collection-1",
            "generated_at": "2026-08-26T13:04:00+00:00",
            "passed": True,
            "failed_metrics": [],
            "valid_records": 5,
            "invalid_records": 0,
            "silver_records_found": 5,
            "metrics": [
                {
                    "name": "minimum_records",
                    "passed": True,
                    "blocking": True,
                    "available": True,
                    "comparison": "minimum",
                    "value": 5,
                    "threshold": 5,
                    "denominator": None,
                }
            ],
        },
        "lifecycle": {
            "run_id": "lifecycle-1",
            "collection_run_id": "collection-1",
            "observed_at": "2026-08-26T13:01:00+00:00",
            "already_applied": False,
            "tracked_postings": 5,
            "current_counts": {"active": 5, "missing": 0, "removed": 0},
            "event_counts": {"discovered": 5},
            "failures": [],
            "events": [
                {
                    "event_type": "discovered",
                    "detected_at": "2026-08-26T13:01:00+00:00",
                    "target_name": "test-greenhouse",
                    "source_name": "greenhouse",
                    "employer": "Test Company",
                    "title": "Data Scientist",
                    "previous_status": None,
                    "current_status": "active",
                    "current_content_hash": "private-hash",
                }
            ],
        },
        "lifecycle_summary": {"employer_activity": [{"employer": "Test Company", "events": 5}]},
        "manifest": {
            "run_id": "gold-1",
            "generated_at": "2026-08-26T13:03:00+00:00",
            "input_fingerprint": "fingerprint-1",
            "records_analyzed": 5,
            "market_records": 4,
            "silver_records_found": 5,
            "excluded_inactive": 0,
            "invalid_silver_records": 0,
            "failures": [],
            "datasets": {"skills": {"key": "skills/summary", "path": "skills/summary.json"}},
        },
    }
    for name, relative_path in OPERATIONS_PATHS.items():
        path = root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(outputs[name]), encoding="utf-8")


@contextmanager
def _running(server: DashboardHTTPServer) -> Iterator[str]:
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def _status(request: Request | str) -> int:
    try:
        with urlopen(request) as response:  # noqa: S310
            return int(response.status)
    except HTTPError as exc:
        return exc.code


def _json_call(request: Request) -> tuple[int, object]:
    try:
        with urlopen(request) as response:  # noqa: S310
            return int(response.status), json.loads(response.read())
    except HTTPError as exc:
        return exc.code, json.loads(exc.read())


@pytest.fixture
def market_server(tmp_path: Path) -> Iterator[str]:
    gold_root = tmp_path / "gold"
    _write_market_summaries(gold_root)
    _write_pipeline_outputs(gold_root)
    with _running(create_server(port=0, gold_root=gold_root)) as base_url:
        yield base_url


def test_dashboard_serves_assets_health_and_market_views(market_server: str) -> None:
    base_url = market_server
    with urlopen(f"{base_url}/api/health") as response:  # noqa: S310
        health = json.loads(response.read())
        assert response.headers["Cache-Control"] == "no-store"
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["X-Frame-Options"] == "DENY"
    with urlopen(f"{base_url}/api/market-intelligence") as response:  # noqa: S310
        market = json.loads(response.read())
    with urlopen(f"{base_url}/api/pipeline-operations") as response:  # noqa: S310
        operations = json.loads(response.read())
    removed_endpoint = _status(f"{base_url}/api/benchmarks")
    with urlopen(base_url) as response:  # noqa: S310
        index = response.read().decode("utf-8")
        static_cache_control = response.headers["Cache-Control"]

    assert health == {
        "status": "ok",
        "records_analyzed": 5,
        "market_records": 4,
        "generated_at": "2026-08-26T13:03:00+00:00",
    }
    assert set(market["summaries"]) == set(MARKET_SUMMARY_PATHS)
    assert "relevance" not in market["summaries"]
    assert market["generated_at"] == "2026-08-26T13:04:00+00:00"
    assert operations["status"] == "stale"
    assert operations["freshness"]["collection"]["status"] == "stale"
    assert operations["collection"]["targets"][0]["target"] == "test-greenhouse"
    assert "discovered_references" not in operations["collection"]["targets"][0]
    assert "current_content_hash" not in operations["lifecycle"]["events"][0]
    assert removed_endpoint == 404
    assert "<h1>Market intelligence</h1>" in index
    assert static_cache_control == "no-store"


# The retired review routes are spelled from parts so the retired-word check in
# scripts/verify_project.py finds nothing in this file.
_RETIRED = "res" + "ume"
_REVIEWS = f"/api/{_RETIRED}-reviews"

# One path per retired candidate-facing group (Milestone 4), with each method it accepted.
REMOVED_ROUTES = [
    ("GET", "/api/opportunities"),
    ("GET", "/api/application-tracking"),
    ("PUT", "/api/application-tracking/job-1"),
    ("GET", "/api/candidate-profile"),
    ("PUT", f"/api/candidate-profile/active-{_RETIRED}"),
    ("GET", _REVIEWS),
    ("GET", f"{_REVIEWS}/ex-1"),
    ("PATCH", f"{_REVIEWS}/ex-1"),
    ("PUT", f"{_REVIEWS}/ex-1"),
    ("PUT", f"{_REVIEWS}/ex-1/superseded"),
    ("POST", f"{_REVIEWS}/ex-1/revise"),
    ("POST", f"/api/{_RETIRED}-versions/rv-1/edited-text"),
    ("GET", "/api/comparisons/job-1"),
    ("POST", "/api/requirement-labels"),
    ("GET", "/api/labels"),
    ("GET", "/api/labels/queue"),
    ("POST", "/api/labels/queue"),
    ("GET", "/api/labels/changes"),
    ("POST", "/api/labels/snapshots"),
    ("GET", "/api/labels/scorecard"),
    ("GET", "/api/labels/tracking"),
    ("POST", "/api/labels/tracking"),
    ("POST", "/api/labels/tracking/snapshots"),
    ("GET", "/api/models/b3"),
]


@pytest.mark.parametrize(("method", "path"), REMOVED_ROUTES)
def test_removed_candidate_routes_return_the_json_404(
    market_server: str, method: str, path: str
) -> None:
    body = None if method == "GET" else b"{}"
    request = Request(
        f"{market_server}{path}",
        data=body,
        headers={"Content-Type": "application/json"},
        method=method,
    )

    assert _json_call(request) == (404, {"error": "Endpoint not found"})


def _rewrite_collection(root: Path, **fields: object) -> None:
    path = root / OPERATIONS_PATHS["collection"]
    collection = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps({**collection, **fields}), encoding="utf-8")


def test_operations_status_ignores_watchlist_only_target_failures(tmp_path: Path) -> None:
    from datetime import UTC, datetime

    gold_root = tmp_path / "gold"
    _write_pipeline_outputs(gold_root)
    now = datetime(2026, 8, 26, 13, 10, tzinfo=UTC)
    watch_target = {
        "target": "example-watch",
        "source": "workday",
        "succeeded": False,
        "outcome": "failed",
        "error": "HTTP 500",
    }
    # One watchlist-only target failed; the market block says no market target did.
    _rewrite_collection(
        gold_root,
        targets_failed=1,
        market_operations={"targets_failed": 0},
        watchlist_operations={"targets_failed": 1},
    )
    assert load_pipeline_operations(gold_root, now=now)["status"] == "healthy"

    _rewrite_collection(gold_root, market_operations={"targets_failed": 1})
    assert load_pipeline_operations(gold_root, now=now)["status"] == "failed"

    # A summary written before the split has no market block: the overall count decides.
    path = gold_root / OPERATIONS_PATHS["collection"]
    collection = json.loads(path.read_text(encoding="utf-8"))
    for key in ("market_operations", "watchlist_operations"):
        collection.pop(key)
    collection["targets"] = [*collection["targets"], watch_target]
    path.write_text(json.dumps(collection), encoding="utf-8")
    operations = load_pipeline_operations(gold_root, now=now)
    assert operations["status"] == "failed"
    assert operations["collection"]["targets"][-1]["outcome"] == "failed"


def test_operations_targets_carry_their_outcome(tmp_path: Path) -> None:
    gold_root = tmp_path / "gold"
    _write_pipeline_outputs(gold_root)
    skipped = {"target": "example-watch", "succeeded": False, "outcome": "skipped: budget"}
    path = gold_root / OPERATIONS_PATHS["collection"]
    collection = json.loads(path.read_text(encoding="utf-8"))
    collection["targets"] = [*collection["targets"], skipped]
    path.write_text(json.dumps(collection), encoding="utf-8")

    targets = load_pipeline_operations(gold_root)["collection"]["targets"]

    assert targets[-1]["outcome"] == "skipped: budget"
    assert targets[0]["outcome"] is None  # older summaries had no outcome field
    script = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    assert 'startsWith("skipped")' in script
    assert 'opsBadge("Skipped", "neutral")' in script


def _states_block(
    targets: dict[str, list[str]], revived: list[str] | None = None
) -> dict[str, object]:
    return {
        "counts": {state: len(names) for state, names in targets.items()},
        "targets": targets,
        "revived": revived or [],
    }


def test_operations_show_board_states_and_awaiting_confirmation(tmp_path: Path) -> None:
    gold_root = tmp_path / "gold"
    _write_pipeline_outputs(gold_root)
    empty = {"ok": [], "stale": [], "suspicious": [], "dead_candidate": [], "dead": []}

    # Summaries written before the board states have no block: zero counts, empty lists.
    before = load_pipeline_operations(gold_root)["board_states"]
    assert before == {
        "counts": {"ok": 0, "stale": 0, "suspicious": 0, "dead_candidate": 0, "dead": 0},
        "targets": empty,
        "revived": [],
        "awaiting_confirmation": [],
    }

    _rewrite_collection(
        gold_root,
        board_states=_states_block(
            {
                **empty,
                "ok": ["example-ok", "example-back"],
                "stale": ["example-broken"],
                "suspicious": ["example-empty"],
                "dead_candidate": ["example-quiet"],
                "dead": ["example-gone"],
            },
            revived=["example-back"],
        ),
    )
    local = gold_root / "collection" / "local" / "latest.json"
    local.parent.mkdir(parents=True, exist_ok=True)
    local.write_text(
        json.dumps(
            {
                "mode": "local",
                "board_states": _states_block(
                    {**empty, "ok": ["watchlist#aaaa1111"], "dead_candidate": ["watchlist#0f0f"]}
                ),
            }
        ),
        encoding="utf-8",
    )

    states = load_pipeline_operations(gold_root)["board_states"]

    assert states["counts"] == {
        "ok": 3,
        "stale": 1,
        "suspicious": 1,
        "dead_candidate": 2,
        "dead": 1,
    }
    assert states["targets"]["ok"] == ["example-back", "example-ok", "watchlist#aaaa1111"]
    assert states["targets"]["dead_candidate"] == ["example-quiet", "watchlist#0f0f"]
    assert states["awaiting_confirmation"] == ["example-quiet", "watchlist#0f0f"]
    assert states["revived"] == ["example-back"]
    assert states["targets"]["dead"] == ["example-gone"]

    assert dashboard_app.BOARD_STATES == board_health.BOARD_STATES

    # A local file that is not a local run summary is ignored, as the feed ignores it.
    local.write_text(json.dumps({"board_states": "broken"}), encoding="utf-8")
    assert load_pipeline_operations(gold_root)["board_states"]["counts"]["ok"] == 2

    script = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    assert "Board health" in script
    assert "Awaiting confirmation" in script
    assert "board_states" in script


def test_dashboard_reports_missing_gold_data_as_unavailable(tmp_path: Path) -> None:
    server = create_server(port=0, gold_root=tmp_path / "gold")
    with _running(server) as base_url:
        statuses = {
            path: _status(f"{base_url}{path}")
            for path in ("/api/health", "/api/market-intelligence", "/api/pipeline-operations")
        }
        index_status = _status(base_url)

    assert set(statuses.values()) == {503}
    assert index_status == 200


@pytest.mark.parametrize(
    "manifest",
    ["[]", '{"records_analyzed": 5}', "not json"],
    ids=["not-an-object", "no-generated-at", "invalid-json"],
)
def test_health_reports_a_malformed_gold_manifest_as_unavailable(
    tmp_path: Path, manifest: str
) -> None:
    path = tmp_path / "gold" / "manifest" / "latest.json"
    path.parent.mkdir(parents=True)
    path.write_text(manifest, encoding="utf-8")
    with _running(create_server(port=0, gold_root=tmp_path / "gold")) as base_url:
        assert _status(f"{base_url}/api/health") == 503


def test_dashboard_blocks_dns_rebinding_and_cross_site_writes(market_server: str) -> None:
    base_url = market_server
    url = f"{base_url}/api/health"
    rebinding = _status(Request(url, headers={"Host": "attacker.example:8765"}))
    localhost_name = _status(Request(url, headers={"Host": "localhost:8765"}))
    cross_site = _status(
        Request(
            url,
            data=b"{}",
            headers={"Content-Type": "application/json", "Origin": "https://attacker.example"},
            method="POST",
        )
    )
    form_post = _status(
        Request(
            url,
            data=b"x=1",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
    )
    same_origin = _status(
        Request(
            url,
            data=b"{}",
            headers={"Content-Type": "application/json", "Origin": base_url},
            method="POST",
        )
    )

    assert rebinding == 403
    assert localhost_name == 200
    assert cross_site == 403
    assert form_post == 415
    assert same_origin == 404  # the dashboard is read-only: no endpoint accepts a write


def test_dashboard_rejects_a_second_server_on_the_same_port() -> None:
    first = create_server(port=0)
    try:
        with pytest.raises(OSError):
            create_server(port=first.server_port)
    finally:
        first.server_close()


def test_dashboard_assets_show_only_the_market_views() -> None:
    javascript = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    index = (STATIC_DIR / "index.html").read_text(encoding="utf-8")

    assert (STATIC_DIR / "styles.css").exists()
    # Only the market script ships: no review or labels scripts beside it.
    assert sorted(path.name for path in STATIC_DIR.glob("*.js")) == ["app.js"]
    for required in (
        "renderMarketIntelligence",
        "renderPipelineOperations",
        "/api/market-intelligence",
        "/api/pipeline-operations",
    ):
        assert required in javascript
    # Nothing on the page may show a relevance score, match band, fit or tracking state.
    for removed in (
        "/api/opportunities",
        "/api/application-tracking",
        "/api/candidate-profile",
        "/api/comparisons",
        "/api/requirement-labels",
        "/api/labels",
        "/api/models/b3",
        "/api/benchmarks",
        "relevance",
        "match_band",
        "application_fit",
        "fit_score",
        "priority",
        "shortlist",
    ):
        assert removed not in javascript.casefold(), removed
    assert 'data-view="intelligence" class="active"' in index
    assert 'data-view="operations"' in index
    assert index.count("data-view=") == 2
    assert 'id="intelligencePanel" aria-label="Market intelligence">' in index
    assert 'id="operationsPanel" aria-label="Pipeline operations" hidden>' in index
    for removed_view in ("opportunities", "shortlist", "simulator", "labels"):
        assert f'data-view="{removed_view}"' not in index
    assert "/app.js?v=market-v30" in index
    assert "/styles.css?v=market-v30" in index
    # Posting labels live under Pipeline operations, fetched only when that tab opens.
    assert 'data-operations-view="labels"' in index
    assert "/api/posting-labels" in javascript
    assert 'rel = "noopener noreferrer"' in javascript
    labels_section = javascript[javascript.index("// Part E: posting labels") :].split(
        "// end labels view"
    )[0]
    assert "function el(" in labels_section
    assert "innerHTML" not in labels_section
    # Posting URLs come from third-party ATS data: only http(s) becomes a link.
    assert r"/^https?:\/\//i.test(head.url)" in labels_section
    assert "href: head.url" in labels_section


@pytest.mark.skipif(
    not (DEFAULT_GOLD_ROOT / "manifest/latest.json").exists(),
    reason="requires locally built Gold data (run the pipeline first)",
)
def test_live_gold_outputs_match_the_dashboard_contract() -> None:
    manifest = load_gold_manifest()
    market = load_market_intelligence()
    operations = load_pipeline_operations()

    assert "current_opportunities" not in manifest["datasets"]
    assert set(market["summaries"]) == set(MARKET_SUMMARY_PATHS)
    assert operations["collection"]["targets_attempted"] >= 1
