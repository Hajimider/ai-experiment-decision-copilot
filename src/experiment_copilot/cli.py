"""Command-line entry point for bootstrap, replay, eval, export, and API serving."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from experiment_copilot.api.schemas import AnalysisRequest
from experiment_copilot.config import AppConfig
from experiment_copilot.data.asos import BatchPayload, load_asos_parquet
from experiment_copilot.data.demo import generate_demo_batch
from experiment_copilot.data.repository import (
    ExperimentRepository,
    InMemoryRepository,
    PostgresRepository,
)
from experiment_copilot.decision.service import DecisionService
from experiment_copilot.evaluation.run import run_evaluation
from experiment_copilot.portal.export import export_portal_snapshot


def _load_payload(args: argparse.Namespace, cfg: AppConfig) -> BatchPayload:
    if getattr(args, "demo", False):
        return generate_demo_batch(seed=2026)
    parquet_arg = getattr(args, "parquet", None)
    parquet_path = Path(parquet_arg) if parquet_arg else cfg.asos_parquet
    if parquet_path is None:
        return generate_demo_batch(seed=2026)
    return load_asos_parquet(parquet_path, strict_benchmark=not getattr(args, "no_strict", False))


def _prepare_repo(args: argparse.Namespace, cfg: AppConfig) -> tuple[ExperimentRepository, BatchPayload]:
    payload = _load_payload(args, cfg)
    if getattr(args, "db", False):
        if not cfg.database_url:
            raise SystemExit("ERROR: --db requires DATABASE_URL environment variable.")
        pg_repo = PostgresRepository(cfg.database_url, data_source=payload.batch.source)
        pg_repo.apply_sql_files(cfg.sql_dir)
        inserted = pg_repo.load_batch(payload.batch, payload.checkpoints, payload.plans)
        print(
            json.dumps(
                {
                    "event": "postgres_bootstrap",
                    "batch_id": payload.batch.batch_id,
                    "inserted": inserted,
                    "rows": payload.quality.row_count,
                    "experiments": payload.quality.experiment_count,
                    "arms": payload.quality.arm_count,
                    "series": payload.quality.series_count,
                },
                ensure_ascii=False,
            )
        )
        return pg_repo, payload

    mem_repo = InMemoryRepository(data_source=payload.batch.source)
    mem_repo.load_batch(payload.batch, payload.checkpoints, payload.plans)
    return mem_repo, payload


def _cmd_bootstrap(args: argparse.Namespace, cfg: AppConfig) -> int:
    _repo, payload = _prepare_repo(args, cfg)
    print(
        json.dumps(
            {
                "status": "ok",
                "batch_id": payload.batch.batch_id,
                "source": payload.batch.source,
                "rows": payload.quality.row_count,
                "experiments": payload.quality.experiment_count,
                "arms": payload.quality.arm_count,
                "series": payload.quality.series_count,
                "plans": len(payload.plans),
            },
            ensure_ascii=False,
        )
    )
    return 0


def _cmd_replay(args: argparse.Namespace, cfg: AppConfig) -> int:
    repo, payload = _prepare_repo(args, cfg)
    service = DecisionService(repo)
    summary = []
    for plan in repo.list_plans(payload.batch.batch_id):
        diag = service.diagnose(
            AnalysisRequest(
                batch_id=payload.batch.batch_id,
                experiment_id=plan.experiment_id,
                arm_id=plan.arm_id,
                metric_id=plan.primary_metric,
                plan_id=plan.plan_id,
                version=plan.version,
                as_of_look=plan.final_look,
            )
        )
        summary.append(
            {
                "plan_id": plan.plan_id,
                "experiment_id": plan.experiment_id,
                "method": plan.method,
                "action": diag.action,
                "reason_code": diag.reason_code,
                "review_only": diag.review_only,
            }
        )
    print(json.dumps({"batch_id": payload.batch.batch_id, "replayed": len(summary), "results": summary}, indent=2, ensure_ascii=False))
    return 0


def _cmd_eval(args: argparse.Namespace, cfg: AppConfig) -> int:
    out_root = Path(args.out) if args.out else (cfg.output_dir / "eval")
    baseline = Path(args.baseline_file) if args.baseline_file else None
    summary = run_evaluation(
        mode=args.mode,
        eval_dir=cfg.eval_dir,
        output_root=out_root,
        baseline_file=baseline,
        run_id=args.run_id,
        config=cfg,
        max_workers=args.workers,
    )
    print(
        json.dumps(
            {
                "run_id": summary.run_id,
                "run_dir": str(summary.run_dir),
                "mode": summary.manifest["mode"],
                "status": summary.manifest["status"],
                "failure_count": summary.failure_count,
                "decision_accuracy_a": summary.metrics["decision_accuracy"]["rate_a"],
                "decision_accuracy_b": summary.metrics["decision_accuracy"]["rate_b"],
                "decision_accuracy_mcnemar_p": summary.metrics["decision_accuracy"]["mcnemar_p"],
                "gate_recall_a": summary.metrics["gate_recall"]["rate_a"],
                "gate_recall_b": summary.metrics["gate_recall"]["rate_b"],
                "numeric_zero_hallucination_a": summary.metrics["numeric_zero_hallucination"]["rate_a"],
                "numeric_zero_hallucination_b": summary.metrics["numeric_zero_hallucination"]["rate_b"],
            },
            indent=2,
            ensure_ascii=False,
        )
    )
    return 0


def _cmd_export(args: argparse.Namespace, cfg: AppConfig) -> int:
    repo, payload = _prepare_repo(args, cfg)
    out_path = Path(args.out) if args.out else (cfg.output_dir / "portal_snapshot.json")
    eval_dir = Path(args.eval_dir) if args.eval_dir else (cfg.output_dir / "eval")
    snapshot = export_portal_snapshot(
        repo,
        batch_id=payload.batch.batch_id,
        output_path=out_path,
        eval_output_dir=eval_dir,
        config=cfg,
    )
    print(
        json.dumps(
            {
                "status": "exported",
                "output": str(out_path),
                "batch_id": snapshot["metadata"]["batch_id"],
                "experiments": snapshot["metadata"]["dataset_summary"]["experiments"],
                "arms": snapshot["metadata"]["dataset_summary"]["arms"],
                "decisions": len(snapshot["decisions"]),
                "sample_cards": len(snapshot["sample_decision_cards"]),
            },
            indent=2,
            ensure_ascii=False,
        )
    )
    return 0


def _cmd_serve(args: argparse.Namespace, _cfg: AppConfig) -> int:
    import uvicorn

    uvicorn.run(
        "experiment_copilot.api.main:app",
        host=args.host,
        port=args.port,
        reload=False,
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="experiment-copilot",
        description="AI A/B Experiment Diagnostics and Launch Decision Copilot CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_boot = sub.add_parser("bootstrap", help="Validate and load demo or ASOS dataset batch")
    p_boot.add_argument("--demo", action="store_true", help="Use deterministic seed=2026 demo batch")
    p_boot.add_argument("--parquet", type=str, default=None, help="Path to ASOS parquet file")
    p_boot.add_argument("--db", action="store_true", help="Load batch into PostgreSQL 18 via DATABASE_URL")
    p_boot.add_argument("--no-strict", action="store_true", help="Skip 78/24153/396/99 strict ASOS count check")

    p_rep = sub.add_parser("replay", help="Replay all frozen plans in a batch")
    p_rep.add_argument("--demo", action="store_true")
    p_rep.add_argument("--parquet", type=str, default=None)
    p_rep.add_argument("--db", action="store_true")
    p_rep.add_argument("--no-strict", action="store_true")

    p_eval = sub.add_parser("eval", help="Run 96-case statistical AI evaluation suite")
    p_eval.add_argument("--mode", choices=("offline", "online"), default="offline")
    p_eval.add_argument("--out", type=str, default=None)
    p_eval.add_argument("--baseline-file", type=str, default=None)
    p_eval.add_argument("--run-id", type=str, default=None)
    p_eval.add_argument("--workers", type=int, default=None)

    p_exp = sub.add_parser("export", help="Export portal JSON snapshot")
    p_exp.add_argument("--demo", action="store_true")
    p_exp.add_argument("--parquet", type=str, default=None)
    p_exp.add_argument("--db", action="store_true")
    p_exp.add_argument("--no-strict", action="store_true")
    p_exp.add_argument("--out", type=str, default=None)
    p_exp.add_argument("--eval-dir", type=str, default=None)

    p_srv = sub.add_parser("serve", help="Run FastAPI server")
    p_srv.add_argument("--host", type=str, default="127.0.0.1")
    p_srv.add_argument("--port", type=int, default=8000)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    cfg = AppConfig.from_env()

    handlers = {
        "bootstrap": _cmd_bootstrap,
        "replay": _cmd_replay,
        "eval": _cmd_eval,
        "export": _cmd_export,
        "serve": _cmd_serve,
    }
    return handlers[args.command](args, cfg)


if __name__ == "__main__":
    sys.exit(main())
