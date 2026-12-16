# JMIP posting feed changelog

One entry per `feed_version`, newest first: the version, the date, what changed, and what a
consumer must do. `feed_version` is a `"MAJOR.MINOR"` string, in `manifest.json` (the value
to check) and in `schema.json`.

- **MAJOR** (breaking): a field removed or renamed; a field's type changed, including a
  field becoming nullable; a field's meaning or unit changed; an enum value removed or
  renamed; the `posting_key` format changed; the file layout or path changed. A breaking
  change ships as expand, then contract: the new field first, in a MINOR version, with the
  old one marked `"deprecated": true` in `schema.json`, and the old one removed no sooner
  than 4 weeks later. The last old-format commit is tagged `feed-v<MAJOR>-final`.
- **MINOR** (additive): a field added; an enum value added; a new file in `gold/feed/`; a
  nullable field becoming always filled.
- **No version change:** new targets or cohorts, values moved by tuning (skills, titles,
  requirement rules), and data fixes within a field's existing meaning. Tuning that moves
  values a lot is noted here without a version bump.

## 1.2 (2026-12-16)

`manifest.json` gains each target's board state (the dead-board rule,
`docs/design/2026-12-15-dead-board-rule.md` in JMIP). No line change: `schema-1.2.json`
differs from 1.1 only in its `feed_version` value.

- Per target, `board_state`, one of:
  - `ok`: none of the states below;
  - `stale`: 3 straight attempted runs failed or found 0 postings;
  - `suspicious`: the board answers but has listed 0 postings for 7 or more days;
  - `dead_candidate`: 14 days since the last successful collect, or 3 straight
    board-not-found (404) runs; awaiting a person's confirmation, still collected (a 404
    candidate only by a weekly probe) and still in the feed;
  - `dead`: a person confirmed the board dead (`dead_since` in JMIP's config) and no probe
    has found postings since;
  - or `null` for a target with no state (one no longer configured).
- A `dead` target's `postings/<target>.jsonl` is removed, while its manifest entry stays
  (with its `last_successful_run`). A dead board that a probe finds postings on again
  returns to `ok` by itself, and its lines come back with their original `first_seen_at`.

Consumer: accept `1.2` and update the expected `schema_hash` (only the version value
changed). A target whose `board_state` is `dead` has closed its board: drop its postings
rather than treating the missing file as unknown. `stale`, `suspicious` and `dead_candidate`
are warnings; their files (if any) are still the target's best data.

## 1.1 (2026-12-03)

`manifest.json` gains run status. No line change: `schema-1.1.json` differs from 1.0 only in
its `feed_version` value.

- Top-level `quality_gate`: `{"passed": bool, "failed_checks": [metric names, sorted]}`, or
  `null` when the build ran without a quality summary. `failed_checks` lists the rule-based
  blocking checks that failed; while the Bayesian gate is advisory (today) `passed` is false
  exactly when that list is non-empty.
- Per target, `last_run_outcome`: `"succeeded"`, `"partial"` (the run's budget stopped the
  target part way), `"failed"`, `"skipped"`, or `null` (the target was not in this run).
- `last_successful_run` advances only on `"succeeded"`. A `"partial"` run no longer moves
  it, so it names the last run that fetched the target in full. A `last_successful_run`
  that 1.0 advanced for a budget-cut target is carried forward until that target next fully
  succeeds.

Consumer: accept `1.1` and update the expected `schema_hash` (only the version value
changed). Treat the lines of a `partial`, `failed` or `skipped` target as from its
`last_successful_run`. A target with no file and an outcome other than `succeeded` is
unknown, not empty. `quality_gate.passed == false` means the data landed but JMIP's checks
failed: report it; the lines are still the run's best data.

## 1.0 (2026-12-01)

First version.

Files: `postings/<target>.jsonl` (one file per target, one line per active posting, sorted
by `posting_key`), `schema.json` (JSON Schema of a line), `manifest.json` (`feed_version`,
`generated_at`, `collection_run_id`, `row_count`, `schema_hash`,
`targets: [{name, last_successful_run}]`), and this file.

Line fields: `posting_key`, `job_id`, `source`, `external_id`, `url`, `company`, `title`,
`location`, `country`, `country_source`, `region`, `city`, `workplace_type`, `description`,
`employment_type`, `experience_level`, `seniority`, `family`, `salary_min`, `salary_max`,
`salary_currency`, `salary_period`, `salary_min_posted`, `salary_max_posted`,
`salary_period_posted`, `posted_at`, `expires_at`, `first_seen_at`, `skills`,
`requirement_lines` (`{text, kind, required}`), `collection_mode`, `cohort`.

Consumer notes:

- Read tolerantly: ignore fields you do not know, and map an enum value you do not know to
  your own "unknown".
- `posting_key` (`<source>:<target>:<external_id>`) is the line's identity. It stays the
  same when a board edits a title or location; `job_id` may change then. `first_seen_at` is
  the earliest time any version of the posting was seen.
- Every line is an active posting as of its target's `last_successful_run`. A closed
  posting drops out of its file; there is no `lifecycle_status` field.
- `country` (canonical English name, for example `United States`) and `country_source`
  (`stated`, `matched`, `default`) are null when the location names no country.
- Salary: `salary_min`, `salary_max` are annualized, with `salary_period` `yearly`;
  `salary_min_posted`, `salary_max_posted`, `salary_period_posted` are as posted
  (`salary_period_posted` is null when the posting names no period). With no amount stated,
  all seven salary fields are null.
- `schema_hash` is `sha256:` plus the hex SHA-256 of `schema.json`'s bytes; it changes only
  when the schema does.
