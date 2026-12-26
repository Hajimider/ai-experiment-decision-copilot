"""Sample Ratio Mismatch (SRM) 50/50 chi-square gate and arm-level inventory."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from scipy.stats import chi2

SrmStatus = Literal["SRM_PASS", "SRM_FAIL", "SRM_UNKNOWN"]


@dataclass(frozen=True)
class SrmResult:
    """Result of a conditional 50/50 SRM check on a single (experiment, arm, look)."""

    n_c: int
    n_t: int
    total: int
    chi2_stat: float | None
    p_value: float | None
    status: SrmStatus
    reason: str | None = None


@dataclass(frozen=True)
class ArmSrmSummary:
    """Deduplicated arm-level SRM inventory row (one per experiment_id, arm_id)."""

    experiment_id: str
    arm_id: str
    look: int
    n_c: int
    n_t: int
    count_conflict: bool
    chi2_stat: float | None
    p_value: float | None
    status: SrmStatus
    reason: str | None = None


def check_srm(
    n_c: int,
    n_t: int,
    alpha_srm: float = 0.001,
    *,
    count_conflict: bool = False,
    allocation_applicable: bool = True,
) -> SrmResult:
    """Test conditional 50/50 traffic split between control and a single treatment arm.

    Formula:
        N = n_c + n_t
        chi2 = (n_t - n_c)^2 / N, df = 1
    Returns SRM_UNKNOWN when counts conflict across metrics, allocation assumption does not apply,
    counts are negative, or expected count per arm N/2 < 5.
    """
    if n_c < 0 or n_t < 0:
        return SrmResult(
            n_c=n_c,
            n_t=n_t,
            total=n_c + n_t,
            chi2_stat=None,
            p_value=None,
            status="SRM_UNKNOWN",
            reason="NEGATIVE_COUNT",
        )

    total = int(n_c) + int(n_t)
    if count_conflict:
        return SrmResult(
            n_c=int(n_c),
            n_t=int(n_t),
            total=total,
            chi2_stat=None,
            p_value=None,
            status="SRM_UNKNOWN",
            reason="COUNT_CONFLICT",
        )
    if not allocation_applicable:
        return SrmResult(
            n_c=int(n_c),
            n_t=int(n_t),
            total=total,
            chi2_stat=None,
            p_value=None,
            status="SRM_UNKNOWN",
            reason="ALLOCATION_INAPPLICABLE",
        )
    if total / 2.0 < 5.0:
        return SrmResult(
            n_c=int(n_c),
            n_t=int(n_t),
            total=total,
            chi2_stat=None,
            p_value=None,
            status="SRM_UNKNOWN",
            reason="LOW_EXPECTED_COUNT",
        )

    diff = float(n_t - n_c)
    chi2_stat = (diff * diff) / float(total)
    p_value = float(chi2.sf(chi2_stat, df=1))
    status: SrmStatus = "SRM_FAIL" if p_value < alpha_srm else "SRM_PASS"
    reason = "SRM_FAIL" if status == "SRM_FAIL" else None
    return SrmResult(
        n_c=int(n_c),
        n_t=int(n_t),
        total=total,
        chi2_stat=chi2_stat,
        p_value=p_value,
        status=status,
        reason=reason,
    )


def evaluate_arm_srm_inventory(
    arm_rows: Iterable[tuple[str, str, int, int, int, bool]],
    alpha_srm: float = 0.001,
) -> list[ArmSrmSummary]:
    """Evaluate deduplicated arm-level SRM inventory.

    Each input tuple is (experiment_id, arm_id, look, n_c, n_t, count_conflict).
    Deduplicates by (experiment_id, arm_id), selecting the registered endpoint look (max look).
    """
    latest_by_arm: dict[tuple[str, str], tuple[int, int, int, bool]] = {}
    for experiment_id, arm_id, look, n_c, n_t, conflict in arm_rows:
        key = (experiment_id, arm_id)
        prev = latest_by_arm.get(key)
        if prev is None or look > prev[0]:
            latest_by_arm[key] = (look, n_c, n_t, conflict)

    summaries: list[ArmSrmSummary] = []
    for (experiment_id, arm_id), (look, n_c, n_t, conflict) in sorted(latest_by_arm.items()):
        res = check_srm(n_c, n_t, alpha_srm=alpha_srm, count_conflict=conflict)
        summaries.append(
            ArmSrmSummary(
                experiment_id=experiment_id,
                arm_id=arm_id,
                look=look,
                n_c=res.n_c,
                n_t=res.n_t,
                count_conflict=conflict,
                chi2_stat=res.chi2_stat,
                p_value=res.p_value,
                status=res.status,
                reason=res.reason,
            )
        )
    return summaries
