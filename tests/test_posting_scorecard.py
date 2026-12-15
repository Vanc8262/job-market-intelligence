"""Posting scorecard: stratified accuracy, skill precision, versions and replay."""

from __future__ import annotations

import copy
from datetime import UTC, datetime

import pytest

from labeling.posting_scorecard import posting_scorecard
from labeling.postings import PostingAnswers, PostingItem, PostingLabel, model_versions
from labeling.store import LabelAction
from utils.config import Config

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)


@pytest.fixture
def config() -> Config:
    return Config()


def make_item(
    job_id: str,
    config: Config,
    *,
    family: str = "data_engineering",
    source: str = "greenhouse",
    title: str = "Data Engineer",
    seniority: str | None = None,
    locations_version: str | None = None,
) -> PostingItem:
    versions = model_versions(config)
    return PostingItem(
        job_id=job_id,
        content_hash=None,
        source=source,
        company="Example Co",
        title=title,
        predicted_family=family,
        predicted_seniority=seniority,
        predicted_country="United States",
        predicted_skills=("SQL", "Python"),
        titles_version=versions.titles_version,
        locations_version=locations_version or versions.locations_version,
        skills_sha=versions.skills_sha,
        url=None,
        location="Remote",
        description_excerpt="",
    )


def make_label(item: PostingItem, **answers: object) -> PostingLabel:
    base: dict[str, object] = {
        "family_correct": True,
        "seniority": "correct",
        "country_correct": True,
        "wrong_skills": [],
        "missed_skills": [],
    }
    return PostingLabel.from_item(
        item,
        PostingAnswers.model_validate(base | answers),
        sampled=True,
        sample_seed=7,
        note=None,
        labeled_at=NOW,
    )


def pool(config: Config, spec: dict[tuple[str, str], int]) -> list[PostingItem]:
    return [
        make_item(f"{family}-{source}-{n}", config, family=family, source=source)
        for (family, source), count in spec.items()
        for n in range(count)
    ]


def labels_for(
    config: Config, family: str, source: str, outcomes: list[bool], **extra: object
) -> list[PostingLabel]:
    result = []
    for n, ok in enumerate(outcomes):
        item = make_item(f"L-{family}-{source}-{n}", config, family=family, source=source)
        if ok:
            result.append(make_label(item, **extra))
        else:
            result.append(
                make_label(item, family_correct=False, correct_family="data_analytics", **extra)
            )
    return result


def test_family_accuracy_matches_hand_computation(config: Config) -> None:
    items = pool(config, {("data_engineering", "greenhouse"): 100, ("data_science", "lever"): 20})
    labels = labels_for(config, "data_engineering", "greenhouse", [True] * 4 + [False])
    labels += labels_for(config, "data_science", "lever", [True, True])
    card = posting_scorecard(labels, items, config)
    overall = card["family"]["overall"]  # type: ignore[index]
    assert overall["agree"] == 6
    assert overall["total"] == 7
    assert overall["groups_used"] == 2
    assert overall["coverage"] == 1.0
    assert overall["mean"] == pytest.approx(
        (100 / 120) * (4.5 / 6) + (20 / 120) * (2.5 / 3), abs=0.01
    )
    by_family = card["family"]["by_family"]  # type: ignore[index]
    assert by_family["data_engineering"]["rate"]["total"] == 5
    assert by_family["data_engineering"]["confusion"] == {
        "data_engineering": 4,
        "data_analytics": 1,
    }


def test_unsampled_labels_do_not_count(config: Config) -> None:
    items = pool(config, {("data_engineering", "greenhouse"): 10})
    labels = labels_for(config, "data_engineering", "greenhouse", [True] * 5)
    extra = make_label(make_item("drawer-1", config))
    labels.append(extra.model_copy(update={"sampled": False}))
    card = posting_scorecard(labels, items, config)
    assert card["sampled"] == 5
    assert card["unsampled"] == 1
    assert card["family"]["overall"]["total"] == 5  # type: ignore[index]


def test_withdrawn_label_does_not_count(config: Config) -> None:
    items = pool(config, {("data_engineering", "greenhouse"): 10})
    labels = labels_for(config, "data_engineering", "greenhouse", [True] * 5)
    labels.append(labels[0].model_copy(update={"action": LabelAction.WITHDRAW}))
    card = posting_scorecard(labels, items, config)
    assert card["sampled"] == 4
    assert card["family"]["overall"]["total"] == 4  # type: ignore[index]


def test_stratum_gone_from_pool_is_reported_not_weighted(config: Config) -> None:
    items = pool(config, {("data_engineering", "greenhouse"): 10})
    labels = labels_for(config, "data_engineering", "greenhouse", [True] * 5)
    labels += labels_for(config, "data_science", "lever", [False] * 3)
    overall = posting_scorecard(labels, items, config)["family"]["overall"]  # type: ignore[index]
    assert overall["groups"] == 2
    assert overall["groups_used"] == 1
    assert overall["total"] == 5


def test_unclear_seniority_is_counted_apart(config: Config) -> None:
    items = pool(config, {("data_engineering", "greenhouse"): 10})
    labels = labels_for(config, "data_engineering", "greenhouse", [True] * 5)
    labels += [make_label(make_item(f"u-{n}", config), seniority="unclear") for n in range(3)]
    labels.append(
        make_label(make_item("w-1", config), seniority="wrong", correct_seniority="senior")
    )
    seniority = posting_scorecard(labels, items, config)["seniority"]
    assert seniority["unclear"] == 3  # type: ignore[index]
    assert seniority["total"] == 6  # type: ignore[index]
    assert seniority["agree"] == 5  # type: ignore[index]


def test_country_is_population_weighted(config: Config) -> None:
    items = pool(config, {("data_engineering", "greenhouse"): 10})
    labels = labels_for(config, "data_engineering", "greenhouse", [True] * 4)
    labels.append(
        make_label(make_item("c-1", config), country_correct=False, correct_country="Canada")
    )
    country = posting_scorecard(labels, items, config)["country"]
    assert country["agree"] == 4  # type: ignore[index]
    assert country["total"] == 5  # type: ignore[index]
    assert "mean" in country  # type: ignore[operator]


def test_skill_precision_per_skill(config: Config) -> None:
    items = pool(config, {("data_engineering", "greenhouse"): 10})
    labels = labels_for(config, "data_engineering", "greenhouse", [True] * 4)
    labels.append(make_label(make_item("s-1", config), wrong_skills=["Python"]))
    skills = {row["skill"]: row for row in posting_scorecard(labels, items, config)["skills"]}  # type: ignore[attr-defined,index]
    assert skills["SQL"]["present"] == 5
    assert skills["SQL"]["total"] == 5
    assert skills["Python"]["present"] == 4
    assert skills["Python"]["total"] == 5


def test_missed_skills_are_tallied_case_insensitively(config: Config) -> None:
    items = pool(config, {("data_engineering", "greenhouse"): 10})
    labels = [
        make_label(make_item("m-1", config), missed_skills=["Rust"]),
        make_label(make_item("m-2", config), missed_skills=["rust", "Go"]),
        make_label(make_item("m-3", config), missed_skills=["RUST"]),
    ]
    missed = posting_scorecard(labels, items, config)["missed"]
    assert missed[0] == {"skill": "Rust", "count": 3}  # type: ignore[index]
    assert missed[1]["count"] == 1  # type: ignore[index]


def test_model_versions_count_labels(config: Config) -> None:
    items = pool(config, {("data_engineering", "greenhouse"): 10})
    labels = labels_for(config, "data_engineering", "greenhouse", [True] * 3)
    versions = posting_scorecard(labels, items, config)["model_versions"]
    assert versions["labels"][0]["labels"] == 3  # type: ignore[index]
    assert versions["current"]["titles_version"] == config.titles.version  # type: ignore[index]


def test_model_versions_separate_older_location_rules(config: Config) -> None:
    items = pool(config, {("data_engineering", "greenhouse"): 10})
    labels = labels_for(config, "data_engineering", "greenhouse", [True] * 3)
    old = make_item("old-loc", config, locations_version="0.0.1")
    labels.append(make_label(old))
    rows = posting_scorecard(labels, items, config)["model_versions"]["labels"]  # type: ignore[index]
    by_locations = {row["locations_version"]: row["labels"] for row in rows}
    assert by_locations == {config.locations.version: 3, "0.0.1": 1}


def edited_config(config: Config) -> Config:
    """Return a config whose Data Scientist title now belongs to machine_learning."""
    titles = config.titles
    changed = [
        item.model_copy(update={"family": "machine_learning"})
        if item.id == "data-scientist"
        else item
        for item in titles.canonical_titles
    ]
    # Config is a singleton, so copy its state into a separate instance.
    clone = object.__new__(Config)
    clone.__dict__.update(copy.copy(config.__dict__))
    clone._titles = titles.model_copy(update={"canonical_titles": changed})  # noqa: SLF001
    return clone


def test_replay_reports_fixed_and_regressed_families(config: Config) -> None:
    # Labeled when "Data Analyst" was misread as "other"; "Data Scientist" was right.
    fixed_item = make_item("r-fixed", config, family="other", title="Data Analyst")
    regress_item = make_item("r-regress", config, family="data_science", title="Data Scientist")
    labels = [
        make_label(fixed_item, family_correct=False, correct_family="data_analytics"),
        make_label(regress_item),
    ]
    items = [fixed_item, regress_item]
    replay = posting_scorecard(labels, items, edited_config(config))["replay"]
    assert replay["in_sample"] is True  # type: ignore[index]
    assert replay["family_agree_then"] == 1  # type: ignore[index]
    assert replay["family_agree_now"] == 1  # type: ignore[index]
    assert [row["job_id"] for row in replay["fixed"]] == ["r-fixed"]  # type: ignore[index]
    regressed = replay["regressed"][0]  # type: ignore[index]
    assert regressed == {
        "job_id": "r-regress",
        "title": "Data Scientist",
        "then": "data_science",
        "now": "machine_learning",
        "truth": "data_science",
    }
    # The unedited config leaves the regression out.
    plain = posting_scorecard(labels, items, config)["replay"]
    assert plain["regressed"] == []  # type: ignore[index]


def test_publish_ready_needs_lower_bound_at_least_090(config: Config) -> None:
    items = pool(config, {("data_engineering", "greenhouse"): 100})
    strong = labels_for(config, "data_engineering", "greenhouse", [True] * 60)
    assert posting_scorecard(strong, items, config)["publish_ready"] is True
    weak = labels_for(config, "data_engineering", "greenhouse", [True] * 8 + [False] * 2)
    assert posting_scorecard(weak, items, config)["publish_ready"] is False
    assert posting_scorecard([], items, config)["publish_ready"] is False


def test_publish_not_ready_when_one_strong_stratum_covers_little_of_the_pool(
    config: Config,
) -> None:
    items = pool(config, {("data_engineering", "greenhouse"): 5, ("data_science", "lever"): 95})
    labels = labels_for(config, "data_engineering", "greenhouse", [True] * 60)
    card = posting_scorecard(labels, items, config)
    overall = card["family"]["overall"]  # type: ignore[index]
    assert overall["low"] >= config.labels.publish.minimum_family_low
    assert overall["coverage"] == 0.05
    assert card["publish_ready"] is False
    rule = card["publish_rule"]
    assert rule["minimum_family_low"] == 0.90  # type: ignore[index]
    assert rule["minimum_coverage"] == 0.95  # type: ignore[index]
    # Labeling the big stratum as well makes it ready.
    labels += labels_for(config, "data_science", "lever", [True] * 60)
    assert posting_scorecard(labels, items, config)["publish_ready"] is True


def test_seniority_none_answer_has_no_truth_level(config: Config) -> None:
    # The owner says the posting states no level: no seniority is the truth, so neither the
    # old prediction nor the current title rule agrees with it.
    item = make_item("n-1", config, title="Data Engineer", seniority="senior")
    label = make_label(item, seniority="wrong", correct_seniority="none")
    replay = posting_scorecard([label], [item], config)["replay"]
    assert replay["seniority_judged"] == 1  # type: ignore[index]
    assert replay["seniority_agree_then"] == 0  # type: ignore[index]
    assert replay["seniority_agree_now"] == 0  # type: ignore[index]


def test_replay_seniority_counts_then_and_now(config: Config) -> None:
    fixed = make_item("s-fixed", config, title="Senior Data Engineer", seniority="mid")
    steady = make_item("s-steady", config, title="Data Engineer", seniority="mid")
    skipped = make_item("s-unclear", config, title="Data Engineer", seniority="mid")
    labels = [
        make_label(fixed, seniority="wrong", correct_seniority="senior"),
        make_label(steady),
        make_label(skipped, seniority="unclear"),
    ]
    replay = posting_scorecard(labels, [fixed, steady, skipped], config)["replay"]
    assert replay["seniority_judged"] == 2  # type: ignore[index]
    assert replay["seniority_agree_then"] == 1  # type: ignore[index]
    assert replay["seniority_agree_now"] == 2  # type: ignore[index]


# Ten strata shaped like the 2026-12-14 pool: a few large ones and a tail smaller than the
# per-stratum target, which the queue labels completely.
REALISTIC_POPULATIONS = (184, 125, 122, 105, 89, 40, 20, 10, 5, 3)


def realistic_card(config: Config, per_stratum: int) -> dict[str, object]:
    spec = {(f"family_{n}", "greenhouse"): size for n, size in enumerate(REALISTIC_POPULATIONS)}
    items = pool(config, spec)
    labels: list[PostingLabel] = []
    for (family, source), size in spec.items():
        labels += labels_for(config, family, source, [True] * min(per_stratum, size))
    return posting_scorecard(labels, items, config)


def test_publish_gate_is_reachable_at_the_configured_target(config: Config) -> None:
    target = config.labels.queue.target_per_group
    assert target == 10
    card = realistic_card(config, target)
    overall = card["family"]["overall"]  # type: ignore[index]
    assert overall["coverage"] == 1.0
    assert overall["total"] == sum(min(target, size) for size in REALISTIC_POPULATIONS)
    assert overall["low"] >= config.labels.publish.minimum_family_low
    assert card["publish_ready"] is True


def test_publish_gate_is_out_of_reach_with_one_label_per_stratum(config: Config) -> None:
    card = realistic_card(config, 1)
    overall = card["family"]["overall"]  # type: ignore[index]
    assert overall["coverage"] == 1.0
    assert overall["low"] < config.labels.publish.minimum_family_low
    assert card["publish_ready"] is False


def test_coverage_is_the_share_of_the_real_pool(config: Config) -> None:
    items = pool(
        config,
        {
            ("data_engineering", "greenhouse"): 10,
            ("data_engineering", "lever"): 30,
            ("data_science", "greenhouse"): 60,
        },
    )
    labels = labels_for(config, "data_engineering", "greenhouse", [True] * 5)
    card = posting_scorecard(labels, items, config)
    assert card["family"]["overall"]["coverage"] == 0.1  # type: ignore[index]
    assert card["seniority"]["coverage"] == 0.1  # type: ignore[index]
    assert card["seniority"]["groups"] == 3  # type: ignore[index]
    assert card["country"]["coverage"] == 0.1  # type: ignore[index]
    assert card["country"]["groups"] == 3  # type: ignore[index]
    # A family's coverage is the share of that family's own strata.
    rate = card["family"]["by_family"]["data_engineering"]["rate"]  # type: ignore[index]
    assert rate["coverage"] == 0.25
    assert rate["groups"] == 2
    assert rate["groups_used"] == 1
