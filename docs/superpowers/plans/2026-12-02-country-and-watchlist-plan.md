# Country inference and watchlist filter: plan

Date: 2026-12-02. Requested by Van after collection run #44 failed the data-quality gate
(`known_country_coverage` 71% against the 0.85 minimum; 513 of 651 unknown-country market
postings are Cloudflare, Athena is also affected).

Spec: `docs/design/2026-11-28-market-refocus-design.md` (section "Market filter", the cohort
paragraph naming watchlist targets, and the feed contract's "Country may be null") and
`docs/testing-and-verification.md` (Gold row "Market summaries count only active, US,
technical-family, non-watchlist postings", and the private-data row).

## Global constraints

- Never invent a country. A country is set only from source evidence (a stated country field,
  the location text, or the source's office list). Ambiguous evidence (offices in more than one
  country, an office that resolves to no country) leaves `country` null. Country may be null in
  the feed (Van, 2026-12-01).
- `country_source` keeps its three values `stated`, `matched`, `default` (the feed contract
  and `models/job_posting.py` `Literal`). A country found from an office list is `matched`.
- Do not lower `known_country_coverage` (0.85) in `config/data_quality.yaml`.
- `job_id`, `content_hash`, `duplicate_hash` and the semantic signature must not change for any
  posting (they hash `location.raw`, which this work must not change).
- New YAML keys get a Pydantic field in `utils/config.py` (`extra="forbid"`); bump
  `config/locations.yaml` `version` because country/workplace behavior changes.
- Watchlist postings (`metadata.watchlist is True`) stay in the feed and in per-posting
  outputs, and leave every market statistic and the data-quality gate.
- Tests use synthetic data only. No watchlist employer names anywhere in the repo.
- Python 3.12, line length 100, Ruff + strict mypy. `scripts/verify_project.py` must print
  `All checks passed.` (run `ruff format .` first).

## Task 1: read country from evidence the sources already give

Files: `extractors/workday.py`, `extractors/greenhouse.py`, `models/job_posting.py`,
`processors/normalizer.py`, `config/locations.yaml`, `utils/config.py`, tests in
`tests/test_normalizer.py`, `tests/test_greenhouse_extractor.py`, `tests/test_ats_extractors.py`
(Workday tests live there or in a Workday test file; find them).

1. **Workday stated country.** Workday CXS detail payloads have no `locationCountry`; they
   carry `jobPostingInfo.country.descriptor` (for example `"United States of America"`,
   `"Guatemala"`, `"Japan"`). Set `LocationInfo.country` from `locationCountry` when present,
   else from `country.descriptor` when `country` is an object with a non-empty descriptor.
   The normalizer already canonicalizes it (`United States of America` is an alias of
   `United States`) and marks it `stated`. Test: a payload with location `"Guatemala City"`
   and `country.descriptor` `"Guatemala"` gives country `Guatemala`, source `stated`; one with
   `"United States of America"` gives `United States`.
2. **Greenhouse office list.** Add `office_locations: list[str]` to `LocationInfo`
   (default empty list; documented as not hashed; old Silver files read with `[]`). The
   Greenhouse extractor fills it from `raw_job["offices"]`: for each office, its `location`
   text when non-empty, else its `name`; skip empties; keep order; no duplicates.
3. **Onsite words are workplace words.** Add `onsite_keywords` to `config/locations.yaml`
   (`in-office`, `in office`, `on-site`, `onsite`, `office-based`) with a
   `LocationsConfig` field. They are removed from the raw text before geography is parsed, the
   same way remote and hybrid keywords are (so `"In-Office"` no longer becomes city
   `In-Office` with the default country). Workplace classification order stays hybrid, remote,
   then onsite. `_remove_workplace_terms` also strips `;`, `/` and `|` left over at the ends
   (`"Distributed; Hybrid"` is only workplace words).
4. **Country from offices.** In `_normalize_location`, after the existing raw-text and
   subdivision rules and before `default_country`, when `country` is still None and
   `office_locations` is non-empty: resolve each office text with the same rules used for raw
   text (country named in the text, final comma part as a country token, `City, ST`
   subdivision). If every office resolves and all resolve to one country, set that country with
   source `matched`. Otherwise leave country None (and then the existing default rule applies
   only if city/region came from the raw text, as today). Do not fill city or region from
   offices. Tests (synthetic): `"Hybrid"` with offices `["Austin, TX, United States",
   "Denver, Colorado, United States"]` gives United States / matched; `"Hybrid"` with
   `["Austin, TX, United States", "Lisboa, Lisboa, Portugal"]` gives None; `"Distributed"` with
   `["München, Bayern, Germany", "Remote Germany"]` gives Germany; `"Hybrid"` with `["Atlantis Office"]` (unresolvable) gives None; `"In-Office"`
   with no offices gives country None and city None; `"Hybrid"` with no offices gives None;
   a raw location that already resolves (`"Austin, TX"`) ignores offices that disagree.
   Also prove `job_id`, `content_hash` and `duplicate_hash` are unchanged by
   `office_locations`.
5. Bump `config/locations.yaml` `version` to `1.2.0` with a comment line saying what changed.

## Task 2: keep watchlist postings out of market statistics and the gate

Files: `analytics/gold_summaries.py`, `pipeline/data_quality.py`, tests in
`tests/test_gold_summaries.py` and `tests/test_candidate_quality.py` (or wherever the
data-quality gate is tested; find it), `tests/test_feed.py` only if needed to prove the feed
still includes watchlist postings.

1. **Gold.** `SilverToGoldRunner.run` keeps its current `analyzed` set (active, non-duplicate)
   for the per-posting outputs `resume_relevance` and `current_opportunities` (they are the
   owner's per-posting views, like the feed). The market summaries `skills`, `titles`,
   `employers`, `locations`, `salaries` (and the Bayesian skill shares inside `skills`) use
   `market = [r for r in analyzed if not r.metadata.watchlist]`. Add `market_records` (count)
   and `excluded_watchlist` (count) to the shared context, the manifest and
   `SilverToGoldResult.summary()`. Test: a fixture with two ordinary postings and one active
   watchlist posting (with a distinctive synthetic skill, title and employer) shows the
   watchlist posting in none of the five market summaries, in `current_opportunities`, and
   counts `excluded_watchlist == 1`.
2. **Gate.** `DataQualityGate.run` (the class in `pipeline/data_quality.py`) drops watchlist
   postings from `market_records` and from the duplicate count, so every coverage metric, the
   duplicate share, salary coverage and the Bayesian per-employer groups ignore them. Report
   `excluded_watchlist` in the result summary. Test: a watchlist posting with no country and no
   description does not lower `known_country_coverage` or `description_coverage`, and its
   employer is absent from the Bayesian `by_group` data.
3. Feed unchanged: confirm an existing test proves watchlist postings are still written to the
   feed (with their `watchlist#<hash>` label); add one if none does.

## Task 3 (controller): docs and real-data check

- `docs/testing-and-verification.md`: split the Gold row so the watchlist exclusion is
  **In place** (with the test names) while US and technical-family filtering stays Planned;
  add the gate's watchlist exclusion and the country-evidence checks; update the status date.
- `docs/design/2026-11-28-market-refocus-design.md`: in "Country may be null", say where
  country now comes from (Workday `country`, Greenhouse office list when all offices agree) and
  that mixed-country postings stay null.
- `CLAUDE.md` code map line for `processors/normalizer.py` if useful.
- Replay the latest jmip-data Bronze snapshot available with the old and new code and report
  known-country coverage, Cloudflare and Athena counts, and whether the gate passes; if it
  still fails, report the evidence for retuning rather than changing the threshold.
