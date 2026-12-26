"""Always-Valid Mixture Sequential Probability Ratio Test (mSPRT)."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class MsprtPoint:
    """Single checkpoint evaluation along an mSPRT trajectory."""

    look: int
    effect: float | None
    variance: float | None
    information: float | None
    z_stat: float | None
    log_lr: float | None
    p_av: float | None
    crossed: bool


@dataclass(frozen=True)
class MsprtResult:
    """Aggregated mSPRT trajectory up to the requested as_of_look."""

    points: tuple[MsprtPoint, ...]
    latest_p_av: float | None
    latest_z: float | None
    first_crossing: int | None
    crossing_effect: float | None
    crossing_z: float | None
    crossing_p_av: float | None
    approximate: bool
    flags: tuple[str, ...] = ()


def msprt_sequence(
    looks: Sequence[int],
    effects: Sequence[float | None],
    variances: Sequence[float | None],
    *,
    tau_sq: float,
    alpha: float = 0.05,
    known_variance: bool = False,
) -> MsprtResult:
    """Compute always-valid mSPRT log likelihood ratios and p_av(k) up to the last provided look.

    For each testable look j with V_j > 0:
        I_j = 1 / V_j
        Z_j = d_j * sqrt(I_j)
        log LR_j = -0.5 * log(1 + tau_sq * I_j) + Z_j^2 * tau_sq * I_j / (2 * (1 + tau_sq * I_j))
        p_av(k) = min(1, exp(-max_{j <= k} log LR_j))
    """
    if tau_sq <= 0.0 or not math.isfinite(tau_sq):
        raise ValueError("mSPRT mixing variance tau_sq must be finite and strictly positive.")
    if not (len(looks) == len(effects) == len(variances)):
        raise ValueError("looks, effects, and variances must have identical lengths.")

    approximate = not known_variance
    flags: list[str] = []
    if approximate:
        flags.append("APPROXIMATE_SEQUENTIAL")

    points: list[MsprtPoint] = []
    running_max_log_lr: float | None = None
    first_crossing: int | None = None
    crossing_effect: float | None = None
    crossing_z: float | None = None
    crossing_p_av: float | None = None

    for look, eff, var in zip(looks, effects, variances, strict=True):
        if (
            eff is None
            or var is None
            or not math.isfinite(eff)
            or not math.isfinite(var)
            or var <= 0.0
        ):
            p_av = (
                min(1.0, math.exp(-running_max_log_lr))
                if running_max_log_lr is not None
                else None
            )
            points.append(
                MsprtPoint(
                    look=int(look),
                    effect=eff,
                    variance=var,
                    information=None,
                    z_stat=None,
                    log_lr=None,
                    p_av=p_av,
                    crossed=first_crossing is not None,
                )
            )
            continue

        info = 1.0 / var
        z_stat = eff * math.sqrt(info)
        ratio = tau_sq * info
        log_lr = -0.5 * math.log1p(ratio) + (z_stat * z_stat * ratio) / (2.0 * (1.0 + ratio))
        running_max_log_lr = log_lr if running_max_log_lr is None else max(running_max_log_lr, log_lr)
        p_av = min(1.0, math.exp(-running_max_log_lr))
        crossed_now = p_av <= alpha

        if crossed_now and first_crossing is None:
            first_crossing = int(look)
            crossing_effect = eff
            crossing_z = z_stat
            crossing_p_av = p_av

        points.append(
            MsprtPoint(
                look=int(look),
                effect=eff,
                variance=var,
                information=info,
                z_stat=z_stat,
                log_lr=log_lr,
                p_av=p_av,
                crossed=first_crossing is not None,
            )
        )

    latest = points[-1] if points else None
    return MsprtResult(
        points=tuple(points),
        latest_p_av=latest.p_av if latest else None,
        latest_z=latest.z_stat if latest else None,
        first_crossing=first_crossing,
        crossing_effect=crossing_effect,
        crossing_z=crossing_z,
        crossing_p_av=crossing_p_av,
        approximate=approximate,
        flags=tuple(flags),
    )
