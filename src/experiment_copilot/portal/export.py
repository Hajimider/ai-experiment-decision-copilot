"""Export desensitized experiment diagnostics, SRM inventory, design grids, eval metrics, and decision cards."""

from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from experiment_copilot import __version__
from experiment_copilot.api.schemas import AnalysisRequest, CopilotRequest, DesignRequest
from experiment_copilot.config import AppConfig
from experiment_copilot.copilot.router import CopilotOrchestrator
from experiment_copilot.data.repository import ExperimentRepository
from experiment_copilot.decision.service import DecisionService
from experiment_copilot.stats.design import design_experiment
from experiment_copilot.stats.srm import evaluate_arm_srm_inventory


def _build_design_grid() -> dict[str, Any]:
    """Precompute binary and continuous design curves for offline static ECharts explorer."""
    binary_curves: list[dict[str, Any]] = []
    for baseline in (0.05, 0.10, 0.20, 0.30):
        for power in (0.80, 0.90):
            points = []
            for mde in (0.002, 0.005, 0.01, 0.015, 0.02, 0.03, 0.05):
                res = design_experiment(
                    kind="binary",
                    baseline=baseline,
                    alpha=0.05,
                    power=power,
                    mde=mde,
                    daily_total=10000,
                )
                points.append(
                    {
                        "mde": mde,
                        "mde_pp": round(mde * 100.0, 2),
                        "n_per_arm": res.n_per_arm,
                        "total": res.total,
                        "days_at_10k": res.days,
                    }
                )
            binary_curves.append(
                {
                    "kind": "binary",
                    "baseline": baseline,
                    "alpha": 0.05,
                    "power": power,
                    "points": points,
                }
            )

    continuous_curves: list[dict[str, Any]] = []
    for sd in (0.5, 1.0, 2.0, 10.0):
        for power in (0.80, 0.90):
            points = []
            for frac in (0.02, 0.05, 0.10, 0.15, 0.20, 0.30):
                mde = round(sd * frac, 6)
                res = design_experiment(
                    kind="continuous",
                    sd=sd,
                    alpha=0.05,
                    power=power,
                    mde=mde,
                    daily_total=10000,
                )
                points.append(
                    {
                        "mde": mde,
                        "effect_in_sd": frac,
                        "n_per_arm": res.n_per_arm,
                        "total": res.total,
                        "days_at_10k": res.days,
                    }
                )
            continuous_curves.append(
                {
                    "kind": "continuous",
                    "sd": sd,
                    "alpha": 0.05,
                    "power": power,
                    "points": points,
                }
            )

    return {
        "binary_curves": binary_curves,
        "continuous_curves": continuous_curves,
        "daily_traffic_reference": 10000,
        "alpha": 0.05,
    }


def _load_latest_eval_summary(eval_out_dir: Path) -> dict[str, Any]:
    if not eval_out_dir.exists():
        return {"status": "not_run", "manifest": None, "metrics": None}
    candidates: list[tuple[int, float, Path, dict[str, Any]]] = []
    for d in eval_out_dir.iterdir():
        manifest_path = d / "manifest.json"
        if d.is_dir() and manifest_path.exists():
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            is_online_completed = int(
                manifest.get("mode") == "online" and manifest.get("status") == "completed"
            )
            candidates.append((is_online_completed, d.stat().st_mtime, d, manifest))
    if not candidates:
        return {"status": "not_run", "manifest": None, "metrics": None}
    candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
    _, _, latest, manifest = candidates[0]
    metrics = json.loads((latest / "metrics.json").read_text(encoding="utf-8"))

    failure_breakdown: dict[str, dict[str, int]] = {"A": {}, "B": {}}
    failures_path = latest / "failures.csv"
    if failures_path.exists():
        with failures_path.open("r", encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                sys_name = str(row.get("system", ""))
                code = str(row.get("error_code", "UNKNOWN"))
                if sys_name in failure_breakdown:
                    failure_breakdown[sys_name][code] = failure_breakdown[sys_name].get(code, 0) + 1

    return {
        "status": manifest.get("status", "completed"),
        "run_id": manifest.get("run_id"),
        "manifest": manifest,
        "metrics": metrics,
        "failure_breakdown": failure_breakdown,
    }


def export_portal_snapshot(
    repo: ExperimentRepository,
    *,
    batch_id: str | None = None,
    output_path: Path | None = None,
    eval_output_dir: Path | None = None,
    max_featured: int = 12,
    config: AppConfig | None = None,
) -> dict[str, Any]:
    """Build and write complete desensitized JSON snapshot for portal consumption."""
    cfg = config or AppConfig.from_env()
    batch = repo.get_batch(batch_id) if batch_id else repo.get_latest_batch()
    if batch is None:
        raise ValueError("No loaded batch available for portal export.")

    service = DecisionService(repo)
    copilot = CopilotOrchestrator(service, repo, cfg)

    exp_items, exp_total = repo.list_experiments(batch.batch_id, offset=0, limit=200)
    plans = repo.list_plans(batch.batch_id)

    # 1. Deduplicated arm-level endpoint SRM inventory
    arm_counts = repo.get_all_arm_endpoint_counts(batch.batch_id)
    srm_rows = evaluate_arm_srm_inventory(
        (ac.experiment_id, ac.arm_id, ac.look, ac.n_c, ac.n_t, ac.count_conflict)
        for ac in arm_counts
    )
    arm_srm_inventory = [
        {
            "experiment_id": r.experiment_id,
            "arm_id": r.arm_id,
            "look": r.look,
            "n_c": r.n_c,
            "n_t": r.n_t,
            "count_conflict": r.count_conflict,
            "chi2_stat": r.chi2_stat,
            "p_value": r.p_value,
            "status": r.status,
            "reason": r.reason,
        }
        for r in srm_rows
    ]

    # 2. Full plan decisions at final_look
    decisions: list[dict[str, Any]] = []
    for plan in plans:
        req = AnalysisRequest(
            batch_id=batch.batch_id,
            experiment_id=plan.experiment_id,
            arm_id=plan.arm_id,
            metric_id=plan.primary_metric,
            plan_id=plan.plan_id,
            version=plan.version,
            as_of_look=plan.final_look,
        )
        diag = service.diagnose(req)
        decisions.append(
            {
                "plan_id": plan.plan_id,
                "version": plan.version,
                "experiment_id": plan.experiment_id,
                "arm_id": plan.arm_id,
                "primary_metric": plan.primary_metric,
                "method": plan.method,
                "scope": plan.scope,
                "direction": plan.direction,
                "delta_min": plan.delta_min,
                "final_look": plan.final_look,
                "diagnosis": diag.model_dump(mode="json"),
            }
        )

    # 3. Featured trajectories with checkpoint-by-checkpoint playback (strictly no future leakage!)
    featured_series: list[dict[str, Any]] = []
    for plan in plans[:max_featured]:
        series = repo.get_series(
            batch.batch_id,
            plan.experiment_id,
            plan.arm_id,
            plan.primary_metric,
            plan.final_look,
        )
        trajectory = []
        for pt in series:
            diag = service.diagnose(
                AnalysisRequest(
                    batch_id=batch.batch_id,
                    experiment_id=plan.experiment_id,
                    arm_id=plan.arm_id,
                    metric_id=plan.primary_metric,
                    plan_id=plan.plan_id,
                    version=plan.version,
                    as_of_look=pt.look,
                )
            )
            trajectory.append(
                {
                    "look": pt.look,
                    "time_since_start": pt.time_since_start,
                    "n_c": pt.n_c,
                    "n_t": pt.n_t,
                    "mean_c": pt.mean_c,
                    "mean_t": pt.mean_t,
                    "effect": diag.effect,
                    "srm_p": diag.srm_p,
                    "welch_p": diag.welch_p,
                    "ci_low": diag.ci.low if diag.ci else None,
                    "ci_high": diag.ci.high if diag.ci else None,
                    "p_bh": diag.adjusted.bh,
                    "p_holm": diag.adjusted.holm,
                    "p_av": diag.sequence.p_av,
                    "seq_z": diag.sequence.z,
                    "seq_boundary": diag.sequence.boundary,
                    "bayes_prob": diag.bayes.probability,
                    "first_crossing": diag.first_crossing,
                    "action": diag.action,
                    "reason_code": diag.reason_code,
                    "flags": diag.flags,
                }
            )
        featured_series.append(
            {
                "plan_id": plan.plan_id,
                "version": plan.version,
                "experiment_id": plan.experiment_id,
                "arm_id": plan.arm_id,
                "metric_id": plan.primary_metric,
                "method": plan.method,
                "scope": plan.scope,
                "final_look": plan.final_look,
                "delta_min": plan.delta_min,
                "trajectory": trajectory,
            }
        )

    # 4. Sample verified GoNoGoDecisionCards covering diverse actions
    sample_cards: list[dict[str, Any]] = []
    seen_archetypes: set[tuple[str, str]] = set()
    for plan in plans:
        # Include an interim HOLD card for fixed_welch/sequential if available
        candidate_looks = [plan.final_look]
        if plan.final_look >= 4:
            candidate_looks.insert(0, min(4, plan.final_look - 1))
        for lk in candidate_looks:
            analysis = AnalysisRequest(
                batch_id=batch.batch_id,
                experiment_id=plan.experiment_id,
                arm_id=plan.arm_id,
                metric_id=plan.primary_metric,
                plan_id=plan.plan_id,
                version=plan.version,
                as_of_look=lk,
            )
            card = copilot.decide(
                CopilotRequest(
                    question=f"请评估实验 {plan.experiment_id} 在检查点 L{lk} 是否可以上线？",
                    mode="offline",
                    analysis=analysis,
                )
            )
            key = (card.action, card.reason_code)
            if key not in seen_archetypes:
                seen_archetypes.add(key)
                sample_cards.append(
                    {
                        "label": f"{plan.experiment_id} · {plan.method} · L{lk}",
                        "card": card.model_dump(mode="json"),
                    }
                )
            if len(sample_cards) >= 8:
                break
        if len(sample_cards) >= 8:
            break

    # Add a verified PLAN card and CLARIFY card
    plan_card = copilot.decide(
        CopilotRequest(
            question="基线转化率 20%，目标检测绝对提升 1pp，日均流量 10000，需要多少样本和几天？",
            mode="offline",
            design=DesignRequest(
                kind="binary",
                baseline=0.20,
                alpha=0.05,
                power=0.80,
                mde=0.01,
                daily_total=10000,
            ),
        )
    )
    sample_cards.append({"label": "实验前规划 · 二元转化率", "card": plan_card.model_dump(mode="json")})

    clarify_card = copilot.decide(
        CopilotRequest(
            question="请帮我评估当前实验能否全量上线？",
            mode="offline",
        )
    )
    sample_cards.append({"label": "上下文缺失 · 请求澄清", "card": clarify_card.model_dump(mode="json")})

    # 5. Summary stats
    action_counts: dict[str, int] = {}
    for d in decisions:
        act = d["diagnosis"]["action"]
        action_counts[act] = action_counts.get(act, 0) + 1

    srm_status_counts: dict[str, int] = {}
    for r in arm_srm_inventory:
        st = r["status"]
        srm_status_counts[st] = srm_status_counts.get(st, 0) + 1

    eval_dir = eval_output_dir or (cfg.output_dir / "eval")
    snapshot: dict[str, Any] = {
        "metadata": {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "version": __version__,
            "data_source": batch.source,
            "batch_id": batch.batch_id,
            "source_hash": batch.source_hash,
            "dataset_summary": {
                "rows": batch.row_count,
                "experiments": exp_total,
                "arms": len(arm_srm_inventory),
                "plans": len(plans),
                "action_counts": action_counts,
                "srm_status_counts": srm_status_counts,
            },
        },
        "experiments": exp_items,
        "arm_srm_inventory": arm_srm_inventory,
        "decisions": decisions,
        "featured_series": featured_series,
        "design_grid": _build_design_grid(),
        "eval_summary": _load_latest_eval_summary(eval_dir),
        "sample_decision_cards": sample_cards,
    }

    target = output_path or (cfg.output_dir / "portal_snapshot.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(snapshot, indent=2, ensure_ascii=False)
    target.write_text(serialized, encoding="utf-8")

    # Also mirror to latest_portal_payload.json in the same output directory for compatibility
    mirror = target.parent / "latest_portal_payload.json"
    if mirror != target:
        mirror.write_text(serialized, encoding="utf-8")

    return snapshot
