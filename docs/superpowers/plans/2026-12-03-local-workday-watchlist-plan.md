# Local Workday watchlist collection: plan

Date: 2026-12-03. Requested by Van after runs #46 and #47 collected 0 postings from the 3
Workday watchlist boards turned on in stage 1. Van chose a laptop scheduled task.

Spec: `docs/design/2026-12-03-local-workday-watchlist.md` (binding), within
`docs/design/2026-11-28-market-refocus-design.md` (Part B watchlist, Part D feed) and
`docs/testing-and-verification.md`.

## Global constraints

- A target is **local** when `ExtractorRegistry.is_watchlist_only(name)` is true **and** its
  source is in `config/collection.yaml` `local_collection.sources` (initially `[workday]`).
  Public boards (including a public board that is also watchlisted) are never local. Market
  targets' behavior must not change at all.
- New YAML goes in `config/collection.yaml` under `local_collection:` with a Pydantic model in
  `utils/config.py` (`extra="forbid"`). Bump `config/collection.yaml` `version` by 1.
- The local run writes **only** Bronze, extractor checkpoints and `gold/collection/local/...`
  (`collection/local/latest`, `collection/local/runs/<run_id>`, `collection/local/board_health`).
  It never writes `collection/latest`, `collection/runs/*`, `collection/board_health`, Silver,
  lifecycle, Gold summaries or the feed.
- Lifecycle applies a given local summary at most once, tracked by a new
  `LifecycleState.last_local_collection_run_id: str | None = None` (old state files read).
- Feed contract stays 1.1: no new manifest fields.
- Watchlist employers and watchlist queries are never named in code, tests, fixtures, docs or
  logs; use `registry.log_name()` (`watchlist#<hash>`). Summary lists of local targets use log
  names.
- Tests use synthetic targets, fake extractors/clocks and `tmp_path` storage only; no network,
  no real sleeps, no real resume.
- Python 3.12, line length 100, Ruff + strict mypy. Before each commit run
  `.venv/bin/python -m ruff format .` then `.venv/bin/python scripts/verify_project.py`, which
  must print `All checks passed.` Commit author
  `Vanc8262 <86838787+Vanc8262@users.noreply.github.com>`; end messages with
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Do not push.

## Task 1: config and the GitHub run skips local targets

Files: `config/collection.yaml`, `utils/config.py`, `extractors/registry.py` (or wherever
`is_watchlist_only` lives), `pipeline/candidate_collection.py`, tests in
`tests/test_census_collection.py` and the config tests file.

- Add `local_collection: {sources: [workday]}` with a comment pointing to the design doc;
  model `LocalCollectionConfig(sources: list[str])`, validated against known source names if
  the config layer already has them; default empty list when the key is absent.
- Add `ExtractorRegistry.is_local(name) -> bool` per the definition above (takes the sources
  list from config).
- `CandidateCollectionRunner.run(..., local: bool = False)`: when `local` is False, local
  targets are removed from the selected targets before ordering (also when named in
  `target_names`: they are silently left out and reported, not an error). The result gains
  `local_targets: list[str]` (log names, sorted) and the summary carries `local_targets`.
  They produce no outcome, no board-health record, and are not attempted, failed or
  budget-skipped.
- Tests: a run with one market Workday target, one watchlist-only Workday target and one
  watchlist-only Greenhouse target collects the market and the Greenhouse targets, lists only
  the Workday watchlist one under `local_targets` (as `watchlist#...`), and the fake extractor
  for it is never called; config rejects an unknown key under `local_collection`; with
  `sources: []` nothing is local.

## Task 2: `--local` collection mode

Files: `pipeline/candidate_collection.py`, `pipeline/board_health.py`,
`scripts/collect_candidates.py`, tests.

- `run(local=True)` selects only local targets (enabled ones). `target_names` may narrow it;
  naming a non-local target raises `ValueError`. With no local targets it returns an empty
  result and still writes the local summary.
- No watchlist run budget and no per-target time budget in local mode; the throttled-request
  streak (`throttled_request_limit`) still stops a target. Reuse the existing budget object
  with the clock limits disabled rather than duplicating the stop logic.
- Board health in local mode uses key `collection/local/board_health` (`BoardHealth` gains a
  key parameter defaulting to today's key).
- Summaries are written to `collection/local/runs/<run_id>` (without references, as today) and
  `collection/local/latest`; the summary has `"mode": "local"` (normal runs `"mode": "market"`).
- `scripts/collect_candidates.py --local`: passes `local=True` and implies
  `--skip-downstream`; prints the summary JSON; exit code 1 only if a local target failed.
- Tests: local mode collects only the local target; a non-local `--target` errors; a run whose
  clock passes 95 minutes and 10 minutes per target is not cut in local mode, but 4 throttled
  requests in a row still stop it; after a local run, list every file under the tmp Gold root
  and assert they are all under `collection/local/`; `collection/latest` is untouched (write
  one before and compare bytes after); the CLI parser accepts `--local` and
  `main(["--local"])` never calls the downstream runners (patch them).

## Task 3: the GitHub run applies a pending local summary once

Files: `pipeline/lifecycle.py`, `scripts/collect_candidates.py` (or a small helper in
`pipeline/` it calls), tests in `tests/test_lifecycle.py` and `tests/test_census_collection.py`.

- `LifecycleState.last_local_collection_run_id: str | None = None`.
- `PostingLifecycleRunner.run(collection_summary=..., local=False)`: with `local=True` the
  idempotence check and the recorded id use `last_local_collection_run_id` instead of
  `last_collection_run_id`, and the report is saved under `lifecycle/runs/<run_id>` as usual
  but does not overwrite `lifecycle/latest` / `lifecycle/summary` (those stay the GitHub run's).
- In the normal (non-`--local`) CLI flow, after collection: load `collection/local/latest` if
  it exists; if its `run_id` != state's `last_local_collection_run_id`, add its target names to
  the processing `target_names`, and after the normal lifecycle run, run lifecycle again with
  the local summary and `local=True`. Report it in the output JSON as `local_lifecycle`
  (or `null` when none was pending).
- Tests: a pending local summary gets processed and applied, then a second normal run with
  the same local summary changes no lifecycle entry (no extra `consecutive_missing_runs`); a
  local summary with a target that missed a posting ages it exactly once across two runs;
  old state JSON without the new field loads.

## Task 4: feed manifest uses the local summary for local targets

Files: `analytics/feed.py`, `tests/test_feed.py`.

- `build_configured_feed` also loads `collection/local/latest` when present and passes it to
  `build_feed`; `_manifest_targets` applies the local summary's targets with the local
  summary's `finished_at` after the main summary's, so for a target in the local summary its
  `last_run_outcome` and `last_successful_run` come from there. A target in neither keeps
  today's behavior.
- Tests: a local target's outcome and last successful run come from the local summary; a
  failed local run keeps the previous `last_successful_run`; with no local file the manifest
  is unchanged (existing tests still pass); `schema.json`/feed version unchanged.

## Task 5: laptop script and docs

Files: `scripts/collect_local.ps1` (new), `README.md`, `docs/testing-and-verification.md`,
`CLAUDE.md` (code map row for the new script and mode), the design doc status line.

- The script follows design section 7 exactly: dedicated clone at
  `$env:LOCALAPPDATA\jmip\jmip-data-collector` (parameter `-DataDir` to override; clone URL
  parameter `-Remote` defaulting to `https://github.com/Vanc8262/jmip-data.git`), fetch + hard
  reset to `origin/main`, run `.venv\Scripts\python.exe scripts\collect_candidates.py --local`
  from the project root with `JMIP_PIPELINE_DATA_DIR` set to the clone, allowed-paths check
  (`bronze/`, `checkpoints/`, `gold/collection/local/`) using `git status --porcelain`, commit
  and push with 3 rebase-retry attempts, transcript to `logs\collect_local_<date>.log`,
  non-zero exit on any failure. `Set-StrictMode -Version Latest`, `$ErrorActionPreference =
  'Stop'`, check `$LASTEXITCODE` after each native command. It must never `reset --hard` a
  folder that is not that dedicated clone (refuse if `-DataDir` resolves to the project's
  sibling `..\jmip-data`).
- A pytest that checks the script text for the allowed paths, the refusal of `..\jmip-data`,
  and `--local` (CI has no PowerShell; if `pwsh` is on PATH also run
  `pwsh -NoProfile -Command "[ScriptBlock]::Create((Get-Content -Raw <path>)) | Out-Null"` as a
  syntax check, else skip that part).
- README: "Local Workday watchlist collection" section: why (GitHub runners are throttled),
  one-time manual run, the `Register-ScheduledTask` command (daily 1:00 PM local time,
  `-StartWhenAvailable`, `-RunOnlyIfNetworkAvailable`, `-ExecutionTimeLimit` 2 hours), how to
  check `gold/collection/local/latest.json`, the up-to-a-day lag.
- Testing doc: new rows for local targets skipped by the GitHub run, local mode writes only
  allowed paths, once-only lifecycle application, feed manifest merge, the script check.
