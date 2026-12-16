# Part E posting labels (Task 15) task-level plan

Spec: `docs/design/2026-11-28-market-refocus-design.md` section 10 ("Part E: taxonomy
accuracy") and `docs/testing-and-verification.md` section 5 ("L4: sampled human labels").
Parent plan: `docs/superpowers/plans/2026-11-28-market-refocus-build-plan.md`, Milestone 5,
Task 15 ("Posting labels (Part E): `labeling/` with posting items, questions
family/seniority/skills/country, strata `family × source`, Labels view under Pipeline
operations. Done when: first family accuracy estimate with 90% interval").

Started 2026-12-15 on current data, before the census cohort (Van chose "Build cohort, start
labels too"): labeling does not need the cohort, and the queue picks up census boards when
they arrive because items are drawn from whatever Silver holds.

## Goal

The owner can open Pipeline operations → Labels, answer four questions about a randomly
drawn posting, and see family accuracy per family and overall (population-weighted) with a
90% Beta-Binomial interval, plus seniority accuracy, country accuracy, skill precision per
skill, missed skills, and a replay of the current `titles.yaml` over every labeled posting.
The first estimate itself needs the owner's labels; this plan delivers the machinery and a
real-data dry run of the queue.

## Global constraints (bind every task)

- Python 3.12+, line length 100, Ruff + strict mypy (`labeling` and `dashboard` are typed
  packages in `scripts/verify_project.py`). `scripts/verify_project.py` must print
  `All checks passed.` before every commit; run `ruff format .` first.
- Commit author `Vanc8262 <86838787+Vanc8262@users.noreply.github.com>`; descriptive
  subject plus a body that says why.
- Tests use synthetic postings only (invented companies, titles, text). No watchlist
  employer name anywhere in this repo.
- Config over code: every threshold, seed and size lives in `config/labels.yaml`, validated
  by `LabelsConfig` in `utils/config.py` with `extra="forbid"`.
- Never read, write, move or delete `data/private/`, `data/application_tracking/` or
  `config/*.local.yaml`. The label log is not under `data/private/`.
- The retired-word check in the gate must keep passing (no new uses outside docs).
- Dashboard: when `app.js` or `styles.css` change, bump `?v=market-v27` to `market-v28` in
  `dashboard/static/index.html` and in `tests/test_dashboard.py`.
- Reuse `labeling/` (store, queue, agreement, snapshots); do not copy its logic.

## Builder's calls (Claude, 2026-12-15)

1. **Population (the items a queue may draw):** active, non-duplicate, non-expired,
   non-removed, non-watchlist Silver postings that `processors.market.is_us_market` accepts,
   in every family (technical and not, `other` included), because a technical posting
   filed as `sales` or `other` is a family error the trend panel would miss. On jmip-data
   2026-12-14 that is 1,417 postings in 80 `family × source` strata. Consequence: country
   accuracy measures how often a posting we call US really is US (precision); missed US
   postings are out of scope.
2. **Item key:** `(job_id,)`; group `(family, source)` where `source` is
   `posting.source.name`; a missing family reads as `titles.fallback_family`.
3. **Label log location:** `<labels_dir>/postings.jsonl` with snapshots in
   `<labels_dir>/snapshots/`. `labels_dir` defaults to `data/labels` (git-ignored) and, like
   bronze/silver/gold/checkpoints, is rebased to `<JMIP_PIPELINE_DATA_DIR>/labels` when the
   variable is set, so on the laptop labels live in the private jmip-data clone, which CI
   never writes to. The owner commits them there. Labels hold public posting titles and the
   owner's notes, never personal data.
4. **Seed and size:** `queue.seed: 20261215`, `queue.target_per_group: 10` (raised from 5
   in the final review: with every label correct, 5 per stratum leaves the
   population-weighted lower bound near 0.87, below the 0.90 publish rule; 10 reaches about
   0.92). The queue serves the least-complete stratum first, so an estimate appears once
   strata have labels, but its interval stays wide and prior-dominated until most strata
   have several labels. The publish rule is reachable around the full target, about 500
   labels on 2026-12-14 data: below 80 strata × 10 because a stratum smaller than the target
   is capped at its population.
5. **Model version per label:** `titles_version` (titles.yaml `version`),
   `locations_version`, and `skills_sha` (first 12 hex of the SHA-256 of the skills
   config's canonical JSON dump; skills.yaml has no version field).
6. **Only queue labels.** The dashboard has no drawer any more, so every label comes from
   the queue and must be for a current head (`is_queue_head`). The scorecard still keeps
   sampled and unsampled counts apart in case a non-queue source is added later.
7. **Replay** reclassifies the label's stored title with the current normalizer
   (family and seniority only; skills and country need text the label does not keep) and
   reports agreement under the label-time model and the current model, with fixed and
   regressed job ids (in-sample, said so in the payload).

## Label questions and record

`PostingLabel(LabelRecord)` (in `labeling/postings.py`), item fields written between the
header and `labeled_at`:

- Item snapshot (filled by the server from the queue item, never from the browser):
  `job_id`, `content_hash`, `posting_source` (the board; the header's `source` is where the
  label was made), `company`, `title`, `predicted_family`,
  `predicted_seniority` (nullable), `predicted_country` (nullable), `predicted_skills`
  (list), `titles_version`, `locations_version`, `skills_sha`.
- Answers:
  - `family_correct: bool`; `correct_family: str | None` (required and a known family when
    `family_correct` is false; must be null when true).
  - `seniority: Literal["correct", "wrong", "unclear"]`; `correct_seniority: str | None`
    (a `seniority_keywords` level or the literal `"none"`, required when `wrong`).
  - `wrong_skills: list[str]` (each must be in `predicted_skills`; skills not really asked
    for); `missed_skills: list[str]` (free text, trimmed, deduplicated, at most 20, each at
    most 60 characters).
  - `country_correct: bool`; `correct_country: str | None` (required when false, at most 80
    characters).
- `key() -> (job_id,)`, `group() -> (predicted_family, posting_source)`.
- `withdraw` entries carry the same item fields with answers allowed to be defaults
  (`family_correct=True`, `seniority="unclear"`, `country_correct=True`), as the header's
  `action` makes them ignored.

## Tasks

### Task 1: Labels config and labels path

**Files:** create `config/labels.yaml`; modify `utils/config.py` (`LabelsQueueConfig`,
`LabelsConfig` with `version: str`, `queue`, `scorecard: LabelScorecardConfig`; load it on
`Config` as `config.labels`; `PathConfig.labels_dir: Path = Path("data/labels")`; add
`"labels_dir": "labels"` to `PIPELINE_DATA_FOLDERS`), `config/settings.yaml`
(`labels_dir: data/labels`), `.gitignore` (`data/labels/*`), tests in
`tests/test_foundation.py` (or wherever config tests live).

`config/labels.yaml` (commented like other configs):

```yaml
version: "1.0.0"
queue:
  seed: 20261215
  target_per_group: 10
scorecard:
  credible_level: 0.9
  prior: [0.5, 0.5]
  minimum_labels: 5
  draws: 20000
  seed: 20261215
  replay_changes_limit: 50
```

`replay_changes_limit` is new: add it to a subclass or to `LabelScorecardConfig` with a
default of 50 (`ge=1`), keeping `labeling.agreement` working.

Tests: `test_labels_config_loads_and_rejects_unknown_keys`,
`test_labels_dir_rebases_to_pipeline_data_dir` (with `JMIP_PIPELINE_DATA_DIR` set, the
labels dir is `<dir>/labels`), `test_labels_config_rejects_bad_queue_size` (0 rejected).

### Task 2: Posting items and label records

**Files:** create `labeling/postings.py`, `tests/test_posting_labels.py`; modify
`labeling/__init__.py` exports only if useful.

Interfaces:
- `ModelVersions` (frozen dataclass: `titles_version`, `locations_version`, `skills_sha`) and
  `model_versions(config: Config) -> ModelVersions`.
- `PostingItem` (frozen dataclass implementing `LabelItem`): the item snapshot fields above
  plus `url`, `location` (display text), `description_excerpt` (first 1,500 characters of
  the description, whitespace collapsed), `requirement_preview` not needed.
  `PostingItem.from_posting(posting: JobPosting, versions: ModelVersions, fallback_family:
  str) -> PostingItem`. Skills = explicit then inferred, unique, in order (match how
  `analytics/feed.py` builds `skills`; reuse its helper if one exists).
- `is_label_population(posting: JobPosting) -> bool` (builder's call 1).
- `posting_items(postings: Iterable[JobPosting], config: Config) -> list[PostingItem]`.
- `PostingLabel(LabelRecord)` with the validation rules above, and
  `PostingLabel.from_item(item, answers, *, sampled, sample_seed, note, labeled_at)`.
- `posting_label_store(config: Config) -> LabelStore[PostingLabel]` at
  `<labels_dir>/postings.jsonl`, name `"posting label"`.

Tests: `test_population_keeps_only_active_us_market_non_watchlist_postings` (one each of
inactive, duplicate, removed, watchlist, non-US, default-country US, and a kept one),
`test_item_group_is_family_by_source`, `test_missing_family_uses_fallback`,
`test_item_skills_are_explicit_then_inferred_unique`,
`test_wrong_family_needs_a_known_correct_family`,
`test_correct_family_must_not_name_a_correction`,
`test_wrong_seniority_needs_a_level_or_none`,
`test_wrong_skills_must_be_predicted_skills`, `test_missed_skills_are_cleaned_and_capped`,
`test_wrong_country_needs_a_country`, `test_label_round_trips_through_the_store`,
`test_model_versions_change_when_skills_config_changes`. Validation that needs the
taxonomy (known families, seniority levels) happens in a `validate_answers(label, config)`
function, since the record itself has no config.

### Task 3: Posting scorecard and replay

**Files:** create `labeling/posting_scorecard.py`; tests in `tests/test_posting_labels.py`.

Interface: `posting_scorecard(labels: Sequence[PostingLabel], items: Sequence[PostingItem],
config: Config) -> dict[str, object]`, using `labeling.agreement.rate` and
`weighted_rate`, active labels only (newest entry per key, withdrawals dropped).

Payload:
- `sampled`, `unsampled` counts; everything below uses sampled labels only.
- `family`: `overall` = `weighted_rate` over `family × source` strata (population = current
  pool size of the stratum, a stratum gone from the pool keeps population 0 and is
  reported but not weighted); `by_family` = per predicted family, `weighted_rate` over its
  sources, plus the confusion counts `{predicted: {correct: n}}`.
- `seniority`: `rate` over labels whose answer is not `unclear` (`unclear` counted apart),
  overall population-weighted the same way.
- `country`: population-weighted rate.
- `skills`: per predicted skill, precision = labels where the skill was predicted and not
  in `wrong_skills` over labels where it was predicted (`rate`, key `"present"`), sorted by
  times predicted; `missed`: missed-skill text counted case-insensitively, top 50.
- `model_versions`: label counts per `(titles_version, skills_sha)`; `current` versions.
- `replay`: for every sampled label, true family = predicted if correct else
  `correct_family`; current family/seniority from `JobPostingNormalizer` on the stored
  title; `family_agree_then`, `family_agree_now`, `fixed`, `regressed` (job id, title,
  then, now, truth; at most `replay_changes_limit`), `in_sample: true`.
- `publish_ready`: true only when the overall family `low` is at least 0.90 (testing doc
  section 5 target).

Tests: `test_family_accuracy_matches_hand_computation` (two strata, 4/5 and 2/2, populations
100 and 20, `minimum_labels` 5: counts, `groups_used`, coverage 1.0, and the weighted mean
within 0.01 of the hand value (100/120)·(4.5/6) + (20/120)·(2.5/3) = 0.7639, the
population-weighted Jeffreys posterior means),
`test_unsampled_labels_do_not_count`, `test_withdrawn_label_does_not_count`,
`test_unclear_seniority_is_counted_apart`, `test_skill_precision_per_skill`,
`test_missed_skills_are_tallied_case_insensitively`,
`test_replay_reports_fixed_and_regressed_families` (a config change between label and now,
done by passing a config with an edited titles taxonomy), `test_publish_ready_needs_lower_
bound_at_least_090`.

### Task 4: Label API in the dashboard server

**Files:** create `dashboard/posting_labels.py` (service); modify `dashboard/app.py`
(routes; writes only on these two routes, every other write still answers the JSON 404),
`tests/test_dashboard.py` or a new `tests/test_posting_labels_api.py`.

Service `PostingLabelService(config: Config)`:
- `items()`: loads and validates Silver from `config.settings.paths.silver_dir` (invalid
  files skipped and counted), builds `posting_items`; cached until the set of Silver file
  paths and mtimes changes.
- `payload()`: `{"queue": public_queue(build_queue(...)), "scorecard": ..., "log": {"path":
  relative display path, "lines": n}, "invalid_silver": n, "config_version": ...}`; the
  queue's `next` describes the head with every `PostingItem` field.
- `label(body: Mapping[str, object]) -> dict`: body `{"job_id", answers..., "note"}`;
  under the store lock rebuilds the queue, rejects (409) a job id that is not a current
  head, builds the record from the server's item (sampled=True, source `queue`, seed from
  config), runs `validate_answers` (400 with the message on failure), appends, returns the
  new payload.
- `withdraw(body)`: `{"job_id"}`; 404 when the item has no active label; appends a
  withdraw entry; returns the new payload.

Routes: `GET /api/posting-labels`, `POST /api/posting-labels`,
`POST /api/posting-labels/withdraw`. Writes go through `_reject_foreign_request(mutating=
True)`; bodies over 16 KB are rejected (413); invalid JSON is 400.

Tests: `test_get_posting_labels_serves_queue_and_scorecard`,
`test_label_for_queue_head_is_sampled_and_advances_the_queue`,
`test_label_for_non_head_is_rejected`, `test_label_fields_come_from_the_server_item`
(browser-sent `predicted_family` is ignored or rejected as an unknown key),
`test_invalid_answers_are_rejected_with_400`, `test_withdraw_reopens_the_item`,
`test_cross_origin_label_post_is_rejected`, `test_other_writes_still_404`,
`test_watchlist_posting_is_never_served` (end to end through the API).

### Task 5: Labels view under Pipeline operations

**Files:** modify `dashboard/static/index.html` (a "Labels" tab in `operationsTabs`, asset
version `market-v28`), `dashboard/static/app.js`, `dashboard/static/styles.css`,
`tests/test_dashboard.py` (asset version, the tab exists).

The view loads `/api/posting-labels` when opened and shows:
- Progress: labeled / target overall, and a compact strata table (family, source,
  labeled, target, population).
- The posting card for `next`: title (link to the posting URL, `rel="noopener noreferrer"`),
  company, location, source, description excerpt; then the four questions with the
  model's answer shown: family (Correct / pick the right family from the taxonomy list the
  payload provides), seniority (Correct / Wrong + level or none / Can't tell), skills (a
  checkbox per predicted skill: "not asked for"; a text box for missed skills, comma
  separated), country (Correct / Wrong + text), optional note, Save. Errors from the API
  show inline. After Save, the next head loads. An "Undo last" button withdraws the most
  recent label of this session.
- Scorecard: family overall (mean, 90% interval, coverage, publish-ready flag), per-family
  table, seniority and country rates, top skills precision, top missed skills, replay
  summary (then vs now, fixed/regressed counts, "in-sample" note), model versions.
- All text set with `textContent`/DOM nodes (no `innerHTML` with posting text).

The payload must carry `families` (taxonomy family names) and `seniority_levels` for the
pickers: add them in Task 4's payload if not already there (Task 5 may extend it, with a
test).

Verification: `node --check dashboard/static/app.js` (in the gate), plus a Playwright
screenshot of the view against a synthetic Silver folder, attached to the PR.

### Task 6: CLI, docs and real-data dry run

**Files:** create `scripts/posting_labels.py` (subcommands `scorecard` → JSON on stdout,
`snapshot` → creates a snapshot with `create_snapshot` and summary details (counts only,
no titles), `queue` → queue progress without the head's text); modify `README.md` (Labels
section: what it measures, where the log lives, commit it in jmip-data, snapshot command),
`docs/testing-and-verification.md` section 5 (Planned → In place, test names; the rules;
the builder's calls), `CLAUDE.md` code map (`labeling/` row and dashboard row), the parent
build plan's Task 15 row (status), and `tests/test_posting_labels.py`
(`test_cli_scorecard_on_synthetic_log`, `test_snapshot_details_hold_no_titles`).

Real-data dry run (reported in the PR, not committed): on jmip-data main, population size,
number of strata, total target, the first five strata by population, invalid Silver count,
and time to build the queue; no posting titles in the PR body.

## Done when

All six tasks pass their task review and the final whole-branch review; the gate passes;
the PR states how it was verified against design section 10 and testing doc section 5; the
first family accuracy estimate is reported in the thread as the owner labels: it appears
once strata have labels, stays wide until most strata have several, and can reach the
publish rule around the full target (about 500 labels on 2026-12-14 data).
