"""Strict tool registry exposing only diagnose_experiment and plan_experiment."""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from typing import Any

from experiment_copilot import TOOL_VERSION
from experiment_copilot.api.schemas import AnalysisRequest, DesignRequest
from experiment_copilot.config import DomainValidationError
from experiment_copilot.decision.service import DecisionService

REGISTERED_TOOLS: tuple[str, ...] = ("diagnose_experiment", "plan_experiment")

DIAGNOSIS_UNITS: dict[str, str] = {
    "/look": "look",
    "/first_crossing": "look",
    "/effect": "effect",
    "/srm_p": "p_value",
    "/welch_p": "p_value",
    "/ci/low": "effect",
    "/ci/high": "effect",
    "/adjusted/bh": "p_value",
    "/adjusted/holm": "p_value",
    "/sequence/p_av": "p_value",
    "/sequence/z": "z_score",
    "/sequence/boundary": "boundary",
    "/bayes/probability": "probability",
    "/bayes/interval/low": "effect",
    "/bayes/interval/high": "effect",
}


def design_units_for(kind: str) -> dict[str, str]:
    mde_unit = "proportion_pp" if kind == "binary" else "effect"
    return {
        "/n_per_arm": "count",
        "/total": "count",
        "/mde": mde_unit,
        "/days": "days",
    }


@dataclass(frozen=True)
class ToolEnvelope:
    """Unified immutable tool execution envelope required by architecture_spec.md Section 5.4."""

    call_id: str
    trace_id: str
    tool_name: str
    input_hash: str
    snapshot: dict[str, Any]
    tool_version: str
    payload: dict[str, Any]
    units: dict[str, str]


def _canonical_hash(obj: dict[str, Any]) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def get_openai_tool_schemas() -> list[dict[str, Any]]:
    """Return OpenAI-compatible function-calling schemas for the two allowed tools."""
    return [
        {
            "type": "function",
            "function": {
                "name": "diagnose_experiment",
                "description": (
                    "Run deterministic SRM, Welch t-test, multiplicity (BH/Holm), "
                    "sequential (mSPRT/OBF), Bayesian posterior, and launch decision policy "
                    "on a pre-registered experiment plan."
                ),
                "parameters": AnalysisRequest.model_json_schema(),
            },
        },
        {
            "type": "function",
            "function": {
                "name": "plan_experiment",
                "description": (
                    "Run deterministic fixed-horizon power analysis to solve sample size n_per_arm "
                    "from absolute MDE or solve MDE from n_per_arm."
                ),
                "parameters": DesignRequest.model_json_schema(),
            },
        },
    ]


class ToolRegistry:
    """Validates tool arguments against confirmed user context and executes deterministic tools."""

    def __init__(self, service: DecisionService) -> None:
        self._service = service

    def execute(
        self,
        *,
        tool_name: str,
        arguments: dict[str, Any],
        trace_id: str,
        confirmed_analysis: AnalysisRequest | None = None,
        confirmed_design: DesignRequest | None = None,
    ) -> ToolEnvelope:
        if tool_name not in REGISTERED_TOOLS:
            raise DomainValidationError(f"Unregistered tool requested: {tool_name!r}.")

        call_id = f"call_{uuid.uuid4().hex[:12]}"

        if tool_name == "diagnose_experiment":
            if confirmed_analysis is None:
                raise DomainValidationError(
                    "diagnose_experiment requires confirmed AnalysisRequest context."
                )
            parsed = AnalysisRequest.model_validate(arguments)
            if parsed.model_dump() != confirmed_analysis.model_dump():
                raise DomainValidationError(
                    "Tool arguments do not match confirmed AnalysisRequest context."
                )
            diagnosis = self._service.diagnose(parsed)
            payload = diagnosis.model_dump(mode="json")
            snapshot = {
                "batch_id": parsed.batch_id,
                "experiment_id": parsed.experiment_id,
                "arm_id": parsed.arm_id,
                "metric_id": parsed.metric_id,
                "plan_id": parsed.plan_id,
                "version": parsed.version,
                "as_of_look": parsed.as_of_look,
            }
            return ToolEnvelope(
                call_id=call_id,
                trace_id=trace_id,
                tool_name=tool_name,
                input_hash=_canonical_hash(parsed.model_dump(mode="json")),
                snapshot=snapshot,
                tool_version=TOOL_VERSION,
                payload=payload,
                units=dict(DIAGNOSIS_UNITS),
            )

        # plan_experiment
        if confirmed_design is None:
            raise DomainValidationError("plan_experiment requires confirmed DesignRequest context.")
        parsed_design = DesignRequest.model_validate(arguments)
        if parsed_design.model_dump() != confirmed_design.model_dump():
            raise DomainValidationError(
                "Tool arguments do not match confirmed DesignRequest context."
            )
        result = self._service.design(parsed_design)
        payload = result.model_dump(mode="json")
        snapshot = {
            "kind": parsed_design.kind,
            "alpha": parsed_design.alpha,
            "power": parsed_design.power,
        }
        return ToolEnvelope(
            call_id=call_id,
            trace_id=trace_id,
            tool_name=tool_name,
            input_hash=_canonical_hash(parsed_design.model_dump(mode="json")),
            snapshot=snapshot,
            tool_version=TOOL_VERSION,
            payload=payload,
            units=design_units_for(parsed_design.kind),
        )
