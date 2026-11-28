# Review: market refocus design

Reviewed: `docs/design/2026-11-28-market-refocus-design.md` (merged in PR #28), 2026-11-28.
Checked against the code on `master` (9a236f4), Van's jmip-data clone on the laptop (last
pulled 2026-11-03), and the job-search-agent repo (`5908d68`, ADR-0001 and plan Task 5).

Verdict: **sound; build it, with two storage amendments before the census starts.** The
direction, the census-per-source-family choice, the cohort/panel rule, the private watchlist
and the build order all hold up. Two findings (R1, R2) would make jmip-data grow with the
number of postings instead of the number of changes, which is the thing Part C and the
per-target feed were designed to prevent. Both are small to fix if done before the first
cohort, and expensive after.

Severity: **High** = fix before the first census cohort. **Medium** = fix in the PR that
builds the part. **Low** = note for the builder.

## Findings

### R1 (High). Silver is rewritten for every seen posting on every run

Part C fixes Bronze churn, but Silver has the same problem in a different place.
`pipeline/lifecycle.py` `_save_observation()` writes `last_seen_at` and
`ingestion_batch_id` into each posting's Silver file every time the posting is seen, and
`pipeline/processing.py` `_apply_observation()` does the same for every Bronze snapshot it
reads. Evidence: the laptop clone's runs from 2026-10-29 to 2026-11-03 each changed
1,045 to 1,160 files, with 732 Silver files in the tree, so effectively every Silver file
changes every day even when no posting changed.

At 605 postings this is a few MB a day. At census scale (10,000 to 20,000 postings, Silver
about 70 KB each today: 51 MB for 732 files) it is a full Silver rewrite per run, which git
packs with deltas but still has to diff and store daily, and every collect run's commit
touches tens of thousands of files.

**Proposed amendment:** keep per-run observation state out of the posting files. Silver
posting files hold content and slowly changing status only (`first_seen_at`, `status`,
`is_active`); `last_seen_at` and `ingestion_batch_id` live in lifecycle state
(`gold/lifecycle/state.json`, already one file per pipeline, keyed by target and reference)
and are joined in when Gold builds. A Silver file is rewritten only when its semantic
signature or status changes. Success measure, like Part C's: files changed per run on the
current targets drops from about 1,050 to the number of new, changed and removed postings.

### R2 (High). Feed lines carry fields that change every run

Section 9 picks per-target sorted files so that "files change only where a board changed".
But each line includes `last_seen_at` (changes every run for every active posting) and
`lifecycle_status`. With those in the line, every target file changes every day and the
per-target layout buys nothing.

**Proposed amendment:** drop `last_seen_at` from the line. A line in `postings/<target>.jsonl`
means "active as of that target's last successful run", which `manifest.json` already lists
per target. Keep `first_seen_at` (stable). `lifecycle_status` is always "active" in a file of
active postings, so it can go too. The agent's Task 5 mapping does not use either field
(they are in the handoff's "also carries" list), so this costs the agent nothing, but it is
a shared contract: record it in the agent repo's ADR-0001 notes when Part D lands.

### R3 (Medium). "A board that 404s three times is disabled automatically" has no place to live

Target config is in the public JMIP repo, and the collector cannot edit it. The design should
say the disable is **state**, written by the collector to jmip-data
(`gold/collection/board_health.json`: consecutive failures and `disabled_since` per target),
read by the registry at run time, shown in the run summary and on Pipeline operations, and
cleared only by a human (a config change that bumps the target's `added_on`, or deleting the
entry). A disabled board drops out of the trend panel through the 90%-success rule anyway.

### R4 (Medium). The US filter counts some non-US postings as US

`processors/normalizer.py` fills `country` from `default_country: United States`
(`config/locations.yaml`) whenever it found a city or region but no country. A posting in
"Toronto" or "Bangalore" whose country was not in the configured list becomes a US posting.
With census collection, non-US postings are a much larger share than today, so the market
filter (section 7) inherits this error.

**Proposed amendment:** record how the country was found (`country_source`: `stated`,
`matched`, `default`) in Silver, count `default` as unknown for the market filter, and add a
`known_country_coverage` metric to the quality gateway. The posting labels in Part E add a
"Is this a US posting?" question so the error rate is measured (see
`docs/testing-and-verification.md`, section 5).

### R5 (Medium). The original 18 employers carry the same bias as the watchlist

Section 7 keeps watchlist employers out of market estimates "because they are chosen for
applying". The 18 current targets (`cohort: 2026-10-original`) were picked the same way.
Their Greenhouse, Lever and Ashby boards would enter the census panel in the first window.

**Question for Van:** include the original cohort in the panel (more data, some bias) or
report it only as a sensitivity series like the queried sources (cleaner). Recommendation:
keep them in the panel only if they would have passed the board-selection rules on their
own (industry/size coverage), and always publish the panel's estimates with and without
them for the first window so the effect is visible.

### R6 (Low). Two writers to jmip-data

The agent will edit `config/watchlist.yaml` in jmip-data while `collect.yml` pushes with
`git push origin HEAD:main` and no pull first. If the agent pushes during a collect run,
the collector's push is rejected and the run's data is lost from the repo (the run still
"fails" for an unrelated reason). Add a fetch-and-rebase retry before the push in
`collect.yml` (data files and `config/watchlist.yaml` never overlap, so the rebase is
conflict-free).

### R7 (Low). New metadata fields and the change counters

`collection_mode` and `cohort` are new `PostingMetadata` fields. They must stay out of the
semantic signature and `content_hash`, or the first census run counts every existing posting
as "updated". Old Silver records read with `collection_mode: queried`, `cohort:
2026-10-original`. Same rule for `country_source` (R4).

### R8 (Low). Which postings survive the census cap

When a board is larger than the 2,000 cap, the design does not say which 2,000 are kept. Make
it deterministic (sorted by reference), flag the board as `capped` for that run in the
summary, and exclude capped board-runs from panel shares (a truncated board is not a census).

### R9 (Low). Watchlist targets and the new required fields

`industry` and `size_band` become required on targets, but watchlist entries come from the
agent's list, which has neither. Make them required only for non-watchlist cohorts (a model
validator in `utils/config.py`), since watchlist targets never enter market estimates.

### R10 (Info). State of the agent repo

The design (and project memory) describe job-search-agent as docs-only. It now has code:
Task 1 (profiles) is merged and ADR-0001 is accepted. Its Task 5 adapter can be built and
merged on a synthetic fixture before Part D exists, as its plan says. The feed contract it
expects (manifest with `feed_version`, schema hash, row count and per-target last successful
run; failing loudly on an unknown version) matches section 9.

## What holds up

- Census only for Greenhouse/Lever/Ashby: confirmed that all three download the whole board
  in one request and serve `fetch_job` from a cache (`extractors/greenhouse.py`
  `_job_cache`, same in `lever.py` and `ashby.py`), so census costs no extra requests.
- Bronze version keys are built from `stable_json_hash(raw_job)` in each extractor's
  `raw_storage_key()` (`extractors/ats_common.py:93`, `ashby.py:164`, `greenhouse.py:235`),
  so Part C's volatile-field fix is a one-function change per source family.
- The per-source access policy check in `extractors/registry.py` already refuses
  non-automated sources, so watchlist targets merged at run time get the compliance check
  for free.
- Build order: waiting to delete the resume side until the agent reads the feed is right.

## Decisions requested

| # | Question | Recommendation |
| --- | --- | --- |
| Q1 | Adopt R1 and R2 (no per-run fields in Silver posting files or feed lines)? | **Decided by Van, 2026-11-28: yes, fixed in Milestone 1** |
| Q2 | Original 18 employers in the trend panel? (R5) | **Decided by Van, 2026-11-28: yes, they join the panel** (the first window still reports a with/without comparison as a check) |
| Q3 | Adopt R3, R4, R6 to R9 as builder notes? | Yes |
