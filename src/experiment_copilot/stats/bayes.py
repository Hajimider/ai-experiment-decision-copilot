"""Conjugate Normal-Normal Bayesian posterior (auxiliary evidence only)."""

from __future__ import annotations

import math
from dataclasses import dataclass

from scipy.stats import norm


@dataclass(frozen=True)
class BayesResult:
    """Normal-Normal conjugate posterior summary."""

    post_mean: float | None
    post_sd: float | None
    probability: float | None
    ci_low: float | None
    ci_high: float | None


def normal_normal_posterior(
    effect: float | None,
    variance: float | None,
    *,
    direction: int = 1,
    delta_min: float = 0.0,
    prior_mean: float = 0.0,
    prior_sd: float = 0.05,
    credible_level: float = 0.95,
) -> BayesResult:
    """Compute conjugate Normal-Normal posterior given d|theta ~ N(theta, V) and theta ~ N(mu_0, sigma_0^2).

    Returns P(s * theta > delta_min) and equal-tailed credible interval.
    """
    if direction not in (-1, 1):
        raise ValueError("direction must be -1 or +1.")
    if prior_sd <= 0.0 or not math.isfinite(prior_sd):
        raise ValueError("prior_sd must be finite and strictly positive.")
    if not (0.0 < credible_level < 1.0):
        raise ValueError("credible_level must be in (0, 1).")

    if (
        effect is None
        or variance is None
        or not math.isfinite(effect)
        or not math.isfinite(variance)
        or variance <= 0.0
    ):
        return BayesResult(
            post_mean=None,
            post_sd=None,
            probability=None,
            ci_low=None,
            ci_high=None,
        )

    prior_var = prior_sd * prior_sd
    post_var = 1.0 / (1.0 / variance + 1.0 / prior_var)
    post_mean = post_var * (effect / variance + prior_mean / prior_var)
    post_sd = math.sqrt(post_var)

    if direction == 1:
        prob = float(norm.sf((delta_min - post_mean) / post_sd))
    else:
        prob = float(norm.cdf((-delta_min - post_mean) / post_sd))

    z_crit = float(norm.ppf(0.5 + credible_level / 2.0))
    return BayesResult(
        post_mean=post_mean,
        post_sd=post_sd,
        probability=prob,
        ci_low=post_mean - z_crit * post_sd,
        ci_high=post_mean + z_crit * post_sd,
    )
