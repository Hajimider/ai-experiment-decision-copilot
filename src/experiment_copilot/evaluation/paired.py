"""Paired statistical inference for AI evaluation: exact two-sided McNemar + stratified Bootstrap CI."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from scipy.stats import binomtest


@dataclass(frozen=True)
class PairedMetricSummary:
    """Standardized metric output matching architecture_spec.md Section 6 metrics.json schema."""

    n: int
    rate_a: float | None
    rate_b: float | None
    delta_pp: float | None
    ci_a: tuple[float, float] | None
    ci_b: tuple[float, float] | None
    ci_delta_pp: tuple[float, float] | None
    only_a: int | None
    only_b: int | None
    mcnemar_p: float | None
    status: str
    is_primary: bool = False

    def to_dict(self) -> dict[str, object]:
        return {
            "n": self.n,
            "rate_a": self.rate_a,
            "rate_b": self.rate_b,
            "delta_pp": self.delta_pp,
            "ci_a": list(self.ci_a) if self.ci_a is not None else None,
            "ci_b": list(self.ci_b) if self.ci_b is not None else None,
            "ci_delta_pp": list(self.ci_delta_pp) if self.ci_delta_pp is not None else None,
            "only_a": self.only_a,
            "only_b": self.only_b,
            "mcnemar_p": self.mcnemar_p,
            "status": self.status,
            "role": "primary" if self.is_primary else "exploratory",
        }


def exact_mcnemar_p(only_a: int, only_b: int) -> float:
    """Exact two-sided McNemar test via binomial distribution on discordant pairs.

    p = min(1, 2 * P[Bin(b + c, 0.5) <= min(b, c)]), returning 1.0 when b + c == 0.
    """
    if only_a < 0 or only_b < 0:
        raise ValueError("Discordant counts must be non-negative.")
    total_disc = only_a + only_b
    if total_disc == 0:
        return 1.0
    res = binomtest(min(only_a, only_b), total_disc, p=0.5, alternative="two-sided")
    return float(min(1.0, res.pvalue))


def stratified_bootstrap_ci(
    categories: Sequence[str],
    scores_a: Sequence[int | None] | None,
    scores_b: Sequence[int | None],
    *,
    seed: int = 2026,
    n_resamples: int = 10_000,
) -> tuple[tuple[float, float] | None, tuple[float, float] | None, tuple[float, float] | None]:
    """Stratified bootstrap 95% CI (2.5% and 97.5% quantiles) synchronized across A and B.

    Resamples with replacement within each non-empty category stratum using equal stratum counts.
    Returns (ci_a, ci_b, ci_delta_pp) where delta_pp = (rate_b - rate_a) * 100.
    """
    if len(categories) != len(scores_b):
        raise ValueError("categories and scores_b must have equal length.")
    if scores_a is not None and len(scores_a) != len(scores_b):
        raise ValueError("scores_a and scores_b must have equal length.")

    # Filter to applicable indices (where B is applicable; if A provided, require both applicable)
    if scores_a is not None:
        applicable = [
            i
            for i in range(len(scores_b))
            if scores_a[i] is not None and scores_b[i] is not None
        ]
    else:
        applicable = [i for i in range(len(scores_b)) if scores_b[i] is not None]

    if not applicable:
        return None, None, None

    strata: dict[str, list[int]] = {}
    for idx in applicable:
        strata.setdefault(categories[idx], []).append(idx)

    arr_b = np.array(
        [int(scores_b[i]) if scores_b[i] is not None else 0 for i in range(len(scores_b))],
        dtype=np.float64,
    )
    arr_a = (
        np.array([int(scores_a[i]) if scores_a[i] is not None else 0 for i in range(len(scores_b))], dtype=np.float64)
        if scores_a is not None
        else None
    )

    rng = np.random.default_rng(seed)
    n_total = float(len(applicable))

    sum_b = np.zeros(n_resamples, dtype=np.float64)
    sum_a = np.zeros(n_resamples, dtype=np.float64) if arr_a is not None else None

    for stratum_name in sorted(strata.keys()):
        idxs = np.array(strata[stratum_name], dtype=np.int64)
        k = len(idxs)
        sampled_pos = rng.integers(0, k, size=(n_resamples, k))
        sampled_idx = idxs[sampled_pos]
        sum_b += arr_b[sampled_idx].sum(axis=1)
        if arr_a is not None and sum_a is not None:
            sum_a += arr_a[sampled_idx].sum(axis=1)

    rates_b = sum_b / n_total
    ci_b = (float(np.quantile(rates_b, 0.025)), float(np.quantile(rates_b, 0.975)))

    if sum_a is None:
        return None, ci_b, None

    rates_a = sum_a / n_total
    deltas_pp = (rates_b - rates_a) * 100.0
    ci_a = (float(np.quantile(rates_a, 0.025)), float(np.quantile(rates_a, 0.975)))
    ci_delta = (float(np.quantile(deltas_pp, 0.025)), float(np.quantile(deltas_pp, 0.975)))
    return ci_a, ci_b, ci_delta


def evaluate_paired_metric(
    *,
    categories: Sequence[str],
    scores_a: Sequence[int | None] | None,
    scores_b: Sequence[int | None],
    seed: int = 2026,
    n_resamples: int = 10_000,
    is_primary: bool = False,
) -> PairedMetricSummary:
    """Compute paired rates, exact McNemar p-value, and stratified Bootstrap 95% CIs."""
    if scores_a is None:
        applicable_b = [int(s) for s in scores_b if s is not None]
        n = len(applicable_b)
        if n == 0:
            return PairedMetricSummary(
                n=0,
                rate_a=None,
                rate_b=None,
                delta_pp=None,
                ci_a=None,
                ci_b=None,
                ci_delta_pp=None,
                only_a=None,
                only_b=None,
                mcnemar_p=None,
                status="empty_denominator",
                is_primary=is_primary,
            )
        rate_b = float(sum(applicable_b) / n)
        _, ci_b, _ = stratified_bootstrap_ci(
            categories, None, scores_b, seed=seed, n_resamples=n_resamples
        )
        return PairedMetricSummary(
            n=n,
            rate_a=None,
            rate_b=rate_b,
            delta_pp=None,
            ci_a=None,
            ci_b=ci_b,
            ci_delta_pp=None,
            only_a=None,
            only_b=None,
            mcnemar_p=None,
            status="not_run",
            is_primary=is_primary,
        )

    paired_idx = [
        i for i in range(len(scores_b)) if scores_a[i] is not None and scores_b[i] is not None
    ]
    n = len(paired_idx)
    if n == 0:
        return PairedMetricSummary(
            n=0,
            rate_a=None,
            rate_b=None,
            delta_pp=None,
            ci_a=None,
            ci_b=None,
            ci_delta_pp=None,
            only_a=None,
            only_b=None,
            mcnemar_p=None,
            status="empty_denominator",
            is_primary=is_primary,
        )

    vals_a = [int(scores_a[i]) for i in paired_idx]  # type: ignore[arg-type]
    vals_b = [int(scores_b[i]) for i in paired_idx]  # type: ignore[arg-type]

    rate_a = float(sum(vals_a) / n)
    rate_b = float(sum(vals_b) / n)
    delta_pp = float((rate_b - rate_a) * 100.0)

    only_a = sum(1 for a, b in zip(vals_a, vals_b, strict=True) if a == 1 and b == 0)
    only_b = sum(1 for a, b in zip(vals_a, vals_b, strict=True) if a == 0 and b == 1)
    p_val = exact_mcnemar_p(only_a, only_b)

    ci_a, ci_b, ci_delta = stratified_bootstrap_ci(
        categories, scores_a, scores_b, seed=seed, n_resamples=n_resamples
    )
    return PairedMetricSummary(
        n=n,
        rate_a=rate_a,
        rate_b=rate_b,
        delta_pp=delta_pp,
        ci_a=ci_a,
        ci_b=ci_b,
        ci_delta_pp=ci_delta,
        only_a=only_a,
        only_b=only_b,
        mcnemar_p=p_val,
        status="completed",
        is_primary=is_primary,
    )
