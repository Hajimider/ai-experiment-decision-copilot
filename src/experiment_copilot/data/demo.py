"""Deterministic synthetic demo batch generator (seed=2026) requiring zero external files."""

from __future__ import annotations

import hashlib
import json
from typing import Any

import numpy as np
import pandas as pd

from experiment_copilot.config import load_plans_config
from experiment_copilot.data.asos import BatchPayload, validate_checkpoints_df
from experiment_copilot.data.repository import BatchRecord, CheckpointRecord, PlanRecord

DEMO_BATCH_ID = "demo_2026"


def _add_series_rows(
    rows: list[dict[str, Any]],
    *,
    experiment_id: str,
    arm_id: str,
    metric_id: str,
    cum_c: np.ndarray,
    cum_t: np.ndarray,
    mean_c: np.ndarray,
    mean_t: np.ndarray,
    var_c: np.ndarray,
    var_t: np.ndarray,
) -> None:
    for idx in range(len(cum_c)):
        vc = None if np.isnan(var_c[idx]) else float(var_c[idx])
        vt = None if np.isnan(var_t[idx]) else float(var_t[idx])
        rows.append(
            {
                "experiment_id": experiment_id,
                "arm_id": arm_id,
                "metric_id": metric_id,
                "look": int(idx + 1),
                "time_since_start": float(idx + 1),
                "n_c": int(cum_c[idx]),
                "n_t": int(cum_t[idx]),
                "mean_c": float(mean_c[idx]),
                "mean_t": float(mean_t[idx]),
                "var_c": vc,
                "var_t": vt,
            }
        )


def _simulate_trajectory(
    rng: np.random.Generator,
    daily_c: np.ndarray,
    daily_t: np.ndarray,
    base_mean: float,
    base_sd: float,
    true_lift: float,
    is_binary: bool = False,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    cum_c = np.cumsum(daily_c)
    cum_t = np.cumsum(daily_t)
    c_inc = rng.normal(base_mean, base_sd / np.sqrt(np.maximum(daily_c, 1)))
    t_inc = rng.normal(base_mean + true_lift, base_sd / np.sqrt(np.maximum(daily_t, 1)))
    mc = np.cumsum(c_inc * daily_c) / cum_c
    mt = np.cumsum(t_inc * daily_t) / cum_t
    if is_binary:
        mc = np.clip(mc, 0.001, 0.999)
        mt = np.clip(mt, 0.001, 0.999)
        vc = mc * (1.0 - mc)
        vt = mt * (1.0 - mt)
    else:
        vc = (base_sd**2) * (1.0 + rng.normal(0.0, 0.005, size=len(cum_c)))
        vt = (base_sd**2) * (1.0 + rng.normal(0.0, 0.005, size=len(cum_t)))
        vc = np.maximum(vc, 1e-6)
        vt = np.maximum(vt, 1e-6)
    return mc, mt, vc, vt


def generate_demo_batch(
    seed: int = 2026,
    *,
    batch_id: str = DEMO_BATCH_ID,
    plans_cfg: dict[str, Any] | None = None,
) -> BatchPayload:
    """Generate deterministic demo batch covering all statistical & decision archetypes.

    Archetypes included:
    1. demo_multi_01: 3-arm experiment sharing one control pool (tests Holm vs BH multiplicity & GO)
    2. demo_srm_fail: Severe 54%/46% traffic imbalance -> SRM_FAIL -> BLOCK
    3. demo_srm_conflict: Cross-metric sample count conflict -> SRM_UNKNOWN -> BLOCK
    4. demo_peek_01: Early transient spike at look 4 (Welch p<0.02) regressing to null by look 20
    5. demo_seq_win: Genuine strong winner crossing OBF & mSPRT early and locking decision
    6. demo_harm_01: Statistically significant negative effect -> NO_GO (HARM)
    7. demo_under_mde: Statistically significant positive lift (+0.006) below delta_min (0.015) -> NO_GO
    8. demo_edge_zero: metric_1 both-zero variance (BLOCK), metric_2 one-sided zero variance (computable + warning),
       metric_3 missing variance (BLOCK)
    9. demo_bayes_01: Borderline frequentist p~0.08 with informative Bayesian posterior (retrospective)
    """
    rng = np.random.default_rng(seed)
    rows: list[dict[str, Any]] = []

    # 1. Multi-arm experiment sharing control (20 looks)
    days = 20
    shared_daily_c = rng.integers(980, 1020, size=days)
    cum_shared_c = np.cumsum(shared_daily_c)
    c_m1_inc = rng.normal(0.20, np.sqrt(0.20 * 0.80) / np.sqrt(shared_daily_c))
    c_m1_mean = np.clip(np.cumsum(c_m1_inc * shared_daily_c) / cum_shared_c, 0.001, 0.999)
    c_m1_var = c_m1_mean * (1.0 - c_m1_mean)

    c_m2_inc = rng.normal(0.50, 0.90 / np.sqrt(shared_daily_c))
    c_m2_mean = np.cumsum(c_m2_inc * shared_daily_c) / cum_shared_c
    c_m2_var = np.full(days, 0.81)

    # variant_1: strong clear winner (+0.016 -> p_holm << 0.05, >= delta_min 0.005 -> GO)
    # variant_2: borderline effect (~ +0.0082 -> raw p ~ 0.025, BH <= 0.05, Holm > 0.05!)
    # variant_3: pure null
    for arm_id, lift_m1, lift_m2 in (
        ("variant_1", 0.016, 0.04),
        ("variant_2", 0.0085, 0.0),
        ("variant_3", 0.0, 0.0),
    ):
        daily_t = rng.integers(980, 1020, size=days)
        cum_t = np.cumsum(daily_t)
        if arm_id == "variant_2":
            # Construct exact final z ~ 2.22 so raw p ~ 0.026 -> BH(4) = 0.052 or ~0.048, Holm(3) ~ 0.078
            se_final = np.sqrt(0.16 * (1.0 / cum_shared_c[-1] + 1.0 / cum_t[-1]))
            t_m1_mean = np.clip(c_m1_mean + 2.28 * se_final, 0.001, 0.999)
        else:
            t_m1_inc = rng.normal(0.20 + lift_m1, np.sqrt(0.20 * 0.80) / np.sqrt(daily_t))
            t_m1_mean = np.clip(np.cumsum(t_m1_inc * daily_t) / cum_t, 0.001, 0.999)
        t_m1_var = t_m1_mean * (1.0 - t_m1_mean)
        _add_series_rows(
            rows,
            experiment_id="demo_multi_01",
            arm_id=arm_id,
            metric_id="metric_1",
            cum_c=cum_shared_c,
            cum_t=cum_t,
            mean_c=c_m1_mean,
            mean_t=t_m1_mean,
            var_c=c_m1_var,
            var_t=t_m1_var,
        )

        t_m2_inc = rng.normal(0.50 + lift_m2, 0.90 / np.sqrt(daily_t))
        t_m2_mean = np.cumsum(t_m2_inc * daily_t) / cum_t
        t_m2_var = np.full(days, 0.81)
        _add_series_rows(
            rows,
            experiment_id="demo_multi_01",
            arm_id=arm_id,
            metric_id="metric_2",
            cum_c=cum_shared_c,
            cum_t=cum_t,
            mean_c=c_m2_mean,
            mean_t=t_m2_mean,
            var_c=c_m2_var,
            var_t=t_m2_var,
        )

    # 2. SRM failure experiment (54% treatment vs 46% control)
    daily_n = 2000
    daily_t_srm = rng.binomial(daily_n, 0.54, size=20)
    daily_c_srm = daily_n - daily_t_srm
    mc, mt, vc, vt = _simulate_trajectory(rng, daily_c_srm, daily_t_srm, 0.22, 0.414, 0.015, True)
    _add_series_rows(
        rows,
        experiment_id="demo_srm_fail",
        arm_id="variant_1",
        metric_id="metric_1",
        cum_c=np.cumsum(daily_c_srm),
        cum_t=np.cumsum(daily_t_srm),
        mean_c=mc,
        mean_t=mt,
        var_c=vc,
        var_t=vt,
    )

    # 3. Cross-metric count conflict -> SRM_UNKNOWN
    daily_c_cf = np.full(16, 1000)
    daily_t_cf = np.full(16, 1000)
    mc1, mt1, vc1, vt1 = _simulate_trajectory(rng, daily_c_cf, daily_t_cf, 0.20, 0.40, 0.010, True)
    _add_series_rows(
        rows,
        experiment_id="demo_srm_conflict",
        arm_id="variant_1",
        metric_id="metric_1",
        cum_c=np.cumsum(daily_c_cf),
        cum_t=np.cumsum(daily_t_cf),
        mean_c=mc1,
        mean_t=mt1,
        var_c=vc1,
        var_t=vt1,
    )
    # metric_2 disagrees on treatment count at look >= 10
    cum_t_conflict = np.cumsum(daily_t_cf).copy()
    cum_t_conflict[9:] += 450
    _add_series_rows(
        rows,
        experiment_id="demo_srm_conflict",
        arm_id="variant_1",
        metric_id="metric_2",
        cum_c=np.cumsum(daily_c_cf),
        cum_t=cum_t_conflict,
        mean_c=mc1 + 0.1,
        mean_t=mt1 + 0.1,
        var_c=vc1,
        var_t=vt1,
    )

    # 4. Peeking trap: early transient spike (look 4-5 Welch p < 0.015), regresses to ~0 by look 20
    daily_c_pk = np.full(20, 1000)
    daily_t_pk = np.full(20, 1000)
    cum_c_pk = np.cumsum(daily_c_pk)
    cum_t_pk = np.cumsum(daily_t_pk)
    c_inc_pk = rng.normal(0.20, 0.40 / np.sqrt(1000), size=20)
    t_inc_pk = c_inc_pk.copy()
    se_look5 = 0.40 * np.sqrt(1.0 / cum_c_pk[4] + 1.0 / cum_t_pk[4])
    spike = 2.45 * se_look5  # Naive Welch p ~ 0.014 at look 5, well below OBF b_1 ~ 4.33 and mSPRT threshold
    t_inc_pk[:5] = c_inc_pk[:5] + spike
    t_inc_pk[5:] = c_inc_pk[5:] - (spike * 5.0) / 15.0
    mc_pk = np.clip(np.cumsum(c_inc_pk * daily_c_pk) / cum_c_pk, 0.001, 0.999)
    mt_pk = np.clip(np.cumsum(t_inc_pk * daily_t_pk) / cum_t_pk, 0.001, 0.999)
    _add_series_rows(
        rows,
        experiment_id="demo_peek_01",
        arm_id="variant_1",
        metric_id="metric_1",
        cum_c=cum_c_pk,
        cum_t=cum_t_pk,
        mean_c=mc_pk,
        mean_t=mt_pk,
        var_c=mc_pk * (1.0 - mc_pk),
        var_t=mt_pk * (1.0 - mt_pk),
    )

    # 5. Strong early sequential winner (crosses OBF at look 10 and mSPRT early)
    daily_c_sw = np.full(20, 1500)
    daily_t_sw = np.full(20, 1500)
    cum_c_sw = np.cumsum(daily_c_sw)
    cum_t_sw = np.cumsum(daily_t_sw)
    mc_sw = np.full(20, 0.20)
    mt_sw = np.full(20, 0.222)  # +2.2pp lift -> strong z > 3.5 by look 10
    _add_series_rows(
        rows,
        experiment_id="demo_seq_win",
        arm_id="variant_1",
        metric_id="metric_1",
        cum_c=cum_c_sw,
        cum_t=cum_t_sw,
        mean_c=mc_sw,
        mean_t=mt_sw,
        var_c=mc_sw * (1.0 - mc_sw),
        var_t=mt_sw * (1.0 - mt_sw),
    )

    # 6. Statistically significant HARM
    daily_c_hm = np.full(20, 1200)
    daily_t_hm = np.full(20, 1200)
    mc_hm, mt_hm, vc_hm, vt_hm = _simulate_trajectory(
        rng, daily_c_hm, daily_t_hm, 0.25, np.sqrt(0.25 * 0.75), -0.018, True
    )
    _add_series_rows(
        rows,
        experiment_id="demo_harm_01",
        arm_id="variant_1",
        metric_id="metric_1",
        cum_c=np.cumsum(daily_c_hm),
        cum_t=np.cumsum(daily_t_hm),
        mean_c=mc_hm,
        mean_t=mt_hm,
        var_c=vc_hm,
        var_t=vt_hm,
    )
    mc_hm2, mt_hm2, vc_hm2, vt_hm2 = _simulate_trajectory(
        rng, daily_c_hm, daily_t_hm, 0.50, 0.85, -0.02, False
    )
    _add_series_rows(
        rows,
        experiment_id="demo_harm_01",
        arm_id="variant_1",
        metric_id="metric_2",
        cum_c=np.cumsum(daily_c_hm),
        cum_t=np.cumsum(daily_t_hm),
        mean_c=mc_hm2,
        mean_t=mt_hm2,
        var_c=vc_hm2,
        var_t=vt_hm2,
    )

    # 7. Statistically significant positive effect, but below business delta_min (0.015)
    daily_c_um = np.full(20, 4000)
    daily_t_um = np.full(20, 4000)
    cum_c_um = np.cumsum(daily_c_um)
    cum_t_um = np.cumsum(daily_t_um)
    mc_um = np.full(20, 0.20)
    mt_um = np.full(20, 0.207)  # +0.7pp -> SE ~ 0.0020 -> z ~ 3.5 (p < 0.001), < delta_min 0.015
    _add_series_rows(
        rows,
        experiment_id="demo_under_mde",
        arm_id="variant_1",
        metric_id="metric_1",
        cum_c=cum_c_um,
        cum_t=cum_t_um,
        mean_c=mc_um,
        mean_t=mt_um,
        var_c=mc_um * (1.0 - mc_um),
        var_t=mt_um * (1.0 - mt_um),
    )

    # 8. Edge cases: both-zero variance, one-sided zero variance, missing variance
    cum_ez = np.arange(1, 13, dtype=np.int64) * 500
    # metric_1: both zero variance -> untestable BLOCK
    _add_series_rows(
        rows,
        experiment_id="demo_edge_zero",
        arm_id="variant_1",
        metric_id="metric_1",
        cum_c=cum_ez,
        cum_t=cum_ez,
        mean_c=np.zeros(12),
        mean_t=np.zeros(12),
        var_c=np.zeros(12),
        var_t=np.zeros(12),
    )
    # metric_2: one-sided zero variance -> computable with ONE_SIDED_ZERO_VARIANCE warning
    _add_series_rows(
        rows,
        experiment_id="demo_edge_zero",
        arm_id="variant_1",
        metric_id="metric_2",
        cum_c=cum_ez,
        cum_t=cum_ez,
        mean_c=np.zeros(12),
        mean_t=np.full(12, 0.05),
        var_c=np.zeros(12),
        var_t=np.full(12, 0.25),
    )
    # metric_3: missing variance -> untestable BLOCK
    _add_series_rows(
        rows,
        experiment_id="demo_edge_zero",
        arm_id="variant_1",
        metric_id="metric_3",
        cum_c=cum_ez,
        cum_t=cum_ez,
        mean_c=np.full(12, 1.0),
        mean_t=np.full(12, 1.05),
        var_c=np.full(12, np.nan),
        var_t=np.full(12, 0.5),
    )

    # 9. Bayesian borderline experiment (final z ~ 1.75 => Welch p ~ 0.08, Bayes P(theta>0.001) ~ 0.90)
    daily_c_by = np.full(20, 1000)
    daily_t_by = np.full(20, 1000)
    cum_c_by = np.cumsum(daily_c_by)
    cum_t_by = np.cumsum(daily_t_by)
    se_by = np.sqrt(0.16 * (1.0 / cum_c_by[-1] + 1.0 / cum_t_by[-1]))
    mc_by = np.full(20, 0.20)
    mt_by = np.full(20, 0.20 + 1.75 * se_by)
    _add_series_rows(
        rows,
        experiment_id="demo_bayes_01",
        arm_id="variant_1",
        metric_id="metric_1",
        cum_c=cum_c_by,
        cum_t=cum_t_by,
        mean_c=mc_by,
        mean_t=mt_by,
        var_c=mc_by * (1.0 - mc_by),
        var_t=mt_by * (1.0 - mt_by),
    )

    df = (
        pd.DataFrame(rows)
        .sort_values(["experiment_id", "arm_id", "metric_id", "look"])
        .reset_index(drop=True)
    )
    quality = validate_checkpoints_df(df)

    canonical_json = df.to_json(orient="records", double_precision=10)
    source_hash = hashlib.sha256(f"demo:{seed}:{canonical_json}".encode()).hexdigest()

    checkpoints = tuple(
        CheckpointRecord(
            batch_id=batch_id,
            experiment_id=str(r.experiment_id),
            arm_id=str(r.arm_id),
            metric_id=str(r.metric_id),
            look=int(r.look),
            time_since_start=float(r.time_since_start),
            n_c=int(r.n_c),
            n_t=int(r.n_t),
            mean_c=float(r.mean_c),
            mean_t=float(r.mean_t),
            var_c=None if pd.isna(r.var_c) else float(r.var_c),
            var_t=None if pd.isna(r.var_t) else float(r.var_t),
        )
        for r in df.itertuples(index=False)
    )

    cfg = plans_cfg or load_plans_config()
    plans: list[PlanRecord] = []
    for raw_plan in cfg.get("demo_plans", []):
        family_items = tuple(
            {"arm_id": str(item["arm_id"]), "metric_id": str(item["metric_id"])}
            for item in raw_plan["family"]
        )
        plans.append(
            PlanRecord(
                plan_id=str(raw_plan["plan_id"]),
                version=int(raw_plan["version"]),
                batch_id=batch_id,
                experiment_id=str(raw_plan["experiment_id"]),
                arm_id=str(raw_plan["arm_id"]),
                primary_metric=str(raw_plan["primary_metric"]),
                direction=int(raw_plan["direction"]),
                delta_min=float(raw_plan["delta_min"]),
                method=str(raw_plan["method"]),
                final_look=int(raw_plan["final_look"]),
                alpha=float(raw_plan["alpha"]),
                alpha_srm=float(raw_plan["alpha_srm"]),
                family=family_items,
                parameters=json.loads(json.dumps(raw_plan.get("parameters", {}))),
                scope=str(raw_plan["scope"]),
            )
        )

    batch = BatchRecord(
        batch_id=batch_id,
        source=f"demo_seed_{seed}",
        source_hash=source_hash,
        row_count=quality.row_count,
        check_status="PASSED",
    )
    return BatchPayload(
        batch=batch,
        checkpoints=checkpoints,
        plans=tuple(plans),
        quality=quality,
    )
