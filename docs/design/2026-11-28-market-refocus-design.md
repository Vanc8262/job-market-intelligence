# Market refocus and census collection (design)

Status: **draft for Van's review**, 2026-11-28. Decisions D1 to D6 and the family list are Van's;
items marked *Builder's call (Claude)* are proposals to check.
Recommendations doc (accepted 2026-11-28): "JMIP refocus: market analysis recommendations"
(Claude Docs). Data figures are from the laptop's jmip-data clone as of 2026-11-03.

## 1. Intent

JMIP stops being a personal job-search tool and becomes a **market observatory for
technical and data roles in the US**, built from public ATS feeds, that reports every
estimate with its uncertainty. Resume ingestion, posting-to-resume comparison, application
tracking and tailoring move to the separate `Vanc8262/job-search-agent` project.

Why: Van now has a dedicated agent for finding and tailoring. JMIP's collection is shaped
by Van's resume (9 resume-aligned queries, 50 postings per employer per run, 18 hand-picked
employers), so its "market" views describe a shortlist, not a market. Removing the private
side also makes the whole repo and dashboard safe to show as a portfolio piece.

Headline question (Van, 2026-11-28): **skill demand trends**, meaning which skills are
rising or falling in demand, by role family, with intervals. Pay (B2) and time-to-close (B4)
follow.

## 2. Goals, non-goals, anti-goals

Goals
- G1. Collect every posting on each Greenhouse, Lever and Ashby board JMIP follows
  ("census"), from 150 to 300 boards chosen to cover industries and company sizes.
- G2. Report weekly skill shares per role family with credible intervals on a stable panel
  of employers, then B5 trends once 8 to 12 weeks of census data exist.
- G3. Publish a versioned, public-data-only posting feed that the job-search agent can read.
- G4. Remove resume, comparison, tracking and B3 code from `master`, recoverable from a tag.
- G5. Measure taxonomy accuracy (role family, seniority, skills) with the existing label
  machinery, so the market numbers have a stated error rate.

Non-goals (this design)
- B2, B4 and B5 model code. They get their own designs once data exists; this design only
  makes sure the data they need is collected correctly.
- Parquet/DuckDB Gold. Worth doing, but the feed and census do not depend on it.
- Phase 9 embeddings.
- Any change to the daily 10:17 UTC schedule.

Anti-goals (a failure even if it works)
- Resume-derived data in jmip-data or Gold, ever.
- Trend lines that move because the employer list changed rather than the market.
- A collect run that blows the 120-minute timeout or the 5% failure gate because of scale.
- Adding a source whose `config/sources.yaml` policy does not allow automation.

## 3. Constraints

- CLAUDE.md rules stay: privacy, synthetic test resumes, verify gate before every commit,
  config over code with Pydantic models (`extra="forbid"`), Bayesian outputs advisory with
  the diagnostics gate, source compliance, evidence-first.
- GitHub Actions run on a public repo (free minutes), 120-minute job timeout. Runs start
  late (17:00 to 20:30 UTC observed).
- Workday tenants rate-limit the runner (HTTP 429 since 2026-11-16, handled by
  `rate_limited_search_limit` and `rate_limited_fetch_limit`).
- jmip-data is a private git repo pushed by deploy key. Current size 268 MB working tree,
  64 MB `.git` (2026-11-03).

## 4. Decisions made

| # | Decision | By |
| --- | --- | --- |
| D1 | Market = technical and data roles, all seniorities, US | Van, 2026-11-28 (accepted recommendation) |
| D2 | Tag `master`, then remove the resume side in reviewed PRs | Van, 2026-11-28 |
| D3 | 150 to 300 Greenhouse/Lever/Ashby boards, picked for coverage, not for applying | Van, 2026-11-28 |
| D4 | Keep Bronze in jmip-data; fix the NextEra/Phenom version churn | Van, 2026-11-28 |
| D5 | Headline = skill demand trends | Van, 2026-11-28 |
| D6 | The agent reads JMIP's feed and keeps only its employer-page check | Van, 2026-11-28 |

## 5. Approaches considered

**Census mechanics.**
- (a) *Census per source family* (chosen): Greenhouse, Lever and Ashby keep every board
  posting (they already download the whole board in one request and filter locally).
  Workday, Phenom and NextEra stay query-filtered, with market-wide queries instead of
  resume-aligned ones, because each Workday posting is a separate request and tenants 429.
- (b) *Census everywhere*: simplest rule, but Workday census means hundreds of detail
  fetches per tenant per day, straight into the 429 problem.
- (c) *Keep queries, broaden the list*: no extractor change, but every analysis still
  inherits the query wording, and share-of-postings numbers have no true denominator.

**Agent feed.** (D6)
- (a) Agent reads JMIP's feed and keeps only its employer-page check (chosen by Van).
- (b) Agent keeps its own fetchers; JMIP gives only market context.
- (c) Feed first, agent fetches boards JMIP lacks.
The feed in section 9 is needed for all three; only its required fields differ.

**Retirement.** Delete from `master` after a tag (chosen) vs. keep behind a flag. A flag
keeps two products' tests and config alive on every change.

## 6. Part A: tag and retire the resume side

Order (one PR each, each passing `scripts/verify_project.py`):

1. **Tag.** Annotated tag `v1.0-candidate-workflow` on the current `master` head, pushed.
   README gets one line pointing to it.
2. **Lift out what stays.** Before deleting anything:
   - Requirement line finding and kind classification (`comparison/requirements.py`,
     the parts of `comparison/vocabulary.py` it needs, the boilerplate and kind settings
     of `config/comparison.yaml`) move to `processors/requirements.py` with a new
     `config/requirements.yaml`. Resume-matching logic (`assess_requirement`, credit rules,
     `years_subject`, `leadership`, `graduation`) does not move.
   - The label machinery (schema v2 with action/source/sampled/note, seeded stratified
     queue, Beta-Binomial scorecard, SHA-256 snapshots) moves to a new `labeling/` package
     with the item type made generic (section 10). `bayesian/evaluation.py` (PSIS-LOO,
     Brier, reliability) stays in `bayesian/`.
   - Tests for the moved code move with it and keep using synthetic data only.
3. **Dashboard.** Remove Opportunities/shortlist, tracking, Resume review and the
   resume-facing Labels views (`resume-review.js`, the requirement parts of `labels.js`),
   their API routes in `dashboard/app.py` (`/api/opportunities`, `/api/application-tracking*`,
   `/api/candidate-profile*`, `/api/resume-*`, `/api/comparisons/*`,
   `/api/requirement-labels`, `/api/labels/tracking*`, `/api/models/b3`). Keep Market
   intelligence and Pipeline operations. Bump the asset version (CLAUDE.md rule 5).
4. **Delete the rest.** `profiles/`, the remaining `comparison/`, `analytics/priority.py`,
   `analytics/tracking_labels.py`, `analytics/relevance_model.py`, `bayesian/relevance.py`,
   `dashboard/resumes.py`, `dashboard/tracking.py`, `models/application_tracking.py`,
   `models/candidate.py`, their scripts and tests, and `config/resume_profile.yaml`,
   `ranking.yaml`, the resume parts of `labels.yaml`. Gold stops writing
   `resume_relevance` and the relevance columns of `current_opportunities`
   (`_relevance_row`, `_resume_summary`, `relevance_by_job` in `analytics/gold_summaries.py`).
   `current_opportunities` becomes the posting mart without scores.
5. **Docs.** README and CLAUDE.md rewritten around the new goal; roadmap table updated
   (section 12). The B3 design doc stays in `docs/design/` marked "retired, see tag".

Van's private files in `data/private/` and `data/application_tracking/` are not touched;
they are git-ignored and stay on the laptop.

## 7. Part B: census collection

### Config

`config/candidate_queries.yaml` is replaced by `config/collection.yaml`
(`CollectionConfig` in `utils/config.py`):

```yaml
version: 1
profile_name: us-technical-market
census_sources: [greenhouse, lever, ashby]   # keep every board posting
queried_sources: [workday, phenom, nextera]  # use `queries` below
per_target_limit:
  census: 2000        # safety cap per board per run, logged when hit
  queried: 150
queries:              # market-wide, not resume-aligned
  - {name: software, query: Software Engineer}
  - {name: data, query: Data}
  - {name: machine-learning, query: Machine Learning}
  - {name: analyst, query: Analyst}
  - {name: scientist, query: Scientist}
  - {name: developer, query: Developer}
  - {name: security, query: Security}
  - {name: cloud, query: Cloud}
  - {name: intern, query: Intern}
```

In census mode `CandidateCollectionRunner._collect_target` makes one `search_jobs("")`
call (all three extractors already match everything on an empty query) and selects every
reference up to the census cap, with no round-robin. Queried sources keep today's path.
Every Silver posting records `collection_mode` (`census` or `queried`) in
`PostingMetadata`, so every analysis can stratify by it.

*Builder's call (Claude):* the headline skill shares and B5 trends use **census postings
only**, because only they have a true denominator. Queried postings (Workday, Phenom,
NextEra) are reported as a separate, labeled series and as a sensitivity check. Board
selection therefore has to reach industry and size coverage from Greenhouse, Lever and
Ashby alone, which is why `industry` and `size_band` are required fields.

### Employers and cohorts

`config/extractors.yaml` targets gain two required fields:

```yaml
  - name: example-greenhouse
    source: greenhouse
    board_token: example
    cohort: 2026-12-panel      # when and why it was added
    added_on: 2026-12-05
    industry: fintech          # from a fixed list in config/collection.yaml
    size_band: 1k-10k          # employees: <200, 200-1k, 1k-10k, 10k+
```

- Cohorts: the existing 18 targets get `cohort: 2026-10-original`. New boards are added
  in one or two dated cohorts (for example 150 in December, more in January). Agent
  watchlist employers (from the agent's `sources/companies.yaml`) are collected for the
  feed but excluded from market estimates (they are chosen for applying, which biases the
  sample). *Builder's call (Claude):* because this repo is public and a watchlist shows
  where Van applies, watchlist targets never go in `config/extractors.yaml`. They live in
  jmip-data (private) as `config/watchlist.yaml`, which `collect.yml` already checks out;
  the extractor registry merges them at run time with `cohort: watchlist`, and nothing
  public names them (Gold market summaries exclude them; the feed is in private jmip-data).
- Selection: stratified by `industry` and `size_band` from a hand-built candidate list of
  public boards. Each board is checked once with a dry run (`scripts/check_board.py`:
  board answers, posting count, at least some US postings) before it is added. A board
  that 404s three runs in a row is disabled automatically and reported, never silently.
- The panel for trends is "every target whose `added_on` is before the window starts and
  that succeeded on at least 90% of runs in the window". Trends never mix cohorts that
  joined mid-window.

### Run time and failures

- Greenhouse/Lever/Ashby census costs one request per board (plus Greenhouse's board-name
  request when `company_name` is absent; always set it). 300 boards at the Greenhouse
  rate limit is a few minutes. Parsing and Silver writes for roughly 10,000 to 20,000
  postings are the main cost; the builder measures it on a 50-board dry run first.
- The data-quality failure rate stays per operation, so one dead board does not fail the
  gate. A run that would exceed 100 minutes on the dry-run estimate is split by staged
  targets before the cohort is enabled.

### Market filter

Collection is wide; analysis is narrow. Gold computes market summaries over postings that
are active, in the US (`country`), and in a **technical family**. The families (Van,
2026-11-28):

| In the market (`technical_families`) | Includes |
| --- | --- |
| `software_engineering` | QA and test, mobile, frontend, backend, full stack |
| `data_science` | |
| `machine_learning` | AI engineering, applied science |
| `data_engineering` | analytics engineering |
| `data_analytics` | data and BI analysts (new family) |
| `security` | new family |
| `infrastructure` | DevOps, SRE, cloud, IT systems (new family) |
| `product_management` | technical program managers |

Out of the market: design and UX, hardware, electrical and other physical engineering,
IT help desk, and sales or solutions engineering. `config/titles.yaml` gets coarse
non-technical families for these and the rest (`design`, `physical_engineering`,
`it_support`, `sales`, `finance`, `operations`, `people`, `marketing`, `legal`,
`healthcare`) so "other" stops being a 35% bucket, and `config/collection.yaml` lists
`technical_families`. The family list is settled before Part B ships. Non-technical postings stay in Silver and give the denominator for "technical
share of all postings".

## 8. Part C: storage churn

Bronze already saves a new file only when a posting's content hash changes. NextEra and
Phenom produce about 10 versions per posting in 14 runs (157 of 185 MB of Bronze on
2026-11-03) because volatile fields change every run.

- Each extractor declares `volatile_fields` (in `config/extractors.yaml` per source, so
  it is config, not code). The Bronze identity hash and the Silver `content_hash` are
  computed over the payload with those fields removed. The raw payload saved is still
  complete.
- The builder finds the volatile fields by diffing consecutive versions of a few NextEra
  and Phenom postings in jmip-data, and adds a test with two synthetic payloads that differ
  only in a volatile field.
- Success: Bronze growth per run drops below 5 MB on the current targets, and census
  growth is measured on the dry run and recorded in the PR.

## 9. Part D: posting feed for the job-search agent

Written by the Gold build to jmip-data `gold/feed/`. JMIP owns the schema; the agent's
adapter maps it onto its own `Posting` (for example `pay` text from the salary fields,
`deadline` from `expires_at`).

- `postings/<target>.jsonl`: one file per target, one line per active posting (all
  cohorts, US and non-US, all families; the agent filters), sorted by `job_id`,
  uncompressed. *Builder's call (Claude):* a single daily `postings.jsonl.gz` would add a
  new multi-MB blob to git history every day (gigabytes a year at census scale). Per-target
  sorted plain files change only where a board changed, and git's delta compression keeps
  the history small. The builder measures `.git` growth over the dry run and the first
  cohort week and records it in the PR; if it exceeds 50 MB a week, the feed moves to a
  release asset instead.
- `schema.json`: JSON Schema of a line, with `feed_version` (start at 1; a breaking change
  bumps it and keeps the old file for 4 weeks).
- `manifest.json`: `generated_at`, `collection_run_id`, row count, schema hash, and the
  list of targets with their last successful run, so the agent can tell stale boards.

Fields per posting (public data only):

| Field | From |
| --- | --- |
| `job_id`, `source`, `external_id`, `url` | Silver metadata/source |
| `company`, `title`, `location`, `country`, `region`, `city`, `workplace_type` | Silver |
| `description` | Silver `clean_text` (HTML stripped), matching the agent's `Posting.description` |
| `employment_type`, `experience_level`, `seniority`, `family` | Silver normalization |
| `salary_min`, `salary_max`, `salary_currency`, `salary_period` | Silver, null when not stated |
| `posted_at`, `expires_at`, `first_seen_at`, `last_seen_at`, `lifecycle_status` | Silver + lifecycle |
| `skills` | `skills_in_text()` result |
| `requirement_lines` | `processors/requirements.py` (text + kind) |
| `collection_mode`, `cohort` | section 7 |

Market context (B1 skill shares per family, later B2 pay bands, B4 expected time open) is a
separate file, `gold/feed/market_context.json`, keyed by family/seniority/region, so the
posting lines stay stable as models are added.

### Feed contract decisions (Van, 2026-12-01)

From the job-search-agent Task 5 fact-finding report
(project file `handoffs/jmip-task5-feed-report.md`):

- **Closed jobs.** Feed lines carry no `lifecycle_status` (R2). Every line in
  `postings/<target>.jsonl` is an active posting as of that target's
  `last_successful_run` in `manifest.json`. A closed or removed posting drops out of its
  file, about two successful runs after it leaves the board (`missing_runs_before_removed`).
  The agent's adapter treats a missing `lifecycle_status` as open. JMIP adds no field for
  this.
- **Country may be null.** `country` is nullable in `schema.json`: null when the location
  names no country (for example only "Remote" or "Hybrid"). About 8% of active postings on
  2026-11-28. The value is the canonical English name from `config/locations.yaml`
  (`United States`), not an ISO-2 code.
- **Stable posting id.** `job_id` hashes the title and location text
  (`utils/hashing.py` `generate_job_id`), so a board editing either creates a new `job_id`.
  The lifecycle never moves its entry to the new id, so the old Silver record stays active
  next to the new one: 47 URLs had two active records on 2026-11-28, mostly Ashby location
  edits. Fix (in Task 11):
  - Each feed line gets `posting_key` = `<source>:<target>:<external_id>`. It stays the same
    across title and location edits, and it is the line's sort and dedupe key: one line per
    `posting_key`, from the newest Silver version.
  - The lifecycle moves an entry to the new `job_id` when an observed reference maps to a
    different one. It marks the superseded Silver record `duplicate` (inactive), not
    `removed`, so B4 survival does not count an edit as a closure.
  - On its first run, a one-time repair applies the same rule to records that already have
    duplicates, and logs the counts.
  - `job_id` keeps its current hash, so Silver file names and history are unchanged.

Access: the agent's cloud environment needs read access to jmip-data (a read-only deploy
key or adding the repo to that environment). JMIP pushes nothing to the agent.

Because D6 is (a), the agent's plan Task 5 becomes `jobsearch/sources/jmip.py` reading the
feed into its `Posting`, plus its existing `check_url` for employer-page verification.
That change lives in the agent repo and is proposed there, not made from here.

## 10. Part E: taxonomy accuracy (Phase 7, re-pointed)

The `labeling/` package from step A2 labels **postings** instead of requirement lines:

- Item: a posting (`job_id`, `content_hash`); questions: role family correct? seniority
  correct? each extracted skill present (precision) and any obvious skill missed (recall,
  free text)?
- Queue: seeded, stratified by `family × source`, `target_per_group` from
  `config/labels.yaml`.
- Scorecard: Beta-Binomial accuracy per family and overall (population-weighted), plus
  replay of the current `titles.yaml` / `skills.yaml` over every labeled posting.
- Dashboard: one "Labels" view for this, under Pipeline operations.

The first target is family accuracy, because every skill trend is "within a family".

## 11. Part F: skill demand reporting (headline)

Using existing B1 code (`bayesian/skills.py`):

- Weekly snapshot table in Gold, `skills/weekly.json`: for each ISO week, family and skill,
  the number of panel postings active at any point that week and the number mentioning the
  skill, plus the B1 shrunk share and 90% interval.
- Market intelligence → Skills gains a "by week" view: top skills per family with their
  weekly intervals, and the latest week compared with the first week of the panel.
- No trend verdicts ("rising", "falling") until B5. B5 (its own design, about 8 to 12
  weeks after the first census cohort, so around March 2027) fits negative-binomial
  trends with changepoints on these weekly counts.

## 12. Roadmap after this design

| Phase | Status after refocus |
| --- | --- |
| 1 to 5 | Complete |
| 6 Candidate workflow | Retired to tag `v1.0-candidate-workflow`; lives on in job-search-agent |
| 7 Bayesian evaluation | Re-pointed: taxonomy accuracy (Part E) |
| 8 B0 to B1 | Complete; skill weekly view (Part F) |
| 8 B3 | Retired with Phase 6 |
| 8 B2, B4, B5 | Next, in that order, each with its own design when data allows; B5 delivers the headline |
| 9 Embeddings | Future; feeds Part E normalization first |
| New: Market report | Weekly public page from Gold, after B2 |

## 13. Build order

*Builder's call (Claude):* the deletions wait until the agent can read the feed, because
the agent has no code yet and JMIP's shortlist is the only working search tool until then.
Nothing is lost by waiting: the census clock starts as early as possible either way.

1. A1 tag, A2 lift-outs, Part C churn fix (independent, can be parallel PRs).
2. Part B config and runner change, `check_board.py`, 50-board dry run (manual workflow
   dispatch), then the first cohort. Families (section 7) are settled before this ships,
   because changing them after the first cohort breaks trend continuity.
3. Part D feed.
4. A3 dashboard, A4 delete, A5 docs, once the agent's `jmip.py` adapter reads the feed
   (or Van says to go ahead sooner).
5. Part E family labels, then Part F weekly skills.

## 14. Left to the builder

- Exact volatile fields per source (found from data, section 8).
- The candidate board list and its industry/size labels (a reviewed config PR).
- Whether `labeling/` keeps the requirement-label log readable (for history) or only the
  snapshots; either is fine as long as no resume text is stored.
- Internal names of new modules and functions.

## 15. Open questions for Van

None blocking. The builder check below may add some.
