# Dead-board rule

Status: confirmed by Van on 2026-12-16 (all recommendations, no empty-board guard). Implements
design `2026-11-28-market-refocus-design.md` section 9, "Removed and dead boards" (rule
approved 2026-12-02). Closes `docs/testing-and-verification.md` risk row "A dead board's
postings stay current" and known gap 6. Built before the `2026-12-panel` window starts.

## What existed before

- `pipeline/board_health.py` counted straight HTTP 404 runs per target and, at
  `disable_after_404s: 3`, set `disabled_since`. Later runs skipped the board
  (`skipped: disabled`) until its `added_on` changed: automatic, permanent, no person
  confirming, no automatic revival.
- A disabled or removed board's postings stayed ACTIVE in Silver, Gold and the feed, because
  the lifecycle only ages a target on a successful search.
- No stale, suspicious or dead state was computed anywhere.

## Real cases (runs from 2026-11-28 to 2026-12-14)

- `spotify-lever` answered with 0 postings on every run since 2026-12-09 (it had about 105).
  The lifecycle removed its postings and its feed file. Under this rule it is suspicious from
  2026-12-16 (7 days of zero), never dead, because the board still answers.
- `chemours-workday` (Workday 429s) failed 14 of 23 runs, succeeding every few days: stale on
  and off, never a dead candidate.
- No board had a 404 streak. Laptop watchlist boards are often throttle-stopped; those stops
  are `skipped`, not failed.

## The rule

Per target, evaluated after every run (GitHub and laptop runs each keep their own board
health file; readers merge them by target):

| State | When | Effect |
| --- | --- | --- |
| ok | none of the below | none |
| stale | 3 straight attempted runs that failed or found 0 postings | listed in the run summary and Pipeline operations |
| suspicious | the board answered successfully but with 0 postings for 7+ days | listed, never dead on this alone |
| dead candidate | 14 days since the last successful collect, or 3 straight hard 404 / board-not-found runs | listed as awaiting confirmation; still collected (a 404 candidate only by weekly probe) and still in the feed |
| dead | a person confirmed it with `dead_since` in config | leaves the feed and market statistics; Bronze and Silver kept |

Definitions:

- A *successful collect* is a target outcome of `succeeded` (the listing answered); a
  budget-stopped (partial) success whose searches answered before the cut counts.
- Runs where the target was `skipped` (budget, throttle stop before any request, waiting for
  a probe, deadline) are not attempts, and neither is a run the watchlist budget stopped
  before any search or listing answered (no search in the outcome succeeded): board health
  records nothing for them, so they neither extend nor reset a streak, but calendar days still
  count toward 14.
- *Empty* means a successful collect with 0 references found.
- A board that succeeds again with postings returns to ok automatically, including a
  confirmed dead board (revival: a success with postings dated after `dead_since`). Revival
  leaves the YAML line for a person to tidy; the run summary lists it as revived.

## Decisions

1. **State lives in** `gold/collection/board_health.json` (and the local copy), extended with
   dates and counters; `pipeline/board_health.py` keeps the state machine. Thresholds sit in a
   `board_status:` block in `config/collection.yaml` (`stale_after_runs: 3`,
   `dead_after_days: 14`, `dead_after_404_runs: 3`, `suspicious_zero_days: 7`,
   `probe_every_days: 7`); `disable_after_404s` is retired.
2. **A person confirms** by adding `dead_since: <date>` (and an optional short `dead_reason`)
   to the target: `config/extractors.yaml` for public boards, jmip-data
   `config/watchlist.yaml` for private ones. Validation: a date, not in the future.
3. **Collecting dead boards.** A confirmed dead board, or a 404 dead candidate, is probed once
   every 7 days, after all market targets; between probes it is `skipped: disabled`. Census
   boards probe with their normal one-request listing; queried boards with their first query
   only. That makes automatic revival possible at almost no cost.
4. **Market statistics.** Gold excludes a dead board's postings from market records by target,
   as it excludes watchlist postings, and the Gold manifest counts them
   (`excluded_dead_board`). Silver is not rewritten and the lifecycle does not mark the
   postings removed, so B4 survival can treat them as censored at the death date, and revival
   needs no repair.
5. **Feed.** A dead board's postings file is deleted; its manifest target stays, with a new
   field `board_state` (`ok`, `stale`, `suspicious`, `dead_candidate`, `dead`) on every
   target. Additive, so feed 1.2 (MINOR): new `config/feed/schema-1.2.json`, earlier schema
   files byte-identical, a CHANGELOG entry, and a heads-up to job-search-agent.
6. **Panel windows.** Part F should count a board-week only while the board was ok or stale.
   Every archived run summary carries the states, which is the history Part F needs; its own
   design decides the weighting.
7. **Surfacing.** The run summary gets a `board_states` block (counts plus names; watchlist
   boards as `watchlist#<hash>`), Pipeline operations shows each target's state and an
   "awaiting confirmation" list, and `scripts/board_status.py` prints the same as JSON.

Sudden empty boards: no guard (Van, 2026-12-16). A census board that answers with an empty
list loses its active postings after `missing_runs_before_removed` runs, as before; the
suspicious flag is the signal, and a board that refills revives its postings.
