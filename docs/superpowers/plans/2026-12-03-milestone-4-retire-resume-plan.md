# Milestone 4: retire the resume side (implementation plan)

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:subagent-driven-development. One
> implementer per task, a task review (spec + quality) after each, a final whole-branch review.

**Goal:** JMIP keeps only its market side. The dashboard loses Opportunities/shortlist,
tracking, Resume review, the weight simulator and the requirement/tracking Labels views;
the resume code, its scripts, tests and config are deleted; Gold stops writing relevance;
the docs describe the market goal.

**Starts when (met 2026-12-03):** the agent's `jobsearch/sources/jmip.py` read the real
feed (job-search-agent PR #21: 2,619 lines from jmip-data main, 521 past its filters).
The tag `v1.0-candidate-workflow` exists on origin (→ `bda99d8`), so everything deleted
here stays reachable.

**Spec:** `docs/design/2026-11-28-market-refocus-design.md` section 6 (Part A, steps 3 to
5) and section 13 step 4; build plan `docs/superpowers/plans/2026-11-28-market-refocus-build-plan.md`
Milestone 4 (Tasks 12 to 14); acceptance in `docs/testing-and-verification.md` sections 2,
8 and 9.

## Global Constraints

- CLAUDE.md rules: `ruff format .`, then `scripts/verify_project.py` prints
  `All checks passed.` before every commit; Ruff + strict mypy, line length 100; config
  models keep `extra="forbid"`; commits authored
  `Vanc8262 <86838787+Vanc8262@users.noreply.github.com>`.
- Van's private files are never touched: nothing under `data/private/` or
  `data/application_tracking/` is read, moved or deleted, and `.gitignore` keeps both
  entries (the files stay on the laptop). `config/resume_profile.local.yaml` stays
  git-ignored. The test guard in `tests/conftest.py` that fails on writes to
  `data/private/` stays.
- Do not touch jmip-data (including `config/watchlist.yaml`), the collect schedule
  (10:17 UTC), the feed contract (`config/feed/`, `analytics/feed.py` behaviour,
  `schema.json` bytes), the quality gateway's logic, collection or lifecycle.
- Stay (design A2, Part E needs them): `processors/requirements.py`,
  `processors/requirement_vocabulary.py`, `config/requirements.yaml`, the `labeling/`
  package and `tests/test_labeling.py`, `bayesian/` except `relevance.py`
  (`evaluation.py` stays), `analytics/cadence.py`, `analytics/feed.py`.
- `gold/current_opportunities/mart.json` keeps being written as the posting mart **without
  scores** (design A4; Van confirmed 2026-12-03 on a decision card).
- Tests use synthetic data only.

## Rulings (controller, 2026-12-03)

- R1 One PR for the milestone, one commit (or more) per task, on
  `claude/project-thread-5v162k`. Why: Milestones 2 and 3 shipped as one PR each, and the
  coordinator asked for "the PR". Cost if wrong: the branch splits by commit range.
- R2 `config/labels.yaml` is deleted whole (with `LabelsConfig`): every key in it (orphans,
  queue over requirement lines, tracking statuses) is resume-facing. Part E brings its own
  posting-label config. Cost if wrong: re-add a small file.
- R3 `dashboard/static/labels.js` and `resume-review.js` are deleted whole if, after
  reading, nothing in them serves Market intelligence or Pipeline operations; the Labels
  tab disappears until Part E. The weight simulator panel goes too (it simulates resume
  relevance weights).
- R4 The asset version moves from `resume-v25` to `market-v26` (monotonic number, new
  prefix so the "resume" grep check holds); `test_dashboard.py` and `index.html` agree.
- R5 Gold titles/employers summaries lose `average_resume_relevance`; any sort that used it
  falls back to the existing count-then-name order (descending active count, then name).
- R6 Old `gold/resume_relevance/` files already in jmip-data are not deleted here (separate
  repository, Van's call); reported in the PR.
- R7 The "grep resume" done-when allows matches only in `docs/`, `README.md` (tag note and
  history), `CLAUDE.md`, `.gitignore`, `CHANGELOG`-style history and the
  `resume_profile.local.yaml` ignore line. Posting-side comments that say "resume" are
  reworded (for example "the candidate's expected graduation"); classification behaviour
  of `processors/requirements.py` does not change.

---

## Task 12: Dashboard: remove the resume-facing views and routes

Files: `dashboard/app.py`, `dashboard/static/index.html`, `app.js`, `styles.css`,
`resume-review.js`, `labels.js`, `tests/test_dashboard.py`, `scripts/verify_project.py`
(its `node --check` list).

1. Remove from `dashboard/app.py` every route listed in design A3: `/api/opportunities`,
   `/api/application-tracking*`, `/api/candidate-profile*`, `/api/resume-*` (reviews,
   versions), `/api/comparisons/*`, `/api/requirement-labels`, `/api/labels` (and
   `/queue`, `/changes`, `/snapshots`, `/scorecard`), `/api/labels/tracking*`,
   `/api/models/b3`, plus the helpers only they use (`attach_application_fit`,
   `decision_context`, comparison loaders, resume/tracking repositories) and their CLI
   options. Unknown `/api/` paths keep returning the existing JSON 404.
2. Keep `/api/market-intelligence`, `/api/pipeline-operations`, `/api/health` (health still
   reports the mart's `row_count` and `generated_at`) and static file serving.
3. Front end: remove the Opportunities/shortlist panel and summary strip, tracking,
   simulator, Resume review and Labels panels and their nav entries; Market intelligence
   becomes the default view. Remove now-unused CSS. Delete `resume-review.js` and
   `labels.js` (R3) and drop them from `verify_project.py`'s `node --check` list. Nothing
   in `app.js` may display a relevance score, match band or fit.
4. Bump the asset version to `market-v26` in `index.html` and `tests/test_dashboard.py`
   (R4).
5. `tests/test_dashboard.py`: delete tests of removed routes; add one test that each
   removed route now returns 404 (parametrized over one path per removed group, GET and,
   where it existed, POST); keep the market/pipeline/health tests and the asset version
   test.
6. Modules that become unused by the dashboard are **not** deleted in this task (Task 13
   does it), so the gate passes at this commit.

Done when: gate passes; Market intelligence and Pipeline operations render (load the
dashboard on synthetic Gold from the tests or a temp build and check both views return
200 with data); no `resume`/`opportunit`/`tracking`/`labels` route remains in `app.py`.

## Task 13: Delete the resume code; Gold stops writing relevance

1. Delete: `profiles/`, `comparison/` (all of it, including the `requirements.py`
   re-export), `analytics/priority.py`, `analytics/tracking_labels.py`,
   `analytics/relevance_model.py`, `bayesian/relevance.py`, `dashboard/resumes.py`,
   `dashboard/tracking.py`, `models/application_tracking.py`, `models/candidate.py`;
   scripts `compare_applications.py`, `manage_resumes.py`, `fit_relevance_weights.py`,
   `tracking_labels.py`, `label_scorecard.py`, `label_snapshots.py`; tests
   `test_comparison.py`, `test_resume_documents.py`, `test_resume_parser.py`,
   `test_resume_workflow.py`, `test_profile_source.py`, `test_priority.py`,
   `test_bayesian_relevance.py`, `test_tracking_labels.py`, `test_requirement_labels.py`,
   `test_label_review.py`, `test_review_queue.py`, `test_scorecard.py`,
   `test_label_changes.py`, `tests/support/resumes.py`; config `resume_profile.yaml`,
   `ranking.yaml`, `comparison.yaml`, `labels.yaml` (R2).
2. `utils/config.py`: remove the config models and `Config` properties for the deleted
   files (resume profile and its local-file lookup, ranking/priority, comparison, labels,
   B3 `relevance_weights` in `bayesian.yaml`, `resume_ingestion` in `settings.yaml`) and
   the matching YAML keys. Bump `version` in any surviving YAML file whose keys change.
   Remove `JMIP_IGNORE_LOCAL_CONFIG` handling only if nothing else uses it (keep the env
   line in `conftest.py` if it still guards another local file; reword its comment).
3. `analytics/gold_summaries.py`: drop `_relevance_row`, `_resume_summary`,
   `relevance_by_job`, the `resume_relevance` output, `average_resume_relevance` (R5) and
   every relevance column of `current_opportunities` (`rank`, `resume_relevance_score`,
   `match_band`, `matched_*`, `home_*`, `title_tier`, `score_*`, `pre_cap_score`,
   `avoided_title_keywords`, `employment_preferred`, `family_match`, …).
   `SilverToGoldRunner` takes no resume profile. The mart keeps posting, canonical and
   lifecycle fields; rows sort deterministically by (first seen descending, job id) or the
   nearest existing deterministic order; state the order in the report.
4. Callers: `scripts/build_gold.py`, `scripts/collect_candidates.py`,
   `scripts/sync_data.py` (no comparison step; still pulls jmip-data and rebuilds Gold),
   `tests/test_census_collection.py` monkeypatch, `models/__init__.py`, `pyproject.toml`
   package list and `verify_project.py` `TYPED_PACKAGES`. `pymc` stays an optional extra
   (B2/B4/B5 will use it) but no remaining code may import it unguarded.
5. `tests/test_requirements.py`: keep the golden fixture test and the YAML validation
   tests; delete tests that need `comparison.yaml`, `comparison/` or the old import path.
   `tests/test_foundation.py`: drop resume-profile assertions.
6. Reword posting-side comments that mention a resume (R7): `processors/requirements.py`,
   `config/requirements.yaml`, `config/extractors.yaml`, `config/bayesian.yaml`,
   `config/settings.yaml`, `pipeline/candidate_collection.py`,
   `.github/workflows/collect.yml` (comment only; schedule and steps unchanged),
   `scripts/cadence_report.py`, `tests/conftest.py`.
7. `tests/test_gold_summaries.py`: assert the mart and summaries carry no relevance keys and
   Gold writes no `resume_relevance` output.

Done when: gate passes; `git grep -n -i resume -- ':!docs' ':!README.md' ':!CLAUDE.md'
':!.gitignore'` prints nothing (R7); a Gold build on the test fixtures writes
`current_opportunities/mart.json` with no relevance keys; feed bytes for the feed test
fixtures are unchanged.

## Task 14: Docs around the market goal

1. `README.md`: rewritten around the market goal (collection, Bronze/Silver/Gold, market
   filter, feed for job-search-agent, dashboard Market intelligence and Pipeline
   operations, Bayesian roadmap); one line points to tag `v1.0-candidate-workflow` for the
   retired resume workflow; command list matches what exists.
2. `CLAUDE.md`: drop the Phase 6.3 section and resume commands; code map without the
   deleted modules; rules updated (privacy now: Van's leftover private folders stay
   git-ignored and untouched, watchlist rule unchanged; tests synthetic only; asset version
   `market-v26`); roadmap table per design section 12.
3. `docs/design/phase-8-b3-relevance-weights.md`: a banner at the top: "Retired
   2026-12-03 with the resume side; see tag `v1.0-candidate-workflow`." Content unchanged.
4. `docs/testing-and-verification.md`: section 2 coverage table without the removed test
   files and the "Resume side (retiring)" row; `node --check` list; dashboard row asset
   version; any section 8/9 wording that assumes a resume workflow updated; add the new
   checks from Tasks 12 and 13 (removed routes 404, Gold has no relevance keys).
5. Build plan Milestone 4 rows marked done with the PR link placeholder.
6. The Lucid architecture chart is updated by the controller (not the implementer), or
   listed as a follow-up in the PR if not possible.

Done when: Van reviews.
