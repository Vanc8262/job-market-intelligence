# Job Market Intelligence Platform

Job Market Intelligence Platform (JMIP) is a local, configuration-driven system that
collects job postings from public applicant-tracking-system (ATS) feeds, preserves the
source evidence, turns it into canonical market data, and reports on the market for
technical and data roles in the United States. Every estimate it publishes is meant to come
with its uncertainty.

JMIP is primarily a **Bayesian machine-learning project**: its analytics move from fixed
rules toward Bayesian models that report uncertainty and keep a human in the loop
(Phase 8). Deep-learning components may be added in later phases.

It also publishes a versioned posting feed that the separate job-search-agent project
reads. Finding, comparing and applying to individual postings happen there, not in JMIP.
The earlier resume and application workflow (Phase 6, Priority and Phase 8 B3) was retired
on 2026-12-03 and is preserved at tag `v1.0-candidate-workflow`.

Supported source families: **Greenhouse, Lever, Ashby, Workday, NextEra Energy, and
Phenom-backed career sites**.

## System Flow

For the module and data-flow picture, see the
[architecture diagram in Lucidchart](https://lucid.app/lucidchart/ce96d19b-4eba-486c-9da7-4902480efa64/view)
(also in the repo as [`docs/architecture/jmip-architecture.drawio`](docs/architecture/jmip-architecture.drawio)
for draw.io and as a [PNG](docs/architecture/jmip-architecture.png)). The
[earlier chart](https://lucid.app/lucidchart/cbbc8919-a380-4d43-b68f-759b40ae9853/view)
shows the architecture at tag `v1.0-candidate-workflow`, before the market refocus.

```text
Configured targets (census boards + queried sources)
                  |
                  v
        Extract and preserve Bronze
                  |
                  v
       Normalize and validate Silver
                  |
          +-------+-------+
          |               |
          v               v
   Lifecycle tracking   Data-quality gateway
          |               |
          +-------+-------+
                  v
   Gold: market summaries, feed
                  |
          +-------+-------+
          |               |
          v               v
   Dashboard: market    Feed for job-search-agent
   and pipeline views   (gold/feed/)
```

| Layer | Contract | Location |
| --- | --- | --- |
| Bronze | Immutable source responses and audit evidence | `data/bronze/` |
| Silver | Validated, normalized, deduplicated job postings | `data/silver/` |
| Gold | Market summaries, lifecycle, quality, and the feed | `data/gold/` |

All layers are stored as JSON. Everything under `data/` and `logs/` is local runtime
state and is excluded from version control. With `JMIP_PIPELINE_DATA_DIR` set (see
[Scheduled Collection](#scheduled-collection-github-actions)), Bronze, Silver, Gold and
checkpoints live in the `jmip-data` clone instead.

## Project Status

| Phase | Outcome | Status |
| --- | --- | --- |
| 1. Foundation | Typed configuration, canonical models, storage, logging, extractor contract | Complete |
| 2. Acquisition | Six ATS extractors, census and queried collection, immutable Bronze collection | Complete |
| 3. Transformation | Bronze-to-Silver normalization, deduplication, and validation | Complete |
| 4. Intelligence | Lifecycle, Gold summaries, and quality gateway | Complete |
| 5. Reporting | Dashboard: market views and pipeline status | Complete |
| 6. Candidate workflow | Resume ingestion, review, and application comparison | Retired to tag `v1.0-candidate-workflow`; lives on in job-search-agent |
| 7. Bayesian evaluation | Labeled benchmark sets, accuracy with credible intervals, calibration checks, and model comparison | Re-pointed to taxonomy accuracy (role family, seniority, skills, country); label machinery in `labeling/` |
| 8. Bayesian analytics | Bayesian quality gate, skill shares, salary, survival, and trend models (stages B0–B5) | B0–B1 complete; B3 retired with Phase 6; B2, B4, B5 next, as data allows |
| 9. Deep learning | Title and skill embeddings (for example JobBERT or ModernBERT) as inputs to the Bayesian models | Future; feeds taxonomy normalization first |
| New: Market report | A weekly public page built from Gold | After B2 |

The market refocus that set this direction is described in the
[design](docs/design/2026-11-28-market-refocus-design.md) and the
[build plan](docs/superpowers/plans/2026-11-28-market-refocus-build-plan.md). The headline
question is skill demand: which skills are rising or falling in demand, by role family,
with intervals. Pay (B2) and time to close (B4) follow.

Phase 7 evaluates every model the Bayesian way: accuracy and agreement are reported as
posterior distributions (Beta-Binomial) with credible intervals, predicted probabilities
are checked for calibration (Brier score, reliability curves), and competing Phase 8
models are compared with PSIS-LOO. After the refocus the labeled sets are postings (is the
role family, seniority, skill list and country right?), built on the item-agnostic
`labeling/` package (seeded stratified queue, append-only label store, SHA-256 snapshots,
population-weighted rates).

### Phase 8: Bayesian Analytics

Each stage starts when its data exists. Every model is versioned in config, must pass a
diagnostics gate (R-hat ≤ 1.01, bulk/tail ESS ≥ 400, no divergences), and stays advisory:
changing a weight or threshold remains a human edit to YAML.

| Stage | Model | Replaces or extends | Starts when |
| --- | --- | --- | --- |
| B0 Foundation | `bayesian/` package, `config/bayesian.yaml`, diagnostics gate, tests | — | Complete |
| B1 Quality and skills | Beta-Binomial quality gate; empirical-Bayes skill-share shrinkage | Fixed ratio thresholds; raw skill shares | Complete (SciPy only) |
| B2 Salary | Hierarchical log-salary model (family, seniority, region, employer) | Disclosed-pay statistics only | ~100 US technical postings with pay in the panel |
| B4 Posting survival | Weibull survival with employer/source pooling | Fixed `missing_runs_before_removed` | ~100 observed removals in the panel |
| B5 Market trends | Negative-binomial trends and changepoint detection | Per-run snapshots | 8–12 weeks of census panel data |

B3 (Bayesian relevance weights for the resume ranking) was retired with Phase 6; its design
and code are kept only at the tag `v1.0-candidate-workflow`.
`bayesian/evaluation.py` (PSIS-LOO, LOO Brier score, reliability bins) stays for the next
sampled models.

Stack: NumPy and SciPy for the conjugate B1 models (always installed); PyMC 6 with
nutpie, ArviZ 1.0, and Bambi for sampled models from B2 on, as the optional `bayes`
extra (`pip install -e ".[bayes]"`). The full research and design notes live in the
*JMIP Bayesian ML Integration Plan* doc.

**B0 foundation (`bayesian/`, `config/bayesian.yaml`).**
- `diagnostics.py`: rank-normalized split R-hat (bulk and folded), bulk ESS, and tail
  ESS following Vehtari et al. (2021), implemented with NumPy/SciPy and checked against
  ArviZ in the tests. `check_inference_data()` gates any PyMC/ArviZ fit on R-hat ≤ 1.01,
  bulk and tail ESS ≥ 400, and zero divergences.
- `beta.py`: conjugate Beta-Binomial posteriors (mean, credible interval, probability of
  meeting a threshold) and empirical-Bayes priors fitted by maximum marginal likelihood.
- `records.py`: every Bayesian output carries a model card (name, stage, version,
  settings hash, advisory flag).

**B1 quality and skills.**
- *Quality gate* (`bayesian/quality.py`): each coverage or failure rate in
  `data_quality.yaml` gets a posterior and a verdict from the probability that the true
  rate meets its threshold: pass (≥ 90%), fail (≤ 10%), or uncertain. Each coverage rate
  is broken down by employer with an empirical-Bayes prior, naming the employers most
  likely below threshold. Shown under *Pipeline operations → Data quality*. With
  `mode: advisory` (default) the rules still decide; `mode: enforce` lets the Bayesian
  verdicts decide coverage checks. All-or-nothing thresholds (100% or 0%) stay rules.
- *Skill shares* (`bayesian/skills.py`): every top skill's share comes with a credible
  interval, and its share within each role family is shrunk toward the skill's typical
  share across families, so a family with six postings is not reported as "100% ask for
  Python". Shown under *Market intelligence → Skills*.

## Design Principles

- **Source-agnostic core:** every adapter emits the same canonical `JobPosting` model.
- **Configuration over hard coding:** targets, taxonomy, thresholds, and weights live in YAML.
- **Immutable evidence:** Bronze responses are preserved and never rewritten in place.
- **Typed boundaries:** Pydantic validates canonical, lifecycle, and feed data.
- **Idempotent processing:** unchanged inputs do not create duplicate canonical state.
- **Evidence-first estimates:** every number shown says what produced it (counts, sample
  size, interval, and the skills or rules behind it).
- **Explicit quality gates:** blocking thresholds fail instead of silently lowering quality.
- **Compliance-aware collection:** sources declare an access policy; automation is allowlisted.
- **Local by default:** the dashboard binds to `127.0.0.1` and rejects foreign hosts and origins.

## Setup

Requirements: Windows PowerShell (or any shell), Python 3.12 or newer, and internet access
for live collection. Node.js is optional and only used to syntax-check the dashboard script.

These steps assume the project lives in `%USERPROFILE%\Projects\job-market-intelligence`
and is edited in Visual Studio Code.

```powershell
git clone https://github.com/Vanc8262/job-market-intelligence.git "$env:USERPROFILE\Projects\job-market-intelligence"
cd "$env:USERPROFILE\Projects\job-market-intelligence"
py -m venv .venv                      # or: python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
Copy-Item .env.example .env           # optional overrides
.\.venv\Scripts\python.exe scripts\verify_project.py
.\.venv\Scripts\python.exe scripts\run_pipeline.py
```

**VS Code.** Open the folder (or a multi-project `.code-workspace` that includes it) and
choose `.venv\Scripts\python.exe` with *Python: Select Interpreter*. Recommended
extensions: Python, Pylance, Python Debugger, Ruff, and Jupyter. Pytest discovery works
from the project root; new terminals activate `.venv` automatically.

If several projects share the `Projects` folder, a `setup-venvs.ps1` helper in that
folder can rebuild this one environment with
`powershell -ExecutionPolicy Bypass -File .\setup-venvs.ps1 -Only JMIP` (add `-Recreate`
to start from a clean `.venv`).

`run_pipeline.py` validates configuration and logging only; it does not collect jobs.
Use `requirements.txt` instead of `requirements-dev.txt` for a runtime-only install.

Scripts resolve `data/` and `logs/` against the project folder, so they can be run from
any working directory.

## Configuration

| File | Purpose |
| --- | --- |
| `config/extractors.yaml` | Company targets, identifiers, enablement, and order; every target needs `cohort` (YYYY-MM-label), `added_on`, `industry` (from `collection.yaml` `industries`) and `size_band` (`<200`, `200-1k`, `1k-10k`, `10k+`) |
| `config/sources.yaml` | Source endpoints, access policies, rate limits, volatile fields, and enablement |
| `config/collection.yaml` | Technical families, census vs queried sources, named market queries, per-target caps, `board_status` thresholds (dead-board rule), `watchlist_budget`, industries |
| `config/titles.yaml` | Title families (`family_rules`), aliases, and seniority normalization |
| `config/skills.yaml` | Skill taxonomy, aliases, and `ambiguous` rules (R, C, Go, Excel, …) |
| `config/requirements.yaml` | How requirement lines are found in a posting and classified (boilerplate, concepts, fields of study, traits, synonyms) |
| `config/companies.yaml` | Employer aliases and legal suffix handling |
| `config/locations.yaml` | Geography, country aliases, and workplace normalization |
| `config/salary.yaml` | Currency, pay-period, and annualization rules |
| `config/lifecycle.yaml` | Missing-run and removal behavior |
| `config/data_quality.yaml` | Blocking and advisory quality thresholds |
| `config/bayesian.yaml` | Bayesian mode (advisory or enforce), credible level, diagnostics thresholds, quality-gate and skill-share settings |
| `config/feed.yaml`, `config/feed/` | Posting feed settings, the committed schema per `feed_version`, and the feed changelog |
| `config/settings.yaml` | Paths, retries, and processing limits |
| `config/logging.yaml` | Console and rotating file sinks |

Every file is validated by a Pydantic model in `utils/config.py` that rejects unknown keys.

`collection.yaml` splits sources into two modes. Census sources (Greenhouse, Lever, Ashby)
publish whole boards, so the market-wide census lists every posting on a board up to the
census cap. Queried sources (Workday, Phenom, NextEra) only answer searches, so they are
collected with the nine named market queries, round-robin, up to the queried cap
(50 per target for now; the design target of 150 waits until a 50-board dry run shows the
daily run fits in 120 minutes).

**Private watchlist.** Employers tracked for the owner but kept out of the public market live
only in the data repository, `<jmip-data>/config/watchlist.yaml` (same fields as
`extractors.yaml`, cohort forced to `watchlist`); they are never listed in this repository,
are merged in at run time, never enter market estimates, and appear in logs only as
`watchlist#<hash>`.

The same file can hold a `queries:` list (the fields of `collection.yaml` queries, without
`targets`). These extra searches run only on watchlist-only targets of queried sources
(Workday, Phenom, NextEra), after the nine market queries and sharing the same queried cap
and 429 rules; a public board that is also watchlisted never gets them, and a
`--query-name` subset run (a debugging tool) skips them. A name that repeats
a market query name is rejected, and logs name each one only as `watchlist#<hash>`. An
illustration of the format (invented entries, not a real list):

```yaml
targets:
  - name: example-watch-workday
    source: workday
    company_name: Example Watch Co
    host: https://examplewatch.wd1.myworkdayjobs.com
    tenant: examplewatch
    site: careers
queries:
  - name: part-time
    query: part time
  - name: student
    query: student
```

A run that searches every enabled query (no `--query-name` subset) reports `full_scope` per
target, so lifecycle still ages postings recorded under an earlier set of watchlist queries.
A full run likewise ages entries recorded by earlier `--query-name` subset runs, or found only
by a query that has since been disabled in `collection.yaml`.

**Watchlist run budget.** Watchlist-only targets run after every market target (census, one-request
watchlist boards before queried ones, each group in an order rotated by the run date), and are bounded by `watchlist_budget` in `collection.yaml`: after
`stop_after_minutes` (95) since the run started no watchlist-only target starts (it is listed
as `skipped: budget` under `budget_skipped_targets`, not as a failure); a running one stops
searching and fetching after `target_minutes` (10) or after `throttled_request_limit` (4)
requests in a row that needed an HTTP 429 retry, and its `budget_stop` says why. Postings
already fetched are kept, and a target whose searches were cut does not age its postings.
The budget is also checked before every HTTP request and retry wait, so a long paginated
search or a slow retry stops mid-search (recorded as skipped, not failed), and no retry waits
longer than `max_retry_wait_seconds` (60, `settings.yaml`) whatever `Retry-After` asks. A
partly cut target still counts as succeeded for board health and the lifecycle: the postings
it fetched are current and are not aged. The feed manifest marks it `partial` and does not
advance its `last_successful_run`. For board health, a target cut after its searches answered
is a normal success (an empty one when they found nothing); a target cut before any search or
listing answered is not an attempt, so board health records nothing for it.

**Board health.** Every run gives each target a board state (the dead-board rule,
`docs/design/2026-12-15-dead-board-rule.md`). `gold/collection/board_health.json` keeps each
target's dates (first, last, last successful and last non-empty attempt) and its streaks of
failed-or-empty runs and of HTTP 404 runs; the laptop run keeps its own copy under
`collection/local/`. An attempt is a run that got an answer from the board: a skipped target
(budget, throttle stop, waiting for its probe) neither extends nor resets a streak, and neither
does a target the watchlist budget stopped before any search or listing answered; calendar
days still count. A target cut after its searches answered is a success (empty if it found no
references). Entries written before the board states existed start their 14-day and 7-day
clocks at their first run after the change. The thresholds are in `board_status` in
`collection.yaml`:

| State | When |
| --- | --- |
| `ok` | none of the below |
| `stale` | `stale_after_runs` (3) straight attempts failed or found 0 postings |
| `suspicious` | the board answers, but with 0 postings for `suspicious_zero_days` (7) days or more; never dead on this alone |
| `dead_candidate` | `dead_after_days` (14) days since the last successful collect, or `dead_after_404_runs` (3) straight 404 (board not found) runs |
| `dead` | a person confirmed it with `dead_since` |

A dead candidate is listed for a person to decide; it is never dropped on its own. A 14-day
candidate keeps being collected in full; a 404 candidate is probed weekly (below). Both stay in
the feed until a person confirms. To confirm a dead board, add `dead_since: YYYY-MM-DD` (not
after today, UTC) and an optional short `dead_reason` to its target, in
`config/extractors.yaml` for a public board or in jmip-data `config/watchlist.yaml` for a
private one. Set `dead_since` on or after the board's last non-empty date (`last_nonempty_on`
in `scripts/board_status.py`); an earlier date counts the board as revived at once. A watchlist
dead candidate shows only as `watchlist#<hash>`: find its target in the private jmip-data
`config/watchlist.yaml` (and `gold/collection/board_health.json`, or the `local/` copy, which
hold the real names); `utils.config.watchlist_label(name)` gives a name's label. A
`dead_since` on a watchlist entry that shares a public board's route is ignored: the public
target wins, so confirm that board in `config/extractors.yaml`. A dead board's postings leave
the market summaries (the Gold manifest counts them as `excluded_dead_board`) and its feed file
is removed; Bronze and Silver keep them.

A confirmed dead board, or a 404 dead candidate, is probed: it is asked once every
`probe_every_days` (7) days, after the other market targets (census boards with their normal
listing, queried boards with their first query only), and listed as `skipped: disabled` under
`disabled_targets` in between; `probed_targets` lists this run's probes. A probe that finds
postings (a success with postings dated after `dead_since`) revives the board: it returns to
`ok` and to Gold and the feed, with no YAML edit. The run summary lists it under `revived` so
a person can tidy the `dead_since` line. A probe that fails (a weekly 404) still counts as a
failed operation in the run's extraction failure rate, a small share. A changed `added_on`
resets a target's record, so a re-added board is collected again at once; Gold, the feed and
`scripts/board_status.py` read the old entry as fresh before that run. If a board health file
is unreadable or malformed, the collection run stops, while Gold, the feed and the reports read
it as empty (a warning without target names), so confirmed dead boards stay out.

Each run summary (`collection/latest.json`, and `collection/local/latest.json` for the laptop
run) carries a `board_states` block: counts per state, the target names per state, and
`revived`; watchlist boards appear only as `watchlist#<hash>`. Pipeline operations shows the
merged block (Collection view, "Board health"), with the dead candidates as "Awaiting
confirmation". `scripts/board_status.py` prints every configured target's state, dates and
counters as JSON (`--as-of YYYY-MM-DD` evaluates another day):

```powershell
.\.venv\Scripts\python.exe scripts\board_status.py
```

**Posting feed.** Each collection run (and `scripts/build_feed.py`) writes `gold/feed/` for
the separate job-search-agent project: `postings/<target>.jsonl` with one line per active
posting (public fields only, keyed by `posting_key` = `<source>:<target>:<external_id>`),
`schema.json` and `CHANGELOG.md`, copied byte for byte from `config/feed/schema-<feed_version>.json`
and `config/feed/CHANGELOG.md`, and `manifest.json` (`feed_version`, `row_count`,
`schema_hash`, `quality_gate`, and each target's `last_successful_run`, `last_run_outcome`
(`succeeded`, `partial`, `failed`, `skipped` or null) and, since feed 1.2, `board_state`). A
confirmed dead board's postings file is removed; its manifest entry stays. Settings are in `config/feed.yaml`; a file
is rewritten only when its bytes change. If any posting of a target fails to become a line,
that target's published file is left as it was (the run reports the failure), so a bug never
reads as closures. Changing the line format follows the MAJOR/MINOR rule in that changelog;
`tests/test_feed.py` fails when `FeedLine` no longer matches the committed schema. CI owns
the feed: a local `scripts/build_feed.py` run writes into the `jmip-data` clone, and the next
`scripts/sync_data.py` resets it to what CI published.

Each feed line carries the posting's requirement lines (at most `requirement_lines_limit`),
found and classified by `processors/requirements.py` with `config/requirements.yaml`: Lever
qualification lists, the lines under headings such as "What you'll need" and "Nice to have",
or cue sentences as a fallback; each tagged required or preferred and given a kind (`skill`,
`concept`, `degree`, `years`, `graduation`, `trait`, `text`). Benefits, legal notices,
diversity statements, scam warnings and company blurbs are filtered out as boilerplate. JMIP
only classifies the lines; comparing them with a person's experience happens in
job-search-agent.

**Targets file.** `JMIP_EXTRACTOR_TARGETS_FILE` (the `targets_file` input of the manual
collect workflow) names a YAML file that replaces `config/extractors.yaml` for the run, for
example a list of boards to try. It is not a sandbox: the run processes, rebuilds Gold and
pushes to jmip-data like a normal run. The file must also include the current targets,
otherwise their Bronze routes fail processing ("No configured extractor target matches
Bronze route") and the run exits nonzero. Postings from boards listed only in the file stay in
Silver afterwards (later runs bring no evidence to age them) as panel candidates.

`.env` may override `JMIP_ENVIRONMENT`, `JMIP_LOGGING_LEVEL`, `JMIP_STORAGE_DEFAULT`,
`JMIP_SCRAPING_MAX_RETRIES`, `JMIP_SCRAPING_CHECKPOINT_INTERVAL`, and
`JMIP_PIPELINE_DATA_DIR`.

Use target names from `config/extractors.yaml` with `--target`. Repeat `--target` or
`--query-name` to select several values.

### Source Access Policies

Every source in `config/sources.yaml` declares a typed compliance policy:

| Policy | Automated collection |
| --- | --- |
| `public_api` | Allowed through a configured public API |
| `partner_api` | Allowed only after partner access is authorized and enabled |
| `public_feed` | Allowed through the configured public career feed |
| `manual_import` | Automation is blocked |
| `unsupported_automation` | Automation is blocked |

`enabled_sources` is the automation allowlist. Configuration validation and the extractor
registry both reject enabled targets whose policy prohibits automation, and
`allow_disabled` cannot bypass that boundary. Indeed, LinkedIn, Handshake, iCIMS, Oracle
Recruiting, and SAP SuccessFactors are recorded with blocking or partner policies and
have no extractor.

## Recommended Workflow

### 1. Verify the project

```powershell
.\.venv\Scripts\python.exe scripts\verify_project.py
```

Runs Ruff, strict mypy, the test suite, a dashboard JavaScript syntax check, and a check
that the retired resume workflow left no trace outside the docs, without network access.
The same gate runs in GitHub Actions (`.github/workflows/quality.yml`).

### 2. Run a small live pipeline

```powershell
.\.venv\Scripts\python.exe scripts\collect_candidates.py `
  --query-name data `
  --target chewy-phenom `
  --limit-per-target 5
```

This performs collection, Bronze preservation, Silver processing, lifecycle updates,
Gold generation, the feed, and the quality gateway.

### 3. Run the configured pipeline

```powershell
.\.venv\Scripts\python.exe scripts\collect_candidates.py
.\.venv\Scripts\python.exe scripts\collect_candidates.py --limit-per-target 50
```

The first form runs all enabled targets and queries with the configured limits.

### 4. Confirm quality

```powershell
.\.venv\Scripts\python.exe scripts\check_data_quality.py
```

Inspect `data/gold/data_quality/latest.json` before relying on refreshed Gold outputs.

Census metrics in the report: `known_country_coverage` (share of market postings whose
country was stated or matched, not defaulted; at least 0.85), `duplicate_share` (at most
0.10), and `capped_boards` (census boards that hit the 2,000 cap; reported, not blocking).
Thresholds are in `config/data_quality.yaml`. Watchlist postings are left out of every
market metric.

### 5. Launch the dashboard

```powershell
.\.venv\Scripts\python.exe -m dashboard.app
```

Open [http://127.0.0.1:8765](http://127.0.0.1:8765). If that port is busy, add
`--port 8766`. Run it as a module (`-m dashboard.app`), not as `dashboard\app.py`.

## Scheduled Collection (GitHub Actions)

`.github/workflows/collect.yml` runs the full pipeline every day at 10:17 UTC and commits
Bronze, Silver, Gold (including the feed), and checkpoints to the private
`Vanc8262/jmip-data` repository (through a deploy key stored as the `JMIP_DATA_DEPLOY_KEY`
secret). It can also be run by hand from the Actions tab, with an optional per-target limit
and targets file. The job has a 120-minute timeout.

GitHub treats scheduled runs as best effort: from November to December 2026 the 10:17 UTC
cron started 4 to 13 hours late, after job-search-agent's 7:52 AM Eastern read. So since
2026-12-21 a free external scheduler, a cron-job.org job, starts the workflow at 10:17 UTC
through `workflow_dispatch` with `count_for_cadence=true`, using a fine-grained GitHub token
limited to this repository (Actions read and write). It ran alongside the earlier
Claude-project scheduled task for a week, started every run on time, and the Claude task was
paused on 2026-12-27. The cron stays as a backup: a scheduled run that finds a
`Collection <today>` commit already in jmip-data stops after its first steps, so a day is
never collected or counted twice. If the dispatch token expires or is revoked, the daily
runs fall back to that late cron until a new token is set in the cron-job.org job.

On your computer, clone the data repository next to the project and point JMIP at it:

```powershell
git clone https://github.com/Vanc8262/jmip-data.git ..\jmip-data
Add-Content .env "JMIP_PIPELINE_DATA_DIR=../jmip-data"
.\.venv\Scripts\python.exe scripts\sync_data.py   # pull, then rebuild Gold
```

`sync_data.py` resets the clone to the collector's latest commit (Gold files rebuilt
locally are derived and safe to discard), then rebuilds the Gold market summaries from the
pulled Silver records. `--skip-pull` only rebuilds Gold. Posting labels live in the clone
too, so it refuses (exit 1, nothing reset) while `labels/` has uncommitted changes or the
clone has commits not yet on `origin/main`; commit and push the labels first
(see "Posting labels" below).

**Choosing a cadence.** Each scheduled run is logged to `gold/cadence/observations.jsonl`.
`scripts/cadence_report.py` replays the daily history as weekly and biweekly schedules and
reports, per schedule, the share of postings it would have missed entirely, how many days
later it would have discovered postings, how long removed postings would still look open,
and the Actions minutes it would use. After 28 days of daily runs it recommends the
slowest schedule that misses at most 5% of postings. The latest report is in the data
repository's `CADENCE.md` and in each run's summary. To change the schedule, edit the
`cron` line in the workflow (weekly: `17 10 * * 1`; every other week is not expressible
in cron, so use weekly plus a week-number check, or the 1st and 15th: `17 10 1,15 * *`).

## Local Workday watchlist collection

Workday throttles GitHub's runner addresses (HTTP 429 on the first request of every run), so
watchlist-only Workday boards are collected from this computer instead. The GitHub run leaves
them out and lists them as `local_targets` in its collection summary.
`scripts\collect_local.ps1` keeps its own clone of the data repository at
`%LOCALAPPDATA%\jmip\jmip-data-collector` (override with `-DataDir`; `-Remote` defaults to
`https://github.com/Vanc8262/jmip-data.git`). It never touches your `..\jmip-data` clone and
refuses to run against it. Each run resets the clone to `origin/main`, runs
`collect_candidates.py --local`, commits only `bronze/`, `checkpoints/` and
`gold/collection/local/` (anything else changed: it stops without committing), and pushes with
up to 3 rebase retries. If the collection is still running 330 minutes after the script started
(`-CollectTimeoutMinutes`; for example the lid was closed and the laptop slept), the script stops it, drops any data file the stop cut short, and still
saves the rest; fetch and push give up on a dead connection after a minute, and git never waits at a
sign-in prompt (with a saved GitHub sign-in nothing changes; a lost one now fails the run, shown in the step log). Each step's time goes to
`logs\collect_local_<date>_steps.log` as it happens, so a run the task limit stopped still shows where it got to.
The transcript is `logs\collect_local_<date>.log`; error text from git and Python goes to the
console and to `logs\jmip.log` / `logs\errors.log`, not the transcript. The task runs only
while you are logged on (intended: it uses your git sign-in). The script warns (and still runs)
when this project checkout is not on `master`, because lifecycle matches the collected data to Silver
built by master's code. The console and transcript summary names each watchlist board only as
`watchlist#<hash>` and lists no references; the full summary stays in `gold/collection/local/latest`.

Run it once by hand, then check the result in the clone:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\collect_local.ps1
Get-Content "$env:LOCALAPPDATA\jmip\jmip-data-collector\gold\collection\local\latest.json"
```

Then register the daily task (10:00 AM local time; runs as soon as possible after a missed
start; only with a network; on battery too; stops after 6 hours):

```powershell
$root = (Get-Location).Path
$action = New-ScheduledTaskAction -Execute 'powershell.exe' `
  -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$root\scripts\collect_local.ps1`"" `
  -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -Daily -At 10:00AM
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -RunOnlyIfNetworkAvailable `
  -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 6)
Register-ScheduledTask -TaskName 'JMIP local collection' -Action $action `
  -Trigger $trigger -Settings $settings
```

The 6-hour limit exists because the local run is deliberately slow: `local_collection.rate_limit_per_minute`
in `config/collection.yaml` (10, one request every 6 s) replaces Workday's 30 per minute, which drew
many HTTP 429 retries. Expect about 8 minutes per board (77 requests); omit the key to use each
source's own rate. After a board stops on the throttled streak (4 throttled requests in a row)
the run waits `local_collection.throttle_cooldown_minutes` (10) before the next board, because
Workday throttles the laptop's address across employers for a while. With retries, budget about
14 minutes per board plus 10 per throttle stop. In practice 14 boards took 4 to 7 hours
(2026-12-13 to 12-18), and a run the task limit stops is lost: the script never reaches its
commit. So the run has its own cap, `local_collection.stop_after_minutes` (300): after 5 hours
no board starts and a running one stops, the script commits and pushes what it has, and the
boards the cap cut (`deferred_targets` in `gold/collection/local/latest.json`) go first the next
day. Keep the cap about an hour under the task limit. To change the limit on an already
registered task (this keeps its other settings):

```powershell
$task = Get-ScheduledTask -TaskName 'JMIP local collection'
$task.Settings.ExecutionTimeLimit = 'PT6H'
Set-ScheduledTask -InputObject $task
```

The task ran at 1:00 PM until 2026-12-12, when it moved to 10:00 AM so that a 14-board run
ends in the afternoon. To change the time of an already registered task:

```powershell
Set-ScheduledTask -TaskName 'JMIP local collection' -Trigger (New-ScheduledTaskTrigger -Daily -At 10:00AM)
```

Data collected here reaches Silver, Gold and the feed on the next GitHub run, so it is up to a
day late. Each local summary is applied to posting lifecycle once, so a few days with the
laptop off do not age postings repeatedly.

## Pipeline Commands

Collect Bronze only:

```powershell
.\.venv\Scripts\python.exe scripts\collect_candidates.py --skip-downstream
```

Dry-run check of a Greenhouse, Lever, or Ashby board before adding it (writes nothing). It
exits 0 only when the board answers, has postings, and has some US postings; otherwise it
exits 1 with the reason (`board did not answer`, `no postings`, `no US postings`):

```powershell
.\.venv\Scripts\python.exe scripts\check_board.py greenhouse <token> --company-name "Name"
```

Run one query against selected extractors:

```powershell
.\.venv\Scripts\python.exe scripts\extract_jobs.py `
  --query "Data Engineer" `
  --location "Florida" `
  --target chewy-phenom `
  --target nextera-energy `
  --limit 10
```

An empty `--query` matches all source postings. Identical payloads stay idempotent in Bronze.

Rebuild downstream layers without network requests:

```powershell
.\.venv\Scripts\python.exe scripts\process_bronze.py
.\.venv\Scripts\python.exe scripts\update_lifecycle.py
.\.venv\Scripts\python.exe scripts\build_gold.py
.\.venv\Scripts\python.exe scripts\build_feed.py
.\.venv\Scripts\python.exe scripts\check_data_quality.py
```

Limit Bronze processing with `--target` and `--limit`. Include inactive, removed,
expired, and duplicate jobs in research summaries with
`scripts\build_gold.py --include-inactive`.

Cadence report from the logged runs:

```powershell
.\.venv\Scripts\python.exe scripts\cadence_report.py
```

## Gold Outputs

`scripts/build_gold.py` (and every collection run) writes:

| Output | Contents |
| --- | --- |
| `skills/summary` | Skill counts and shares, with B1 credible intervals and per-family shrunk shares |
| `titles/summary` | Role families and normalized titles |
| `employers/summary` | Postings per employer, sorted by count, then name |
| `locations/summary` | Countries, regions, cities, and workplace types |
| `salaries/summary` | Disclosed pay, annualized |
| `manifest/latest` | Build time, the path of each dataset, failures, `market_records`, `excluded_watchlist` and `excluded_dead_board` |

The five market summaries count market records only: active postings that are not
duplicate, expired, removed, on the private watchlist, or from a confirmed dead board. The
feed keeps watchlist postings. Gold holds no per-person scores. The posting mart `current_opportunities/` left
Gold on 2026-12-04 (nothing read it; job-search-agent reads the feed), and the old
`gold/resume_relevance/` output left with the resume side on 2026-12-03; the build never
deletes files, so remove either folder from a data clone by hand.

## Dashboard

- **Market intelligence** (default view): Overview (postings analyzed, distinct skills,
  remote or hybrid postings, employers, titles), Skills (shares with credible intervals and
  the family breakdown), Roles, Employers (including remote roles per employer), Locations,
  and Compensation.
- **Pipeline operations:** read-only freshness, collection (per-target outcome and board
  health: counts per state, stale, suspicious, dead and revived boards, and the dead
  candidates awaiting confirmation), data quality (rules and Bayesian verdicts), lifecycle,
  and Gold output views.

The dashboard serves reads, plus two label writes (below). Its API is
`/api/market-intelligence`, `/api/pipeline-operations`, `/api/posting-labels` (GET) and
`/api/health` (which reports the Gold manifest's `records_analyzed`, `market_records` and
`generated_at`); any other `/api/` path and any other write answer with a JSON 404. The
writes are `POST /api/posting-labels` and `POST /api/posting-labels/withdraw`. The server
binds to `127.0.0.1` by default. It rejects requests whose `Host` is not a local name
(preventing DNS-rebinding reads) and rejects writes from other origins.

## Market report site

`dashboard/web/` is the site that will be published on Cloudflare
([design](docs/design/2026-12-27-cloudflare-dashboard-design.md)): seven read-only pages that
format one file, `snapshot.json`, written by `scripts/export_dashboard_snapshot.py`. It is not
deployed yet, and the login gate is not built. It needs Node 22.22.2 or newer. In
`dashboard\web`:

```powershell
npm ci              # install the pinned packages
npm run dev         # the site with invented data
npm run check       # type check and unit tests
npm run build       # production build into dist/ (holds no snapshot)
npm run preview     # serve dist/ with the invented data
npx playwright install chromium   # once, for the browser tests
npm run e2e         # build, then test every page in Chromium at desktop and phone width
```

## Posting labels (Part E)

Posting labels measure how accurate the taxonomy is: the role family, seniority, extracted
skills and country that Silver assigns to a posting. The owner answers four questions about
a posting drawn at random (Pipeline operations, Labels tab): is the family right, is the
seniority right, which extracted skills are not really asked for (and which obvious ones were
missed), and is this a US posting. The scorecard turns the answers into Beta-Binomial
accuracy with a 90% credible interval per family and overall (population-weighted), plus
seniority and country accuracy, skill precision, the missed skills, and a replay of the
current `titles.yaml` over every labeled posting.

- **Population:** active, non-duplicate, non-expired, non-removed, non-watchlist Silver
  postings that are in the US market (stated or matched country), in every family.
- **Strata:** `family x source`. The queue is seeded (`config/labels.yaml`, `queue.seed`), so
  the same Silver and config give the same order, and it serves the least-complete stratum
  first (`queue.target_per_group`, 10 labels per stratum; a smaller stratum is labeled
  completely).
- **How many labels:** an estimate appears once strata have labels, but the interval is
  wide and prior-dominated until most strata have several labels. The publish rule becomes
  reachable around the full target, about 500 labels on 2026-12-14 data (about 80 strata;
  fewer than 80 x 10 because strata smaller than 10 are capped at their population).
- **Head rule:** only the current head of a stratum can be labeled, and only labels made
  that way count toward accuracy. The server builds the stored record from its own copy of
  the posting; the browser sends only the answers.
- **Where the log lives:** `labels/postings.jsonl` under `JMIP_PIPELINE_DATA_DIR` (so in the
  private jmip-data clone; `data/labels/` when the variable is unset, git-ignored).
  Withdrawals are appended, never edited. After a labeling session, commit **and push**
  the log in jmip-data (`git -C ..\jmip-data add labels`, commit, then
  `git -C ..\jmip-data pull --rebase` and `git -C ..\jmip-data push`) before running
  `sync_data.py` (or `/sync`): it resets the clone and refuses to run while labels are
  uncommitted or unpushed. The log holds public posting titles and your notes, never
  personal data.
- **Publish rule:** the scorecard reports "ready to publish" only when the overall family
  accuracy lower bound is at least 0.90 and the labeled strata cover at least 95% of the
  pool (`publish` in `config/labels.yaml`).

```powershell
.\.venv\Scripts\python.exe scripts\posting_labels.py scorecard   # scorecard JSON
.\.venv\Scripts\python.exe scripts\posting_labels.py queue       # strata, progress, build time
.\.venv\Scripts\python.exe scripts\posting_labels.py snapshot    # freeze the log with a SHA-256
```

`scorecard` and `queue` are read-only. Their output holds counts, ids and families, no
posting titles or company names; the scorecard's missed-skill list shows the skill text
the labeler typed. `snapshot` writes a manifest to `labels/snapshots/` (strata populations,
model versions and the family numbers, no titles); run it before reporting a number, then
commit and push it with the log in jmip-data, so the number can be reproduced. It fails and
writes nothing when the log is missing or empty.

## Engineering Commands

```powershell
.\.venv\Scripts\python.exe -m ruff format .
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m mypy analytics bayesian dashboard enrichment extractors labeling models pipeline processors storage utils
.\.venv\Scripts\python.exe -m pytest
node --check dashboard/static/app.js
```

How JMIP tests code and verifies that its data is correct, complete, and clean (the
verify gate, the per-run quality gateway, Bayesian checks, sampled labels, and release
checklists) is in [docs/testing-and-verification.md](docs/testing-and-verification.md).

`scripts/build_phase1_research_notes_doc.py` and
`scripts/update_research_notes_with_phase1.py` regenerate the research-notes document
in `docs/`; install the optional `docs` extra (`pip install -e ".[docs]"`) first.

## Important Outputs

| Output | Location |
| --- | --- |
| Application and error logs | `logs/jmip.log`, `logs/errors.log` |
| Extractor checkpoints | `data/checkpoints/` |
| Latest collection summary | `data/gold/collection/latest.json` |
| Board health | `data/gold/collection/board_health.json` (laptop run: `collection/local/board_health.json`) |
| Lifecycle state and events | `data/gold/lifecycle/` |
| Gold build manifest | `data/gold/manifest/latest.json` |
| Posting feed for job-search-agent | `data/gold/feed/` |
| Latest quality report | `data/gold/data_quality/latest.json` |
| Cadence observations | `data/gold/cadence/observations.jsonl` |

With `JMIP_PIPELINE_DATA_DIR` set, the `data/gold/...` and `data/checkpoints/` paths are under
the `jmip-data` clone instead.

CLI commands emit JSON summaries. Exit code `0` means success; pipeline and quality
commands return nonzero when a required stage fails.

## Project Structure

- `analytics/`: Gold summaries, the feed writer, and cadence monitoring.
- `bayesian/`: Phase 8 diagnostics, Beta-Binomial posteriors, quality gate, skill
  shrinkage, model cards, and PSIS-LOO evaluation.
- `config/`: typed YAML configuration.
- `dashboard/`: local read-only HTTP API and static dashboard.
- `extractors/`: shared interface and source adapters.
- `labeling/`: item-agnostic label machinery for Phase 7 (store, seeded queue, agreement
  rates, snapshots).
- `models/`: canonical Pydantic data models.
- `pipeline/`: collection, processing, lifecycle, board health, and quality orchestration.
- `processors/`: canonical validation and normalization, the US market filter, and
  requirement-line finding.
- `scripts/`: supported command-line entry points.
- `storage/`: Bronze, Silver, and Gold storage (Parquet and DuckDB adapters are placeholders).
- `tests/`: unit and integration tests.
- `utils/`: configuration, logging, checkpoints, retries, hashing, and volatile-field handling.

Architecture diagram: [JMIP architecture in Lucidchart](https://lucid.app/lucidchart/ce96d19b-4eba-486c-9da7-4902480efa64/view), or `docs/architecture/jmip-architecture.drawio` for draw.io
(modules and data flow from ATS feeds through Bronze/Silver/Gold to the dashboard, the feed,
and the Phase 7–8 label and Bayesian models).

## Troubleshooting

**Python is not found.** Run `.\.venv\Scripts\python.exe --version`; if it is missing,
install Python 3.12 and repeat Setup.

**Dashboard shows "Market summaries are unavailable".** No Gold summaries exist yet. Run a
pipeline (step 2), `scripts\sync_data.py`, or the offline rebuild commands.

**Dashboard API returns 404.** The path is not one of the three API routes, or an older
process is serving stale code. Stop it or start the current module on another port with
`--port 8766`.

**Live extraction fails.** Inspect the command JSON and `logs/errors.log`, confirm the
identifiers in `config/extractors.yaml`, retry one target with `--limit-per-target 5`,
and review retry, timeout, and rate-limit settings before changing code.

**The quality gateway fails.** Inspect `failed_metrics` in
`data/gold/data_quality/latest.json`. Fix collection or normalization problems before
lowering thresholds in `config/data_quality.yaml`.
