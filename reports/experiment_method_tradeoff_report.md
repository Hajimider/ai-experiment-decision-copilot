# Experiment Method Trade-Off, Failure Regimes & ASOS `review_only` Governance Report

> **Scope & Non-Claim Boundary**: This report combines (1) a deterministic Monte Carlo simulation (`seed=202604`, `n_sims=1000`, `N_total=10,000`, baseline variance `0.16`, `alpha=0.05`, `alpha_srm=0.001`) executed directly on the repository's statistical engines (`welch_test`, `check_srm`, `compute_obf_boundaries`, `msprt_sequence`, `adjust_pvalues`) and (2) a retrospective decision-boundary audit of the frozen ASOS public benchmark snapshot (`78` experiments, `24,153` checkpoints, `99` deduplicated arms, `198` frozen plans — all `198/198` marked `review_only=true`). **No live user-level product experiment execution, no user-level CUPED, and no online AI product-metric lift are claimed.**

---

## 1. Fixed-Horizon vs Sequential Trade-Offs (Clean Null & Power Benchmarks)

| Stress Regime | Method | Looks | Delta | Empirical Type-I | Empirical Power | Avg Looks | Exceeds 0.05? | Status | Mandatory `review_only` |
|---|---|---:|---:|---:|---:|---:|:---:|---|:---:|
| `clean_null` | `fixed_single_look` | 1 | 0.000 | 0.0490 | — | 1.00 | NO | `CONTROLLED` | NO |
| `clean_null` | `fixed_naive_peeking` | 5 | 0.000 | 0.1610 | — | 4.56 | YES | `FAILURE_NAIVE_PEEKING` | YES |
| `clean_null` | `fixed_naive_peeking` | 10 | 0.000 | 0.1960 | — | 8.81 | YES | `FAILURE_NAIVE_PEEKING` | YES |
| `clean_null` | `fixed_naive_peeking` | 20 | 0.000 | 0.2410 | — | 16.71 | YES | `FAILURE_NAIVE_PEEKING` | YES |
| `clean_null` | `obf_group_sequential` | 5 | 0.000 | 0.0380 | — | 4.98 | NO | `CONTROLLED` | NO |
| `clean_null` | `msprt_approx_sequential` | 10 | 0.000 | 0.0070 | — | 9.96 | NO | `CONTROLLED_APPROXIMATE` | YES |
| `power_delta_0.020` | `fixed_single_look` | 1 | 0.020 | — | 0.7070 | 1.00 | NO | `POWER_BENCHMARK` | NO |
| `power_delta_0.020` | `obf_group_sequential` | 5 | 0.020 | — | 0.7020 | 4.12 | NO | `POWER_BENCHMARK` | NO |
| `power_delta_0.020` | `msprt_approx_sequential` | 10 | 0.020 | — | 0.3640 | 8.90 | NO | `POWER_BENCHMARK` | YES |
| `power_delta_0.030` | `fixed_single_look` | 1 | 0.030 | — | 0.9680 | 1.00 | NO | `POWER_BENCHMARK` | NO |
| `power_delta_0.030` | `obf_group_sequential` | 5 | 0.030 | — | 0.9590 | 3.28 | NO | `POWER_BENCHMARK` | NO |
| `power_delta_0.030` | `msprt_approx_sequential` | 10 | 0.030 | — | 0.8060 | 6.86 | NO | `POWER_BENCHMARK` | YES |

**Key Takeaways**:
- **Naive peeking destroys Type-I control**: checking a fixed-horizon Welch test repeatedly at 5, 10, or 20 looks inflates empirical false positives far above `0.05` (classic peeking failure regime).
- **OBF group sequential (`5` looks)** preserves nominal `0.05` Type-I error while matching fixed-horizon power and stopping early on strong effects.
- **Approximate mSPRT (`10` looks, plug-in variance)** controls Type-I error conservatively under clean i.i.d. assumptions at the cost of lower fixed-horizon power, and MUST remain `review_only=true` (`APPROXIMATE_SEQUENTIAL`) when variance is estimated rather than known.

---

## 2. Stress & Failure Regimes (Variance Misspecification, SRM Distortion, Multiplicity)

| Stress Regime | Method | Metrics | Var Scale | Split | Empirical Type-I | Empirical Power | SRM Fail Rate | Exceeds 0.05? | Regime Status | Mandatory `review_only` |
|---|---|---:|---:|:---:|---:|---:|---:|:---:|---|:---:|
| `overdispersion_1.5x` | `fixed_single_look` | 1 | 1.5x | 50/50 | 0.1010 | — | 0.0000 | YES | `FAILURE_VARIANCE_MISSPEC` | YES |
| `overdispersion_1.5x` | `obf_group_sequential` | 1 | 1.5x | 50/50 | 0.1080 | — | 0.0000 | YES | `FAILURE_VARIANCE_MISSPEC` | YES |
| `overdispersion_1.5x` | `msprt_approx_sequential` | 1 | 1.5x | 50/50 | 0.0330 | — | 0.0020 | NO | `CONTROLLED_APPROXIMATE` | YES |
| `overdispersion_2.0x` | `fixed_single_look` | 1 | 2.0x | 50/50 | 0.1720 | — | 0.0000 | YES | `FAILURE_VARIANCE_MISSPEC` | YES |
| `overdispersion_2.0x` | `obf_group_sequential` | 1 | 2.0x | 50/50 | 0.1920 | — | 0.0010 | YES | `FAILURE_VARIANCE_MISSPEC` | YES |
| `overdispersion_2.0x` | `msprt_approx_sequential` | 1 | 2.0x | 50/50 | 0.1010 | — | 0.0000 | YES | `FAILURE_VARIANCE_MISSPEC` | YES |
| `srm_52_48` | `fixed_single_look` | 1 | 1.0x | 52/48 | 0.4680 | — | 0.7620 | YES | `FAILURE_SRM_DISTORTION` | YES |
| `srm_52_48` | `msprt_approx_sequential` | 1 | 1.0x | 52/48 | 0.1620 | — | 0.7670 | YES | `FAILURE_SRM_DISTORTION` | YES |
| `srm_55_45` | `fixed_single_look` | 1 | 1.0x | 55/45 | 0.9550 | — | 1.0000 | YES | `FAILURE_SRM_DISTORTION` | YES |
| `srm_55_45` | `msprt_approx_sequential` | 1 | 1.0x | 55/45 | 0.8030 | — | 1.0000 | YES | `FAILURE_SRM_DISTORTION` | YES |
| `multiplicity_5m_null` | `multiplicity_uncorrected` | 5 | 1.0x | 50/50 | 0.2230 | — | 0.0020 | YES | `FAILURE_MULTIPLICITY_UNADJUSTED` | YES |
| `multiplicity_5m_null` | `multiplicity_bh_fdr` | 5 | 1.0x | 50/50 | 0.0520 | — | 0.0020 | YES | `CONTROLLED` | NO |
| `multiplicity_5m_null` | `multiplicity_holm_bonferroni` | 5 | 1.0x | 50/50 | 0.0510 | — | 0.0020 | YES | `CONTROLLED` | NO |
| `multiplicity_10m_null` | `multiplicity_uncorrected` | 10 | 1.0x | 50/50 | 0.4150 | — | 0.0010 | YES | `FAILURE_MULTIPLICITY_UNADJUSTED` | YES |
| `multiplicity_10m_null` | `multiplicity_bh_fdr` | 10 | 1.0x | 50/50 | 0.0520 | — | 0.0010 | YES | `CONTROLLED` | NO |
| `multiplicity_10m_null` | `multiplicity_holm_bonferroni` | 10 | 1.0x | 50/50 | 0.0500 | — | 0.0010 | NO | `CONTROLLED` | NO |
| `multiplicity_5m_power` | `multiplicity_uncorrected` | 5 | 1.0x | 50/50 | — | 0.8820 | 0.0010 | NO | `POWER_BENCHMARK` | YES |
| `multiplicity_5m_power` | `multiplicity_bh_fdr` | 5 | 1.0x | 50/50 | — | 0.7000 | 0.0010 | NO | `POWER_BENCHMARK` | NO |
| `multiplicity_5m_power` | `multiplicity_holm_bonferroni` | 5 | 1.0x | 50/50 | — | 0.6930 | 0.0010 | NO | `POWER_BENCHMARK` | NO |

**Mandatory Failure-Regime Governance Rules**:
1. **Unmodeled Overdispersion (`1.5x` / `2.0x`)**: When summary-level naive variance understates true cluster/repeated-user variance, *every* method (`fixed_single_look`, `obf_group_sequential`, and `msprt_approx_sequential`) breaches `0.05`. Without user-level cluster-robust SEs, decisions must be downgraded to `review_only` / `inconclusive`.
2. **SRM Traffic Distortion (`52/48`, `55/45` with selection bias)**: Ignoring traffic mismatch causes extreme false-positive inflation even under `delta=0`. The `check_srm` gate (`alpha_srm=0.001`) catches these distortions and forces `BLOCK` before inference.
3. **Unadjusted Multiplicity (`5` and `10` metrics)**: Selecting the minimum raw p-value inflates FWER far above `0.05`. Both `BH-FDR` and `Holm-Bonferroni` (`adjust_pvalues`) restore global-null error control while preserving power on the true non-null metric.

---

## 3. ASOS 198-Plan Decision Boundary & `review_only` Audit

- **Dataset Scope**: `78` experiments, `24,153` checkpoints, `99` deduplicated arms, `198` frozen retrospective plans (`99` `fixed_welch` + `99` `msprt`).
- **`review_only=true` Coverage**: `198/198` (`100.0%`) — zero plans are eligible for automated ship.
- **Action Distribution**: `NO_GO=165`, `BLOCK=24`, `GO=9`.
- **Arm-Level SRM Inventory (`99` arms)**: `SRM_PASS=87`, `SRM_FAIL=12`.
- **Method Disagreement (`fixed_welch` vs `msprt`)**: `7` of `99` arms differ in action or reason code.

### `review_only` & `inconclusive` Driver Breakdown (All 198 Plans)

| Driver Category | Plan Count | Share of 198 Plans |
|---|---:|---:|
| `inconclusive_underpowered_and_approx_msprt` | 72 | 36.4% |
| `inconclusive_underpowered_or_null` | 68 | 34.3% |
| `srm_fail_blocking` | 24 | 12.1% |
| `harm_detected_retrospective_review` | 14 | 7.1% |
| `stat_sig_below_business_mde` | 11 | 5.6% |
| `retrospective_stopping_unverifiable_and_approx_msprt` | 5 | 2.5% |
| `retrospective_stopping_unverifiable` | 4 | 2.0% |

### Fixed-Horizon vs mSPRT Disagreement Boundary (Arm Level)

| Disagreement Pattern | Arm Count |
|---|---:|
| `fixed=NO_GO/HARM vs msprt=NO_GO/INSUFFICIENT_EVIDENCE` | 5 |
| `fixed=NO_GO/INSUFFICIENT_EVIDENCE vs msprt=GO/PRIMARY_PASS` | 1 |
| `fixed=NO_GO/INSUFFICIENT_EVIDENCE vs msprt=NO_GO/HARM` | 1 |

A prioritized **`72`-row Experiment-Ops review queue** is exported to `artifacts/experiment_review_queue_sample.csv` (covering all `BLOCK/SRM_FAIL`, all `GO`, all `HARM`, all `BELOW_BUSINESS_MDE`, plus a stratified sample of `INSUFFICIENT_EVIDENCE` plans) with blank PM/DS sign-off columns (`pm_owner_decision`, `stopping_rule_verified_flag`, `ship_approved_flag`, `review_notes`).

---

## 4. Missing-Field & Methodological Boundary Table (Why Certain Methods Cannot Run on ASOS)

| Capability / Claim | Required Data Fields | Present in ASOS Aggregated Checkpoints? | Operational Consequence & Guardrail |
|---|---|:---:|---|
| **User-Level CUPED Variance Reduction** | Per-user pre-experiment covariate $X_i$ and post-experiment outcome $Y_i$ (to estimate $\theta = \mathrm{Cov}(X,Y)/\mathrm{Var}(X)$) | **NO** (only aggregated `count`, `mean`, `variance`) | **Not implemented / never claimed** on ASOS; requires raw user-level event logs. |
| **Cluster-Robust / Ratio-Metric Delta-Method SE** | User-level or cluster-level numerator/denominator pairs $(N_i, D_i)$ | **NO** (only naive summary `variance_c`, `variance_t`) | Overdispersion simulation (`1.5x`/`2.0x`) shows naive SEs breach `alpha=0.05`; requires `review_only=true` until user-level SEs exist. |
| **Exact Known-Variance mSPRT** | Pre-registered true/known outcome variance $\sigma^2$ | **NO** (plug-in sample variance only) | All `99` ASOS mSPRT plans carry `APPROXIMATE_SEQUENTIAL` and `review_only=true`. |
| **Automated Ship (`review_only=false`)** | Pre-registered stopping rule, horizon, and prospective assignment logs | **NO** (retrospective public replay) | All `198` ASOS plans remain `review_only=true`; human PM/DS sign-off required in the review queue. |
| **Live Online Product-Metric Lift from AI Copilot** | Randomized online rollout of Copilot vs control PM/DS teams | **NO** (offline/online 96-case verification harness only) | Report only verified evaluation harness metrics (`online_96_v1`: `88/96 -> 95/96`, `p=0.0391`; gold required numeric tolerance `33/92 -> 91/92`). |
