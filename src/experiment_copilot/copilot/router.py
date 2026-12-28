"""Offline deterministic router and online OpenAI-compatible Tool Calling orchestrator."""

from __future__ import annotations

import json
import time
import uuid
from typing import Any

from experiment_copilot import TOOL_VERSION
from experiment_copilot.api.schemas import (
    CopilotRequest,
    Evidence,
    GoNoGoDecisionCard,
)
from experiment_copilot.config import (
    AppConfig,
    EvidenceVerificationError,
    UpstreamUnavailableError,
)
from experiment_copilot.copilot.evidence import (
    EvidenceVerifier,
    build_verified_evidence,
    required_evidence_paths,
    resolve_json_pointer,
)
from experiment_copilot.copilot.render import (
    render_clarify_summary,
    render_decision_summary,
    render_warnings,
)
from experiment_copilot.copilot.tools import (
    ToolEnvelope,
    ToolRegistry,
    get_openai_tool_schemas,
)
from experiment_copilot.data.repository import DecisionAuditRecord, ExperimentRepository
from experiment_copilot.decision.service import DecisionService

_DESIGN_KEYWORDS: tuple[str, ...] = (
    "样本量",
    "需要多少",
    "跑几天",
    "实验设计",
    "实验前",
    "规划",
    "mde",
    "power",
    "功效",
    "sample size",
    "design",
)


def _infer_offline_tool(req: CopilotRequest) -> str | None:
    if req.analysis is not None:
        return "diagnose_experiment"
    if req.design is not None:
        return "plan_experiment"
    q_lower = req.question.lower()
    if any(kw in q_lower for kw in _DESIGN_KEYWORDS):
        return "plan_experiment"
    return "diagnose_experiment"


class CopilotOrchestrator:
    """Coordinates offline deterministic routing and online OpenAI Tool Calling with strict verification."""

    def __init__(
        self,
        service: DecisionService,
        repo: ExperimentRepository,
        config: AppConfig | None = None,
    ) -> None:
        self._service = service
        self._repo = repo
        self._config = config or AppConfig.from_env()
        self._tools = ToolRegistry(service)
        self._verifier = EvidenceVerifier()

    def decide(
        self,
        req: CopilotRequest,
        *,
        tampered_evidence_override: list[Evidence] | None = None,
    ) -> GoNoGoDecisionCard:
        """Process a Copilot decision request with full evidence verification and audit logging."""
        trace_id = f"tr_{uuid.uuid4().hex[:16]}"

        # Handle missing structured context -> CLARIFY (never enters launch decision)
        if req.analysis is None and req.design is None:
            intended = _infer_offline_tool(req)
            missing = (
                ["design (kind, baseline/sd, alpha, power, mde 或 n_per_arm)"]
                if intended == "plan_experiment"
                else ["analysis (batch_id, experiment_id, arm_id, metric_id, plan_id, version, as_of_look)"]
            )
            card = GoNoGoDecisionCard(
                trace_id=trace_id,
                mode=req.mode,
                scope="clarification",
                action="CLARIFY",
                reason_code="MISSING_CONTEXT",
                review_only=True,
                summary=render_clarify_summary(missing),
                evidence=[],
                warnings=[f"缺失上下文字段：{', '.join(missing)}"],
            )
            self._repo.record_decision_audit(
                DecisionAuditRecord(
                    trace_id=trace_id,
                    batch_id=None,
                    plan_id=None,
                    plan_version=None,
                    as_of_look=None,
                    tool_version=TOOL_VERSION,
                    mode=req.mode,
                    evidence_digest="clarify_no_evidence",
                    action=card.action,
                    reason_code=card.reason_code,
                    review_only=True,
                    status="ACCEPTED",
                    detail={"missing": missing},
                )
            )
            return card

        if req.mode == "offline":
            envelope, selected_paths, proposed_reason_override = self._run_offline(req, trace_id)
        else:
            envelope, selected_paths, proposed_reason_override = self._run_online(req, trace_id)

        envelopes = {envelope.call_id: envelope}

        # Build verified evidence array (or accept injected override for negative testing)
        try:
            evidence = (
                tampered_evidence_override
                if tampered_evidence_override is not None
                else build_verified_evidence(envelope, paths=selected_paths)
            )
            payload = envelope.payload
            if envelope.tool_name == "diagnose_experiment":
                action = str(payload["action"])
                reason_code = (
                    proposed_reason_override
                    if proposed_reason_override is not None
                    else str(payload["reason_code"])
                )
                scope = str(payload["scope"])
                review_only = bool(payload["review_only"])
            else:
                action = "PLAN"
                reason_code = (
                    proposed_reason_override
                    if proposed_reason_override is not None
                    else "DESIGN_COMPUTED"
                )
                scope = "design"
                review_only = False

            digest = self._verifier.verify_card(
                envelopes=envelopes,
                primary_envelope=envelope,
                proposed_action=action,
                proposed_reason_code=reason_code,
                proposed_scope=scope,
                proposed_review_only=review_only,
                evidence=evidence,
            )
        except EvidenceVerificationError as exc:
            self._repo.record_decision_audit(
                DecisionAuditRecord(
                    trace_id=trace_id,
                    batch_id=req.analysis.batch_id if req.analysis else None,
                    plan_id=req.analysis.plan_id if req.analysis else None,
                    plan_version=req.analysis.version if req.analysis else None,
                    as_of_look=req.analysis.as_of_look if req.analysis else None,
                    tool_version=TOOL_VERSION,
                    mode=req.mode,
                    evidence_digest="verification_failed",
                    action="REJECTED",
                    reason_code=exc.code,
                    review_only=True,
                    status="REJECTED",
                    detail={"error": exc.message},
                )
            )
            raise

        summary = render_decision_summary(envelope=envelope, evidence=evidence)
        warnings = render_warnings(envelope)
        card = GoNoGoDecisionCard(
            trace_id=trace_id,
            mode=req.mode,
            scope=scope,  # type: ignore[arg-type]
            action=action,  # type: ignore[arg-type]
            reason_code=reason_code,
            review_only=review_only,
            summary=summary,
            evidence=evidence,
            warnings=warnings,
        )

        self._repo.record_decision_audit(
            DecisionAuditRecord(
                trace_id=trace_id,
                batch_id=req.analysis.batch_id if req.analysis else None,
                plan_id=req.analysis.plan_id if req.analysis else None,
                plan_version=req.analysis.version if req.analysis else None,
                as_of_look=req.analysis.as_of_look if req.analysis else None,
                tool_version=TOOL_VERSION,
                mode=req.mode,
                evidence_digest=digest,
                action=card.action,
                reason_code=card.reason_code,
                review_only=card.review_only,
                status="ACCEPTED",
                detail={"call_id": envelope.call_id, "tool_name": envelope.tool_name},
            )
        )
        return card

    def _run_offline(
        self, req: CopilotRequest, trace_id: str
    ) -> tuple[ToolEnvelope, tuple[str, ...], str | None]:
        tool_name = _infer_offline_tool(req)
        if tool_name == "diagnose_experiment" and req.analysis is not None:
            env = self._tools.execute(
                tool_name="diagnose_experiment",
                arguments=req.analysis.model_dump(mode="json"),
                trace_id=trace_id,
                confirmed_analysis=req.analysis,
            )
        elif tool_name == "plan_experiment" and req.design is not None:
            env = self._tools.execute(
                tool_name="plan_experiment",
                arguments=req.design.model_dump(mode="json"),
                trace_id=trace_id,
                confirmed_design=req.design,
            )
        else:
            raise EvidenceVerificationError("Offline router could not match tool to context.")
        return env, required_evidence_paths(env), None

    def _run_online(
        self, req: CopilotRequest, trace_id: str
    ) -> tuple[ToolEnvelope, tuple[str, ...], str]:
        """Execute online OpenAI-compatible Tool Calling; fails explicitly with 503 if unavailable."""
        if not self._config.ai_api_key:
            raise UpstreamUnavailableError(
                "Online mode requires AI_API_KEY; refusing to silently fall back to offline mode."
            )
        try:
            from openai import OpenAI
        except ImportError as exc:
            raise UpstreamUnavailableError("openai package is not installed.") from exc

        client = OpenAI(
            api_key=self._config.ai_api_key,
            base_url=self._config.ai_base_url,
            timeout=60.0,
        )
        context_payload: dict[str, Any] = (
            {"analysis": req.analysis.model_dump(mode="json")}
            if req.analysis is not None
            else {"design": req.design.model_dump(mode="json")}  # type: ignore[union-attr]
        )
        system_prompt = (
            "你是严谨的 A/B 实验决策路由助手。你绝不允许自己计算任何统计量。\n"
            "步骤 1：根据 confirmed_context 调用已注册工具 diagnose_experiment 或 plan_experiment，"
            "参数必须与 confirmed_context 逐字段一致（不要增删或篡改数值）。\n"
            "步骤 2：收到工具返回后，仅输出 JSON 对象："
            '{"reason_code": "...", "evidence_paths": ["/..."]}。\n'
            "规则：\n"
            "- reason_code：diagnose_experiment 必须与 payload.reason_code 完全一致；"
            'plan_experiment 必须为 "DESIGN_COMPUTED"。\n'
            "- evidence_paths：仅可从工具返回的 non_null_paths 中选择，严禁包含值为 null 的路径：\n"
            "  * plan_experiment：必须包含 /n_per_arm、/total、/mde，以及 /days（若在 non_null_paths 中）。\n"
            "  * diagnose_experiment 且 action=='BLOCK'：必须包含 /look；"
            "若 reason_code=='SRM_FAIL' 且 /srm_p 在 non_null_paths 中，也必须包含 /srm_p。\n"
            "  * diagnose_experiment 且 action!='BLOCK'：包含 non_null_paths 中的 "
            "/look、/srm_p、/effect、/ci/low、/ci/high、/bayes/probability，并按 method 包含：\n"
            "    - fixed_welch：/welch_p、/adjusted/holm、/adjusted/bh\n"
            "    - msprt：/sequence/p_av、/first_crossing（若非空）\n"
            "    - obf：/sequence/z、/sequence/boundary、/first_crossing（若非空）"
        )
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": json.dumps(
                    {"question": req.question, "confirmed_context": context_payload},
                    ensure_ascii=False,
                ),
            },
        ]

        first_resp = None
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                first_resp = client.chat.completions.create(
                    model=self._config.ai_model,
                    temperature=0.0,
                    messages=messages,  # type: ignore[arg-type]
                    tools=get_openai_tool_schemas(),  # type: ignore[arg-type]
                    tool_choice="required",
                )
                break
            except Exception as exc:
                last_exc = exc
                if attempt < 2:
                    time.sleep(1.5 * (attempt + 1))
        if first_resp is None:
            raise UpstreamUnavailableError(
                f"Online LLM tool-routing call failed: {last_exc}"
            ) from last_exc

        msg = first_resp.choices[0].message
        if not msg.tool_calls:
            raise UpstreamUnavailableError("Online LLM did not emit a required tool call.")

        tool_call = msg.tool_calls[0]
        tool_name = tool_call.function.name
        try:
            parsed_args = json.loads(tool_call.function.arguments or "{}")
        except json.JSONDecodeError as exc:
            raise EvidenceVerificationError(f"Malformed tool arguments JSON: {exc}") from exc

        envelope = self._tools.execute(
            tool_name=tool_name,
            arguments=parsed_args,
            trace_id=trace_id,
            confirmed_analysis=req.analysis,
            confirmed_design=req.design,
        )

        # Only advertise registered paths that resolve to non-null values in payload
        non_null_paths: list[str] = []
        for path in sorted(envelope.units.keys()):
            try:
                if resolve_json_pointer(envelope.payload, path) is not None:
                    non_null_paths.append(path)
            except EvidenceVerificationError:
                continue

        # Second turn: let model choose reason_code and evidence_paths from authoritative tool output
        messages.append(msg.model_dump(exclude_none=True))
        messages.append(
            {
                "role": "tool",
                "tool_call_id": tool_call.id,
                "content": json.dumps(
                    {
                        "call_id": envelope.call_id,
                        "payload": envelope.payload,
                        "non_null_paths": non_null_paths,
                    },
                    ensure_ascii=False,
                ),
            }
        )
        second_resp = None
        last_exc = None
        for attempt in range(3):
            try:
                second_resp = client.chat.completions.create(
                    model=self._config.ai_model,
                    temperature=0.0,
                    messages=messages,  # type: ignore[arg-type]
                    response_format={"type": "json_object"},
                )
                break
            except Exception as exc:
                last_exc = exc
                if attempt < 2:
                    time.sleep(1.5 * (attempt + 1))
        if second_resp is None:
            raise UpstreamUnavailableError(
                f"Online LLM evidence-selection turn failed: {last_exc}"
            ) from last_exc

        try:
            content = second_resp.choices[0].message.content or "{}"
            model_json = json.loads(content)
        except Exception as exc:
            raise EvidenceVerificationError(
                f"Online LLM returned malformed JSON in evidence-selection turn: {exc}"
            ) from exc

        proposed_paths = model_json.get("evidence_paths")
        if not isinstance(proposed_paths, list) or not all(
            isinstance(p, str) for p in proposed_paths
        ):
            raise EvidenceVerificationError("Online LLM returned invalid 'evidence_paths'.")

        proposed_reason = model_json.get("reason_code")
        if not isinstance(proposed_reason, str) or not proposed_reason.strip():
            raise EvidenceVerificationError("Online LLM returned invalid 'reason_code'.")

        return envelope, tuple(dict.fromkeys(proposed_paths)), proposed_reason.strip()
