-- PostgreSQL 18 Analytical Views
-- Strictly prevents future leakage: only LAG over prior looks is permitted, never LEAD or final look values.

CREATE OR REPLACE VIEW exp.v_series AS
WITH lagged AS (
    SELECT
        c.batch_id,
        c.experiment_id,
        c.arm_id,
        c.metric_id,
        c.look,
        c.time_since_start,
        c.n_c,
        c.n_t,
        c.mean_c,
        c.mean_t,
        c.var_c,
        c.var_t,
        LAG(c.n_c) OVER (
            PARTITION BY c.batch_id, c.experiment_id, c.arm_id, c.metric_id
            ORDER BY c.look
        ) AS prev_n_c,
        LAG(c.n_t) OVER (
            PARTITION BY c.batch_id, c.experiment_id, c.arm_id, c.metric_id
            ORDER BY c.look
        ) AS prev_n_t
    FROM exp.checkpoint c
)
SELECT
    batch_id,
    experiment_id,
    arm_id,
    metric_id,
    look,
    time_since_start,
    n_c,
    n_t,
    mean_c,
    mean_t,
    var_c,
    var_t,
    prev_n_c,
    prev_n_t,
    (var_c IS NULL OR var_t IS NULL) AS flag_missing_var,
    (var_c = 0.0 AND var_t = 0.0) AS flag_zero_var_both,
    ((var_c = 0.0 AND var_t > 0.0) OR (var_c > 0.0 AND var_t = 0.0)) AS flag_zero_var_one_side,
    ((prev_n_c IS NOT NULL AND n_c < prev_n_c) OR (prev_n_t IS NOT NULL AND n_t < prev_n_t)) AS flag_sample_rollback,
    (n_c < 2 OR n_t < 2) AS flag_low_sample
FROM lagged;

CREATE OR REPLACE VIEW exp.v_arm_counts AS
SELECT
    batch_id,
    experiment_id,
    arm_id,
    look,
    MIN(n_c) AS n_c,
    MIN(n_t) AS n_t,
    COUNT(*)::INTEGER AS metric_count,
    (COUNT(DISTINCT n_c) > 1 OR COUNT(DISTINCT n_t) > 1) AS count_conflict
FROM exp.checkpoint
GROUP BY batch_id, experiment_id, arm_id, look;
