"""Read-only ASOS NeurIPS 2021 Parquet loader, schema mapper, and data quality validator."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from experiment_copilot.config import DomainValidationError, NotFoundError, load_plans_config
from experiment_copilot.data.repository import BatchRecord, CheckpointRecord, PlanRecord

ASOS_BENCHMARK: dict[str, int] = {
    "experiments": 78,
    "rows": 24153,
    "series": 396,
    "arms": 99,
}

# Explicit column mapping declaring source fields, target fields, variance convention, and ordering.
COLUMN_MAPPING: tuple[dict[str, str], ...] = (
    {
        "source": "experiment_id",
        "target": "experiment_id",
        "unit": "identifier",
        "note": "Experiment identifier (string)",
    },
    {
        "source": "variant_id",
        "target": "arm_id",
        "unit": "identifier",
        "note": "Formatted as variant_{int(variant_id)}; treatment arm under shared control",
    },
    {
        "source": "metric_id",
        "target": "metric_id",
        "unit": "identifier",
        "note": "Formatted as metric_{int(metric_id)}",
    },
    {
        "source": "time_since_start",
        "target": "look",
        "unit": "ordinal_checkpoint",
        "note": "Dense rank (1..K) of time_since_start within each experiment_id",
    },
    {
        "source": "count_c",
        "target": "n_c",
        "unit": "users_bigint",
        "note": "Cumulative control sample size (non-negative integer)",
    },
    {
        "source": "count_t",
        "target": "n_t",
        "unit": "users_bigint",
        "note": "Cumulative treatment sample size (non-negative integer)",
    },
    {
        "source": "mean_c",
        "target": "mean_c",
        "unit": "metric_mean",
        "note": "Cumulative control sample mean (finite float)",
    },
    {
        "source": "mean_t",
        "target": "mean_t",
        "unit": "metric_mean",
        "note": "Cumulative treatment sample mean (finite float)",
    },
    {
        "source": "variance_c",
        "target": "var_c",
        "unit": "sample_variance",
        "note": "Control sample variance s_c^2 (NOT sd or SE); nullable, non-negative",
    },
    {
        "source": "variance_t",
        "target": "var_t",
        "unit": "sample_variance",
        "note": "Treatment sample variance s_t^2 (NOT sd or SE); nullable, non-negative",
    },
)

REQUIRED_SOURCE_COLUMNS: tuple[str, ...] = tuple(item["source"] for item in COLUMN_MAPPING)


@dataclass(frozen=True)
class QualityReport:
    """Data quality summary computed during batch ingestion."""

    row_count: int
    experiment_count: int
    arm_count: int
    series_count: int
    missing_var_rows: int
    sample_rollback_rows: int
    zero_var_both_rows: int
    zero_var_one_side_rows: int
    low_sample_rows: int
    count_conflict_arm_looks: int


@dataclass(frozen=True)
class BatchPayload:
    """Validated batch ready to load into InMemoryRepository or PostgresRepository."""

    batch: BatchRecord
    checkpoints: tuple[CheckpointRecord, ...]
    plans: tuple[PlanRecord, ...]
    quality: QualityReport


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def validate_checkpoints_df(df: pd.DataFrame) -> QualityReport:
    """Run blocking and non-blocking data quality checks on normalized checkpoint DataFrame.

    Blocking errors raise DomainValidationError:
    - Duplicate primary key (experiment_id, arm_id, metric_id, look)
    - Non-finite mean_c / mean_t
    - Negative or non-integer n_c / n_t
    - Negative or non-finite (infinite) var_c / var_t (NaN/None is preserved as missing_var)
    """
    pk_cols = ["experiment_id", "arm_id", "metric_id", "look"]
    dup_count = int(df.duplicated(subset=pk_cols).sum())
    if dup_count > 0:
        raise DomainValidationError(f"Blocking check failed: {dup_count} duplicate checkpoint PKs.")

    if not np.isfinite(df["mean_c"].to_numpy(dtype=float)).all() or not np.isfinite(
        df["mean_t"].to_numpy(dtype=float)
    ).all():
        raise DomainValidationError("Blocking check failed: non-finite mean_c or mean_t detected.")

    n_c = df["n_c"].to_numpy(dtype=np.int64)
    n_t = df["n_t"].to_numpy(dtype=np.int64)
    if (n_c < 0).any() or (n_t < 0).any():
        raise DomainValidationError("Blocking check failed: negative sample counts detected.")

    for col in ("var_c", "var_t"):
        vals = df[col].to_numpy(dtype=float)
        non_null = vals[~np.isnan(vals)]
        if np.isinf(non_null).any():
            raise DomainValidationError(f"Blocking check failed: infinite {col} detected.")
        if (non_null < 0.0).any():
            raise DomainValidationError(f"Blocking check failed: negative {col} detected.")

    ordered = df.sort_values(pk_cols).reset_index(drop=True)
    grouped_series = ordered.groupby(["experiment_id", "arm_id", "metric_id"], sort=False)
    prev_nc = grouped_series["n_c"].shift(1)
    prev_nt = grouped_series["n_t"].shift(1)
    rollback_mask = ((prev_nc.notna()) & (ordered["n_c"] < prev_nc)) | (
        (prev_nt.notna()) & (ordered["n_t"] < prev_nt)
    )

    missing_var_mask = ordered["var_c"].isna() | ordered["var_t"].isna()
    zero_both_mask = (ordered["var_c"] == 0.0) & (ordered["var_t"] == 0.0)
    zero_one_mask = ((ordered["var_c"] == 0.0) & (ordered["var_t"] > 0.0)) | (
        (ordered["var_c"] > 0.0) & (ordered["var_t"] == 0.0)
    )
    low_sample_mask = (ordered["n_c"] < 2) | (ordered["n_t"] < 2)

    arm_look_grp = ordered.groupby(["experiment_id", "arm_id", "look"], sort=False)
    conflicts = (arm_look_grp["n_c"].nunique() > 1) | (arm_look_grp["n_t"].nunique() > 1)

    return QualityReport(
        row_count=int(len(ordered)),
        experiment_count=int(ordered["experiment_id"].nunique()),
        arm_count=int(ordered[["experiment_id", "arm_id"]].drop_duplicates().shape[0]),
        series_count=int(
            ordered[["experiment_id", "arm_id", "metric_id"]].drop_duplicates().shape[0]
        ),
        missing_var_rows=int(missing_var_mask.sum()),
        sample_rollback_rows=int(rollback_mask.sum()),
        zero_var_both_rows=int(zero_both_mask.sum()),
        zero_var_one_side_rows=int(zero_one_mask.sum()),
        low_sample_rows=int(low_sample_mask.sum()),
        count_conflict_arm_looks=int(conflicts.sum()),
    )


def build_retrospective_plans(
    batch_id: str,
    df: pd.DataFrame,
    plans_cfg: dict[str, Any] | None = None,
) -> tuple[PlanRecord, ...]:
    """Generate deterministic frozen retrospective replay plans for every arm in a dataset."""
    cfg = plans_cfg or load_plans_config()
    defaults = cfg.get("defaults", {})
    metrics_meta = cfg.get("metrics", {})
    alpha = float(defaults.get("alpha", 0.05))
    alpha_srm = float(defaults.get("alpha_srm", 0.001))

    plans: list[PlanRecord] = []
    for exp_id, exp_df in df.groupby("experiment_id", sort=True):
        arms = sorted(exp_df["arm_id"].unique().tolist())
        metrics = sorted(exp_df["metric_id"].unique().tolist())
        primary_metric = "metric_1" if "metric_1" in metrics else metrics[0]
        m_cfg = metrics_meta.get(primary_metric, {})
        direction = int(m_cfg.get("direction", 1))
        delta_min = float(m_cfg.get("delta_min", 0.0))
        prior_sd = float(m_cfg.get("bayes_prior_sd", defaults.get("bayes", {}).get("prior_sd", 0.05)))
        tau_sq = float(m_cfg.get("msprt_tau_sq", defaults.get("msprt", {}).get("tau_sq", 0.0025)))

        # Pre-registered family: all (arm, metric) pairs in this experiment for primary metric + primary arm's metrics
        family_pairs: list[tuple[str, str]] = []
        for arm in arms:
            for met in metrics:
                family_pairs.append((arm, met))
        family_payload = tuple({"arm_id": a, "metric_id": m} for a, m in family_pairs)

        for arm in arms:
            arm_df = exp_df[(exp_df["arm_id"] == arm) & (exp_df["metric_id"] == primary_metric)]
            if arm_df.empty:
                continue
            final_look = int(arm_df["look"].max())
            plans.append(
                PlanRecord(
                    plan_id=f"retro_{exp_id}_{arm}_fixed",
                    version=1,
                    batch_id=batch_id,
                    experiment_id=str(exp_id),
                    arm_id=str(arm),
                    primary_metric=primary_metric,
                    direction=direction,
                    delta_min=delta_min,
                    method="fixed_welch",
                    final_look=final_look,
                    alpha=alpha,
                    alpha_srm=alpha_srm,
                    family=family_payload,
                    parameters={"prior_mean": 0.0, "prior_sd": prior_sd},
                    scope="retrospective",
                )
            )
            plans.append(
                PlanRecord(
                    plan_id=f"retro_{exp_id}_{arm}_msprt",
                    version=1,
                    batch_id=batch_id,
                    experiment_id=str(exp_id),
                    arm_id=str(arm),
                    primary_metric=primary_metric,
                    direction=direction,
                    delta_min=delta_min,
                    method="msprt",
                    final_look=final_look,
                    alpha=alpha,
                    alpha_srm=alpha_srm,
                    family=({"arm_id": str(arm), "metric_id": primary_metric},),
                    parameters={
                        "tau_sq": tau_sq,
                        "known_variance": False,
                        "prior_mean": 0.0,
                        "prior_sd": prior_sd,
                    },
                    scope="retrospective",
                )
            )
    return tuple(plans)


def load_asos_parquet(
    parquet_path: Path,
    *,
    batch_id: str | None = None,
    strict_benchmark: bool = True,
    plans_cfg: dict[str, Any] | None = None,
) -> BatchPayload:
    """Read-only load and validate the real ASOS digital experiments Parquet file."""
    if not parquet_path.exists() or not parquet_path.is_file():
        raise NotFoundError(
            f"ASOS parquet file not found: {parquet_path.name}. Provide ASOS_PARQUET or run --demo."
        )

    raw_df = pd.read_parquet(parquet_path)
    missing = [col for col in REQUIRED_SOURCE_COLUMNS if col not in raw_df.columns]
    if missing:
        raise DomainValidationError(f"ASOS parquet missing required columns: {missing}")

    df = raw_df.loc[:, list(REQUIRED_SOURCE_COLUMNS)].copy()
    df["experiment_id"] = df["experiment_id"].astype(str).str.strip()
    df["arm_id"] = df["variant_id"].astype(int).map(lambda v: f"variant_{v}")
    df["metric_id"] = df["metric_id"].astype(int).map(lambda m: f"metric_{m}")
    df["time_since_start"] = pd.to_numeric(df["time_since_start"], errors="raise").astype(float)

    # Check non-integer sample counts before integer cast
    for src_col, dst_col in (("count_c", "n_c"), ("count_t", "n_t")):
        vals = pd.to_numeric(df[src_col], errors="raise").to_numpy(dtype=float)
        if not np.isfinite(vals).all() or np.any((vals % 1.0) != 0.0):
            raise DomainValidationError(f"Column {src_col} contains non-integer or non-finite values.")
        df[dst_col] = vals.astype(np.int64)

    df["mean_c"] = pd.to_numeric(df["mean_c"], errors="raise").astype(float)
    df["mean_t"] = pd.to_numeric(df["mean_t"], errors="raise").astype(float)
    df["var_c"] = pd.to_numeric(df["variance_c"], errors="coerce").astype(float)
    df["var_t"] = pd.to_numeric(df["variance_t"], errors="coerce").astype(float)

    # Assign aligned integer look (1..K) by dense-ranking time_since_start per experiment_id
    df["look"] = (
        df.groupby("experiment_id")["time_since_start"]
        .rank(method="dense")
        .astype(np.int64)
    )

    norm_df = (
        df[
            [
                "experiment_id",
                "arm_id",
                "metric_id",
                "look",
                "time_since_start",
                "n_c",
                "n_t",
                "mean_c",
                "mean_t",
                "var_c",
                "var_t",
            ]
        ]
        .sort_values(["experiment_id", "arm_id", "metric_id", "look"])
        .reset_index(drop=True)
    )

    quality = validate_checkpoints_df(norm_df)

    if strict_benchmark and (
        quality.experiment_count != ASOS_BENCHMARK["experiments"]
        or quality.row_count != ASOS_BENCHMARK["rows"]
        or quality.series_count != ASOS_BENCHMARK["series"]
        or quality.arm_count != ASOS_BENCHMARK["arms"]
    ):
        raise DomainValidationError(
            "ASOS benchmark validation failed: expected "
            f"{ASOS_BENCHMARK}, got experiments={quality.experiment_count}, "
            f"rows={quality.row_count}, series={quality.series_count}, arms={quality.arm_count}."
        )

    source_hash = _sha256_file(parquet_path)
    resolved_batch_id = batch_id or f"asos_{source_hash[:12]}"

    checkpoints = tuple(
        CheckpointRecord(
            batch_id=resolved_batch_id,
            experiment_id=str(row.experiment_id),
            arm_id=str(row.arm_id),
            metric_id=str(row.metric_id),
            look=int(row.look),
            time_since_start=float(row.time_since_start),
            n_c=int(row.n_c),
            n_t=int(row.n_t),
            mean_c=float(row.mean_c),
            mean_t=float(row.mean_t),
            var_c=None if pd.isna(row.var_c) else float(row.var_c),
            var_t=None if pd.isna(row.var_t) else float(row.var_t),
        )
        for row in norm_df.itertuples(index=False)
    )

    batch = BatchRecord(
        batch_id=resolved_batch_id,
        source="asos_parquet",
        source_hash=source_hash,
        row_count=quality.row_count,
        check_status="PASSED",
    )
    plans = build_retrospective_plans(resolved_batch_id, norm_df, plans_cfg=plans_cfg)
    return BatchPayload(batch=batch, checkpoints=checkpoints, plans=plans, quality=quality)
