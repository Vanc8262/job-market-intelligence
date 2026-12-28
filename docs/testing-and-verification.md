# Testing and verification

How JMIP shows that its code is correct and its data is complete and clean, today and through
the market refocus (`docs/design/2026-11-28-market-refocus-design.md`).

Status: 2026-12-15 (Part E posting labels built; Milestone 4 retired the resume side on 2026-12-03). Each check below is marked
**In place** (runs today) or **Planned** (part of the refocus build; it ships in the same PR as
the feature it checks). A planned check is an acceptance criterion: the feature is not done
until its check exists and passes.

## 1. What we promise and how each promise is checked

JMIP makes three promises about the numbers it publishes. Every check in this document belongs
to one of them.

| Promise | Question it answers | Main evidence |
| --- | --- | --- |
| **Correctness** | Does each step turn its input into the right output? | Unit and contract tests, regression tests from real mismatches, sampled human labels with credible intervals |
| **Completeness** | Did we collect and keep everything we meant to? | Extraction failure rate, coverage thresholds, lifecycle evidence rules, census caps, board health, panel membership |
| **Cleanliness** | Is what we kept valid, deduplicated, free of noise and free of private data? | Pydantic validation, invalid-Silver rate, duplicate marking, boilerplate filters, Bronze churn limits, privacy guards |

Checks run at five levels, from cheapest to slowest:

| Level | When it runs | What it catches | Blocks |
| --- | --- | --- | --- |
| L1 Verify gate | Before every commit, and on every push and PR (`quality.yml`) | Code bugs, type errors, style, broken dashboard JS; for the web site, type errors, page test failures and type drift (`quality.yml` job `web`) | The commit / the PR |
| L2 Per-run quality gateway | Every collection run (`collect.yml`, `check_data_quality.py`) | Bad or missing data in that run | The run is marked failed (data is still saved) |
| L3 Bayesian checks | Inside L2, and on every sampled model fit | Rates that are probably below threshold; models that did not converge | Advisory by default; a failed diagnostics gate hides a model's numbers |
| L4 Sampled human labels | When the owner works the review queue | Classifier and taxonomy errors that tests cannot see | Nothing directly; it sets the stated error rate |
| L5 Review and release | Each PR, each cohort, each weekly report | Design drift, data surprises, privacy leaks | Merge, cohort enablement, publication |

## 2. L1: the verify gate

```powershell
.\.venv\Scripts\python.exe -m ruff format .
.\.venv\Scripts\python.exe scripts\verify_project.py   # must end with "All checks passed."
```

`scripts/verify_project.py` runs, in order, with timeouts so a hung tool fails instead of
blocking:

1. `ruff check .` (lint, line length 100).
2. `mypy --strict` over every typed package (`analytics`, `bayesian`, `dashboard`,
   `enrichment`, `extractors`, `labeling`, `models`, `pipeline`, `processors`, `storage`,
   `utils`).
3. `pytest -q` (`--strict-config --strict-markers`, so a typo in a marker fails).
4. `node --check` on the dashboard script (`app.js`, the only one left).
5. The retired-word check: `git grep -n -i -E` for the retired candidate-side word ("resume"),
   anchored at a word start so "presume" does not match, outside `docs/`, `README.md`, `CLAUDE.md` and `.gitignore`. It passes only when git grep
   finds nothing (exit 1) and fails on any hit or git error, so retired code, config or a
   stray comment cannot come back unnoticed. The script builds the word from parts so it
   does not match itself, and prints `[skip]` when git is missing or the folder is not a git
   checkout. `tests/test_verify_project.py` pins the command, the pass/fail decision and the anchored
   pattern (a temporary git repo: "Resume" matches, "presumably" does not).

CI (`.github/workflows/quality.yml`) runs the same script on Python 3.12 and Node 20 for every
push to `master` and every PR, and also installs the `bayes` extra so the PyMC sampler tests run
instead of being skipped. Locally without the extra, the suite reports those tests as skipped.
As of 2026-12-03 the suite is 451 passed, 2 skipped (1 needs the `bayes` extra for the ArviZ
cross-check, 1 needs locally built Gold) in about 40 seconds.

The web site in `dashboard/web/` has its own gate, not run by `verify_project.py`. Before a
commit that touches it, `check` and `build` must pass there; run `e2e` too after a change to a
page, a style or the build. CI runs all three in the `web` job of `quality.yml` (the Node
version `package.json` asks for, `npm ci`, then `npx playwright install --with-deps chromium`):

```powershell
npm run check   # tsc --noEmit (strict), then Vitest
npm run build   # tsc --noEmit, then the production build
npm run e2e     # build, then Playwright against `npm run preview` on port 4887
```

The gate is the rule, not a suggestion (CLAUDE.md rule 3): a commit that has not printed
`All checks passed.` is not ready.

### Rules every test follows

- **No network.** Extractors are tested against recorded or hand-built payloads through a
  fake HTTP layer (`monkeypatch` or an injected client). A test that needs the internet is a
  bug.
- **Synthetic data only.** There is no resume in JMIP since Milestone 4 (the synthetic
  "Jordan Rivera" resume left with the resume tests); posting fixtures stay invented or taken
  from public boards (CLAUDE.md rule 2).
- **No real data, no personal config.** `tests/conftest.py` empties `JMIP_PIPELINE_DATA_DIR`
  and `JMIP_EXTRACTOR_TARGETS_FILE`, so a developer's jmip-data clone or targets file can never
  change a result. A session fixture fails the run if any test writes into the real
  `data/private/`, which stays on the owner's laptop after the refocus.
- **Temporary storage.** Every pipeline test writes under `tmp_path`.
- **Deterministic.** Random sampling takes an explicit seed (label queue, stand-in samplers).
  Sampled-model tests inject a stand-in sampler and also run the real one when PyMC is
  installed.
- **A fixed bug gets a test.** Every owner-reported mismatch is fixed in config or code *and*
  gets a regression test that fails before the fix (see section 6).

### What the suite covers today

| Area | Test files | What they prove |
| --- | --- | --- |
| Foundation | `test_foundation.py` | Config loading and validation (`extra="forbid"`), storage, hashing, logging, checkpoints, retries |
| Extractors | `test_greenhouse_extractor.py`, `test_ats_extractors.py` (Lever, Ashby, Workday), `test_nextera_extractor.py`, `test_phenom_extractor.py`, `test_extractor_registry.py` | Each adapter maps its source payload onto the canonical `JobPosting` contract; config builds the right adapter |
| Collection | `test_candidate_quality.py`, `test_extraction_runner.py` | Round-robin queries, fetch deduplication, one failing target does not stop the run, Workday 429 skip-and-recover rules, the watchlist run budget (deadline, per-target time, throttled streak; see the risk row below), the market/watchlist split of the collection summary, Bronze keeps the raw payload and is idempotent |
| Silver | `test_processing_runner.py`, `test_normalizer.py` | Idempotent processing, changed content updates, a malformed Bronze record is isolated, cross-source duplicates marked; skills (including ambiguous R, C, Go), titles and families, locations, salary annualization |
| Lifecycle | `test_lifecycle.py` | Changed, missing, removed and reactivated transitions; a failed search never ages postings; entries from an earlier profile or query set are adopted and aged |
| Storage churn | `test_storage_churn.py` | Volatile fields leave the Bronze version hash alone (and the per-source `volatile_fields` config is pinned); legacy full-payload files count as the same version (found by name, or by re-hashing, skipping malformed files); the `_current.txt` pointer is never read as a snapshot and makes processing replay the current version last (A → B → A revert, identical mtimes); an unchanged fetch, processing and lifecycle rerun changes 0 Bronze and 0 Silver files; reprocessing keeps a removal; a stranded REMOVED Silver file is reactivated when observed; a removed posting still missing on later runs leaves Silver unchanged after the removal run |
| Requirement lines | `test_requirements.py` | Golden fixture test (`test_requirements_match_the_golden_output_on_fixtures`, 14 synthetic postings frozen at 24eb5d4); classification from `config/requirements.yaml` alone; `config/requirements.yaml` validation (limit, boilerplate patterns); the vocabulary builds from config |
| Labeling machinery | `test_labeling.py` | Generic seeded, stratified queue and the group-head check (only the current head is accepted, the head moves on and closes at target, target capped at the stratum size); `LabelStore` round trip, withdrawals and v1 lines read as drawer labels; snapshot manifests and SHA-256 edit detection; minimum-label rule and the population-weighted rate against a hand computation |
| Gold | `test_gold_summaries.py` | Every summary builds, Gold writes no posting mart (`current_opportunities`, removed 2026-12-04) or relevance folder, and no Gold output carries a scoring or relevance key (`rank`, `score`, `match_band`, `score_*`, `profile_name`, any key containing `relevance`); invalid Silver is isolated, empty Silver works, the build fingerprint is stable; watchlist postings stay out of the market summaries |
| Quality gateway | `test_candidate_quality.py` | Thresholds pass and fail as configured; missing collection evidence fails; skipped fetches stay out of the failure rate; the Bayesian gate reports and can decide |
| Bayesian | `test_bayesian.py` | R-hat and ESS match ArviZ, the diagnostics gate catches each kind of failure, Beta-Binomial and empirical-Bayes posteriors, quality verdicts and the employer breakdown, skill shrinkage |
| Cadence | `test_cadence.py` | Daily runs replayed as weekly and biweekly schedules give the right miss rates |
| Dashboard | `test_dashboard.py` | Market intelligence, Pipeline operations and health routes (health reads the Gold manifest); every retired route group (opportunities, tracking, candidate profile, reviews and versions, comparisons, requirement labels, the Labels views, B3) answers the JSON 404 (`test_removed_candidate_routes_return_the_json_404`, GET and POST); DNS-rebinding and cross-site write checks; the assets show only the two market views (Market intelligence and Pipeline operations, which has a Labels tab), asset version `?v=market-v30`; the retired `/api/labels*` routes still answer the JSON 404 while `/api/posting-labels` serves Part E; one smoke test over real Gold when it exists |
| Dashboard snapshot | `test_dashboard_snapshot_models.py` | The `snapshot.json` models round-trip the full and all-null fixtures; unknown fields, other schema versions, unordered intervals and out-of-range shares are rejected; the committed fixtures and JSON Schema under `dashboard/web/` match the models; `config/dashboard.yaml` needs a note for exactly each limits place |
| Web types | `npm run check` in `dashboard/web/` (`tsc --noEmit`), `src/snapshot.gen.test.ts` | **In place**: strict TypeScript with `noUncheckedIndexedAccess`; `src/snapshot.gen.ts` is regenerated in memory from `snapshot.schema.json` and any drift fails |
| Web pages and components | `dashboard/web/src/**/*.test.ts(x)` (Vitest, Testing Library) | **In place** (shell and all seven pages): every route renders with the full and the all-null fixture; the loader refuses another `schema_version`; formatters show a dash for a missing value; the header status rules, including the exact staleness limit; "i Limits" and "Show values" open and close by keyboard; a failing section stays in its own panel; every limits place used in the source has notes and every note in the snapshot is used by some page; no colour in any CSS or TSX file outside `theme.css`; the tab title, scroll and focus on a page change; an open tab turning amber; the fixture is served only by the dev and preview servers; chart blocks (`src/charts/`): positions and widths for known inputs, heat step boundaries, sort order, missing intervals and empty rows, the "Unknown" remainder, "Show values" rows equal to the data, heat text at 4.5:1 or better on every step; Overview (`src/pages/`): full fixture, empty fixture, each section null in turn, no median pay, and the heading sentences (ties, one family, empty lists); Skills: search, every column sorted both ways with missing values last (and from the keyboard), 20 rows and "Show all", the skill read from and written to the address, the unknown-skill fallback, families without an estimate, "posterior mean" named in family values, full and empty fixtures; the shared sortable table: search with "Show all", `aria-sort` values; Roles: "Not classified" marked and last, a missing level never called a level, title sorting and search; Employers: the sum of the ten largest stored shares, sorting and search, no watchlist label; Locations & pay: no city or region marked and last, other currencies unconverted, only the 12 largest places drawn with all in "Show values", pay by employer sorted, the reason it is withheld, never "stated onsite"; Pipeline: every status reason, a failed stage and check named in words, null run history, null verdict, unnamed boards counted, partial shares never rounded to 0% or 100%; Project: items grouped by status, an unknown label count shown as a dash |
| Web in a browser | `npm run e2e` (`dashboard/web/e2e/`, Playwright with Chromium, the built site served with the fixtures) | **In place**: all seven pages at 1440x900 and 390x844 with the full and the all-null data: no console or page error, no sideways scroll of the document (also with every panel open), h1 and the current nav link; with the full data the number of charts, tables and panel buttons per page, every chart with a drawn mark and every table with a row; no request to another origin; the pages reached by keyboard with a visible focus outline; "i Limits" closes with Escape; "Show values" opens; Skills search and `?skill=`; a snapshot 404 explains itself; a page reached from Overview starts at the top, titled and focused, and choosing a skill does neither; `dist/` holds no snapshot, source map or `sourceMappingURL`. Nothing compares screenshots: layout beyond these checks is reviewed by eye |
| Dashboard snapshot sections | `test_dashboard_snapshot_sections.py` | **In place** (section builders): each section's mapping from synthetic Gold; the market denominator is `market_records`; the Home lead sentence; top-N cuts; the green, amber, red and unknown status rules, the Feed stage, outputs of an earlier collection run shown as unknown, and red or amber needing a reason; only public targets and `watchlist#<hash>` boards are named; by-employer pay is left out when Gold pools currencies; missing or malformed input raises; the models reject naive times and non-finite numbers |
| Dashboard snapshot export | `test_dashboard_snapshot_export.py` | **In place** (design section 9): export from full synthetic Gold and from nothing; a broken input costs only the sections that read it, and a missing Home section turns the status red; every section null-safe; limits keys equal the limits places; watchlist names never appear (ops inputs, feed manifest, label log); issues and CLI errors quote no values read from files (only builder-written and file-not-found messages pass through; other errors show the type only); the CLI writes nothing when no section is built from Gold or the schema write fails; long tails stay under `max_snapshot_bytes` and a bigger snapshot fails; the CLI's files, summary and exit codes. Schema and fixture drift are checked in `test_dashboard_snapshot_models.py`. Web half: generated types in place (Web types row); every place used on a page has a note (Web pages row); the reverse, every note used, is in place too (`src/source.test.ts`) |
| Verify gate | `test_verify_project.py` | The retired-word check searches case-insensitively outside `docs/`, `README.md`, `CLAUDE.md` and `.gitignore`, and passes only when git grep finds nothing |

## 3. L2: the per-run quality gateway

Every collection run ends with `pipeline/data_quality.py` (`DataQualityGateway`), driven by
`config/data_quality.yaml`. Its report is `gold/data_quality/latest.json` in jmip-data; a failed
blocking metric makes `collect_candidates.py` exit nonzero, which fails the Actions run after
the data is saved. The owner can rerun it offline with `scripts/check_data_quality.py`.

Metrics are computed over **market records**: active postings that are not duplicate, expired
or removed.

| Metric | Threshold | Promise |
| --- | --- | --- |
| `minimum_records` | ≥ 50 | Completeness |
| `maximum_extraction_failure_rate` (per operation, skipped 429 fetches excluded) | ≤ 5% | Completeness |
| `require_collection_summary` | present | Completeness |
| `valid_title_coverage` | ≥ 99% | Cleanliness |
| `external_id_coverage` | ≥ 99% | Cleanliness |
| `source_url_coverage` | ≥ 98% | Cleanliness |
| `known_location_coverage` | ≥ 95% | Cleanliness |
| `known_country_coverage`: share whose `location.country_source` is `stated` or `matched` (not filled from `default_country`); the US market filter needs it | ≥ 85% (2026-11-28 snapshot replay: 0.90; 2026-12-01 Bronze replay with the office-list and Workday country fixes: 0.96, was 0.86; watchlist postings are not counted; revisit after the first census week) | Correctness of the US filter |
| `maximum_duplicate_share`: metric `duplicate_share` = current duplicates / (market records + current duplicates), where a current duplicate is a non-watchlist DUPLICATE record that the lifecycle did not supersede (`superseded_by` is None) and whose `duplicate_hash` matches a market record; history (superseded versions, cross-posts of closed postings) is left out, since duplicates are never active and counting every one made the share climb about a point every two days (6.3% on Dec 2 to 10.57% on Dec 11). Dec 11 Silver: 260 duplicates = 146 superseded + 42 whose original is closed + 72 current, so 72/2271 ≈ 0.032 | ≤ 10% (2026-11-28 snapshot replay: 0.045; revisit after the first census week) | Cleanliness |
| `capped_boards`: count of `capped_targets` in the latest collection summary (unavailable for summaries without the key) | reported, not blocking | Completeness |
| `description_coverage` (≥ 50 characters) | ≥ 95% | Completeness |
| `skill_coverage` (at least one skill found), over market records in a `technical_families` family (`skill_coverage_scope: technical` in `data_quality.yaml`; `all` counts every market record). Census boards list whole boards, and sales or operations postings rarely name skills: the 50-board dry run (2026-12-16) measured 0.48 over all market records and 0.78 over technical ones; the per-employer Bayesian groups use the same scope, and a non-blocking `skill_coverage_all_families` metric reports the all-records share beside it. The gate no longer sees matcher misses in non-technical families, and a family regression shrinks its denominator rather than its rate. `tests/test_candidate_quality.py`: `test_skill_coverage_counts_every_market_posting_when_scope_is_all`, `test_technical_skill_coverage_leaves_non_technical_families_out`, `test_technical_skill_coverage_fails_without_technical_postings` (a family of None counts as non-technical), `test_configured_skill_coverage_scope_is_technical` | ≥ 50% | Correctness of the skill matcher, roughly |
| `maximum_invalid_silver_rate` | ≤ 1% | Cleanliness |

When the gateway fails, fix collection or normalization first; lowering a threshold is a
reviewed YAML change with the reason in the commit body, never a quick fix.

## 4. L3: Bayesian checks

- **Quality gate posteriors (B1, in place).** Each coverage or failure rate gets a Beta
  posterior under a Jeffreys prior and a verdict from P(rate meets threshold): pass at ≥ 0.9,
  fail at ≤ 0.1, otherwise *uncertain*. Rates are also broken down by employer with an
  empirical-Bayes prior, naming the employers most likely below threshold. `mode: advisory`
  (default) reports them next to the rules; `mode: enforce` lets them decide coverage checks.
  This matters more after the refocus: with 150 to 300 boards, a small board can sit below a
  threshold by chance, and the posterior says whether it probably is.
- **Diagnostics gate (in place, every sampled model).** R-hat ≤ 1.01, bulk and tail ESS ≥ 400,
  zero divergences (`bayesian/diagnostics.py`, cross-checked against ArviZ in the tests). A fit
  that fails is reported with no numbers.
- **Model checks (required for B2, B4, B5; first run for B3, retired with the resume side).**
  `bayesian/evaluation.py` keeps PSIS-LOO model comparison against a simpler baseline, LOO
  Brier score and a reliability table with Beta-Binomial intervals per bin, and sensitivity
  fits at a weaker and a stronger prior. Each new model's design names its baseline, its
  posterior predictive check and its sensitivity fits before any code is written.
- **Advisory, always.** No Bayesian output changes a weight, threshold or taxonomy on its own;
  a person edits YAML (CLAUDE.md rule 7).

## 5. L4: sampled human labels (stated error rates)

Tests prove the code does what we wrote. Labels prove that what we wrote matches reality.

**Retired (2026-12-03):** the requirement-line queue and Scorecard (Phase 7.1 and 7.2) judged
the resume comparison, so they left `master` with it (tag `v1.0-candidate-workflow`). Their
method carries over unchanged: a seeded, stratified random sample, labels accepted only for
the current group head and stored with `sampled=True`, Beta-Binomial agreement per group, a
population-weighted overall interval, a replay of the current model over every labeled item,
and snapshots that freeze the log with a SHA-256 so a reported number can be reproduced.

**In place:** the item-agnostic machinery lives in the `labeling/` package: the `LabelItem`
protocol (`key()`, `group()`), the schema v2 `LabelRecord` header and append-only `LabelStore`,
the seeded queue with its head check (`build_queue`, `is_queue_head`), weighted rates, and
`create_snapshot`. `tests/test_labeling.py` runs them on a toy posting item: only the group
head is accepted, the store round-trips labels and withdrawals and skips a torn last line,
schema v1 lines read as drawer labels, and a snapshot manifest verifies and stops verifying
after an edit.

**In place (refocus Part E, 2026-12-15):** a posting item and record type on the same package
(`labeling/postings.py`), the scorecard (`labeling/posting_scorecard.py`), `config/labels.yaml`,
the label API and a Labels tab under Pipeline operations, and `scripts/posting_labels.py`
(`scorecard`, `queue`, `snapshot`). Tests: `tests/test_posting_labels.py`
(`test_population_keeps_only_active_us_market_non_watchlist_postings`,
`test_item_group_is_family_by_source`, `test_wrong_family_needs_a_known_correct_family`,
`test_label_round_trips_through_the_store`, `test_model_versions_change_when_skills_config_changes`,
`test_correct_country_is_capped_at_80_characters`,
`test_cli_scorecard_on_synthetic_log` (no titles or company names in the CLI output, replay
rows included), `test_snapshot_details_hold_no_titles` (strata populations, model versions
and the family numbers in the manifest),
`test_snapshot_of_missing_or_empty_log_fails_and_writes_nothing`),
`tests/test_posting_scorecard.py` (`test_family_accuracy_matches_hand_computation`,
`test_unsampled_labels_do_not_count`, `test_stratum_gone_from_pool_is_reported_not_weighted`,
`test_replay_reports_fixed_and_regressed_families`, `test_publish_ready_needs_lower_bound_at_least_090`,
`test_publish_not_ready_when_one_strong_stratum_covers_little_of_the_pool`,
`test_publish_gate_is_reachable_at_the_configured_target`,
`test_publish_gate_is_out_of_reach_with_one_label_per_stratum`,
`test_coverage_is_the_share_of_the_real_pool`),
`tests/test_posting_labels_api.py` (`test_label_for_non_head_is_rejected`,
`test_label_fields_come_from_the_server_item`, `test_cross_origin_label_post_is_rejected`,
`test_withdraw_reopens_the_item`, `test_watchlist_posting_is_never_served`),
`tests/test_foundation.py` (`test_labels_config_loads_and_rejects_unknown_keys`,
`test_labels_dir_rebases_to_pipeline_data_dir`), `tests/test_dashboard.py` (asset version)
and `tests/test_sync_data.py` (`test_uncommitted_labels_refuse_the_reset`,
`test_unpushed_local_commit_refuses_the_reset`, `test_clean_clone_is_reset_to_origin`:
`scripts/sync_data.py` refuses to reset a jmip-data clone whose `labels/` has uncommitted
changes or that has commits not on `origin/<branch>`).

| Question per sampled posting | Metric | First target |
| --- | --- | --- |
| Is the role family right? | Family accuracy per family and overall, 90% interval | Overall lower bound ≥ 0.90 before the first weekly skill view is published |
| Is the seniority right? | Seniority accuracy | Reported, no target until the first estimate |
| Is each extracted skill really asked for? | Skill precision | Reported per top skill |
| Was an obvious skill missed? (free text) | Skill recall, rough | Misses become `skills.yaml` changes |
| Is this a US posting? | Country accuracy | Needed because the market filter is US only |

Rules that keep the estimate honest:

- Only queue labels count toward accuracy; labels from postings someone chose to open are
  counted separately.
- Strata are `family × source`, with `target_per_group` (10) from `config/labels.yaml`; a
  stratum smaller than the target is labeled completely. A label keeps its label-time
  family as its stratum; after a `titles.yaml` change its posting may move to another
  stratum (the model-versions block shows which labels predate the change).
- How many labels: the queue serves the least-complete stratum first, so an estimate
  appears as soon as strata have labels, but the population-weighted interval stays wide and
  prior-dominated until most strata have several labels. With every label correct, 5 per
  stratum tops out near a 0.87 lower bound, so the target is 10; the publish rule becomes
  reachable around the full target, about 500 labels on 2026-12-14 data (about 80 strata;
  the total is below 80 × 10 because strata smaller than 10 are capped at their population).
- Coverage is always the share of the real pool: overall family, seniority and country
  rates count unlabeled strata in the denominator, and a family's own rate uses that
  family's strata.
- Population rule: active, non-duplicate, non-expired, non-removed, non-watchlist Silver
  postings that `is_us_market` accepts, in every family (including `other`), so a technical
  posting filed under the wrong family is still drawn. Country accuracy therefore measures
  precision (how often a posting we call US is US); missed US postings are out of scope.
- Publish rule: the scorecard reports `publish_ready` only when the overall family lower
  bound is at least 0.90 **and** the labeled strata cover at least 95% of the pool, so one
  strong stratum cannot carry the estimate (`publish` in `config/labels.yaml`).
- Builder's calls (plan 2026-12-15): item key `(job_id,)`, group `(family, source)`, a
  missing family reads as the fallback family; the log is `<labels_dir>/postings.jsonl`,
  rebased into jmip-data and committed and pushed there (`sync_data.py` refuses to reset
  over unpushed labels); seed 20261215 and 10 labels per stratum; each
  label stores `titles_version`, `locations_version` and a `skills_sha` (skills.yaml has no
  version field); only queue labels exist (head check under the log lock); the replay
  reclassifies the stored title (family and seniority only) and is in-sample.
- A fix tuned on labeled postings is checked by the replay, but the replay is in-sample. After
  a round of fixes, a fresh small queue round on the new model gives the held-out number.
- The scorecard always shows the model version (titles/skills config version) each label was
  made under.

## 6. Correctness checks by stage

| Stage | Check | Status |
| --- | --- | --- |
| Extract | Contract test per adapter: recorded payload → expected `JobPosting` fields | In place |
| Extract | Census mode: one `search_jobs("")` call per Greenhouse/Lever/Ashby board selects every reference up to the cap, with no round-robin; queried sources keep today's path | In place: `test_census_target_searches_once_with_empty_query_and_fetches_every_reference`, `test_queried_target_keeps_query_search_and_is_never_capped`, `test_empty_census_board_succeeds_with_zero_references` |
| Extract | `collection_mode` and `cohort` set on every Silver posting | `cohort` and `watchlist` in place: processing stamps both from the routed target (`test_watchlist_entry_matching_public_board_collects_once`, `test_watchlist_only_target_stamps_watchlist_cohort`), neither enters `content_hash` or the semantic signature, and old Silver reads with the defaults (`test_new_metadata_fields_default_for_old_silver`); `collection_mode` in place too: processing stamps it from the routed source (`test_collection_mode_follows_the_routed_source`) and `test_new_metadata_does_not_count_as_update` shows old Silver rewrites once with `silver_updated == 0` |
| Normalize | Taxonomy tests for skills, titles, families, locations, salary | In place |
| Normalize | Country source and canonical country: `location.country_source` is `stated` (source field, canonicalized through `country_aliases` in `config/locations.yaml`, so "US"/"USA"/"us" → "United States", "GB" → "United Kingdom"), `matched` (a country name or dotted form as a whole phrase in the raw text, a letter code only as a whole uppercase token such as "Austin, US" or "Remote - US", or a "City, ST" US state / Canadian province code; a code that is also a country code or a foreign state, such as "Berlin, DE", "Tel Aviv, IL" or "Chennai, TN", counts only when listed in `subdivision_preferred` (CA) or the pair is in `major_markets` ("Chicago, IL")), `default` (`default_country`) or none. State codes are never read as countries ("San Francisco, CA" is not Canada), "Bus Station" does not match "US", "New Mexico" is not Mexico. `processors.market.is_us_market` needs a stated or matched "United States"; `scripts/check_board.py` counts US postings with it. Neither field enters `content_hash` or the semantic signature | In place: `tests/test_normalizer.py` (`test_stated_country_is_canonicalized_through_aliases`, `test_country_found_in_raw_text_is_matched`, `test_codes_inside_words_or_in_lowercase_text_do_not_match`, `test_review_focus_3_lagos_is_not_us_market`, `test_ambiguous_region_codes_do_not_match_a_country`, `test_preferred_and_configured_market_region_codes_still_match`, `test_country_source_stays_out_of_content_and_duplicate_hashes`), `tests/test_check_board.py::test_default_country_is_not_counted_as_us` |
| Normalize | Country from source evidence (2026-12-02, after collection run #44 failed the gate at 71% known country): Workday reads its `country.descriptor` as a stated country when `locationCountry` is absent; Greenhouse keeps each office's location (else name) in `location.office_locations` (not hashed, not in the feed), and when the location text names no country ("Hybrid", "Distributed", "In-Office") the country is `matched` from the offices only if every office resolves to the same country; offices in several countries, or one that resolves to none, leave it unknown (null, or `default` when the text names a city). `onsite_keywords` (`in-office`, `on-site`, ...) are workplace words, matched on word boundaries, so "In-Office" is not a city; separator-only leftovers ("Distributed; Hybrid") are workplace words. On the 2026-12-01 jmip-data Bronze replay: known country 85.98% → 96.03% of 706 active postings, no `job_id`/`content_hash`/`duplicate_hash` changed, and no stated or matched country changed value (only defaulted ones were corrected, e.g. 4 defaulted "United States" Workday postings are India) | In place: `tests/test_normalizer.py` (`test_country_comes_from_office_list_when_text_names_none`, `test_ambiguous_or_missing_office_evidence_leaves_country_null`, `test_raw_text_country_wins_over_disagreeing_offices`, `test_onsite_words_are_workplace_words_not_places`, `test_onsite_word_inside_a_place_name_is_kept`, `test_places_ending_in_onsite_lookalikes_keep_their_city`, `test_separator_only_leftovers_are_workplace_words`, `test_office_locations_do_not_change_identity_hashes`), `tests/test_greenhouse_extractor.py` (`test_parse_job_collects_office_locations_in_order_without_duplicates`, `test_office_locations_do_not_change_identity_hashes`), `tests/test_ats_extractors.py` (`test_workday_reads_country_from_descriptor_object`, `test_workday_location_country_wins_and_empty_descriptor_is_ignored`) |
| Normalize | New families (`data_analytics`, `security`, `infrastructure`, and the non-technical coarse families) each get positive and negative title examples; `other` share on a real snapshot reported in the PR (was 35%) | In place: `tests/test_title_families.py` parametrizes positive and negative titles per family |
| Normalize | `technical_families` in `config/collection.yaml` matches the families in `titles.yaml` (validator) | In place: `test_technical_families_exist_in_titles` (shipped config passes, unknown family raises) |
| Requirements | Line finding and kind classification run from `processors/requirements.py` and `config/requirements.yaml` alone (`test_requirements.py`); automated: `test_requirements_match_the_golden_output_on_fixtures` checks the posting-side code and vocabulary against output of the pre-lift code frozen at 24eb5d4 on 14 synthetic postings (`tests/support/requirement_fixtures.py`, `requirement_golden.json`), so retiring the comparison (Milestone 4) changed no classification. Separately, a one-off laptop sanity check found byte-identical output before and after the move on 48 real postings (not in the suite) | In place (Part A2) |
| Gold | Market summaries count only active, US, technical-family, non-watchlist postings; a fixture with one of each excluded kind proves it | Watchlist half in place (2026-12-02): the five market summaries (skills incl. Bayesian skill shares, titles, employers, locations, salaries) leave out `metadata.watchlist` postings, while the feed keeps them; the manifest reports `market_records` and `excluded_watchlist` (`tests/test_gold_summaries.py::test_watchlist_postings_stay_out_of_market_summaries`). Dead-board half in place (2026-12-16): a confirmed dead board's postings (`dead_since`, not revived) leave all five summaries by target and the manifest counts them as `excluded_dead_board` (`tests/test_gold_summaries.py::test_dead_board_postings_leave_every_market_summary`). US and technical-family filtering Planned (Part B/F) |
| Gate | Watchlist postings leave every Silver coverage metric (coverage rates, duplicate share, salary coverage, minimum records, Bayesian per-employer groups); the invalid-Silver rate still counts them (an invalid file has no readable metadata); the collection extraction-failure rate counts market targets only (`market_operations`, old summaries fall back to the top-level rate) and the watchlist rate is reported as `watchlist_extraction_failure_rate`, not blocking (`tests/test_census_collection.py::test_watchlist_only_failures_stay_out_of_the_market_failure_rate`, `test_market_failures_still_fail_the_market_rate`); the report gives `excluded_watchlist`, the active non-duplicate watchlist postings, like Gold | In place (2026-12-02): `tests/test_candidate_quality.py::test_watchlist_postings_leave_the_quality_gate`; the feed still writes them (`tests/test_feed.py::test_watchlist_postings_are_still_written_to_the_feed`) |
| Gold | `skills/weekly.json`: hand-computed counts and shares on a small synthetic panel | Planned (Part F) |
| Feed | Every line validates against `gold/feed/schema.json` (a null `country` and `country_source` included); `manifest.json` row count equals the lines written; one line per `posting_key`, files sorted by `posting_key`; no field outside the public list; `country_source` on every line with a country | In place (Task 11c): `tests/test_feed.py` (`test_every_line_validates_against_schema`, `test_null_country_validates`, `test_manifest_row_count_matches_lines`, `test_one_line_per_posting_key`, `test_lines_sorted_by_posting_key`, `test_posting_key_format`, `test_same_external_id_on_two_targets_gives_two_keys`, `test_unkeyed_posting_is_counted_not_written`, `test_feed_has_only_public_fields`, `test_country_source_on_every_line_with_a_country`, `test_inactive_and_superseded_postings_are_left_out`, `test_removed_target_file_is_deleted`, `test_unchanged_run_rewrites_no_feed_file`). Lines are validated with `jsonschema` (dev extra) against the `schema.json` the build wrote. A colliding key keeps the newest record (highest `job_id` on a tie) with the earliest `first_seen_at` (`test_first_seen_is_earliest_across_colliding_active_records`, `test_equal_updated_at_keeps_the_highest_job_id`); an unsafe target name is a failure, never a file (`test_unsafe_target_name_is_a_failure_not_a_file`). Fail closed: a target with any posting that fails to become a line keeps its published file untouched, and an empty Silver deletes nothing (`test_target_with_a_failed_posting_keeps_its_file`, `test_target_whose_only_posting_fails_keeps_its_file`, `test_no_silver_postings_never_deletes_published_files`); the requirement `kind` is one type shared with `processors/requirements.py` (`test_requirement_kind_is_shared_with_the_feed_line`), so mypy flags a new kind as a feed change. Feed 1.2 (dead-board rule): every manifest target carries `board_state` (`ok`, `stale`, `suspicious`, `dead_candidate`, `dead`, or null for a target no longer configured); a dead board's file is deleted while its manifest entry stays, the no-Silver guard still deletes nothing, and a revived board's lines return with their original `first_seen_at` (`test_every_manifest_target_carries_board_state`, `test_dead_board_file_is_deleted_and_manifest_entry_stays`, `test_dead_board_keeps_the_no_silver_guard`, `test_revived_board_lines_return_with_original_first_seen`) |
| Feed contract | `feed_version` is a `"MAJOR.MINOR"` string (`"1.0"` first) in `manifest.json` and `schema.json`; `schema.json` is copied byte for byte from the committed `config/feed/schema-<feed_version>.json` (LF kept by `.gitattributes`), never generated on the CI runner, and a test fails when the schema generated from `FeedLine` no longer equals that file, which forces the version decision in review; `schema_hash` equals `sha256:` + the hex SHA-256 of `schema.json`'s bytes, and the schema is serialized deterministically; `generated_at` uses the `Z` form of the line timestamps; the top `CHANGELOG.md` entry names the current version; a new target adds a file without a version change. The MAJOR/MINOR rule and expand-then-contract retention are in design section 9 ("Feed contract v1.0") and are checked at review (section 9 below) | In place (Task 11c): `tests/test_feed.py` (`test_feed_version_is_major_minor_string`, `test_schema_hash_matches_schema_file_bytes`, `test_schema_bytes_are_deterministic`, `test_committed_schema_matches_the_line_model`, `test_missing_committed_schema_is_a_failure`, `test_changelog_top_entry_matches_feed_version`, `test_new_target_adds_a_file_without_version_change`, `test_earlier_schema_files_are_byte_identical` (SHA-256 pins of `schema-1.0.json` and `schema-1.1.json`), `test_manifest_only_versions_keep_the_line_schema` (1.1 and 1.2 changed the manifest only: 1.2 added each target's `board_state`, so `schema-1.2.json` differs from 1.1 only in its `feed_version`); `generated_at` in `test_unchanged_run_rewrites_no_feed_file`) |
| Stable posting id | A posting whose title or location text changes keeps one active Silver record and one feed line with the same `posting_key` and its original `first_seen_at`, also on Workday and NextEra, whose references embed the title and location slug (the entry with the same external id is moved onto the new reference when it is that target's only entry with that id and its own reference was not seen in the run, so a requisition listed in several locations at once stays one entry per location); the superseded record is marked `duplicate`, not `removed`, and a replayed superseded record never owns a `duplicate_hash`; the first-run repair retires existing duplicates (47 active records sharing a URL on 2026-11-28 drop to 0) and a second run changes nothing | In place: feed (Task 11c) `tests/test_feed.py::test_edited_posting_keeps_key_and_first_seen_in_feed`; Silver and the lifecycle (Task 11a): `tests/test_lifecycle.py` (`test_retitled_posting_keeps_one_active_record`, `test_relocated_posting_keeps_one_active_record`, `test_superseded_record_marked_duplicate_not_removed`, `test_edited_posting_keeps_original_first_seen_at`, `test_repair_retires_existing_duplicates`, `test_edit_then_close_leaves_no_active_record`, `test_repair_keeps_a_removed_record_removed`, `test_reverted_edit_reactivates_original_record`, `test_repair_is_idempotent`, `test_failed_target_is_never_repaired`, `test_orphan_check_never_matches_another_target`, `test_cross_source_duplicate_is_still_skipped`, `test_workday_retitle_with_new_reference_keeps_one_active_record`, `test_workday_relocation_with_new_reference_keeps_one_active_record`, `test_workday_requisition_listed_in_two_locations_stays_two_entries`, `test_workday_edit_then_close_leaves_no_active_record`), `tests/test_storage_churn.py` (`test_reprocessing_keeps_superseded_record_inactive`, `test_target_stamp_does_not_count_as_update`, `test_replayed_superseded_record_never_owns_a_duplicate_hash`). The real-snapshot count (47 → 0) is reported in the PR |
| Salary as posted | Silver keeps `posted_min_amount`, `posted_max_amount`, `posted_pay_period` next to the annualized amounts (hourly and monthly examples); the new fields do not count as an update; a feed line with no stated salary has all seven salary fields null (no `USD`, no `yearly`) | Silver half in place (Task 11b): `test_hourly_salary_keeps_posted_amounts_and_period`, `test_monthly_salary_keeps_posted_amounts`, `test_salary_without_period_has_null_posted_period`, `test_no_salary_has_null_posted_fields` (`tests/test_normalizer.py`), `test_posted_salary_fields_do_not_count_as_update` (`tests/test_storage_churn.py`). Feed half in place (Task 11c): `test_no_salary_line_has_null_currency_and_period`, `test_posted_salary_fields_in_lines` (`tests/test_feed.py`) |
| Watchlist-only queries | Queries from jmip-data `config/watchlist.yaml` run only on watchlist-only targets on queried sources, never on a public board that is also watchlisted; they share the queried cap; a `--query-name` subset run skips them; their postings stay out of market summaries | In place (Task 11d) for collection: `tests/test_census_collection.py::test_watchlist_queries_run_only_on_watchlist_only_targets`, `test_shared_public_board_never_gets_watchlist_queries`, `test_watchlist_queries_skip_census_sources`, `test_watchlist_queries_share_the_queried_cap`, `test_full_scope_reported_for_complete_query_runs`, `test_query_subset_run_is_not_full_scope` (also: a subset run searches no watchlist query); `tests/test_lifecycle.py::test_changed_watchlist_queries_still_age_old_entries` and `test_subset_run_never_ages_entries_of_a_full_scope_run`; `tests/test_extractor_registry.py::test_watchlist_queries_parse_and_reject_targets_field`, `test_watchlist_query_name_clash_is_rejected`; `tests/test_board_health.py::test_watchlist_queries_are_never_named_in_logs`. Their postings are stamped `cohort: watchlist`, `watchlist: true` (`test_watchlist_query_postings_carry_watchlist_cohort`); Gold market summaries and the gate exclude them (Gold and Gate rows above) |
| Models | Diagnostics gate, LOO, sensitivity (section 4) | Diagnostics gate and `bayesian/evaluation.py` in place; required for B2, B4, B5 (first used by the retired B3) |

**When the owner reports a wrong result:** reproduce it on a synthetic fixture, find the
cause, fix it in config first (code only if config cannot express it), add the regression test,
then sanity-check on real data (counts by family/kind/status before and after) and put those
counts in the PR body.

## 7. Completeness checks

| Risk | Check | Status |
| --- | --- | --- |
| A source fails quietly | Extraction failure rate ≤ 5% per operation; one dead board does not fail the run but is counted | In place |
| Rate limits hide postings | Workday: skip a target after repeated 429s, report the skips, keep them out of the failure rate; for watchlist-only targets also the throttled-request streak and time budget (next row) | In place |
| A throttling watchlist board times out the run | `watchlist_budget` in `config/collection.yaml`: watchlist-only targets run after every market target, census (one-request) watchlist boards before queried ones, each group rotated by run date (`test_census_watchlist_targets_run_before_queried_watchlist_targets`); past `stop_after_minutes` (95) none starts (`skipped: budget`, listed under `budget_skipped_targets`, not attempted, not failed, no board-health result), and a running one stops searching and fetching after `target_minutes` (10) or `throttled_request_limit` (4) requests in a row that needed a 429 retry (`budget_stop` on the target; cut searches are `skipped`, so lifecycle does not age it). The same budget is also checked before every HTTP attempt and before every retry wait (`request_stop` on the extractor, set only for watchlist-only targets), so a paginated Workday search or a slow 429 retry stops mid-request: the cut search or fetch, and the rest, are `skipped` (`BudgetStopped`), never failed, and a census listing cut this way makes the target `skipped: budget`. Every retry wait, for every target, is capped at `max_retry_wait_seconds` (60) in `config/settings.yaml`, whatever `Retry-After` asks. Market targets are never cut. `tests/test_census_collection.py`: `test_request_level_budget_stops_a_watchlist_search_between_pages`, `test_request_level_budget_never_stops_a_market_target`, `test_fetch_cut_mid_retry_is_skipped_not_failed`, `test_watchlist_target_past_the_run_deadline_is_skipped_not_failed`, `test_target_budget_cuts_remaining_searches`, `test_target_budget_cuts_remaining_fetches_and_keeps_fetched_postings`, `test_throttled_streak_stops_a_watchlist_target_but_not_a_market_target`, `test_lifecycle_does_not_age_a_watchlist_target_whose_searches_were_cut`; `tests/test_ats_extractors.py`: `test_throttled_streak_counts_requests_that_needed_a_429_retry`, `test_request_stop_is_checked_before_every_attempt_and_retry_wait`, `test_budget_stopped_fetch_is_skipped_not_failed`, `test_large_retry_after_is_capped_at_the_configured_wait`; `tests/test_greenhouse_extractor.py`: `test_large_retry_after_is_capped`, `test_request_stop_cuts_a_greenhouse_retry_before_its_wait`; `tests/test_dashboard.py`: `test_operations_status_ignores_watchlist_only_target_failures`, `test_operations_targets_carry_their_outcome` | In place |
| A failed run removes live postings | Lifecycle ages a posting only when its target's search succeeded; removal needs `missing_runs_before_removed` straight misses | In place |
| A renamed profile or query set orphans tracked postings | Complete evidence for a target adopts its entries recorded under another profile (census: every entry of the target) into the current profile and scope, so they age and are removed; a narrower queried run in the same profile ages only its own scope. `tests/test_lifecycle.py`: `test_census_runs_under_a_new_profile_remove_an_old_profile_entry`, `test_queried_runs_with_new_queries_age_old_profile_entries`, `test_narrow_queried_run_in_the_same_profile_ages_only_its_own_scope`, `test_failed_search_under_a_new_profile_never_ages_old_entries` | In place (final review 1) |
| The schedule misses postings | `cadence_report.py` replays daily runs as weekly and biweekly and reports the miss rate | In place |
| A board is larger than the cap | Census cap (2,000 per board per run) appears in the run summary | In place: `test_census_board_over_the_cap_keeps_first_references_by_sort_and_reports_capped` (target `capped`, run `capped_targets`) and `test_configured_census_cap_is_2000` |
| A board dies | The dead-board rule (`docs/design/2026-12-15-dead-board-rule.md`, thresholds in `board_status` in `config/collection.yaml`). `gold/collection/board_health.json` (the laptop run keeps `collection/local/board_health.json`) keeps each target's dates and its streaks of failed-or-empty and 404 runs; every attempt updates them; a skipped run (budget, throttle, waiting for a probe) records nothing, and so does a target the watchlist budget stopped before any search or listing answered, while a target cut after its searches answered is a normal success (empty when it found nothing). Entries from before this change start their 14-day and 7-day clocks at their first run after deploy. States, first match wins: `dead` (a person set `dead_since`, not revived), `dead_candidate` (14 days since the last successful collect, or 3 straight 404 runs), `suspicious` (answers with 0 postings for 7+ days), `stale` (3 straight failed or empty attempts), `ok`. A dead candidate is listed, never dropped on its own: a 14-day candidate keeps being collected in full, a 404 candidate is probed weekly, and both stay in the feed until a person confirms with `dead_since` (on or after the board's `last_nonempty_on`, else it counts as revived at once; a `dead_since` on a watchlist entry that shares a public board's route is ignored, the public target wins); a confirmed dead board or a 404 candidate is probed every 7 days (census boards with their listing, queried boards with their first query only, after the other market targets) and is `skipped: disabled` in between (not a failure, outside the failure rate; a failed weekly probe does count as one failed operation in the extraction failure rate); a probe with postings revives it; a new `added_on` starts a fresh record, and readers (Gold, the feed, `scripts/board_status.py`) treat the old entry as fresh without writing. The collection run stops on a malformed board health file (errors name entries by position, never by target); Gold, the feed and the reports read it as empty with a WARNING and no names, so `dead_since` boards stay out; Gold's `input_fingerprint` includes the dead targets. Each run summary has a `board_states` block (counts, names per state, `revived`; watchlist boards as `watchlist#<hash>`, mapped to the employer through the private jmip-data `config/watchlist.yaml` and board health file), Pipeline operations merges the GitHub and laptop blocks into a Board health panel with an "awaiting confirmation" list, and `scripts/board_status.py` prints every target's state as JSON. `tests/test_board_health.py`: `test_three_failed_runs_make_a_board_stale`, `test_three_empty_runs_make_a_board_stale`, `test_a_skipped_run_neither_extends_nor_resets_a_streak`, `test_seven_days_of_empty_answers_make_a_board_suspicious_not_dead`, `test_fourteen_days_without_success_make_a_dead_candidate`, `test_three_404_runs_make_a_dead_candidate`, `test_success_with_postings_returns_to_ok`, `test_dead_since_makes_a_board_dead_until_it_revives`, `test_readded_board_starts_fresh`, `test_old_board_health_file_loads_and_migrates`, `test_board_skipped_after_three_404s_until_its_probe_day`, `test_non_404_failures_do_not_count_toward_disabling`, `test_run_summary_lists_board_states`, `test_unconfirmed_dead_candidate_is_still_collected_in_full`, `test_confirmed_dead_board_is_probed_only_on_probe_days`, `test_404_candidate_is_probed_weekly`, `test_probe_with_postings_revives_the_board`, `test_watchlist_probe_is_named_only_by_hash`, `test_configured_board_states_merge_the_github_and_local_files`, `test_readers_treat_a_readded_board_as_fresh`, `test_board_health_load_rejects_malformed_entries_without_naming_them`, `test_board_health_load_rejects_bad_json_and_non_mappings`; `tests/test_feed.py::test_malformed_board_health_file_leaves_gold_and_feed_running`; `tests/test_gold_summaries.py::test_fingerprint_changes_when_a_board_dies`; `tests/test_census_collection.py`: `test_queried_probe_runs_one_query_only`, `test_probe_only_market_targets_run_after_other_market_targets`, `test_budget_stop_before_any_answer_records_nothing`, `test_budget_stop_after_answers_counts_as_success`, `test_local_cli_summary_keeps_board_states_as_log_names`; config: `tests/test_foundation.py::test_board_status_thresholds_are_validated`, `tests/test_extractor_registry.py` (`test_dead_since_in_the_future_is_rejected`, `test_dead_since_future_check_uses_the_utc_date`, `test_dead_reason_needs_dead_since`); surfacing: `tests/test_dashboard.py::test_operations_show_board_states_and_awaiting_confirmation`, `tests/test_board_status_cli.py::test_board_status_cli_lists_states_and_hides_watchlist_names` | In place (2026-12-16) |
| Workday watchlist boards are throttled on GitHub runners | Watchlist-only Workday targets (`local_collection.sources` in `config/collection.yaml`) are collected by the laptop task (`scripts/collect_local.ps1`, `collect_candidates.py --local`), not the GitHub run. The GitHub run leaves them out and lists them as `local_targets` (`watchlist#<hash>` names). `tests/test_census_collection.py`: `test_github_run_skips_local_targets_and_lists_them`, `test_local_targets_named_with_target_are_left_out_not_an_error`, `test_empty_local_sources_make_nothing_local`, `test_local_collection_config_defaults_and_rejects_unknown_keys` | In place |
| The laptop run collides with the GitHub run's push | Local mode writes only Bronze, checkpoints and `gold/collection/local/*`, asserted by listing the files written; it applies no watchlist run budget but keeps the throttled streak and its own run-time cap, whose cut targets run first next time; a non-local `--target` is an error. The script stops without committing if `git status --porcelain` shows any other path, and refuses `..\jmip-data` or a folder that is not a clone of `-Remote`. `tests/test_census_collection.py`: `test_local_mode_collects_only_local_targets`, `test_local_mode_rejects_a_non_local_target`, `test_local_mode_is_not_cut_by_the_clock`, `test_local_mode_still_stops_on_throttled_streak`, `test_local_run_writes_only_under_collection_local`, `test_local_cli_parses_flag_and_skips_downstream`, `test_local_mode_extractors_use_the_local_request_rate` (10/min = 6 s apart; the summary records `request_rate_per_minute`), `test_local_mode_without_a_local_rate_keeps_the_source_rate`, `test_market_run_keeps_the_source_rate_and_has_no_request_rate`, `test_local_request_rate_must_be_positive`, `test_local_cli_summary_keeps_the_request_rate`, `test_local_throttle_stop_waits_before_the_next_target` (one 600 s wait, before the second target; the summary counts `throttle_cooldowns`), `test_local_throttle_stop_of_the_last_target_does_not_wait`, `test_local_throttle_cooldown_of_zero_never_waits`, `test_market_run_never_waits_after_a_throttled_watchlist_target`, `test_local_targets_that_finish_normally_never_wait`, `test_local_throttle_cooldown_config_loads_and_rejects_negative`, `test_local_cli_summary_keeps_the_throttle_cooldowns`, `test_local_cli_prints_labels_not_watchlist_names` (the `--local` console summary, which the laptop transcript records, names no raw watchlist target and lists no references); run-time cap (`local_collection.stop_after_minutes`): `test_local_cap_stops_the_running_target_and_skips_the_rest`, `test_local_cap_lets_a_finished_target_stand_and_cuts_the_next`, `test_local_run_under_the_cap_defers_nothing`, `test_local_run_without_a_cap_is_never_cut`, `test_targets_the_cap_cut_run_first_next_time`, `test_deferred_names_no_longer_selected_are_ignored`, `test_missing_or_older_local_summary_keeps_the_order`, `test_cooldown_is_skipped_when_the_cap_would_pass_during_it`, `test_cooldown_waits_when_the_cap_leaves_room_after_it`, `test_a_subset_run_keeps_earlier_deferred_targets_it_did_not_select`, `test_a_throttle_streak_reached_at_the_cap_counts_as_the_cap`, `test_market_run_ignores_the_local_cap_and_has_no_local_keys`, `test_local_cap_config_loads_and_rejects_non_positive`, `test_local_cli_prints_deferred_targets_as_labels`; `tests/test_collect_local_script.py` (script text checks, incl. `test_script_warns_but_does_not_fail_off_master`, the stall guard `test_script_guards_a_stalled_collection_by_the_wall_clock`, `test_guard_sits_between_the_run_cap_and_the_task_limit` and `test_script_writes_a_step_log_and_git_never_prompts`, `test_a_stopped_collection_drops_cut_short_json_before_committing`, `test_git_network_calls_give_up_on_a_dead_connection`; a `pwsh` parse check runs only where PowerShell is installed) | In place |
| Local evidence ages postings twice, or never | The next GitHub run processes a pending local summary and applies it to lifecycle once (`last_local_collection_run_id`); a second run with the same `run_id` changes nothing; a summary naming an unconfigured target is applied without it. `tests/test_census_collection.py`: `test_normal_run_applies_a_pending_local_summary_once`, `test_a_local_miss_ages_the_posting_exactly_once`, `test_a_local_lifecycle_crash_fails_the_run_but_still_builds_the_feed`, `test_local_summary_naming_an_unconfigured_target_is_applied_without_it`, `test_saved_local_summary_flows_through_lifecycle_and_feed_once` (a real local run's saved summary, applied once, reaches the feed manifest), `test_an_unusable_local_summary_is_skipped_with_a_warning` (unreadable or non-local file: WARNING with the Gold key only); `tests/test_lifecycle.py`: `test_local_run_tracks_its_own_run_id_and_keeps_the_github_latest`, `test_pending_local_summary_is_returned_until_applied`, `test_state_without_the_local_run_id_still_loads`, `test_older_local_evidence_on_a_newer_record_keeps_created_before_updated`, `test_older_local_evidence_reactivating_a_newer_record_keeps_created_before_updated`, `test_older_evidence_removing_a_newer_record_keeps_created_before_updated`, `test_market_evidence_keeps_the_record_created_at` (lifecycle evidence older than a record moves `created_at` back, never leaving `updated_at` before it); `tests/test_processing_runner.py`: `test_silver_record_updated_before_created_is_healed_on_load` (a Silver file already written out of order is repaired and saved on load, even when its Bronze is not replayed) | In place |
| The agent cannot tell a local board was collected | The feed manifest takes a local target's `last_run_outcome` and `last_successful_run` from `collection/local/latest.json`; the feed contract did not change for it. `tests/test_feed.py`: `test_local_target_outcome_and_last_run_come_from_the_local_summary`, `test_failed_local_run_keeps_previous_last_successful_run`, `test_local_summary_wins_for_a_target_in_both`, `test_manifest_without_local_summary_is_unchanged`, `test_configured_feed_reads_local_summary` | In place |
| A dead board's postings stay current | A board's postings stay ACTIVE in Silver while it gives no evidence, because the lifecycle ages a target only on a successful search. Once a person confirms the board dead (`dead_since`), Gold leaves its postings out of the market summaries (`excluded_dead_board` in the manifest) and the feed deletes its file while its manifest entry stays with `board_state: dead`; Silver is not rewritten, so B4 can treat the postings as censored at the death date, and a revived board comes back without repair. An unconfirmed dead candidate stays in the feed with `board_state: dead_candidate` and its `last_successful_run`. `tests/test_gold_summaries.py::test_dead_board_postings_leave_every_market_summary`; `tests/test_feed.py`: `test_dead_board_file_is_deleted_and_manifest_entry_stays`, `test_every_manifest_target_carries_board_state`, `test_revived_board_lines_return_with_original_first_seen`; `tests/test_board_health.py::test_unconfirmed_dead_candidate_is_still_collected_in_full` | In place (2026-12-16) |
| A new board is broken from day one | `scripts/check_board.py` dry run before a board is added: answers, posting count, some US postings | In place: `tests/test_check_board.py` runs mocked ok, 404, empty and no-US boards (exit 0, 1, 1, 1; reasons `board did not answer`, `no postings`, `no US postings`) and asserts the ok board costs one request and nothing is written under the configured data dir |
| Candidate census boards are checked one by one, by hand | `scripts/check_boards.py` batch dry run over a candidate targets file (shape of `extractors.yaml`, validated by `ExtractorTargetsConfig`, industries checked, watchlist targets refused): checks every Greenhouse/Lever/Ashby target, writes a per-target JSON report (with the informational `us_technical_posting_count`: US postings in a `technical_families` family, which never changes `passed`) and prints a summary; a board that raises is failed as `check error: <ExceptionType>` without stopping the batch; exit 0 on a completed batch, 2 on an invalid file or `--only`. `.github/workflows/check-boards.yml` runs it on a runner with network (dispatch or a push touching `config/census/**`), no secrets, report as the `board-check` artifact and a step-summary table | In place: `tests/test_check_boards.py` (`test_batch_reports_mixed_pass_and_fail_and_skips_non_census_sources`, `test_board_that_raises_is_recorded_as_failed_and_batch_continues`, `test_only_checks_the_named_targets`, `test_only_with_an_unknown_name_is_an_error`, `test_invalid_targets_file_exits_2_without_checking`, `test_missing_targets_file_exits_2`, `test_watchlist_targets_are_rejected`); `tests/test_check_board.py` (`test_us_technical_count_needs_us_market_and_a_technical_family`, `test_board_without_us_technical_postings_still_passes`, `test_failed_board_reports_zero_us_technical_postings`) |
| Trends move because the employer list changed | Trend panel = targets added before the window started that succeeded on ≥ 90% of runs in it; trend code refuses mixed-cohort windows | Planned (Part B/F) |
| Scale breaks the run | 50-board dry run measures run time; a cohort whose estimate exceeds 100 minutes is split before it is enabled. The queried cap stays 50 per target (`config/collection.yaml`; design target 150) until that dry run shows the daily run fits in 120 minutes. The dry run uses the `targets_file` dispatch input, which replaces `extractors.yaml` and pushes like a normal run, so the file must include the current targets; a Bronze route with no configured target is a named processing failure (`tests/test_phenom_extractor.py::test_bronze_route_without_a_configured_target_is_a_named_failure`) | Planned (Part B) |
| The agent reads stale boards | `manifest.json` lists each target's last successful run, carried forward across runs in which the target failed or the watchlist budget stopped it part way; `last_run_outcome` (`succeeded`/`partial`/`failed`/`skipped`/null) tells a real gap from a bug, and `quality_gate` shows a failed gate (feed 1.1), and `board_state` tells a stale, suspicious, dead-candidate or dead board (feed 1.2) | In place (Task 11c, feed 1.1; `board_state` 2026-12-16, feed 1.2: `test_every_manifest_target_carries_board_state`): `tests/test_feed.py::test_failed_target_keeps_last_successful_run`, `test_budget_stopped_target_keeps_last_successful_run`, `test_last_run_outcome_per_target`, `test_manifest_reports_quality_gate`, `test_configured_feed_passes_quality_to_manifest`; a quality-gate crash still builds the feed with `quality_gate: null` and exits 1 (`tests/test_census_collection.py::test_quality_gate_crash_still_builds_the_feed_and_fails_the_run`) |

## 8. Cleanliness checks

| Risk | Check | Status |
| --- | --- | --- |
| Malformed records | Pydantic validation at every layer boundary; a malformed Bronze record is isolated, not fatal; invalid Silver ≤ 1% | In place |
| Duplicates | Cross-source duplicates marked by `duplicate_hash` and excluded from market records; Bronze and Silver idempotent on unchanged content; the gateway's `duplicate_share` reports the share of current postings that are cross-source duplicates each run, leaving out lifecycle-superseded records and duplicates whose original is no longer a market record (`test_duplicate_share_counts_duplicates_against_market_records`, `test_duplicate_share_counts_a_duplicate_of_an_active_market_record`, `test_duplicate_share_leaves_out_superseded_records`, `test_duplicate_share_leaves_out_duplicates_of_closed_postings`, `test_duplicate_share_leaves_out_watchlist_duplicates_of_market_records`) | In place (current-duplicates definition 2026-12-11) |
| Noise in requirement lines | Boilerplate filters (EEO, accommodation, perks, scam warnings, configured phrases and section breaks in `config/requirements.yaml`); the golden fixture test keeps the classification stable. Labels that point at missing rules come back with Part E | In place |
| Version churn in Bronze | `volatile_fields` per source in `config/sources.yaml` are left out of the version hash (`utils/volatile.py`); files saved under the old full-payload hash still count as the same version. `tests/test_storage_churn.py` covers a volatile-only change, a real change and a legacy file. On the 2026-11-19 laptop copy of jmip-data (3,296 Bronze files), replaying every payload wrote 0 new files; 959 distinct versions remain under the new hash. Bronze growth per run < 5 MB still to be measured on the first CI runs | In place (Part C) |
| Silver rewritten every run | Processing compares each record with its Silver file ignoring per-run fields (`last_seen_at`, `ingestion_batch_id`, `source.fetched_at`, `updated_at`) and writes only when something else differs; the lifecycle writes Silver only on reactivation or removal, and a removal once, on the removal run: later runs that still miss the posting leave its REMOVED Silver file alone (also reactivating an observed posting whose Silver file says removed when its lifecycle entry is new); current last-seen comes from lifecycle state, and Gold falls back to Silver's value (when the version was written) only for postings the lifecycle does not track. Tested in `tests/test_storage_churn.py`, including processing plus lifecycle run twice with restamped Bronze (0 Silver files changed, lifecycle `last_seen_at` advanced) and `test_removed_posting_rerun_writes_silver_only_on_the_removal_run` (missing for threshold + 2 runs, Silver bytes unchanged after the removal run) and `test_gold_reports_last_seen_from_lifecycle`; on the real copy the old code rewrote 732 of 732 Silver files per run, the new code 0 on a rerun | In place (review R1) |
| Silver on an old Bronze version | A fetch that matches a stored version writes no file, and a fresh CI checkout gives every file the same mtime, so file times cannot say which version is current. `save_raw` keeps a pointer, `_current.txt` (not `.json`, and Bronze discovery skips it explicitly), in each posting folder naming the version last fetched, written only when it changes (an unchanged rerun writes 0 Bronze files, pointer included); processing replays the pointed version last, and folders without a pointer keep mtime-then-path order (`storage/current_version.py`). `tests/test_storage_churn.py` covers a revert A → B → A ending on A, identical mtimes ending on the pointed version, and an unchanged rerun writing nothing. The first run after the change writes one pointer per fetched posting | In place (review R1) |
| Repo bloat from the feed | `.git` growth of jmip-data measured over the first feed week on the original targets and again over the first cohort week; > 50 MB a week moves the feed to a release asset. A breaking change uses expand-then-contract (no parallel copy of the feed) so it does not double the growth | Planned (Part D) |
| Private data in public or shared places | Since Milestone 4 JMIP holds no resume data: the resume code, config and Gold relevance output are gone, and Gold carries no scoring or relevance key (`tests/test_gold_summaries.py::test_gold_runner_builds_all_summaries_and_no_posting_mart`). The owner's old `data/private/` and `data/application_tracking/` stay git-ignored on the laptop, untouched; tests fail on writes to `data/private/` | In place |
| Retired code comes back | The verify gate's retired-word check fails on any tracked line naming the retired word outside `docs/`, `README.md`, `CLAUDE.md` and `.gitignore` (`tests/test_verify_project.py`); every retired dashboard route answers the JSON 404 (`tests/test_dashboard.py::test_removed_candidate_routes_return_the_json_404`) | In place (Milestone 4) |
| Private data after the refocus | Watchlist targets never in the public repo: `config/extractors.yaml` (or `JMIP_EXTRACTOR_TARGETS_FILE`) is rejected if it holds `cohort: watchlist` (`test_public_targets_reject_watchlist_cohort`), `test_no_watchlist_cohort_in_repo_config` scans every file under `config/`, and the watchlist is read only from `<JMIP_PIPELINE_DATA_DIR>/config/watchlist.yaml` and merged at run time (a board already public is collected once and flagged `watchlist`) | In place (Part B) |
| Private data after the refocus | A test that scans Gold and feed outputs for any field outside the documented public schema; watchlist postings excluded from public summaries | Feed half in place (Task 11c): `tests/test_feed.py::test_feed_has_only_public_fields` (every line's keys equal `schema.json` `properties`; no `last_seen_at`, `lifecycle_status`, `target`, `watchlist`, `superseded_by`). Watchlist exclusion from Gold market summaries in place (2026-12-02, Gold row above). Gold: a scan for retired scoring and relevance keys is in place (Milestone 4); a full allowlist scan against a documented public Gold schema is Planned (Part F) |
| Private data after the refocus | Watchlist-only queries live only in jmip-data `config/watchlist.yaml`; the repo-config scan rejects them anywhere under `config/` | In place (Task 11d): `tests/test_extractor_registry.py::test_no_watchlist_cohort_in_repo_config` fails on a `queries:` list in any `watchlist.yaml` under `config/`; watchlist query errors name only indexes (`test_watchlist_queries_parse_and_reject_targets_field`, `test_watchlist_query_name_clash_is_rejected`) and logs only `watchlist#<hash>` (`test_watchlist_queries_are_never_named_in_logs`, on a Phenom target, whose GET search URL would carry the query text into an unreduced error) |
| Non-compliant sources | The extractor registry refuses to build or enable a target whose `config/sources.yaml` policy does not allow automation | In place |

## 9. L5: review and release checklists

**Every PR**

- [ ] `ruff format .` then `verify_project.py` prints `All checks passed.`; CI green.
- [ ] New config keys have a Pydantic field (`extra="forbid"`); config `version` bumped when
      scoring or classification behavior changes.
- [ ] New behavior has a test; a fixed mismatch has a regression test that failed first.
- [ ] Dashboard asset version bumped in `index.html` and `tests/test_dashboard.py` when a
      static asset changed.
- [ ] For data-affecting changes: before/after counts on a real snapshot in the PR body.
- [ ] No personal data, personal names or watchlist employers in code, tests, fixtures or logs;
      the retired-word check passes.

**Before enabling a census cohort** (Part B)

- [ ] Every new board passed `check_board.py` (in bulk: `check_boards.py` / the `check-boards`
      workflow); `industry` and `size_band` filled.
- [ ] Every new board has at least one US technical posting and at most
      `per_target_limit.census` postings on the check (a capped board has no true
      denominator); boards left out are listed with the reason
      (`docs/census/2026-12-panel-board-check.md`).
- [ ] 50-board dry run (manual dispatch) finished under 100 minutes, failure rate ≤ 5%.
- [ ] Bronze and `.git` growth measured and recorded.
- [ ] Family list unchanged since the first cohort (changing it breaks trend continuity).

**Before changing the feed contract** (Part D, design section 9 "Feed contract v1.0")

- [ ] The change is classified MAJOR, MINOR or no bump by the written rule, and
      `config/feed/CHANGELOG.md` has its entry with what a consumer must do.
- [ ] A new `feed_version` has its `config/feed/schema-<feed_version>.json`, written from
      `analytics.feed.schema_bytes()`; earlier schema files stay as they are.
- [ ] A breaking change ships as expand (MINOR, old field `deprecated` with a removal date)
      and contracts no sooner than 4 weeks later; the last old-format jmip-data commit is
      tagged `feed-v<MAJOR>-final` before the first run that writes the MAJOR version.
- [ ] job-search-agent is told before the change lands.

**Before publishing a market number** (Part F and the weekly report)

- [ ] Quality gateway passed for every run in the window.
- [ ] Family accuracy lower bound meets the target in section 5.
- [ ] Every share shown with its interval, panel size and window; no "rising/falling" verdict
      before B5.
- [ ] The number can be regenerated from a named jmip-data commit.

## 10. Known gaps (2026-12-03)

Honest list of what is not checked yet, roughly in the order it will be fixed:

1. No accuracy estimate yet for role family, seniority, skills or country. The machinery
   (Part E, 2026-12-15) is in place; an estimate appears once strata have labels, stays
   wide until most strata have several, and can reach the publish rule around the full
   target of about 500 labels (2026-12-14 data). The only earlier measured accuracy was for
   requirement-line matching, retired with the resume side on 2026-12-03.
2. No allowlist check that Gold outputs contain only public fields; the feed has one
   (`test_feed_has_only_public_fields`, Task 11c), and Gold is checked only for the retired
   scoring and relevance keys (Milestone 4); the full Gold check comes with Part F.
3. Closed (Milestone 2, Task 10): the gateway reports `known_country_coverage`,
   `duplicate_share` and `capped_boards`, and Silver records `country_source`
   (`test_known_country_coverage_counts_only_stated_or_matched_countries`,
   `test_capped_boards_are_reported_from_the_collection_summary`). Thresholds 0.85 and 0.10
   come from the 2026-11-28 snapshot replay and are revisited after the first census week.
   Remaining: full US state names
   ("Austin, Texas") still give `country_source: default`.
4. No schema-drift alarm when a source changes its payload shape; it shows up only as falling
   coverage. A per-source "unknown field / missing field" count in the collection summary
   would catch it earlier.
5. The dashboard smoke test over real Gold is skipped in CI (no data there).
6. Closed (2026-12-16, `docs/design/2026-12-15-dead-board-rule.md`): a board a person
   confirms dead leaves Gold market summaries and the feed, is probed weekly and revives by
   itself (section 7, "A board dies" and "A dead board's postings stay current"). Remaining:
   a dead candidate stays in Silver, Gold and the feed until a person confirms it, by design.
7. No code-coverage measurement. Not a goal on its own, but a `pytest --cov` report per PR
   would show untested modules after the lift-outs.

## 11. Planned: Cloudflare market dashboard (2026-12-27)

**Planned.** The remaining checks for the dashboard in
`docs/design/2026-12-27-cloudflare-dashboard-design.md` section 9: the login gate (unit tests)
and the post-publish check that signed-out requests are refused. Each moves into the sections
above, marked **In place**, in the PR that builds it
(`docs/superpowers/plans/2026-12-27-cloudflare-dashboard-plan.md`). The snapshot export and
privacy checks, the page tests and the browser tests are in place (section 2).
