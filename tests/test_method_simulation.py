"""Fast, CI-safe unit tests for Monte Carlo method trade-offs and ASOS review-queue audit."""

from __future__ import annotations

import csv
import math
from pathlib import Path

import numpy as np

from experiment_copilot.stats.method_simulation import (
    audit_asos_decisions,
    render_tradeoff_report,
    run_method_simulation_study,
    vectorized_welch_pvalues,
    write_review_queue_csv,
    write_simulation_csv,
)
from experiment_copilot.stats.welch import welch_test


def test_vectorized_welch_matches_welch_test_exactly() -> None:
    rng = np.random.default_rng(123)
    n_c = rng.integers(100, 5000, size=25).astype(np.float64)
    n_t = rng.integers(100, 5000, size=25).astype(np.float64)
    mean_c = rng.normal(0.20, 0.02, size=25)
    mean_t = rng.normal(0.21, 0.02, size=25)
    var_c = rng.uniform(0.05, 0.30, size=25)
    var_t = rng.uniform(0.05, 0.30, size=25)

    eff, total_var, pvals = vectorized_welch_pvalues(n_c, mean_c, var_c, n_t, mean_t, var_t)
    for i in range(25):
        ref = welch_test(
            int(n_c[i]),
            float(mean_c[i]),
            float(var_c[i]),
            int(n_t[i]),
            float(mean_t[i]),
            float(var_t[i]),
            alpha=0.05,
        )
        assert ref.testable is True
        assert ref.effect is not None and math.isclose(eff[i], ref.effect, rel_tol=1e-12, abs_tol=1e-12)
        assert ref.variance is not None and math.isclose(total_var[i], ref.variance, rel_tol=1e-12)
        assert ref.p_value is not None and math.isclose(pvals[i], ref.p_value, rel_tol=1e-11, abs_tol=1e-12)


def test_simulation_study_determinism_and_failure_regimes() -> None:
    rows_a = run_method_simulation_study(n_sims=250, seed=202604)
    rows_b = run_method_simulation_study(n_sims=250, seed=202604)
    assert rows_a == rows_b

    by_id = {r.scenario_id: r for r in rows_a}

    # Clean null: naive peeking breaches 0.05 severely; OBF & approx mSPRT stay controlled
    assert by_id["clean_null__fixed_1"].regime_status == "CONTROLLED"
    assert by_id["clean_null__obf_5"].regime_status == "CONTROLLED"
    assert by_id["clean_null__msprt_10"].regime_status == "CONTROLLED_APPROXIMATE"
    assert by_id["clean_null__msprt_10"].requires_review_only_flag is True

    for peeks in (5, 10, 20):
        row = by_id[f"clean_null__naive_peek_{peeks}"]
        assert row.exceeds_nominal_alpha_flag is True
        assert row.empirical_type1_error is not None and row.empirical_type1_error > 0.10
        assert row.regime_status == "FAILURE_NAIVE_PEEKING"
        assert row.requires_review_only_flag is True

    # Variance misspecification (2.0x overdispersion) breaks nominal Type-I control
    for method in ("fixed_single_look", "obf_group_sequential"):
        row = by_id[f"overdispersion_2.0x__{method}"]
        assert row.exceeds_nominal_alpha_flag is True
        assert row.empirical_type1_error is not None and row.empirical_type1_error > 0.10
        assert row.regime_status == "FAILURE_VARIANCE_MISSPEC"
        assert row.requires_review_only_flag is True

    # SRM distortion (55/45) caught by check_srm gate
    srm_row = by_id["srm_55_45__fixed_single_look"]
    assert srm_row.srm_fail_rate > 0.95
    assert srm_row.regime_status == "FAILURE_SRM_DISTORTION"
    assert srm_row.requires_review_only_flag is True

    # Multiplicity (10 metrics): uncorrected inflates FWER; BH-FDR and Holm stay controlled
    mult_uncorr = by_id["multiplicity_10m_null__multiplicity_uncorrected"]
    mult_bh = by_id["multiplicity_10m_null__multiplicity_bh_fdr"]
    mult_holm = by_id["multiplicity_10m_null__multiplicity_holm_bonferroni"]
    assert mult_uncorr.empirical_type1_error is not None and mult_uncorr.empirical_type1_error > 0.25
    assert mult_uncorr.regime_status == "FAILURE_MULTIPLICITY_UNADJUSTED"
    assert mult_bh.empirical_type1_error is not None and mult_bh.empirical_type1_error < 0.09
    assert mult_holm.empirical_type1_error is not None and mult_holm.empirical_type1_error < 0.09

    # True effect power: OBF achieves high power and stops early on average
    obf_pow = by_id["power_delta_0.030__obf_group_sequential"]
    assert obf_pow.empirical_power is not None and obf_pow.empirical_power > 0.85
    assert obf_pow.avg_looks_to_decision < 5.0


def test_asos_audit_synthetic_fallback_and_export(tmp_path: Path) -> None:
    summary, queue = audit_asos_decisions(snapshot_path=None, target_queue_size=12)
    assert summary.data_source == "synthetic_fallback"
    assert summary.total_plans == 12
    assert summary.review_only_plans == 12
    assert len(queue) == 12

    for row in queue:
        assert row.review_only_flag is True
        assert row.pm_owner_decision == ""
        assert row.stopping_rule_verified_flag == ""
        assert row.ship_approved_flag == ""
        assert row.review_notes == ""

    sim_rows = run_method_simulation_study(n_sims=100, seed=202604)
    sim_csv = tmp_path / "sim.csv"
    queue_csv = tmp_path / "queue.csv"
    write_simulation_csv(sim_rows, sim_csv)
    write_review_queue_csv(queue, queue_csv)

    with sim_csv.open(encoding="utf-8") as fh:
        sim_loaded = list(csv.DictReader(fh))
    assert len(sim_loaded) == len(sim_rows)
    assert "exceeds_nominal_alpha_flag" in sim_loaded[0]
    assert "regime_status" in sim_loaded[0]

    with queue_csv.open(encoding="utf-8") as fh:
        queue_loaded = list(csv.DictReader(fh))
    assert len(queue_loaded) == 12
    for col in (
        "pm_owner_decision",
        "stopping_rule_verified_flag",
        "ship_approved_flag",
        "review_notes",
    ):
        assert all(r[col] == "" for r in queue_loaded)

    report = render_tradeoff_report(sim_rows, summary, seed=202604, n_sims=100)
    assert "CUPED" in report
    for forbidden in ("C:\\", "D:\\", "/Users/", "/home/"):
        assert forbidden not in report


def test_asos_audit_real_snapshot_invariants() -> None:
    snapshot_path = Path("outputs/portal_snapshot.json")
    if not snapshot_path.exists():
        return

    summary, queue = audit_asos_decisions(snapshot_path=snapshot_path, target_queue_size=72)
    assert summary.experiments == 78
    assert summary.checkpoints == 24153
    assert summary.arms == 99
    assert summary.total_plans == 198
    assert summary.review_only_plans == 198
    assert summary.action_counts == {"BLOCK": 24, "GO": 9, "NO_GO": 165}
    assert summary.srm_status_counts == {"SRM_PASS": 87, "SRM_FAIL": 12}
    assert 60 <= len(queue) <= 80
    assert all(r.review_only_flag for r in queue)
