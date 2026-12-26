"""Unit tests for the pure deterministic statistical engine, policy, and anti-leakage guarantees."""

from __future__ import annotations

import math

import numpy as np
import pytest
from scipy.stats import chi2, multivariate_normal, norm

from experiment_copilot.api.schemas import AnalysisRequest
from experiment_copilot.config import DomainValidationError
from experiment_copilot.data.demo import DEMO_BATCH_ID, generate_demo_batch
from experiment_copilot.data.repository import CheckpointRecord, InMemoryRepository
from experiment_copilot.decision.policy import decide_action
from experiment_copilot.decision.service import DecisionService
from experiment_copilot.stats.bayes import normal_normal_posterior
from experiment_copilot.stats.design import design_experiment
from experiment_copilot.stats.msprt import msprt_sequence
from experiment_copilot.stats.multiplicity import adjust_pvalues
from experiment_copilot.stats.obf import compute_obf_boundaries, obf_alpha_spending, obf_sequence
from experiment_copilot.stats.srm import check_srm, evaluate_arm_srm_inventory
from experiment_copilot.stats.welch import welch_test


def test_srm_exact_and_edge_cases() -> None:
    res_pass = check_srm(10000, 10050, alpha_srm=0.001)
    assert res_pass.status == "SRM_PASS"
    expected_chi2 = (50**2) / 20050.0
    assert math.isclose(res_pass.chi2_stat or 0.0, expected_chi2, rel_tol=1e-12)
    assert math.isclose(res_pass.p_value or 0.0, float(chi2.sf(expected_chi2, df=1)), rel_tol=1e-12)

    res_fail = check_srm(10000, 10800, alpha_srm=0.001)
    assert res_fail.status == "SRM_FAIL"
    assert res_fail.p_value is not None and res_fail.p_value < 0.001

    assert check_srm(4, 4).status == "SRM_UNKNOWN"
    assert check_srm(1000, 1000, count_conflict=True).status == "SRM_UNKNOWN"
    assert check_srm(1000, 1000, allocation_applicable=False).status == "SRM_UNKNOWN"


def test_srm_inventory_deduplicates_arms() -> None:
    # 99-arm-style deduplication check: multiple looks & multiple metrics must collapse to 1 row per arm
    rows = [
        ("exp_a", "variant_1", 1, 500, 500, False),
        ("exp_a", "variant_1", 2, 1000, 1010, False),
        ("exp_a", "variant_2", 2, 1000, 1300, False),
        ("exp_b", "variant_1", 5, 4, 4, False),
    ]
    inv = evaluate_arm_srm_inventory(rows, alpha_srm=0.001)
    assert len(inv) == 3
    by_key = {(r.experiment_id, r.arm_id): r for r in inv}
    assert by_key[("exp_a", "variant_1")].look == 2
    assert by_key[("exp_a", "variant_1")].status == "SRM_PASS"
    assert by_key[("exp_a", "variant_2")].status == "SRM_FAIL"
    assert by_key[("exp_b", "variant_1")].status == "SRM_UNKNOWN"


def test_welch_standard_and_zero_variance_cases() -> None:
    res = welch_test(1000, 0.20, 0.16, 1000, 0.24, 0.1824, alpha=0.05)
    assert res.testable is True
    assert res.effect is not None and math.isclose(res.effect, 0.04, abs_tol=1e-12)
    assert res.p_value is not None and res.p_value < 0.05
    assert res.ci_low is not None and res.ci_high is not None
    assert math.isclose((res.ci_low + res.ci_high) / 2.0, res.effect, abs_tol=1e-12)

    # Both-zero variance -> untestable
    both_zero = welch_test(500, 0.0, 0.0, 500, 0.0, 0.0)
    assert both_zero.testable is False
    assert "ZERO_VARIANCE_BOTH" in both_zero.flags
    assert both_zero.p_value is None and both_zero.ci_low is None

    # One-sided zero variance -> computable + warning!
    one_zero = welch_test(500, 0.0, 0.0, 500, 0.05, 0.25)
    assert one_zero.testable is True
    assert "ONE_SIDED_ZERO_VARIANCE" in one_zero.flags
    assert one_zero.df is not None and math.isclose(one_zero.df, 499.0, rel_tol=1e-12)
    assert one_zero.p_value is not None

    # Insufficient sample & missing variance
    assert welch_test(1, 0.2, 0.1, 100, 0.3, 0.2).testable is False
    assert welch_test(100, 0.2, None, 100, 0.3, 0.2).testable is False


def test_msprt_monotone_pav_and_approximate_flag() -> None:
    looks = [1, 2, 3, 4, 5]
    effects = [0.010, 0.025, 0.038, 0.035, 0.034]
    variances = [0.0004, 0.0002, 0.0001, 0.00008, 0.00006]

    res_approx = msprt_sequence(looks, effects, variances, tau_sq=0.0004, alpha=0.05, known_variance=False)
    assert res_approx.approximate is True
    assert "APPROXIMATE_SEQUENTIAL" in res_approx.flags
    pavs = [pt.p_av for pt in res_approx.points if pt.p_av is not None]
    assert all(pavs[i] <= pavs[i - 1] + 1e-15 for i in range(1, len(pavs)))

    res_exact = msprt_sequence(looks, effects, variances, tau_sq=0.0004, alpha=0.05, known_variance=True)
    assert res_exact.approximate is False
    assert res_exact.first_crossing is not None


def test_obf_boundaries_match_multivariate_normal_spending() -> None:
    fracs = [0.25, 0.50, 0.75, 1.0]
    alpha = 0.05
    bounds = compute_obf_boundaries(fracs, alpha=alpha)

    assert len(bounds) == 4
    assert bounds[0] > bounds[1] > bounds[2] > bounds[3] > 1.96
    # Verify exact 4D MVN continuation probability = 1 - alpha
    cov = np.array(
        [[math.sqrt(min(ti, tj) / max(ti, tj)) for tj in fracs] for ti in fracs],
        dtype=float,
    )
    cont_prob = float(
        multivariate_normal.cdf(
            np.array(bounds),
            mean=np.zeros(4),
            cov=cov,
            lower_limit=-np.array(bounds),
        )
    )
    type1_error = 1.0 - cont_prob
    assert math.isclose(type1_error, alpha, abs_tol=1e-4)
    assert math.isclose(obf_alpha_spending(1.0, alpha), alpha, abs_tol=1e-12)


def test_obf_rejects_missed_look_and_info_regression() -> None:
    # Missing planned look 5 when querying at look 10
    res_miss = obf_sequence(
        planned_looks=[5, 10, 15, 20],
        info_fractions=[0.25, 0.50, 0.75, 1.0],
        observed_by_look={10: (0.02, 0.00001)},
        as_of_look=10,
    )
    assert res_miss.valid is False
    assert "MISSED_PLANNED_LOOK" in res_miss.flags

    # Decreasing information (variance increases from look 5 to look 10)
    res_reg = obf_sequence(
        planned_looks=[5, 10, 15, 20],
        info_fractions=[0.25, 0.50, 0.75, 1.0],
        observed_by_look={5: (0.01, 0.00001), 10: (0.03, 0.00010)},
        as_of_look=10,
    )
    assert res_reg.valid is False
    assert "INFO_REGRESSION" in res_reg.flags


def test_bayes_posterior_positive_and_negative_directions() -> None:
    pos = normal_normal_posterior(0.02, 0.0001, direction=1, delta_min=0.0, prior_mean=0.0, prior_sd=0.1)
    assert pos.probability is not None and pos.probability > 0.95
    assert pos.ci_low is not None and pos.ci_high is not None and pos.ci_low < pos.post_mean < pos.ci_high

    neg = normal_normal_posterior(-0.02, 0.0001, direction=-1, delta_min=0.0, prior_mean=0.0, prior_sd=0.1)
    assert neg.probability is not None and math.isclose(neg.probability, pos.probability, rel_tol=1e-12)


def test_multiplicity_bh_holm_and_untestable_fill() -> None:
    # Untestable entry (None) conservatively filled with 1.0 inside m=4 adjustment, displayed as None
    res = adjust_pvalues([0.030, 0.001, 0.002, None])
    assert res.family_size == 4
    assert res.bh[3] is None and res.holm[3] is None
    assert res.bh[0] is not None and res.holm[0] is not None
    assert math.isclose(res.bh[0], 4 * 0.030 / 3.0, abs_tol=1e-12)
    assert math.isclose(res.holm[0], 2 * 0.030, abs_tol=1e-12)
    assert res.bh[0] <= 0.05 < res.holm[0]


def test_design_forward_reverse_and_validation() -> None:
    fwd = design_experiment(
        kind="binary", baseline=0.20, alpha=0.05, power=0.80, mde=0.01, daily_total=10000
    )
    q = float(norm.ppf(0.975) + norm.ppf(0.80))
    expected_n = math.ceil(2.0 * 0.20 * 0.80 * q * q / (0.01**2))
    assert fwd.n_per_arm == expected_n
    assert fwd.total == 2 * expected_n
    assert fwd.days == math.ceil(fwd.total / 10000.0)

    rev = design_experiment(
        kind="binary", baseline=0.20, alpha=0.05, power=0.80, n_per_arm=fwd.n_per_arm
    )
    assert rev.mde <= 0.01 + 1e-6 and rev.mde > 0.0099

    for bad_kwargs in (
        {"kind": "continuous", "sd": 0.0, "mde": 0.5},
        {"kind": "binary", "baseline": 0.2, "mde": 0.01, "n_per_arm": 1000},
        {"kind": "binary", "baseline": 0.2},
        {"kind": "binary", "baseline": 0.2, "mde": 0.01, "daily_total": 0},
        {"kind": "binary", "baseline": 1.0, "mde": 0.01},
        {"kind": "binary", "baseline": 0.2, "alpha": 0.6, "mde": 0.01},
    ):
        with pytest.raises(DomainValidationError):
            design_experiment(**bad_kwargs)  # type: ignore[arg-type]


def test_future_data_perturbation_never_leaks_to_earlier_look() -> None:
    payload = generate_demo_batch(seed=2026)
    repo_orig = InMemoryRepository("demo")
    repo_orig.load_batch(payload.batch, payload.checkpoints, payload.plans)

    # Perturb every checkpoint with look > 5 drastically!
    perturbed_cps = [
        CheckpointRecord(
            batch_id=cp.batch_id,
            experiment_id=cp.experiment_id,
            arm_id=cp.arm_id,
            metric_id=cp.metric_id,
            look=cp.look,
            time_since_start=cp.time_since_start,
            n_c=cp.n_c + 999_999 if cp.look > 5 else cp.n_c,
            n_t=cp.n_t + 1 if cp.look > 5 else cp.n_t,
            mean_c=cp.mean_c + 50.0 if cp.look > 5 else cp.mean_c,
            mean_t=cp.mean_t - 50.0 if cp.look > 5 else cp.mean_t,
            var_c=9999.0 if cp.look > 5 else cp.var_c,
            var_t=9999.0 if cp.look > 5 else cp.var_t,
        )
        for cp in payload.checkpoints
    ]
    repo_pert = InMemoryRepository("demo")
    repo_pert.load_batch(payload.batch, perturbed_cps, payload.plans)

    svc_orig = DecisionService(repo_orig)
    svc_pert = DecisionService(repo_pert)

    for plan_id, exp_id in (
        ("plan_demo_multi_01_v1", "demo_multi_01"),
        ("plan_demo_peek_msprt", "demo_peek_01"),
        ("plan_demo_seq_win_obf", "demo_seq_win"),
    ):
        req = AnalysisRequest(
            batch_id=DEMO_BATCH_ID,
            experiment_id=exp_id,
            arm_id="variant_1",
            metric_id="metric_1",
            plan_id=plan_id,
            version=1,
            as_of_look=5,
        )
        assert svc_orig.diagnose(req).model_dump() == svc_pert.diagnose(req).model_dump()


def test_policy_priority_order_and_review_only() -> None:
    d_block = decide_action(
        scope="prospective",
        method="fixed_welch",
        look=20,
        final_look=20,
        direction=1,
        delta_min=0.005,
        alpha=0.05,
        effect=0.05,
        p_holm=0.0001,
        p_av=None,
        z_stat=None,
        boundary=None,
        first_crossing=None,
        flags=["SRM_FAIL", "ZERO_VARIANCE_BOTH"],
    )
    assert d_block.action == "BLOCK"
    assert d_block.reason_code == "SRM_FAIL"

    d_retro = decide_action(
        scope="retrospective",
        method="fixed_welch",
        look=20,
        final_look=20,
        direction=1,
        delta_min=0.005,
        alpha=0.05,
        effect=0.05,
        p_holm=0.0001,
        p_av=None,
        z_stat=None,
        boundary=None,
        first_crossing=None,
        flags=[],
    )
    assert d_retro.action == "GO"
    assert d_retro.review_only is True
