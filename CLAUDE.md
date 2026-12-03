# CLAUDE.md

Guidance for Claude Code in this repository. `README.md` is the user-facing manual; this
file is how to work on the code. Personal context for the owner lives in
`CLAUDE.local.md` (git-ignored); read it if it exists.

## What JMIP is

Job Market Intelligence Platform: collects postings from public ATS feeds (Greenhouse,
Lever, Ashby, Workday, NextEra, Phenom), normalizes them Bronze → Silver → Gold, ranks
current opportunities against the owner's approved resume, compares each posting with
that resume (Phase 6.3), and serves a local dashboard. It is the owner's real job-search
tool **and** a public portfolio project, so code quality, tests, and honest evidence
matter more than speed. Personal project, no deadline.

Direction: primarily a **Bayesian** ML project (Phase 8, advisory models with
uncertainty, human edits YAML to change behavior). Embedding models (JobBERT/ModernBERT)
are deferred to Phase 9.

## Environment

- Owner develops on **Windows** (PowerShell), project at
  `C:\Users\vanc8\Projects\job-market-intelligence`, venv in `.venv`.
  Python: `.\.venv\Scripts\python.exe` (in Git Bash: `.venv/Scripts/python.exe`).
- Python 3.12+, line length 100, Ruff + strict mypy.
- Collected data lives in a **separate private repo**, `Vanc8262/jmip-data`, cloned at
  `..\jmip-data`. `.env` sets `JMIP_PIPELINE_DATA_DIR=../jmip-data`, which rebases
  bronze/silver/gold/checkpoints there. `data/private` and `data/application_tracking`
  always stay in this project's `data/`.
- GitHub Actions `collect.yml` runs collection daily at **10:17 UTC** and pushes to
  jmip-data (deploy key secret `JMIP_DATA_DEPLOY_KEY`). Keep that schedule unless asked.
  `quality.yml` runs the verify gate on push.

## Commands

```powershell
.\.venv\Scripts\python.exe scripts\verify_project.py      # the gate: ruff, mypy, pytest, node --check
.\.venv\Scripts\python.exe -m pytest tests\test_comparison.py -q
.\.venv\Scripts\python.exe -m ruff format .
.\.venv\Scripts\python.exe scripts\sync_data.py           # pull jmip-data, rebuild Gold, run 6.3 comparison
.\.venv\Scripts\python.exe scripts\compare_applications.py  # 6.3 comparison only
.\.venv\Scripts\python.exe -m dashboard.app                # http://127.0.0.1:8765 (run as a module)
.\.venv\Scripts\python.exe scripts\manage_resumes.py list
.\.venv\Scripts\python.exe scripts\cadence_report.py
.\scripts\collect_local.ps1                                  # laptop task: local Workday watchlist boards (README)
.\.venv\Scripts\python.exe scripts\fit_relevance_weights.py    # B3 (needs pip install -e ".[bayes]")
```

How we test and verify correctness, completeness, and data cleanliness (and the checks each
refocus part must add) is in `docs/testing-and-verification.md`; keep it current when a
check is added.

There is no `scripts/run_dashboard.py`; the dashboard is `-m dashboard.app`.

## Non-negotiable rules

1. **Privacy.** The owner's resume, extracted text, reviewed facts, comparison results,
   and tracking state live only in `data/private/` and `data/application_tracking/`
   (git-ignored). Never commit them, never write them to jmip-data, never print resume
   text in CLI output or logs. Personal preferences (name, home bases) live only in
   `config/resume_profile.local.yaml` (git-ignored); `config/resume_profile.yaml` is a
   template with example values. Private **watchlist** employers live only in jmip-data
   `config/watchlist.yaml`, never in this repo (tests, fixtures, docs, `extractors.yaml`);
   logs and errors name them only as `watchlist#<hash>`.
2. **Tests use synthetic resumes only** (`tests/support/resumes.py`, "Jordan Rivera").
   Never use the real resume in tests, fixtures, or examples.
3. **Run `scripts/verify_project.py` before every commit**; it must print
   `All checks passed.` Run `ruff format .` first.
4. **Commits:** author `Vanc8262 <86838787+Vanc8262@users.noreply.github.com>`; push to
   `master`. Descriptive subject + body explaining why.
5. **Dashboard assets:** when `app.js`, `resume-review.js`, `labels.js`, or `styles.css` change, bump
   the `?v=resume-vN` asset version in `dashboard/static/index.html` **and** in
   `tests/test_dashboard.py` (currently `resume-v25`).
6. **Config over code:** thresholds, weights, vocabularies, and taxonomies go in
   `config/*.yaml`, each validated by a Pydantic model in `utils/config.py`
   (`extra="forbid"`; add the field there when adding a YAML key). Bump the config's
   `version` when scoring behavior changes.
7. **Bayesian outputs are advisory.** They report posteriors/verdicts with model cards;
   changing a weight or threshold remains a human YAML edit. Sampled models (B2+) must
   pass the diagnostics gate (R-hat ≤ 1.01, bulk/tail ESS ≥ 400, no divergences).
8. **Source compliance:** only sources whose policy in `config/sources.yaml` allows
   automation may be collected; never add scrapers for LinkedIn, Indeed, Handshake, etc.
9. **Evidence-first:** every score shown to the owner must expose what produced it
   (matched skills, resume lines, components). Prefer "not found on the resume" wording
   over claims the owner lacks something.

## Code map

| Path | Role |
| --- | --- |
| `extractors/` | One adapter per ATS family → canonical `JobPosting` (`models/job_posting.py`). Lever joins `descriptionPlain` + `lists` + `additionalPlain` and fills qualifications. |
| `processors/normalizer.py` | Silver normalization: skills (`config/skills.yaml`, with `ambiguous` rules for R, C, Go, Excel…), titles and role families (`config/titles.yaml` `family_rules`), locations (country from the text, a stated field, or a Greenhouse office list that agrees on one country), salary. `skills_in_text()` is the shared skill matcher. |
| `pipeline/` | Collection, processing, lifecycle, data-quality gateway. `board_health.py` counts straight 404 runs per board and disables dead boards (`gold/collection/board_health.json`). |
| `config/collection.yaml` | Census vs queried sources, technical families, the nine market queries, per-target caps, `disable_after_404s`, industries. |
| `processors/market.py` | `is_us_market()`: canonical "United States" with a stated or matched (not defaulted) country; used by `check_board.py`. |
| `utils/volatile.py`, `storage/current_version.py` | Bronze churn control: per-source `volatile_fields` (`config/sources.yaml`) are left out of the version hash; each Bronze posting folder in jmip-data holds a `_current.txt` pointer naming the version last fetched, which processing replays last. |
| `analytics/` | Gold summaries, current-opportunities mart, relevance scoring, cadence monitoring, B3 training labels (`tracking_labels.py`), Priority blend of relevance + 6.3 fit (`priority.py`, `config/ranking.yaml`, applied at dashboard read time only because fit is private). |
| `bayesian/` | Phase 8: diagnostics (ArviZ-equivalent R-hat/ESS), Beta-Binomial posteriors, quality-gate verdicts, skill-share shrinkage, model cards (B0–B1); B3 relevance weights (`relevance.py`) and Phase 7 LOO checks (`evaluation.py`). |
| `profiles/` | Phase 6.1–6.2 resume workflow: safe PDF/DOCX reading (clip-aware PDF text), quality scoring, parser, SQLite repository, review/approve/revise/supersede, active version. `profile_source.py` resolves the approved resume for scoring. |
| `comparison/` | Phase 6.3 application comparison (below). |
| `labeling/` | Item-agnostic Phase 7 machinery: `store.py` (`LabelItem` protocol with `key()`/`group()`, schema v2 `LabelRecord` header, append-only JSONL `LabelStore`), `sampling.py` (`sample_rank`, `stratified_heads`), `queue.py` (`build_queue`, `is_queue_head`), `agreement.py` (Beta-Binomial and population-weighted rates), `snapshots.py` (`create_snapshot`, SHA-256 prefix checks). `comparison/labels.py`, `review_queue.py`, `label_changes.py` are thin requirement-line adapters; posting labels (refocus Part E) will add their own item and record types. |
| `dashboard/` | `ThreadingHTTPServer` JSON API + vanilla JS (`static/`). Reads `configured_gold_root()`; comparisons from `data/private/comparisons/latest.json`. |
| `scripts/` | CLI entry points (JSON output, non-zero exit on failure). `check_board.py` dry-runs a Greenhouse/Lever/Ashby board before it is added. `collect_local.ps1` is the laptop scheduled task: it runs `collect_candidates.py --local` (Bronze only, `local_collection.sources` targets) in a dedicated clone under `%LOCALAPPDATA%\jmip\jmip-data-collector`, never `..\jmip-data`, and pushes only `bronze/`, `checkpoints/`, `gold/collection/local/`; the next GitHub run processes it (README "Local Workday watchlist collection"). |
| `utils/config.py` | Typed config loader for every YAML file. |

## Phase 6.3 application comparison (`comparison/`)

- `processors/requirements.py` (posting side, kept after the refocus): finds requirement
  lines (Lever qualifications → heading sections → cue-sentence fallback), tags
  required/preferred, filters boilerplate (EEO, accommodation, perks, scam warnings, plus
  `boilerplate` phrases/section breaks in `config/requirements.yaml`), rejoins wrapped
  continuation lines, and classifies each line: `skill`, `concept`, `degree` (incl.
  field-of-study lines), `years`, `graduation`, `trait` (self-assess, not scored), `text`.
  `named_items()` extracts products before "or comparable / or another …".
- `processors/requirement_vocabulary.py`: `RequirementsVocabulary` compiles
  `config/requirements.yaml` concepts (posting phrases), fields of study (grouped for
  "related field"), traits, synonym groups, boilerplate; light stemmer `stem()`.
- `comparison/vocabulary.py`: `RequirementVocabulary` adds each concept's resume evidence
  (`concepts` in `comparison.yaml`: `resume` terms, degree `fields`).
- `compare.py`: `assess_requirement()` (met/partial/missing with resume evidence),
  IDF-weighted keyword overlap, seniority, domain; `compare_posting()` combines them
  (requirements 0.45, keywords 0.30, seniority 0.15, domain 0.10, rescaled over present
  dimensions, neutral evidence prior, keyword-only postings capped at "moderate").
  Named products: a named one met → full credit; "or another/equivalent" → an
  alternative counts fully; "or comparable/similar" → `comparable_credit` (0.6).
  Missing named products go to `named_to_add` ("Keywords to add" in the drawer).
  Years lines that name a job (`years_subject.role_patterns`: "as a …", "… role") count
  only roles sharing `min_shared_terms` subject terms (minus `generic_terms`). Skill/concept lines
  that ask for years get half credit when short, but are missing below
  `line_years.missing_below_share` of the years (or with none in a job the line names). Lines asking
  for years of leadership (`leadership.line_patterns`) count only roles whose title or
  highlights show leading people; "managing managers" needs a manager title. Leadership
  lines without years (`skill_line_patterns`) are met when any role shows leading people.
  Graduation-window lines ("graduating in December 2027 or Spring 2028", kind `graduation`)
  compare the resume's expected graduation with the named months/seasons (`graduation`): "between X and Y"
  and "X - Y" are one window, `later_phrases`/`earlier_phrases`/`by_phrases` open an end, and a
  start date (`start_phrases`) is met by graduating before it. Multi-level degree lines use
  the lowest level; an unrelated specific field earns `degree_fields.unrelated_credit`
  (0, missing), a broad or unknown one `broad_credit` (0.5).
- `runner.py`: compares all active Silver postings, writes results privately.
- `labels.py`: owner agree/correct verdicts (`POST /api/requirement-labels`), appended to
  `data/private/labels/requirement_labels.jsonl`; the predicted status is read from the
  stored comparison. Schema v2 adds `action` (label/withdraw), `source`, `sampled`, `note`;
  v1 lines read as drawer labels. `sampled` and the `queue` source are server-assigned only.
  Verdict `not_requirement` (⊘) marks a line the parser should not have picked up; read
  models count it apart from agree/disagree, and it points at a `requirements.yaml` fix.
  This is the Phase 7 labeled set.
- `label_review.py`: Labels tab read model (`GET /api/labels`): newest label per line joined
  to `latest.json` as current/stale/orphaned/closed, plus the orphan alert from
  `config/labels.yaml` (kept out of `comparison.yaml` and `requirements.yaml` so the
  comparison settings hash is unaffected).
  Drawer and queue labels are always counted separately.
- `review_queue.py`: seeded, stratified (kind × verdict) random sample of comparison lines
  for unbiased labels (`GET/POST /api/labels/queue`). A queue label is accepted only for the
  line currently first in its group, then stored with `source=queue`, `sampled=True`.
- `scorecard.py`: Phase 7.2 Scorecard (`GET /api/labels/scorecard`,
  `scripts/label_scorecard.py`): Beta-Binomial agreement per kind × verdict group from
  sampled labels, population-weighted overall interval, ⊘ share, confusion tables, by
  model version, and a replay of the current classifier/matcher over every labeled line.
  Labels marked ⊘ whose line a boilerplate rule now filters read as state `removed`.
- `label_changes.py`: change log derived from the label log, snapshots (manifest of the
  log's first N lines + SHA-256 in `data/private/labels/snapshots/`, verified on read;
  `scripts/label_snapshots.py`), and tracking-label progress toward simulator/B3 thresholds.
- `analytics/tracking_labels.py` (Phase 8 B3 training data, Labels → Training data,
  `GET/POST /api/labels/tracking`, `scripts/tracking_labels.py`): every saved tracking
  status change is appended to `data/private/labels/tracking_labels.jsonl` with the
  relevance signals and 6.3 fit at that moment (numbers and posting facts only). Withdraw
  keeps a decision out of training without touching tracking; `sync` logs decisions the
  log lacks (`source=sync`, today's signals); snapshots reuse the label-snapshot helpers.
- B3 (`bayesian/relevance.py`, `analytics/relevance_model.py`, `scripts/fit_relevance_weights.py`):
  Bayesian logistic regression on tracking labels with weights `w ~ Dirichlet(κ·current)`;
  models baseline / current_score / learned_weights / weights_plus_fit compared by PSIS-LOO;
  LOO Brier + reliability bins; every fit gated; outputs only in `data/private/models/b3/`
  (`GET /api/models/b3`, Training data panel, simulator "B3 posterior"). It also reports the
  Priority fit weight the data support, gamma / (tau + gamma) from `weights_plus_fit`. Only `pymc_sampler`
  needs PyMC; tests inject stand-in samplers and run the real one when the `bayes` extra is
  installed (CI installs it).
- When the owner reports a wrong ✓/◐/✗, fix it in the vocabulary/config first, add a
  regression test in `tests/test_comparison.py` (or `tests/test_requirements.py` for a
  line-finding fix) with the synthetic resume, and sanity
  check on real postings (counts by kind/status) before committing.

## Roadmap

| Phase | Status |
| --- | --- |
| 1–5 Foundation → Dashboard | Complete |
| 6 Candidate workflow (6.1 ingest, 6.2 review/revise, 6.3 comparison) | Complete; 6.3 being tuned from owner feedback |
| 7 Bayesian evaluation (labeled sets, credible intervals, calibration, PSIS-LOO) | 7.1 Labels tab and 7.2 Scorecard complete; LOO Brier/reliability and PSIS-LOO run for B3 |
| 8 Bayesian analytics B0–B1 | Complete |
| 8 B3 relevance weights | Complete (design `docs/design/phase-8-b3-relevance-weights.md`); refit as tracking labels grow |
| 8 B2 salary, B4 survival, B5 trends | When data allows (see README thresholds) |
| 9 Deep learning (JobBERT/ModernBERT embeddings feeding Bayesian models) | Future |

Candidate next work: copy/export ★ keywords across the shortlist; resume-edit
suggestions saved as a new resume version; Phase 7 hand-labeled requirement lines to
measure 6.3 accuracy with credible intervals; review the cadence report after 28 days of
daily runs (recommends daily vs weekly vs biweekly).

## Working style

- The owner reviews results in the dashboard and reports specific mismatches; respond
  with the cause, the fix, and how it was verified.
- End every response with a short list of next potential steps/directions.
- Ask before destructive git operations (force-push, history rewrite) or changing the
  collection schedule.
