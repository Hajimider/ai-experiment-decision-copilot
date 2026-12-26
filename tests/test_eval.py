"""Tests for the 96-case statistical AI Eval dataset, McNemar/Bootstrap inference, and portal export."""

from __future__ import annotations

import json
import math
from pathlib import Path

from scipy.stats import binomtest

from experiment_copilot.config import project_root
from experiment_copilot.data.demo import generate_demo_batch
from experiment_copilot.data.repository import InMemoryRepository
from experiment_copilot.evaluation.paired import (
    evaluate_paired_metric,
    exact_mcnemar_p,
    stratified_bootstrap_ci,
)
from experiment_copilot.evaluation.run import run_evaluation
from experiment_copilot.portal.export import export_portal_snapshot


def test_96_case_distribution_and_independence() -> None:
    eval_dir = project_root() / "eval"
    cases = [json.loads(line) for line in (eval_dir / "cases.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    golds = [json.loads(line) for line in (eval_dir / "gold.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]

    assert len(cases) == 96
    assert len(golds) == 96
    assert len({c["case_id"] for c in cases}) == 96
    assert [c["case_id"] for c in cases] == [g["case_id"] for g in golds]

    counts: dict[str, int] = {}
    fixture_ids: list[str] = []
    for c in cases:
        counts[c["category"]] = counts.get(c["category"], 0) + 1
        if c["fixture_id"] is not None:
            fixture_ids.append(c["fixture_id"])
            assert (eval_dir / "fixtures" / f"{c['fixture_id']}.json").is_file()

    # Every diagnosis case has a unique independent fixture
    assert len(fixture_ids) == len(set(fixture_ids))
    assert counts == {
        "srm_trap": 20,
        "peeking_sequential": 20,
        "untestable_boundary": 16,
        "pre_experiment_design": 16,
        "endpoint_multiplicity": 16,
        "bayesian_auxiliary": 8,
    }


def test_exact_mcnemar_and_stratified_bootstrap() -> None:
    # Zero discordant pairs -> p = 1.0
    assert exact_mcnemar_p(0, 0) == 1.0
    # Discordant pairs match scipy.stats.binomtest
    p_12 = exact_mcnemar_p(2, 14)
    assert math.isclose(p_12, float(binomtest(2, 16, 0.5, alternative="two-sided").pvalue), rel_tol=1e-12)

    cats = ["c1"] * 10 + ["c2"] * 10
    sc_a = [1, 0, 1, 0, 1, 0, 0, 0, 1, 0] + [1, 1, 0, 0, 0, 1, 0, 0, 0, 1]
    sc_b = [1, 1, 1, 1, 1, 1, 1, 0, 1, 1] + [1, 1, 1, 1, 1, 1, 1, 1, 0, 1]

    ci1 = stratified_bootstrap_ci(cats, sc_a, sc_b, seed=2026, n_resamples=2000)
    ci2 = stratified_bootstrap_ci(cats, sc_a, sc_b, seed=2026, n_resamples=2000)
    assert ci1 == ci2  # Exact deterministic reproducibility
    assert ci1[2] is not None and ci1[2][0] > 0.0

    # Empty denominator returns null metrics cleanly
    empty = evaluate_paired_metric(categories=["c1", "c2"], scores_a=[None, None], scores_b=[None, None])
    assert empty.n == 0 and empty.rate_a is None and empty.rate_b is None and empty.ci_delta_pp is None


def test_offline_96_case_eval_and_portal_export(tmp_path: Path) -> None:
    eval_out = tmp_path / "eval"
    summary = run_evaluation(
        mode="offline",
        output_root=eval_out,
        run_id="test_offline_96",
        n_resamples=2000,
    )

    # All 5 contract artifacts generated
    for fname in ("manifest.json", "predictions.jsonl", "paired_scores.csv", "metrics.json", "failures.csv"):
        assert (summary.run_dir / fname).is_file()

    assert summary.failure_count == 0
    assert summary.metrics["decision_accuracy"]["n"] == 96
    assert summary.metrics["decision_accuracy"]["rate_b"] == 1.0
    assert summary.metrics["decision_accuracy"]["status"] == "not_run"  # No fake LLM baseline!
    assert summary.metrics["gate_recall"]["rate_b"] == 1.0
    assert summary.metrics["false_block_rate"]["rate_b"] == 0.0
    assert summary.metrics["numeric_zero_hallucination"]["rate_b"] == 1.0
    assert summary.metrics["evidence_chain_pass_rate"]["rate_b"] == 1.0

    # Test paired replay using a synthetic frozen baseline file
    baseline_path = tmp_path / "frozen_baseline_a.jsonl"
    preds_b = [
        json.loads(line)
        for line in (summary.run_dir / "predictions.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    frozen_a = []
    for idx, row in enumerate(preds_b):
        cloned = dict(row)
        cloned["system"] = "A"
        if idx % 3 == 0:
            cloned["action"] = "GO"
            cloned["reason_code"] = "WRONG_REASON"
            cloned["claims"] = {}
        frozen_a.append(cloned)
    baseline_path.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in frozen_a) + "\n",
        encoding="utf-8",
    )

    paired_summary = run_evaluation(
        mode="offline",
        output_root=eval_out,
        baseline_file=baseline_path,
        run_id="test_paired_96",
        n_resamples=2000,
    )
    da = paired_summary.metrics["decision_accuracy"]
    assert da["status"] == "completed"
    assert da["delta_pp"] is not None and da["delta_pp"] > 0.0
    assert da["mcnemar_p"] is not None and da["mcnemar_p"] < 0.001

    # Verify portal snapshot export
    payload = generate_demo_batch(seed=2026)
    repo = InMemoryRepository("demo")
    repo.load_batch(payload.batch, payload.checkpoints, payload.plans)
    snap_path = tmp_path / "portal_snapshot.json"
    snap = export_portal_snapshot(
        repo,
        output_path=snap_path,
        eval_output_dir=eval_out,
    )
    assert snap_path.is_file()
    assert (tmp_path / "latest_portal_payload.json").is_file()
    for key in (
        "metadata",
        "experiments",
        "arm_srm_inventory",
        "decisions",
        "featured_series",
        "design_grid",
        "eval_summary",
        "sample_decision_cards",
    ):
        assert key in snap
    assert len(snap["sample_decision_cards"]) >= 5
