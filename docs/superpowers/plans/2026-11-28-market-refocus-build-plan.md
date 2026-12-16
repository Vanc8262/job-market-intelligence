# Market Refocus Build Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn JMIP from a resume-ranking tool into a US technical/data job-market observatory: census collection of 150 to 300 boards, weekly skill shares with intervals, a versioned feed for job-search-agent, and the resume side retired to a tag.

**Architecture:** The pipeline (Bronze → Silver → Gold, quality gateway, B1 models) stays. Collection gains a census mode for Greenhouse/Lever/Ashby, targets gain cohort metadata, Gold gains a market filter, weekly skill table and posting feed, and the label machinery is lifted into a generic `labeling/` package re-pointed at postings. Resume code is deleted last, after the agent reads the feed.

**Tech Stack:** Python 3.12, Pydantic, httpx, NumPy/SciPy (B1), PyMC (later B2/B4/B5), vanilla JS dashboard, GitHub Actions, private jmip-data git repo.

**Spec:** `docs/design/2026-11-28-market-refocus-design.md`, with the amendments in `docs/reviews/2026-11-28-market-refocus-design-review.md` (R1 to R9; Van approved R1 and R2 on 2026-11-28, and on Q2 put the original 18 employers in the trend panel). Acceptance checks per part: `docs/testing-and-verification.md`, sections 6 to 9.

## Global Constraints

- CLAUDE.md rules hold for every task: privacy, synthetic data in tests, `ruff format .` then `scripts/verify_project.py` prints `All checks passed.` before every commit, config over code with `extra="forbid"` Pydantic models, config `version` bumped when classification or scoring changes, dashboard asset version bumped with static asset changes, Bayesian outputs advisory with the diagnostics gate, source compliance.
- Collection schedule stays daily at 10:17 UTC. Job timeout stays 120 minutes; a cohort whose dry-run estimate exceeds 100 minutes is split before enabling.
- Extraction failure rate gate stays ≤ 5% per operation.
- Census sources: `greenhouse`, `lever`, `ashby`. Queried sources: `workday`, `phenom`, `nextera`. Census cap 2,000 per board per run; queried cap 150.
- Technical families (Van, 2026-11-28): `software_engineering`, `data_science`, `machine_learning`, `data_engineering`, `data_analytics`, `security`, `infrastructure`, `product_management`.
- Size bands: `<200`, `200-1k`, `1k-10k`, `10k+`. Existing targets get `cohort: 2026-10-original`.
- Watchlist targets never appear in this public repo; they live in jmip-data `config/watchlist.yaml` with `cohort: watchlist` and never enter market estimates.
- Feed (amended 2026-12-01, design section 9 "Feed contract v1.0"): `feed_version` is a `"MAJOR.MINOR"` string starting at `"1.0"`; a breaking change ships as expand (MINOR, old field deprecated) then contract (MAJOR, at least 4 weeks later, last old-format jmip-data commit tagged `feed-v<MAJOR>-final`). `schema_hash` is `sha256:<hex>` over the exact bytes of `schema.json`. Public fields only. The feed ships on the original targets before the census cohort.
- No trend verdicts ("rising", "falling") before B5.
- One PR per task unless a task says otherwise. Every PR body carries before/after counts on a real snapshot when it changes data.
- Gate between milestones: Van reviews and merges; do not start a milestone whose "Starts when" is not met.

## Review Focus

1. **A board with zero US postings or an empty board.** Census returns `[]`; expect a successful target with 0 references, not a failure, and `check_board.py` rejecting it for "no US postings". Test in Task 8 and Task 9.
2. **A board larger than the cap.** Expect the first 2,000 references by sorted reference, a `capped: true` flag in the run summary, and capped board-runs excluded from panel shares. Test in Task 8 and Task 13.
3. **A posting whose only location is a non-US city not in the country list.** Expect `country_source: default`, excluded from the US market filter. Test in Task 10.
4. **Re-running a collect with no board changes.** Expect zero Bronze files, zero Silver files and zero feed files changed. Test in Task 4 and Task 11.
5. **A watchlist target that is also a public panel board.** Expect one collection, posting tagged with both, and the posting excluded from market estimates only when its target entry is watchlist-only. Test in Task 7. Watchlist-only queries never run on such a board (Task 11d).
6. **A board edits a posting's title, then its location, across three runs.** Expect one feed line throughout, with the same `posting_key` and the original `first_seen_at`; the superseded Silver records marked `duplicate`, never `removed`. Test in Task 11a and Task 11c.
7. **A posting with no salary, and one paid "$20 an hour".** Expect all seven salary fields null on the first (no `USD`, no `yearly`), and on the second `salary_min_posted: 20`, `salary_period_posted: "hourly"`, `salary_min: 41600`, `salary_period: "yearly"`, `salary_currency: "USD"`. Test in Task 11b and Task 11c.

---

## Milestone 1: Foundations (independent PRs, can run in parallel)

Starts when: Van approves this plan. Task 4 includes R1 (approved 2026-11-28).

### Task 1: Tag the candidate workflow

**Files:**
- Modify: `README.md` (one line under Project Status)

- [ ] **Step 1:** `git tag -a v1.0-candidate-workflow -m "Last master with the resume, 6.3 comparison, tracking and B3" <master head>` and `git push origin v1.0-candidate-workflow`. Ask Van before pushing the tag (it is the recovery point for every later deletion).
- [ ] **Step 2:** Add to README: "The resume and application workflow (Phases 6, 8 B3) is preserved at tag `v1.0-candidate-workflow`."
- [ ] **Step 3:** Verify gate, commit `docs: point to the v1.0-candidate-workflow tag`.

### Task 2: Lift requirement finding into `processors/requirements.py`

**Files:**
- Create: `processors/requirements.py`, `config/requirements.yaml`, `tests/test_requirements.py`
- Modify: `comparison/requirements.py` (re-exports from the new module until Task 15), `comparison/vocabulary.py`, `utils/config.py` (`RequirementsConfig`), `config/comparison.yaml` (remove moved keys; bump `version`)

**Interfaces:**
- Produces: `requirement_lines(posting: JobPosting, vocabulary: RequirementsVocabulary | None = None) -> list[tuple[str, bool]]`, `classify(text: str, required: bool, skills_in_text: Callable[[str], list[str]], vocabulary: RequirementsVocabulary | None = None) -> Requirement`, `extract_requirements(posting, skills_in_text, *, limit: int = 40, vocabulary=None) -> list[Requirement]`, `RequirementsVocabulary.from_config(config: RequirementsConfig)`. `Requirement` keeps its current fields.
- Moves: line finding, boilerplate (`boilerplate` section), kind classification, `named_items`, `graduation_windows`, `stem`, `phrase_pattern`, concepts, fields of study, traits, synonyms. Stays in `comparison/`: `assess_requirement`, credit rules, `years_subject`, `leadership`, `line_years`, `degree_fields`, `graduation` matching.

- [ ] **Step 1: Write the golden test.** `test_lifted_requirements_match_comparison_on_fixtures`: for every synthetic posting in `tests/test_comparison.py`'s fixtures, `processors.requirements.extract_requirements(...)` returns the same `(text, required, kind)` list as `comparison.requirements.extract_requirements(...)` on `master`. Freeze the `master` output as `tests/support/requirement_golden.json` first.
- [ ] **Step 2:** Run it; expect FAIL (module missing).
- [ ] **Step 3:** Move the code and config; `comparison/requirements.py` imports and re-exports, and `comparison/compare.py` passes the new vocabulary.
- [ ] **Step 4:** Run `pytest tests/test_requirements.py tests/test_comparison.py tests/test_scorecard.py -q`; expect PASS. Then the gate.
- [ ] **Step 5:** Sanity check on the laptop: `compare_applications.py` counts by kind/status unchanged. Commit `refactor: move requirement line finding into processors`.

### Task 3: Generic `labeling/` package

**Files:**
- Create: `labeling/__init__.py`, `labeling/store.py`, `labeling/queue.py`, `labeling/scorecard.py`, `labeling/snapshots.py`, `tests/test_labeling.py`
- Modify: `comparison/labels.py`, `review_queue.py`, `scorecard.py`, `label_changes.py` (become thin adapters over `labeling/`), `scripts/verify_project.py` (add `labeling` to `TYPED_PACKAGES`)

**Interfaces:**
- Produces: `LabelItem` protocol (`key() -> tuple[str, ...]`, `group() -> tuple[str, ...]`), `LabelStore(path: Path)` with `append(label: LabelRecord) -> None` and `read() -> list[LabelRecord]` (schema v2: `action`, `source`, `sampled`, `note`), `sample_rank(seed: int, *key: str) -> str`, `build_queue(items: Sequence[LabelItem], labels: Sequence[LabelRecord], *, seed: int, target_per_group: int) -> dict[str, object]`, `is_queue_head(queue, key) -> bool`, `weighted_agreement(groups: Mapping[tuple[str, ...], tuple[int, int]], weights: Mapping[tuple[str, ...], int], settings: LabelsConfig) -> dict[str, object]`, `create_snapshot(path: Path, folder: Path) -> dict[str, object]`, `prefix_hash(lines, count) -> str`.

- [ ] **Step 1:** Tests in `tests/test_labeling.py` with a toy item type (`key=("job-1",)`, `group=("software_engineering", "greenhouse")`): `test_queue_is_seeded_and_stratified` (same seed → same order; each group capped at `target_per_group`), `test_only_group_head_is_accepted`, `test_snapshot_hash_detects_edits`, `test_weighted_agreement_matches_hand_computation` (two groups 8/10 and 3/5 weighted 100 and 20).
- [ ] **Step 2:** Run; expect FAIL.
- [ ] **Step 3:** Move the logic; the `comparison/` modules call it with requirement-line items.
- [ ] **Step 4:** `pytest tests/test_labeling.py tests/test_review_queue.py tests/test_scorecard.py tests/test_label_changes.py tests/test_label_review.py -q` PASS, then the gate.
- [ ] **Step 5:** Commit `refactor: generic labeling package`.

### Task 4: Stop storage churn (Part C plus review R1)

**Files:**
- Create: `utils/volatile.py`, `tests/test_storage_churn.py`
- Modify: `extractors/ats_common.py:93`, `extractors/ashby.py:164`, `extractors/greenhouse.py:235`, the NextEra and Phenom `raw_storage_key` paths, `config/extractors.yaml` (per-source `volatile_fields`), `utils/config.py`, `models/job_posting.py` (content hash excludes volatile fields), `pipeline/lifecycle.py` `_save_observation`, `pipeline/processing.py` `_apply_observation`, `analytics/gold_summaries.py` (join `last_seen_at` from lifecycle state)

**Interfaces:**
- Produces: `without_volatile(payload: Mapping[str, Any], fields: Sequence[str]) -> dict[str, Any]` (dotted paths, e.g. `"meta.requestId"`); `SourceConfig.volatile_fields: list[str] = []`; `LifecycleState.last_seen(target: str, reference: str) -> datetime | None`.

- [ ] **Step 1: Find the volatile fields** by diffing consecutive Bronze versions of five NextEra and five Phenom postings in jmip-data; list them in the PR body.
- [ ] **Step 2: Tests.** `test_volatile_field_change_keeps_bronze_key` (two synthetic payloads differing only in a volatile field → same `raw_storage_key`), `test_real_change_makes_new_bronze_version`, `test_unchanged_rerun_writes_no_silver_files` (run processing + lifecycle twice on the same Bronze in `tmp_path`; second run's Silver file mtimes and bytes unchanged), `test_gold_reports_last_seen_from_lifecycle`.
- [ ] **Step 3:** Run; expect FAIL.
- [ ] **Step 4:** Implement. Silver files get written only when the semantic signature or status changes; `last_seen_at`/`ingestion_batch_id` move to lifecycle state. Bump `config/extractors.yaml` and lifecycle schema versions.
- [ ] **Step 5:** Tests PASS, gate passes. On a copy of jmip-data, run `scripts/process_bronze.py` and `update_lifecycle.py` twice; record files changed on the second run (target: only new/changed/removed postings) and Bronze growth per run (target < 5 MB).
- [ ] **Step 6:** Commit `fix: stop rewriting unchanged Bronze and Silver files every run`.

## Milestone 2: Census collection (Part B)

Starts when: Tasks 2 and 4 are merged. Tasks 5 to 10 are one PR each, in order.

| Task | PR | Files (main) | Key tests | Done when |
| --- | --- | --- | --- | --- |
| 5 | Families | `config/titles.yaml` (new `data_analytics`, `security`, `infrastructure`; coarse non-technical families), `config/collection.yaml` `technical_families`, validator in `utils/config.py` | Positive and negative title examples per new family; `test_technical_families_exist_in_titles` | `other` share on a real snapshot reported before/after (was 35%); Van confirms the list is frozen |
| 6 | Collection config | `config/collection.yaml` replaces `candidate_queries.yaml`; `CollectionConfig`; `pipeline/candidate_collection.py` reads it | Config round-trip; queried sources still round-robin the 9 market queries | Old file removed, README updated |
| 7 | Cohorts and watchlist | `config/extractors.yaml` fields `cohort`, `added_on`, `industry`, `size_band` (required unless watchlist, R9); `extractors/registry.py` merges jmip-data `config/watchlist.yaml`; `gold/collection/board_health.json` (R3) | `test_watchlist_targets_merge_with_cohort_watchlist`; `test_board_disabled_after_three_404s`; Review Focus 5 | No watchlist name in any repo file (grep check in test) |
| 8 | Census mode | `CandidateCollectionRunner._collect_target`: one `search_jobs("")`, sorted references up to 2,000, `capped` flag; `PostingMetadata.collection_mode`, `cohort` (outside the semantic signature, R7) | Review Focus 1 and 2; `test_new_metadata_does_not_count_as_update` | Unchanged rerun reports 0 updated |
| 9 | Board checker | `scripts/check_board.py <source> <token>` → JSON: answers, posting count, US count, pass/fail | Mocked boards: ok, 404, empty, no-US | Exit 1 on fail |
| 10 | Quality and country | `country_source` in Silver (R4); gateway metrics `known_country_coverage`, duplicate share, capped boards; `collect.yml` fetch-and-rebase retry before push (R6) and a `targets_file` dispatch input for dry runs | Review Focus 3; gateway threshold tests | Gateway report shows the new metrics |

**Operations after Task 10 (with Van):**
- [x] Candidate board list PR (#52, 170 boards, 2026-12-16): 150 to 300 Greenhouse/Lever/Ashby boards with `industry` and `size_band`, each passing `check_board.py`; Van reviews the list.
- [x] 50-board dry run by manual dispatch (collect run #72, 47 min, #54): record run time, failure rate, Bronze and `.git` growth in the PR. Stop if over 100 minutes estimated for the full cohort.
- [x] Enable cohort `2026-12-panel` (2026-12-16) (target: first week of December 2026). The census clock starts here.

These operations run in parallel with Milestone 3 (Van, 2026-12-01). Milestone 5 still waits on the cohort.

## Milestone 3: Feed for job-search-agent (Part D)

Starts when: Van signs off the amended design section 9 ("Feed contract v1.0", 2026-12-01). It no longer waits for the Milestone 2 cohort (Van, 2026-12-01): it ships on the 18 original targets plus watchlist targets, and census boards join later as new target files with no consumer change. Milestone 2's code (PR #31: `cohort`, `collection_mode`, `country_source`, the watchlist merge) is already merged, so nothing else blocks it. Van signed off on 2026-12-01 (PR #33). Task-level plan: `docs/superpowers/plans/2026-12-01-milestone-3-feed-plan.md`.

Order: 11a and 11b are independent; 11c needs both; 11d is independent of the feed and ships after 11c, so the first feed version is not held up by it. One PR per task. The first feed version (`"1.0"`) carries the agent's items 2 to 6 (identity, salary as posted, versioning, schema hash, `country_source`).

### Task 11a: Stable posting identity (lifecycle)

**Files:** Modify `pipeline/lifecycle.py`, `models/lifecycle.py` if the entry needs a field, `tests/test_lifecycle.py`.

**Rules (design section 9, "Stable posting id" and "Feed contract v1.0" item 2):** when an observed reference maps to a different `job_id` than its lifecycle entry, move the entry to the new id and mark the superseded Silver record `duplicate` (not `removed`). A one-time repair on the first run does the same for records that are already duplicated, and logs the counts. `job_id` hashing does not change. A retitled or relocated posting keeps its original `first_seen_at` (the earliest among records sharing its `posting_key`).

- [ ] Tests: `test_retitled_posting_keeps_one_active_record`, `test_relocated_posting_keeps_one_active_record`, `test_superseded_record_marked_duplicate_not_removed`, `test_edited_posting_keeps_original_first_seen_at`, `test_repair_retires_existing_duplicates`, `test_repair_is_idempotent` (a second run changes no Silver file), `test_edit_does_not_count_as_removal_for_survival` (Review Focus 6).
- [ ] Before/after on a real snapshot: active records sharing a URL (47 on 2026-11-28) drop to 0; removed count unchanged by the repair.
- [ ] Gate, commit `fix: an edited posting keeps one active record and its first-seen time`.

### Task 11b: Salary as posted (Silver)

**Files:** Modify `models/job_posting.py` (`SalaryInfo.posted_min_amount`, `posted_max_amount`, `posted_pay_period`, all nullable), `processors/normalizer.py` `_normalize_salary` (set them before annualizing; period only when stated or found in the text), `tests/test_normalizer.py`, `tests/test_storage_churn.py`.

- [ ] Tests: `test_hourly_salary_keeps_posted_amounts_and_period` (Review Focus 7), `test_monthly_salary_keeps_posted_amounts`, `test_salary_without_period_has_null_posted_period`, `test_no_salary_has_null_posted_fields`, `test_posted_salary_fields_do_not_count_as_update` (old Silver rewrites once with `silver_updated == 0`; the fields stay out of `content_hash` and the semantic signature).
- [ ] Before/after on a real snapshot: rows with posted amounts by period (`hourly`, `monthly`, `yearly`, null); annualized values unchanged on every row.
- [ ] Gate, commit `feat: keep salary amounts and period as posted next to the annualized ones`.

### Task 11c: `gold/feed/` writer

**Files:** Create `analytics/feed.py`, `config/feed.yaml`, `config/feed/CHANGELOG.md`, `tests/test_feed.py`; modify the Gold runner, `utils/config.py` (`FeedConfig`).

**Interfaces:** `build_feed(postings: Iterable[JobPosting], lifecycle: LifecycleState, run: CollectionSummary, out: Path) -> FeedManifest`; files `manifest.json` (`feed_version` `"1.0"`, `generated_at`, `collection_run_id`, `row_count`, `schema_hash` `sha256:<hex>`, `targets: [{name, last_successful_run}]`), `schema.json` (carries `feed_version`; written deterministically: UTF-8, sorted keys, 2-space indent, LF, one trailing newline), `CHANGELOG.md` (copied byte for byte from `config/feed/CHANGELOG.md`), `postings/<target>.jsonl` with one line per `posting_key` (`<source>:<target>:<external_id>`), sorted by `posting_key`, fields per design section 9, minus `last_seen_at` and `lifecycle_status` (R2, approved 2026-11-28). Nullable in `schema.json`: `country` and `country_source` (Van, 2026-12-01), and all seven salary fields. The writer sets `salary_currency` and `salary_period` to null when no amount is stated (Silver keeps its `USD`/`yearly` defaults). `last_successful_run` carries forward across runs in which the target failed.

- [ ] Tests: `test_every_line_validates_against_schema`, `test_manifest_row_count_matches_lines`, `test_lines_sorted_by_posting_key`, `test_one_line_per_posting_key`, `test_null_country_validates`, `test_country_source_on_every_line_with_a_country`, `test_no_salary_line_has_null_currency_and_period` (Review Focus 7), `test_posted_salary_fields_in_lines`, `test_feed_has_only_public_fields` (fails on any key not in `schema.json`), `test_unchanged_run_rewrites_no_feed_file` (Review Focus 4; `manifest.json` excepted, since `generated_at` and `collection_run_id` change every run), `test_feed_version_is_major_minor_string`, `test_schema_hash_matches_schema_file_bytes`, `test_schema_bytes_are_deterministic`, `test_changelog_top_entry_matches_feed_version`, `test_edited_posting_keeps_key_and_first_seen_in_feed` (Review Focus 6), `test_failed_target_keeps_last_successful_run`, `test_new_target_adds_a_file_without_version_change`.
- [ ] Before/after on a real snapshot: lines per target, lines with a null `country`, `country_source` counts, lines with salary, feed size in MB.
- [ ] Implement, gate, commit `feat: versioned posting feed for job-search-agent`.
- [ ] After merge: measure jmip-data `.git` growth over the first feed week on the original targets, and again over the first cohort week (> 50 MB a week moves the feed to a release asset). Tell the agent thread the feed is live, with its first `generated_at`, so its Task 5 live step can run.

### Task 11d: Watchlist-only queries

**Files:** Modify `utils/config.py` (`parse_watchlist` accepts an optional `queries:` list of `CandidateQueryConfig`; names must not clash with the market queries), `extractors/registry.py` or `pipeline/candidate_collection.py` (watchlist queries apply only to watchlist-only targets on queried sources), `tests/test_census_collection.py`, `tests/test_extractor_registry.py`, README (watchlist section, synthetic example only).

**Rules (design section 9, "Feed contract v1.0" item 7):** the queries live in jmip-data `config/watchlist.yaml`, never in this repo (the existing `test_no_watchlist_cohort_in_repo_config` scan is extended to `queries` under a watchlist). They run only on targets with cohort `watchlist` and a queried source; they share the target's per-run queried cap, round-robin with the market queries; 429 skip rules apply. Watchlist query names and strings never reach public CI logs: they are redacted like watchlist target names (`watchlist#<hash>`), with a test (`test_watchlist_queries_are_never_named_in_logs`).

- [ ] Tests: `test_watchlist_queries_run_only_on_watchlist_only_targets`, `test_shared_public_board_never_gets_watchlist_queries` (Review Focus 5), `test_watchlist_queries_share_the_queried_cap`, `test_watchlist_queries_skip_census_sources`, `test_watchlist_query_postings_stay_out_of_market_summaries`, `test_watchlist_query_name_clash_is_rejected`.
- [ ] Before/after: one manual collect with a synthetic or Van-provided watchlist on Van's laptop, postings found per watchlist query (counts only, no employer names in the PR), run time added.
- [ ] Gate, commit `feat: watchlist-only queries for queried sources`.
- [ ] After merge (Van, 2026-12-02): the queries start when a `queries:` list is added to jmip-data `config/watchlist.yaml` (narrow data, analytics and ML titles; the list stays in that private file).

### Decided 2026-12-02: removed and dead boards in the feed

Until the dead-board rule is built, removed, disabled and dry-run boards keep their feed lines and their `manifest.targets` entry with `last_successful_run` (Van, 2026-12-02). The rule itself (design section 9, "Removed and dead boards": stale after 3 straight failed or empty runs; dead after 14 days without success or 3 straight hard 404s; a person confirms; automatic revival; zero jobs for 7+ days is suspicious, not dead) becomes its own task, planned and confirmed with Van before the panel window starts (Milestone 5). It closes testing doc known gap 6.

## Milestone 4: Retire the resume side (Part A3 to A5)

Starts when: the agent's `jobsearch/sources/jmip.py` reads the live feed, or Van says to go sooner. Since the feed now ships before the census cohort (2026-12-01), this can come before Milestone 5.

| Task | PR | Done when |
| --- | --- | --- |
| 12 | Done 2026-12-03, PR #39. Dashboard: remove Opportunities/shortlist, tracking, Resume review, resume Labels views and their API routes (design A3 list); bump asset version | Market intelligence and Pipeline operations work; `test_dashboard.py` updated |
| 13 | Done 2026-12-03, PR #39. Delete `profiles/`, remaining `comparison/`, `analytics/priority.py`, `tracking_labels.py`, `relevance_model.py`, `bayesian/relevance.py`, `dashboard/resumes.py`, `tracking.py`, models, scripts, tests, resume config; Gold stops writing relevance | Gate passes; `grep -r resume` finds only docs and the tag note |
| 14 | Done 2026-12-03, PR #39. Docs: README and CLAUDE.md rewritten around the market goal; roadmap updated; B3 design marked retired; testing doc section 2 table updated; architecture chart redrawn 2026-12-03 (new Lucid document, plus `docs/architecture/` draw.io and PNG copies) | Van reviews |

## Milestone 5: Measure, then report (Parts E and F)

Starts when: Milestone 2 cohort has run one week.

| Task | PR | Done when |
| --- | --- | --- |
| 15 | Posting labels (Part E): `labeling/` with posting items, questions family/seniority/skills/country, strata `family × source`, Labels view under Pipeline operations | First family accuracy estimate with 90% interval. **Status:** machinery built 2026-12-15 on branch `claude/project-thread-qdr1tp` (plan `docs/superpowers/plans/2026-12-15-part-e-posting-labels-plan.md`); the queue serves the least-complete stratum first, so an estimate appears once strata have labels, but it stays wide and prior-dominated until most strata have several; the publish rule is reachable around the full target (`target_per_group: 10`, about 500 labels on 2026-12-14 data, below 80 strata × 10 because strata smaller than the target are capped at their population) |
| 16 | Weekly skills (Part F): Gold `skills/weekly.json` (panel postings active that week, B1 shrunk share, 90% interval), panel rule (added before window, ≥ 90% run success, not capped, not watchlist), Skills "by week" view | Hand-computed synthetic panel test passes; Van sees the first week |

Publish nothing outside the dashboard until the family accuracy lower bound is at least 0.90 (testing doc section 5).

## Milestone 6: Bayesian models (each with its own design first)

| Stage | Starts when | Expected |
| --- | --- | --- |
| B2 salary | ~100 US technical postings with pay in the panel (census should reach this within weeks) | January 2027 |
| B4 survival | ~100 observed removals in the panel | January to February 2027 |
| B5 trends (headline verdicts) | 8 to 12 weeks of census panel data | March 2027 |
| Weekly market report | After B2 | Spring 2027 |

Each stage: design doc with baseline, posterior predictive check and sensitivity fits → Van sign-off → plan → build, passing the diagnostics gate.

## Execution

Recommended (Van's standing rule, 2026-11-28: subagent-driven with a review after every task): subagent-driven for Milestones 1 to 3 (the tasks share interfaces across `extractors/`, `pipeline/` and Gold, and a shipped mistake in collection costs trend continuity), native for Milestones 4 and 5. Milestones 2 to 5 get a detailed task-level plan (this format) written from this one before each starts.
