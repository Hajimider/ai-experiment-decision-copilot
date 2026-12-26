"""Audited Chinese decision summary and warning templates (strictly slot-fed from verified Evidence)."""

from __future__ import annotations

from collections.abc import Sequence

from experiment_copilot.api.schemas import Evidence
from experiment_copilot.copilot.tools import ToolEnvelope

REASON_LABELS_ZH: dict[str, str] = {
    "PRIMARY_PASS": "主假设满足统计显著性与业务最小改善门槛",
    "HARM": "主指标呈现统计显著负向影响（存在损伤风险）",
    "INSUFFICIENT_EVIDENCE": "未达到上线所需统计显著性或业务最小改善门槛（未显著不可解读为等效）",
    "WAIT_PLANNED_LOOK": "尚未到达预注册终点且未触发有效序贯停止边界，需继续观测",
    "SRM_FAIL": "分流比例检验（SRM）未通过，存在严重样本比例失衡",
    "SRM_UNKNOWN": "分流比例不可判定（样本量不足、计数冲突或分流假设不适用）",
    "COUNT_CONFLICT": "同一实验臂跨指标样本量存在冲突，阻断统计推断",
    "MISSING_CHECKPOINT": "请求截止点缺少累计检查点记录",
    "INSUFFICIENT_SAMPLE": "对照组或实验组有效样本量不足（n < 2），无法执行检验",
    "MISSING_VARIANCE": "缺失样本方差，无法执行区间估计与假设检验",
    "ZERO_VARIANCE_BOTH": "双侧样本方差均为零，无法构造有效检验统计量",
    "SEQUENTIAL_PLAN_INVALID": "序贯计划参数不合法，已停用序贯裁决",
    "MISSED_PLANNED_LOOK": "漏检预注册计划检查点，已停用序贯裁决",
    "INFO_REGRESSION": "累计统计信息量出现回退，已停用序贯裁决",
    "DESIGN_COMPUTED": "已完成固定周期实验前样本量与可检测效应换算",
    "MISSING_CONTEXT": "缺少必要的实验或设计上下文参数，请补充后重试",
}

FLAG_WARNINGS_ZH: dict[str, str] = {
    "ONE_SIDED_ZERO_VARIANCE": "告警：存在单侧零方差，Welch 检验按非零侧自由度计算，请核查极端稀疏指标。",
    "SAMPLE_ROLLBACK": "告警：累计样本量相对上一检查点出现回退，请核查埋点或去重口径。",
    "APPROXIMATE_SEQUENTIAL": "提示：当前 mSPRT 使用样本方差代入近似计算，结果仅作回放参考（review_only=true）。",
    "LOCKED_AT_FIRST_CROSSING": "提示：实验已在首次有效越界检查点锁定决策，后续观察仅用于回放。",
    "CAPPED_AT_FINAL_LOOK": "提示：请求检查点超过计划终点，已截断至预注册终点检查点评估。",
    "BELOW_BUSINESS_MDE": "提示：主假设统计显著且方向正向，但效应量未达到预注册业务最小改善门槛 delta_min。",
}


def _slot_map(evidence: Sequence[Evidence]) -> dict[str, str]:
    return {ev.path: ev.display for ev in evidence}


def render_decision_summary(
    *,
    envelope: ToolEnvelope,
    evidence: Sequence[Evidence],
) -> str:
    """Render audited Chinese summary using exclusively verified Evidence display slots."""
    slots = _slot_map(evidence)
    payload = envelope.payload

    if envelope.tool_name == "plan_experiment":
        n_arm = slots["/n_per_arm"]
        total = slots["/total"]
        mde = slots["/mde"]
        days_part = f"，按当前日均流量预计需 {slots['/days']} 天" if "/days" in slots else ""
        return (
            f"【实验设计建议 · PLAN】固定周期等分流正态近似估算：每组需 {n_arm} 样本"
            f"（总样本量 {total}），对应绝对可检测效应 MDE 为 {mde}{days_part}。"
            "该规划 MDE 与上线业务门槛 delta_min 独立登记。"
        )

    action = str(payload["action"])
    reason_code = str(payload["reason_code"])
    method = str(payload["method"])
    scope = str(payload["scope"])
    look_disp = slots["/look"]
    reason_zh = REASON_LABELS_ZH.get(reason_code, reason_code)

    prefix = f"【{action} · 截止点 L{look_disp}】{reason_zh}。"
    parts: list[str] = [prefix]

    if action == "BLOCK":
        if "/srm_p" in slots:
            parts.append(f"SRM 检验 p={slots['/srm_p']}。")
        parts.append("质量门禁已拦截，禁止进入上线决策，请先排查数据与分流。")
        return "".join(parts)

    if "/effect" in slots:
        parts.append(f"观测效应量 {slots['/effect']}")
        if "/ci/low" in slots and "/ci/high" in slots:
            parts.append(f"（95% 区间 [{slots['/ci/low']}, {slots['/ci/high']}]）")
        parts.append("；")

    if method == "fixed_welch":
        if "/adjusted/holm" in slots:
            parts.append(f"固定周期 Holm 校正 p={slots['/adjusted/holm']}")
        if "/adjusted/bh" in slots:
            parts.append(f"（探索性 BH p={slots['/adjusted/bh']}）")
        if "/welch_p" in slots:
            parts.append(f"，原始 Welch p={slots['/welch_p']}；")
    elif method == "msprt":
        if "/sequence/p_av" in slots:
            parts.append(f"mSPRT 随时有效 p_av={slots['/sequence/p_av']}；")
        if "/first_crossing" in slots:
            parts.append(f"首次越界于 L{slots['/first_crossing']}；")
    elif method == "obf":
        if "/sequence/z" in slots and "/sequence/boundary" in slots:
            parts.append(
                f"Lan-DeMets OBF 统计量 Z={slots['/sequence/z']}，对称边界 ±{slots['/sequence/boundary']}；"
            )
        if "/first_crossing" in slots:
            parts.append(f"首次越界于 L{slots['/first_crossing']}；")

    if "/srm_p" in slots:
        parts.append(f"SRM 检验通过（p={slots['/srm_p']}）；")

    if "/bayes/probability" in slots:
        parts.append(f"辅助贝叶斯后验达标概率 {slots['/bayes/probability']}（仅作参考）。")

    if scope == "retrospective" or payload.get("review_only"):
        parts.append("当前卡片标记为仅供人工复核（review_only=true），不可自动发布。")

    return "".join(parts)


def render_warnings(envelope: ToolEnvelope) -> list[str]:
    """Render deterministic Chinese warnings from tool payload flags and scope."""
    payload = envelope.payload
    warnings: list[str] = []
    if envelope.tool_name == "plan_experiment":
        return list(payload.get("assumptions", []))

    if payload.get("scope") == "retrospective":
        warnings.append("历史回放口径（retrospective）：无法核实原始停止规则，不可用于自动上线。")

    for fl in payload.get("flags", []):
        msg = FLAG_WARNINGS_ZH.get(fl)
        if msg and msg not in warnings:
            warnings.append(msg)
    return warnings


def render_clarify_summary(missing_fields: Sequence[str]) -> str:
    joined = "、".join(missing_fields)
    return f"【需要补充信息 · CLARIFY】当前请求缺少必要上下文（{joined}），请补充完整参数后再次发起决策。"
