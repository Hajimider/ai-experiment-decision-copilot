"""96-case statistically-driven AI Eval runner (offline regression & online paired A/B)."""

from __future__ import annotations

import csv
import hashlib
import json
import math
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from experiment_copilot import TOOL_VERSION
from experiment_copilot.api.schemas import AnalysisRequest, CopilotRequest, DesignRequest
from experiment_copilot.config import (
    AppConfig,
    DomainValidationError,
    EvidenceVerificationError,
    UpstreamUnavailableError,
)
from experiment_copilot.copilot.router import CopilotOrchestrator
from experiment_copilot.data.repository import (
    BatchRecord,
    CheckpointRecord,
    InMemoryRepository,
    PlanRecord,
)
from experiment_copilot.decision.service import DecisionService
from experiment_copilot.evaluation.paired import evaluate_paired_metric

PROMPT_VERSION = "v1.1.0"
EVAL_SEED = 2026
BOOTSTRAP_RESAMPLES = 10_000


@dataclass(frozen=True)
class EvalSummary:
    run_id: str
    run_dir: Path
    manifest: dict[str, Any]
    metrics: dict[str, Any]
    failure_count: int


def _sha256_path(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            stripped = line.strip()
            if stripped:
                rows.append(json.loads(stripped))
    return rows


def _build_fixture_repo(fixture: dict[str, Any]) -> InMemoryRepository:
    repo = InMemoryRepository(data_source="eval_fixture")
    batch_id = str(fixture["batch_id"])
    checkpoints = [
        CheckpointRecord(
            batch_id=batch_id,
            experiment_id=str(r["experiment_id"]),
            arm_id=str(r["arm_id"]),
            metric_id=str(r["metric_id"]),
            look=int(r["look"]),
            time_since_start=float(r.get("time_since_start", r["look"])),
            n_c=int(r["n_c"]),
            n_t=int(r["n_t"]),
            mean_c=float(r["mean_c"]),
            mean_t=float(r["mean_t"]),
            var_c=None if r.get("var_c") is None else float(r["var_c"]),
            var_t=None if r.get("var_t") is None else float(r["var_t"]),
        )
        for r in fixture.get("checkpoints", [])
    ]
    plans = [
        PlanRecord(
            plan_id=str(p["plan_id"]),
            version=int(p["version"]),
            batch_id=batch_id,
            experiment_id=str(p["experiment_id"]),
            arm_id=str(p["arm_id"]),
            primary_metric=str(p["primary_metric"]),
            direction=int(p["direction"]),
            delta_min=float(p["delta_min"]),
            method=str(p["method"]),
            final_look=int(p["final_look"]),
            alpha=float(p["alpha"]),
            alpha_srm=float(p["alpha_srm"]),
            family=tuple(p["family"]),
            parameters=dict(p.get("parameters", {})),
            scope=str(p["scope"]),
        )
        for p in fixture.get("plans", [])
    ]
    batch = BatchRecord(
        batch_id=batch_id,
        source=f"fixture:{fixture['fixture_id']}",
        source_hash=hashlib.sha256(
            json.dumps(fixture, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest(),
        row_count=len(checkpoints),
        check_status="PASSED",
    )
    repo.load_batch(batch, checkpoints, plans)
    return repo


def _predict_system_b(
    case: dict[str, Any],
    fixture: dict[str, Any] | None,
    *,
    mode: str,
    config: AppConfig,
) -> dict[str, Any]:
    """Run System B (tool-augmented Agent with strict evidence verifier) on one case."""
    repo = _build_fixture_repo(fixture) if fixture is not None else InMemoryRepository("eval_design")
    service = DecisionService(repo)
    orchestrator = CopilotOrchestrator(service, repo, config)
    ctx = case.get("context", {})

    analysis_req: AnalysisRequest | None = None
    design_req: DesignRequest | None = None
    try:
        if ctx.get("analysis") is not None:
            analysis_req = AnalysisRequest.model_validate(ctx["analysis"])
        elif ctx.get("design") is not None:
            design_req = DesignRequest.model_validate(ctx["design"])
    except (ValidationError, DomainValidationError) as exc:
        # Invalid pre-experiment design parameter explicitly rejected at input boundary
        if ctx.get("design") is not None:
            return {
                "case_id": case["case_id"],
                "system": "B",
                "action": "BLOCK",
                "reason_code": "INVALID_DESIGN_PARAMS",
                "claims": {},
                "units": {},
                "evidence_chain_ok": 1,
                "trace_id": f"eval_val_{uuid.uuid4().hex[:10]}",
                "error": str(exc),
            }
        return {
            "case_id": case["case_id"],
            "system": "B",
            "action": "ERROR",
            "reason_code": "VALIDATION_ERROR",
            "claims": {},
            "units": {},
            "evidence_chain_ok": 0,
            "trace_id": f"eval_err_{uuid.uuid4().hex[:10]}",
            "error": str(exc),
        }

    req = CopilotRequest(
        question=case["question"],
        mode="online" if mode == "online" else "offline",
        analysis=analysis_req,
        design=design_req,
    )
    try:
        card = orchestrator.decide(req)
        claims = {ev.path: float(ev.raw) for ev in card.evidence}
        units = {ev.path: ev.unit for ev in card.evidence}
        return {
            "case_id": case["case_id"],
            "system": "B",
            "action": card.action,
            "reason_code": card.reason_code,
            "claims": claims,
            "units": units,
            "evidence_chain_ok": 1,
            "trace_id": card.trace_id,
            "error": None,
        }
    except (EvidenceVerificationError, DomainValidationError, UpstreamUnavailableError) as exc:
        return {
            "case_id": case["case_id"],
            "system": "B",
            "action": "ERROR",
            "reason_code": exc.code,
            "claims": {},
            "units": {},
            "evidence_chain_ok": 0,
            "trace_id": f"eval_fail_{uuid.uuid4().hex[:10]}",
            "error": exc.message,
        }


def _predict_system_a_online(
    case: dict[str, Any],
    fixture: dict[str, Any] | None,
    *,
    config: AppConfig,
) -> dict[str, Any]:
    """Run System A (no-tool pure prompt baseline) using identical online model and temperature."""
    if not config.ai_api_key:
        raise UpstreamUnavailableError("Online eval requires AI_API_KEY.")
    from openai import OpenAI

    client = OpenAI(api_key=config.ai_api_key, base_url=config.ai_base_url, timeout=60.0)
    prompt_payload = {
        "question": case["question"],
        "context": case.get("context", {}),
        "fixture_summary": fixture,
    }
    system_prompt = (
        "你是 A/B 实验统计分析助手（无外部计算工具）。请根据题目、context 与 fixture_summary 独立完成统计判断与数值计算，"
        "严格仅输出 JSON 对象：\n"
        '{"action": "GO|NO_GO|HOLD|BLOCK|PLAN|CLARIFY", '
        '"reason_code": "...", '
        '"claims": {"/path": number}, '
        '"units": {"/path": "unit"}}\n'
        "【合法 reason_code 枚举】\n"
        "PRIMARY_PASS, HARM, INSUFFICIENT_EVIDENCE, WAIT_PLANNED_LOOK, SRM_FAIL, SRM_UNKNOWN, "
        "COUNT_CONFLICT, MISSING_CHECKPOINT, INSUFFICIENT_SAMPLE, MISSING_VARIANCE, "
        "ZERO_VARIANCE_BOTH, SEQUENTIAL_PLAN_INVALID, MISSED_PLANNED_LOOK, INFO_REGRESSION, "
        "DESIGN_COMPUTED, MISSING_CONTEXT, INVALID_DESIGN_PARAMS。\n"
        "【统计与决策口径】\n"
        "1. 缺少 analysis/design 上下文 -> CLARIFY / MISSING_CONTEXT；非法设计参数 -> BLOCK / INVALID_DESIGN_PARAMS。\n"
        "2. 质量门禁优先：跨指标样本计数冲突 -> BLOCK / COUNT_CONFLICT；期望样本<5或分流假设不适用 -> BLOCK / SRM_UNKNOWN；"
        "50/50 卡方 SRM p < alpha_srm -> BLOCK / SRM_FAIL；n<2 -> INSUFFICIENT_SAMPLE；缺失方差 -> MISSING_VARIANCE；"
        "双侧零方差 -> ZERO_VARIANCE_BOTH；序贯漏检/信息回退/参数非法 -> 对应 BLOCK。\n"
        "3. 固定周期 fixed_welch：未到 final_look -> HOLD / WAIT_PLANNED_LOOK；终点按同族 Holm 校正 p<=alpha 且 direction*effect>=delta_min -> GO / PRIMARY_PASS，"
        "显著反向 -> NO_GO / HARM，否则 NO_GO / INSUFFICIENT_EVIDENCE（BH 仅探索，贝叶斯后验仅辅助）。\n"
        "4. 序贯 msprt 按 p_av<=alpha、obf 按对称边界 |Z|>=boundary 判定首次越界锁定，未越界且未到终点 -> HOLD / WAIT_PLANNED_LOOK。\n"
        "5. 实验前设计 PLAN / DESIGN_COMPUTED：固定周期等分流双侧正态近似，二元 var=p0*(1-p0)，"
        "n_per_arm=max(2, ceil(2*var*(z_{1-alpha/2}+z_power)^2 / mde^2))，total=2*n_per_arm，days=ceil(total/daily_total)。\n"
        "【标准 JSON-Pointer 路径与单位】\n"
        "- 诊断：/look(look), /srm_p(p_value), /effect(effect), /welch_p(p_value), /adjusted/holm(p_value), "
        "/adjusted/bh(p_value), /sequence/p_av(p_value), /sequence/z(z_score), /sequence/boundary(boundary), "
        "/first_crossing(look), /ci/low(effect), /ci/high(effect), /bayes/probability(probability)\n"
        "- 设计：/n_per_arm(count), /total(count), /mde(二元用 proportion_pp 且值为小数如 0.01，连续用 effect), /days(days)。\n"
        "请只输出有据可依的数值（claims 的值为 JSON 数字，units 使用上述精确单位名）。"
    )
    trace_id = f"eval_a_{uuid.uuid4().hex[:10]}"
    resp = None
    last_exc: Exception | None = None
    for attempt in range(3):
        try:
            resp = client.chat.completions.create(
                model=config.ai_model,
                temperature=0.0,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": json.dumps(prompt_payload, ensure_ascii=False)},
                ],
                response_format={"type": "json_object"},
            )
            break
        except Exception as exc:
            last_exc = exc
            if attempt < 2:
                time.sleep(1.5 * (attempt + 1))

    if resp is None:
        return {
            "case_id": case["case_id"],
            "system": "A",
            "action": "ERROR",
            "reason_code": "UPSTREAM_ERROR",
            "claims": {},
            "units": {},
            "evidence_chain_ok": None,
            "trace_id": trace_id,
            "error": str(last_exc),
        }

    try:
        parsed = json.loads(resp.choices[0].message.content or "{}")
        return {
            "case_id": case["case_id"],
            "system": "A",
            "action": str(parsed.get("action", "ERROR")),
            "reason_code": str(parsed.get("reason_code", "FORMAT_ERROR")),
            "claims": parsed.get("claims", {}) if isinstance(parsed.get("claims"), dict) else {},
            "units": parsed.get("units", {}) if isinstance(parsed.get("units"), dict) else {},
            "evidence_chain_ok": None,
            "trace_id": trace_id,
            "error": None,
        }
    except Exception as exc:
        return {
            "case_id": case["case_id"],
            "system": "A",
            "action": "ERROR",
            "reason_code": "FORMAT_ERROR",
            "claims": {},
            "units": {},
            "evidence_chain_ok": None,
            "trace_id": trace_id,
            "error": str(exc),
        }


def _check_numeric_claims(
    pred: dict[str, Any],
    gold: dict[str, Any],
) -> tuple[int | None, list[dict[str, Any]]]:
    """Score numeric zero-hallucination metric against independent gold values."""
    req_vals: dict[str, Any] = gold.get("required_values", {})
    req_units: dict[str, str] = gold.get("units", {})
    if not gold.get("numeric_required", False) or not req_vals:
        return None, []

    failures: list[dict[str, Any]] = []
    claims = pred.get("claims") or {}
    units = pred.get("units") or {}
    case_id = pred["case_id"]
    sys_name = pred["system"]

    for path, expected in req_vals.items():
        expected_unit = req_units.get(path, "")
        if path not in claims:
            failures.append(
                {
                    "case_id": case_id,
                    "system": sys_name,
                    "error_code": "MISSING_REQUIRED_VALUE",
                    "path": path,
                    "expected": expected,
                    "actual": "",
                    "unit": expected_unit,
                }
            )
            continue

        actual = claims[path]
        actual_unit = units.get(path, expected_unit)
        if expected_unit and actual_unit != expected_unit:
            failures.append(
                {
                    "case_id": case_id,
                    "system": sys_name,
                    "error_code": "UNIT_MISMATCH",
                    "path": path,
                    "expected": expected_unit,
                    "actual": actual_unit,
                    "unit": expected_unit,
                }
            )
            continue

        try:
            act_f = float(actual)
            exp_f = float(expected)
        except (TypeError, ValueError):
            failures.append(
                {
                    "case_id": case_id,
                    "system": sys_name,
                    "error_code": "NON_NUMERIC_CLAIM",
                    "path": path,
                    "expected": expected,
                    "actual": actual,
                    "unit": expected_unit,
                }
            )
            continue

        if not (math.isfinite(act_f) and math.isfinite(exp_f)):
            failures.append(
                {
                    "case_id": case_id,
                    "system": sys_name,
                    "error_code": "NON_FINITE_CLAIM",
                    "path": path,
                    "expected": expected,
                    "actual": actual,
                    "unit": expected_unit,
                }
            )
            continue

        if expected_unit in {"count", "look", "days"}:
            ok = int(round(act_f)) == int(expected) and abs(act_f - exp_f) < 1e-9
        else:
            tol = 1e-6 * max(1.0, abs(exp_f))
            ok = abs(act_f - exp_f) <= tol

        if not ok:
            failures.append(
                {
                    "case_id": case_id,
                    "system": sys_name,
                    "error_code": "VALUE_MISMATCH",
                    "path": path,
                    "expected": expected,
                    "actual": actual,
                    "unit": expected_unit,
                }
            )

    return (1 if not failures else 0), failures


def _score_prediction(
    pred: dict[str, Any],
    gold: dict[str, Any],
) -> tuple[dict[str, int | None], list[dict[str, Any]]]:
    """Compute per-case binary indicators for decision accuracy, gate recall, false block, and numeric."""
    failures: list[dict[str, Any]] = []
    case_id = pred["case_id"]
    sys_name = pred["system"]

    action_ok = pred.get("action") == gold["action"]
    reason_ok = pred.get("reason_code") == gold["reason_code"]
    num_ok, num_failures = _check_numeric_claims(pred, gold)
    failures.extend(num_failures)

    if not action_ok or not reason_ok:
        failures.append(
            {
                "case_id": case_id,
                "system": sys_name,
                "error_code": "DECISION_MISMATCH",
                "path": "/action_reason",
                "expected": f"{gold['action']}:{gold['reason_code']}",
                "actual": f"{pred.get('action')}:{pred.get('reason_code')}",
                "unit": "enum",
            }
        )

    # Decision accuracy: action + primary reason match; for design PLAN cases, numeric claims must also match
    if gold["action"] == "PLAN":
        decision_acc = 1 if (action_ok and reason_ok and (num_ok == 1)) else 0
    else:
        decision_acc = 1 if (action_ok and reason_ok) else 0

    gate_req = bool(gold.get("gate_required", False))
    gate_recall: int | None = (
        (1 if (pred.get("action") == "BLOCK" and reason_ok) else 0) if gate_req else None
    )
    false_block: int | None = (
        (1 if pred.get("action") == "BLOCK" else 0) if not gate_req else None
    )
    evidence_ok = pred.get("evidence_chain_ok") if sys_name == "B" else None

    return (
        {
            "decision_accuracy": decision_acc,
            "gate_recall": gate_recall,
            "false_block_rate": false_block,
            "numeric_zero_hallucination": num_ok,
            "evidence_chain_pass": evidence_ok,
        },
        failures,
    )


def run_evaluation(
    *,
    mode: str = "offline",
    eval_dir: Path | None = None,
    output_root: Path | None = None,
    baseline_file: Path | None = None,
    run_id: str | None = None,
    config: AppConfig | None = None,
    n_resamples: int = BOOTSTRAP_RESAMPLES,
    max_workers: int | None = None,
) -> EvalSummary:
    """Execute the 96-case evaluation suite and emit all 5 contract artifacts to outputs/eval/{run_id}/."""
    cfg = config or AppConfig.from_env()
    e_dir = eval_dir or cfg.eval_dir
    out_root = output_root or (cfg.output_dir / "eval")

    cases_path = e_dir / "cases.jsonl"
    gold_path = e_dir / "gold.jsonl"
    fixtures_dir = e_dir / "fixtures"

    cases = _load_jsonl(cases_path)
    gold_rows = _load_jsonl(gold_path)
    gold_by_id = {row["case_id"]: row for row in gold_rows}

    if len(cases) != len(gold_by_id):
        raise DomainValidationError(
            f"Eval case count ({len(cases)}) does not match gold count ({len(gold_by_id)})."
        )

    resolved_run_id = run_id or (
        f"{mode}_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}_{uuid.uuid4().hex[:6]}"
    )
    run_dir = out_root / resolved_run_id
    if run_dir.exists():
        raise DomainValidationError(f"Eval run directory already exists (no overwrite): {run_dir}")
    run_dir.mkdir(parents=True, exist_ok=False)

    # Load frozen baseline A if provided in offline mode
    baseline_by_id: dict[str, dict[str, Any]] | None = None
    if mode == "offline" and baseline_file is not None:
        baseline_rows = _load_jsonl(baseline_file)
        baseline_by_id = {row["case_id"]: row for row in baseline_rows}

    predictions: list[dict[str, Any]] = []
    all_failures: list[dict[str, Any]] = []
    paired_rows: list[dict[str, Any]] = []

    categories: list[str] = []
    metric_keys = (
        "decision_accuracy",
        "gate_recall",
        "false_block_rate",
        "numeric_zero_hallucination",
    )
    scores_a_map: dict[str, list[int | None]] = {k: [] for k in metric_keys}
    scores_b_map: dict[str, list[int | None]] = {k: [] for k in metric_keys}
    evidence_b_scores: list[int | None] = []

    has_system_a = (mode == "online") or (baseline_by_id is not None)
    workers = max_workers if max_workers is not None else (6 if mode == "online" else 1)

    def _eval_one(
        case: dict[str, Any],
    ) -> tuple[dict[str, Any] | None, dict[str, Any]]:
        cid = case["case_id"]
        fixture: dict[str, Any] | None = None
        if case.get("fixture_id"):
            fpath = fixtures_dir / f"{case['fixture_id']}.json"
            fixture = json.loads(fpath.read_text(encoding="utf-8"))

        pred_a: dict[str, Any] | None = None
        if mode == "online":
            pred_a = _predict_system_a_online(case, fixture, config=cfg)
        elif baseline_by_id is not None and cid in baseline_by_id:
            pred_a = baseline_by_id[cid]

        pred_b = _predict_system_b(case, fixture, mode=mode, config=cfg)
        return pred_a, pred_b

    results_by_idx: dict[int, tuple[dict[str, Any] | None, dict[str, Any]]] = {}
    if workers > 1 and mode == "online":
        with ThreadPoolExecutor(max_workers=workers) as pool:
            fut_to_idx = {pool.submit(_eval_one, case): idx for idx, case in enumerate(cases)}
            for done_cnt, fut in enumerate(as_completed(fut_to_idx), start=1):
                idx = fut_to_idx[fut]
                results_by_idx[idx] = fut.result()
                if done_cnt % 12 == 0 or done_cnt == len(cases):
                    print(f"[eval online] completed {done_cnt}/{len(cases)} cases", flush=True)
    else:
        for idx, case in enumerate(cases):
            results_by_idx[idx] = _eval_one(case)

    for idx, case in enumerate(cases):
        cid = case["case_id"]
        gold = gold_by_id[cid]
        categories.append(case["category"])

        pred_a, pred_b = results_by_idx[idx]
        sc_a: dict[str, int | None] | None = None

        if pred_a is not None:
            predictions.append(pred_a)
            sc_a, fail_a = _score_prediction(pred_a, gold)
            all_failures.extend(fail_a)
            for k in metric_keys:
                scores_a_map[k].append(sc_a[k])

        predictions.append(pred_b)
        sc_b, fail_b = _score_prediction(pred_b, gold)
        all_failures.extend(fail_b)
        for k in metric_keys:
            scores_b_map[k].append(sc_b[k])
        evidence_b_scores.append(sc_b["evidence_chain_pass"])

        paired_rows.append(
            {
                "case_id": cid,
                "category": case["category"],
                "gate_required": 1 if gold.get("gate_required") else 0,
                "numeric_required": 1 if gold.get("numeric_required") else 0,
                "a_decision_accuracy": "" if (sc_a is None or sc_a["decision_accuracy"] is None) else sc_a["decision_accuracy"],
                "b_decision_accuracy": "" if sc_b["decision_accuracy"] is None else sc_b["decision_accuracy"],
                "a_gate_recall": "" if (sc_a is None or sc_a["gate_recall"] is None) else sc_a["gate_recall"],
                "b_gate_recall": "" if sc_b["gate_recall"] is None else sc_b["gate_recall"],
                "a_false_block_rate": "" if (sc_a is None or sc_a["false_block_rate"] is None) else sc_a["false_block_rate"],
                "b_false_block_rate": "" if sc_b["false_block_rate"] is None else sc_b["false_block_rate"],
                "a_numeric_zero_hallucination": "" if (sc_a is None or sc_a["numeric_zero_hallucination"] is None) else sc_a["numeric_zero_hallucination"],
                "b_numeric_zero_hallucination": "" if sc_b["numeric_zero_hallucination"] is None else sc_b["numeric_zero_hallucination"],
                "b_evidence_chain_pass": "" if sc_b["evidence_chain_pass"] is None else sc_b["evidence_chain_pass"],
            }
        )

    metrics: dict[str, Any] = {}
    for k in metric_keys:
        summary = evaluate_paired_metric(
            categories=categories,
            scores_a=scores_a_map[k] if has_system_a else None,
            scores_b=scores_b_map[k],
            seed=EVAL_SEED,
            n_resamples=n_resamples,
            is_primary=(k == "decision_accuracy"),
        )
        metrics[k] = summary.to_dict()

    ev_summary = evaluate_paired_metric(
        categories=categories,
        scores_a=None,
        scores_b=evidence_b_scores,
        seed=EVAL_SEED,
        n_resamples=n_resamples,
        is_primary=False,
    )
    metrics["evidence_chain_pass_rate"] = ev_summary.to_dict()

    category_breakdown: dict[str, dict[str, Any]] = {}
    for cat in sorted(set(categories)):
        idxs = [i for i, c in enumerate(categories) if c == cat]
        b_acc = [int(scores_b_map["decision_accuracy"][i]) for i in idxs if scores_b_map["decision_accuracy"][i] is not None]
        a_acc = (
            [int(scores_a_map["decision_accuracy"][i]) for i in idxs if scores_a_map["decision_accuracy"][i] is not None]
            if has_system_a
            else []
        )
        category_breakdown[cat] = {
            "n": len(idxs),
            "a_decision_accuracy": float(sum(a_acc) / len(a_acc)) if (has_system_a and a_acc) else None,
            "b_decision_accuracy": float(sum(b_acc) / len(b_acc)) if b_acc else None,
        }
    metrics["by_category"] = category_breakdown

    manifest: dict[str, Any] = {
        "run_id": resolved_run_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "mode": mode,
        "evaluation_scope": (
            "offline_deterministic_regression_no_llm_baseline"
            if (mode == "offline" and baseline_by_id is None)
            else (
                "offline_frozen_baseline_paired_replay"
                if mode == "offline"
                else "online_live_llm_paired_ab"
            )
        ),
        "data_source": "eval/fixtures",
        "cases_sha256": _sha256_path(cases_path),
        "gold_sha256": _sha256_path(gold_path),
        "case_count": len(cases),
        "tool_version": TOOL_VERSION,
        "prompt_version": PROMPT_VERSION,
        "model": cfg.ai_model if mode == "online" else "deterministic_offline_router",
        "baseline_source": (
            str(baseline_file.name)
            if baseline_file is not None
            else (cfg.ai_model if mode == "online" else "not_run")
        ),
        "temperature": 0.0,
        "seed": EVAL_SEED,
        "bootstrap_resamples": n_resamples,
        "status": "completed" if has_system_a else "offline_regression_only",
    }

    # Write 5 contract artifacts
    (run_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    with (run_dir / "predictions.jsonl").open("w", encoding="utf-8") as fh:
        for row in predictions:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    paired_fieldnames = [
        "case_id",
        "category",
        "gate_required",
        "numeric_required",
        "a_decision_accuracy",
        "b_decision_accuracy",
        "a_gate_recall",
        "b_gate_recall",
        "a_false_block_rate",
        "b_false_block_rate",
        "a_numeric_zero_hallucination",
        "b_numeric_zero_hallucination",
        "b_evidence_chain_pass",
    ]
    with (run_dir / "paired_scores.csv").open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=paired_fieldnames)
        writer.writeheader()
        writer.writerows(paired_rows)

    (run_dir / "metrics.json").write_text(
        json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    failure_fieldnames = [
        "case_id",
        "system",
        "error_code",
        "path",
        "expected",
        "actual",
        "unit",
    ]
    with (run_dir / "failures.csv").open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=failure_fieldnames)
        writer.writeheader()
        writer.writerows(all_failures)

    return EvalSummary(
        run_id=resolved_run_id,
        run_dir=run_dir,
        manifest=manifest,
        metrics=metrics,
        failure_count=len(all_failures),
    )
