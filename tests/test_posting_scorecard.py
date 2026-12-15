"""Posting scorecard: stratified accuracy, skill precision, versions and replay."""

from __future__ import annotations

import copy
from datetime import UTC, datetime

import pytest

from labeling.agreement import GroupCount, weighted_rate
from labeling.posting_scorecard import posting_scorecard
from labeling.postings import PostingItem, PostingLabel, model_versions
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
) -> PostingItem:
    versions = model_versions(config)
    return PostingItem(
        job_id=job_id,
        content_hash=None,
        source=source,
        company="Example Co",
        title=title,
        predicted_family=family,
        predicted_seniority=None,
        predicted_country="United States",
        predicted_skills=("SQL", "Python"),
        titles_version=versions.titles_version,
        locations_version=versions.locations_version,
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
    data = {
        "sampled": True,
        "sample_seed": 7,
        "note": None,
        "labeled_at": NOW,
    }
    from labeling.postings import PostingAnswers

    return PostingLabel.from_item(item, PostingAnswers.model_validate(base | answers), **data)  # type: ignore[arg-type]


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


def test_hand_value_uses_shared_weighted_rate(config: Config) -> None:
    rules = config.labels.scorecard
    result = weighted_rate([GroupCount(4, 5, 100), GroupCount(2, 2, 20)], rules)
    assert result["total"] == 7
