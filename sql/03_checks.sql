-- Batch Data Quality & 99-Arm Endpoint SRM Validation Queries
-- Execute with :batch_id bound parameter or inspect latest batch.

-- 1. Batch summary counts and anomaly inventory
SELECT
    b.batch_id,
    b.source,
    b.row_count AS declared_rows,
    COUNT(c.*) AS actual_rows,
    COUNT(DISTINCT c.experiment_id) AS experiment_count,
    COUNT(DISTINCT (c.experiment_id, c.arm_id)) AS arm_count,
    COUNT(DISTINCT (c.experiment_id, c.arm_id, c.metric_id)) AS series_count,
    SUM(CASE WHEN s.flag_missing_var THEN 1 ELSE 0 END) AS missing_var_rows,
    SUM(CASE WHEN s.flag_sample_rollback THEN 1 ELSE 0 END) AS sample_rollback_rows,
    SUM(CASE WHEN s.flag_zero_var_both THEN 1 ELSE 0 END) AS zero_var_both_rows,
    SUM(CASE WHEN s.flag_zero_var_one_side THEN 1 ELSE 0 END) AS zero_var_one_side_rows,
    SUM(CASE WHEN s.flag_low_sample THEN 1 ELSE 0 END) AS low_sample_rows
FROM audit.batch b
JOIN exp.checkpoint c ON c.batch_id = b.batch_id
JOIN exp.v_series s
  ON s.batch_id = c.batch_id
 AND s.experiment_id = c.experiment_id
 AND s.arm_id = c.arm_id
 AND s.metric_id = c.metric_id
 AND s.look = c.look
GROUP BY b.batch_id, b.source, b.row_count
ORDER BY b.loaded_at DESC;

-- 2. Full arm-level endpoint SRM inventory (1 row per experiment_id, arm_id; 99 rows on real ASOS)
WITH arm_final AS (
    SELECT
        batch_id,
        experiment_id,
        arm_id,
        MAX(look) AS final_look
    FROM exp.v_arm_counts
    GROUP BY batch_id, experiment_id, arm_id
)
SELECT
    ac.batch_id,
    ac.experiment_id,
    ac.arm_id,
    ac.look AS final_look,
    ac.n_c,
    ac.n_t,
    ac.count_conflict,
    CASE
        WHEN ac.count_conflict OR (ac.n_c + ac.n_t) < 10 THEN NULL
        ELSE POWER((ac.n_t - ac.n_c)::DOUBLE PRECISION, 2) / (ac.n_c + ac.n_t)::DOUBLE PRECISION
    END AS srm_chi2,
    CASE
        WHEN ac.count_conflict OR (ac.n_c + ac.n_t) < 10 THEN 'SRM_UNKNOWN'
        WHEN POWER((ac.n_t - ac.n_c)::DOUBLE PRECISION, 2) / (ac.n_c + ac.n_t)::DOUBLE PRECISION > 10.827566170662733 THEN 'SRM_FAIL'
        ELSE 'SRM_PASS'
    END AS srm_status
FROM exp.v_arm_counts ac
JOIN arm_final af
  ON af.batch_id = ac.batch_id
 AND af.experiment_id = ac.experiment_id
 AND af.arm_id = ac.arm_id
 AND af.final_look = ac.look
ORDER BY ac.batch_id, ac.experiment_id, ac.arm_id;
