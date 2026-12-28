# CLAUDE.md

Guidance for Claude Code in this repository. `README.md` is the user-facing manual; this
file is how to work on the code. Personal context for the owner lives in
`CLAUDE.local.md` (git-ignored); read it if it exists.

## What JMIP is

Job Market Intelligence Platform: a market observatory for technical and data roles in the
US. It collects postings from public ATS feeds (Greenhouse, Lever, Ashby, Workday, NextEra,
Phenom), normalizes them Bronze → Silver → Gold, reports market summaries (skills, roles,
employers, locations, pay) in a local dashboard, and publishes a versioned posting feed
(`gold/feed/`) that the separate job-search-agent project reads. It is a public portfolio
project, so code quality, tests, and honest evidence matter more than speed. Personal
project, no deadline.

The resume side (resume ingestion and review, Phase 6.3 application comparison, tracking,
Priority, B3 relevance weights) was retired on 2026-12-03 (Milestone 4 of the market
refocus) and is preserved at tag `v1.0-candidate-workflow`. Comparing postings with a
person's experience now happens in job-search-agent. Design:
`docs/design/2026-11-28-market-refocus-design.md`; build plan:
`docs/superpowers/plans/2026-11-28-market-refocus-build-plan.md`.

Direction: primarily a **Bayesian** ML project (Phase 8, advisory models with
uncertainty, human edits YAML to change behavior). The headline question is skill demand
trends by role family, with intervals. Embedding models (JobBERT/ModernBERT) are deferred
to Phase 9.

## Environment

- Owner develops on **Windows** (PowerShell), project at
  `C:\Users\vanc8\Projects\job-market-intelligence`, venv in `.venv`.
  Python: `.\.venv\Scripts\python.exe` (in Git Bash: `.venv/Scripts/python.exe`).
- Python 3.12+, line length 100, Ruff + strict mypy.
- Collected data lives in a **separate private repo**, `Vanc8262/jmip-data`, cloned at
  `..\jmip-data`. `.env` sets `JMIP_PIPELINE_DATA_DIR=../jmip-data`, which rebases
  bronze/silver/gold/checkpoints there.
- GitHub Actions `collect.yml` runs collection daily at **10:17 UTC** (120-minute timeout)
  and pushes to jmip-data (deploy key secret `JMIP_DATA_DEPLOY_KEY`). GitHub's own cron
  starts hours late, so since 2026-12-21 a cron-job.org job starts the workflow by
  `workflow_dispatch` (`count_for_cadence=true`) at 10:17 UTC with a fine-grained token
  (this repo, Actions read/write). The Claude-project scheduled task that did this before is
  paused (2026-12-27). The cron stays as a backup that stops early when today's collection
  is already in jmip-data. Keep that schedule unless asked; if runs start late again, check
  the cron-job.org job and its token first. `quality.yml` runs the verify gate on push and PR, with the `bayes` extra
  installed.

## Commands

```powershell
.\.venv\Scripts\python.exe scripts\verify_project.py      # the gate: ruff, mypy, pytest, node --check, retired word
.\.venv\Scripts\python.exe -m pytest tests\test_feed.py -q
.\.venv\Scripts\python.exe -m ruff format .
.\.venv\Scripts\python.exe scripts\sync_data.py           # pull jmip-data, rebuild Gold
.\.venv\Scripts\python.exe scripts\collect_candidates.py  # live collection → Bronze/Silver/lifecycle/Gold/feed/quality
.\.venv\Scripts\python.exe scripts\build_gold.py
.\.venv\Scripts\python.exe scripts\build_feed.py
.\.venv\Scripts\python.exe scripts\check_data_quality.py
.\.venv\Scripts\python.exe scripts\check_board.py greenhouse <token>   # dry-run a board before adding it
.\.venv\Scripts\python.exe -m dashboard.app                # http://127.0.0.1:8765 (run as a module)
.\.venv\Scripts\python.exe scripts\export_dashboard_snapshot.py --out snapshot.json  # Cloudflare dashboard data
.\.venv\Scripts\python.exe scripts\cadence_report.py
.\.venv\Scripts\python.exe scripts\board_status.py         # each target's board state (ok … dead) as JSON
.\scripts\collect_local.ps1                                  # laptop task: local Workday watchlist boards (README)
```

The web site has its own commands, run in `dashboard\web` (Node 22.22.2 or newer):

```powershell
npm ci                 # install the pinned packages
npm run dev            # site with the invented fixture as /snapshot.json
npm run check          # tsc --noEmit and Vitest; with `npm run build`, required before a web commit
npm run build          # production build into dist/ (holds no snapshot)
npm run preview        # serve dist/ with the fixture
npm run gen:types      # src/snapshot.gen.ts from snapshot.schema.json
```

How we test and verify correctness, completeness, and data cleanliness (and the checks each
refocus part must add) is in `docs/testing-and-verification.md`; keep it current when a
check is added.

There is no `scripts/run_dashboard.py`; the dashboard is `-m dashboard.app`.

## Non-negotiable rules

1. **Privacy.** No personal data in this repo, jmip-data, Gold, the feed, logs, or CLI
   output. The owner's old private folders `data/private/` and `data/application_tracking/`
   and `config/*.local.yaml` stay git-ignored on the laptop; never read, move, delete, or
   commit them (`tests/conftest.py` fails the run if a test writes into `data/private/`).
   Private **watchlist** employers live only in jmip-data `config/watchlist.yaml`, never in
   this repo (tests, fixtures, docs, `extractors.yaml`); logs and errors name them only as
   `watchlist#<hash>`, and they never enter market estimates.
2. **Tests use synthetic data only.** Postings and people in tests, fixtures, and examples
   are invented (or taken from public boards for posting payloads); never real personal data.
3. **Run `scripts/verify_project.py` before every commit**; it must print
   `All checks passed.` Run `ruff format .` first.
4. **Commits:** author `Vanc8262 <86838787+Vanc8262@users.noreply.github.com>`; push to
   `master`. Descriptive subject + body explaining why.
5. **Dashboard assets:** when `app.js` or `styles.css` change, bump the `?v=market-vN` asset
   version in `dashboard/static/index.html` **and** in `tests/test_dashboard.py` (currently
   `market-v30`).
6. **Config over code:** thresholds, weights, vocabularies, and taxonomies go in
   `config/*.yaml`, each validated by a Pydantic model in `utils/config.py`
   (`extra="forbid"`; add the field there when adding a YAML key). Bump the config's
   `version` when classification or estimation behavior changes.
7. **Bayesian outputs are advisory.** They report posteriors/verdicts with model cards;
   changing a weight or threshold remains a human YAML edit. Sampled models (B2+) must
   pass the diagnostics gate (R-hat ≤ 1.01, bulk/tail ESS ≥ 400, no divergences).
8. **Source compliance:** only sources whose policy in `config/sources.yaml` allows
   automation may be collected; never add scrapers for LinkedIn, Indeed, Handshake, etc.
9. **Evidence-first:** every market estimate shown must expose what produced it (counts,
   sample size, credible interval, the window and panel, and the skills or rules behind
   it). No "rising/falling" verdict before B5.
10. **The feed is a contract.** Changes to `FeedLine` or the manifest follow the MAJOR/MINOR
    rule in `config/feed/CHANGELOG.md`; a new version gets its own
    `config/feed/schema-<feed_version>.json` and earlier schema files stay byte-identical.

## Code map

| Path | Role |
| --- | --- |
| `extractors/` | One adapter per ATS family → canonical `JobPosting` (`models/job_posting.py`). Lever joins `descriptionPlain` + `lists` + `additionalPlain` and fills qualifications. |
| `processors/normalizer.py` | Silver normalization: skills (`config/skills.yaml`, with `ambiguous` rules for R, C, Go, Excel…), titles and role families (`config/titles.yaml` `family_rules`), locations (country from the text, a stated field, or a Greenhouse office list that agrees on one country; `country_source`), salary (annualized plus as posted). `skills_in_text()` is the shared skill matcher. |
| `processors/market.py` | `is_us_market()`: canonical "United States" with a stated or matched (not defaulted) country; used by `check_board.py`. |
| `processors/requirements.py`, `processors/requirement_vocabulary.py` | Requirement lines for the feed: finds them (Lever qualifications → heading sections → cue-sentence fallback), tags required/preferred, filters boilerplate (built-in rules plus `boilerplate` in `config/requirements.yaml`), rejoins wrapped lines, and classifies each as `skill`, `concept`, `degree`, `years`, `graduation`, `trait` or `text`. Classification only; no matching against a person. |
| `pipeline/` | Collection (census vs queried, watchlist merge and `watchlist_budget`), processing, lifecycle (stable posting identity across retitles), data-quality gateway. `board_health.py` is the dead-board rule (`docs/design/2026-12-15-dead-board-rule.md`): per-target dates and streaks in `gold/collection/board_health.json` (laptop copy under `collection/local/`), states `ok`, `stale`, `suspicious`, `dead_candidate`, `dead` (`dead` only when a person sets `dead_since` on the target), weekly probes of dead and 404 boards, automatic revival; readers `configured_board_states()` and `dead_targets()`. |
| `config/collection.yaml` | Census vs queried sources, technical families, the nine market queries, per-target caps, `board_status` thresholds (stale, suspicious, dead candidate, probe interval), `watchlist_budget`, industries. |
| `utils/volatile.py`, `storage/current_version.py` | Bronze churn control: per-source `volatile_fields` (`config/sources.yaml`) are left out of the version hash; each Bronze posting folder in jmip-data holds a `_current.txt` pointer naming the version last fetched, which processing replays last. |
| `analytics/gold_summaries.py` | Gold: skills, titles, employers, locations, salaries (market records only: active, not duplicate, not watchlist) and the manifest (`market_records`, `excluded_watchlist`, `excluded_dead_board`). Confirmed dead boards are left out by target. |
| `analytics/feed.py`, `config/feed.yaml`, `config/feed/` | The versioned posting feed for job-search-agent (`gold/feed/`): one JSONL file per target keyed by `posting_key`, `schema.json` and `CHANGELOG.md` copied byte for byte, `manifest.json` (feed 1.2: `quality_gate`, per-target `last_successful_run`, `last_run_outcome` and `board_state`; a dead board's file is removed). Fails closed per target. |
| `analytics/cadence.py` | Cadence monitoring: replays daily runs as weekly/biweekly schedules (`scripts/cadence_report.py`). |
| `bayesian/` | Phase 8: diagnostics (ArviZ-equivalent R-hat/ESS), Beta-Binomial posteriors, quality-gate verdicts, skill-share shrinkage, model cards (B0–B1); `evaluation.py` (PSIS-LOO, LOO Brier, reliability) for later sampled models. |
| `labeling/` | Item-agnostic Phase 7 machinery: `store.py` (`LabelItem` protocol with `key()`/`group()`, schema v2 `LabelRecord` header, append-only JSONL `LabelStore`), `sampling.py` (`sample_rank`, `stratified_heads`), `queue.py` (`build_queue`, `is_queue_head`), `agreement.py` (Beta-Binomial and population-weighted rates), `snapshots.py` (`create_snapshot`, SHA-256 prefix checks). Part E posting labels sit on it: `postings.py` (`PostingItem`, `posting_items`, the `PostingLabel` record with the board as `posting_source`, `validate_answers`, `posting_label_store`, `model_versions`) and `posting_scorecard.py` (family/seniority/country/skill rates, replay, publish rule). Log at `<labels_dir>/postings.jsonl` (rebased into jmip-data); CLI `scripts/posting_labels.py` (`scorecard`, `queue`, `snapshot`). |
| `dashboard/` | `ThreadingHTTPServer` JSON API (`/api/market-intelligence`, `/api/pipeline-operations`, `/api/health`, `GET /api/posting-labels`; anything else is a JSON 404) + vanilla JS (`static/app.js`). Read-only except two same-origin JSON writes, `POST /api/posting-labels` and `POST /api/posting-labels/withdraw`, handled by `posting_labels.py` (`PostingLabelService`: Silver loading and cache, queue head check under the log lock). Views: Market intelligence (default) and Pipeline operations (with a Labels tab; its Collection view has the Board health panel). Reads `configured_gold_root()`. |
| `dashboard/snapshot/` | `snapshot.json` for the Cloudflare dashboard (`docs/design/2026-12-27-cloudflare-dashboard-design.md`): `models.py` (the contract), `sections.py` (one builder per section), `export.py` (a failed section is null with an issue; size limit), `fixtures.py` (writes the committed fixtures and JSON Schema under `dashboard/web/`). Settings in `config/dashboard.yaml`. No watchlist name may enter it. |
| `dashboard/web/` | The Market report site for Cloudflare (design 2026-12-27): React, strict TypeScript, Vite, `HashRouter`. It only formats `snapshot.json` (`src/format.ts`, `src/status.ts`); colours only in `src/theme.css`; shared parts in `src/components/`, chart blocks (pure props, each with a `…Values` helper for "Show values") in `src/charts/`, one page per file in `src/pages/` (its blocks, sentence functions and CSS in a folder of the same name, e.g. `src/pages/overview/`); `src/snapshot.gen.ts` is generated, never edited. Invented data only: `src/fixtures/` (written by `dashboard/snapshot/fixtures.py`). Versions are pinned exactly. |
| `scripts/` | CLI entry points (JSON output, non-zero exit on failure). `check_board.py` dry-runs a Greenhouse/Lever/Ashby board before it is added; `board_status.py` prints board states; `verify_project.py` is the gate. `collect_local.ps1` is the laptop scheduled task: it runs `collect_candidates.py --local` (Bronze only, `local_collection.sources` targets) in a dedicated clone under `%LOCALAPPDATA%\jmip\jmip-data-collector`, never `..\jmip-data`, and pushes only `bronze/`, `checkpoints/`, `gold/collection/local/`; the next GitHub run processes it (README "Local Workday watchlist collection"). |
| `utils/config.py` | Typed config loader for every YAML file. |

## Roadmap

| Phase | Status |
| --- | --- |
| 1–5 Foundation → Dashboard | Complete |
| 6 Candidate workflow | Retired to tag `v1.0-candidate-workflow`; lives on in job-search-agent |
| 7 Bayesian evaluation | Re-pointed: taxonomy accuracy (Part E, posting labels on `labeling/`) |
| 8 B0–B1 | Complete; skill weekly view next (Part F) |
| 8 B3 | Retired with Phase 6 (design and code at tag `v1.0-candidate-workflow`) |
| 8 B2, B4, B5 | Next, in that order, each with its own design when data allows; B5 delivers the headline |
| 9 Embeddings | Future; feeds Part E normalization first |
| New: Market report | Weekly public page from Gold, after B2 |

Candidate next work: watch the first runs of census cohort `2026-12-panel` (170 boards,
enabled 2026-12-16);
Part E posting labels (family, seniority, skills, country) for a first family-accuracy
estimate; Part F weekly skill shares on a stable panel; review the cadence report after 28
days of daily runs.

## Working style

- The owner reviews results in the dashboard and the feed consumer, and reports specific
  mismatches (a wrong family, skill, country, or requirement line); respond with the cause,
  the fix, and how it was verified.
- Fix taxonomy mistakes in config first (`skills.yaml`, `titles.yaml`, `locations.yaml`,
  `requirements.yaml`), add a regression test with synthetic data (`tests/test_normalizer.py`,
  `tests/test_title_families.py`, `tests/test_requirements.py`), and sanity check on real
  postings (counts by family/kind/status before and after) before committing.
- End every response with a short list of next potential steps/directions.
- Ask before destructive git operations (force-push, history rewrite) or changing the
  collection schedule.
