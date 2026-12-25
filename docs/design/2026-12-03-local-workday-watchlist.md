# Collect Workday watchlist boards from the laptop

Date: 2026-12-03. Status: Van chose the laptop scheduled task (2026-12-03); built in this PR.
Follows `docs/design/2026-11-28-market-refocus-design.md` (Part B watchlist, Part D feed) and
the stage plan in the project's `handoffs/workday-watchlist-reenable-plan.md`.

## Problem and evidence

Stage 1 turned on 3 of the 14 Workday watchlist boards. Two runs later they have collected
nothing:

| Run | Start (UTC) | First Workday request | Workday watchlist result |
| --- | --- | --- | --- |
| #43 | 2026-11-30 23:25 | 429, retried | (before watchlist) |
| #44 | 2026-12-02 07:58 | 429, retried | (Workday watchlist off) |
| #46 | 2026-12-02 19:06 | 429, retried | 0 postings |
| #47 | 2026-12-03 12:35 | 429, retried | 0 postings: one stopped after 4 throttled searches, one found 50 jobs but its 10 minutes ran out before any fetch, one cut by the 95-minute run limit; a 4th board never started |

Every GitHub run, whatever the hour, is throttled on its very first Workday request. On
2026-12-03 the same search from Van's laptop returned HTTP 200 three times in a row in about
3 seconds each. So Workday throttles GitHub's runner addresses, not a busy hour or a high
request rate. A second GitHub workflow at another hour or a lower rate would most likely be
throttled the same way.

## Decision

Workday watchlist-only boards are collected by a daily Windows scheduled task on the laptop.
The GitHub run stops trying them. Market Workday boards (the original 18 employers) stay on
GitHub; they are throttled too but do finish, and moving them is a separate question.

## Design

### 1. Which boards are "local"

New key in `config/collection.yaml`, validated in `utils/config.py`:

```yaml
local_collection:
  sources: [workday]     # watchlist-only targets of these sources are collected only locally
```

A target is local when it is watchlist-only (`registry.is_watchlist_only`) and its source is
listed. Public boards are never local, so the market data never depends on the laptop.

### 2. The GitHub run skips local boards

`CandidateCollectionRunner` leaves local targets out of the run when not in local mode and
lists their names (as `watchlist#<hash>`) under `local_targets` in the collection summary, so a
reader sees why they are missing. They are not attempted, failed or budget-skipped, and get no
board-health result. The market run also drops the ~25 minutes they cost today.

### 3. The laptop run collects Bronze only

`scripts/collect_candidates.py --local` (new flag):

- Selects only the enabled local targets; errors if `--target` names a non-local one.
- No watchlist run budget (the laptop has no 120-minute limit). The per-target throttled
  streak stays, so a board that does start throttling still stops quickly.
- Writes Bronze as usual, then its summary to `gold/collection/local/latest.json` and
  `gold/collection/local/runs/<run_id>.json`. It never writes `collection/latest`,
  `collection/board_health`, Silver, lifecycle, Gold or the feed. Board health for local
  boards goes to `gold/collection/local/board_health.json`.
- Implies `--skip-downstream`.

Request rate: the local run spaces requests by `local_collection.rate_limit_per_minute`
(10, one every 6 s) instead of the source's 30 per minute, and records it as
`request_rate_per_minute` in its summary. Evidence (2026-12-03, owner's laptop): at 30 per
minute the first real run took about 59 minutes for 3 boards because many requests drew HTTP
429 and spent about a minute in retries; a probe at one search every 6 s answered 200 on 27
of 30. At 77 requests per board (27 searches and 50 fetches) that is about 8 minutes per
board, so 14 boards need about 1.8 hours before retries. GitHub runs are unchanged.

Throttle cool-down: after a local target stops on the throttled-request streak
(`watchlist_budget.throttled_request_limit`, 4 requests in a row that needed an HTTP 429
retry), the local run waits `local_collection.throttle_cooldown_minutes` (10) before it starts
the next target. Evidence (2026-12-08, owner's laptop, 7 Workday watchlist boards in a row):
four consecutive boards each stopped after "4 throttled requests in a row" with 0 postings
(stops at 13:40, 13:45, 13:55, 14:01 and 14:07), and the board after them collected normally.
Workday throttles the laptop's address for a while across employers, so a board started inside
that window is cut at once. Rule: wait only in the local run, only after a throttle stop (not
after a board that finished or stopped for another reason), and only when another target is
still to be attempted; 0 turns it off. The run logs `local_throttle_cooldown` (WARNING, with
the target's `watchlist#<hash>` label and the minutes) and its summary records
`throttle_cooldowns` (count) and `throttle_cooldown_minutes` (the setting). GitHub runs never
wait.

Run-time cap (added 2026-12-18): `local_collection.stop_after_minutes` (300). Evidence: with
all 14 boards on (stage 3) the laptop runs took 4 h 33 min (Dec 13), 4 h 0 min (Dec 14),
about 7 h (Dec 15 and 17) and 4 h 3 min (Dec 18), mostly in HTTP 429 retries. The task's time
limit (4 h, then 6 h) stopped `collect_local.ps1` on Dec 13, 15 and 17 before it committed,
so those runs saved nothing (Dec 13 was pushed by hand). Rule, local run only: once the cap
has passed since the collection started, no local target starts (it is recorded as
`skipped: budget`, reason `local run budget of 300 minutes reached`) and a running one stops
before its next request, keeping what it already fetched. The cap is checked before the
throttled streak, so a target that reaches both at once counts as cut by the cap. No
throttle cool-down is waited when the cap would pass during it. A target cut mid-way whose
answered searches found nothing is recorded in board health as an empty attempt, as with any
budget stop; it runs first the next day. The summary records `local_run_budget_minutes`
and `deferred_targets` (targets the cap kept from starting or stopped mid-way, in run order).
The next local run reads `deferred_targets` from `collection/local/latest` and starts with
them, then the usual date-rotated order, so the same boards are not cut day after day; names
no longer selected, or a summary without the key, are ignored; a `--target` subset run keeps
the earlier deferred targets it did not select in its own `deferred_targets`. Omit the key for no cap. The
cap sits an hour under the task's 6-hour limit, leaving room for an in-flight request's
retries and the commit and push. GitHub runs ignore it (they keep `watchlist_budget`).

Stall guard (added 2026-12-25): on 2026-12-23 and 12-24 the lid was closed mid-run (Modern
Standby, reason Lid, for about 2 and 3.5 hours). The collection hit the cap and finished
(15:02 and 15:38), but no commit followed before the task limit stopped the script at 16:00,
and the transcript, written only at the end, could not show where it stalled. So
`collect_local.ps1` now waits for Python by the wall clock and stops it (process tree) past
`-CollectTimeoutMinutes` (330, counted from the script's start: above the 300-minute cap,
under the 6-hour task limit), then drops any changed JSON file that no longer parses (Python's
writes are not atomic, and a cut-short Bronze, checkpoint or board-health file would fail every
later run: a tracked file is restored, a new one deleted) and saves the rest; fetch and push use
`http.lowSpeedLimit=1000`/`http.lowSpeedTime=60` so a connection that died in sleep fails within a
minute; git runs
with `GIT_TERMINAL_PROMPT=0` and `GCM_INTERACTIVE=never` so a sign-in problem fails the push
instead of waiting; and every step is appended at once, with its time, to
`logs/collect_local_<date>_steps.log` (no board names). A stopped collection may leave no new
`collection/local/latest`; its Bronze versions are still pushed and the next local summary
covers those boards again.

Why Bronze only: the GitHub run checks out jmip-data, runs ~100 minutes, then rebases its
commit and pushes. If the laptop pushed Silver, lifecycle state, Gold or feed files in that
window, the rebase would conflict on shared files and the GitHub run would fail to save. The
laptop writes only paths the GitHub run never touches: the local boards' Bronze folders and
checkpoints, and `gold/collection/local/`. Both pushes then rebase cleanly in either order.

### 4. The next GitHub run processes what the laptop collected

At the start of downstream processing, the GitHub run reads `collection/local/latest.json`.
If its `run_id` differs from the last local run lifecycle applied (a new
`last_local_collection_run_id` field in `gold/lifecycle/state.json`, default null so old state
still reads, written by the GitHub run only), it:

- adds the local targets to `BronzeToSilverRunner(target_names=...)`;
- runs `PostingLifecycleRunner` a second time with the local summary, so the local boards'
  postings open, update and age on the laptop's evidence, and records its `run_id` in that
  field. Lifecycle's existing `last_collection_run_id` keeps tracking the GitHub runs.

A local summary is applied once only. Without that, a laptop that stays off for three days
would make the same evidence age the boards' postings three times and close them wrongly.
If no new local run is pending, nothing about the local boards changes.

The local summary's `finished_at` (the lifecycle's evidence time) is older than the records the
GitHub run just processed, so when lifecycle rewrites one of them (edit, reactivation, removal)
it moves `created_at` back to that time and never leaves `updated_at` before `created_at`
(fixed 2026-12-11; processing heals files written before the fix when it loads them).

### 5. Feed manifest

`build_configured_feed` also reads `collection/local/latest.json`. For targets in it, the
manifest's `last_successful_run` and `last_run_outcome` come from that summary (its
`finished_at`), so the agent sees when each Workday watchlist board was last collected even
though the GitHub run skipped it. No new fields; the feed contract stays at 1.1.

### 6. Lag

Postings collected by the laptop reach Silver, Gold and the feed on the next GitHub run, so
up to about a day late. The agent's 5 PM ET read sees laptop data from the day before at
worst. Pushing processed data from the laptop would remove the lag but brings back the
conflict in section 3.

### 7. The laptop side

Van's own `..\jmip-data` clone is not used. `scripts/sync_data.py` rebuilds Gold there
against the real resume, so it is normally dirty with private relevance scores (it was on
2026-12-03) and must never be committed. The task keeps a dedicated clone that only it writes,
under `%LOCALAPPDATA%\jmip\jmip-data-collector`.

- `scripts/collect_local.ps1`: clone that folder on first use; then `git fetch` and
  `git reset --hard origin/main` (safe: nothing else writes there); run
  `python scripts\collect_candidates.py --local` with `JMIP_PIPELINE_DATA_DIR` set to the
  clone; check that every changed path is under `bronze/`, `checkpoints/` or
  `gold/collection/local/` and stop without committing if anything else changed; commit
  `Local Workday watchlist collection <UTC time>`; push, rebasing and retrying 3 times like
  `collect.yml`. Its log goes to `logs/` (git-ignored), naming boards only as
  `watchlist#<hash>`.
- README section with the `Register-ScheduledTask` command: daily at 1 PM ET (moved to 10 AM ET on 2026-12-12), "run as soon as
  possible after a missed start", only when on network, stop after 2 hours (raised to 4 hours,
  then to 6 hours on 2026-12-13; see "Run-time cap").

### 8. Privacy

Nothing new leaves jmip-data. Board names appear only as `watchlist#<hash>` in logs and the
summary. The task runs from the existing laptop checkout with Van's own git credentials; no
new secret.

## Tests (added to `docs/testing-and-verification.md`)

- A local Workday watchlist target is left out of a normal run and listed in `local_targets`;
  a market Workday target and a watchlist Greenhouse target are not.
- `--local` collects only local targets, applies no run budget, keeps the throttled streak,
  and writes only `collection/local/*` and Bronze (asserted by listing the files written).
- A pending local summary is processed and applied by lifecycle once; a second GitHub run
  with the same local `run_id` changes nothing (no extra aging).
- The feed manifest takes local targets' outcomes from the local summary.
- Config: unknown `local_collection` keys are rejected.
- Repo scan still finds no watchlist employer names.

## Rollout

1. PR with the code, tests and docs (this design). Van reviews and merges.
2. Van runs `scripts\collect_local.ps1` by hand once and checks `collection/local/latest.json`.
3. Van registers the scheduled task.
4. Stages 2 and 3 of the re-enable plan become jmip-data `watchlist.yaml` edits (by PR) with
   no effect on GitHub run time.
