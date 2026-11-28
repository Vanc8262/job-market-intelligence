"""Agreement and accuracy rates as Beta-Binomial posteriors, overall and across strata."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from bayesian.beta import posterior
from utils.config import LabelScorecardConfig


@dataclass(frozen=True)
class GroupCount:
    """One stratum: how many judged labels agreed, out of how many, from how many items."""

    agree: int
    total: int
    population: int


def rate(
    agree: int, total: int, rules: LabelScorecardConfig, *, key: str = "agree"
) -> dict[str, object]:
    """Return counts and, once there are ``minimum_labels``, the posterior summary."""
    result: dict[str, object] = {key: agree, "total": total}
    if total >= rules.minimum_labels:
        result.update(posterior(agree, total, rules.prior).summary(rules.credible_level))
    return result


def weighted_rate(groups: Sequence[GroupCount], rules: LabelScorecardConfig) -> dict[str, object]:
    """Combine stratum posteriors into one rate, weighting each stratum by its population.

    Strata are sampled to equal size, not in proportion, so a plain pooled rate would be
    biased toward small strata. Strata without a judged label cannot be estimated;
    ``coverage`` is the share of the population the estimate stands for.
    """
    usable = [g for g in groups if g.total > 0 and g.population > 0]
    population = sum(g.population for g in groups)
    covered = sum(g.population for g in usable)
    result: dict[str, object] = {
        "groups_used": len(usable),
        "groups": len(groups),
        "coverage": round(covered / population, 4) if population else 0.0,
        "agree": sum(g.agree for g in usable),
        "total": sum(g.total for g in usable),
    }
    if not usable or int(str(result["total"])) < rules.minimum_labels:
        return result
    rng = np.random.default_rng(rules.seed)
    alpha0, beta0 = rules.prior
    draws = np.zeros(rules.draws)
    for group in usable:
        weight = group.population / covered
        draws += weight * rng.beta(
            alpha0 + group.agree, beta0 + group.total - group.agree, rules.draws
        )
    tail = (1.0 - rules.credible_level) / 2.0
    low, high = np.quantile(draws, [tail, 1.0 - tail])
    result.update(mean=round(float(draws.mean()), 4), low=round(float(low), 4))
    result["high"] = round(float(high), 4)
    return result


__all__ = ["GroupCount", "rate", "weighted_rate"]
