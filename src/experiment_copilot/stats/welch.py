"""Two-sided Welch t-test with Satterthwaite degrees of freedom and edge-case guards."""

from __future__ import annotations

import math
from dataclasses import dataclass

from scipy.stats import t as student_t


@dataclass(frozen=True)
class WelchResult:
    """Deterministic output of two-sided Welch t-test on summary statistics."""

    testable: bool
    effect: float | None
    variance: float | None
    se: float | None
    t_stat: float | None
    df: float | None
    p_value: float | None
    ci_low: float | None
    ci_high: float | None
    flags: tuple[str, ...] = ()


def _is_finite(val: float | None) -> bool:
    return val is not None and math.isfinite(val)


def welch_test(
    n_c: int,
    mean_c: float,
    var_c: float | None,
    n_t: int,
    mean_t: float,
    var_t: float | None,
    alpha: float = 0.05,
) -> WelchResult:
    """Compute two-sided Welch t-test and (1 - alpha) confidence interval.

    Guards:
    - Any n_g < 2 -> untestable (INSUFFICIENT_SAMPLE)
    - Non-finite means -> untestable (NON_FINITE_DATA)
    - Missing or non-finite or negative variance -> untestable (MISSING_VARIANCE / NON_FINITE_DATA)
    - V = var_c/n_c + var_t/n_t <= 0 -> untestable (ZERO_VARIANCE_BOTH)
    - One-sided zero variance with positive other side -> computable with ONE_SIDED_ZERO_VARIANCE flag
    """
    flags: list[str] = []

    if not (_is_finite(mean_c) and _is_finite(mean_t)):
        return WelchResult(
            testable=False,
            effect=None,
            variance=None,
            se=None,
            t_stat=None,
            df=None,
            p_value=None,
            ci_low=None,
            ci_high=None,
            flags=("NON_FINITE_DATA",),
        )

    effect = float(mean_t - mean_c)

    if n_c < 2 or n_t < 2:
        flags.append("INSUFFICIENT_SAMPLE")

    if var_c is None or var_t is None or not (_is_finite(var_c) and _is_finite(var_t)):
        flags.append("MISSING_VARIANCE")
    elif var_c < 0.0 or var_t < 0.0:
        flags.append("NEGATIVE_VARIANCE")

    if flags:
        return WelchResult(
            testable=False,
            effect=effect,
            variance=None,
            se=None,
            t_stat=None,
            df=None,
            p_value=None,
            ci_low=None,
            ci_high=None,
            flags=tuple(flags),
        )

    assert var_c is not None and var_t is not None
    v_c = float(var_c) / float(n_c)
    v_t = float(var_t) / float(n_t)
    total_var = v_c + v_t

    if total_var <= 0.0:
        return WelchResult(
            testable=False,
            effect=effect,
            variance=0.0,
            se=0.0,
            t_stat=None,
            df=None,
            p_value=None,
            ci_low=None,
            ci_high=None,
            flags=("ZERO_VARIANCE_BOTH",),
        )

    if (var_c == 0.0) ^ (var_t == 0.0):
        flags.append("ONE_SIDED_ZERO_VARIANCE")

    denom = (v_c * v_c) / float(n_c - 1) + (v_t * v_t) / float(n_t - 1)
    if denom <= 0.0 or not math.isfinite(denom):
        return WelchResult(
            testable=False,
            effect=effect,
            variance=total_var,
            se=math.sqrt(total_var),
            t_stat=None,
            df=None,
            p_value=None,
            ci_low=None,
            ci_high=None,
            flags=tuple(flags + ["DEGENERATE_DF"]),
        )

    df = (total_var * total_var) / denom
    se = math.sqrt(total_var)
    t_stat = effect / se
    p_value = float(2.0 * student_t.sf(abs(t_stat), df=df))
    t_crit = float(student_t.ppf(1.0 - alpha / 2.0, df=df))
    half_width = t_crit * se

    return WelchResult(
        testable=True,
        effect=effect,
        variance=total_var,
        se=se,
        t_stat=t_stat,
        df=df,
        p_value=p_value,
        ci_low=effect - half_width,
        ci_high=effect + half_width,
        flags=tuple(flags),
    )
