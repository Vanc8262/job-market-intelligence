# Cloudflare market dashboard — build plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:subagent-driven-development. One
> task per subagent, a task review after each, a milestone review before each PR.

**Goal:** a private, daily-rebuilt market dashboard on Cloudflare in visual direction B, behind
our own login, reading one validated `snapshot.json` exported from Gold.

**Spec:** `docs/design/2026-12-27-cloudflare-dashboard-design.md` (the authority once Van
approves it). Acceptance: its section 9 checks, added to `docs/testing-and-verification.md` in
the PR that builds each one.

## Global constraints

- Python 3.12+, line length 100, Ruff + strict mypy; TypeScript strict. Before every commit run
  `ruff format .` then `scripts/verify_project.py` (must print `All checks passed.`), and for
  web changes `npm run check` in `dashboard/web` (tsc, Vitest).
- Tests use synthetic data only. Fixtures include one invented watchlist target so the privacy
  test has something to catch.
- Config over code: staleness hours, top-N sizes, limits notes and project status live in
  `config/dashboard.yaml`, validated in `utils/config.py` (`extra="forbid"`).
- The local dashboard (`dashboard/app.py`, `dashboard/static/`) is not changed, except the
  "Postings analyzed" fix in Task 0.
- Nothing is deployed until Milestone 4, and only after the gate passes every check.
- Commits as in `CLAUDE.md`; one PR per milestone.

## Milestone 0 — quick fix in the local dashboard (small PR, optional, can go first)

**Task 0.** "Postings analyzed" shows `records_analyzed` (27,023 on 2026-12-27), which counts
watchlist postings; show `market_records` (25,666) and name the exclusions. Regression test in
`tests/test_dashboard.py`; bump `?v=market-v31` in both places.

## Milestone 1 — snapshot (Python)

**Task 1. Models and fixtures.** `dashboard/snapshot/models.py` (all sections, `extra="forbid"`),
`config/dashboard.yaml` + its model, `dashboard/web/src/fixtures/full.json` and `empty.json`
(every section null), committed `snapshot.schema.json`. Tests: models round-trip both fixtures;
schema file matches `model_json_schema()`.

**Task 2. Section builders.** `dashboard/snapshot/sections.py`: overview, skills, roles,
employers, locations_pay from the Gold readers; pipeline from the same readers as
`/api/pipeline-operations` plus board health; project from config and the Part E scorecard
(counts only). Each builder has unit tests against synthetic Gold. The Home lead sentence is
generated from data (no hand-kept text).

**Task 3. Export and CLI.** `dashboard/snapshot/export.py` (each section in its own try; issues
list; limits keyed by place), `scripts/export_dashboard_snapshot.py` (`--out`, `--schema-out`,
JSON summary on stdout, non-zero on failure). Tests: a broken section gives `null` plus an issue
and never a crash; watchlist names never appear in the output; file under 1 MB on a large
synthetic Gold; every limits place in the web code has a note and every note is used (the test
reads the web source for `place=` keys).

Milestone 1 review, then PR 1. Verified by running the export against a real jmip-data checkout
and comparing Home figures with the design's section 3 table.

## Milestone 2 — site (TypeScript)

**Task 4. Scaffold and shell.** `dashboard/web`: Vite, React, TypeScript strict, HashRouter,
`theme.css` with the section 5 tokens, bundled Plex fonts, `format.ts` (every formatter accepts
null; true minus sign; em dash for missing), `snapshot.ts` (refuses an unknown
`schema_version`), shell (brand, page links, snapshot light by the section 3 rules, sign out,
issues banner), `NotAvailable`, `PageBoundary`, `Limits`, `ShowValues`. Generated
`snapshot.gen.ts`; a test fails when it differs from the schema. Add a Node job to
`quality.yml`.

**Task 5. Chart blocks.** `IntervalBars` (share with 90% interval), `HeatTable` (plain table,
5-step scale, interval under each value), `DotInterval` (one skill by family), `StackedBar`,
`RankBars`, `RunBars`. Animation off; every block takes a `values` table for Show values.

**Task 6. Overview page** from mockup B. **Task 7. Skills.** **Task 8. Roles and Employers.**
**Task 9. Locations & pay.** **Task 10. Pipeline.** **Task 11. Project.** One component per
section from the start. Each page task adds Vitest renders with the full and the empty fixture,
and a review of screenshots at 1440 and 390 px before the next page starts.

**Task 12. Browser tests.** Playwright from `dashboard/web`: every page at 1440 and 390 px, no
console errors, no sideways scroll, every chart has marks, no request leaves the site.

Milestone 2 review, then PR 2.

## Milestone 3 — own login

**Task 13. Platform check (no code).** Read current Cloudflare docs and record in the design
doc: Workers static assets with `run_worker_first`, free-plan request and CPU limits, fail-closed
behaviour past the limit, `preview_urls` and workers.dev addresses, D1 free limits. If any
section 6 rule cannot be met on Workers, switch to the Pages fallback and say so in the PR.

**Task 14. Gate.** `dashboard/web/worker/`: the gate on every request, D1 schema (`users`,
`sessions`, `attempts`), login page in style B, sign-in and sign-out (POST, same origin),
cookie flags, rate limit by address and IPv6 /64, `Cache-Control: private, no-store`, security
headers. Unit tests for every section 6 rule, run with Wrangler's local runtime.

**Task 15. Admin command.** `dashboard/web/scripts/logins.mjs` (create, reset, remove, list)
run by Van on the laptop against D1 through Wrangler; prints generated passwords locally only.
Passwords: 12 characters by default (`--length 10..12`), letters, digits and at least two
specials, from `crypto.getRandomValues` with rejection sampling; tests check length, the
specials rule and that no hand-typed password is accepted.

Milestone 3 review, then PR 3.

## Milestone 4 — publish (needs Van)

**Task 16. Workflow, publishing off.** `.github/workflows/dashboard.yml` as design section 7,
deploy step skipped while `DASHBOARD_DEPLOY` is not `on`;
`dashboard/web/scripts/check_dashboard_published.mjs`.

**Task 17. Cloudflare setup with Van**, in this order: account and connection; scoped API token
and GitHub secrets (Van); D1 database and schema; `workers.dev` address only (`preview_urls = false`, no custom domain); first
deploy from a run with the gate in place; confirm fail-closed; Van creates his login; private-window checks of the main address,
`/snapshot.json` and an asset; then `DASHBOARD_DEPLOY=on`. Record the steps that worked in
`README.md`.

**Task 18. Docs.** `README.md` (how to open, add a viewer, rebuild), `CLAUDE.md` code map and
commands, `docs/testing-and-verification.md` rows from design section 9.

Milestone 4 review, then PR 4. Done when the design's checks all pass on the live site.
