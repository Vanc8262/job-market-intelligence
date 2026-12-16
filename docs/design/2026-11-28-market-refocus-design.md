# Market refocus and census collection (design)

Status: **draft for Van's review**, 2026-11-28. Decisions D1 to D6 and the family list are Van's;
items marked *Builder's call (Claude)* are proposals to check.
Recommendations doc (accepted 2026-11-28): "JMIP refocus: market analysis recommendations"
(Claude Docs). Data figures are from the laptop's jmip-data clone as of 2026-11-03.
Amended 2026-12-01: section 9 "Feed contract v1.0" (job-search-agent requests, Van said yes
to all seven; the builder's choices in it are marked and listed in section 15 for sign-off)
and section 13 (the feed ships before the census cohort).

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
   `current_opportunities` becomes the posting mart without scores. (Update 2026-12-04: Van
   removed the mart entirely; only dashboard health read it and job-search-agent reads the
   feed. Health now reads the Gold manifest.)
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
  Watchlist entries on queried sources also get their own watchlist-only queries (section 9,
  "Feed contract v1.0", item 7).
- Selection: stratified by `industry` and `size_band` from a hand-built candidate list of
  public boards. Each board is checked once with a dry run (`scripts/check_board.py`:
  board answers, posting count, at least some US postings) before it is added.
  *Builder's call (Claude, 2026-12-15):* a candidate also needs at least one US technical
  posting on the check, and no more postings than the census cap (a capped board has no true
  denominator); the check and the boards left out are in
  `docs/census/2026-12-panel-board-check.md`. A board
  that 404s three runs in a row becomes a dead candidate, probed weekly and reported, never
  silently (the dead-board rule, section 9, "Removed and dead boards").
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
  cohorts, US and non-US, all families; the agent filters), sorted by `posting_key`
  (amended 2026-12-01; was `job_id`), uncompressed. *Builder's call (Claude):* a single daily `postings.jsonl.gz` would add a
  new multi-MB blob to git history every day (gigabytes a year at census scale). Per-target
  sorted plain files change only where a board changed, and git's delta compression keeps
  the history small. The builder measures `.git` growth over the dry run and the first
  cohort week and records it in the PR; if it exceeds 50 MB a week, the feed moves to a
  release asset instead.
- `schema.json`: JSON Schema of a line, with `feed_version`. Amended 2026-12-01: the
  version is a `"MAJOR.MINOR"` string starting at `"1.0"`, and a breaking change is shipped
  as expand, then contract, instead of keeping an old file (see "Feed contract v1.0").
- `manifest.json`: `feed_version`, `generated_at`, `collection_run_id`, `row_count`,
  `schema_hash`, and `targets: [{name, last_successful_run}]`, so the agent can tell stale
  boards. (amended 2026-12-03, feed 1.1) Also `quality_gate` (`{passed, failed_checks}` or
  null) and per target `last_run_outcome` (`succeeded`, `partial`, `failed`, `skipped`, or
  null); see "Run status (feed 1.1, Van 2026-12-03)".
- `CHANGELOG.md`: one entry per `feed_version`, newest first (added 2026-12-01).

Fields per posting (public data only):

| Field | From |
| --- | --- |
| `posting_key` | `<source>:<target>:<external_id>`, the line's identity (2026-12-01) |
| `job_id`, `source`, `external_id`, `url` | Silver metadata/source |
| `company`, `title`, `location`, `country`, `region`, `city`, `workplace_type` | Silver |
| `country_source` | Silver `location.country_source`: `stated`, `matched`, `default`, null when `country` is null (2026-12-01) |
| `description` | Silver `clean_text` (HTML stripped), matching the agent's `Posting.description` |
| `employment_type`, `experience_level`, `seniority`, `family` | Silver normalization |
| `salary_min`, `salary_max`, `salary_currency`, `salary_period` | Silver, annualized (for B2); all four null when no amount is stated |
| `salary_min_posted`, `salary_max_posted`, `salary_period_posted` | Silver, the amounts and period as posted (2026-12-01) |
| `posted_at`, `expires_at`, `first_seen_at` | Silver + lifecycle (`last_seen_at` and `lifecycle_status` dropped from lines by R2) |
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
  *2026-12-02 (after run #44 failed the gate at 71% known country):* country is read from
  more source evidence, never guessed. Workday's own `country` field counts as stated.
  A Greenhouse posting whose location names no country ("Hybrid", "Distributed",
  "In-Office") takes its country from the posting's office list when every office is in the
  same country (`country_source: matched`); offices in several countries leave it unknown (null, or `default` when the text names a city).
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

### Feed contract v1.0 (Van, 2026-12-01)

job-search-agent's follow-up to the Task 5 report (project upload "jmip-task5-asks.md")
made seven requests; Van said yes to all of them on 2026-12-01. Not requested, because the
agent handles them itself: ISO-2 country codes, a constant `lifecycle_status`, a stated-hours
field, filling `expires_at`, and any schedule change. *Builder's call (Claude)* marks a
choice the requests left open; each one is listed in section 15 for Van's sign-off.

1. **Ship now on the original targets.** Part D ships before the census cohort, on the 18
   original targets plus any watchlist targets. Census boards join later as new
   `postings/<target>.jsonl` files and new `targets` entries in `manifest.json`. Adding
   targets or cohorts does not change `feed_version`, so the agent changes nothing when the
   census starts. Section 13 shows the new order.

2. **Stable identity.** The rules above ("Stable posting id") stand, with two additions:
   - The line key stays `<source>:<target>:<external_id>`, as PR #32 recorded. The agent
     asked for `source:external_id`. *Builder's call (Claude):* keep the target in the key,
     because external ids are unique per board, not per source: a Workday requisition id
     such as `R12618` can repeat across tenants. The agent keys on `posting_key`, and
     `source` and `external_id` stay on every line. A target's `name` is frozen once it
     appears in the feed: renaming one changes the keys of its lines, which is a MAJOR change.
   - *Builder's call (Claude):* `first_seen_at` on a line is the earliest `first_seen_at`
     among the Silver records that share its `posting_key`. Without this, an edited title
     or location would look like a new posting to the agent ("new since my last run"), and
     B4 survival would count the posting from the edit, not from when it opened.

3. **Salary as posted.** The annualized fields stay, because B2 needs one unit. Next to
   them, each line gets `salary_min_posted`, `salary_max_posted` (numbers as stated) and
   `salary_period_posted` (`hourly`, `monthly` or `yearly` as stated or found in the salary
   text). Rules:
   - No amount stated: all seven salary fields are null, including `salary_currency` and
     `salary_period`. Today Silver defaults currency to `USD` and period to `yearly` even
     with no salary; the feed writer stops passing those defaults on. Silver keeps them,
     since its consumers read the amounts first.
   - An amount stated with no period: `salary_period_posted` is null, and the annualized
     fields assume `normalization.default_period` (`yearly`) as they do today.
   - An amount stated with no currency: `salary_currency` is the configured default
     (`currencies.default` in `config/salary.yaml`, `USD`), as today.
   - The posted values are kept in Silver `SalaryInfo` (new fields
     `posted_min_amount`, `posted_max_amount`, `posted_pay_period`), set by the normalizer
     before it annualizes. They come from the same payload, so they stay out of
     `content_hash` and the semantic signature, and the one-time rewrite of old Silver
     files does not count as an update (the R7 pattern from Milestone 2).

4. **Versioning.** `feed_version` is a `"MAJOR.MINOR"` string, starting at `"1.0"`, in
   `manifest.json` (the value the agent checks) and in `schema.json`.
   - MAJOR (breaking): a field removed or renamed; a field's type changed, including a
     field becoming nullable; a field's meaning or unit changed (for example salary no
     longer annualized); an enum value removed or renamed; the `posting_key` format
     changed; the file layout or path changed.
   - MINOR (additive): a field added; an enum value added; a new file in `gold/feed/` (for
     example `market_context.json`); a nullable field becoming always filled. The agent's
     tolerant reader ignores unknown fields; it must also map an unknown enum value to its
     own "unknown" (to be confirmed by the agent).
   - No version change: new targets or cohorts, changed values from tuning
     (`skills.yaml`, `titles.yaml`, requirement rules), and data fixes within a field's
     existing meaning. Tuning that moves values a lot is noted in `CHANGELOG.md` without a
     version bump.
   - `gold/feed/CHANGELOG.md` holds one short entry per version, newest first: version,
     date, what changed, and what a consumer must do. Its source is
     `config/feed/CHANGELOG.md` in this repo; the Gold build copies it byte for byte, so it
     changes in jmip-data only when edited here.
   - **Retention.** *Builder's call (Claude):* a breaking change ships as **expand, then
     contract**, instead of keeping an old file. The new field (or new meaning under a new
     field name) ships first as a MINOR version next to the old one; `schema.json` marks
     the old field `"deprecated": true` with its removal date; at least 4 weeks later the
     old field is removed in the MAJOR version. Before the first collect run that writes
     the MAJOR version, the last old-format jmip-data commit is tagged `feed-v<MAJOR>-final`
     (for example `feed-v1-final`), which a consumer can still read by sparse clone at that
     tag. Options considered:

     | Option | `.git` cost for the 4 weeks | What the consumer reads meanwhile |
     | --- | --- | --- |
     | (a) Parallel `v1/` and `v2/` folders, both written daily | Every changed line written twice; the working tree doubles (about 70 to 140 MB of feed at census scale), straining the 50 MB-a-week budget | Live data in both formats |
     | (b) Old files frozen in `gold/feed/v1/` | About zero: git reuses the same blobs | Stale data, ageing by the day |
     | (c) Expand, then contract, plus a tag (recommended) | Only the duplicated fields, for 4 weeks; the tag costs nothing | Live data; nothing breaks for 4 weeks |

     A change that cannot be expressed as a new field (a file layout change, such as the
     move to a release asset in the bloat rule above) is the exception: it writes both
     layouts for 4 weeks, and the builder measures the `.git` cost first.

5. **Schema hash.** `schema_hash` is `"sha256:"` followed by the lowercase hex SHA-256 of
   the exact bytes of `gold/feed/schema.json`. *Builder's call (Claude):* the prefix is
   kept, so the algorithm can change later without a new field. The writer serializes
   `schema.json` deterministically (UTF-8, sorted keys, 2-space indent, LF line endings,
   one trailing newline), so the hash changes only when the schema does; jmip-data's
   `.gitattributes` (`* text=auto eol=lf`) keeps the bytes the same on a Windows checkout.

6. **Country source.** Each line carries `country_source` (`stated`, `matched`,
   `default`; null when `country` is null), from PR #31, so a defaulted `United States`
   can be told apart from a stated one.

7. **Watchlist-only queries.** Watchlist entries on queried sources (Workday, Phenom,
   NextEra) get extra queries such as "part time", "research assistant" and "student",
   because part-time and lab roles there rarely match the 9 market queries.
   - *Builder's call (Claude):* the queries live in jmip-data `config/watchlist.yaml`
     under a new `queries:` list (same fields as `collection.yaml` queries), not in the
     public `config/collection.yaml`. They describe the kind of job Van looks for, which is
     personal like the watchlist itself, and the agent can propose changes to them in the
     same watchlist PR.
     Public CI logs name them only as `watchlist#<hash>`, like watchlist targets.
   - *Approved by Van, 2026-12-02:* they start once Van (or the agent's watchlist PR) adds
     a `queries:` list to jmip-data `config/watchlist.yaml`; until then nothing changes. The
     starting list is narrow data, analytics and ML role titles, kept in that private file
     only and never listed in this repo.
   - They run only on **watchlist-only** targets (cohort `watchlist`), which market
     estimates already exclude. A public board that is also on the watchlist does not get
     them, so no query outside the 9 market queries ever adds postings to a market target.
   - They share the target's per-run queried cap (50 today), filled round-robin with the
     market queries, and the Workday 429 skip rules apply to them as to any query.
   - Run time: three more searches per watchlist Workday, Phenom or NextEra target per run,
     within the 100-minute estimate rule.
   - Run time, watchlist budget (*Builder's call (Claude), 2026-12-02*): watchlist-only
     targets run after every market target, rotated daily by run date (census, one-request
     watchlist boards before queried ones); no watchlist-only
     target starts after 95 minutes, and a running one stops after 10 minutes or 4
     throttled requests in a row (`watchlist_budget` in `collection.yaml`). Run #45
     (2026-12-02) hit the 120-minute timeout with nothing saved because watchlist Workday
     targets got HTTP 429 on almost every request and succeeded only after about 75 seconds
     of retries, so the failed-search streak rule never fired.

**Run status (feed 1.1, Van 2026-12-03).** Van chose "Fix both (feed 1.1)" at
job-search-agent's request to tell a real gap from a bug. Run #46 (2026-12-02): a watchlist
Workday target was stopped by the watchlist run budget ("4 throttled requests in a row")
before it fetched any posting, yet the 1.0 manifest showed a fresh `last_successful_run` and
the target had no postings file, which read as zero open jobs. Run #44 (2026-12-02) failed
the quality gate (`known_country_coverage` 0.71 below 0.85) and still pushed the feed, with
no sign of the failure in the manifest. Feed 1.1 is additive and changes no line:
- Each manifest target has `last_run_outcome`: `succeeded`, `partial` (the target's run
  `succeeded` flag is true but the budget stopped it, `budget_stop` is set), `failed`,
  `skipped`, or null when the target is not in this run's summary.
- `last_successful_run` advances only on `succeeded`. A `partial` or `failed` target keeps
  its previous value, so the date names the last run that fetched the target in full.
- Top-level `quality_gate` is `{passed, failed_checks}` (sorted metric names) or null when
  the build had no quality summary. `failed_checks` lists the rule-based blocking checks
  that failed; while the Bayesian gate is advisory, `passed` is false exactly when it is
  non-empty. `collect_candidates.py` runs the quality gate before the
  feed and passes its summary in. The feed is still written when the gate fails; the
  manifest says so, and the agent reports it.
- The agent treats a `partial`, `failed` or `skipped` target's lines as from its
  `last_successful_run`, and a target with no file and an outcome other than `succeeded` as
  unknown, not empty.

**Removed and dead boards (approved by Van, 2026-12-02; built 2026-12-16).** The dead-board
rule is built; its confirmed design, with the exact thresholds and decisions, is
`docs/design/2026-12-15-dead-board-rule.md`. Every target gets a board state after every run
(`ok`, `stale`, `suspicious`, `dead_candidate`, `dead`), shown in the run summary, Pipeline
operations, `scripts/board_status.py` and, as `board_state`, on each feed manifest target
(feed 1.2). A person confirms a dead board with `dead_since` on its target; it then leaves
the feed (its file is deleted, its manifest entry stays) and the market statistics, keeps
its Bronze and Silver history, and is probed weekly so it revives by itself. A board that is
removed from config or still in its dry run keeps its entry in `manifest.targets` with its
`last_successful_run`, so the agent can see how old the data is and nothing disappears
silently. The rule as relayed on 2026-12-02:

- *Stale:* 3 straight failed or empty collects, shown in the run log.
- *Dead:* 14 days with no successful collect, or a hard 404 / board-not-found on 3
  straight runs. Dead boards leave the feed and the market statistics but keep their
  Bronze history.
- Nothing is removed automatically: a person confirms each dead board. A board that
  succeeds again revives automatically.
- Zero jobs for 7 or more days is flagged as suspicious, not dead.

**Landing time, consumer facts.** The feed is written by the Gold build inside the daily
collect job and pushed when the job ends. Since 2026-11-16 (Workday 429 backoff), runs on
the agent's Mon/Wed/Fri days finished between 3:12 PM and 7:24 PM ET; Mondays start latest
(Nov 23 at 5:58 PM, Nov 30 at 7:24 PM). Census runs will take longer by an amount the
50-board dry run will measure. A 5 PM ET read therefore often sees the previous run on a
Monday; the agent checks `manifest.generated_at` and its 8 AM ET catch-up run picks up late
collections. The schedule stays at 10:17 UTC. The agent is a tolerant reader; its required
fields are `company`, `title`, `url`, `description`, `workplace_type`, `country` (nullable)
and `first_seen_at`.

Access (decided 2026-12-01): the agent's scheduled runs read `gold/feed/` through a sparse,
shallow clone with a fine-grained token (Contents read-only, jmip-data only) that Van
creates. Watchlist changes are pull requests from an interactive chat. JMIP pushes nothing
to the agent.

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
2. Part B config and runner change, `check_board.py` (merged, PR #31). Then, in parallel:
   - Part D feed on the original targets (amended 2026-12-01, Van): stable identity,
     as-posted salary, the feed writer, then watchlist-only queries. It waits only on
     Van's sign-off of the amended section 9.
   - The candidate board list, 50-board dry run (manual workflow dispatch), then the first
     cohort. Families (section 7) are settled before this ships, because changing them
     after the first cohort breaks trend continuity. Census boards join the feed with no
     consumer change.
3. (Was "Part D feed"; moved into step 2.)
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

Builder's calls in section 9, "Feed contract v1.0", all **approved by Van on 2026-12-01** (PR #33):

1. Keep `posting_key` = `<source>:<target>:<external_id>` (target names frozen once in the
   feed), and the agent keys on it instead of `source:external_id`.
2. A line's `first_seen_at` is the earliest among records sharing its `posting_key`.
3. Retention by expand, then contract, plus a `feed-v<MAJOR>-final` tag in jmip-data,
   instead of a kept old file.
4. `schema_hash` written as `sha256:<hex>`.
5. Watchlist-only queries live in private `config/watchlist.yaml` and run only on
   watchlist-only targets.

Decided by Van on 2026-12-02 (before merging PR #35):

6. Removed, disabled and dry-run boards stay in the feed and manifest with their
   `last_successful_run` until the dead-board rule in section 9 is built (before the panel
   window starts). Built on 2026-12-16 (`docs/design/2026-12-15-dead-board-rule.md`,
   confirmed by Van that day): only a board a person confirms dead leaves the feed; its
   manifest entry stays with `board_state: dead`.
7. Watchlist-only queries start once a `queries:` list is added to jmip-data
   `config/watchlist.yaml`; the list stays private.
