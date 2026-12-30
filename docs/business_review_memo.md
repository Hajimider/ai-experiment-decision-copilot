# 实验治理与方法选择评审备忘录（BRD & Data Contract）

> **项目定位与数据边界**：个人专题研究｜公开 ASOS 78 组聚合实验检查点数据 + 蒙特卡洛方法仿真｜离线实验诊断、误报控制与样本量规划原型，非用户级线上实验平台、不可执行 CUPED、全部 198 项历史回放均标记 `review_only=true`。

本文档面向产品经理（PM）与实验数据科学家（DS），将本仓库的统计仿真产物（[`reports/experiment_method_tradeoff_report.md`](../reports/experiment_method_tradeoff_report.md)、[`artifacts/method_simulation_sensitivity.csv`](../artifacts/method_simulation_sensitivity.csv)）与下游评审队列（[`artifacts/experiment_review_queue_sample.csv`](../artifacts/experiment_review_queue_sample.csv)）收束为可执行的实验治理口径与数据契约。本文不包含任何雇主、实习、校企合作或实验室背书，不声称执行过用户级线上 A/B 实验，也不声称产生 AI 线上产品指标提升。

---

## 1. 业务痛点与指标口径（PM & DS 视角）

### 1.1 核心痛点（3 句话）

1. **反复偷看导致假阳性暴涨**：固定周期检验（Welch）若在实验运行期间被多次查看且不调整判定阈值，原假设下的经验一类错误率会从 `0.0490` 飙升至 `0.1610`（5 次）至 `0.2410`（20 次），直接把随机噪声当成正向收益推全。
2. **SRM 流量失衡与多重检验放大误放量风险**：分流异常（如 `52/48`、`55/45` 叠加选择偏倚）或多指标直接取最小原始 `p` 值时，未设门禁的一类错误率/FWER 分别可达 `0.4680–0.9550` 与 `0.2230–0.4150`，结论在推断启动前即已失效。
3. **历史聚合表缺字段无法自动判赢**：公开 ASOS 数据仅含累计均值、方差与样本量，缺少原始停止规则、用户级明细与协变量，系统必须显性保留“证据不足 / 仅限人工复核”（`198/198` 均为 `review_only=true`），而不是强行给出自动上线结论。

### 1.2 北极星指标 vs 技术代理指标

| 指标层级 | 指标名称 | 业务定义 | 当前可观测状态 |
| :--- | :--- | :--- | :--- |
| **北极星指标（业务结果）** | 线上实验放量后真实业务指标净增量 | 按新治理流程预注册并放量的实验在生产环境实现的真实增量收益 | **无真实产品回传**（本项目为离线诊断与仿真原型，不声称线上业务增量） |
| **北极星指标（风险结果）** | 错误推全率（False Launch Rate） | 原假设或负向实验被错误放量推全的比例 | **无真实线上回传**（当前以蒙特卡洛一类错误率作离线替代评估） |
| **技术代理指标（统计稳健性）** | 经验一类错误率（Type-I / FWER） | 原假设下误判显著的比例，目标 `alpha <= 0.05` | 已通过 `seed=202604`、`n_sims=1000` 仿真量化 |
| **技术代理指标（实验效率）** | 检验功效（`1 - beta`）与平均查看次数 | 指定真实效应下检出正向收益的能力及平均决策查看轮次 | 已量化固定周期、OBF（5 次）与近似 mSPRT（10 次）权衡 |
| **技术代理指标（风险门禁）** | SRM 拦截率 | 分流异常实验在推断前被 `check_srm`（`alpha_srm=0.001`）阻断的比例 | `52/48` 检出 `76.2%–76.7%`、`55/45` 检出 `100.0%`；ASOS `12/99` 臂被标记 `SRM_FAIL` |
| **技术代理指标（治理覆盖率）** | `review_only` 强制人工复核覆盖率 | 缺乏可核实停止规则或采用近似序贯方差时，强制阻止自动上线的比例 | ASOS 历史回放 `198/198`（`100.0%`）；评审队列样本 `72/72`（`100.0%`） |

---

## 2. 实验需求模板、方法选择 Memo 与数据字段缺口表（BRD & Data Contract）

### 2.1 实验预注册需求模板（PM / DS 联合填写）

| 字段 | 填写要求 | 缺失时的治理动作 |
| :--- | :--- | :--- |
| 假设与业务 MDE（`delta_min`） | 明确方向、最小可接受业务增量及成本阈值 | 仅统计显著但 `< delta_min` 时标为 `BELOW_BUSINESS_MDE` 并判 `NO_GO` |
| 主指标、次指标与护栏指标 | 唯一主指标（或预先声明多重校正族）+ 负面护栏 | 多指标族强制启用 `Holm-Bonferroni` 或 `BH-FDR`，禁止挑最小原始 `p` |
| 随机化单元与目标分流比 | 如 `user_id`、`50/50`，及流量分层逻辑 | 启动前校验分流日志；缺失则仅作回放诊断，不放行自动结论 |
| 统计方案与停止规则 | `fixed_single_look` / `obf_group_sequential`（固定查看点）/ `msprt`（连续监控） | 历史回放无法核实原停止规则时，一律 `review_only=true` |
| 样本量、周期与查看日程 | 由 `POST /v1/design` 计算每臂样本量及预计天数 | 提前终止且未达到计划检查点时，禁止按固定周期 `p` 值判赢 |
| SRM 门禁阈值与责任人 | 默认 `alpha_srm=0.001`，绑定数据工程/平台排查人 | 触发 `SRM_FAIL` 一律 `BLOCK`，禁止跳过门禁解读效应量 |

### 2.2 方法选择决策 Memo

| 场景特征 | 推荐方法 | 依据与边界 |
| :--- | :--- | :--- |
| 周期可控、业务允许等跑完再拍板、追求最高检出效率 | `fixed_single_look` | 干净原假设一类错误 `0.0490`，功效最高（`delta=0.020` 为 `0.7070`、`delta=0.030` 为 `0.9680`）；**严禁中途按原始 `p` 值停实验** |
| 希望兼顾中途早停（止损或强正向早推）与严格误报控制，且能提前锁死查看节点 | `obf_group_sequential`（5 次计划查看） | 原假设一类错误 `0.0380`，功效几乎持平固定周期（`0.7020` / `0.9590`），强效应下平均仅查看 `3.28` 次（`delta=0.020` 为 `4.12` 次） |
| 必须持续高频盯盘、无法提前锁定单次终点 | `msprt_approx_sequential`（10 次查看） | 干净原假设较保守（`0.0070`），但样本方差代入近似使功效明显下降（`0.3640` / `0.8060`），平均查看 `8.90` / `6.86` 次；**须标 `APPROXIMATE_SEQUENTIAL` + `review_only=true`** |
| 多指标并行评估（5 或 10 个指标） | `adjust_pvalues`（Holm / BH-FDR） | 未校正 FWER 分别达 `0.2230` / `0.4150`；校正后均收回到约 `0.05`（`BH 0.0520 / 0.0520`、`Holm 0.0510 / 0.0500`） |

### 2.3 缺失字段与不可做项清单（Data Contract & Gap Table）

| 能力 / 声称项 | 必需输入字段 | ASOS 聚合检查点是否具备 | 当前结论与防护措施 |
| :--- | :--- | :---: | :--- |
| **用户级 CUPED 方差缩减** | 用户级实验前协变量 `X_i` 与实验后结果 `Y_i` | **否**（仅累计 `count`/`mean`/`variance`） | **不支持、不声称**；需接入用户级事件明细表 |
| **聚类稳健 / 比率指标 Delta 法标准误** | 用户/聚类级分子分母对 `(N_i, D_i)` | **否**（仅朴素汇总方差 `variance_c`/`variance_t`） | `1.5x–2.0x` 过离散仿真证明朴素 SE 会突破 `0.05`，无明细前强制 `review_only=true` |
| **异质性分群分析（HTE / Subgroup）** | 用户画像维度与分群后随机化曝光日志 | **否** | 无法按新老客、渠道或设备拆解效应与 SRM |
| **精确已知方差 mSPRT** | 预注册的真实/已知结果方差 `sigma^2` | **否**（仅样本方差代入近似） | ASOS 全部 `99` 项 mSPRT 回放均带 `APPROXIMATE_SEQUENTIAL` 与 `review_only=true` |
| **历史停止规则核验与自动推全** | 事前预注册表、固定查看日程、实时分流日志 | **否**（公开数据事后回放） | ASOS 全部 `198` 项回放均标 `review_only=true`，禁止自动推全 |
| **AI 参谋线上产品指标提升验证** | PM/DS 团队使用 AI 参谋后的线上随机对照回传 | **否**（仅 `online_96_v1` 离线夹具配对） | 仅报告评测集准确率与金标必填数值容差通过率，不外推为产品指标提升 |

---

## 3. 固定周期 vs 序贯方法仿真权衡与失效边界

仿真参数来自 [`reports/experiment_method_tradeoff_report.md`](../reports/experiment_method_tradeoff_report.md) 与 [`artifacts/method_simulation_sensitivity.csv`](../artifacts/method_simulation_sensitivity.csv)：固定随机种子 `seed=202604`、`n_sims=1000`、`N_total=10,000`、基线方差 `0.16`、`alpha=0.05`、`alpha_srm=0.001`，直接调用仓库内 `welch_test`、`check_srm`、`compute_obf_boundaries`、`msprt_sequence` 与 `adjust_pvalues`。

### 3.1 干净原假设与功效权衡

| 场景 | 方法 | 计划查看次数 | 真实效应 `delta` | 经验一类错误率 | 检验功效 `1 - beta` | 平均查看次数 | 是否须 `review_only` |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | :---: |
| `clean_null` | `fixed_single_look` | 1 | `0.000` | `0.0490` | — | `1.00` | NO |
| `clean_null` | `obf_group_sequential` | 5 | `0.000` | `0.0380` | — | `4.98` | NO |
| `clean_null` | `msprt_approx_sequential` | 10 | `0.000` | `0.0070` | — | `9.96` | **YES** |
| `power_delta_0.020` | `fixed_single_look` | 1 | `0.020` | — | `0.7070` | `1.00` | NO |
| `power_delta_0.020` | `obf_group_sequential` | 5 | `0.020` | — | `0.7020` | `4.12` | NO |
| `power_delta_0.020` | `msprt_approx_sequential` | 10 | `0.020` | — | `0.3640` | `8.90` | **YES** |
| `power_delta_0.030` | `fixed_single_look` | 1 | `0.030` | — | `0.9680` | `1.00` | NO |
| `power_delta_0.030` | `obf_group_sequential` | 5 | `0.030` | — | `0.9590` | `3.28` | NO |
| `power_delta_0.030` | `msprt_approx_sequential` | 10 | `0.030` | — | `0.8060` | `6.86` | **YES** |

### 3.2 四类真实失效场景（Stress & Failure Regimes）

| 失效类别 | 压力场景 | 方法 | 指标数 | 方差倍数 | 分流比 | 经验一类错误率 / FWER | 检验功效 | SRM 检出率 | 状态 |
| :--- | :--- | :--- | ---: | ---: | :---: | ---: | ---: | ---: | :--- |
| **(1) 朴素反复偷看** | `clean_null` | `fixed_naive_peeking`（5 次） | 1 | `1.0x` | `50/50` | **`0.1610`** | — | `0.0010` | 失控（平均 `4.56` 次） |
| **(1) 朴素反复偷看** | `clean_null` | `fixed_naive_peeking`（10 次） | 1 | `1.0x` | `50/50` | **`0.1960`** | — | `0.0010` | 失控（平均 `8.81` 次） |
| **(1) 朴素反复偷看** | `clean_null` | `fixed_naive_peeking`（20 次） | 1 | `1.0x` | `50/50` | **`0.2410`** | — | `0.0010` | 失控（平均 `16.71` 次） |
| **(2) 方差误设/过离散** | `overdispersion_1.5x` | `fixed_single_look` | 1 | `1.5x` | `50/50` | **`0.1010`** | — | `0.0000` | 失控（突破 `0.05`） |
| **(2) 方差误设/过离散** | `overdispersion_1.5x` | `obf_group_sequential` | 1 | `1.5x` | `50/50` | **`0.1080`** | — | `0.0000` | 失控（突破 `0.05`） |
| **(2) 方差误设/过离散** | `overdispersion_1.5x` | `msprt_approx_sequential` | 1 | `1.5x` | `50/50` | `0.0330` | — | `0.0020` | 仍须 `review_only=true` |
| **(2) 方差误设/过离散** | `overdispersion_2.0x` | `fixed_single_look` | 1 | `2.0x` | `50/50` | **`0.1720`** | — | `0.0000` | 三法全部失控 |
| **(2) 方差误设/过离散** | `overdispersion_2.0x` | `obf_group_sequential` | 1 | `2.0x` | `50/50` | **`0.1920`** | — | `0.0010` | 三法全部失控 |
| **(2) 方差误设/过离散** | `overdispersion_2.0x` | `msprt_approx_sequential` | 1 | `2.0x` | `50/50` | **`0.1010`** | — | `0.0000` | 三法全部失控 |
| **(3) SRM 流量失衡** | `srm_52_48` | `fixed_single_look` | 1 | `1.0x` | `52/48` | **`0.4680`** | — | **`0.7620`** | 未拦截时严重失控 |
| **(3) SRM 流量失衡** | `srm_52_48` | `msprt_approx_sequential` | 1 | `1.0x` | `52/48` | **`0.1620`** | — | **`0.7670`** | 未拦截时严重失控 |
| **(3) SRM 流量失衡** | `srm_55_45` | `fixed_single_look` | 1 | `1.0x` | `55/45` | **`0.9550`** | — | **`1.0000`** | 未拦截时彻底失效 |
| **(3) SRM 流量失衡** | `srm_55_45` | `msprt_approx_sequential` | 1 | `1.0x` | `55/45` | **`0.8030`** | — | **`1.0000`** | 未拦截时彻底失效 |
| **(4) 多重检验（原假设）** | `multiplicity_5m_null` | `multiplicity_uncorrected` | 5 | `1.0x` | `50/50` | **`0.2230`** | — | `0.0020` | 失控 |
| **(4) 多重检验（原假设）** | `multiplicity_5m_null` | `multiplicity_bh_fdr` | 5 | `1.0x` | `50/50` | `0.0520` | — | `0.0020` | 近似受控（MC 波动） |
| **(4) 多重检验（原假设）** | `multiplicity_5m_null` | `multiplicity_holm_bonferroni` | 5 | `1.0x` | `50/50` | `0.0510` | — | `0.0020` | 近似受控（MC 波动） |
| **(4) 多重检验（原假设）** | `multiplicity_10m_null` | `multiplicity_uncorrected` | 10 | `1.0x` | `50/50` | **`0.4150`** | — | `0.0010` | 失控 |
| **(4) 多重检验（原假设）** | `multiplicity_10m_null` | `multiplicity_bh_fdr` | 10 | `1.0x` | `50/50` | `0.0520` | — | `0.0010` | 近似受控（MC 波动） |
| **(4) 多重检验（原假设）** | `multiplicity_10m_null` | `multiplicity_holm_bonferroni` | 10 | `1.0x` | `50/50` | `0.0500` | — | `0.0010` | 受控 |
| **(4) 多重检验（功效）** | `multiplicity_5m_power` | `uncorrected / bh / holm` | 5 | `1.0x` | `50/50` | — | `0.8820 / 0.7000 / 0.6930` | `0.0010` | `delta=0.025` 对照 |

**治理结论**：汇总表无法修正聚类/重复用户导致的过离散（`2.0x` 下三法均突破 `0.05`），因此在缺少用户级稳健标准误前必须强制人工复核；SRM 门禁必须在假设检验之前阻断；多指标场景默认强制开启 BH-FDR 或 Holm 校正。

### 3.3 ASOS 198 项回放 `review_only` 驱动拆解与方法分歧

基于 ASOS 冻结基准（`78` 组实验、`24,153` 行检查点、`99` 去重实验臂、`198` 项冻结回放计划：`SRM_PASS=87 / SRM_FAIL=12`，`NO_GO=165 / BLOCK=24 / GO=9`）：**`198/198`（`100.0%`）均标记 `review_only=true`**。

| `review_only` / 不可自动推全驱动因素 | 计划数 | 占比（/198） |
| :--- | ---: | ---: |
| `inconclusive_underpowered_and_approx_msprt` | 72 | `36.4%` |
| `inconclusive_underpowered_or_null` | 68 | `34.3%` |
| `srm_fail_blocking` | 24 | `12.1%` |
| `harm_detected_retrospective_review` | 14 | `7.1%` |
| `stat_sig_below_business_mde` | 11 | `5.6%` |
| `retrospective_stopping_unverifiable_and_approx_msprt` | 5 | `2.5%` |
| `retrospective_stopping_unverifiable` | 4 | `2.0%` |

同一实验臂并行运行 `fixed_welch` 与近似 `msprt` 时，`99` 臂中有 **`7` 臂出现判定或原因码分歧**：

| 分歧模式（固定周期 vs 近似 mSPRT） | 实验臂数 |
| :--- | ---: |
| `fixed=NO_GO/HARM vs msprt=NO_GO/INSUFFICIENT_EVIDENCE` | 5 |
| `fixed=NO_GO/INSUFFICIENT_EVIDENCE vs msprt=GO/PRIMARY_PASS` | 1 |
| `fixed=NO_GO/INSUFFICIENT_EVIDENCE vs msprt=NO_GO/HARM` | 1 |

这说明“统计证据不足以判定”必须作为正式结论显性保留并交由人工复核，不能为了出报表而硬判赢或硬推全。

---

## 4. 下游实验评审队列交付物与人工复核回传字段

[`artifacts/experiment_review_queue_sample.csv`](../artifacts/experiment_review_queue_sample.csv) 导出了 **`72` 行优先评审队列**（`review_only_flag` 全部为 `True`），供 PM 与实验评审委员会按风险优先级逐项签核：

| 队列优先级 | 行数 | 对应结论分布 | PM / 评审委员会处置动作（`recommended_pm_action`） |
| :--- | ---: | :--- | :--- |
| `P1_SRM_BLOCK` | 24 | 全量 `BLOCK / SRM_FAIL` | 阻断上线，升级数据/平台工程排查分流与埋点日志后再重跑 |
| `P2_GO_REVIEW` | 9 | 全量 `GO / PRIMARY_PASS` | 暂缓自动推全，由 PM/DS 复核预注册周期、停止规则、业务 MDE 与护栏指标 |
| `P3_HARM_REVIEW` | 14 | 全量 `NO_GO / HARM` | 不上线，归档负向回归根因并检查次指标与护栏指标 |
| `P4_BELOW_MDE` | 11 | `NO_GO / INSUFFICIENT_EVIDENCE`（带 `BELOW_BUSINESS_MDE`） | 对比收益量级与上线维护成本；除非新开前瞻性实验调整 MDE，否则维持 `NO_GO` |
| `P5_INCONCLUSIVE_AUDIT` | 14 | `INSUFFICIENT_EVIDENCE` 分层抽样（`fixed_welch` 7 + `msprt` 7） | 维持 `NO_GO`（证据不足）；若假设具战略价值，重新做功效分析与样本量规划 |

每行均附带 `primary_caveat`（风险提示说明）与 `recommended_pm_action`（建议处置），并在末尾预留 **4 个必回传人工复核字段**（当前刻意留空，待真实评审签署）：

1. `pm_owner_decision`：实验负责人最终业务决议（如 `REJECT` / `RERUN` / `HOLD_FOR_AUDIT` / `ESCALATE`）。
2. `stopping_rule_verified_flag`：是否已核实事前预注册停止规则与查看日程（`True` / `False`）。
3. `ship_approved_flag`：实验评审委员会是否签署放行（仅当 `stopping_rule_verified_flag=True` 且 `SRM_PASS` 时允许置 `True`）。
4. `review_notes`：人工复核备注（成本收益权衡、异常排查结论或重开实验编号）。

---

## 5. 实验预注册、灰度放量与异常停止回滚设计稿

> [!WARNING]
> **设计方案，未真实上线**：本节为目标实验平台工程流程设计稿，**当前仓库未接入线上随机分流、实时告警或自动回滚系统**。

```text
实验前预注册（锁死 MDE / 停止规则 / 多重校正族 / 护栏 / 回滚人）
    │
    ▼
1% 冒烟灰度（校验埋点、延迟、报错与分流日志完整性）
    │  通过
    ▼
10% 扩展灰度（持续跑 SRM p<0.001 与护栏劣化监测）
    │  通过
    ▼
50% 正式实验（严格按预注册 fixed 或 OBF 节点查看；未核实停止规则则强制人工复核）
    │
    ├──► 正常完结 → 经评审委员会核对评审队列 4 个签核字段 → 决定推全或归档
    └──► 触发异常停止 / 回滚（任一条件命中立即执行）
```

| 异常触发条件 | 建议响应动作 | 责任角色 | 复核要求 |
| :--- | :--- | :--- | :--- |
| `SRM p < 0.001`（跨检查点复现） | 立即标记 `BLOCK` 并冻结实验流量扩量，暂停效应解读 | 数据工程 / 实验平台 | 排查哈希盐值、过滤条件、机器人流量与埋点丢包后再决定重开 |
| 核心护栏指标显著劣化 | 立即将处理组切回 `0%`（回滚至对照策略） | PM 值班 + 业务研发 | 输出负向影响评估与根因记录（`review_notes`） |
| 方差突变 / 过离散征兆（样本分布异常重尾或方差估算翻倍） | 降级当前结论为 `review_only=true`，禁止按朴素 SE 自动判赢 | DS 实验负责人 | 切换至用户/聚类级稳健标准误重新计算后再评审 |
| 未按预注册日程提前查看/改停规则 | 剥夺固定周期 `p` 值效力，强制转入人工评审 | 实验评审委员会 | 若继续验证需新建前瞻性实验并重算样本量 |

---

## 6. 配套工具评测口径摘录（不外推为线上业务收益）

为确保业务文档与主 README 数据一致，本原型在受控 LLM 问答环节的评测结果（[`outputs/eval/online_96_v1/metrics.json`](../outputs/eval/online_96_v1/metrics.json)）口径如下：

- **96 题冻结夹具配对（`online_96_v1`）**：同一在线模型 `deepseek-v4.1-flash-1214`（`temperature=0.0`），System A（纯 Prompt）尝试 96 题（含 `case_033` 超时）；System B 在线调用 LLM 92 题，其余 4 题由确定性入口前置处理（`case_069`–`071` 参数校验拦截、`case_072` 缺上下文直接澄清）。
- **核心结果**：决策准确率 **`88/96 (91.67%) -> 95/96 (98.96%)`**（精确 McNemar **`p = 0.0391`**）；金标必填数值容差通过率（原键名 `numeric_zero_hallucination`，仅核对金标 `required_values`）**`33/92 (35.87%) -> 91/92 (98.91%)`**（`p = 1.06e-16`）；证据链通过率 `95/96`（4 题前置免核验，实际核验 `91/92`，唯一真实拒收为 `case_095` 漏报 `/srm_p`）。
- **透明度边界**：`eval/` 含 `80` 份夹具文件；[`eval/cases.jsonl`](../eval/cases.jsonl) 中包含具描述性的实验/上下文 ID（如第 26 行 `eval_msprt_hold_1`、第 73 行 `eval_end_go_1`），可能带来词面提示，后续轮次应在重评前匿名化；在线运行留痕仅基于仓库本地保存的评测产物，不含独立供应商侧日志。
