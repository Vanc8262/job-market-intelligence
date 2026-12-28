"""Build the whole of snapshot.json from Gold (design sections 3 and 4).

A section whose builder fails is ``null`` with a sentence in ``issues``, so one bad input
never takes the site down. A snapshot over ``max_snapshot_bytes`` is not published at all.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from pydantic import ValidationError

from dashboard.snapshot import sections
from dashboard.snapshot.models import BuildInfo, Pipeline, Snapshot
from utils.config import Config

# The sections the Home page reads; losing one turns the status light red.
HOME_SECTIONS: tuple[str, ...] = ("overview", "skills", "roles", "locations_pay", "project")


def serialize(snapshot: Snapshot) -> str:
    """Return the text of snapshot.json: compact JSON and a final newline."""
    return snapshot.model_dump_json() + "\n"


def describe_error(exc: Exception, gold_root: Path) -> str:
    """Say what failed without any data value or folder of the building machine.

    The text is published (the page and a public workflow log), so a message passes only
    from a SnapshotInputError or a FileNotFoundError, which name inputs and paths. Any
    other message may quote the value it rejected, so only the type is reported.
    """
    name = type(exc).__name__
    if isinstance(exc, ValidationError):
        # Only the model's field: deeper parts of a location can be keys read from a file.
        fields = sorted({str(e["loc"][0]) for e in exc.errors() if e["loc"]})
        return f"ValidationError: {exc.title} is invalid at {', '.join(fields) or 'the root'}"
    if not isinstance(exc, sections.SnapshotInputError | FileNotFoundError):
        return f"{name} (details withheld)"
    message = str(exc.args[0]) if isinstance(exc, KeyError) else str(exc)
    return f"{name}: {_without_local_folders(message, gold_root)}"


def _without_local_folders(message: str, gold_root: Path) -> str:
    """Write the Gold folder as ``gold``, the working folder as ``.`` and home as ``~``."""
    folders: list[tuple[str, str]] = []
    if gold_root != Path():
        folders += [(str(gold_root.resolve()), "gold"), (str(gold_root), "gold")]
    folders += [(str(Path.cwd()), "."), (str(Path.home()), "~")]
    for folder, label in folders:
        if folder != Path(folder).anchor:
            message = message.replace(folder, label)
    return message


def _section[Section](
    name: str,
    build: Callable[[Path, Config, datetime], Section],
    gold_root: Path,
    config: Config,
    now: datetime,
    issues: list[str],
) -> Section | None:
    try:
        return build(gold_root, config, now)
    except Exception as exc:  # any failure costs one section, never the whole snapshot
        issues.append(f"Section {name} could not be built: {describe_error(exc, gold_root)}")
        return None


def _mark_missing_home_sections(pipeline: Pipeline, missing: list[str]) -> Pipeline:
    """Turn the status red and say which Home sections are missing."""
    word = "section" if len(missing) == 1 else "sections"
    reason = f"Home {word} could not be built: {', '.join(missing)}."
    return pipeline.model_copy(update={"status": "red", "reasons": [reason, *pipeline.reasons]})


def build_snapshot(
    gold_root: Path, config: Config, now: datetime, built_by: BuildInfo | None
) -> Snapshot:
    """Build the snapshot; raises SnapshotInputError when it is larger than the configured limit."""
    issues: list[str] = []
    args = (gold_root, config, now, issues)
    overview = _section("overview", sections.build_overview, *args)
    skills = _section("skills", sections.build_skills, *args)
    roles = _section("roles", sections.build_roles, *args)
    employers = _section("employers", sections.build_employers, *args)
    locations_pay = _section("locations_pay", sections.build_locations_pay, *args)
    pipeline = _section("pipeline", sections.build_pipeline, *args)
    project = _section("project", sections.build_project, *args)

    # Both checks reread inputs that the section they describe has just read.
    if pipeline is not None:
        dropped = sections.pipeline_dropped_names(gold_root, config)
        if dropped:
            issues.append(
                f"{dropped} board name(s) were left out because they are not configured "
                "market targets."
            )
    if locations_pay is not None and sections.employer_pay_withheld(gold_root):
        issues.append("Pay by employer is not shown: Gold mixes currencies per employer.")

    built = dict(zip(HOME_SECTIONS, (overview, skills, roles, locations_pay, project), strict=True))
    missing = [name for name, section in built.items() if section is None]
    if missing and pipeline is not None:
        pipeline = _mark_missing_home_sections(pipeline, missing)

    snapshot = Snapshot(
        schema_version="1",
        built_at=now,
        built_by=built_by,
        gold_generated_at=sections.gold_generated_at(gold_root),
        stale_after_hours=config.dashboard.stale_after_hours,
        issues=issues,
        limits=config.dashboard.limits,
        overview=overview,
        skills=skills,
        roles=roles,
        employers=employers,
        locations_pay=locations_pay,
        pipeline=pipeline,
        project=project,
    )
    size = len(serialize(snapshot).encode("utf-8"))
    limit = config.dashboard.max_snapshot_bytes
    if size > limit:
        raise sections.SnapshotInputError(
            f"snapshot.json is {size} bytes, over max_snapshot_bytes {limit}"
        )
    return snapshot
