"""Lan-DeMets O'Brien-Fleming (OBF) Group Sequential Boundaries via Exact Recursive Integration."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from scipy.optimize import brentq
from scipy.stats import norm

_QUAD_NODES = 128
_MAX_BOUNDARY = 8.0


@dataclass(frozen=True)
class ObfPoint:
    """Single planned look evaluation along an OBF group sequential trajectory."""

    look: int
    info_fraction: float
    cumulative_spend: float
    boundary: float
    effect: float | None
    information: float | None
    z_stat: float | None
    crossed: bool


@dataclass(frozen=True)
class ObfResult:
    """Aggregated OBF sequential result up to the requested as_of_look."""

    valid: bool
    points: tuple[ObfPoint, ...]
    latest_z: float | None
    latest_boundary: float | None
    first_crossing: int | None
    crossing_effect: float | None
    crossing_z: float | None
    crossing_boundary: float | None
    flags: tuple[str, ...] = ()


def obf_alpha_spending(info_fraction: float, alpha: float = 0.05) -> float:
    """Lan-DeMets O'Brien-Fleming two-sided cumulative alpha spending function.

    A(t) = 2 * (1 - Phi(z_{1 - alpha/2} / sqrt(t))) for t in (0, 1], and 0 at t = 0.
    """
    if not (0.0 < alpha < 0.5):
        raise ValueError("alpha must be in (0, 0.5).")
    if info_fraction < 0.0 or info_fraction > 1.0 + 1e-12:
        raise ValueError("info_fraction must lie in [0, 1].")
    if info_fraction <= 0.0:
        return 0.0
    t_clamped = min(1.0, float(info_fraction))
    z_alpha = float(norm.ppf(1.0 - alpha / 2.0))
    return float(2.0 * norm.sf(z_alpha / math.sqrt(t_clamped)))


def compute_obf_boundaries(
    info_fractions: Sequence[float],
    alpha: float = 0.05,
    *,
    quad_nodes: int = _QUAD_NODES,
) -> tuple[float, ...]:
    """Compute exact symmetric Lan-DeMets OBF critical boundaries b_1, ..., b_K.

    Under H0, Z_j = B(t_j) / sqrt(t_j) where B(t) is standard Brownian motion with
    Corr(Z_i, Z_j) = sqrt(t_i / t_j) for i <= j.
    Boundaries satisfy P(exists i <= j : |Z_i| >= b_i) = A(t_j) for every j = 1..K.
    """
    fracs = [float(t) for t in info_fractions]
    if not fracs:
        raise ValueError("info_fractions cannot be empty.")
    if not (0.0 < alpha < 0.5):
        raise ValueError("alpha must be in (0, 0.5).")
    if fracs[0] <= 0.0 or abs(fracs[-1] - 1.0) > 1e-9:
        raise ValueError("info_fractions must satisfy 0 < t_1 < ... < t_K = 1.")
    for prev_t, cur_t in zip(fracs, fracs[1:], strict=False):
        if cur_t <= prev_t:
            raise ValueError("info_fractions must be strictly increasing.")

    spends = [obf_alpha_spending(t, alpha) for t in fracs]
    boundaries: list[float] = []

    # Base step j = 1: Z_1 ~ N(0, 1)
    b1 = _MAX_BOUNDARY if spends[0] <= 1e-15 else float(norm.isf(spends[0] / 2.0))
    boundaries.append(b1)

    if len(fracs) == 1:
        return (b1,)

    gl_x, gl_w = np.polynomial.legendre.leggauss(quad_nodes)

    # Maintain continuation sub-density of B(t_j) = sqrt(t_j) * Z_j on [-c_j, c_j]
    t_prev = fracs[0]
    c_prev = b1 * math.sqrt(t_prev)
    grid_prev = c_prev * gl_x
    weights_prev = c_prev * gl_w
    density_prev = norm.pdf(grid_prev, loc=0.0, scale=math.sqrt(t_prev))

    for idx in range(1, len(fracs)):
        t_cur = fracs[idx]
        target_inc = max(0.0, spends[idx] - spends[idx - 1])
        sd_inc = math.sqrt(t_cur - t_prev)
        sqrt_t_cur = math.sqrt(t_cur)
        weighted_prev = weights_prev * density_prev

        if target_inc <= 1e-15:
            b_cur = _MAX_BOUNDARY
        else:
            def objective(
                b_cand: float,
                _sqrt_t: float = sqrt_t_cur,
                _grid: np.ndarray = grid_prev,
                _sd: float = sd_inc,
                _wp: np.ndarray = weighted_prev,
                _inc: float = target_inc,
            ) -> float:
                c_cand = b_cand * _sqrt_t
                p_upper = norm.sf((c_cand - _grid) / _sd)
                p_lower = norm.cdf((-c_cand - _grid) / _sd)
                return float(np.dot(_wp, p_upper + p_lower)) - _inc

            low_b = 1e-6
            high_b = _MAX_BOUNDARY
            if objective(high_b) >= 0.0:
                b_cur = high_b
            elif objective(low_b) <= 0.0:
                b_cur = low_b
            else:
                b_cur = float(brentq(objective, low_b, high_b, xtol=1e-12, rtol=1e-12))

        boundaries.append(b_cur)

        # Propagate continuation sub-density to next look if more looks remain
        if idx < len(fracs) - 1:
            c_cur = b_cur * sqrt_t_cur
            grid_cur = c_cur * gl_x
            weights_cur = c_cur * gl_w
            diff_matrix = (grid_cur[:, None] - grid_prev[None, :]) / sd_inc
            kernel = norm.pdf(diff_matrix) / sd_inc
            density_cur = kernel @ weighted_prev
            t_prev, grid_prev, weights_prev, density_prev = (
                t_cur,
                grid_cur,
                weights_cur,
                density_cur,
            )

    return tuple(boundaries)


def obf_sequence(
    planned_looks: Sequence[int],
    info_fractions: Sequence[float],
    observed_by_look: dict[int, tuple[float | None, float | None]],
    as_of_look: int,
    *,
    alpha: float = 0.05,
) -> ObfResult:
    """Evaluate pre-registered OBF group sequential plan up to as_of_look.

    Parameters
    ----------
    planned_looks:
        Strictly increasing planned look indices matching info_fractions.
    info_fractions:
        Strictly increasing planned information fractions ending at 1.0.
    observed_by_look:
        Mapping look -> (effect, variance) containing ONLY observations with look <= as_of_look.
    as_of_look:
        Current analysis cutoff look.
    """
    flags: list[str] = []
    if len(planned_looks) != len(info_fractions) or not planned_looks:
        return ObfResult(
            valid=False,
            points=(),
            latest_z=None,
            latest_boundary=None,
            first_crossing=None,
            crossing_effect=None,
            crossing_z=None,
            crossing_boundary=None,
            flags=("SEQUENTIAL_PLAN_INVALID",),
        )

    if list(planned_looks) != sorted(set(planned_looks)):
        return ObfResult(
            valid=False,
            points=(),
            latest_z=None,
            latest_boundary=None,
            first_crossing=None,
            crossing_effect=None,
            crossing_z=None,
            crossing_boundary=None,
            flags=("SEQUENTIAL_PLAN_INVALID",),
        )

    try:
        boundaries = compute_obf_boundaries(info_fractions, alpha=alpha)
    except ValueError:
        return ObfResult(
            valid=False,
            points=(),
            latest_z=None,
            latest_boundary=None,
            first_crossing=None,
            crossing_effect=None,
            crossing_z=None,
            crossing_boundary=None,
            flags=("SEQUENTIAL_PLAN_INVALID",),
        )

    due_indices = [i for i, lk in enumerate(planned_looks) if lk <= as_of_look]
    if not due_indices:
        # Before the first scheduled interim look -> valid, simply waiting
        return ObfResult(
            valid=True,
            points=(),
            latest_z=None,
            latest_boundary=boundaries[0],
            first_crossing=None,
            crossing_effect=None,
            crossing_z=None,
            crossing_boundary=None,
            flags=(),
        )

    points: list[ObfPoint] = []
    prev_info: float | None = None
    first_crossing: int | None = None
    crossing_effect: float | None = None
    crossing_z: float | None = None
    crossing_boundary: float | None = None

    for idx in due_indices:
        lk = int(planned_looks[idx])
        t_frac = float(info_fractions[idx])
        bnd = boundaries[idx]
        spend = obf_alpha_spending(t_frac, alpha=alpha)

        if lk not in observed_by_look:
            flags.append("MISSED_PLANNED_LOOK")
            points.append(
                ObfPoint(
                    look=lk,
                    info_fraction=t_frac,
                    cumulative_spend=spend,
                    boundary=bnd,
                    effect=None,
                    information=None,
                    z_stat=None,
                    crossed=False,
                )
            )
            continue

        eff, var = observed_by_look[lk]
        if (
            eff is None
            or var is None
            or not math.isfinite(eff)
            or not math.isfinite(var)
            or var <= 0.0
        ):
            flags.append("MISSED_PLANNED_LOOK")
            points.append(
                ObfPoint(
                    look=lk,
                    info_fraction=t_frac,
                    cumulative_spend=spend,
                    boundary=bnd,
                    effect=eff,
                    information=None,
                    z_stat=None,
                    crossed=False,
                )
            )
            continue

        info = 1.0 / var
        if prev_info is not None and info < prev_info * (1.0 - 1e-12):
            flags.append("INFO_REGRESSION")
        prev_info = info

        z_stat = eff * math.sqrt(info)
        crossed_now = abs(z_stat) >= bnd
        if crossed_now and first_crossing is None:
            first_crossing = lk
            crossing_effect = eff
            crossing_z = z_stat
            crossing_boundary = bnd

        points.append(
            ObfPoint(
                look=lk,
                info_fraction=t_frac,
                cumulative_spend=spend,
                boundary=bnd,
                effect=eff,
                information=info,
                z_stat=z_stat,
                crossed=first_crossing is not None,
            )
        )

    unique_flags = tuple(dict.fromkeys(flags))
    valid = not any(
        f in {"MISSED_PLANNED_LOOK", "INFO_REGRESSION", "SEQUENTIAL_PLAN_INVALID"}
        for f in unique_flags
    )

    latest = points[-1] if points else None
    return ObfResult(
        valid=valid,
        points=tuple(points),
        latest_z=latest.z_stat if latest else None,
        latest_boundary=latest.boundary if latest else None,
        first_crossing=first_crossing if valid else None,
        crossing_effect=crossing_effect if valid else None,
        crossing_z=crossing_z if valid else None,
        crossing_boundary=crossing_boundary if valid else None,
        flags=unique_flags,
    )
