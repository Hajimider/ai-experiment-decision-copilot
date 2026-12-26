-- PostgreSQL 18 Schema for AI Experiment Decision Copilot
-- Enforces primary keys, finiteness/non-negativity constraints, read-only plans, and append-only audits.

CREATE SCHEMA IF NOT EXISTS audit;
CREATE SCHEMA IF NOT EXISTS exp;

-- 1. Batch ingestion audit table (idempotent per source + source_hash)
CREATE TABLE IF NOT EXISTS audit.batch (
    batch_id     TEXT PRIMARY KEY,
    source       TEXT NOT NULL,
    source_hash  TEXT NOT NULL,
    row_count    BIGINT NOT NULL CHECK (row_count >= 0),
    loaded_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    check_status TEXT NOT NULL CHECK (check_status IN ('PENDING', 'PASSED', 'FAILED')),
    CONSTRAINT uq_audit_batch_source_hash UNIQUE (source, source_hash)
);

-- 2. Cumulative experiment checkpoints (sample variance convention)
CREATE TABLE IF NOT EXISTS exp.checkpoint (
    batch_id         TEXT NOT NULL REFERENCES audit.batch(batch_id) ON DELETE RESTRICT,
    experiment_id    TEXT NOT NULL CHECK (length(trim(experiment_id)) > 0),
    arm_id           TEXT NOT NULL CHECK (length(trim(arm_id)) > 0),
    metric_id        TEXT NOT NULL CHECK (length(trim(metric_id)) > 0),
    look             INTEGER NOT NULL CHECK (look >= 1),
    time_since_start DOUBLE PRECISION,
    n_c              BIGINT NOT NULL CHECK (n_c >= 0),
    n_t              BIGINT NOT NULL CHECK (n_t >= 0),
    mean_c           DOUBLE PRECISION NOT NULL CHECK (
        mean_c = mean_c
        AND mean_c <> 'Infinity'::double precision
        AND mean_c <> '-Infinity'::double precision
    ),
    mean_t           DOUBLE PRECISION NOT NULL CHECK (
        mean_t = mean_t
        AND mean_t <> 'Infinity'::double precision
        AND mean_t <> '-Infinity'::double precision
    ),
    var_c            DOUBLE PRECISION CHECK (
        var_c IS NULL OR (
            var_c >= 0
            AND var_c = var_c
            AND var_c <> 'Infinity'::double precision
        )
    ),
    var_t            DOUBLE PRECISION CHECK (
        var_t IS NULL OR (
            var_t >= 0
            AND var_t = var_t
            AND var_t <> 'Infinity'::double precision
        )
    ),
    PRIMARY KEY (batch_id, experiment_id, arm_id, metric_id, look)
);

CREATE INDEX IF NOT EXISTS idx_checkpoint_exp_look
    ON exp.checkpoint (batch_id, experiment_id, look);

-- 3. Frozen pre-registered experiment plans (immutable versions)
CREATE TABLE IF NOT EXISTS exp.plan (
    plan_id        TEXT NOT NULL CHECK (length(trim(plan_id)) > 0),
    version        INTEGER NOT NULL CHECK (version >= 1),
    batch_id       TEXT NOT NULL REFERENCES audit.batch(batch_id) ON DELETE RESTRICT,
    experiment_id  TEXT NOT NULL CHECK (length(trim(experiment_id)) > 0),
    arm_id         TEXT NOT NULL CHECK (length(trim(arm_id)) > 0),
    primary_metric TEXT NOT NULL CHECK (length(trim(primary_metric)) > 0),
    direction      SMALLINT NOT NULL CHECK (direction IN (-1, 1)),
    delta_min      DOUBLE PRECISION NOT NULL DEFAULT 0.0 CHECK (delta_min >= 0.0),
    method         TEXT NOT NULL CHECK (method IN ('fixed_welch', 'msprt', 'obf')),
    final_look     INTEGER NOT NULL CHECK (final_look >= 1),
    alpha          DOUBLE PRECISION NOT NULL DEFAULT 0.05 CHECK (alpha > 0.0 AND alpha < 0.5),
    alpha_srm      DOUBLE PRECISION NOT NULL DEFAULT 0.001 CHECK (alpha_srm > 0.0 AND alpha_srm < 0.5),
    family         JSONB NOT NULL,
    parameters     JSONB NOT NULL DEFAULT '{}'::jsonb,
    scope          TEXT NOT NULL CHECK (scope IN ('prospective', 'retrospective')),
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (plan_id, version)
);

CREATE OR REPLACE FUNCTION exp.prevent_plan_mutation()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'exp.plan versions are immutable; insert a new version instead.';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_plan_immutable ON exp.plan;
CREATE TRIGGER trg_plan_immutable
BEFORE UPDATE OR DELETE ON exp.plan
FOR EACH ROW EXECUTE FUNCTION exp.prevent_plan_mutation();

-- 4. Append-only decision & verification audit log
CREATE TABLE IF NOT EXISTS audit.decision (
    trace_id        TEXT PRIMARY KEY,
    batch_id        TEXT,
    plan_id         TEXT,
    plan_version    INTEGER,
    as_of_look      INTEGER,
    tool_version    TEXT NOT NULL,
    mode            TEXT NOT NULL,
    evidence_digest TEXT NOT NULL,
    action          TEXT NOT NULL,
    reason_code     TEXT NOT NULL,
    review_only     BOOLEAN NOT NULL DEFAULT TRUE,
    status          TEXT NOT NULL DEFAULT 'ACCEPTED' CHECK (status IN ('ACCEPTED', 'REJECTED')),
    detail          JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE OR REPLACE FUNCTION audit.prevent_decision_mutation()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'audit.decision is append-only.';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_decision_append_only ON audit.decision;
CREATE TRIGGER trg_decision_append_only
BEFORE UPDATE OR DELETE ON audit.decision
FOR EACH ROW EXECUTE FUNCTION audit.prevent_decision_mutation();
