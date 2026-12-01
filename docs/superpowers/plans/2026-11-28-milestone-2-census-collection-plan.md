# Milestone 2: Census Collection (detailed plan)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to
> implement this plan task-by-task. Each task is one commit on the milestone branch.

**Goal:** Build refocus Part B: technical-family taxonomy, `config/collection.yaml`, target
cohorts and the private watchlist, census mode for Greenhouse/Lever/Ashby, `check_board.py`,
and the country/quality metrics, so the first census cohort can be enabled.

**Parent plan:** `docs/superpowers/plans/2026-11-28-market-refocus-build-plan.md`, Milestone 2
(Tasks 5 to 10). **Spec:** `docs/design/2026-11-28-market-refocus-design.md` section 7 (Part B)
with review amendments R3, R4, R6 to R9 (`docs/reviews/2026-11-28-market-refocus-design-review.md`).
**Acceptance checks:** `docs/testing-and-verification.md` sections 6 to 9 (rows marked
"Planned (Part B)"). When a task makes a Planned row true, change it to "In place" with a short
description of the test, in the same commit.

**Delivery:** one PR for the milestone (coordinator instruction 2026-11-28, overriding the parent
plan's "one PR per task"), one commit per task, in order 5 → 10.

## Global Constraints

- CLAUDE.md rules: no real resume or personal data in tests; `ruff format .` then
  `scripts/verify_project.py` prints `All checks passed.` before every commit; config over code
  with `extra="forbid"` Pydantic models in `utils/config.py`; bump a config `version` when
  classification or scoring changes; tests never touch the network and write only under
  `tmp_path`.
- Commit author `Vanc8262 <86838787+Vanc8262@users.noreply.github.com>`.
- Collection schedule stays `17 10 * * *`; job timeout stays 120 minutes.
- Census sources: `greenhouse`, `lever`, `ashby`. Queried sources: `workday`, `phenom`,
  `nextera`. Census cap 2,000 per board per run; queried cap 150.
- Technical families (Van, frozen): `software_engineering`, `data_science`, `machine_learning`,
  `data_engineering`, `data_analytics`, `security`, `infrastructure`, `product_management`.
- Non-technical coarse families: `design`, `physical_engineering`, `it_support`, `sales`,
  `finance`, `operations`, `people`, `marketing`, `legal`, `healthcare`; `other` stays the
  fallback.
- Size bands: `<200`, `200-1k`, `1k-10k`, `10k+`. Existing 18 targets get
  `cohort: 2026-10-original`.
- Watchlist targets never appear in this public repo (code, config, tests, fixtures, docs). They
  live in jmip-data `config/watchlist.yaml`, get `cohort: watchlist`, and never enter market
  estimates. Tests use invented employer names only (for example "Example Watch Co").
- New `PostingMetadata` fields (`cohort`, `watchlist`, `collection_mode`) and
  `LocationInfo.country_source` stay out of the semantic signature and `content_hash`; old
  Silver records read as `collection_mode: queried`, `cohort: 2026-10-original`,
  `watchlist: false`, `country_source: null` (R7).
- Extraction failure rate gate stays ≤ 5% per operation.
- Per-run fields stay out of Silver posting files (Milestone 1, R1): nothing added here may
  change on every run.

## Rulings made while writing this plan

- R-a: `config/collection.yaml` is created in Task 5 with `version` and `technical_families`
  only (the family validator needs it); Task 6 adds the rest and removes
  `config/candidate_queries.yaml`.
- R-b: `applied-scientist` moves to `machine_learning` (design table: "AI engineering, applied
  science"); `research-scientist` and `quantitative-analyst` stay in `data_science`; data and BI
  analysts move to `data_analytics`; DevOps, platform, SRE and cloud engineers move to
  `infrastructure`.
- R-c: cohort and watchlist are set on Silver postings during processing, from the target the
  Bronze route maps to (processing already maps routes to targets); `collection_mode` the same
  way, from the target's source.
- R-d: a watchlist entry whose source and board identity (the Bronze route) equal a public
  target's is not a second target: the public target is marked `watchlist: true` and keeps its
  public cohort (Review Focus 5). A watchlist-only target gets `cohort: watchlist`.
- R-e: board health counts consecutive runs whose target failed with HTTP 404; a success resets
  the count, any other failure leaves it unchanged. At 3 the target is disabled
  (`disabled_since`), skipped in later runs and listed in the run summary. A human clears it by
  bumping the target's `added_on` (the stored `added_on` no longer matches) or deleting the
  entry.
- R-f: `--limit-per-target` overrides both census and queried caps (dry runs).
- R-g: dry runs on another target list use env `JMIP_EXTRACTOR_TARGETS_FILE` (read by `Config`
  in place of `config/extractors.yaml`), set from the new `targets_file` dispatch input.

---

### Task 5: Families

**Files:**
- Modify: `config/titles.yaml` (version `2.0.0`), `utils/config.py`, `tests/test_normalizer.py`
  (or a new `tests/test_title_families.py`), `docs/testing-and-verification.md`
- Create: `config/collection.yaml` with only:
  ```yaml
  version: 1
  technical_families: [software_engineering, data_science, machine_learning, data_engineering,
    data_analytics, security, infrastructure, product_management]
  ```

**Steps:**
- [ ] Add families `data_analytics` (data and BI analysts), `security`, `infrastructure`
  (DevOps, SRE, cloud, platform, IT systems / sysadmin / network engineers), and the coarse
  non-technical families listed in Global Constraints, each with `label` and `description`.
- [ ] Move canonical titles per ruling R-b. Add canonical titles for the new technical families
  (at least: `security-engineer` with aliases such as Application Security Engineer, Security
  Analyst under `security`; `systems-administrator`/`network-engineer` under `infrastructure`).
  Keep `related_title_ids` valid.
- [ ] Rewrite `family_rules` so the first matching rule wins and the order puts specific rules
  before generic ones. Required behavior (each is a test case):
  - `data_analytics`: "Data Analyst", "Senior BI Analyst", "Business Intelligence Developer",
    "Analytics Manager", "GTM Analytics Manager" → `data_analytics`; "Financial Analyst" →
    `finance`, not `data_analytics`.
  - `security`: "Security Engineer", "Application Security Engineer", "Detection & Response
    Engineer", "Cybersecurity Analyst", "Penetration Tester" → `security`; "Security Guard" or
    "Physical Security Officer" → not `security` (`operations`).
  - `infrastructure`: "Site Reliability Engineer", "DevOps Engineer", "Cloud Engineer",
    "Platform Engineer", "Systems Administrator", "Network Engineer", "Infrastructure Engineer"
    → `infrastructure`; "Help Desk Technician", "IT Support Specialist", "Desktop Support" →
    `it_support`.
  - `software_engineering`: "Software Engineer", "Frontend Developer", "iOS Engineer",
    "QA Automation Engineer", "SDET" stay `software_engineering`.
  - `machine_learning`: "Applied Scientist", "Machine Learning Engineer" → `machine_learning`.
  - `product_management`: "Technical Program Manager", "Product Manager" → `product_management`.
  - Non-technical: "Product Designer", "UX Researcher" → `design`; "Mechanical Engineer",
    "Electrical Engineer", "Field Service Technician" → `physical_engineering`; "Account
    Executive", "Sales Engineer", "Solutions Engineer", "Solutions Architect" → `sales`;
    "Accountant", "Financial Analyst", "FP&A Manager" → `finance`; "Recruiter", "HR Business
    Partner" → `people`; "Marketing Manager", "Content Marketing Lead" → `marketing`;
    "Paralegal", "Corporate Counsel" → `legal`; "Registered Nurse", "Veterinarian", "Pharmacist"
    → `healthcare`; "Customer Success Manager", "Office Manager", "Warehouse Associate" →
    `operations`. A title matching nothing still falls back to `other`.
- [ ] `CollectionConfig` in `utils/config.py` (`extra="forbid"`, fields `version: int`,
  `technical_families: list[str]` non-empty and unique) and `Config.collection` property; a
  check (in `Config.collection` or a function called by it) that every technical family exists
  in `titles.yaml` families, raising `ConfigError` otherwise. `Config.reload()` clears it.
- [ ] Tests: positive and negative title examples per new family (table above, parametrized);
  `test_technical_families_exist_in_titles` (the shipped config passes; a technical family
  missing from titles raises); `fallback_family` still `other`.
- [ ] Update testing doc section 6 rows for new families and the validator to In place.
- [ ] Gate, commit `feat: technical and coarse role families for the market filter`.

**Done when:** tests pass; the controller reports the `other` share on the 2026-11-28 snapshot
before/after in the PR (was 224 of 697 active, 32%).

### Task 6: Collection config

**Files:**
- Modify: `config/collection.yaml`, `utils/config.py`, `pipeline/candidate_collection.py`,
  `scripts/collect_candidates.py`, `README.md`, tests (`tests/test_candidate_quality.py`,
  `tests/test_foundation.py`, and any test or code reading `candidate_queries.yaml` or
  `Config.candidate_collection`)
- Delete: `config/candidate_queries.yaml`

**Steps:**
- [ ] `config/collection.yaml` gets the design section 7 content: `profile_name:
  us-technical-market`, `census_sources: [greenhouse, lever, ashby]`, `queried_sources: [workday,
  phenom, nextera]`, `per_target_limit: {census: 2000, queried: 150}`, `target_names: []`, and
  the nine market queries exactly as in the design (`software`/Software Engineer, `data`/Data,
  `machine-learning`/Machine Learning, `analyst`/Analyst, `scientist`/Scientist,
  `developer`/Developer, `security`/Security, `cloud`/Cloud, `intern`/Intern), plus
  `technical_families` from Task 5.
- [ ] `CollectionConfig` gains those fields (`PerTargetLimitConfig` with `census` 1..5000 and
  `queried` 1..500; existing `CandidateQueryConfig` reused). Validators: query names unique, at
  least one enabled query, `census_sources` and `queried_sources` disjoint and each a known
  source family. Remove `CandidateCollectionConfig` and `Config.candidate_collection`; callers
  use `Config.collection`.
- [ ] `CandidateCollectionRunner` reads `config.collection`. Until Task 8 every target still
  takes the queried path with cap `per_target_limit.queried`; the summary keeps
  `per_target_limit` (the queried cap) and adds `per_target_limits: {census, queried}`.
  `--limit-per-target` overrides both (R-f).
- [ ] Tests: config round-trip (load the shipped file, dump, re-validate, equal); unknown key
  rejected; overlapping census/queried sources rejected; queried sources still round-robin
  across the nine queries (existing round-robin test re-pointed).
- [ ] README: replace `candidate_queries.yaml` references with `collection.yaml` and describe
  census vs queried sources in one short paragraph. Grep the repo: no `candidate_queries`
  references remain outside docs history (design/review/plan files may keep them).
- [ ] Gate, commit `feat: market-wide collection config replaces resume-aligned queries`.

### Task 7: Cohorts, watchlist and board health

**Files:**
- Modify: `utils/config.py` (`ExtractorTargetBase`), `config/collection.yaml` (`industries`
  list), `config/extractors.yaml`, `extractors/registry.py`, `utils/config.py` (watchlist path,
  `JMIP_EXTRACTOR_TARGETS_FILE`), `pipeline/candidate_collection.py` (board health),
  `pipeline/processing.py` (cohort/watchlist on postings), `models/job_posting.py`
  (`PostingMetadata.cohort`, `watchlist`), tests (`tests/test_extractor_registry.py`, new
  `tests/test_board_health.py`, processing tests)
- Create: `pipeline/board_health.py` (or a module of the implementer's choosing)

**Steps:**
- [ ] Target fields: `cohort: str` (required, pattern `^(\d{4}-\d{2}-[a-z0-9-]+|watchlist)$`),
  `added_on: date | None`, `industry: str | None`, `size_band: Literal["<200", "200-1k",
  "1k-10k", "10k+"] | None`; a model validator makes `added_on`, `industry` and `size_band` required unless
  `cohort == "watchlist"` (R9), and `industry` must be in `collection.yaml` `industries`
  (checked where both configs are available, e.g. in `Config.extractor_targets`). Initial
  `industries`: `software`, `fintech`, `financial_services`, `healthcare`, `biotech_pharma`,
  `energy_utilities`, `retail_ecommerce`, `media_entertainment`, `consulting_services`,
  `manufacturing_industrial`, `security`, `transportation_logistics`, `telecom`,
  `education`, `government_nonprofit`, `real_estate_construction`, `consumer`, `other`.
- [ ] `config/extractors.yaml` (public) may not contain `cohort: watchlist` (validator rejects
  it when loading the public file). All 18 targets get `cohort: 2026-10-original`, an
  `added_on`, `industry` and `size_band` (values provided by the controller in the dispatch;
  Van reviews them in the PR).
- [ ] Watchlist: `Config` resolves a watchlist path: `<JMIP_PIPELINE_DATA_DIR>/config/watchlist.yaml`
  when that env var is set, else none. The file holds `targets:` in the same target schema with
  `cohort: watchlist` forced (entries may omit `cohort`; `added_on`, `industry` and `size_band`
  are optional when the cohort is `watchlist`, required otherwise). A missing
  file means no watchlist targets. The registry merges them after public targets: an entry
  whose Bronze route equals a public target's marks that target `watchlist: true` (R-d);
  otherwise it is added as its own target. Registry exposes `is_watchlist_only(name)` and
  `cohort_for(name)`. The source access policy check applies to merged targets.
- [ ] `JMIP_EXTRACTOR_TARGETS_FILE`: when set, `Config.extractor_targets` reads that file
  instead of `config/extractors.yaml` (R-g). Tests cover both.
- [ ] Postings: `PostingMetadata.cohort: str = "2026-10-original"` and `watchlist: bool =
  False`; processing sets both from the routed target. Neither enters the semantic signature or
  `content_hash`.
- [ ] Board health (R3, R-e): after each collection run, update `gold/collection/board_health.json`
  (`{target: {consecutive_404s, last_status, disabled_since, added_on}}`). A target with
  3 consecutive 404 runs is disabled: later runs skip it (outcome `skipped: disabled`, not a
  failure, not counted in the failure rate) and the run summary lists `disabled_targets`. If a
  disabled target's configured `added_on` differs from the stored one, its entry resets. Detect
  404 from `httpx.HTTPStatusError` responses (walk `__cause__`/`__context__` as
  `is_rate_limited` does in `extractors/base_extractor.py`).
- [ ] Tests: `test_watchlist_targets_merge_with_cohort_watchlist` (synthetic watchlist file in
  `tmp_path`); Review Focus 5 (`test_watchlist_entry_matching_public_board_collects_once`: one
  target, marked watchlist, public cohort kept; posting gets `cohort` public and
  `watchlist: true`); `test_board_disabled_after_three_404s` (3 runs → disabled, 4th run skips,
  success before 3 resets, bumping `added_on` clears); `test_public_targets_reject_watchlist_cohort`;
  `test_no_watchlist_cohort_in_repo_config` (scan every file under `config/` for `watchlist`
  cohort entries); `test_new_metadata_fields_default_for_old_silver` (old JSON without the
  fields validates with the defaults).
- [ ] Testing doc: board-death row (section 7) and watchlist parts of section 8 to In place.
- [ ] Gate, commit `feat: target cohorts, private watchlist merge and board health`.

### Task 8: Census mode

**Files:**
- Modify: `pipeline/candidate_collection.py`, `models/job_posting.py`
  (`PostingMetadata.collection_mode`), `pipeline/processing.py`, tests
  (`tests/test_candidate_quality.py` or new `tests/test_census_collection.py`)

**Steps:**
- [ ] In `_collect_target`, a target whose source is in `census_sources` makes one
  `extractor.search_jobs("")` call (query outcome name `census`), sorts the references
  (`sorted()` on the reference strings), keeps the first `per_target_limit.census` (or the CLI
  override), and sets `capped: true` on the target outcome when more were found. No round-robin.
  Queried sources keep today's path with `per_target_limit.queried`.
- [ ] Target outcome summary gains `collection_mode` and `capped`; run summary gains
  `capped_targets: [names]`. `SearchRequest.query` for census targets is `census:<profile_name>`.
- [ ] An empty board (`[]`) is a successful target with 0 references (Review Focus 1).
- [ ] `PostingMetadata.collection_mode: Literal["census", "queried"] = "queried"`; processing
  sets it from the routed target's source. Outside the semantic signature and `content_hash`.
- [ ] Tests: census target issues exactly one search with `""` and fetches every reference up
  to the cap; empty board succeeds with 0 references (Review Focus 1); board with cap + 5
  references keeps the first cap by sorted reference and reports `capped: true` (Review Focus 2;
  use a small CLI-style override cap such as 3 so the test stays small, plus one test asserting
  the configured cap is 2000); queried targets unchanged; `test_new_metadata_does_not_count_as_update`
  (Silver written before the new fields, reprocessed → `silver_updated == 0`); an unchanged
  rerun reports 0 updated.
- [ ] Testing doc section 6 census rows and section 7 cap row to In place.
- [ ] Gate, commit `feat: census collection for Greenhouse, Lever and Ashby boards`.

### Task 9: Board checker

**Files:**
- Create: `scripts/check_board.py`, `tests/test_check_board.py`

**Steps:**
- [ ] `python scripts/check_board.py <source> <token> [--company-name NAME]` for `greenhouse`,
  `lever`, `ashby`. Builds a one-off target (not from config), runs `search_jobs("")`, fetches
  each posting from the extractor's board cache (no extra requests), normalizes locations with
  the Silver normalizer, and prints JSON: `{source, token, answers, http_status, posting_count,
  us_posting_count, passed, reasons}`. Fails (exit 1) when the board does not answer (e.g. 404),
  has 0 postings, or has 0 US postings (reason strings `board did not answer`, `no postings`,
  `no US postings`). Writes nothing to Bronze, Silver, Gold or checkpoints (use in-memory or
  `tempfile` storage).
- [ ] Tests with a mocked HTTP layer (`httpx.MockTransport`): ok board, 404, empty, no-US →
  exit codes 0, 1, 1, 1 and the reasons; nothing written under the configured data dirs.
- [ ] Testing doc section 7 check_board row to In place; README Commands gets one line.
- [ ] Gate, commit `feat: check_board.py dry-run check before adding a board`.

### Task 10: Quality metrics, country source and workflow

**Files:**
- Modify: `models/job_posting.py` (`LocationInfo.country_source`), `processors/normalizer.py`,
  `pipeline/data_quality.py`, `config/data_quality.yaml`, `utils/config.py`,
  `scripts/check_board.py` (US count ignores `default`), `.github/workflows/collect.yml`,
  `scripts/collect_candidates.py` if needed, tests (`tests/test_normalizer.py`,
  `tests/test_candidate_quality.py`)

**Steps:**
- [ ] `LocationInfo.country_source: Literal["stated", "matched", "default"] | None = None`:
  `stated` when the source gave the country field, `matched` when the normalizer found it in the
  raw text or parsed parts, `default` when it came from `default_country`. Outside the semantic
  signature and `content_hash`. Bump `config/locations.yaml` with a `version` key if the model
  allows (add the field to its model) or note why not.
- [ ] Gateway metrics over market records (active, not duplicate/expired/removed):
  `known_country_coverage` (share with `country_source` in `stated`/`matched`), threshold in
  `data_quality.yaml`; `duplicate_share` (duplicates among active-or-duplicate postings, i.e.
  duplicates / (market records + duplicates)), with a maximum threshold; `capped_boards`
  (count from the latest collection summary's `capped_targets`), reported, not blocking.
  Thresholds are config (`DataQualityThresholds` fields). Choose defaults that the controller
  will set from the real snapshot; use `known_country_coverage: 0.0` and
  `maximum_duplicate_share: 1.0` as placeholders the controller replaces.
- [ ] Market filter readiness: a helper `is_us_market(record)` (country "United States" and
  `country_source != "default"`) in a shared place (e.g. `processors/` or `analytics/market.py`)
  with Review Focus 3 test: a posting whose only location is "Lagos" (not in the country list) →
  `country_source: default`, `is_us_market` false.
- [ ] `check_board.py` US count uses `is_us_market`.
- [ ] `collect.yml`: add `workflow_dispatch` input `targets_file` (string, default "") exported
  as `JMIP_EXTRACTOR_TARGETS_FILE` when non-empty (path relative to the repo checkout); the
  push step retries `git fetch origin main && git rebase origin/main && git push` up to 3 times
  (R6). Schedule and timeout unchanged.
- [ ] Tests: `country_source` for stated / matched / default / none; Review Focus 3; gateway
  pass/fail for both new thresholds; `capped_boards` reported from the summary.
- [ ] Testing doc: section 3 table rows for the new metrics; section 10 gap 3 closed; section 6
  or 8 note on `country_source`.
- [ ] Gate, commit `feat: country source, census quality metrics and collect retry`.

## After Task 10

Controller: before/after counts on the laptop's jmip-data copy (families, country source,
capped boards, Silver files changed on rerun), recorded in the PR body. The candidate board
list, the 50-board dry run and enabling `2026-12-panel` are operations with Van after merge.
