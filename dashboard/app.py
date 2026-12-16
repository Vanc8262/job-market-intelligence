"""Local server for the Job Market Intelligence dashboard.

The dashboard shows the market side only: Market intelligence (Gold summaries), Pipeline
operations (collection, quality, lifecycle and Gold evidence) and a health check.
"""

from __future__ import annotations

import argparse
import json
import socket as socket_module
from collections.abc import Callable
from datetime import UTC, datetime
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from socket import socket
from socketserver import BaseServer
from typing import Any, ClassVar, cast
from urllib.parse import urlsplit

from dashboard.posting_labels import LabelRequestError, PostingLabelService
from utils.config import Config

PROJECT_ROOT = Path(__file__).resolve().parents[1]
STATIC_DIR = Path(__file__).resolve().parent / "static"
DEFAULT_GOLD_ROOT = PROJECT_ROOT / "data" / "gold"
MARKET_SUMMARY_PATHS = {
    "skills": Path("skills/summary.json"),
    "titles": Path("titles/summary.json"),
    "employers": Path("employers/summary.json"),
    "locations": Path("locations/summary.json"),
    "salaries": Path("salaries/summary.json"),
    "lifecycle": Path("lifecycle/summary.json"),
    "data_quality": Path("data_quality/latest.json"),
}
OPERATIONS_PATHS = {
    "collection": Path("collection/latest.json"),
    "quality": Path("data_quality/latest.json"),
    "lifecycle": Path("lifecycle/latest.json"),
    "lifecycle_summary": Path("lifecycle/summary.json"),
    "manifest": Path("manifest/latest.json"),
}
LOCAL_COLLECTION_PATH = Path("collection/local/latest.json")
# The states of pipeline.board_health.BOARD_STATES, in its order; the dashboard reads JSON
# only, so it does not import the pipeline package.
BOARD_STATES = ("ok", "stale", "suspicious", "dead_candidate", "dead")
OPERATIONS_FRESHNESS_HOURS = 36
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
LABELS_PATH = "/api/posting-labels"
LABELS_WITHDRAW_PATH = "/api/posting-labels/withdraw"
MAX_BODY_BYTES = 16 * 1024


class DashboardHTTPServer(ThreadingHTTPServer):
    """Bind one dashboard process exclusively to its configured address."""

    allow_reuse_address = False

    def server_bind(self) -> None:
        """Prevent concurrent Windows processes from sharing the dashboard port."""
        if hasattr(socket_module, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(
                socket_module.SOL_SOCKET,
                socket_module.SO_EXCLUSIVEADDRUSE,
                1,
            )
        super().server_bind()


def _hostname(value: str | None) -> str | None:
    """Return the lowercase hostname from a Host header or Origin URL."""
    if not value:
        return None
    candidate = value.strip()
    if "://" not in candidate:
        candidate = f"//{candidate}"
    try:
        hostname = urlsplit(candidate).hostname
    except ValueError:
        return None
    return hostname.casefold() if hostname else None


def load_gold_manifest(gold_root: Path = DEFAULT_GOLD_ROOT) -> dict[str, Any]:
    """Load and minimally validate the latest Gold build manifest (for health)."""
    path = gold_root / "manifest" / "latest.json"
    if not path.exists():
        raise FileNotFoundError(
            f"Gold manifest not found: {path}. Run scripts/build_gold.py first."
        )

    payload = json.loads(path.read_text(encoding="utf-8"))

    if not isinstance(payload, dict) or not isinstance(payload.get("generated_at"), str):
        raise ValueError("Gold manifest must be an object with a generated_at time")

    return cast(dict[str, Any], payload)


def load_market_intelligence(gold_root: Path = DEFAULT_GOLD_ROOT) -> dict[str, Any]:
    """Load the reporting summaries as one stable dashboard payload."""
    summaries: dict[str, Any] = {}
    for name, relative_path in MARKET_SUMMARY_PATHS.items():
        path = gold_root / relative_path
        if not path.exists():
            raise FileNotFoundError(
                f"Market summary not found: {path}. Run scripts/build_gold.py first."
            )
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError(f"Market summary must be a JSON object: {path}")
        summaries[name] = payload

    generated_values = [
        summary.get("generated_at")
        for summary in summaries.values()
        if isinstance(summary.get("generated_at"), str)
    ]
    return {
        "generated_at": max(generated_values, default=None),
        "summaries": summaries,
    }


def _load_json_object(path: Path) -> dict[str, Any]:
    """Load one required JSON object used by the reporting API."""
    if not path.exists():
        raise FileNotFoundError(f"Pipeline output not found: {path}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"Pipeline output must be a JSON object: {path}")
    return cast(dict[str, Any], payload)


def _stage_freshness(timestamp: object, now: datetime) -> dict[str, object]:
    """Classify one persisted stage timestamp against the operations threshold."""
    if not isinstance(timestamp, str):
        return {
            "status": "missing",
            "age_hours": None,
            "threshold_hours": OPERATIONS_FRESHNESS_HOURS,
        }
    try:
        observed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        if observed.tzinfo is None:
            observed = observed.replace(tzinfo=UTC)
    except ValueError:
        return {
            "status": "invalid",
            "age_hours": None,
            "threshold_hours": OPERATIONS_FRESHNESS_HOURS,
        }
    age_hours = max(0.0, (now - observed.astimezone(UTC)).total_seconds() / 3600)
    return {
        "status": "stale" if age_hours > OPERATIONS_FRESHNESS_HOURS else "fresh",
        "age_hours": round(age_hours, 1),
        "threshold_hours": OPERATIONS_FRESHNESS_HOURS,
    }


def _local_collection(gold_root: Path) -> dict[str, Any] | None:
    """Return the laptop run's ``collection/local/latest.json``, or None when unusable.

    A missing, unreadable or non-local file reads as no local run, as in the feed build.
    """
    path = gold_root / LOCAL_COLLECTION_PATH
    try:
        payload = _load_json_object(path)
    except (OSError, ValueError):
        return None
    return payload if payload.get("mode") == "local" else None


def merge_board_states(*summaries: dict[str, Any] | None) -> dict[str, Any]:
    """Merge the ``board_states`` blocks of the GitHub and laptop run summaries.

    Counts are summed and name lists merged and sorted; a summary without the block adds
    nothing. ``awaiting_confirmation`` lists the dead candidates a person should confirm (or
    not) with ``dead_since``.
    """
    counts = dict.fromkeys(BOARD_STATES, 0)
    names: dict[str, set[str]] = {state: set() for state in BOARD_STATES}
    revived: set[str] = set()
    for summary in summaries:
        block = summary.get("board_states") if summary is not None else None
        if not isinstance(block, dict):
            continue
        block_counts = block.get("counts")
        block_targets = block.get("targets")
        for state in BOARD_STATES:
            if isinstance(block_counts, dict):
                counts[state] += int(block_counts.get(state) or 0)
            if isinstance(block_targets, dict):
                names[state].update(str(name) for name in block_targets.get(state) or [])
        revived.update(str(name) for name in block.get("revived") or [])
    return {
        "counts": counts,
        "targets": {state: sorted(names[state]) for state in BOARD_STATES},
        "revived": sorted(revived),
        "awaiting_confirmation": sorted(names["dead_candidate"]),
    }


def load_pipeline_operations(
    gold_root: Path = DEFAULT_GOLD_ROOT,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Build a compact monitoring payload from the latest pipeline outputs."""
    source = {
        name: _load_json_object(gold_root / relative_path)
        for name, relative_path in OPERATIONS_PATHS.items()
    }
    collection = source["collection"]
    quality = source["quality"]
    lifecycle = source["lifecycle"]
    lifecycle_summary = source["lifecycle_summary"]
    manifest = source["manifest"]
    checked_at = now or datetime.now(UTC)

    target_fields = (
        "target",
        "source",
        "succeeded",
        "outcome",
        "references_discovered",
        "references_selected",
        "postings_extracted",
        "raw_records_saved",
        "posting_failures",
        "error",
    )
    event_fields = (
        "event_type",
        "detected_at",
        "target_name",
        "source_name",
        "employer",
        "title",
        "previous_status",
        "current_status",
    )
    targets = [
        {field: target.get(field) for field in target_fields}
        for target in collection.get("targets", [])
        if isinstance(target, dict)
    ]
    events = [
        {field: event.get(field) for field in event_fields}
        for event in lifecycle.get("events", [])
        if isinstance(event, dict)
    ]

    collection_fields = (
        "run_id",
        "profile_name",
        "query_names",
        "per_target_limit",
        "started_at",
        "finished_at",
        "targets_attempted",
        "targets_succeeded",
        "targets_failed",
        "search_attempts",
        "search_failures",
        "references_discovered",
        "references_selected",
        "postings_extracted",
        "unique_postings",
        "raw_records_saved",
        "posting_failures",
        "extraction_failure_rate",
    )
    collection_payload = {field: collection.get(field) for field in collection_fields}
    collection_payload["targets"] = targets

    quality_failed = not bool(quality.get("passed"))
    # Watchlist-only target failures do not fail the run (they stay out of the market
    # failure rate and the gate), so the status follows the market block when it exists;
    # older summaries without it fall back to the all-target count.
    market_operations = collection.get("market_operations")
    failed_counts = market_operations if isinstance(market_operations, dict) else collection
    collection_failed = bool(failed_counts.get("targets_failed"))
    lifecycle_failed = bool(lifecycle.get("failures"))
    gold_failed = bool(manifest.get("failures"))
    freshness = {
        "collection": _stage_freshness(collection.get("finished_at"), checked_at),
        "quality": _stage_freshness(quality.get("generated_at"), checked_at),
        "lifecycle": _stage_freshness(lifecycle.get("observed_at"), checked_at),
        "gold": _stage_freshness(manifest.get("generated_at"), checked_at),
    }
    stale = any(item["status"] != "fresh" for item in freshness.values())
    failed = quality_failed or collection_failed or lifecycle_failed or gold_failed
    status = "failed" if failed else "stale" if stale else "healthy"
    generated_values = [
        value
        for value in (
            collection.get("finished_at"),
            quality.get("generated_at"),
            lifecycle.get("observed_at"),
            manifest.get("generated_at"),
        )
        if isinstance(value, str)
    ]
    return {
        "status": status,
        "freshness": freshness,
        "generated_at": max(generated_values, default=None),
        "collection": collection_payload,
        "quality": quality,
        "lifecycle": {
            "run_id": lifecycle.get("run_id"),
            "collection_run_id": lifecycle.get("collection_run_id"),
            "observed_at": lifecycle.get("observed_at"),
            "already_applied": lifecycle.get("already_applied"),
            "tracked_postings": lifecycle.get("tracked_postings"),
            "current_counts": lifecycle.get("current_counts", {}),
            "event_counts": lifecycle.get("event_counts", {}),
            "events": events,
            "failures": lifecycle.get("failures", []),
            "employer_activity": lifecycle_summary.get("employer_activity", []),
        },
        "gold": manifest,
        "board_states": merge_board_states(collection, _local_collection(gold_root)),
    }


class DashboardRequestHandler(SimpleHTTPRequestHandler):
    """Serve dashboard assets and live reporting endpoints."""

    gold_root = DEFAULT_GOLD_ROOT
    static_dir = STATIC_DIR
    allowed_hosts: ClassVar[frozenset[str]] = LOOPBACK_HOSTS
    label_service: ClassVar[PostingLabelService | None] = None

    def __init__(
        self,
        request: socket | tuple[bytes, socket],
        client_address: tuple[str, int],
        server: BaseServer,
    ) -> None:
        """Serve static files from the dashboard asset directory."""
        super().__init__(
            request,
            client_address,
            server,
            directory=str(self.static_dir),
        )

    def _reject_foreign_request(self, *, mutating: bool) -> bool:
        """Block DNS-rebinding and cross-site requests; return True when rejected.

        The Host header must name an allowed local host so a hostile domain that
        re-resolves to 127.0.0.1 cannot read dashboard data. State-changing requests
        must also come from an allowed Origin (when the browser sends one) and carry a
        JSON body, which a cross-site HTML form cannot produce.
        """
        if _hostname(self.headers.get("Host")) not in self.allowed_hosts:
            self._send_json({"error": "Host not allowed"}, status=HTTPStatus.FORBIDDEN)
            return True
        if not mutating:
            return False
        origin = self.headers.get("Origin")
        if origin is not None and _hostname(origin) not in self.allowed_hosts:
            self._send_json({"error": "Origin not allowed"}, status=HTTPStatus.FORBIDDEN)
            return True
        content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip()
        if content_type.casefold() != "application/json":
            self._send_json(
                {"error": "Content-Type must be application/json"},
                status=HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
            )
            return True
        return False

    def do_GET(self) -> None:  # noqa: N802
        """Route API requests and delegate asset requests to the static server."""
        if self._reject_foreign_request(mutating=False):
            return
        path = urlsplit(self.path).path
        if path == "/api/market-intelligence":
            try:
                self._send_json(load_market_intelligence(self.gold_root))
            except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.SERVICE_UNAVAILABLE)
            return
        if path == "/api/pipeline-operations":
            try:
                self._send_json(load_pipeline_operations(self.gold_root))
            except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.SERVICE_UNAVAILABLE)
            return
        if path == "/api/health":
            try:
                manifest = load_gold_manifest(self.gold_root)
                self._send_json(
                    {
                        "status": "ok",
                        "records_analyzed": manifest.get("records_analyzed", 0),
                        "market_records": manifest.get("market_records", 0),
                        "generated_at": manifest["generated_at"],
                    }
                )
            except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
                self._send_json(
                    {"status": "error", "error": str(exc)},
                    status=HTTPStatus.SERVICE_UNAVAILABLE,
                )
            return
        if path == LABELS_PATH:
            self._label_call(lambda service, _body: service.payload(), read_body=False)
            return
        if path.startswith("/api/"):
            self._send_json({"error": "Endpoint not found"}, status=HTTPStatus.NOT_FOUND)
            return
        if path == "/":
            self.path = "/index.html"
        super().do_GET()

    def _no_write_endpoints(self) -> None:
        """Answer any write with the JSON 404: the dashboard is read-only."""
        if self._reject_foreign_request(mutating=True):
            return
        self._send_json({"error": "Endpoint not found"}, status=HTTPStatus.NOT_FOUND)

    def _read_json_body(self) -> dict[str, object] | None:
        """Return the JSON object body, or None after answering 400 or 413."""
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            length = -1
        if length < 0:
            self._send_json({"error": "Content-Length is required"}, status=HTTPStatus.BAD_REQUEST)
            return None
        if length > MAX_BODY_BYTES:
            self._send_json(
                {"error": "Request body too large"}, status=HTTPStatus.REQUEST_ENTITY_TOO_LARGE
            )
            return None
        try:
            body = json.loads(self.rfile.read(length))
        except (ValueError, UnicodeDecodeError):
            self._send_json({"error": "Body must be valid JSON"}, status=HTTPStatus.BAD_REQUEST)
            return None
        if not isinstance(body, dict):
            self._send_json({"error": "Body must be a JSON object"}, status=HTTPStatus.BAD_REQUEST)
            return None
        return cast(dict[str, object], body)

    def _label_call(
        self,
        action: Callable[[PostingLabelService, dict[str, object]], dict[str, object]],
        *,
        read_body: bool,
    ) -> None:
        """Run one label service call and answer with its payload or its refusal."""
        body: dict[str, object] = {}
        if read_body:
            parsed = self._read_json_body()
            if parsed is None:
                return
            body = parsed
        try:
            service = self.label_service
            if service is None:
                self._send_json({"error": "Labels unavailable"}, status=HTTPStatus.NOT_FOUND)
                return
            self._send_json(action(service, body))
        except LabelRequestError as exc:
            self._send_json({"error": exc.message}, status=exc.status)
        except (OSError, ValueError) as exc:
            self._send_json({"error": str(exc)}, status=HTTPStatus.SERVICE_UNAVAILABLE)

    def do_POST(self) -> None:  # noqa: N802
        """Accept the two posting label writes; every other write answers the JSON 404."""
        path = urlsplit(self.path).path
        if path not in {LABELS_PATH, LABELS_WITHDRAW_PATH}:
            self._no_write_endpoints()
            return
        if self._reject_foreign_request(mutating=True):
            return
        if path == LABELS_PATH:
            self._label_call(lambda service, body: service.label(body), read_body=True)
        else:
            self._label_call(lambda service, body: service.withdraw(body), read_body=True)

    def do_PUT(self) -> None:  # noqa: N802
        """Reject writes; no dashboard endpoint accepts one."""
        self._no_write_endpoints()

    def do_PATCH(self) -> None:  # noqa: N802
        """Reject writes; no dashboard endpoint accepts one."""
        self._no_write_endpoints()

    def _send_json(
        self,
        payload: object,
        *,
        status: HTTPStatus = HTTPStatus.OK,
    ) -> None:
        """Write one UTF-8 JSON response."""
        body = json.dumps(payload, separators=(",", ":"), default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def end_headers(self) -> None:
        """Prevent stale assets, MIME sniffing, and framing by other sites."""
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        super().end_headers()

    def log_message(self, format: str, *args: object) -> None:
        """Keep routine local asset requests out of application logs."""
        return


def create_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    *,
    static_dir: Path = STATIC_DIR,
    gold_root: Path = DEFAULT_GOLD_ROOT,
    label_service: PostingLabelService | None = None,
) -> DashboardHTTPServer:
    """Create a configured threaded dashboard server."""
    allowed_hosts = LOOPBACK_HOSTS | {host.strip("[]").casefold()}
    service = label_service or PostingLabelService(Config())
    handler = type(
        "ConfiguredDashboardRequestHandler",
        (DashboardRequestHandler,),
        {
            "gold_root": gold_root,
            "static_dir": static_dir,
            "allowed_hosts": frozenset(allowed_hosts),
            "label_service": service,
        },
    )
    return DashboardHTTPServer((host, port), handler)


def build_parser() -> argparse.ArgumentParser:
    """Build command-line arguments for the local dashboard server."""
    parser = argparse.ArgumentParser(description="Serve the JMIP market dashboard")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--gold-root",
        type=Path,
        help="Gold folder (default: settings, or JMIP_PIPELINE_DATA_DIR/gold when set)",
    )
    return parser


def configured_gold_root() -> Path:
    """Return the Gold folder from settings, honoring JMIP_PIPELINE_DATA_DIR."""
    return Path(Config().settings.paths.gold_dir)


def main(argv: list[str] | None = None) -> int:
    """Run the dashboard until interrupted."""
    args = build_parser().parse_args(argv)
    gold_root = args.gold_root or configured_gold_root()
    try:
        server = create_server(args.host, args.port, gold_root=gold_root)
    except OSError as exc:
        print(
            f"Unable to start JMIP dashboard on http://{args.host}:{args.port}: {exc}. "
            "Stop the existing dashboard or choose another --port."
        )
        return 1
    print(f"JMIP dashboard available at http://{args.host}:{server.server_port}")
    print(f"Reading Gold data from {gold_root}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
