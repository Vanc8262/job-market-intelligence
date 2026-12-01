# Milestone 3: Posting Feed for job-search-agent (detailed plan)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to
> implement this plan task-by-task (Van's standing rule: an implementer per task, a spec and
> quality review after each, a whole-branch review at the end). Steps use checkbox (`- [ ]`)
> syntax for tracking.

**Goal:** Ship the versioned posting feed (`gold/feed/`, contract `"1.0"`) on the original
targets now, with stable posting identity, salary as posted, and watchlist-only queries.

**Architecture:** Processing stamps each Silver posting with its target. The lifecycle moves an
entry to the new `job_id` when a board edits a title or location, and marks the old record
superseded. The normalizer keeps posted salary amounts next to the annualized ones. A new
feed writer (`analytics/feed.py`) runs after Gold. It writes deterministic per-target JSONL,
`schema.json`, `manifest.json` and `CHANGELOG.md`, and leaves a file alone when its bytes are
unchanged. Watchlist queries come from the private watchlist file and run only on
watchlist-only queried targets.

**Tech Stack:** Python 3.12, Pydantic 2 (the feed line model and its JSON Schema), pytest,
`jsonschema` (new **dev-only** dependency, used by tests to validate lines against the
published `schema.json` independently of Pydantic).

**Parent plan:** `docs/superpowers/plans/2026-11-28-market-refocus-build-plan.md`, Milestone 3
(Tasks 11a to 11d). **Spec:** `docs/design/2026-11-28-market-refocus-design.md` section 9 (Part
D), including "Stable posting id" and "Feed contract v1.0" (Van signed off the builder's calls
on 2026-12-01, PR #33). **Acceptance checks:** `docs/testing-and-verification.md` rows marked
"Planned (Part D ...)". When a task makes a Planned row true, change it to "In place" with the
test names, in the same commit.

**Delivery:** one PR per task (parent plan). 11a and 11b are independent and can be open at
the same time. 11c branches from master after both merge. 11d comes after 11c. Every PR body
states how it was verified against the design and the testing doc, and gives before/after
counts on a real snapshot.

## Global Constraints

- CLAUDE.md rules: synthetic data only in tests (invented employers such as "Example Co";
  watchlist examples such as "Example Watch Co"); `ruff format .` then
  `scripts/verify_project.py` prints `All checks passed.` before every commit; config over
  code with `extra="forbid"` Pydantic models in `utils/config.py`; tests never touch the
  network and write only under `tmp_path`.
- Commit author `Vanc8262 <86838787+Vanc8262@users.noreply.github.com>`.
- Collection schedule stays `17 10 * * *`; job timeout stays 120 minutes.
- Per-run values never go into Silver posting files or feed lines (R1, R2). An unchanged
  rerun writes 0 Bronze, 0 Silver and 0 feed posting files (Review Focus 4 of the parent
  plan). Only `manifest.json` changes every run.
- New Silver fields stay out of `content_hash`, `duplicate_hash` and the semantic signature
  (`BronzeToSilverRunner._semantic_signature`). Old Silver files read with defaults and are
  rewritten once without counting as `silver_updated` (the R7 pattern).
- `job_id` hashing (`utils/hashing.py` `generate_job_id`) does not change.
- Feed lines never carry `last_seen_at` or `lifecycle_status` (R2). Watchlist employer names
  never appear in this repo or in public CI logs (`watchlist#<hash>` only).
- Feed contract values (design section 9, verbatim): `feed_version` `"1.0"`;
  `posting_key` = `<source>:<target>:<external_id>`; `schema_hash` = `"sha256:"` + lowercase
  hex SHA-256 of the exact bytes of `schema.json`; `schema.json` serialized as UTF-8, sorted
  keys, 2-space indent, LF line endings, one trailing newline; `country_source` in
  `stated`/`matched`/`default`/null.

## Rulings made while writing this plan

- R-1: **Processing stamps `PostingMetadata.target`** (the routed target name) with
  `cohort`, `watchlist` and `collection_mode` in `_stamp_target`. Silver has no target today,
  and `posting_key` and the orphan check below need it. Silver is in private jmip-data, so a
  watchlist target name there is fine.
- R-2: **Superseded records get `PostingMetadata.superseded_by: str | None`** (the `job_id`
  that replaced them) and status `DUPLICATE`. This tells them apart from cross-source
  duplicates (`duplicate_hash`). Processing keeps a superseded status when it replays an old
  Bronze version, as it already keeps `REMOVED`. Without that, every run would flip the old
  record back to active.
- R-3: **The "one-time repair" is the general rule plus an orphan check, not a separate
  script.** On the first run, every still-listed edited posting is observed under its new
  `job_id` and moved by the general rule. Postings edited and then closed leave an active
  record that no entry points to. After the observation loop, for each target with complete
  evidence, an active Silver record whose `target` is that target, whose `superseded_by` is
  None, that no lifecycle entry points to, and whose `(target, external_id)` matches an entry
  of that target is superseded by that entry's record. Both rules are idempotent, so the
  "repair" is just the first run. The lifecycle result counts `superseded` and `repaired`.
- R-4: **`first_seen_at`** is carried at supersede time. The new record's Silver
  `first_seen_at` becomes the minimum of the two records' values (one Silver write per edit),
  so Gold, B4 and the feed all read it from Silver.
- R-5: **The feed reads Silver and the collection summary, not lifecycle state.** Silver now
  has `target`, status and the carried `first_seen_at`. The previous `manifest.json` carries
  `last_successful_run` forward.
- R-6: **Line model.** `analytics/feed.py` defines `FeedLine` (Pydantic, `extra="forbid"`).
  `schema.json` is `FeedLine.model_json_schema()` plus top-level `"feed_version"` and
  `"$schema": "https://json-schema.org/draft/2020-12/schema"`. `skills` comes from Silver
  `skills.explicit`. `requirement_lines` are `{text, kind, required}` from
  `processors.requirements.extract_requirements(posting, skills_in_text, limit=40)`.
  `description` is nullable because Silver allows it (0 nulls on 2026-11-28).
- R-7: **Lines without `external_id` or `target`** cannot get a `posting_key`. They are left
  out and counted in the feed summary (`unkeyed_postings`), never silently.
- R-8: **Full-scope queried evidence ages every entry of its target.** A queried target whose
  run used every enabled query that applies to it (market queries plus, for watchlist-only
  targets, the watchlist queries) reports `full_scope: true` in its outcome. The lifecycle
  treats that like census evidence, so editing the watchlist queries never strands old
  entries. A `--query` subset run stays narrow, so
  `test_narrow_queried_run_in_the_same_profile_ages_only_its_own_scope` keeps passing.

## Review Focus

1. **Edit, then close.** A board retitles a posting and then removes it before the next run.
   Expect the orphan check (R-3) to supersede the new record, and the entry's record to turn
   `removed` after `missing_runs_before_removed` misses, with no active record left. Test in
   Task 11a.
2. **Edit reverted.** Title A → B → A over three runs. Expect record A active again with
   `superseded_by` cleared, record B superseded, and one feed line throughout. Test in
   Task 11a.
3. **Replay of an old Bronze version.** Processing replays the pre-edit version every run.
   Expect the superseded record to stay `DUPLICATE` with `silver_updated == 0`. Test in
   Task 11a.
4. **A target fails on the run after an edit.** Expect no superseding for that target (no
   complete evidence), and `last_successful_run` unchanged in the manifest. Test in 11a and
   11c.
5. **Two Workday tenants with the same requisition id** (`R12618`). Expect two lines with
   different `posting_key`s, and the orphan check never matching across targets. Test in
   11a and 11c.

---

### Task 11a: Stable posting identity

**Files:**
- Modify: `models/job_posting.py` (`PostingMetadata.target: str | None = None`,
  `superseded_by: str | None = None`, both outside the hashes, with a comment like the cohort
  comment), `pipeline/processing.py` (`_stamp_target` sets `target`; `_merge_existing` keeps
  `DUPLICATE` and `superseded_by` when `previous.metadata.superseded_by` is set),
  `models/lifecycle.py` (`LifecycleEventType.SUPERSEDED = "superseded"`),
  `pipeline/lifecycle.py`, `docs/testing-and-verification.md` ("Stable posting id" row)
- Test: `tests/test_lifecycle.py`, `tests/test_storage_churn.py`

**Interfaces:**
- Produces: `PostingMetadata.target`, `PostingMetadata.superseded_by`;
  `LifecycleResult.superseded: int` and `repaired: int` (also in `summary()`);
  `PostingLifecycleRunner._supersede(old: JobPosting, new: JobPosting, observed_at: datetime,
  collection_run_id: str) -> tuple[JobPosting, JobPosting]` (saves both Silver files: the old
  one as `DUPLICATE`/`is_active=False`/`superseded_by=new.job_id`, the new one `ACTIVE` with
  `superseded_by=None` and `first_seen_at=min(old, new)`).

- [ ] **Step 1: Write the failing tests** in `tests/test_lifecycle.py`, using the existing
  helpers for synthetic Silver files and collection summaries:
  - `test_retitled_posting_keeps_one_active_record`: run 1 observes ref `r1` → `job_A`;
    run 2 observes `r1` → `job_B` (same `external_id`, new title). Expect the entry's
    `job_id == job_B`, Silver A `status == DUPLICATE` and `superseded_by == job_B`, Silver B
    `ACTIVE`, and exactly one active record for `external_id`.
  - `test_relocated_posting_keeps_one_active_record`: the same with only the location changed.
  - `test_superseded_record_marked_duplicate_not_removed`: no `REMOVED` event and no
    `removed_at` on A; one `SUPERSEDED` event; `result.superseded == 1`.
  - `test_edited_posting_keeps_original_first_seen_at`: Silver B `first_seen_at` equals A's
    run-1 value; the entry's `first_seen_at` is unchanged.
  - `test_repair_retires_existing_duplicates`: start from state where the entry points to A
    and both A and B are active (today's bug); one run observing `r1` → `job_B` leaves one
    active record.
  - `test_edit_then_close_leaves_no_active_record` (Review Focus 1): the entry points to A,
    B is active and unreferenced, and the run does not list `r1`. Expect B superseded by A
    (`result.repaired == 1`), and A `REMOVED` after the configured misses.
  - `test_reverted_edit_reactivates_original_record` (Review Focus 2).
  - `test_repair_is_idempotent`: a second run with the same evidence changes no Silver file
    bytes and reports `superseded == repaired == 0`.
  - `test_failed_target_is_never_repaired` (Review Focus 4): the target `succeeded: false`
    leaves A and B untouched.
  - `test_orphan_check_never_matches_another_target` (Review Focus 5): two Workday targets,
    the same `external_id`.
  - `test_cross_source_duplicate_is_still_skipped`: a record with `DUPLICATE` and
    `superseded_by is None` is still skipped by the observation loop.
  In `tests/test_storage_churn.py`:
  - `test_reprocessing_keeps_superseded_record_inactive` (Review Focus 3): replaying A's
    Bronze leaves Silver A `DUPLICATE` and gives `silver_updated == 0`.
  - `test_target_stamp_does_not_count_as_update`: old Silver without `target` rewrites once
    with `silver_updated == 0`, and `target` equals the routed target name.

- [ ] **Step 2: Run them and confirm they fail.**
  Run: `python -m pytest tests/test_lifecycle.py tests/test_storage_churn.py -q`
  Expected: the new tests FAIL (the attribute `target` is missing, or the entry `job_id` is
  not moved).

- [ ] **Step 3: Implement.**
  - Models and processing per Files.
  - Lifecycle. In `_apply_target`'s observation loop, skip a `DUPLICATE` posting only when
    `superseded_by is None`. When `entry.job_id != job_id` and the entry's record exists,
    call `_supersede(silver[entry.job_id], posting, ...)`, set `entry.job_id = job_id`, and
    append a `SUPERSEDED` event before `_observe_entry`. Then add the orphan pass (R-3) per
    evidenced target.
  - Index lifecycle entries by `(target_name, external_id)` once per run; never match across
    targets.

- [ ] **Step 4: Run the tests and confirm they pass.**
  Run: `python -m pytest tests/test_lifecycle.py tests/test_storage_churn.py tests/test_processing_runner.py -q`
  Expected: all PASS.

- [ ] **Step 5: Before/after on a real snapshot** (a copy of Van's laptop jmip-data under
  git-ignored `data/private/`). Run `process_bronze.py` and `update_lifecycle.py` against the
  latest collection summary. Record in the PR: active records sharing a URL (47 on
  2026-11-28) → 0, `superseded`, `repaired`, the removed count before and after (the repair
  must not change it), and Silver files changed on a second run (0).

- [ ] **Step 6: Mark the testing doc row "In place", run the gate, and commit.**
  Run: `ruff format .` then `python scripts/verify_project.py` → `All checks passed.`
  Commit: `fix: an edited posting keeps one active record and its first-seen time`

### Task 11b: Salary as posted

**Files:**
- Modify: `models/job_posting.py` (`SalaryInfo.posted_min_amount: float | None`,
  `posted_max_amount: float | None` (both `ge=0`, default None),
  `posted_pay_period: PayPeriod | None = None`), `processors/normalizer.py`
  `_normalize_salary`, `docs/testing-and-verification.md` ("Salary as posted" row, Silver
  half)
- Test: `tests/test_normalizer.py`, `tests/test_storage_churn.py`

**Interfaces:**
- Produces: the three `SalaryInfo` fields. The posted amounts are the amounts after text
  parsing and before annualizing. `posted_pay_period` is the source's period, or the one
  `_period_from_text` finds; it is never `normalization.default_period` and never `UNKNOWN`
  (None instead). All three are None when no amount is stated.

- [ ] **Step 1: Write the failing tests:**
  - `test_hourly_salary_keeps_posted_amounts_and_period`: raw text "$20 an hour". Expect
    `posted_min_amount == 20`, `posted_max_amount == 20`,
    `posted_pay_period == PayPeriod.HOURLY`, `min_amount == 41600`,
    `pay_period == PayPeriod.YEARLY`.
  - `test_monthly_salary_keeps_posted_amounts`: "$5,000 - $6,000 per month". Expect posted
    5000/6000 `MONTHLY`, annualized 60000/72000.
  - `test_salary_without_period_has_null_posted_period`: "$150,000 - $180,000". Expect posted
    150000/180000, `posted_pay_period is None`, `pay_period == YEARLY`.
  - `test_no_salary_has_null_posted_fields`: all three None; `currency == "USD"` and
    `pay_period == YEARLY` stay as today (the feed nulls them, Task 11c).
  - `test_posted_salary_fields_do_not_count_as_update` (`test_storage_churn.py`): old Silver
    without the fields rewrites once with `silver_updated == 0`.

- [ ] **Step 2: Run and confirm FAIL.** `python -m pytest tests/test_normalizer.py -q -k salary`

- [ ] **Step 3: Implement** in `_normalize_salary`. Capture the amounts and the stated or
  text-found period before the default period and the annualizing branch.

- [ ] **Step 4: Run and confirm PASS.**
  Run: `python -m pytest tests/test_normalizer.py tests/test_storage_churn.py -q`

- [ ] **Step 5: Before/after on the real snapshot.** Record rows with posted amounts by
  `posted_pay_period` (hourly, monthly, yearly, None), and confirm the annualized
  `min_amount`/`max_amount` are unchanged on every row (diff count 0).

- [ ] **Step 6: Run the gate and commit** `feat: keep salary amounts and period as posted next to the annualized ones`

### Task 11c: `gold/feed/` writer

**Files:**
- Create: `analytics/feed.py`, `config/feed.yaml`, `config/feed/CHANGELOG.md`,
  `tests/test_feed.py`, `scripts/build_feed.py` (JSON summary, exit 1 on failure, like the
  other scripts)
- Modify: `utils/config.py` (`FeedConfig`, loaded as `Config.feed`), `analytics/__init__.py`,
  `scripts/collect_candidates.py` (build the feed after Gold; feed failures count toward the
  exit code), `pyproject.toml` (`jsonschema>=4.22` in `dev`), README (one paragraph on
  `gold/feed/`), `docs/testing-and-verification.md` (Feed, Feed contract, salary feed half,
  stale boards, private-data scan rows)

**Interfaces:**
- Consumes: `PostingMetadata.target`, `superseded_by` (11a); `SalaryInfo.posted_*` (11b);
  `processors.requirements.extract_requirements`; `processors.normalizer` `skills_in_text`.
- Produces:
  - `config/feed.yaml`: `version: 1`, `feed_version: "1.0"`, `output_dir: feed` (under the
    Gold root), `requirement_lines_limit: 40`. `FeedConfig.feed_version` is validated by the
    pattern `^\d+\.\d+$`.
  - `class FeedLine(BaseModel)` with exactly the design section 9 fields: `posting_key`,
    `job_id`, `source`, `external_id`, `url`, `company`, `title`, `location`, `country`,
    `country_source`, `region`, `city`, `workplace_type`, `description`, `employment_type`,
    `experience_level`, `seniority`, `family`, `salary_min`, `salary_max`,
    `salary_currency`, `salary_period`, `salary_min_posted`, `salary_max_posted`,
    `salary_period_posted`, `posted_at`, `expires_at`, `first_seen_at`, `skills`,
    `requirement_lines`, `collection_mode`, `cohort`.
  - `feed_line(posting: JobPosting, requirement_limit: int) -> FeedLine | None` (None when
    R-7 applies).
  - `@dataclass FeedResult` with `manifest: dict[str, object]`, `files_written: int`,
    `files_unchanged: int`, `files_removed: int`, `unkeyed_postings: int`,
    `collapsed_duplicates: int`, `failures: list[str]`, and `summary() -> dict[str, object]`.
  - `build_feed(postings: Iterable[JobPosting], collection_summary: Mapping[str, object],
    settings: FeedConfig, out: Path, *, generated_at: datetime) -> FeedResult`.
  - `schema_bytes(feed_version: str) -> bytes` and `schema_hash(data: bytes) -> str`.

Writer rules (design section 9):
- Lines are active postings only (`status == ACTIVE`), all cohorts, families and countries.
  There is one line per `posting_key`; on a clash, the newest `updated_at` wins, then the
  highest `job_id` (counted in `collapsed_duplicates`).
- With no amount stated, all seven salary fields are null. `salary_period` is `"yearly"` and
  `salary_currency` is Silver's currency when an amount is stated. Enum values are their
  Silver string values.
- `postings/<target>.jsonl` holds lines sorted by `posting_key`, each
  `json.dumps(line, sort_keys=True, ensure_ascii=False, separators=(",", ":"))` plus `"\n"`.
  A file is written only when its bytes differ. A target with no active lines gets no file,
  and a stale file for a target with none is removed.
- `manifest.json` holds `feed_version`, `generated_at`, `collection_run_id` (the summary's
  `run_id`), `row_count`, `schema_hash`, and `targets: [{name, last_successful_run}]`, sorted
  by name. `last_successful_run` is the summary's `finished_at` for targets with
  `succeeded: true`. Otherwise it is the previous manifest's value, or null.
- `CHANGELOG.md` is copied byte for byte from `config/feed/CHANGELOG.md`. The first entry is
  `## 1.0 (YYYY-MM-DD)`, with the date the PR merges, and lists the fields and consumer
  notes.

- [ ] **Step 1: Write the failing tests** in `tests/test_feed.py`, with synthetic postings
  built by a local helper. Validate with `jsonschema.Draft202012Validator` against the
  `schema.json` that was written.
  - `test_every_line_validates_against_schema`
  - `test_null_country_validates`
  - `test_country_source_on_every_line_with_a_country`
  - `test_manifest_row_count_matches_lines`
  - `test_lines_sorted_by_posting_key`
  - `test_one_line_per_posting_key`: two active records with the same key give 1 line and
    `collapsed_duplicates == 1`.
  - `test_posting_key_format`: `"workday:example-workday:R12618"`.
  - `test_same_external_id_on_two_targets_gives_two_keys` (Review Focus 5)
  - `test_unkeyed_posting_is_counted_not_written`
  - `test_no_salary_line_has_null_currency_and_period`: all seven salary fields are None.
  - `test_posted_salary_fields_in_lines`: hourly $20 gives `salary_min_posted == 20`,
    `salary_period_posted == "hourly"`, `salary_min == 41600`, `salary_period == "yearly"`,
    `salary_currency == "USD"`.
  - `test_feed_has_only_public_fields`: the set of keys on every line equals
    `schema["properties"]`, and contains neither `last_seen_at`, `lifecycle_status`, `target`,
    `watchlist` nor `superseded_by`.
  - `test_unchanged_run_rewrites_no_feed_file`: a second build with the same input gives
    `files_written == 0`, and posting, schema and changelog bytes and mtimes are unchanged.
  - `test_feed_version_is_major_minor_string`: the manifest and the schema both say `"1.0"`.
  - `test_schema_hash_matches_schema_file_bytes`: it equals
    `"sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()`.
  - `test_schema_bytes_are_deterministic`: two calls are equal, the bytes end with `b"}\n"`
    and contain no `b"\r"`.
  - `test_changelog_top_entry_matches_feed_version`: the first `## ` heading of the shipped
    `config/feed/CHANGELOG.md` starts with `## 1.0 `.
  - `test_edited_posting_keeps_key_and_first_seen_in_feed`: given Silver as 11a leaves it,
    expect 1 line with the original `first_seen_at`.
  - `test_failed_target_keeps_last_successful_run` (Review Focus 4): the previous manifest
    says `T1` at time t0 and this run has `T1` with `succeeded: false`, so the manifest keeps
    t0.
  - `test_new_target_adds_a_file_without_version_change`
  - `test_removed_target_file_is_deleted`
  - `test_inactive_and_superseded_postings_are_left_out`

- [ ] **Step 2: Run and confirm FAIL.** `python -m pytest tests/test_feed.py -q` (module missing).

- [ ] **Step 3: Implement** `analytics/feed.py`, `FeedConfig`, the CHANGELOG and the script.
  Hook it into `collect_candidates.py` after Gold, so the feed is built on the same run and
  pushed by the existing `collect.yml` step (no workflow change).

- [ ] **Step 4: Run and confirm PASS.**
  Run: `python -m pytest tests/test_feed.py tests/test_gold_summaries.py -q`

- [ ] **Step 5: Before/after on the real snapshot.** Run `scripts/build_feed.py` on the laptop
  copy and record: lines per target, null `country`, `country_source` counts, lines with
  salary (and with `salary_period_posted` by value), `unkeyed_postings`,
  `collapsed_duplicates` (expected 0 after 11a), and feed size in MB. Run it again and
  record `files_written == 0`.

- [ ] **Step 6: Mark the testing doc rows "In place", run the gate, and commit**
  `feat: versioned posting feed for job-search-agent`.

- [ ] **Step 7 (after merge, operations):** measure jmip-data `.git` growth over the first
  feed week (more than 50 MB a week moves the feed to a release asset, design section 9).
  Tell the job-search-agent thread the feed is live, with the first `generated_at`, and ask
  it to confirm it maps unknown enum values to "unknown" (MINOR rule).

### Task 11d: Watchlist-only queries

**Files:**
- Modify: `utils/config.py` (`WatchlistConfig(targets: list[ExtractorTarget],
  queries: list[CandidateQueryConfig] = [])`, `extra="forbid"`; `parse_watchlist` returns
  it; a watchlist query may not set `targets`), `extractors/registry.py`
  (`ExtractorRegistry.watchlist_queries: list[CandidateQueryConfig]`),
  `pipeline/candidate_collection.py` (applicable queries; `full_scope` on
  `CandidateTargetOutcome` and in its summary; query labels in logs),
  `pipeline/lifecycle.py` (`_TargetEvidence.full_scope`; `_in_scope` treats it like
  `census`), README (the watchlist section, with a synthetic `queries:` example),
  `docs/testing-and-verification.md` (Watchlist-only queries row and the private-data row)
- Test: `tests/test_census_collection.py`, `tests/test_extractor_registry.py`,
  `tests/test_lifecycle.py`, `tests/test_board_health.py`

**Interfaces:**
- Consumes: `ExtractorRegistry.is_watchlist_only(target_name) -> bool`,
  `watchlist_label(name) -> str`.
- Produces: `ExtractorRegistry.watchlist_queries`; `CandidateTargetOutcome.full_scope: bool`
  (summary key `"full_scope"`); `ExtractorRegistry.query_log_name(target_name: str,
  query_name: str) -> str` (`watchlist_label(query_name)` for a watchlist query, else the
  name).

Rules: watchlist queries are added to a target's applicable queries only when
`is_watchlist_only(target)` and the target's source is in `queried_sources`. They share the
queried cap through the existing round-robin, and the 429 skip rules apply unchanged. A
watchlist query name that equals a market query name (case-insensitive) is a `WatchlistError`
naming only the index.

- [ ] **Step 1: Write the failing tests:**
  - `test_watchlist_queries_parse_and_reject_targets_field` and
    `test_watchlist_query_name_clash_is_rejected` (`test_extractor_registry.py`; the error
    text contains no query string).
  - `test_watchlist_queries_run_only_on_watchlist_only_targets`: a watchlist-only Workday
    target searches the 9 market queries plus `part-time`; a public Workday target searches
    9.
  - `test_shared_public_board_never_gets_watchlist_queries`: a public board that is also
    watchlisted searches 9.
  - `test_watchlist_queries_skip_census_sources`: a watchlist-only Greenhouse target makes
    one `search_jobs("")` call.
  - `test_watchlist_queries_share_the_queried_cap`: with cap 5 and two queries of 10
    references each, 5 are selected round-robin.
  - `test_full_scope_reported_for_complete_query_runs` and
    `test_query_subset_run_is_not_full_scope`.
  - `test_changed_watchlist_queries_still_age_old_entries` (`test_lifecycle.py`): entries
    recorded under the old query set are aged by a full-scope run with the new set.
  - `test_watchlist_queries_are_never_named_in_logs` (`test_board_health.py` style: capture
    logs and assert that neither the query name nor the query string appears).
  - `test_watchlist_query_postings_carry_watchlist_cohort`: a posting found only by a
    watchlist query is stamped `cohort: watchlist` and `watchlist: true`. Gold's market
    filter does not exclude watchlist postings yet; that is the planned Part B/F row in the
    testing doc ("Market summaries count only ... non-watchlist postings"), which this cohort
    stamp feeds. 11d does not build that filter.
  - Extend `test_no_watchlist_cohort_in_repo_config` to fail on any `queries:` list in a file
    named `watchlist.yaml` under `config/`.

- [ ] **Step 2: Run and confirm FAIL.**
  Run: `python -m pytest tests/test_census_collection.py tests/test_extractor_registry.py tests/test_lifecycle.py -q`

- [ ] **Step 3: Implement** per Files and Rules.

- [ ] **Step 4: Run and confirm PASS** (the same command, plus `tests/test_board_health.py`).

- [ ] **Step 5: Before/after.** Run one manual collect on Van's laptop with his watchlist
  (Van adds the `queries:` list to jmip-data `config/watchlist.yaml`). Record postings found
  per watchlist query (counts only, labelled by `watchlist#<hash>`) and the run time added.
  No employer names go in the PR.

- [ ] **Step 6: Run the gate and commit** `feat: watchlist-only queries for queried sources`
