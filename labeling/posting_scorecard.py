"""Posting label scorecard: stratified accuracy, skill precision, versions and replay.

Everything is computed from the sampled labels only (a label counts as sampled when the
review queue drew it at random), so drawer labels never inflate an accuracy estimate.
Rates are population-weighted across ``family x source`` strata through
``labeling.agreement``. The replay re-reads each label's stored title with the current
taxonomy; it is in-sample (the same postings that were labeled) and says so.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Sequence

from labeling.agreement import GroupCount, rate, weighted_rate
from labeling.postings import PostingItem, PostingLabel, model_versions
from labeling.store import active
from processors.normalizer import JobPostingNormalizer
from utils.config import Config

TOP_MISSED = 50
NO_SENIORITY = "none"


def _true_family(label: PostingLabel) -> str:
    if label.family_correct:
        return label.predicted_family
    return label.correct_family or label.predicted_family


def _true_seniority(label: PostingLabel) -> str | None:
    """Return the owner's seniority truth, or None when the owner did not judge it."""
    if label.seniority == "correct":
        return label.predicted_seniority
    if label.seniority == "wrong":
        return None if label.correct_seniority == NO_SENIORITY else label.correct_seniority
    return None


def _strata(
    labels: Sequence[PostingLabel],
    population: Counter[tuple[str, ...]],
    agrees: Callable[[PostingLabel], bool],
    *,
    whole_pool: bool = False,
) -> list[GroupCount]:
    """Return one GroupCount per labeled stratum; a stratum gone from the pool has 0.

    With ``whole_pool`` the pool's unlabeled strata are added with no labels, so the
    estimate's ``coverage`` is the share of the whole pool and not of the labeled strata.
    """
    counts: dict[tuple[str, ...], list[int]] = {}
    for label in labels:
        entry = counts.setdefault(label.group(), [0, 0])
        entry[0] += int(agrees(label))
        entry[1] += 1
    if whole_pool:
        for group in population:
            counts.setdefault(group, [0, 0])
    return [
        GroupCount(agree=a, total=t, population=population.get(group, 0))
        for group, (a, t) in sorted(counts.items())
    ]


def _family_block(
    sampled: Sequence[PostingLabel],
    population: Counter[tuple[str, ...]],
    config: Config,
) -> tuple[dict[str, object], dict[str, object]]:
    """Return the family block and its overall rate (the publish rule reads the latter)."""
    rules = config.labels.scorecard
    overall = weighted_rate(
        _strata(sampled, population, lambda lb: lb.family_correct, whole_pool=True), rules
    )
    by_family: dict[str, object] = {}
    for family in sorted({label.predicted_family for label in sampled}):
        own = [label for label in sampled if label.predicted_family == family]
        confusion = Counter(_true_family(label) for label in own)
        # Coverage within the family: the share of that family's own strata.
        own_pool = Counter({g: n for g, n in population.items() if g[0] == family})
        by_family[family] = {
            "rate": weighted_rate(
                _strata(own, own_pool, lambda lb: lb.family_correct, whole_pool=True), rules
            ),
            "confusion": dict(sorted(confusion.items(), key=lambda kv: (-kv[1], kv[0]))),
        }
    return {"overall": overall, "by_family": by_family}, overall


def _seniority_block(
    sampled: Sequence[PostingLabel],
    population: Counter[tuple[str, ...]],
    config: Config,
) -> dict[str, object]:
    rules = config.labels.scorecard
    judged = [label for label in sampled if label.seniority != "unclear"]
    result = weighted_rate(
        _strata(judged, population, lambda lb: lb.seniority == "correct", whole_pool=True), rules
    )
    result["unclear"] = len(sampled) - len(judged)
    result["pooled"] = rate(sum(lb.seniority == "correct" for lb in judged), len(judged), rules)
    return result


def _skills_block(sampled: Sequence[PostingLabel], config: Config) -> list[dict[str, object]]:
    rules = config.labels.scorecard
    predicted: Counter[str] = Counter()
    wrong: Counter[str] = Counter()
    for label in sampled:
        for skill in label.predicted_skills:
            predicted[skill] += 1
            wrong[skill] += int(skill in label.wrong_skills)
    ordered = sorted(predicted, key=lambda skill: (-predicted[skill], skill))
    return [
        {
            "skill": skill,
            **rate(predicted[skill] - wrong[skill], predicted[skill], rules, key="present"),
        }
        for skill in ordered
    ]


def _missed_block(sampled: Sequence[PostingLabel]) -> list[dict[str, object]]:
    counts: Counter[str] = Counter()
    shown: dict[str, str] = {}
    for label in sampled:
        for skill in label.missed_skills:
            key = skill.casefold()
            counts[key] += 1
            shown.setdefault(key, skill)
    ordered = sorted(counts, key=lambda key: (-counts[key], key))[:TOP_MISSED]
    return [{"skill": shown[key], "count": counts[key]} for key in ordered]


def _versions_block(sampled: Sequence[PostingLabel], config: Config) -> dict[str, object]:
    counts = Counter(
        (label.titles_version, label.locations_version, label.skills_sha) for label in sampled
    )
    current = model_versions(config)
    return {
        "labels": [
            {
                "titles_version": titles,
                "locations_version": locations,
                "skills_sha": sha,
                "labels": count,
            }
            for (titles, locations, sha), count in sorted(counts.items())
        ],
        "current": {
            "titles_version": current.titles_version,
            "locations_version": current.locations_version,
            "skills_sha": current.skills_sha,
        },
    }


def _replay_block(sampled: Sequence[PostingLabel], config: Config) -> dict[str, object]:
    normalizer = JobPostingNormalizer(config)
    limit = config.labels.scorecard.replay_changes_limit
    agree_then = agree_now = fixed_count = regressed_count = 0
    seniority_then = seniority_now = seniority_judged = 0
    fixed: list[dict[str, str]] = []
    regressed: list[dict[str, str]] = []
    for label in sampled:
        truth = _true_family(label)
        position = normalizer.classify_title(label.title)
        now = position.family or config.titles.fallback_family or ""
        then_ok = label.predicted_family == truth
        now_ok = now == truth
        agree_then += int(then_ok)
        agree_now += int(now_ok)
        row = {
            "job_id": label.job_id,
            "title": label.title,
            "then": label.predicted_family,
            "now": now,
            "truth": truth,
        }
        if now_ok and not then_ok:
            fixed_count += 1
            fixed.append(row)
        elif then_ok and not now_ok:
            regressed_count += 1
            regressed.append(row)
        if label.seniority != "unclear":
            seniority_judged += 1
            true_level = _true_seniority(label)
            seniority_then += int(label.predicted_seniority == true_level)
            seniority_now += int(position.seniority == true_level)
    return {
        "in_sample": True,
        "labels": len(sampled),
        "family_agree_then": agree_then,
        "family_agree_now": agree_now,
        "fixed_count": fixed_count,
        "regressed_count": regressed_count,
        "fixed": fixed[:limit],
        "regressed": regressed[:limit],
        "seniority_judged": seniority_judged,
        "seniority_agree_then": seniority_then,
        "seniority_agree_now": seniority_now,
    }


def posting_scorecard(
    labels: Sequence[PostingLabel], items: Sequence[PostingItem], config: Config
) -> dict[str, object]:
    """Return the posting label scorecard for the current pool (``items``) and taxonomy."""
    current = list(active(labels).values())
    sampled = [label for label in current if label.sampled]
    population: Counter[tuple[str, ...]] = Counter(item.group() for item in items)
    rules = config.labels.scorecard
    family, overall = _family_block(sampled, population, config)
    low = overall.get("low")
    coverage = overall.get("coverage")
    rule = config.labels.publish
    ready = (
        isinstance(low, float)
        and isinstance(coverage, float)
        and low >= rule.minimum_family_low
        and coverage >= rule.minimum_coverage
    )
    return {
        "sampled": len(sampled),
        "unsampled": len(current) - len(sampled),
        "family": family,
        "seniority": _seniority_block(sampled, population, config),
        "country": weighted_rate(
            _strata(sampled, population, lambda lb: lb.country_correct, whole_pool=True), rules
        ),
        "skills": _skills_block(sampled, config),
        "missed": _missed_block(sampled),
        "model_versions": _versions_block(sampled, config),
        "replay": _replay_block(sampled, config),
        "publish_ready": ready,
        "publish_rule": {
            "minimum_family_low": rule.minimum_family_low,
            "minimum_coverage": rule.minimum_coverage,
            "family_low": low,
            "coverage": coverage,
        },
    }


__all__ = ["posting_scorecard"]
