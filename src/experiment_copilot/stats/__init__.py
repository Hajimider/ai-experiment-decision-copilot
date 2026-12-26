"""Pure deterministic statistical engine (no database or LLM dependencies)."""

from experiment_copilot.stats.bayes import BayesResult, normal_normal_posterior
from experiment_copilot.stats.design import DesignOutput, design_experiment
from experiment_copilot.stats.msprt import MsprtPoint, MsprtResult, msprt_sequence
from experiment_copilot.stats.multiplicity import MultiplicityResult, adjust_pvalues
from experiment_copilot.stats.obf import (
    ObfPoint,
    ObfResult,
    compute_obf_boundaries,
    obf_alpha_spending,
    obf_sequence,
)
from experiment_copilot.stats.srm import (
    ArmSrmSummary,
    SrmResult,
    check_srm,
    evaluate_arm_srm_inventory,
)
from experiment_copilot.stats.welch import WelchResult, welch_test

__all__ = [
    "ArmSrmSummary",
    "BayesResult",
    "DesignOutput",
    "MsprtPoint",
    "MsprtResult",
    "MultiplicityResult",
    "ObfPoint",
    "ObfResult",
    "SrmResult",
    "WelchResult",
    "adjust_pvalues",
    "check_srm",
    "compute_obf_boundaries",
    "design_experiment",
    "evaluate_arm_srm_inventory",
    "msprt_sequence",
    "normal_normal_posterior",
    "obf_alpha_spending",
    "obf_sequence",
    "welch_test",
]
