"""Repository abstraction with InMemory (unit/demo) and PostgreSQL 18 (psycopg2 + COPY) backends."""

from __future__ import annotations

import io
import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

from experiment_copilot.config import (
    NotFoundError,
    SnapshotConflictError,
    UpstreamUnavailableError,
)


@dataclass(frozen=True)
class BatchRecord:
    batch_id: str
    source: str
    source_hash: str
    row_count: int
    check_status: str = "PASSED"
    loaded_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


@dataclass(frozen=True)
class CheckpointRecord:
    batch_id: str
    experiment_id: str
    arm_id: str
    metric_id: str
    look: int
    time_since_start: float | None
    n_c: int
    n_t: int
    mean_c: float
    mean_t: float
    var_c: float | None
    var_t: float | None


@dataclass(frozen=True)
class SeriesPointRecord:
    batch_id: str
    experiment_id: str
    arm_id: str
    metric_id: str
    look: int
    time_since_start: float | None
    n_c: int
    n_t: int
    mean_c: float
    mean_t: float
    var_c: float | None
    var_t: float | None
    prev_n_c: int | None
    prev_n_t: int | None
    flags: tuple[str, ...] = ()


@dataclass(frozen=True)
class ArmCountRecord:
    batch_id: str
    experiment_id: str
    arm_id: str
    look: int
    n_c: int
    n_t: int
    metric_count: int
    count_conflict: bool


@dataclass(frozen=True)
class PlanRecord:
    plan_id: str
    version: int
    batch_id: str
    experiment_id: str
    arm_id: str
    primary_metric: str
    direction: int
    delta_min: float
    method: str
    final_look: int
    alpha: float
    alpha_srm: float
    family: tuple[dict[str, str], ...]
    parameters: dict[str, Any]
    scope: str


@dataclass(frozen=True)
class DecisionAuditRecord:
    trace_id: str
    batch_id: str | None
    plan_id: str | None
    plan_version: int | None
    as_of_look: int | None
    tool_version: str
    mode: str
    evidence_digest: str
    action: str
    reason_code: str
    review_only: bool
    status: str = "ACCEPTED"
    detail: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class ExperimentRepository(Protocol):
    """Read/write repository contract shared by InMemory and PostgreSQL 18 backends."""

    @property
    def data_source(self) -> str: ...

    def is_ready(self) -> bool: ...

    def get_batch(self, batch_id: str) -> BatchRecord: ...

    def get_latest_batch(self) -> BatchRecord | None: ...

    def list_experiments(
        self, batch_id: str, *, offset: int = 0, limit: int = 50
    ) -> tuple[list[dict[str, Any]], int]: ...

    def get_series(
        self,
        batch_id: str,
        experiment_id: str,
        arm_id: str,
        metric_id: str,
        as_of_look: int,
    ) -> list[SeriesPointRecord]: ...

    def get_arm_count(
        self,
        batch_id: str,
        experiment_id: str,
        arm_id: str,
        look: int,
    ) -> ArmCountRecord | None: ...

    def get_all_arm_endpoint_counts(self, batch_id: str) -> list[ArmCountRecord]: ...

    def get_family_points_at_look(
        self,
        batch_id: str,
        experiment_id: str,
        family: Sequence[dict[str, str]],
        as_of_look: int,
    ) -> dict[tuple[str, str], SeriesPointRecord | None]: ...

    def get_plan(self, plan_id: str, version: int) -> PlanRecord: ...

    def list_plans(self, batch_id: str) -> list[PlanRecord]: ...

    def record_decision_audit(self, audit: DecisionAuditRecord) -> None: ...

    def list_decision_audits(self) -> list[DecisionAuditRecord]: ...


def _compute_point_flags(
    cp: CheckpointRecord,
    prev_n_c: int | None,
    prev_n_t: int | None,
) -> tuple[str, ...]:
    flags: list[str] = []
    if cp.var_c is None or cp.var_t is None:
        flags.append("MISSING_VARIANCE")
    elif cp.var_c == 0.0 and cp.var_t == 0.0:
        flags.append("ZERO_VARIANCE_BOTH")
    elif (cp.var_c == 0.0) ^ (cp.var_t == 0.0):
        flags.append("ONE_SIDED_ZERO_VARIANCE")
    if (prev_n_c is not None and cp.n_c < prev_n_c) or (
        prev_n_t is not None and cp.n_t < prev_n_t
    ):
        flags.append("SAMPLE_ROLLBACK")
    if cp.n_c < 2 or cp.n_t < 2:
        flags.append("INSUFFICIENT_SAMPLE")
    return tuple(flags)


class InMemoryRepository:
    """Zero-dependency in-memory repository preserving exact PostgreSQL view semantics."""

    def __init__(self, data_source: str = "demo") -> None:
        self._data_source = data_source
        self._batches: dict[str, BatchRecord] = {}
        self._source_hash_index: dict[tuple[str, str], str] = {}
        self._checkpoints: dict[str, list[CheckpointRecord]] = {}
        self._plans: dict[tuple[str, int], PlanRecord] = {}
        self._audits: list[DecisionAuditRecord] = []

    @property
    def data_source(self) -> str:
        return self._data_source

    def is_ready(self) -> bool:
        return any(b.check_status == "PASSED" for b in self._batches.values())

    def load_batch(
        self,
        batch: BatchRecord,
        checkpoints: Sequence[CheckpointRecord],
        plans: Sequence[PlanRecord],
    ) -> bool:
        """Idempotently load a batch; returns True if inserted, False if already present."""
        key = (batch.source, batch.source_hash)
        if key in self._source_hash_index:
            return False
        if batch.batch_id in self._batches:
            raise SnapshotConflictError(
                f"Batch ID {batch.batch_id!r} already exists with a different source hash."
            )
        self._batches[batch.batch_id] = batch
        self._source_hash_index[key] = batch.batch_id
        self._checkpoints[batch.batch_id] = sorted(
            checkpoints,
            key=lambda c: (c.experiment_id, c.arm_id, c.metric_id, c.look),
        )
        for plan in plans:
            pkey = (plan.plan_id, plan.version)
            if pkey in self._plans:
                existing = self._plans[pkey]
                if existing != plan:
                    raise SnapshotConflictError(
                        f"Immutable plan ({plan.plan_id}, v{plan.version}) already exists."
                    )
            else:
                self._plans[pkey] = plan
        return True

    def get_batch(self, batch_id: str) -> BatchRecord:
        batch = self._batches.get(batch_id)
        if batch is None:
            raise NotFoundError(f"Batch not found: {batch_id}")
        return batch

    def get_latest_batch(self) -> BatchRecord | None:
        if not self._batches:
            return None
        return list(self._batches.values())[-1]

    def list_experiments(
        self, batch_id: str, *, offset: int = 0, limit: int = 50
    ) -> tuple[list[dict[str, Any]], int]:
        self.get_batch(batch_id)
        cps = self._checkpoints.get(batch_id, [])
        exp_map: dict[str, dict[str, set[str]]] = {}
        for cp in cps:
            bucket = exp_map.setdefault(cp.experiment_id, {"arms": set(), "metrics": set()})
            bucket["arms"].add(cp.arm_id)
            bucket["metrics"].add(cp.metric_id)

        plan_map: dict[str, list[str]] = {}
        for p in self._plans.values():
            if p.batch_id == batch_id:
                plan_map.setdefault(p.experiment_id, []).append(p.plan_id)

        exp_ids = sorted(exp_map.keys())
        total = len(exp_ids)
        page_ids = exp_ids[offset : offset + limit]
        items = [
            {
                "batch_id": batch_id,
                "experiment_id": eid,
                "arms": sorted(exp_map[eid]["arms"]),
                "metrics": sorted(exp_map[eid]["metrics"]),
                "plan_ids": sorted(set(plan_map.get(eid, []))),
            }
            for eid in page_ids
        ]
        return items, total

    def get_series(
        self,
        batch_id: str,
        experiment_id: str,
        arm_id: str,
        metric_id: str,
        as_of_look: int,
    ) -> list[SeriesPointRecord]:
        self.get_batch(batch_id)
        cps = [
            cp
            for cp in self._checkpoints.get(batch_id, [])
            if cp.experiment_id == experiment_id
            and cp.arm_id == arm_id
            and cp.metric_id == metric_id
            and cp.look <= as_of_look
        ]
        cps.sort(key=lambda c: c.look)
        points: list[SeriesPointRecord] = []
        prev_nc: int | None = None
        prev_nt: int | None = None
        for cp in cps:
            flags = _compute_point_flags(cp, prev_nc, prev_nt)
            points.append(
                SeriesPointRecord(
                    batch_id=cp.batch_id,
                    experiment_id=cp.experiment_id,
                    arm_id=cp.arm_id,
                    metric_id=cp.metric_id,
                    look=cp.look,
                    time_since_start=cp.time_since_start,
                    n_c=cp.n_c,
                    n_t=cp.n_t,
                    mean_c=cp.mean_c,
                    mean_t=cp.mean_t,
                    var_c=cp.var_c,
                    var_t=cp.var_t,
                    prev_n_c=prev_nc,
                    prev_n_t=prev_nt,
                    flags=flags,
                )
            )
            prev_nc = cp.n_c
            prev_nt = cp.n_t
        return points

    def get_arm_count(
        self,
        batch_id: str,
        experiment_id: str,
        arm_id: str,
        look: int,
    ) -> ArmCountRecord | None:
        self.get_batch(batch_id)
        rows = [
            cp
            for cp in self._checkpoints.get(batch_id, [])
            if cp.experiment_id == experiment_id and cp.arm_id == arm_id and cp.look == look
        ]
        if not rows:
            return None
        nc_vals = {r.n_c for r in rows}
        nt_vals = {r.n_t for r in rows}
        return ArmCountRecord(
            batch_id=batch_id,
            experiment_id=experiment_id,
            arm_id=arm_id,
            look=look,
            n_c=min(nc_vals),
            n_t=min(nt_vals),
            metric_count=len(rows),
            count_conflict=(len(nc_vals) > 1 or len(nt_vals) > 1),
        )

    def get_all_arm_endpoint_counts(self, batch_id: str) -> list[ArmCountRecord]:
        self.get_batch(batch_id)
        max_look: dict[tuple[str, str], int] = {}
        for cp in self._checkpoints.get(batch_id, []):
            key = (cp.experiment_id, cp.arm_id)
            if key not in max_look or cp.look > max_look[key]:
                max_look[key] = cp.look

        out: list[ArmCountRecord] = []
        for (exp_id, arm_id), lk in sorted(max_look.items()):
            rec = self.get_arm_count(batch_id, exp_id, arm_id, lk)
            if rec is not None:
                out.append(rec)
        return out

    def get_family_points_at_look(
        self,
        batch_id: str,
        experiment_id: str,
        family: Sequence[dict[str, str]],
        as_of_look: int,
    ) -> dict[tuple[str, str], SeriesPointRecord | None]:
        result: dict[tuple[str, str], SeriesPointRecord | None] = {}
        for member in family:
            arm_id = member["arm_id"]
            metric_id = member["metric_id"]
            series = self.get_series(batch_id, experiment_id, arm_id, metric_id, as_of_look)
            exact = next((p for p in reversed(series) if p.look == as_of_look), None)
            result[(arm_id, metric_id)] = exact
        return result

    def get_plan(self, plan_id: str, version: int) -> PlanRecord:
        plan = self._plans.get((plan_id, version))
        if plan is None:
            raise NotFoundError(f"Plan not found: ({plan_id}, v{version})")
        return plan

    def list_plans(self, batch_id: str) -> list[PlanRecord]:
        self.get_batch(batch_id)
        return sorted(
            [p for p in self._plans.values() if p.batch_id == batch_id],
            key=lambda p: (p.experiment_id, p.plan_id, p.version),
        )

    def record_decision_audit(self, audit: DecisionAuditRecord) -> None:
        self._audits.append(audit)

    def list_decision_audits(self) -> list[DecisionAuditRecord]:
        return list(self._audits)


class PostgresRepository:
    """PostgreSQL 18 repository using psycopg2, parameterized queries, and COPY FROM STDIN."""

    def __init__(self, database_url: str, data_source: str = "postgres") -> None:
        self._database_url = database_url
        self._data_source = data_source

    @property
    def data_source(self) -> str:
        return self._data_source

    def _connect(self) -> Any:
        try:
            import psycopg2
        except ImportError as exc:
            raise UpstreamUnavailableError("psycopg2 is not installed.") from exc
        try:
            return psycopg2.connect(self._database_url)
        except Exception as exc:
            raise UpstreamUnavailableError(f"PostgreSQL connection failed: {exc}") from exc

    def apply_sql_files(self, sql_dir: Path) -> None:
        """Apply schema and view DDL files idempotently."""
        with self._connect() as conn, conn.cursor() as cur:
            for name in ("01_schema.sql", "02_views.sql"):
                sql_path = sql_dir / name
                cur.execute(sql_path.read_text(encoding="utf-8"))
            conn.commit()

    def is_ready(self) -> bool:
        try:
            with self._connect() as conn, conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) FROM audit.batch WHERE check_status = %s",
                    ("PASSED",),
                )
                row = cur.fetchone()
                return bool(row and row[0] > 0)
        except Exception:
            return False

    def load_batch(
        self,
        batch: BatchRecord,
        checkpoints: Sequence[CheckpointRecord],
        plans: Sequence[PlanRecord],
    ) -> bool:
        """Idempotently ingest batch via COPY FROM STDIN and insert frozen plans."""
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT batch_id FROM audit.batch WHERE source = %s AND source_hash = %s",
                (batch.source, batch.source_hash),
            )
            if cur.fetchone() is not None:
                return False

            cur.execute(
                """
                INSERT INTO audit.batch (batch_id, source, source_hash, row_count, check_status)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (batch.batch_id, batch.source, batch.source_hash, batch.row_count, "PENDING"),
            )

            buf = io.StringIO()
            for cp in checkpoints:
                t_val = r"\N" if cp.time_since_start is None else str(cp.time_since_start)
                vc_val = r"\N" if cp.var_c is None else str(cp.var_c)
                vt_val = r"\N" if cp.var_t is None else str(cp.var_t)
                buf.write(
                    f"{cp.batch_id}\t{cp.experiment_id}\t{cp.arm_id}\t{cp.metric_id}\t"
                    f"{cp.look}\t{t_val}\t{cp.n_c}\t{cp.n_t}\t{cp.mean_c}\t{cp.mean_t}\t"
                    f"{vc_val}\t{vt_val}\n"
                )
            buf.seek(0)
            cur.copy_expert(
                """
                COPY exp.checkpoint (
                    batch_id, experiment_id, arm_id, metric_id, look, time_since_start,
                    n_c, n_t, mean_c, mean_t, var_c, var_t
                ) FROM STDIN WITH (FORMAT text, NULL '\\N')
                """,
                buf,
            )

            for p in plans:
                cur.execute(
                    """
                    INSERT INTO exp.plan (
                        plan_id, version, batch_id, experiment_id, arm_id, primary_metric,
                        direction, delta_min, method, final_look, alpha, alpha_srm,
                        family, parameters, scope
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s)
                    ON CONFLICT (plan_id, version) DO NOTHING
                    """,
                    (
                        p.plan_id,
                        p.version,
                        p.batch_id,
                        p.experiment_id,
                        p.arm_id,
                        p.primary_metric,
                        p.direction,
                        p.delta_min,
                        p.method,
                        p.final_look,
                        p.alpha,
                        p.alpha_srm,
                        json.dumps(list(p.family)),
                        json.dumps(p.parameters),
                        p.scope,
                    ),
                )

            cur.execute(
                "SELECT COUNT(*) FROM exp.checkpoint WHERE batch_id = %s",
                (batch.batch_id,),
            )
            inserted_rows = int(cur.fetchone()[0])
            status = "PASSED" if inserted_rows == batch.row_count else "FAILED"
            cur.execute(
                "UPDATE audit.batch SET check_status = %s WHERE batch_id = %s",
                (status, batch.batch_id),
            )
            conn.commit()
            return True

    def get_batch(self, batch_id: str) -> BatchRecord:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT batch_id, source, source_hash, row_count, check_status, loaded_at
                FROM audit.batch WHERE batch_id = %s
                """,
                (batch_id,),
            )
            row = cur.fetchone()
            if row is None:
                raise NotFoundError(f"Batch not found: {batch_id}")
            return BatchRecord(
                batch_id=row[0],
                source=row[1],
                source_hash=row[2],
                row_count=int(row[3]),
                check_status=row[4],
                loaded_at=row[5].isoformat(),
            )

    def get_latest_batch(self) -> BatchRecord | None:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT batch_id, source, source_hash, row_count, check_status, loaded_at
                FROM audit.batch
                WHERE check_status = 'PASSED'
                ORDER BY loaded_at DESC
                LIMIT 1
                """
            )
            row = cur.fetchone()
            if row is None:
                return None
            return BatchRecord(
                batch_id=row[0],
                source=row[1],
                source_hash=row[2],
                row_count=int(row[3]),
                check_status=row[4],
                loaded_at=row[5].isoformat(),
            )

    def list_experiments(
        self, batch_id: str, *, offset: int = 0, limit: int = 50
    ) -> tuple[list[dict[str, Any]], int]:
        self.get_batch(batch_id)
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(DISTINCT experiment_id) FROM exp.v_series WHERE batch_id = %s",
                (batch_id,),
            )
            total = int(cur.fetchone()[0])

            cur.execute(
                """
                SELECT
                    s.experiment_id,
                    ARRAY_AGG(DISTINCT s.arm_id ORDER BY s.arm_id) AS arms,
                    ARRAY_AGG(DISTINCT s.metric_id ORDER BY s.metric_id) AS metrics
                FROM exp.v_series s
                WHERE s.batch_id = %s
                GROUP BY s.experiment_id
                ORDER BY s.experiment_id
                OFFSET %s LIMIT %s
                """,
                (batch_id, offset, limit),
            )
            rows = cur.fetchall()
            items: list[dict[str, Any]] = []
            for exp_id, arms, metrics in rows:
                cur.execute(
                    """
                    SELECT DISTINCT plan_id FROM exp.plan
                    WHERE batch_id = %s AND experiment_id = %s
                    ORDER BY plan_id
                    """,
                    (batch_id, exp_id),
                )
                plan_ids = [r[0] for r in cur.fetchall()]
                items.append(
                    {
                        "batch_id": batch_id,
                        "experiment_id": exp_id,
                        "arms": list(arms),
                        "metrics": list(metrics),
                        "plan_ids": plan_ids,
                    }
                )
            return items, total

    def get_series(
        self,
        batch_id: str,
        experiment_id: str,
        arm_id: str,
        metric_id: str,
        as_of_look: int,
    ) -> list[SeriesPointRecord]:
        self.get_batch(batch_id)
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    batch_id, experiment_id, arm_id, metric_id, look, time_since_start,
                    n_c, n_t, mean_c, mean_t, var_c, var_t, prev_n_c, prev_n_t,
                    flag_missing_var, flag_zero_var_both, flag_zero_var_one_side,
                    flag_sample_rollback, flag_low_sample
                FROM exp.v_series
                WHERE batch_id = %s
                  AND experiment_id = %s
                  AND arm_id = %s
                  AND metric_id = %s
                  AND look <= %s
                ORDER BY look ASC
                """,
                (batch_id, experiment_id, arm_id, metric_id, as_of_look),
            )
            points: list[SeriesPointRecord] = []
            for r in cur.fetchall():
                flags: list[str] = []
                if r[14]:
                    flags.append("MISSING_VARIANCE")
                if r[15]:
                    flags.append("ZERO_VARIANCE_BOTH")
                if r[16]:
                    flags.append("ONE_SIDED_ZERO_VARIANCE")
                if r[17]:
                    flags.append("SAMPLE_ROLLBACK")
                if r[18]:
                    flags.append("INSUFFICIENT_SAMPLE")
                points.append(
                    SeriesPointRecord(
                        batch_id=r[0],
                        experiment_id=r[1],
                        arm_id=r[2],
                        metric_id=r[3],
                        look=int(r[4]),
                        time_since_start=None if r[5] is None else float(r[5]),
                        n_c=int(r[6]),
                        n_t=int(r[7]),
                        mean_c=float(r[8]),
                        mean_t=float(r[9]),
                        var_c=None if r[10] is None else float(r[10]),
                        var_t=None if r[11] is None else float(r[11]),
                        prev_n_c=None if r[12] is None else int(r[12]),
                        prev_n_t=None if r[13] is None else int(r[13]),
                        flags=tuple(flags),
                    )
                )
            return points

    def get_arm_count(
        self,
        batch_id: str,
        experiment_id: str,
        arm_id: str,
        look: int,
    ) -> ArmCountRecord | None:
        self.get_batch(batch_id)
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT batch_id, experiment_id, arm_id, look, n_c, n_t, metric_count, count_conflict
                FROM exp.v_arm_counts
                WHERE batch_id = %s AND experiment_id = %s AND arm_id = %s AND look = %s
                """,
                (batch_id, experiment_id, arm_id, look),
            )
            r = cur.fetchone()
            if r is None:
                return None
            return ArmCountRecord(
                batch_id=r[0],
                experiment_id=r[1],
                arm_id=r[2],
                look=int(r[3]),
                n_c=int(r[4]),
                n_t=int(r[5]),
                metric_count=int(r[6]),
                count_conflict=bool(r[7]),
            )

    def get_all_arm_endpoint_counts(self, batch_id: str) -> list[ArmCountRecord]:
        self.get_batch(batch_id)
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                WITH arm_final AS (
                    SELECT batch_id, experiment_id, arm_id, MAX(look) AS final_look
                    FROM exp.v_arm_counts
                    WHERE batch_id = %s
                    GROUP BY batch_id, experiment_id, arm_id
                )
                SELECT ac.batch_id, ac.experiment_id, ac.arm_id, ac.look,
                       ac.n_c, ac.n_t, ac.metric_count, ac.count_conflict
                FROM exp.v_arm_counts ac
                JOIN arm_final af
                  ON af.batch_id = ac.batch_id
                 AND af.experiment_id = ac.experiment_id
                 AND af.arm_id = ac.arm_id
                 AND af.final_look = ac.look
                ORDER BY ac.experiment_id, ac.arm_id
                """,
                (batch_id,),
            )
            return [
                ArmCountRecord(
                    batch_id=r[0],
                    experiment_id=r[1],
                    arm_id=r[2],
                    look=int(r[3]),
                    n_c=int(r[4]),
                    n_t=int(r[5]),
                    metric_count=int(r[6]),
                    count_conflict=bool(r[7]),
                )
                for r in cur.fetchall()
            ]

    def get_family_points_at_look(
        self,
        batch_id: str,
        experiment_id: str,
        family: Sequence[dict[str, str]],
        as_of_look: int,
    ) -> dict[tuple[str, str], SeriesPointRecord | None]:
        out: dict[tuple[str, str], SeriesPointRecord | None] = {}
        for member in family:
            arm_id = member["arm_id"]
            metric_id = member["metric_id"]
            series = self.get_series(batch_id, experiment_id, arm_id, metric_id, as_of_look)
            out[(arm_id, metric_id)] = next(
                (p for p in reversed(series) if p.look == as_of_look), None
            )
        return out

    def get_plan(self, plan_id: str, version: int) -> PlanRecord:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT plan_id, version, batch_id, experiment_id, arm_id, primary_metric,
                       direction, delta_min, method, final_look, alpha, alpha_srm,
                       family, parameters, scope
                FROM exp.plan
                WHERE plan_id = %s AND version = %s
                """,
                (plan_id, version),
            )
            r = cur.fetchone()
            if r is None:
                raise NotFoundError(f"Plan not found: ({plan_id}, v{version})")
            return PlanRecord(
                plan_id=r[0],
                version=int(r[1]),
                batch_id=r[2],
                experiment_id=r[3],
                arm_id=r[4],
                primary_metric=r[5],
                direction=int(r[6]),
                delta_min=float(r[7]),
                method=r[8],
                final_look=int(r[9]),
                alpha=float(r[10]),
                alpha_srm=float(r[11]),
                family=tuple(r[12]),
                parameters=dict(r[13]),
                scope=r[14],
            )

    def list_plans(self, batch_id: str) -> list[PlanRecord]:
        self.get_batch(batch_id)
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT plan_id, version, batch_id, experiment_id, arm_id, primary_metric,
                       direction, delta_min, method, final_look, alpha, alpha_srm,
                       family, parameters, scope
                FROM exp.plan
                WHERE batch_id = %s
                ORDER BY experiment_id, plan_id, version
                """,
                (batch_id,),
            )
            return [
                PlanRecord(
                    plan_id=r[0],
                    version=int(r[1]),
                    batch_id=r[2],
                    experiment_id=r[3],
                    arm_id=r[4],
                    primary_metric=r[5],
                    direction=int(r[6]),
                    delta_min=float(r[7]),
                    method=r[8],
                    final_look=int(r[9]),
                    alpha=float(r[10]),
                    alpha_srm=float(r[11]),
                    family=tuple(r[12]),
                    parameters=dict(r[13]),
                    scope=r[14],
                )
                for r in cur.fetchall()
            ]

    def record_decision_audit(self, audit: DecisionAuditRecord) -> None:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO audit.decision (
                    trace_id, batch_id, plan_id, plan_version, as_of_look,
                    tool_version, mode, evidence_digest, action, reason_code,
                    review_only, status, detail
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
                """,
                (
                    audit.trace_id,
                    audit.batch_id,
                    audit.plan_id,
                    audit.plan_version,
                    audit.as_of_look,
                    audit.tool_version,
                    audit.mode,
                    audit.evidence_digest,
                    audit.action,
                    audit.reason_code,
                    audit.review_only,
                    audit.status,
                    json.dumps(audit.detail, ensure_ascii=False),
                ),
            )
            conn.commit()

    def list_decision_audits(self) -> list[DecisionAuditRecord]:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT trace_id, batch_id, plan_id, plan_version, as_of_look,
                       tool_version, mode, evidence_digest, action, reason_code,
                       review_only, status, detail, created_at
                FROM audit.decision
                ORDER BY created_at DESC
                """
            )
            return [
                DecisionAuditRecord(
                    trace_id=r[0],
                    batch_id=r[1],
                    plan_id=r[2],
                    plan_version=r[3],
                    as_of_look=r[4],
                    tool_version=r[5],
                    mode=r[6],
                    evidence_digest=r[7],
                    action=r[8],
                    reason_code=r[9],
                    review_only=bool(r[10]),
                    status=r[11],
                    detail=dict(r[12]),
                    created_at=r[13].isoformat(),
                )
                for r in cur.fetchall()
            ]
