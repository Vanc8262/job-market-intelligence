# Cloudflare market dashboard

Status: draft for Van's review, 2026-12-27. Nothing is built until Van approves this document
and the build plan (`docs/superpowers/plans/2026-12-27-cloudflare-dashboard-plan.md`).

Decisions already made by Van (2026-12-27, project thread "Redesign JMIP dashboard and login
screen"):

- Visual direction **B, Market report**: light, editorial, one accent, figures in a mono face.
  Mockups (Home and Sign in, real Gold numbers from 2026-12-27):
  https://claude.ai/artifact/FDqMApW87Ev8Vni49z7EYG (options A and C stay there for reference).
- **Own login** (username and password), not Cloudflare Access. Reason checked on 2026-12-27:
  on the Zero Trust Free plan the Access login page only takes a name, logo, header, footer and
  colours; fully custom HTML login pages need Pay-as-you-go or Enterprise
  ([changelog 2026-10-27](https://developers.cloudflare.com/changelog/post/2026-10-27-access-custom-pages/)).
- **Workers with static assets** for hosting (Van, 2026-12-28), with the Pages fallback only if
  a section 6 rule cannot be met on Workers (checked in build plan Task 13).
- **`*.workers.dev` address** (Van, 2026-12-27, after first choosing a custom domain), one viewer (Van), and a password format (Van, 2026-12-27): 10 to 12
  characters, letters and digits with at least two special characters. See section 6.
- **Home answers six questions**: (1) which skills are in demand, (2) how skill demand differs
  by role family, (3) which roles are hiring, (4) where the roles are and what they pay,
  (5) whether today's data is healthy, (6) where the project stands.

Source of the method: Van's dashboard design document (from the SpaceX valuation project,
2026-12-27), which has run on Cloudflare free tiers since 2026-12-19. This design keeps its
rules (one validated `snapshot.json`, null-safe sections, "i Limits" and "Show values" on every
figure, protect before publish, check after publish) and changes the pages, data and look.

## 1. Goal and non-goals

Goal: a private dashboard Van can open from any device, rebuilt daily from Gold, that shows the
market estimates with their evidence (counts, sample size, interval, window) as rule 9 in
`CLAUDE.md` requires.

Non-goals:

- No public page yet. The weekly public market report (roadmap, after B2) can reuse this site's
  components later; it is a separate decision.
- No writes. Labeling (Part E `POST /api/posting-labels`) stays in the local dashboard
  (`python -m dashboard.app`), which keeps working unchanged. The new site shows label progress
  read-only.
- No live data. Every figure is daily; nothing is worth a live API.
- No calculation in the browser beyond formatting and counting days. Estimates come from
  `analytics/` and `bayesian/` as today.

## 2. Architecture

```text
collect.yml (daily 10:17 UTC, unchanged) -> pushes jmip-data
        |
        v  workflow_run: completed
dashboard.yml: checkout JMIP + jmip-data at the pushed commit (clean)
        -> scripts/export_dashboard_snapshot.py -> snapshot.json (validated)
        -> npm ci && npm run build (dashboard/web)
        -> wrangler deploy (only if repository variable DASHBOARD_DEPLOY == on)
        -> scripts/check_dashboard_published.mjs (signed-out requests must all be refused)

browser -> Worker (login gate runs first on every request) -> static assets incl. snapshot.json
                       |
                       +-> D1: users (hashes), sessions (hashes), failed attempts
```

### Hosting: Workers with static assets (recommended) or Pages

Cloudflare is folding Pages into Workers, and its migration guide describes Workers as having
"a broader set of features" ([migrate from Pages](https://developers.cloudflare.com/workers/static-assets/migrate-from-pages/)).
With `assets.run_worker_first = true` the Worker runs "before static assets on every request",
so one gate covers every file, including `snapshot.json`. Recommendation: **Workers with static
assets**, `run_worker_first = true` (never a route list: unmatched paths would skip the gate),
`preview_urls = false`.

Fallback: Pages with `functions/_middleware.ts`, the setup proven in the SpaceX dashboard. Pick
it if any check in section 6 cannot be met on Workers.

Must be verified in Cloudflare's current docs at setup time (build plan Task 13), not assumed:

1. Free plan: 100,000 Worker requests a day, 10 ms CPU per request
   ([limits](https://developers.cloudflare.com/workers/platform/limits/)). Whether static
   asset requests count, and what a request past the limit does. If the Worker **fails open**
   past the limit, assets would be served without the gate, so the route must **fail closed**.
2. That `preview_urls = false` and the workers.dev setting leave no unguarded address.

### Tech stack

As in the source document (React + TypeScript strict + Vite, `HashRouter`, hand-written
SVG and HTML charts, bundled fonts, one `theme.css`, Vitest + Testing Library, Playwright,
Wrangler). Recharts can come with Part F. Versions are pinned at build time from each package's current release, not copied
from the source document.

Fonts: IBM Plex Sans and IBM Plex Mono through `@fontsource` (bundled; no outside requests).

### Folder layout (new code only)

```text
dashboard/snapshot/models.py      pydantic models of snapshot.json (extra="forbid")
dashboard/snapshot/sections.py    one builder per section, each from Gold / ops readers
dashboard/snapshot/export.py      build(): sections in their own try, issues list
scripts/export_dashboard_snapshot.py   CLI: --out, --schema-out (JSON output, non-zero on failure)
config/dashboard.yaml             staleness hours, top-N per list, limits notes, project status
dashboard/web/                    the site (package.json, vite.config.ts, src/, worker/, e2e/)
dashboard/web/worker/             login gate, D1 access, login page HTML
dashboard/web/scripts/logins.mjs  owner's admin command (create, reset, remove, list)
.github/workflows/dashboard.yml   export, build, deploy, post-publish check
```

The existing `dashboard/app.py`, `dashboard/static/` and `dashboard/posting_labels.py` stay as
the local dashboard.

## 3. Pages

Each page starts from a question. Every chart has "Show values"; every figure that can mislead
has "i Limits"; a missing section shows "Not available" with the reason.

| Page | Question | Contents (from Gold today) |
| --- | --- | --- |
| Overview (Home) | The six questions at a glance | Lead sentence generated from data; four figures (market postings and employers, distinct skills, remote or hybrid share, median stated USD pay with disclosure share; the workplace label is "Onsite or not stated", because a posting that names no workplace counts as onsite); skills by role family heat table (top skills x technical families, 90% intervals); role families; where and pay; "How this was made" (run, quality gate, board health, next run); roadmap line |
| Skills | Which skills, how sure | Top skills table with posting count, share, 90% interval, explicit vs inferred; skill picker showing one skill's share by family (dot + interval); categories; coverage |
| Roles | Which roles are hiring | Families with counts and shares; "Not classified" shown as its own row, never hidden; seniority mix; top normalized titles with variant counts |
| Employers | Who is hiring | Market employers by postings, remote count, salary listed. Watchlist employers never appear |
| Locations & pay | Where, and what it pays | Workplace mix; regions and cities; salary coverage; USD median, average and count (no range: single stated figures are unchecked and can be extraction mistakes); by-employer pay where disclosed. Non-USD currencies listed separately, never converted |
| Pipeline | Is today's data healthy | Latest run by stage with times; run history (arrives with the publishing workflow, build plan Task 16; until then the page says it is not collected); quality gate metrics with thresholds, without intervals (only real checks are counted as passed, not reported-only figures); Bayesian gate verdicts; lifecycle events; board health counts and the boards to watch, without dates |
| Project | Where the work stands | Phases and parts with status words and progress (from `config/dashboard.yaml` `project_status`); Part E label progress read-only; key dates |

Sign in and signed-out pages: as in mockup B. No data appears before sign-in.

### Home figures, verified against Gold of 2026-12-27

| Figure | Value | Source |
| --- | --- | --- |
| Market postings | 25,666 | `manifest.market_records` (not `records_analyzed` 27,023, which includes 1,357 watchlist postings; the local dashboard has this wrong today) |
| Employers | 186 | `employers.distinct_employers` |
| Python share | 21.2% (90% CI 20.8 to 21.6) | `skills.bayesian.skills[].interval` |
| Python in data science | 77.9% (74.6 to 81.2), n 426 | `skills.bayesian.skills[].by_family` |
| Not classified family | 7,843 (30.6%) | `skills.bayesian.families` (`other`) |
| Remote or hybrid | 32.7% | `locations.workplace_types` |
| USD median midpoint | $226,800, n 3,037; 12.4% of postings state pay | `salaries` |
| Quality gate | 15 of 15 passed | `data_quality` |
| Boards collected | 190 of 191 | `collection` run summary |

### Status rules (header light and Pipeline)

| Light | When |
| --- | --- |
| Green | Every stage passed, no board failed, snapshot under 26 hours old |
| Amber | Snapshot over 26 hours old; or the run finished but one or more boards failed or were skipped; or a board is stale, suspicious or a dead candidate |
| Red | A stage failed (collection run, lifecycle, Gold, feed), the quality gate failed, or the export issues list is not empty for a Home section |
| Grey dashed | Not built or unknown |

26 hours = the daily cycle plus two hours. It lives in `config/dashboard.yaml`. This fixes the
local dashboard's "failed" headline when only 1 of 191 boards failed: that is amber, with the
board count beside it.

## 4. Snapshot contract

One file, `snapshot.json`, defined once in `dashboard/snapshot/models.py`. TypeScript types are
generated from its JSON Schema; a test fails when the committed schema or types differ from the
models.

Top-level fields: `schema_version` (`"1"`), `built_at`, `built_by` (run id, URL, commit of JMIP
and of jmip-data), `gold_generated_at` (from the Gold manifest, `null` if unreadable),
`stale_after_hours` (from config, so the site can turn amber on its own), `issues` (sentences), `limits` (notes keyed by place), then one field per
section, each `null` with an issue when its builder fails: `overview`, `skills`, `roles`,
`employers`, `locations_pay`, `pipeline`, `project`.

Rules beyond the source document's:

1. **Watchlist privacy.** No watchlist employer or target name may enter the snapshot. Market
   sections read only market records. Board lists in `pipeline` name a target only if it is a
   market target in `config/collection.yaml`; any other target appears as `watchlist#<hash>`
   using the existing helper in `extractors/registry.py`. A test builds a snapshot from fixtures
   that contain a watchlist target and fails if its name appears anywhere in the file.
2. **No personal data**: no label notes, no names, no emails. Label progress is counts only.
3. Top-N lists are cut in the export (sizes in `config/dashboard.yaml`), keeping the file under
   1 MB (Gold's market summary is 3.5 MB today, mostly long tails).
4. Shares are numbers in 0..1; money is a number with a stated currency; the page only formats.
5. Export from a clean checkout of committed JMIP and jmip-data, so a snapshot names both
   commits.

## 5. Look (option B)

| Role | Value | Contrast on white |
| --- | --- | --- |
| Ground / panels | `#FFFFFF`, `#F4F5F7` | |
| Ink | `#16181D` | 17.8 |
| Secondary text | `#3A4256`, `#4A5163` | 10.0, 7.9 |
| Rules | `#16181D` (section), `#D6D9DE` (row) | |
| Accent, links | `#1F4FD8` | 6.6 |
| Good | `#1A8754` | 4.5 |
| Waiting / not classified | `#9A5B00` text, `#B86E00` marks | 5.4, 4.0 (marks need 3:1) |
| Failed | `#C62828` | 5.6 |
| Sequential (heat table, 5 steps) | `#F3F6FC` `#DCE6FA` `#B4C8F5` `#7FA0EC` `#2F5BD3` | white text on the darkest |

Type: IBM Plex Sans (headlines 600, body 15 px), IBM Plex Mono for every figure. Layout: 1200 px
max width, sections separated by a 1 px ink rule, no boxed tiles; below 900 px everything stacks
and wide tables scroll in their own box. Every status colour has words beside it. Each section
opens with its answer as a sentence ("Software is a quarter of the market").

## 6. Sign-in design (own login)

Follows the source document's rules, which are kept as acceptance checks:

- The gate runs before every file. Any error, missing database or missing binding refuses;
  it never falls through to the page.
- The owner generates passwords on the laptop (`logins.mjs`); people never choose them. Random
  passwords make a salted SHA-256 safe within the 10 ms CPU limit. Format (Van, 2026-12-27):
  12 characters by default (10 allowed), drawn from letters, digits and specials, with at
  least two specials, every character picked with a cryptographic random source. Twelve such
  characters give about 74 bits; ten give about 62, which is why 12 is the default. A
  password typed by hand rather than generated is refused by `logins.mjs`.
- Only the Worker's own `<name>.<account>.workers.dev` address serves the site:
  `workers_dev = true`, `preview_urls = false` (no per-version preview addresses), no routes or
  custom domains. The post-publish check also tries a version preview address and must be
  refused. One viewer (Van) at launch. Only hashes of passwords and
  session tokens are stored, in D1. Passwords never pass through chat, GitHub or a Claude
  session.
- Cookie `__Host-session`, HttpOnly, Secure, SameSite=Lax, 30 days. Sign-in and sign-out only
  as POST from the site's own origin.
- After 10 failures in 15 minutes an address is paused (an IPv6 /64 counts as one address);
  the account is never locked. One message for wrong name or wrong password, with the same work
  done for both.
- Private responses carry `Cache-Control: private, no-store`. Security headers allow only the
  site's own files.
- The route fails closed past the free daily limit (to be verified, section 2).
- Never roll back to a deployment older than the gate.

## 7. Publishing

`dashboard.yml` runs after each completed `collect.yml` run and on manual dispatch (a
"rebuild only" mode for code changes). The collection schedule does not change.

1. Check out JMIP at the triggering commit and jmip-data at its latest pushed commit (read-only
   deploy key).
2. Export the snapshot. A failed export stops the run; nothing deploys.
3. Build. Deploy with Wrangler only when `DASHBOARD_DEPLOY` is `on`.
4. Ask the live site for `/`, `/snapshot.json` and `/assets/` files without a session; fail the
   run unless all are refused.

The deploy job holds only `CLOUDFLARE_API_TOKEN` (scoped to this one Worker's account, Workers
edit) and `CLOUDFLARE_ACCOUNT_ID`. JMIP is public, so Actions minutes are free; the snapshot is
never committed or uploaded as an artifact (it is built and deployed in the same job).

## 8. What Van will need to do

Up front, so nothing waits later:

1. Create or sign in to a Cloudflare account and approve the Cloudflare connection for setup
   (OAuth for the Cloudflare MCP server or `wrangler login`).
2. Create the API token in the Cloudflare dashboard (I give the exact scope) and add it with the
   account id as GitHub secrets.
3. On the laptop, run `logins.mjs create van` once; it prints the password locally.
4. Open the site in a private window to confirm the checks in section 6.

Setup follows the project's setup rule: check Cloudflare's official agent tools first
(Cloudflare skills, the hosted MCP server at `mcp.cloudflare.com`, Wrangler), use current docs,
ask before global installs, and record the steps that worked in `README.md`.

## 9. Testing additions

To be added to `docs/testing-and-verification.md` in the PRs that build them:

| Level | Check |
| --- | --- |
| L1 | Snapshot models: export from full and empty fixtures; every section null-safe; schema and generated types match; every limits place used and every note used; watchlist names never appear; file under 1 MB |
| L1 | Web: `tsc --noEmit`, Vitest (each page renders with the full and the all-null fixture), in `quality.yml` as a Node job |
| L1 | Worker: unit tests for refuse-on-error, rate limit, cookie flags, POST-only origin check, same response for wrong name and wrong password |
| L1 | Playwright: every page at 1440 and 390 px, no console errors, no sideways scroll, every chart has marks, no outside requests |
| L2 | `dashboard.yml` post-publish check: signed-out requests to `/`, `/snapshot.json` and assets are refused |
| L5 | Release checklist: private window on the main address shows only sign-in; header turns amber when a run is missed |

## 10. Open questions for Van

None at the time of writing.
