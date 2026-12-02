# Watchlist run budget: plan

Date: 2026-12-02. Requested by Van after collection run #45 hit the 120-minute job timeout and
was cancelled with nothing saved, two watchlist Workday targets in.

Spec: `docs/design/2026-11-28-market-refocus-design.md` (anti-goal "A collect run that blows
the 120-minute timeout or the 5% failure gate because of scale"; section 3 constraints; the
cohort paragraph saying watchlist targets are collected for the feed but excluded from market
estimates; section 9 item 7 "Watchlist-only queries ... within the 100-minute estimate rule";
"Run time and failures": the failure rate stays per operation) and
`docs/testing-and-verification.md` (Collection row, Gate row, "Rate limits hide postings").

## Evidence (run #45 job log, run #44 for comparison)

- Run #44 (18 market targets): collection 07:57:55 to 08:59:57 (62 min); processing, Gold,
  feed and gate 3.5 min more; push 16 s. Job 66 min.
- Run #45 (18 market + watchlist targets): the market targets took 83 min (11:33 to 12:56;
  Workday 429 retries 478 vs 237). Watchlist target A then took 22 min (93 retries), target B
  was 14 min in when the job was cancelled at 120 min. Nothing was pushed.
- Watchlist targets already run after the market targets (registry order), so ordering alone
  did not save the run.
- The PR #25/#27 rules never fired on the watchlist targets: almost every request got 429,
  waited out 5 retries (2+4+8+16+32 s) and then **succeeded**, about 75 s per request. Only one
  search failed outright, so the "4 failed searches in a row" streak never built up. At 75 s a
  request, one Workday watchlist target (27 searches + up to 50 fetches) needs ~96 minutes.
- The fix therefore has to count throttled requests (429 then success), not only failures,
  and must bound watchlist time by the clock.

## Global constraints

- Only **watchlist-only** targets (`ExtractorRegistry.is_watchlist_only`) get the new limits.
  Market targets (including a public board that is also watchlisted) keep today's behavior
  exactly; their searches, fetches, 429 rules and failure counts must not change.
- New YAML keys go in `config/collection.yaml` under a `watchlist_budget:` mapping with a
  Pydantic model in `utils/config.py` (`extra="forbid"`): `stop_after_minutes: 95`,
  `target_minutes: 10`, `throttled_request_limit: 4`. Bump `config/collection.yaml`
  `version` to 2.
- Budget arithmetic: 95 min of collection + up to ~2 min for the request in flight + ~4 min of
  processing/Gold/feed/gate/push (run #44) + ~1 min setup is about 102 min, under the 120-min
  job timeout. Do not change `timeout-minutes` or the 10:17 UTC schedule.
- Work skipped for budget reasons is never a failure: skipped searches/fetches count as
  neither attempts nor failures (same as the 429 skips). Partial results of a cut target are
  kept and saved.
- Watchlist-only target failures must not move the market `extraction_failure_rate`, the
  data-quality gate, or the collect exit code.
- Lifecycle must not age postings of a target whose searches were cut (it already ignores
  targets with any unsucceeded query; keep it that way and test it).
- Watchlist employers and watchlist queries are never named in code, tests, fixtures, docs or
  logs; logs use `registry.log_name()` / `query_log_name()` (`watchlist#<hash>`).
- Tests use synthetic targets and fake extractors/clocks only; no network, no real sleeps.
- Python 3.12, line length 100, Ruff + strict mypy. `scripts/verify_project.py` must print
  `All checks passed.` (run `ruff format .` first).

## Task 1: bound watchlist-only targets by throttling and by the clock

Files: `utils/config.py`, `config/collection.yaml`, `extractors/base_extractor.py`,
`extractors/ats_common.py`, `pipeline/candidate_collection.py`, tests in
`tests/test_census_collection.py` (runner) and the existing ATS extractor test file for the
throttle counter (find where `PublicATSExtractor` retries are tested).

1. **Config.** `WatchlistBudgetConfig` (`stop_after_minutes: float`, gt 0;
   `target_minutes: float`, gt 0; `throttled_request_limit: int`, ge 1) and
   `CollectionConfig.watchlist_budget: WatchlistBudgetConfig` with defaults 95 / 10 / 4 so old
   YAML still loads. Add the block to `config/collection.yaml` with a comment citing run #45
   (one throttled Workday request ≈ 75 s; 95 min keeps the job under 120 with processing).
   Bump `version: 2`.
2. **Throttled-request counter.** `BaseExtractor` gets `throttled_streak: int = 0` (instance
   attribute set in `__init__` or a class default overridden per instance). In
   `PublicATSExtractor._request_response`: when a request ends (success or final failure)
   after at least one HTTP 429 retry, `throttled_streak += 1`; when it ends without any 429,
   reset to 0. Greenhouse keeps the default 0 (census boards make one request).
3. **Stop hook in fetches.** `extract_references(..., stop: Callable[[], str | None] | None =
   None)`. Before each fetch, when `stop` is given and returns a reason, that reference and
   every remaining one go to `skipped_references` with `f"Skipped: {reason}"`; no more
   fetches. The existing 429 fetch-streak rule is unchanged and still applies.
4. **Runner budget.** `CandidateCollectionRunner.__init__` takes `clock: Callable[[], float] =
   time.monotonic`. In `run()`, record the collection start from the clock. Order targets so
   every watchlist-only target comes after every other target, keeping the relative order of
   the market targets; rotate the watchlist-only targets by the run date
   (`started_at.date().toordinal() % len(watchlist_only)`) so the same ones are not always
   last.
   - Before a watchlist-only target starts, if `stop_after_minutes` has passed since the
     collection start, it is not attempted: outcome with `budget_skipped=True` (new field,
     like `disabled`), outcome string `"skipped: budget"`, no board-health record, not
     counted in `targets_attempted`/`targets_failed`; summary lists it in a new
     `budget_skipped_targets` list. Log a WARNING with `log_name()`.
   - For a watchlist-only target that starts, build a `stop()` closure returning a reason
     string when (a) the run deadline has passed (`"watchlist run budget of 95 minutes
     reached"`), (b) the target has used `target_minutes` (`"watchlist target budget of 10
     minutes reached"`), or (c) `extractor.throttled_streak >= throttled_request_limit`
     (`"4 throttled requests in a row"`), else None (format the numbers from config).
   - Check `stop()` before each search of a watchlist-only target: once it returns a reason,
     that search and every remaining one are recorded as `CandidateQueryOutcome(...,
     error=f"Skipped: {reason}", skipped=True)` like the PR #25 skips. Pass `stop` to
     `extract_references` for the fetches.
   - If every search was skipped this way (none attempted), the target is not "All applicable
     candidate searches failed": it ends with no extraction, `budget_skipped=True`, same as
     a target not started. If at least one search ran, the existing rule applies (all
     attempted searches failed → failed target).
   - Target outcome gains `budget_stop: str | None` (the reason, when the budget cut it) in
     its summary.
   - Market targets get no `stop` and no ordering change other than coming first.
5. **Tests** (synthetic, fake clock and fake extractor exposing `throttled_streak`):
   watchlist-only targets run after market targets and rotate by date; a target past the run
   deadline is `skipped: budget`, not attempted, not failed, no board-health entry; target
   budget cuts remaining searches and fetches, keeps the postings already fetched, and the
   cut searches are `skipped`; a throttled streak of 4 stops a watchlist-only target; the
   same throttling on a market target does **not** stop it; `throttled_streak` counts 429-then-
   success and resets on a clean request (PublicATSExtractor with a mock transport and fake
   sleep); `extract_references` with `stop` skips the rest; lifecycle does not age entries of
   a watchlist target whose searches were cut (feed it the cut target's summary); config
   loads with and without the block; logs never contain the watchlist target's real name.

## Task 2: watchlist-only failures stay out of the market failure rate, the gate and the exit code

Files: `pipeline/candidate_collection.py`, `pipeline/data_quality.py`,
`scripts/collect_candidates.py`, tests in `tests/test_census_collection.py` (or the
collection test file that covers `extraction_failure_rate`) and `tests/test_candidate_quality.py`.

1. `CandidateTargetOutcome` gains `watchlist_only: bool = False`, set by the runner from the
   registry, and written in the target summary.
2. `CandidateCollectionResult` keeps every existing top-level count as the total over all
   targets (dashboard display unchanged), **except** `extraction_failure_rate`, which becomes
   the market rate (targets with `watchlist_only` False). Add two summary blocks,
   `market_operations` and `watchlist_operations`, each with `targets_attempted`,
   `targets_failed`, `targets_skipped_budget` (0 for market), `search_attempts`,
   `search_failures`, `searches_skipped`, `references_selected`, `postings_extracted`,
   `posting_failures`, `postings_skipped`, `extraction_failure_rate` (same formula as today,
   over that group).
3. `DataQualityGateway._extraction_metric` reads numerator and denominator from
   `market_operations` when the summary has it, else from the top-level fields (old
   summaries). Value is `market_operations.extraction_failure_rate` when present. Add an
   informational, non-blocking metric `watchlist_extraction_failure_rate` (like
   `capped_boards`: `comparison="informational"`, `passed=True`, `blocking=False`), value
   None/unavailable when the block is missing.
4. `collect_candidates.py --skip-downstream` exit code uses the market rate (it already reads
   `extraction_failure_rate`; confirm it is the market one).
5. The final "Candidate collection finished" log keeps total postings and reports market
   failed operations; add the watchlist failed count as a separate field.
6. **Tests:** a run where only a watchlist-only target fails has market rate 0, gate metric
   passes, informational watchlist metric shows the failure, and `--skip-downstream` would
   exit 0 (test `main` with a stub runner or test the result property); a market failure still
   counts exactly as before; old summaries without the blocks still gate on the top-level
   fields.

## Task 3: docs

Files: `docs/testing-and-verification.md`, `docs/design/2026-11-28-market-refocus-design.md`,
`README.md` (collection section, if it describes 429 rules or the failure rate), `CLAUDE.md`
(code map `pipeline/` row if it lists the 429 rules).

1. Testing doc: Collection row adds the watchlist budget tests; Gate row now says the
   extraction-failure rate counts market targets only and the watchlist rate is reported,
   not blocking (replace "the collection extraction-failure rate still count them"); "Rate
   limits hide postings" row mentions throttled-request streak and time budget for
   watchlist-only targets.
2. Design doc: in section 9 item 7 "Run time" bullet, add the watchlist budget (95-minute
   watchlist stop, 10 minutes and 4 throttled requests per watchlist-only target, run after
   market targets, rotated daily), with the run #45 evidence in one sentence, marked
   *Builder's call (Claude), 2026-12-02*.
3. No watchlist names anywhere.
