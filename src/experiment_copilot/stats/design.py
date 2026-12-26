"""Pre-experiment power analysis: bidirectional sample size, MDE, and duration calculator."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

from scipy.stats import norm

from experiment_copilot.config import DomainValidationError

MetricKind = Literal["binary", "continuous"]


@dataclass(frozen=True)
class DesignOutput:
    """Deterministic output of fixed-horizon equal-allocation normal-approximation design."""

    n_per_arm: int
    total: int
    mde: float
    days: int | None
    variance: float
    assumptions: tuple[str, ...]


def design_experiment(
    *,
    kind: MetricKind,
    baseline: float | None = None,
    sd: float | None = None,
    alpha: float = 0.05,
    power: float = 0.80,
    mde: float | None = None,
    n_per_arm: int | None = None,
    daily_total: int | None = None,
) -> DesignOutput:
    """Compute sample size from absolute MDE or solve minimum detectable effect from n_per_arm.

    Uses fixed-horizon, equal allocation (50/50), two-sided normal approximation:
        q = z(1 - alpha/2) + z(power)
        n = max(2, ceil(2 * var * q^2 / mde^2))
        mde = q * sqrt(2 * var / n)
    """
    if kind not in ("binary", "continuous"):
        raise DomainValidationError(f"Unsupported metric kind: {kind!r}.")

    if not (math.isfinite(alpha) and 0.0 < alpha < 0.5):
        raise DomainValidationError("alpha must be finite and strictly inside (0, 0.5).")
    if not (math.isfinite(power) and 0.5 < power < 1.0):
        raise DomainValidationError("power must be finite and strictly inside (0.5, 1).")

    if (mde is None) == (n_per_arm is None):
        raise DomainValidationError("Exactly one of 'mde' or 'n_per_arm' must be provided.")

    if kind == "binary":
        if baseline is None or not math.isfinite(baseline) or not (0.0 < baseline < 1.0):
            raise DomainValidationError("Binary design requires baseline rate strictly in (0, 1).")
        if sd is not None:
            raise DomainValidationError("Binary design computes variance from baseline; omit 'sd'.")
        variance = baseline * (1.0 - baseline)
    else:
        if sd is None or not math.isfinite(sd) or sd <= 0.0:
            raise DomainValidationError("Continuous design requires finite sd > 0.")
        variance = sd * sd

    if variance <= 0.0 or not math.isfinite(variance):
        raise DomainValidationError("Design variance must be strictly positive.")

    if daily_total is not None and daily_total <= 0:
        raise DomainValidationError("daily_total must be a positive integer.")

    q = float(norm.ppf(1.0 - alpha / 2.0) + norm.ppf(power))

    if mde is not None:
        if not math.isfinite(mde) or mde <= 0.0:
            raise DomainValidationError("Absolute MDE must be finite and strictly positive.")
        if kind == "binary":
            assert baseline is not None
            if mde >= 1.0 or (baseline + mde >= 1.0 and baseline - mde <= 0.0):
                raise DomainValidationError(
                    "Binary absolute MDE exceeds valid probability bounds (0, 1)."
                )
        resolved_n = max(2, int(math.ceil((2.0 * variance * q * q) / (mde * mde))))
        resolved_mde = float(mde)
    else:
        assert n_per_arm is not None
        if n_per_arm < 2:
            raise DomainValidationError("n_per_arm must be at least 2.")
        resolved_n = int(n_per_arm)
        resolved_mde = float(q * math.sqrt((2.0 * variance) / float(resolved_n)))
        if kind == "binary" and resolved_mde >= 1.0:
            raise DomainValidationError(
                "Sample size is too small: implied binary MDE exceeds probability range [0, 1]."
            )

    total = 2 * resolved_n
    days = int(math.ceil(total / float(daily_total))) if daily_total is not None else None

    assumptions = (
        "固定周期（Fixed Horizon）、等比例 50/50 分流、双侧正态近似检验。",
        (
            f"二元指标方差按基线率 p0*(1-p0) 估算（p0={baseline:.4f}），绝对差值以小数传输、百分点展示。"
            if kind == "binary" and baseline is not None
            else f"连续指标每组方差按 sd^2 估算（sd={sd:.6g}）。"
        ),
        "实验规划 MDE（统计可检测效应）与上线业务最小改善门槛 delta_min 独立记录，不互相替代。",
    )
    return DesignOutput(
        n_per_arm=resolved_n,
        total=total,
        mde=resolved_mde,
        days=days,
        variance=variance,
        assumptions=assumptions,
    )
