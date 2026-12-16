"""Versioned posting feed for job-search-agent (`gold/feed/`, design section 9).

The feed is public posting data only, one line per active posting, keyed by
``posting_key`` = ``<source>:<target>:<external_id>`` so a title or location edit keeps the
line's identity. Files are written deterministically and only when their bytes change, so an
unchanged run leaves every posting file, ``schema.json`` and ``CHANGELOG.md`` alone and only
``manifest.json`` (with its ``generated_at``) changes.

Layout under ``<gold root>/<output_dir>``:

* ``postings/<target>.jsonl`` - the target's lines sorted by ``posting_key``;
* ``schema.json`` - JSON Schema (draft 2020-12) of a line, with ``feed_version``, copied
  byte for byte from ``config/feed/schema-<feed_version>.json``;
* ``manifest.json`` - ``feed_version``, ``generated_at``, ``collection_run_id``,
  ``row_count``, ``schema_hash``, ``quality_gate`` and
  ``targets: [{name, last_successful_run, last_run_outcome, board_state}]``;
* ``CHANGELOG.md`` - copied byte for byte from ``config/feed/CHANGELOG.md``.

Per-run values (``last_seen_at``, lifecycle status) and private routing facts (``target``
alone, ``watchlist``, ``superseded_by``) never go on a line. A confirmed dead board
(``dead_since``, not revived) has no posting file; its manifest entry stays with
``board_state`` ``dead`` (docs/design/2026-12-15-dead-board-rule.md, decision 5).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from functools import cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from models.job_posting import (
    EmploymentType,
    ExperienceLevel,
    JobPosting,
    PayPeriod,
    PostingStatus,
    WorkplaceType,
)
from pipeline.board_health import configured_board_states
from processors.normalizer import JobPostingNormalizer
from processors.requirement_vocabulary import RequirementsVocabulary
from processors.requirements import RequirementKind, extract_requirements
from storage import GoldStorage
from utils.config import Config, FeedConfig, watchlist_label
from utils.logger import log_event

JSON_SCHEMA_DIALECT = "https://json-schema.org/draft/2020-12/schema"
FEED_CONFIG_DIR = Path(__file__).resolve().parents[1] / "config" / "feed"
CHANGELOG_SOURCE = FEED_CONFIG_DIR / "CHANGELOG.md"
# Target names become file names; extractor configs already restrict them to this pattern.
_SAFE_TARGET = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


class FeedRequirementLine(BaseModel):
    """One requirement line of a posting (``processors/requirements.py``)."""

    model_config = ConfigDict(extra="forbid")

    text: str
    kind: RequirementKind
    required: bool


class FeedLine(BaseModel):
    """One active posting in the feed: the public fields of design section 9, no more."""

    model_config = ConfigDict(extra="forbid")

    posting_key: str
    job_id: str
    source: str
    external_id: str
    url: str | None
    company: str
    title: str
    location: str | None
    country: str | None
    country_source: Literal["stated", "matched", "default"] | None
    region: str | None
    city: str | None
    workplace_type: WorkplaceType
    description: str | None
    employment_type: EmploymentType
    experience_level: ExperienceLevel
    seniority: str | None
    family: str | None
    salary_min: float | None
    salary_max: float | None
    salary_currency: str | None
    salary_period: PayPeriod | None
    salary_min_posted: float | None
    salary_max_posted: float | None
    salary_period_posted: PayPeriod | None
    posted_at: date | None
    expires_at: date | None
    first_seen_at: datetime
    skills: list[str]
    requirement_lines: list[FeedRequirementLine]
    collection_mode: Literal["census", "queried"]
    cohort: str


@dataclass
class FeedResult:
    """What one feed build wrote.

    File counts cover posting files, schema and changelog; ``manifest.json`` is rewritten on
    every build and not counted.
    """

    manifest: dict[str, object]
    files_written: int = 0
    files_unchanged: int = 0
    files_removed: int = 0
    unkeyed_postings: int = 0
    collapsed_duplicates: int = 0
    failures: list[str] = field(default_factory=list)

    def summary(self) -> dict[str, object]:
        """Return a JSON summary that names no target (CI logs are public)."""
        targets = self.manifest.get("targets")
        return {
            "feed_version": self.manifest.get("feed_version"),
            "generated_at": self.manifest.get("generated_at"),
            "collection_run_id": self.manifest.get("collection_run_id"),
            "row_count": self.manifest.get("row_count"),
            "schema_hash": self.manifest.get("schema_hash"),
            "targets": len(targets) if isinstance(targets, list) else 0,
            "files_written": self.files_written,
            "files_unchanged": self.files_unchanged,
            "files_removed": self.files_removed,
            "unkeyed_postings": self.unkeyed_postings,
            "collapsed_duplicates": self.collapsed_duplicates,
            "failures": list(self.failures),
        }


@cache
def _default_matchers() -> tuple[Callable[[str], list[str]], RequirementsVocabulary]:
    """Return the shared skill matcher and posting-side requirement vocabulary, built once."""
    config = Config()
    return JobPostingNormalizer(config).skills_in_text, RequirementsVocabulary(config.requirements)


def feed_line(
    posting: JobPosting,
    requirement_limit: int,
    *,
    skills_in_text: Callable[[str], list[str]] | None = None,
    vocabulary: RequirementsVocabulary | None = None,
) -> FeedLine | None:
    """Return the posting's feed line, or None when it has no ``posting_key`` (R-7).

    A key needs the routed target and the source's external id. The matcher and vocabulary
    default to the configured ones (the same the Silver normalizer uses).
    """
    metadata = posting.metadata
    target = metadata.target
    external_id = posting.source.external_id
    if not target or not external_id:
        return None
    if skills_in_text is None or vocabulary is None:
        default_skills, default_vocabulary = _default_matchers()
        skills_in_text = skills_in_text or default_skills
        vocabulary = vocabulary or default_vocabulary
    requirements = extract_requirements(
        posting, skills_in_text, limit=requirement_limit, vocabulary=vocabulary
    )
    salary = posting.salary
    stated = salary.min_amount is not None or salary.max_amount is not None
    location = posting.location
    return FeedLine(
        posting_key=f"{posting.source.name}:{target}:{external_id}",
        job_id=metadata.job_id,
        source=posting.source.name,
        external_id=external_id,
        url=str(posting.source.url) if posting.source.url is not None else None,
        company=posting.company.name,
        title=posting.position.title,
        location=location.raw,
        country=location.country,
        country_source=location.country_source if location.country is not None else None,
        region=location.region,
        city=location.city,
        workplace_type=location.workplace_type,
        description=posting.description.clean_text,
        employment_type=posting.employment_type,
        experience_level=posting.experience.level,
        seniority=posting.position.seniority,
        family=posting.position.family,
        # Silver defaults currency and period even with no salary; the feed does not pass
        # those defaults on. Silver's amounts are annualized, so the period is yearly.
        salary_min=salary.min_amount if stated else None,
        salary_max=salary.max_amount if stated else None,
        salary_currency=salary.currency if stated else None,
        salary_period=PayPeriod.YEARLY if stated else None,
        salary_min_posted=salary.posted_min_amount if stated else None,
        salary_max_posted=salary.posted_max_amount if stated else None,
        salary_period_posted=salary.posted_pay_period if stated else None,
        posted_at=metadata.posted_at,
        expires_at=metadata.expires_at,
        first_seen_at=metadata.first_seen_at,
        skills=list(posting.skills.explicit),
        requirement_lines=[
            FeedRequirementLine.model_validate(
                {"text": item.text, "kind": item.kind, "required": item.required}
            )
            for item in requirements
        ],
        collection_mode=metadata.collection_mode,
        cohort=metadata.cohort,
    )


def committed_schema_path(feed_version: str) -> Path:
    """Return the committed schema the build publishes for ``feed_version``."""
    return FEED_CONFIG_DIR / f"schema-{feed_version}.json"


def schema_bytes(feed_version: str) -> bytes:
    """Return the schema generated from ``FeedLine``: UTF-8, sorted keys, 2-space indent, LF.

    The build never publishes this output directly; it copies the committed
    ``config/feed/schema-<feed_version>.json``, and a test keeps the two equal, so a pydantic
    upgrade on the CI runner can never change the published bytes or ``schema_hash``.
    """
    schema: dict[str, object] = dict(FeedLine.model_json_schema())
    schema["$schema"] = JSON_SCHEMA_DIALECT
    schema["feed_version"] = feed_version
    return _json_bytes(schema)


def schema_hash(data: bytes) -> str:
    """Return ``"sha256:"`` plus the lowercase hex SHA-256 of the schema file's bytes."""
    return "sha256:" + hashlib.sha256(data).hexdigest()


def line_bytes(line: FeedLine) -> bytes:
    """Return one JSONL line: compact, sorted keys, UTF-8, ending in a newline."""
    text = json.dumps(
        line.model_dump(mode="json"), sort_keys=True, ensure_ascii=False, separators=(",", ":")
    )
    return (text + "\n").encode("utf-8")


def build_feed(
    postings: Iterable[JobPosting],
    collection_summary: Mapping[str, object],
    settings: FeedConfig,
    out: Path,
    *,
    generated_at: datetime,
    changelog_source: Path = CHANGELOG_SOURCE,
    schema_source: Path | None = None,
    quality: Mapping[str, object] | None = None,
    local_summary: Mapping[str, object] | None = None,
    dead_targets: AbstractSet[str] = frozenset(),
    board_states: Mapping[str, str] | None = None,
) -> FeedResult:
    """Write the feed for the active postings into ``out`` and return what changed.

    ``quality`` is the data-quality summary of the same run (``passed`` and
    ``failed_metrics``); it becomes the manifest's ``quality_gate``. ``local_summary`` is the
    laptop run's ``collection/local/latest``: its targets take their outcome and last
    successful run from it, over the GitHub summary. Postings of ``dead_targets`` (confirmed
    dead boards) give no line, so their published files are removed. ``board_states`` maps
    target names to their board state, written on every manifest target (null when absent).
    """
    result = FeedResult(manifest={})
    groups: dict[str, list[tuple[JobPosting, FeedLine]]] = defaultdict(list)
    watchlisted: set[str] = set()
    # Targets with a posting that failed to become a line keep their published file as it
    # is: rewriting it without the posting (or deleting it) would read as closures.
    failed_targets: set[str] = set()
    seen_postings = 0
    for posting in postings:
        seen_postings += 1
        if posting.metadata.status != PostingStatus.ACTIVE:
            continue
        if posting.metadata.target in dead_targets:
            # Skipped before it becomes a line, so it can never put its target among the
            # failed ones (which keep their file): a dead board's file is always removed.
            continue
        try:
            line = feed_line(posting, settings.requirement_lines_limit)
        except Exception as exc:  # one bad record never stops the feed
            # The type only: a validation message can quote posting values, and the summary
            # goes to the public CI log.
            result.failures.append(f"posting {posting.metadata.job_id}: {type(exc).__name__}")
            if posting.metadata.target:
                failed_targets.add(posting.metadata.target)
            continue
        if line is None:
            result.unkeyed_postings += 1
            continue
        target = str(posting.metadata.target)
        if not _SAFE_TARGET.match(target):
            result.failures.append(f"posting {posting.metadata.job_id}: unsafe target name")
            continue
        if posting.metadata.watchlist:
            watchlisted.add(target)
        groups[line.posting_key].append((posting, line))

    by_target: dict[str, list[FeedLine]] = defaultdict(list)
    for members in groups.values():
        result.collapsed_duplicates += len(members) - 1
        winner, line = max(members, key=lambda item: (item[0].updated_at, item[0].metadata.job_id))
        earliest = min(posting.metadata.first_seen_at for posting, _ in members)
        if earliest != line.first_seen_at:
            line = line.model_copy(update={"first_seen_at": earliest})
        by_target[str(winner.metadata.target)].append(line)

    postings_dir = out / "postings"
    postings_dir.mkdir(parents=True, exist_ok=True)
    row_count = 0
    for target, target_lines in sorted(by_target.items()):
        if target in failed_targets:
            continue
        target_lines.sort(key=lambda line: line.posting_key)
        row_count += len(target_lines)
        data = b"".join(line_bytes(line) for line in target_lines)
        label = watchlist_label(target) if target in watchlisted else target
        _write_counted(postings_dir / f"{target}.jsonl", data, result, f"postings/{label}")
    published = sorted(postings_dir.glob("*.jsonl"))
    kept: set[str] = set()
    if seen_postings == 0 and published:
        # A missing or empty Silver directory is a broken run, not every posting closing.
        result.failures.append(f"no Silver postings: kept {len(published)} published posting files")
        kept = {path.stem for path in published}
    for path in published:
        if path.stem in failed_targets or path.stem in kept:
            kept.add(path.stem)
            row_count += _line_count(path, result)
            continue
        if path.stem in by_target:
            continue
        try:
            path.unlink()
            result.files_removed += 1
        except OSError as exc:
            result.failures.append(f"remove stale posting file: {exc.strerror}")

    schema_path = schema_source or committed_schema_path(settings.feed_version)
    schema: bytes | None
    try:
        schema = schema_path.read_bytes()
    except OSError as exc:
        schema = None
        result.failures.append(f"read schema source: {exc.strerror}")
    else:
        _write_counted(out / "schema.json", schema, result, "schema.json")
    try:
        changelog = changelog_source.read_bytes()
    except OSError as exc:
        result.failures.append(f"read CHANGELOG.md source: {exc.strerror}")
    else:
        _write_counted(out / "CHANGELOG.md", changelog, result, "CHANGELOG.md")

    manifest_path = out / "manifest.json"
    result.manifest = {
        "feed_version": settings.feed_version,
        # The same UTC "Z" form pydantic gives every line timestamp.
        "generated_at": generated_at.astimezone(UTC).isoformat().replace("+00:00", "Z"),
        "collection_run_id": _optional_string(collection_summary.get("run_id")),
        "row_count": row_count,
        "schema_hash": schema_hash(schema) if schema is not None else None,
        "targets": _manifest_targets(
            collection_summary,
            _previous_runs(manifest_path, result),
            set(by_target) | kept,
            local_summary,
            board_states,
        ),
        "quality_gate": _quality_gate(quality),
    }
    try:
        _write_bytes(manifest_path, _json_bytes(result.manifest))
    except OSError as exc:
        result.failures.append(f"write manifest.json: {exc.strerror}")
    return result


def build_configured_feed(
    config: Config,
    *,
    generated_at: datetime | None = None,
    quality: Mapping[str, object] | None = None,
) -> FeedResult:
    """Build the feed from Silver and ``collection/latest`` under the configured Gold root.

    Board states come from the configured targets and their board health files, as of the
    ``generated_at`` date; the ``dead`` ones are the dead targets.
    """
    paths = config.settings.paths
    postings, failures = load_silver_postings(Path(paths.silver_dir))
    gold = GoldStorage(paths.gold_dir)
    collection: Mapping[str, object] = {}
    if gold.exists("collection/latest"):
        payload = gold.load("collection/latest")
        if isinstance(payload, dict):
            collection = payload
        else:
            failures.append("collection/latest is not a JSON object")
    local_summary: Mapping[str, object] | None = None
    if gold.exists("collection/local/latest"):
        try:
            local_payload = gold.load("collection/local/latest")
        except (OSError, ValueError):
            local_payload = None
        # A malformed or non-local file reads like a missing one, but says so in the log.
        if isinstance(local_payload, dict) and local_payload.get("mode") == "local":
            local_summary = local_payload
        else:
            log_event(
                "WARNING",
                "Ignoring {key}: it is unreadable, not a JSON object, or not a local summary",
                component="feed",
                event="local_summary_ignored",
                key="collection/local/latest",
            )
    settings = config.feed
    built_at = generated_at or datetime.now(UTC)
    board_states = configured_board_states(config, gold, built_at.astimezone(UTC).date())
    result = build_feed(
        postings,
        collection,
        settings,
        gold.root / settings.output_dir,
        generated_at=built_at,
        quality=quality,
        local_summary=local_summary,
        dead_targets={name for name, state in board_states.items() if state == "dead"},
        board_states=board_states,
    )
    result.failures[:0] = failures
    return result


def load_silver_postings(silver_dir: Path) -> tuple[list[JobPosting], list[str]]:
    """Read every Silver posting; an unreadable file is a named failure, not a crash."""
    postings: list[JobPosting] = []
    failures: list[str] = []
    if not silver_dir.exists():
        return postings, failures
    for path in sorted(silver_dir.rglob("*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            postings.append(JobPosting.model_validate(payload))
        except Exception as exc:
            failures.append(f"silver {path.stem}: {type(exc).__name__}")
    return postings, failures


def _manifest_targets(
    summary: Mapping[str, object],
    previous: dict[str, object],
    with_lines: set[str],
    local_summary: Mapping[str, object] | None = None,
    board_states: Mapping[str, str] | None = None,
) -> list[dict[str, object]]:
    """Return each target's last run facts and board state, sorted by name.

    A target counts as succeeded only when it succeeded and no budget stop cut it short; then
    ``last_successful_run`` is this run's ``finished_at``, otherwise the previous manifest's
    value (or null). ``last_run_outcome`` is null for a target outside this run (removed from
    config, or a ``--target`` subset run), which keeps its previous value. The local summary
    is applied after the main one with its own ``finished_at``, so a target it lists takes its
    outcome and last successful run from the laptop run. ``board_state`` is the target's state
    in ``board_states``, or null for a target with none (such as one removed from config).
    """
    states = board_states or {}
    runs = dict(previous)
    for name in with_lines:
        runs.setdefault(name, None)
    outcomes: dict[str, str] = {}
    for one in (summary, local_summary):
        if one is not None:
            _apply_summary(one, runs, outcomes)
    return [
        {
            "name": name,
            "last_successful_run": runs[name],
            "last_run_outcome": outcomes.get(name),
            "board_state": states.get(name),
        }
        for name in sorted(runs)
    ]


def _apply_summary(
    summary: Mapping[str, object], runs: dict[str, object], outcomes: dict[str, str]
) -> None:
    """Fold one collection summary's target items into ``runs`` and ``outcomes``."""
    finished_at = _optional_string(summary.get("finished_at"))
    targets = summary.get("targets")
    for item in targets if isinstance(targets, list) else []:
        if not isinstance(item, Mapping) or not isinstance(item.get("target"), str):
            continue
        name = str(item["target"])
        outcome = _run_outcome(item)
        outcomes[name] = outcome
        if outcome == "succeeded" and finished_at is not None:
            runs[name] = finished_at
        else:
            runs.setdefault(name, None)


def _run_outcome(item: Mapping[str, object]) -> str:
    """Classify one collection target item as succeeded, partial, failed or skipped."""
    if item.get("succeeded") is True:
        return "partial" if item.get("budget_stop") else "succeeded"
    outcome = item.get("outcome")
    if isinstance(outcome, str) and outcome.startswith("skipped"):
        return "skipped"
    return "failed"


def _quality_gate(quality: Mapping[str, object] | None) -> dict[str, object] | None:
    """Return the manifest's ``quality_gate`` from a data-quality summary, or None."""
    if quality is None or not isinstance(quality.get("passed"), bool):
        return None
    failed = quality.get("failed_metrics")
    checks = (
        sorted(failed)
        if isinstance(failed, list) and all(isinstance(name, str) for name in failed)
        else []
    )
    return {"passed": quality["passed"], "failed_checks": checks}


def _previous_runs(path: Path, result: FeedResult) -> dict[str, object]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        targets = payload["targets"]
        return {
            str(item["name"]): _optional_string(item.get("last_successful_run")) for item in targets
        }
    except (OSError, ValueError, KeyError, TypeError) as exc:
        result.failures.append(f"previous manifest.json unreadable: {type(exc).__name__}")
        return {}


def _line_count(path: Path, result: FeedResult) -> int:
    """Return how many lines a kept posting file holds (0, with a failure, if unreadable)."""
    try:
        return path.read_bytes().count(b"\n")
    except OSError as exc:
        result.failures.append(f"read kept posting file: {exc.strerror}")
        return 0


def _optional_string(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _json_bytes(payload: object) -> bytes:
    text = json.dumps(payload, sort_keys=True, indent=2, ensure_ascii=False)
    return (text + "\n").encode("utf-8")


def _write_counted(path: Path, data: bytes, result: FeedResult, name: str) -> None:
    try:
        if path.exists() and path.read_bytes() == data:
            result.files_unchanged += 1
            return
        _write_bytes(path, data)
        result.files_written += 1
    except OSError as exc:
        result.failures.append(f"write {name}: {exc.strerror}")


def _write_bytes(path: Path, data: bytes) -> None:
    """Write through a temporary file so a reader never sees half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(data)
    os.replace(temporary, path)
