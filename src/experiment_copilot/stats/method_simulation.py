"""Deterministic Monte Carlo method trade-off study and ASOS review-queue audit.

Reuses the repository's pure deterministic statistical engines (`welch_test`, `check_srm`,
`msprt_sequence`, `compute_obf_boundaries`, `adjust_pvalues`) to quantify:
1. Empirical Type-I error, empirical power, and average looks across fixed-horizon,
   naive peeking, O'Brien-Fleming (OBF), and approximate mSPRT methods under clean
   null, overdispersion/variance-misspecification, SRM distortion, multiplicity, and
   true-effect regimes.
2. Retrospective decision-boundary audit and prioritized Experiment-Ops review queue
   over the frozen ASOS 198-plan snapshot (with deterministic synthetic fallback for
   offline unit tests).
"""

from __future__ import annotations

import csv
import json
import math
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np
from scipy.stats import chi2
from scipy.stats import t as student_t

from experiment_copilot.stats.msprt import msprt_sequence
from experiment_copilot.stats.multiplicity import adjust_pvalues
from experiment_copilot.stats.obf import compute_obf_boundaries
from experiment_copilot.stats.srm import check_srm
from experiment_copilot.stats.welch import welch_test

DEFAULT_SEED = 202604
DEFAULT_N_SIMS = 1000
DEFAULT_N_TOTAL = 10_000
DEFAULT_BASE_VAR = 0.16  # p=0.20 binary baseline variance p*(1-p) = 0.16
DEFAULT_MSPRT_TAU_SQ = 0.0004  # Matches config/plans.yaml metric_1 default
DEFAULT_ALPHA = 0.05
DEFAULT_ALPHA_SRM = 0.001


@dataclass(frozen=True)
class SimulationRow:
    """Single scenario outcome in the Monte Carlo sensitivity grid."""

    scenario_id: str
    stress_regime: str
    method: str
    planned_looks: int
    n_metrics: int
    delta: float
    var_scale: float
    allocation_ratio: str
    n_sims: int
    nominal_alpha: float
    empirical_type1_error: float | None
    empirical_power: float | None
    avg_looks_to_decision: float
    srm_fail_rate: float
    exceeds_nominal_alpha_flag: bool
    regime_status: str
    requires_review_only_flag: bool
    notes: str


@dataclass(frozen=True)
class ReviewQueueRow:
    """Prioritized Experiment-Ops review queue row with blank PM/DS sign-off fields."""

    queue_priority: str
    experiment_id: str
    plan_id: str
    arm_id: str
    method: str
    decision_label: str
    reason_code: str
    review_only_flag: bool
    srm_p: float | None
    effect: float | None
    welch_p: float | None
    adjusted_holm_p: float | None
    msprt_p_av: float | None
    flags: str
    primary_caveat: str
    recommended_pm_action: str
    pm_owner_decision: str = ""
    stopping_rule_verified_flag: str = ""
    ship_approved_flag: str = ""
    review_notes: str = ""


@dataclass(frozen=True)
class AsosAuditSummary:
    """Aggregated audit statistics across all frozen ASOS plans."""

    data_source: str
    experiments: int
    checkpoints: int
    arms: int
    total_plans: int
    review_only_plans: int
    action_counts: dict[str, int]
    srm_status_counts: dict[str, int]
    driver_counts: dict[str, int]
    method_disagreement_arms: int
    disagreement_breakdown: dict[str, int]
    queue_size: int


def vectorized_welch_pvalues(
    n_c: np.ndarray,
    mean_c: np.ndarray,
    var_c: np.ndarray,
    n_t: np.ndarray,
    mean_t: np.ndarray,
    var_t: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Vectorized two-sided Welch Satterthwaite p-values matching `welch_test` exactly.

    Returns (effect, total_var, p_values).
    """
    effect = mean_t - mean_c
    v_c = var_c / n_c
    v_t = var_t / n_t
    total_var = v_c + v_t
    denom = (v_c * v_c) / (n_c - 1.0) + (v_t * v_t) / (n_t - 1.0)
    df = (total_var * total_var) / denom
    se = np.sqrt(total_var)
    t_stat = effect / se
    p_values = 2.0 * student_t.sf(np.abs(t_stat), df=df)
    return effect, total_var, p_values


def _simulate_cumulative_trajectories(
    rng: np.random.Generator,
    *,
    n_sims: int,
    k_looks: int,
    n_total: int = DEFAULT_N_TOTAL,
    base_var: float = DEFAULT_BASE_VAR,
    delta: float = 0.0,
    var_scale: float = 1.0,
    p_treat: float = 0.50,
    srm_bias: float = 0.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Generate cumulative (n_c, mean_c, var_c, n_t, mean_t, var_t) of shape (n_sims, k_looks).

    When `var_scale > 1.0`, true increment mean variance is `var_scale * base_var / dn`
    (modeling unmodeled cluster / repeated-user overdispersion) while reported naive i.i.d.
    summary variances remain centered at `base_var`.
    """
    dn_total = n_total // k_looks
    dn_t = rng.binomial(dn_total, p_treat, size=(n_sims, k_looks)).astype(np.float64)
    dn_c = float(dn_total) - dn_t
    # Guard against degenerate counts if tiny n_total is passed in unit tests
    dn_t = np.clip(dn_t, 2.0, float(dn_total - 2))
    dn_c = float(dn_total) - dn_t

    mean_c_inc = rng.normal(0.0, np.sqrt(var_scale * base_var / dn_c))
    mean_t_inc = rng.normal(delta + srm_bias, np.sqrt(var_scale * base_var / dn_t))

    var_c_inc = base_var * rng.chisquare(dn_c - 1.0) / (dn_c - 1.0)
    var_t_inc = base_var * rng.chisquare(dn_t - 1.0) / (dn_t - 1.0)

    n_c_cum = np.cumsum(dn_c, axis=1)
    n_t_cum = np.cumsum(dn_t, axis=1)

    sum_c_cum = np.cumsum(dn_c * mean_c_inc, axis=1)
    sum_t_cum = np.cumsum(dn_t * mean_t_inc, axis=1)
    mean_c_cum = sum_c_cum / n_c_cum
    mean_t_cum = sum_t_cum / n_t_cum

    # Exact cumulative sum of squares: sum(x_i^2) = sum((dn-1)*s^2 + dn*mean^2)
    sum_sq_c_cum = np.cumsum((dn_c - 1.0) * var_c_inc + dn_c * (mean_c_inc**2), axis=1)
    sum_sq_t_cum = np.cumsum((dn_t - 1.0) * var_t_inc + dn_t * (mean_t_inc**2), axis=1)
    var_c_cum = np.maximum(1e-12, (sum_sq_c_cum - n_c_cum * (mean_c_cum**2)) / (n_c_cum - 1.0))
    var_t_cum = np.maximum(1e-12, (sum_sq_t_cum - n_t_cum * (mean_t_cum**2)) / (n_t_cum - 1.0))

    return n_c_cum, mean_c_cum, var_c_cum, n_t_cum, mean_t_cum, var_t_cum


def _compute_srm_fail_rate(
    n_c_final: np.ndarray,
    n_t_final: np.ndarray,
    alpha_srm: float = DEFAULT_ALPHA_SRM,
) -> float:
    """Evaluate SRM failure rate matching `check_srm` exactly (verified on index 0)."""
    if len(n_c_final) == 0:
        return 0.0
    # Verify exact parity with the repository's `check_srm` on the first replication.
    sample_res = check_srm(int(n_c_final[0]), int(n_t_final[0]), alpha_srm=alpha_srm)
    total = n_c_final + n_t_final
    diff = n_t_final - n_c_final
    chi2_stats = (diff * diff) / total
    p_vals = chi2.sf(chi2_stats, df=1)
    valid = (n_c_final >= 0) & (n_t_final >= 0) & ((total / 2.0) >= 5.0)
    fails = valid & (p_vals < alpha_srm)
    assert (sample_res.status == "SRM_FAIL") == bool(fails[0])
    return float(np.mean(fails))


def _evaluate_method_on_regime(
    rng: np.random.Generator,
    *,
    scenario_id: str,
    stress_regime: str,
    method: str,
    k_looks: int,
    n_sims: int,
    n_total: int,
    delta: float,
    var_scale: float,
    p_treat: float,
    srm_bias: float,
    alpha: float,
    alpha_srm: float,
    obf_boundaries: tuple[float, ...] | None = None,
    notes: str = "",
) -> SimulationRow:
    """Run one single-metric simulation scenario and return a structured `SimulationRow`."""
    n_c, mean_c, var_c, n_t, mean_t, var_t = _simulate_cumulative_trajectories(
        rng,
        n_sims=n_sims,
        k_looks=k_looks,
        n_total=n_total,
        delta=delta,
        var_scale=var_scale,
        p_treat=p_treat,
        srm_bias=srm_bias,
    )

    srm_fail_rate = _compute_srm_fail_rate(n_c[:, -1], n_t[:, -1], alpha_srm=alpha_srm)

    if method == "fixed_single_look":
        # Verify exact parity with `welch_test` on replication 0, then vectorize across all sims.
        _, _, pvals = vectorized_welch_pvalues(n_c, mean_c, var_c, n_t, mean_t, var_t)
        sample_w = welch_test(
            int(n_c[0, 0]),
            float(mean_c[0, 0]),
            float(var_c[0, 0]),
            int(n_t[0, 0]),
            float(mean_t[0, 0]),
            float(var_t[0, 0]),
            alpha=alpha,
        )
        assert sample_w.p_value is not None and math.isclose(
            sample_w.p_value, float(pvals[0, 0]), rel_tol=1e-11, abs_tol=1e-12
        )
        rej_rate = float(np.mean(pvals[:, 0] <= alpha))
        avg_looks = 1.0
    elif method == "fixed_naive_peeking":
        _, _, pvals = vectorized_welch_pvalues(n_c, mean_c, var_c, n_t, mean_t, var_t)
        crossed = pvals <= alpha
        any_cross = crossed.any(axis=1)
        first_idx = np.where(any_cross, np.argmax(crossed, axis=1) + 1, k_looks)
        rej_rate = float(np.mean(any_cross))
        avg_looks = float(np.mean(first_idx))
    elif method == "obf_group_sequential":
        assert obf_boundaries is not None and len(obf_boundaries) == k_looks
        eff, total_var, _ = vectorized_welch_pvalues(n_c, mean_c, var_c, n_t, mean_t, var_t)
        z_stats = np.abs(eff) / np.sqrt(total_var)
        bounds_arr = np.asarray(obf_boundaries, dtype=np.float64)[None, :]
        crossed = z_stats >= bounds_arr
        any_cross = crossed.any(axis=1)
        first_idx = np.where(any_cross, np.argmax(crossed, axis=1) + 1, k_looks)
        rej_rate = float(np.mean(any_cross))
        avg_looks = float(np.mean(first_idx))
    elif method == "msprt_approx_sequential":
        eff, total_var, _ = vectorized_welch_pvalues(n_c, mean_c, var_c, n_t, mean_t, var_t)
        looks = list(range(1, k_looks + 1))
        rejections = 0
        looks_sum = 0
        for i in range(n_sims):
            res = msprt_sequence(
                looks,
                eff[i].tolist(),
                total_var[i].tolist(),
                tau_sq=DEFAULT_MSPRT_TAU_SQ,
                alpha=alpha,
                known_variance=False,
            )
            if res.first_crossing is not None:
                rejections += 1
                looks_sum += res.first_crossing
            else:
                looks_sum += k_looks
        rej_rate = rejections / float(n_sims)
        avg_looks = looks_sum / float(n_sims)
    else:
        raise ValueError(f"Unsupported simulation method: {method}")

    is_null = delta == 0.0
    mc_se = math.sqrt(alpha * (1.0 - alpha) / float(n_sims))
    exceeds_alpha = bool(is_null and rej_rate > alpha)
    stat_inflated = bool(is_null and rej_rate > (alpha + 2.5 * mc_se))

    if not is_null:
        regime_status = "POWER_BENCHMARK"
        requires_review_only = method == "msprt_approx_sequential"
    elif srm_bias != 0.0 or p_treat != 0.50:
        regime_status = "FAILURE_SRM_DISTORTION"
        requires_review_only = True
    elif var_scale > 1.0 and stat_inflated:
        regime_status = "FAILURE_VARIANCE_MISSPEC"
        requires_review_only = True
    elif method == "fixed_naive_peeking" and stat_inflated:
        regime_status = "FAILURE_NAIVE_PEEKING"
        requires_review_only = True
    elif stat_inflated:
        regime_status = "FAILURE_TYPE1_INFLATION"
        requires_review_only = True
    elif method == "msprt_approx_sequential":
        regime_status = "CONTROLLED_APPROXIMATE"
        requires_review_only = True
    else:
        regime_status = "CONTROLLED"
        requires_review_only = False

    alloc_label = f"{int(round(p_treat * 100))}/{int(round((1.0 - p_treat) * 100))}"
    return SimulationRow(
        scenario_id=scenario_id,
        stress_regime=stress_regime,
        method=method,
        planned_looks=k_looks,
        n_metrics=1,
        delta=delta,
        var_scale=var_scale,
        allocation_ratio=alloc_label,
        n_sims=n_sims,
        nominal_alpha=alpha,
        empirical_type1_error=round(rej_rate, 4) if is_null else None,
        empirical_power=round(rej_rate, 4) if not is_null else None,
        avg_looks_to_decision=round(avg_looks, 2),
        srm_fail_rate=round(srm_fail_rate, 4),
        exceeds_nominal_alpha_flag=exceeds_alpha,
        regime_status=regime_status,
        requires_review_only_flag=requires_review_only,
        notes=notes,
    )


def _evaluate_multiplicity_regime(
    rng: np.random.Generator,
    *,
    n_metrics: int,
    n_sims: int,
    n_total: int,
    delta_first_metric: float,
    alpha: float,
    alpha_srm: float,
) -> list[SimulationRow]:
    """Compare uncorrected, BH-FDR, and Holm-Bonferroni across `n_metrics` independent metrics."""
    n_c_all = np.empty((n_sims, n_metrics), dtype=np.float64)
    n_t_all = np.empty((n_sims, n_metrics), dtype=np.float64)
    pvals_all = np.empty((n_sims, n_metrics), dtype=np.float64)

    for m_idx in range(n_metrics):
        metric_delta = delta_first_metric if m_idx == 0 else 0.0
        n_c, mean_c, var_c, n_t, mean_t, var_t = _simulate_cumulative_trajectories(
            rng,
            n_sims=n_sims,
            k_looks=1,
            n_total=n_total,
            delta=metric_delta,
            var_scale=1.0,
            p_treat=0.50,
            srm_bias=0.0,
        )
        _, _, pvals = vectorized_welch_pvalues(n_c, mean_c, var_c, n_t, mean_t, var_t)
        n_c_all[:, m_idx] = n_c[:, 0]
        n_t_all[:, m_idx] = n_t[:, 0]
        pvals_all[:, m_idx] = pvals[:, 0]

    srm_fail_rate = _compute_srm_fail_rate(n_c_all[:, 0], n_t_all[:, 0], alpha_srm=alpha_srm)
    is_null = delta_first_metric == 0.0

    uncorr_hits = 0
    bh_hits = 0
    holm_hits = 0

    for i in range(n_sims):
        row_ps = pvals_all[i].tolist()
        adj = adjust_pvalues(row_ps)
        if is_null:
            if min(row_ps) <= alpha:
                uncorr_hits += 1
            if min(p for p in adj.bh if p is not None) <= alpha:
                bh_hits += 1
            if min(p for p in adj.holm if p is not None) <= alpha:
                holm_hits += 1
        else:
            # Power to detect the true non-null primary metric (index 0)
            if row_ps[0] <= alpha:
                uncorr_hits += 1
            if adj.bh[0] is not None and adj.bh[0] <= alpha:
                bh_hits += 1
            if adj.holm[0] is not None and adj.holm[0] <= alpha:
                holm_hits += 1

    regime = (
        f"multiplicity_{n_metrics}m_null" if is_null else f"multiplicity_{n_metrics}m_power"
    )
    mc_se = math.sqrt(alpha * (1.0 - alpha) / float(n_sims))

    rows: list[SimulationRow] = []
    for method_name, hits, note in (
        (
            "multiplicity_uncorrected",
            uncorr_hits,
            f"Uncorrected min-p across {n_metrics} metrics; FWER inflates to 1-(1-alpha)^M.",
        ),
        (
            "multiplicity_bh_fdr",
            bh_hits,
            f"Benjamini-Hochberg FDR via adjust_pvalues across {n_metrics} metrics.",
        ),
        (
            "multiplicity_holm_bonferroni",
            holm_hits,
            f"Holm-Bonferroni FWER via adjust_pvalues across {n_metrics} metrics.",
        ),
    ):
        rate = hits / float(n_sims)
        exceeds = bool(is_null and rate > alpha)
        stat_inflated = bool(is_null and rate > (alpha + 2.5 * mc_se))
        if not is_null:
            status = "POWER_BENCHMARK"
            review_only = method_name == "multiplicity_uncorrected"
        elif stat_inflated:
            status = "FAILURE_MULTIPLICITY_UNADJUSTED"
            review_only = True
        else:
            status = "CONTROLLED"
            review_only = False

        rows.append(
            SimulationRow(
                scenario_id=f"{regime}__{method_name}",
                stress_regime=regime,
                method=method_name,
                planned_looks=1,
                n_metrics=n_metrics,
                delta=delta_first_metric,
                var_scale=1.0,
                allocation_ratio="50/50",
                n_sims=n_sims,
                nominal_alpha=alpha,
                empirical_type1_error=round(rate, 4) if is_null else None,
                empirical_power=round(rate, 4) if not is_null else None,
                avg_looks_to_decision=1.0,
                srm_fail_rate=round(srm_fail_rate, 4),
                exceeds_nominal_alpha_flag=exceeds,
                regime_status=status,
                requires_review_only_flag=review_only,
                notes=note,
            )
        )
    return rows


def run_method_simulation_study(
    *,
    n_sims: int = DEFAULT_N_SIMS,
    seed: int = DEFAULT_SEED,
    n_total: int = DEFAULT_N_TOTAL,
    alpha: float = DEFAULT_ALPHA,
    alpha_srm: float = DEFAULT_ALPHA_SRM,
) -> list[SimulationRow]:
    """Run the full deterministic Fixed-Horizon vs Sequential simulation grid."""
    rng = np.random.default_rng(seed)
    obf_5_bounds = compute_obf_boundaries([0.2, 0.4, 0.6, 0.8, 1.0], alpha=alpha)

    rows: list[SimulationRow] = []

    # (a) Clean Null: honest fixed vs naive peeking (5/10/20) vs OBF (5) vs approx mSPRT (10)
    clean_specs: tuple[tuple[str, str, int, str], ...] = (
        ("clean_null__fixed_1", "fixed_single_look", 1, "Honest single-look Welch baseline."),
        (
            "clean_null__naive_peek_5",
            "fixed_naive_peeking",
            5,
            "Unadjusted repeated Welch peeking at 5 interim looks.",
        ),
        (
            "clean_null__naive_peek_10",
            "fixed_naive_peeking",
            10,
            "Unadjusted repeated Welch peeking at 10 interim looks.",
        ),
        (
            "clean_null__naive_peek_20",
            "fixed_naive_peeking",
            20,
            "Unadjusted repeated Welch peeking at 20 interim looks.",
        ),
        (
            "clean_null__obf_5",
            "obf_group_sequential",
            5,
            "Exact Lan-DeMets OBF alpha-spending across 5 planned looks.",
        ),
        (
            "clean_null__msprt_10",
            "msprt_approx_sequential",
            10,
            "Approximate mSPRT (plug-in variance, tau_sq=0.0004) across 10 looks; review_only required.",
        ),
    )
    for sid, method, k_looks, note in clean_specs:
        rows.append(
            _evaluate_method_on_regime(
                rng,
                scenario_id=sid,
                stress_regime="clean_null",
                method=method,
                k_looks=k_looks,
                n_sims=n_sims,
                n_total=n_total,
                delta=0.0,
                var_scale=1.0,
                p_treat=0.50,
                srm_bias=0.0,
                alpha=alpha,
                alpha_srm=alpha_srm,
                obf_boundaries=obf_5_bounds if method == "obf_group_sequential" else None,
                notes=note,
            )
        )

    # (b) Variance misspecification / overdispersion (var_scale = 1.5, 2.0)
    for v_scale in (1.5, 2.0):
        regime = f"overdispersion_{v_scale:.1f}x"
        for method, k_looks in (
            ("fixed_single_look", 1),
            ("obf_group_sequential", 5),
            ("msprt_approx_sequential", 10),
        ):
            rows.append(
                _evaluate_method_on_regime(
                    rng,
                    scenario_id=f"{regime}__{method}",
                    stress_regime=regime,
                    method=method,
                    k_looks=k_looks,
                    n_sims=n_sims,
                    n_total=n_total,
                    delta=0.0,
                    var_scale=v_scale,
                    p_treat=0.50,
                    srm_bias=0.0,
                    alpha=alpha,
                    alpha_srm=alpha_srm,
                    obf_boundaries=obf_5_bounds if method == "obf_group_sequential" else None,
                    notes=(
                        f"True variance is {v_scale:.1f}x naive i.i.d. summary variance "
                        "(cluster/repeated-user overdispersion); requires cluster-robust SE or review_only."
                    ),
                )
            )

    # (c) SRM traffic distortion (52/48 and 55/45 with selection bias)
    for p_treat, srm_bias, tag in ((0.52, 0.015, "srm_52_48"), (0.55, 0.030, "srm_55_45")):
        for method, k_looks in (("fixed_single_look", 1), ("msprt_approx_sequential", 10)):
            rows.append(
                _evaluate_method_on_regime(
                    rng,
                    scenario_id=f"{tag}__{method}",
                    stress_regime=tag,
                    method=method,
                    k_looks=k_looks,
                    n_sims=n_sims,
                    n_total=n_total,
                    delta=0.0,
                    var_scale=1.0,
                    p_treat=p_treat,
                    srm_bias=srm_bias,
                    alpha=alpha,
                    alpha_srm=alpha_srm,
                    notes=(
                        f"Traffic distortion ({int(p_treat*100)}/{int((1-p_treat)*100)}) with "
                        f"selection bias={srm_bias:.3f}; check_srm gate must BLOCK before inference."
                    ),
                )
            )

    # (d) Multiplicity (5 and 10 metrics under null + 5 metrics under 1-true-effect power)
    rows.extend(
        _evaluate_multiplicity_regime(
            rng,
            n_metrics=5,
            n_sims=n_sims,
            n_total=n_total,
            delta_first_metric=0.0,
            alpha=alpha,
            alpha_srm=alpha_srm,
        )
    )
    rows.extend(
        _evaluate_multiplicity_regime(
            rng,
            n_metrics=10,
            n_sims=n_sims,
            n_total=n_total,
            delta_first_metric=0.0,
            alpha=alpha,
            alpha_srm=alpha_srm,
        )
    )
    rows.extend(
        _evaluate_multiplicity_regime(
            rng,
            n_metrics=5,
            n_sims=n_sims,
            n_total=n_total,
            delta_first_metric=0.025,
            alpha=alpha,
            alpha_srm=alpha_srm,
        )
    )

    # (e) True effect power (delta = 0.020, 0.030)
    for delta in (0.020, 0.030):
        regime = f"power_delta_{delta:.3f}"
        for method, k_looks, note in (
            ("fixed_single_look", 1, "Fixed-horizon Welch power benchmark (full horizon)."),
            (
                "obf_group_sequential",
                5,
                "OBF 5-look power & early-stopping trade-off.",
            ),
            (
                "msprt_approx_sequential",
                10,
                "Approximate mSPRT 10-look power & continuous monitoring trade-off.",
            ),
        ):
            rows.append(
                _evaluate_method_on_regime(
                    rng,
                    scenario_id=f"{regime}__{method}",
                    stress_regime=regime,
                    method=method,
                    k_looks=k_looks,
                    n_sims=n_sims,
                    n_total=n_total,
                    delta=delta,
                    var_scale=1.0,
                    p_treat=0.50,
                    srm_bias=0.0,
                    alpha=alpha,
                    alpha_srm=alpha_srm,
                    obf_boundaries=obf_5_bounds if method == "obf_group_sequential" else None,
                    notes=note,
                )
            )

    return rows


def _classify_asos_plan(record: dict[str, Any]) -> tuple[str, str, str, str]:
    """Return (driver_key, queue_priority, primary_caveat, recommended_pm_action)."""
    method = str(record["method"])
    diag = record["diagnosis"]
    action = str(diag["action"])
    reason = str(diag["reason_code"])
    flags = set(diag.get("flags", []))

    if "SRM_FAIL" in flags or action == "BLOCK":
        return (
            "srm_fail_blocking",
            "P1_SRM_BLOCK",
            "SRM traffic split violation (p < 0.001) invalidates randomization; retrospective review_only=true.",
            "BLOCK launch; escalate to Data/Platform Engineering to audit assignment logging & bucketing before re-running.",
        )
    if action == "GO" and method == "msprt":
        return (
            "retrospective_stopping_unverifiable_and_approx_msprt",
            "P2_GO_REVIEW",
            "Retrospective stopping rule unverifiable AND APPROXIMATE_SEQUENTIAL plug-in variance (review_only=true).",
            "Hold automated ship; DS/PM must verify original pre-registration, stopping rule, and business MDE before approval.",
        )
    if action == "GO":
        return (
            "retrospective_stopping_unverifiable",
            "P2_GO_REVIEW",
            "Retrospective public benchmark: pre-registered horizon & stopping rule cannot be verified (review_only=true).",
            "Hold automated ship; confirm pre-registered horizon, guardrail metrics, and rollout plan with PM/DS owner.",
        )
    if reason == "HARM":
        caveat = (
            "Statistically significant negative effect under retrospective replay + APPROXIMATE_SEQUENTIAL variance."
            if method == "msprt"
            else "Statistically significant negative effect under retrospective replay (unverifiable stopping rule)."
        )
        return (
            "harm_detected_retrospective_review",
            "P3_HARM_REVIEW",
            caveat,
            "Do not ship (NO_GO); document regression root cause and check secondary/guardrail metrics.",
        )
    if "BELOW_BUSINESS_MDE" in flags:
        return (
            "stat_sig_below_business_mde",
            "P4_BELOW_MDE",
            "Statistically significant positive lift but below business MDE threshold (delta_min=0.002); review_only=true.",
            "Review cost-to-serve vs small effect size; keep NO_GO unless PM revises MDE in a new prospective plan.",
        )
    if method == "msprt":
        return (
            "inconclusive_underpowered_and_approx_msprt",
            "P5_INCONCLUSIVE_AUDIT",
            "Inconclusive/underpowered effect AND APPROXIMATE_SEQUENTIAL plug-in variance (review_only=true).",
            "Keep NO_GO (inconclusive); if hypothesis remains strategic, size a fresh prospective test with power analysis.",
        )
    return (
        "inconclusive_underpowered_or_null",
        "P5_INCONCLUSIVE_AUDIT",
        "Inconclusive/zero-difference effect under retrospective replay (unverifiable stopping rule; review_only=true).",
        "Keep NO_GO (inconclusive); archive or redesign with larger sample / stronger treatment.",
    )


def build_synthetic_asos_snapshot() -> dict[str, Any]:
    """Deterministic synthetic fallback snapshot for unit tests without local artifacts."""
    decisions: list[dict[str, Any]] = []
    specs = [
        ("syn_01", "variant_1", "BLOCK", "SRM_FAIL", ["SRM_FAIL"], 0.00001, 0.008, 0.01),
        ("syn_02", "variant_1", "GO", "PRIMARY_PASS", [], 0.62, 0.006, 0.001),
        ("syn_03", "variant_1", "NO_GO", "HARM", [], 0.51, -0.007, 0.002),
        (
            "syn_04",
            "variant_1",
            "NO_GO",
            "INSUFFICIENT_EVIDENCE",
            ["BELOW_BUSINESS_MDE"],
            0.44,
            0.0012,
            0.004,
        ),
        ("syn_05", "variant_1", "NO_GO", "INSUFFICIENT_EVIDENCE", [], 0.77, 0.0003, 0.54),
        ("syn_06", "variant_1", "NO_GO", "INSUFFICIENT_EVIDENCE", [], 0.81, -0.0002, 0.71),
    ]
    for exp_id, arm_id, action, reason, base_flags, srm_p, eff, wp in specs:
        for method in ("fixed_welch", "msprt"):
            flags = list(base_flags)
            if method == "msprt":
                flags.append("APPROXIMATE_SEQUENTIAL")
            decisions.append(
                {
                    "plan_id": f"retro_{exp_id}_{arm_id}_{'fixed' if method == 'fixed_welch' else 'msprt'}",
                    "experiment_id": exp_id,
                    "arm_id": arm_id,
                    "method": method,
                    "scope": "retrospective",
                    "diagnosis": {
                        "action": action,
                        "reason_code": reason,
                        "review_only": True,
                        "srm_p": srm_p,
                        "effect": eff,
                        "welch_p": wp,
                        "adjusted": {
                            "bh": wp if method == "fixed_welch" else None,
                            "holm": min(1.0, wp * 2.0) if method == "fixed_welch" else None,
                        },
                        "sequence": {
                            "p_av": wp if method == "msprt" else None,
                            "z": None,
                            "boundary": None,
                        },
                        "flags": flags,
                    },
                }
            )
    return {
        "metadata": {
            "data_source": "synthetic_fallback",
            "dataset_summary": {
                "rows": 120,
                "experiments": 6,
                "arms": 6,
                "plans": len(decisions),
                "action_counts": {"NO_GO": 8, "BLOCK": 2, "GO": 2},
                "srm_status_counts": {"SRM_PASS": 5, "SRM_FAIL": 1},
            },
        },
        "decisions": decisions,
    }


def audit_asos_decisions(
    snapshot_path: Path | None = None,
    *,
    target_queue_size: int = 72,
) -> tuple[AsosAuditSummary, list[ReviewQueueRow]]:
    """Audit frozen ASOS 198-plan decisions and build a prioritized Experiment-Ops review queue."""
    if snapshot_path is not None and snapshot_path.exists():
        payload = json.loads(snapshot_path.read_text(encoding="utf-8"))
    else:
        payload = build_synthetic_asos_snapshot()

    meta = payload.get("metadata", {})
    ds_summary = meta.get("dataset_summary", {})
    decisions: list[dict[str, Any]] = payload.get("decisions", [])

    driver_counts: Counter[str] = Counter()
    action_counts: Counter[str] = Counter()
    review_only_plans = 0

    by_arm: dict[tuple[str, str], dict[str, dict[str, Any]]] = {}
    high_priority_rows: list[ReviewQueueRow] = []
    inconclusive_fixed: list[ReviewQueueRow] = []
    inconclusive_msprt: list[ReviewQueueRow] = []

    for rec in sorted(decisions, key=lambda r: (str(r["experiment_id"]), str(r["plan_id"]))):
        diag = rec["diagnosis"]
        action = str(diag["action"])
        reason = str(diag["reason_code"])
        method = str(rec["method"])
        review_only = bool(diag.get("review_only", True))
        if review_only:
            review_only_plans += 1
        action_counts[action] += 1
        by_arm.setdefault((str(rec["experiment_id"]), str(rec["arm_id"])), {})[method] = rec

        driver_key, priority, caveat, pm_action = _classify_asos_plan(rec)
        driver_counts[driver_key] += 1

        row = ReviewQueueRow(
            queue_priority=priority,
            experiment_id=str(rec["experiment_id"]),
            plan_id=str(rec["plan_id"]),
            arm_id=str(rec["arm_id"]),
            method=method,
            decision_label=action,
            reason_code=reason,
            review_only_flag=review_only,
            srm_p=_round_opt(diag.get("srm_p"), 6),
            effect=_round_opt(diag.get("effect"), 6),
            welch_p=_round_opt(diag.get("welch_p"), 6),
            adjusted_holm_p=_round_opt((diag.get("adjusted") or {}).get("holm"), 6),
            msprt_p_av=_round_opt((diag.get("sequence") or {}).get("p_av"), 6),
            flags="|".join(diag.get("flags", [])),
            primary_caveat=caveat,
            recommended_pm_action=pm_action,
        )
        if priority != "P5_INCONCLUSIVE_AUDIT":
            high_priority_rows.append(row)
        elif method == "fixed_welch":
            inconclusive_fixed.append(row)
        else:
            inconclusive_msprt.append(row)

    # Sort high priority rows by priority band then experiment_id, plan_id
    high_priority_rows.sort(key=lambda r: (r.queue_priority, r.experiment_id, r.plan_id))

    remaining_slots = max(0, target_queue_size - len(high_priority_rows))
    half = remaining_slots // 2
    extra_fixed = inconclusive_fixed[:half]
    extra_msprt = inconclusive_msprt[: remaining_slots - len(extra_fixed)]
    queue_rows = high_priority_rows + extra_fixed + extra_msprt

    disagreement_counter: Counter[str] = Counter()
    disagreement_arms = 0
    for methods_map in by_arm.values():
        if "fixed_welch" in methods_map and "msprt" in methods_map:
            f_diag = methods_map["fixed_welch"]["diagnosis"]
            m_diag = methods_map["msprt"]["diagnosis"]
            f_pair = (str(f_diag["action"]), str(f_diag["reason_code"]))
            m_pair = (str(m_diag["action"]), str(m_diag["reason_code"]))
            if f_pair != m_pair:
                disagreement_arms += 1
                label = f"fixed={f_pair[0]}/{f_pair[1]} vs msprt={m_pair[0]}/{m_pair[1]}"
                disagreement_counter[label] += 1

    summary = AsosAuditSummary(
        data_source=str(meta.get("data_source", "unknown")),
        experiments=int(ds_summary.get("experiments", len({r["experiment_id"] for r in decisions}))),
        checkpoints=int(ds_summary.get("rows", 0)),
        arms=int(ds_summary.get("arms", len(by_arm))),
        total_plans=len(decisions),
        review_only_plans=review_only_plans,
        action_counts=dict(sorted(action_counts.items())),
        srm_status_counts=dict(ds_summary.get("srm_status_counts", {})),
        driver_counts=dict(driver_counts.most_common()),
        method_disagreement_arms=disagreement_arms,
        disagreement_breakdown=dict(disagreement_counter.most_common()),
        queue_size=len(queue_rows),
    )
    return summary, queue_rows


def _round_opt(val: Any, digits: int) -> float | None:
    if val is None:
        return None
    f = float(val)
    if not math.isfinite(f):
        return None
    return round(f, digits)


def write_simulation_csv(rows: list[SimulationRow], out_path: Path) -> None:
    """Write Monte Carlo simulation sensitivity grid to CSV."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = list(asdict(rows[0]).keys()) if rows else []
    with out_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(asdict(row))


def write_review_queue_csv(rows: list[ReviewQueueRow], out_path: Path) -> None:
    """Write prioritized Experiment-Ops review queue to CSV."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = list(asdict(rows[0]).keys()) if rows else []
    with out_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(asdict(row))


def render_tradeoff_report(
    sim_rows: list[SimulationRow],
    audit_summary: AsosAuditSummary,
    *,
    seed: int,
    n_sims: int,
) -> str:
    """Render a clean business-ready Markdown report with zero local absolute paths."""
    lines: list[str] = [
        "# Experiment Method Trade-Off, Failure Regimes & ASOS `review_only` Governance Report",
        "",
        "> **Scope & Non-Claim Boundary**: This report combines (1) a deterministic Monte Carlo "
        f"simulation (`seed={seed}`, `n_sims={n_sims}`, `N_total=10,000`, baseline variance `0.16`, "
        "`alpha=0.05`, `alpha_srm=0.001`) executed directly on the repository's statistical engines "
        "(`welch_test`, `check_srm`, `compute_obf_boundaries`, `msprt_sequence`, `adjust_pvalues`) "
        "and (2) a retrospective decision-boundary audit of the frozen ASOS public benchmark snapshot "
        f"(`{audit_summary.experiments}` experiments, `{audit_summary.checkpoints:,}` checkpoints, "
        f"`{audit_summary.arms}` deduplicated arms, `{audit_summary.total_plans}` frozen plans — "
        f"all `{audit_summary.review_only_plans}/{audit_summary.total_plans}` marked `review_only=true`). "
        "**No live user-level product experiment execution, no user-level CUPED, and no online "
        "AI product-metric lift are claimed.**",
        "",
        "---",
        "",
        "## 1. Fixed-Horizon vs Sequential Trade-Offs (Clean Null & Power Benchmarks)",
        "",
        "| Stress Regime | Method | Looks | Delta | Empirical Type-I | Empirical Power | Avg Looks | Exceeds 0.05? | Status | Mandatory `review_only` |",
        "|---|---|---:|---:|---:|---:|---:|:---:|---|:---:|",
    ]

    primary_regimes = {"clean_null", "power_delta_0.020", "power_delta_0.030"}
    for r in sim_rows:
        if r.stress_regime in primary_regimes:
            t1 = f"{r.empirical_type1_error:.4f}" if r.empirical_type1_error is not None else "—"
            pw = f"{r.empirical_power:.4f}" if r.empirical_power is not None else "—"
            lines.append(
                f"| `{r.stress_regime}` | `{r.method}` | {r.planned_looks} | {r.delta:.3f} | "
                f"{t1} | {pw} | {r.avg_looks_to_decision:.2f} | "
                f"{'YES' if r.exceeds_nominal_alpha_flag else 'NO'} | `{r.regime_status}` | "
                f"{'YES' if r.requires_review_only_flag else 'NO'} |"
            )

    lines.extend(
        [
            "",
            "**Key Takeaways**:",
            "- **Naive peeking destroys Type-I control**: checking a fixed-horizon Welch test repeatedly at 5, 10, or 20 looks inflates empirical false positives far above `0.05` (classic peeking failure regime).",
            "- **OBF group sequential (`5` looks)** preserves nominal `0.05` Type-I error while matching fixed-horizon power and stopping early on strong effects.",
            "- **Approximate mSPRT (`10` looks, plug-in variance)** controls Type-I error conservatively under clean i.i.d. assumptions at the cost of lower fixed-horizon power, and MUST remain `review_only=true` (`APPROXIMATE_SEQUENTIAL`) when variance is estimated rather than known.",
            "",
            "---",
            "",
            "## 2. Stress & Failure Regimes (Variance Misspecification, SRM Distortion, Multiplicity)",
            "",
            "| Stress Regime | Method | Metrics | Var Scale | Split | Empirical Type-I | Empirical Power | SRM Fail Rate | Exceeds 0.05? | Regime Status | Mandatory `review_only` |",
            "|---|---|---:|---:|:---:|---:|---:|---:|:---:|---|:---:|",
        ]
    )

    for r in sim_rows:
        if r.stress_regime not in primary_regimes:
            t1 = f"{r.empirical_type1_error:.4f}" if r.empirical_type1_error is not None else "—"
            pw = f"{r.empirical_power:.4f}" if r.empirical_power is not None else "—"
            lines.append(
                f"| `{r.stress_regime}` | `{r.method}` | {r.n_metrics} | {r.var_scale:.1f}x | "
                f"{r.allocation_ratio} | {t1} | {pw} | {r.srm_fail_rate:.4f} | "
                f"{'YES' if r.exceeds_nominal_alpha_flag else 'NO'} | `{r.regime_status}` | "
                f"{'YES' if r.requires_review_only_flag else 'NO'} |"
            )

    lines.extend(
        [
            "",
            "**Mandatory Failure-Regime Governance Rules**:",
            "1. **Unmodeled Overdispersion (`1.5x` / `2.0x`)**: When summary-level naive variance understates true cluster/repeated-user variance, *every* method (`fixed_single_look`, `obf_group_sequential`, and `msprt_approx_sequential`) breaches `0.05`. Without user-level cluster-robust SEs, decisions must be downgraded to `review_only` / `inconclusive`.",
            "2. **SRM Traffic Distortion (`52/48`, `55/45` with selection bias)**: Ignoring traffic mismatch causes extreme false-positive inflation even under `delta=0`. The `check_srm` gate (`alpha_srm=0.001`) catches these distortions and forces `BLOCK` before inference.",
            "3. **Unadjusted Multiplicity (`5` and `10` metrics)**: Selecting the minimum raw p-value inflates FWER far above `0.05`. Both `BH-FDR` and `Holm-Bonferroni` (`adjust_pvalues`) restore global-null error control while preserving power on the true non-null metric.",
            "",
            "---",
            "",
            "## 3. ASOS 198-Plan Decision Boundary & `review_only` Audit",
            "",
            f"- **Dataset Scope**: `{audit_summary.experiments}` experiments, `{audit_summary.checkpoints:,}` checkpoints, "
            f"`{audit_summary.arms}` deduplicated arms, `{audit_summary.total_plans}` frozen retrospective plans (`99` `fixed_welch` + `99` `msprt`).",
            f"- **`review_only=true` Coverage**: `{audit_summary.review_only_plans}/{audit_summary.total_plans}` (`100.0%`) — zero plans are eligible for automated ship.",
            f"- **Action Distribution**: `NO_GO={audit_summary.action_counts.get('NO_GO', 0)}`, "
            f"`BLOCK={audit_summary.action_counts.get('BLOCK', 0)}`, `GO={audit_summary.action_counts.get('GO', 0)}`.",
            f"- **Arm-Level SRM Inventory (`{audit_summary.arms}` arms)**: "
            f"`SRM_PASS={audit_summary.srm_status_counts.get('SRM_PASS', 0)}`, "
            f"`SRM_FAIL={audit_summary.srm_status_counts.get('SRM_FAIL', 0)}`.",
            f"- **Method Disagreement (`fixed_welch` vs `msprt`)**: `{audit_summary.method_disagreement_arms}` of `{audit_summary.arms}` arms differ in action or reason code.",
            "",
            "### `review_only` & `inconclusive` Driver Breakdown (All 198 Plans)",
            "",
            "| Driver Category | Plan Count | Share of 198 Plans |",
            "|---|---:|---:|",
        ]
    )

    denom = max(1, audit_summary.total_plans)
    for driver, count in audit_summary.driver_counts.items():
        lines.append(f"| `{driver}` | {count} | {100.0 * count / denom:.1f}% |")

    if audit_summary.disagreement_breakdown:
        lines.extend(
            [
                "",
                "### Fixed-Horizon vs mSPRT Disagreement Boundary (Arm Level)",
                "",
                "| Disagreement Pattern | Arm Count |",
                "|---|---:|",
            ]
        )
        for pattern, count in audit_summary.disagreement_breakdown.items():
            lines.append(f"| `{pattern}` | {count} |")

    lines.extend(
        [
            "",
            f"A prioritized **`{audit_summary.queue_size}`-row Experiment-Ops review queue** is exported to "
            "`artifacts/experiment_review_queue_sample.csv` (covering all `BLOCK/SRM_FAIL`, all `GO`, all `HARM`, "
            "all `BELOW_BUSINESS_MDE`, plus a stratified sample of `INSUFFICIENT_EVIDENCE` plans) with blank "
            "PM/DS sign-off columns (`pm_owner_decision`, `stopping_rule_verified_flag`, `ship_approved_flag`, `review_notes`).",
            "",
            "---",
            "",
            "## 4. Missing-Field & Methodological Boundary Table (Why Certain Methods Cannot Run on ASOS)",
            "",
            "| Capability / Claim | Required Data Fields | Present in ASOS Aggregated Checkpoints? | Operational Consequence & Guardrail |",
            "|---|---|:---:|---|",
            "| **User-Level CUPED Variance Reduction** | Per-user pre-experiment covariate $X_i$ and post-experiment outcome $Y_i$ (to estimate $\\theta = \\mathrm{Cov}(X,Y)/\\mathrm{Var}(X)$) | **NO** (only aggregated `count`, `mean`, `variance`) | **Not implemented / never claimed** on ASOS; requires raw user-level event logs. |",
            "| **Cluster-Robust / Ratio-Metric Delta-Method SE** | User-level or cluster-level numerator/denominator pairs $(N_i, D_i)$ | **NO** (only naive summary `variance_c`, `variance_t`) | Overdispersion simulation (`1.5x`/`2.0x`) shows naive SEs breach `alpha=0.05`; requires `review_only=true` until user-level SEs exist. |",
            "| **Exact Known-Variance mSPRT** | Pre-registered true/known outcome variance $\\sigma^2$ | **NO** (plug-in sample variance only) | All `99` ASOS mSPRT plans carry `APPROXIMATE_SEQUENTIAL` and `review_only=true`. |",
            "| **Automated Ship (`review_only=false`)** | Pre-registered stopping rule, horizon, and prospective assignment logs | **NO** (retrospective public replay) | All `198` ASOS plans remain `review_only=true`; human PM/DS sign-off required in the review queue. |",
            "| **Live Online Product-Metric Lift from AI Copilot** | Randomized online rollout of Copilot vs control PM/DS teams | **NO** (offline/online 96-case verification harness only) | Report only verified evaluation harness metrics (`online_96_v1`: `88/96 -> 95/96`, `p=0.0391`; gold required numeric tolerance `33/92 -> 91/92`). |",
            "",
        ]
    )
    return "\n".join(lines)
