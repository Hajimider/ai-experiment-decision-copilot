"""Pure deterministic decision policy implementing architecture_spec.md Section 3.3."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

# Strict top-to-bottom quality gate precedence (first match becomes reason_code; all flags preserved).
BLOCKING_QUALITY_ORDER: tuple[str, ...] = (
    "MISSING_CHECKPOINT",
    "COUNT_CONFLICT",
    "SRM_FAIL",
    "SRM_UNKNOWN",
    "NON_FINITE_DATA",
    "INSUFFICIENT_SAMPLE",
    "MISSING_VARIANCE",
    "NEGATIVE_VARIANCE",
    "ZERO_VARIANCE_BOTH",
    "DEGENERATE_DF",
    "SEQUENTIAL_PLAN_INVALID",
    "MISSED_PLANNED_LOOK",
    "INFO_REGRESSION",
)

DecisionAction = Literal["GO", "NO_GO", "HOLD", "BLOCK"]


@dataclass(frozen=True)
class PolicyDecision:
    """Authoritative launch policy decision."""

    action: DecisionAction
    reason_code: str
    review_only: bool
    extra_flags: tuple[str, ...] = ()


def decide_action(
    *,
    scope: str,
    method: str,
    look: int,
    final_look: int,
    direction: int,
    delta_min: float,
    alpha: float,
    effect: float | None,
    p_holm: float | None,
    p_av: float | None,
    z_stat: float | None,
    boundary: float | None,
    first_crossing: int | None,
    flags: Sequence[str],
    approximate: bool = False,
) -> PolicyDecision:
    """Apply Section 3.3 top-down decision table: BLOCK -> HOLD -> GO -> NO_GO.

    All quality flags are preserved by caller; this function selects the authoritative action,
    primary reason_code, and review_only bit.
    """
    review_only = (scope == "retrospective") or approximate
    flag_set = set(flags)

    # Priority 1: Blocking quality gates
    for gate in BLOCKING_QUALITY_ORDER:
        if gate in flag_set:
            return PolicyDecision(
                action="BLOCK",
                reason_code=gate,
                review_only=review_only,
            )

    # Priority 2: Hold before planned horizon / crossing
    if method == "fixed_welch":
        if look < final_look:
            return PolicyDecision(
                action="HOLD",
                reason_code="WAIT_PLANNED_LOOK",
                review_only=review_only,
            )
        primary_passed = p_holm is not None and p_holm <= alpha
    elif method == "msprt":
        if first_crossing is None and look < final_look:
            return PolicyDecision(
                action="HOLD",
                reason_code="WAIT_PLANNED_LOOK",
                review_only=review_only,
            )
        primary_passed = (first_crossing is not None) or (p_av is not None and p_av <= alpha)
    elif method == "obf":
        if first_crossing is None and look < final_look:
            return PolicyDecision(
                action="HOLD",
                reason_code="WAIT_PLANNED_LOOK",
                review_only=review_only,
            )
        primary_passed = (first_crossing is not None) or (
            z_stat is not None and boundary is not None and abs(z_stat) >= boundary
        )
    else:
        return PolicyDecision(
            action="BLOCK",
            reason_code="SEQUENTIAL_PLAN_INVALID",
            review_only=review_only,
        )

    if effect is None:
        return PolicyDecision(
            action="BLOCK",
            reason_code="NON_FINITE_DATA",
            review_only=review_only,
        )

    signed_effect = float(direction) * float(effect)

    # Priority 3: GO
    if primary_passed and signed_effect > 0.0 and signed_effect >= delta_min:
        return PolicyDecision(
            action="GO",
            reason_code="PRIMARY_PASS",
            review_only=review_only,
        )

    # Priority 4: NO_GO (HARM vs INSUFFICIENT_EVIDENCE)
    if primary_passed and signed_effect < 0.0:
        return PolicyDecision(
            action="NO_GO",
            reason_code="HARM",
            review_only=review_only,
        )

    extra: list[str] = []
    if primary_passed and signed_effect > 0.0 and signed_effect < delta_min:
        extra.append("BELOW_BUSINESS_MDE")

    return PolicyDecision(
        action="NO_GO",
        reason_code="INSUFFICIENT_EVIDENCE",
        review_only=review_only,
        extra_flags=tuple(extra),
    )
