"""Statistically-driven 96-case AI evaluation harness with exact McNemar and stratified Bootstrap."""

from experiment_copilot.evaluation.paired import (
    PairedMetricSummary,
    evaluate_paired_metric,
    exact_mcnemar_p,
    stratified_bootstrap_ci,
)
from experiment_copilot.evaluation.run import EvalSummary, run_evaluation

__all__ = [
    "EvalSummary",
    "PairedMetricSummary",
    "evaluate_paired_metric",
    "exact_mcnemar_p",
    "run_evaluation",
    "stratified_bootstrap_ci",
]
