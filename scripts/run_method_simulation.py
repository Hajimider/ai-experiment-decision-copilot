"""CLI to run the deterministic Monte Carlo method trade-off study and ASOS review queue audit.

Generates:
- artifacts/method_simulation_sensitivity.csv
- artifacts/experiment_review_queue_sample.csv
- reports/experiment_method_tradeoff_report.md
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

from experiment_copilot.stats.method_simulation import (
    DEFAULT_N_SIMS,
    DEFAULT_SEED,
    audit_asos_decisions,
    render_tradeoff_report,
    run_method_simulation_study,
    write_review_queue_csv,
    write_simulation_csv,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run Fixed-Horizon vs Sequential simulation & ASOS 198-plan governance audit."
    )
    parser.add_argument("--n-sims", type=int, default=DEFAULT_N_SIMS, help="Monte Carlo replications.")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help="Deterministic RNG seed.")
    parser.add_argument(
        "--snapshot",
        type=Path,
        default=Path("outputs/portal_snapshot.json"),
        help="Path to frozen ASOS portal snapshot JSON.",
    )
    parser.add_argument(
        "--queue-size",
        type=int,
        default=72,
        help="Target row count for experiment_review_queue_sample.csv (60-80 recommended).",
    )
    parser.add_argument(
        "--sim-out",
        type=Path,
        default=Path("artifacts/method_simulation_sensitivity.csv"),
        help="Output CSV path for simulation sensitivity grid.",
    )
    parser.add_argument(
        "--queue-out",
        type=Path,
        default=Path("artifacts/experiment_review_queue_sample.csv"),
        help="Output CSV path for ASOS Experiment-Ops review queue.",
    )
    parser.add_argument(
        "--report-out",
        type=Path,
        default=Path("reports/experiment_method_tradeoff_report.md"),
        help="Output Markdown report path.",
    )
    args = parser.parse_args()

    t0 = time.perf_counter()
    sim_rows = run_method_simulation_study(n_sims=args.n_sims, seed=args.seed)
    write_simulation_csv(sim_rows, args.sim_out)

    audit_summary, queue_rows = audit_asos_decisions(
        args.snapshot,
        target_queue_size=args.queue_size,
    )
    write_review_queue_csv(queue_rows, args.queue_out)

    report_md = render_tradeoff_report(
        sim_rows,
        audit_summary,
        seed=args.seed,
        n_sims=args.n_sims,
    )
    args.report_out.parent.mkdir(parents=True, exist_ok=True)
    args.report_out.write_text(report_md, encoding="utf-8")
    elapsed = time.perf_counter() - t0

    print(
        f"Completed in {elapsed:.2f}s | sim_rows={len(sim_rows)} | "
        f"asos_plans={audit_summary.total_plans} (review_only={audit_summary.review_only_plans}) | "
        f"queue_rows={len(queue_rows)}"
    )


if __name__ == "__main__":
    main()
