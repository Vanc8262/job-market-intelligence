# Dead-board rule — implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:subagent-driven-development. One
> PR for the whole plan, four tasks, a task review after each.

**Goal:** replace the permanent 404 auto-disable with the confirmed dead-board rule: per-target
states (ok, stale, suspicious, dead candidate, dead), a person confirms each dead board in YAML,
dead boards leave market statistics and the feed, are probed weekly and revive automatically.

**Spec:** `docs/design/2026-12-15-dead-board-rule.md` (confirmed by Van 2026-12-16; it is the
authority). Parent rule: `docs/design/2026-11-28-market-refocus-design.md` section 9,
"Removed and dead boards". Acceptance: `docs/testing-and-verification.md` rows "A board dies",
"A dead board's postings stay current", "Feed", "Feed contract", and known gap 6.

## Global Constraints

- Python 3.12+, line length 100, Ruff + strict mypy. Before every commit run
  `.venv/bin/python -m ruff format .` then `.venv/bin/python scripts/verify_project.py`; it must
  print `All checks passed.` (Linux container: the venv is `.venv/bin/python`).
- Commit author: `Vanc8262 <86838787+Vanc8262@users.noreply.github.com>` (use
  `git -c user.name=Vanc8262 -c user.email=86838787+Vanc8262@users.noreply.github.com commit`).
  Descriptive subject + body explaining why. End each commit message with:
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` and
  `Claude-Session: https://claude.ai/code/session_01QwnMDfwHYp9kksbG7Q2kVR`.
  Commit on the current branch `claude/project-thread-icnpyw`; never push.
- Privacy: watchlist target names never appear in this repo, tests (use invented names),
  logs, run summaries or CLI output; logs and summaries name them via
  `registry.log_name(name)` / `watchlist_label(name)` (`watchlist#<hash>`). Tests use synthetic
  data only (invented employers such as `example-lever`).
- Config over code: thresholds live in `config/collection.yaml` under `board_status:`,
  validated by a Pydantic model in `utils/config.py` with `extra="forbid"`. Bump
  `collection.yaml` `version` (behavior changes).
- Exact threshold values: `stale_after_runs: 3`, `dead_after_days: 14`,
  `dead_after_404_runs: 3`, `suspicious_zero_days: 7`, `probe_every_days: 7`.
- State names (exact strings): `ok`, `stale`, `suspicious`, `dead_candidate`, `dead`.
- Feed is a contract (`config/feed/CHANGELOG.md`): the new manifest field makes feed `1.2`
  (MINOR); `config/feed/schema-1.0.json` and `schema-1.1.json` stay byte-identical.
- Dates in board health are ISO `YYYY-MM-DD` strings of the run date (`started_at.date()`).
- Market targets are never cut by the watchlist budget; this plan does not change that.
- Do not change the lifecycle (`pipeline/lifecycle*.py`), Silver records, or the quality
  gate's metrics.

## Definitions (from the spec, made exact)

- An *attempt* is a target run whose outcome is not `skipped: …` (i.e. the board was asked).
  `budget_skipped` outcomes record nothing (as today).
- An attempt is a *success* when `outcome.succeeded` (a budget-stopped success counts when
  a search answered before the cut; a budget stop before any search answered is not an
  attempt and records nothing — amended after the final review, 2026-12-16).
  *Empty* = success with `references_discovered == 0`. *Not found* = `board_status ==
  "not_found"`.
- Per entry counters on each attempt: success with references → `consecutive_failed_or_empty
  = 0`, `consecutive_404s = 0`, `last_success_on = last_nonempty_on = run_date`; empty success
  → `consecutive_failed_or_empty += 1`, `consecutive_404s = 0`, `last_success_on = run_date`;
  failure → `consecutive_failed_or_empty += 1`; plus `consecutive_404s += 1` if not found,
  else `consecutive_404s = 0`. Every attempt sets `last_attempt_on = run_date`, `last_status`,
  and `first_attempt_on` if unset.
- `evaluate(entry, settings, run_date, dead_since) -> BoardState`, first match wins:
  1. `dead` if `dead_since` is set and the board is not *revived* (revived = `last_nonempty_on`
     is set and `last_nonempty_on > dead_since`).
  2. `dead_candidate` if `consecutive_404s >= dead_after_404_runs`, or
     `(run_date - (last_success_on or first_attempt_on)).days >= dead_after_days`.
  3. `suspicious` if `last_status == "ok"`, the last attempt was empty
     (`last_nonempty_on != last_success_on`), and
     `(run_date - (last_nonempty_on or first_attempt_on)).days >= suspicious_zero_days`.
  4. `stale` if `consecutive_failed_or_empty >= stale_after_runs`.
  5. `ok` otherwise (also for an entry with no attempt yet).
- *Probe-only* board: state `dead`, or `consecutive_404s >= dead_after_404_runs`. A
  probe-only board is attempted only when `last_attempt_on` is None or
  `(run_date - last_attempt_on).days >= probe_every_days`; otherwise it is
  `skipped: disabled` (outcome string kept for compatibility) and listed in the run
  summary's `disabled_targets`.

---

## Task 1: Board state machine, thresholds and the `dead_since` field

Files: `pipeline/board_health.py`, `pipeline/candidate_collection.py`, `utils/config.py`,
`config/collection.yaml`, `tests/test_board_health.py`, `tests/test_config.py` (or the file
that already tests `CollectionConfig`/targets), any test using `disable_after_404s`.

1. `utils/config.py`: add `BoardStatusConfig` (`extra="forbid"`, five int fields, each
   `Field(default=<value>, ge=1)` with the exact values above). `CollectionConfig` gains
   `board_status: BoardStatusConfig = Field(default_factory=BoardStatusConfig)` and loses
   `disable_after_404s`. `config/collection.yaml`: replace `disable_after_404s: 3` with a
   commented `board_status:` block holding all five values; bump `version`.
2. `ExtractorTargetBase` gains `dead_since: date | None = None` and
   `dead_reason: str | None = Field(default=None, min_length=1, max_length=200)`; a validator
   rejects a `dead_since` after `date.today()` and a `dead_reason` without `dead_since`.
   (Watchlist targets share the model, so `config/watchlist.yaml` accepts the same fields.)
3. `pipeline/board_health.py`:
   - `BoardHealthEntry` fields: `added_on`, `first_attempt_on`, `last_attempt_on`,
     `last_success_on`, `last_nonempty_on` (all `str | None`), `consecutive_failed_or_empty:
     int = 0`, `consecutive_404s: int = 0`, `last_status: BoardStatus | None`. Drop
     `disabled_since` (an old file's `disabled_since` key is ignored on load; unknown keys are
     ignored, missing keys default, so existing `board_health.json` files load unchanged).
   - `BoardState = Literal["ok", "stale", "suspicious", "dead_candidate", "dead"]` and
     `BOARD_STATES: tuple[BoardState, ...]` in that order.
   - Pure `evaluate(entry, settings: BoardStatusConfig, run_date: date, dead_since: date | None)
     -> BoardState` and `is_revived(entry, dead_since) -> bool`, per Definitions.
   - `BoardHealth(storage, *, settings: BoardStatusConfig, key=...)`;
     `record(target, status, added_on, run_date, *, references_found: int) -> BoardHealthEntry`
     per Definitions; `state(target, run_date, dead_since) -> BoardState`; keep the
     `added_on`-change reset. Until Task 2, `is_disabled(target, added_on)` returns
     `consecutive_404s >= dead_after_404_runs` (same behavior as today's auto-disable).
   - `states_block(target_names, run_date, dead_since_of, log_name) -> dict` returning
     `{"counts": {state: n for every state in BOARD_STATES}, "targets": {state: [sorted log
     names] for every state}}` for the given targets.
4. `pipeline/candidate_collection.py`: build `BoardHealth` from
   `self.profile.board_status`; pass `references_found=outcome.references_discovered` to
   `record`; the run summary gains `board_states` (the `states_block` of every target in this
   run, `dead_since` read from `self.registry.target(name).dead_since`, names via
   `self.registry.log_name`). The existing 404 warning log keeps firing when a board reaches the
   404 threshold. `scripts/collect_candidates.py` `_LOCAL_NAME_LISTS` handling: make sure the
   local summary's `board_states` names are already log names (no new leak).
5. Tests (synthetic), in `tests/test_board_health.py`, names fixed:
   `test_three_failed_runs_make_a_board_stale`, `test_three_empty_runs_make_a_board_stale`,
   `test_a_skipped_run_neither_extends_nor_resets_a_streak`,
   `test_seven_days_of_empty_answers_make_a_board_suspicious_not_dead`,
   `test_fourteen_days_without_success_make_a_dead_candidate`,
   `test_three_404_runs_make_a_dead_candidate`, `test_success_with_postings_returns_to_ok`,
   `test_dead_since_makes_a_board_dead_until_it_revives`,
   `test_readded_board_starts_fresh`, `test_old_board_health_file_loads_and_migrates`
   (a payload in today's format with `disabled_since` loads; one `record` fills the new
   fields), `test_run_summary_lists_board_states` (counts for all five states; a watchlist
   target appears only as `watchlist#…`). Config tests:
   `test_board_status_thresholds_are_validated` (0 rejected, unknown key rejected),
   `test_dead_since_in_the_future_is_rejected`, `test_dead_reason_needs_dead_since`.
   Update existing tests that used `disable_after_404s` to the new settings.

## Task 2: Weekly probe and automatic revival

Files: `pipeline/board_health.py`, `pipeline/candidate_collection.py`,
`tests/test_board_health.py`, `tests/test_census_collection.py` if ordering tests live there.

1. `BoardHealth.probe_only(target, added_on, dead_since) -> bool` and
   `probe_due(target, run_date) -> bool` per Definitions; `is_disabled` is removed (callers use
   `probe_only and not probe_due`).
2. Collection loop: a probe-only target that is not due → `_disabled_outcome` (log text:
   waiting for its weekly probe; names via `log_name`). A due probe-only target is attempted
   as a probe: census targets with their normal collection; queried targets with only the
   first query of the run's selected queries (for a watchlist-only queried target, the first
   query it would run), and `full_scope=False` for that probe. Ordering: probe-only market
   targets run after all other market targets and before any watchlist target; watchlist
   probe-only targets keep their place in the watchlist groups (the budget still applies).
3. Revival: after recording, if a target was probe-only or `dead`/`dead_candidate` before the
   attempt and is `ok` after, log `candidate_target_revived` (WARNING, `log_name`). The run
   summary's `board_states` gains `"revived": [sorted log names]` for targets in this run with
   `dead_since` set and `is_revived(...)` true, plus targets revived this run; and a
   `probed_targets` list (log names) at the summary's top level beside `disabled_targets`.
4. Tests, names fixed: `test_unconfirmed_dead_candidate_is_still_collected_in_full` (14-day
   candidate, not 404), `test_confirmed_dead_board_is_probed_only_on_probe_days` (day 0 probe,
   days 1–6 `skipped: disabled`, day 7 probe), `test_404_candidate_is_probed_weekly`,
   `test_probe_with_postings_revives_the_board`, `test_queried_probe_runs_one_query_only`,
   `test_probe_only_market_targets_run_after_other_market_targets`,
   `test_watchlist_probe_is_named_only_by_hash`. Replace the old
   `test_board_disabled_after_three_404s` with a test of the new behavior (three 404 runs,
   skipped until the probe day, an `added_on` bump re-enables at once).

## Task 3: Gold exclusion and feed 1.2

Files: `pipeline/board_health.py` (readers), `analytics/gold_summaries.py`,
`analytics/feed.py`, `config/feed.yaml`, `config/feed/schema-1.2.json` (new),
`config/feed/CHANGELOG.md`, `scripts/collect_candidates.py` / `scripts/build_feed.py` /
`scripts/build_gold.py` only if wiring needs it, `tests/test_gold_summaries.py`,
`tests/test_feed.py`.

1. Readers in `pipeline/board_health.py`: `configured_board_states(config, gold_storage,
   as_of: date) -> dict[str, BoardState]` over every configured target (public and watchlist,
   via the extractor registry), reading `collection/local/board_health` for local targets and
   `collection/board_health` for the rest (missing file = no entries = `ok`, or `dead` when
   `dead_since` is set and nothing revived it); and `dead_targets(config, gold_storage) ->
   set[str]` = targets whose state is `dead` (revival depends only on dates, not on `as_of`).
2. Gold: `SilverToGoldRunner.run` drops records whose `metadata.target` is in
   `dead_targets(...)` from the market records (after the watchlist exclusion) and counts them
   as `excluded_dead_board` in the manifest context and in `SilverToGoldResult` (default 0).
   Silver is not touched.
3. Feed: `build_feed(..., dead_targets: AbstractSet[str] = frozenset(), board_states:
   Mapping[str, str] | None = None)`. Postings of a dead target produce no line (its
   published file is then deleted by the existing stale-file path, even if the target is also
   in `failed_targets`); the `seen_postings == 0` guard is unchanged. Every manifest target
   entry gains `board_state` (the state from `board_states`, or null when the target has none,
   e.g. removed from config). `build_configured_feed` computes both from config and Gold
   (`as_of` = `generated_at` date).
4. `config/feed.yaml`: `feed_version: "1.2"`, bump `version`. `config/feed/schema-1.2.json`:
   the FeedLine schema exactly as the existing test expects for 1.2 (only `feed_version`
   differs from 1.1 if lines are unchanged). CHANGELOG: a 1.2 entry (MINOR: manifest targets
   gain `board_state` with its five values and meanings; a confirmed dead board's postings
   file is removed while its manifest entry stays).
5. Tests, names fixed: `test_dead_board_postings_leave_every_market_summary`
   (`excluded_dead_board` counted; Silver files unchanged),
   `test_dead_board_file_is_deleted_and_manifest_entry_stays`,
   `test_every_manifest_target_carries_board_state`,
   `test_revived_board_lines_return_with_original_first_seen`,
   `test_earlier_schema_files_are_byte_identical` (sha256 of 1.0 and 1.1 pinned to their
   current values), and the existing schema/CHANGELOG tests updated for 1.2.

## Task 4: Surfacing and docs

Files: `dashboard/app.py`, `dashboard/static/app.js`, `dashboard/static/index.html`,
`tests/test_dashboard.py`, `scripts/board_status.py` (new), `tests/test_board_status_cli.py`
(new), `README.md`, `CLAUDE.md`, `docs/design/2026-11-28-market-refocus-design.md`,
`docs/testing-and-verification.md`.

1. `load_pipeline_operations` adds `board_states`: the `board_states` block from
   `collection/latest.json`, merged with `collection/local/latest.json` when present (counts
   summed, name lists merged and sorted), and `awaiting_confirmation` = the merged
   `dead_candidate` names. Missing blocks → zero counts, empty lists.
2. `app.js` Pipeline operations view: a "Board health" panel with a count per state and the
   names under stale, suspicious and awaiting confirmation (dead and revived listed too).
   Bump the asset version `market-v27` → `market-v28` in `index.html`, `tests/test_dashboard.py`
   and `CLAUDE.md`.
3. `scripts/board_status.py`: JSON to stdout `{"as_of", "targets": [{"name", "state",
   "last_success_on", "last_nonempty_on", "consecutive_failed_or_empty", "consecutive_404s",
   "dead_since"}], "awaiting_confirmation": [names]}`, sorted by name, watchlist targets as
   `watchlist#<hash>`, exit 0; `--as-of YYYY-MM-DD` optional. Uses the Task 3 readers.
4. Docs: README "Board health" section rewritten (states, thresholds, how to confirm with
   `dead_since`, weekly probe, revival, `board_status.py`), config table row; CLAUDE.md code map
   (`board_health.py`, `collection.yaml` `board_status`, commands list gains
   `scripts\board_status.py`); design section 9 "Removed and dead boards" says the rule is built
   and points to `docs/design/2026-12-15-dead-board-rule.md`, decision 6 in section 15 updated;
   testing doc: rows "A board dies" and "A dead board's postings stay current" rewritten as In
   place with the test names, known gap 6 removed or marked closed, feed rows mention 1.2 and
   `board_state`.
5. Tests, names fixed: `test_operations_show_board_states_and_awaiting_confirmation`
   (GitHub plus local merge), `test_board_status_cli_lists_states_and_hides_watchlist_names`.
