<div align="center">

# AI A/B 实验诊断与统计方法仿真工具原型

基于公开 ASOS 聚合检查点与蒙特卡洛方法仿真的实验诊断、误报控制、样本量规划与受控 LLM 问答双模门户

[![Live Portal](https://img.shields.io/badge/Live%20Portal-GitHub%20Pages-222222?logo=githubpages&logoColor=white)](https://hajimider.github.io/ai-experiment-decision-copilot/)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)](src/experiment_copilot/api/routes.py)
[![PostgreSQL 18](https://img.shields.io/badge/PostgreSQL-18-336791?logo=postgresql&logoColor=white)](sql/01_schema.sql)
[![Apache ECharts](https://img.shields.io/badge/Portal-Apache%20ECharts%205.5-2563EB?logo=apacheecharts&logoColor=white)](https://hajimider.github.io/ai-experiment-decision-copilot/)
[![ASOS Dataset](https://img.shields.io/badge/ASOS-78%20Experiments%20%2F%20198%20Plans-0F172A)](outputs/portal_snapshot.json)
[![AI Eval](https://img.shields.io/badge/Eval-96%20Cases%20Online%20LLM%20A%2FB-7C3AED)](outputs/eval/online_96_v1/manifest.json)
[![Pytest](https://img.shields.io/badge/Pytest-18%20passed-059669?logo=pytest&logoColor=white)](tests/)
[![Ruff](https://img.shields.io/badge/Ruff-All%20checks%20passed-2563EB?logo=ruff&logoColor=white)](pyproject.toml)

[在线静态门户](https://hajimider.github.io/ai-experiment-decision-copilot/) · [实验治理备忘录](docs/business_review_memo.md) · [方法仿真报告](reports/experiment_method_tradeoff_report.md) · [评审队列样例](artifacts/experiment_review_queue_sample.csv) · [交互门户视图](#交互门户视图) · [系统架构与 API](#系统架构与-api) · [96 题在线 LLM 夹具配对评测](#96-题在线-llm-夹具配对评测) · [局限性声明](#局限性声明)

</div>

---

个人专题研究｜公开 ASOS 78 组聚合实验数据 + 蒙特卡洛统计仿真｜离线实验诊断、误报控制与样本量规划工具原型（非用户级线上实验平台、不可执行 CUPED、198 项历史回放均须人工复核）

> [!IMPORTANT]
> **前置边界声明**：本项目**不声称**任何雇主/实习/校企/实验室背书，**不具备**线上用户级分流与 CUPED 协变量方差缩减能力，也不声称产生任何线上产品指标提升；全部 198 项 ASOS 历史回放（其中 mSPRT 为样本方差代入近似且原始停止规则不可事后核实）统一标记 `review_only = true`，仅供历史复核与方法研究。

## 实验痛点、指标口径与治理结论

### 业务痛点与指标定义（面向 PM / 实验 DS）

1. **反复偷看导致假阳性暴涨**：固定周期检验（Welch）若中途多次查看且不调整边界，原假设下经验一类错误率会从 `0.0490` 飙升至 `0.1610–0.2410`，直接把噪声误判为收益。
2. **SRM 流量失衡与多重检验放大误放量**：存在分流异常（`52/48`、`55/45` 叠加选择偏倚）或多指标挑最小原始 `p` 值时，未设门禁的一类错误率/FWER 可分别飙至 `0.4680–0.9550` 与 `0.2230–0.4150`。
3. **聚合快照缺字段无法自动判赢**：ASOS 仅提供累计均值、方差与样本量，缺乏用户级明细与预注册停止规则，因此系统强制保留“证据不足 / 人工复核”（`198/198` 标记 `review_only = true`），避免硬推全。

- **北极星指标（当前无真实产品回传）**：线上实验放量后真实业务指标净增量、错误推全率（False Launch Rate）。
- **技术代理指标（已离线量化）**：经验一类错误率（目标 `alpha <= 0.05`）、检验功效（`1 - beta`）、平均查看次数、SRM 拦截率、`review_only` 强制人工复核覆盖率。

### 固定周期 vs 序贯方法仿真权衡与 4 类失效边界

直接调用本仓库统计引擎运行确定性蒙特卡洛仿真（`seed=202604`、`n_sims=1000`、`N_total=10,000`、基线方差 `0.16`、`alpha=0.05`、`alpha_srm=0.001`），完整结果见 [`reports/experiment_method_tradeoff_report.md`](reports/experiment_method_tradeoff_report.md) 与 [`artifacts/method_simulation_sensitivity.csv`](artifacts/method_simulation_sensitivity.csv)：

| 场景 / 失效类别 | 方法 | 查看 / 指标数 | 经验一类错误 / FWER | 检验功效（`delta=0.020 / 0.030`） | 平均查看次数 / 关键风险 |
| :--- | :--- | ---: | ---: | ---: | :--- |
| 干净原假设 / 功效基准 | `fixed_single_look` | 1 次 | `0.0490` | `0.7070 / 0.9680` | `1.00` 次；不可中途停表 |
| 干净原假设 / 功效基准 | `obf_group_sequential` | 5 次 | `0.0380` | `0.7020 / 0.9590` | `4.12 / 3.28` 次；兼顾早停与误报控制 |
| 干净原假设 / 功效基准 | `msprt_approx_sequential` | 10 次 | `0.0070` | `0.3640 / 0.8060` | `8.90 / 6.86` 次；较保守，须 `review_only=true` |
| **失效 1：朴素反复偷看** | `fixed_naive_peeking` | 5 / 10 / 20 次 | **`0.1610 / 0.1960 / 0.2410`** | — | 严重突破 `0.05`（平均 `4.56 / 8.81 / 16.71` 次） |
| **失效 2：过离散 / 方差误设** | `fixed / obf / msprt`（`1.5x`） | 1 / 5 / 10 次 | **`0.1010 / 0.1080`** / `0.0330` | — | `fixed` 与 `obf` 突破 `0.05`；三法均须 `review_only` |
| **失效 2：过离散 / 方差误设** | `fixed / obf / msprt`（`2.0x`） | 1 / 5 / 10 次 | **`0.1720 / 0.1920 / 0.1010`** | — | **三法全部突破 `0.05`**，汇总方差无法修正聚类相关性 |
| **失效 3：SRM 流量失衡** | `fixed / msprt`（`52/48`） | 1 / 10 次 | **`0.4680 / 0.1620`** | — | 未拦截严重失真；SRM 门禁检出率 `76.2% / 76.7%` |
| **失效 3：SRM 流量失衡** | `fixed / msprt`（`55/45`） | 1 / 10 次 | **`0.9550 / 0.8030`** | — | 未拦截彻底失效；SRM 门禁检出率 **`100.0%`** |
| **失效 4：多重检验** | 未校正 vs BH-FDR vs Holm（5 指标） | 5 指标 | **`0.2230`** vs `0.0520` vs `0.0510` | `0.8820 / 0.7000 / 0.6930`* | *功效对应 `delta=0.025` |
| **失效 4：多重检验** | 未校正 vs BH-FDR vs Holm（10 指标） | 10 指标 | **`0.4150`** vs `0.0520` vs `0.0500` | — | 校正后收回到 `0.05` 附近 |

### ASOS `198/198` `review_only` 拆解、方法分歧与评审队列交付

基于公开 ASOS 数据集（`78` 组实验、`24,153` 行检查点、`99` 去重实验臂、`SRM_PASS=87 / SRM_FAIL=12`、`198` 项冻结回放计划：`NO_GO=165 / BLOCK=24 / GO=9`）：

- **`review_only = true` 覆盖率 `198/198`（`100.0%`）**：驱动因素包括 `inconclusive_underpowered_and_approx_msprt`（72，36.4%）、`inconclusive_underpowered_or_null`（68，34.3%）、`srm_fail_blocking`（24，12.1%）、`harm_detected_retrospective_review`（14，7.1%）、`stat_sig_below_business_mde`（11，5.6%）、`retrospective_stopping_unverifiable_and_approx_msprt`（5，2.5%）、`retrospective_stopping_unverifiable`（4，2.0%）。
- **`99` 臂中有 `7` 臂存在固定周期与近似 mSPRT 分歧**：`fixed=NO_GO/HARM vs msprt=NO_GO/INSUFFICIENT_EVIDENCE`（5 臂）、`fixed=NO_GO/INSUFFICIENT_EVIDENCE vs msprt=GO/PRIMARY_PASS`（1 臂）、`fixed=NO_GO/INSUFFICIENT_EVIDENCE vs msprt=NO_GO/HARM`（1 臂），证明“不足以判定”必须显性保留而不能强行判赢。
- **下游交付物直达**：
  - [`docs/business_review_memo.md`](docs/business_review_memo.md)：PM/DS 需求预注册模板、方法选择 Memo、数据缺口表、灰度放量与异常停止回滚设计稿（明确标注“设计方案，未真实上线”）。
  - [`artifacts/experiment_review_queue_sample.csv`](artifacts/experiment_review_queue_sample.csv)：**`72` 行优先评审队列**（`P1_SRM_BLOCK=24`、`P2_GO_REVIEW=9`、`P3_HARM_REVIEW=14`、`P4_BELOW_MDE=11`、`P5_INCONCLUSIVE_AUDIT=14`），附 `primary_caveat`、`recommended_pm_action` 与 4 个待签核回传字段（`pm_owner_decision`、`stopping_rule_verified_flag`、`ship_approved_flag`、`review_notes`）。
  - [`artifacts/method_simulation_sensitivity.csv`](artifacts/method_simulation_sensitivity.csv)：31 组仿真场景原始明细 CSV。
  - [`reports/experiment_method_tradeoff_report.md`](reports/experiment_method_tradeoff_report.md)：完整方法权衡与失效边界报告。

### 核心数据汇总

以下指标直接读取自 [`outputs/portal_snapshot.json`](outputs/portal_snapshot.json)（批次 `asos_bdf88b27185d`）与 [`outputs/eval/online_96_v1/metrics.json`](outputs/eval/online_96_v1/metrics.json)：

| 维度 | 统计结果 | 细分分布 / 口径备注 |
| :--- | ---: | :--- |
| 数据集规模 | 78 实验 / 24,153 行检查点 | 99 去重实验臂 / 396 序列（4 指标），`count_conflict = 0`；仅聚合快照，无用户级明细 |
| SRM 审计（去重 99 臂，50/50） | PASS 87 / FAIL 12 | 4 臂超出 `[48%, 52%]`；8 个大样本微偏 `SRM_FAIL` 位于 `[48%, 52%]` 内 |
| 冻结历史回放计划（`retrospective`） | 198 计划 | `fixed_welch` 99 + 近似 `msprt` 99；全部标记 `review_only = true` |
| 回放建议动作分布（198 计划） | GO 9 / NO_GO 165 / BLOCK 24 | `fixed_welch`：GO 4 / NO_GO 83 / BLOCK 12；`msprt`：GO 5 / NO_GO 82 / BLOCK 12 |
| 回放原因码分布（198 计划） | 4 类原因码 | `INSUFFICIENT_EVIDENCE` 151 / `SRM_FAIL` 24 / `HARM` 14 / `PRIMARY_PASS` 9 |
| 96 题在线 LLM 夹具对照（`online_96_v1`） | 决策准确率 A `91.67%` (88/96) → B `98.96%` (95/96) | Δ `+7.29 pp`（Bootstrap 95% CI `[+2.08, +12.50] pp`，精确 McNemar **`p = 0.0391`**）；金标必填数值容差通过率 A `35.87%` (33/92) → B `98.91%` (91/92)（Δ `+63.04 pp`，**`p = 1.06e-16`**）；4 题前置拦截/澄清免核验，`case_095` 因漏报 `/srm_p` 被拒 |
| 门户产物与自动化检查 | 单文件 747.1 KB | `ruff check .` 通过，`pytest -q` 18 passed（基线） |

## 交互门户视图

在线静态演示直达：[**https://hajimider.github.io/ai-experiment-decision-copilot/**](https://hajimider.github.io/ai-experiment-decision-copilot/)

<p align="center">
  <img src="docs/portal_overview.png" alt="AI A/B 实验诊断与统计方法仿真工具原型门户总览：78 组实验、24,153 行检查点、198 项冻结历史回放计划分布与 99 去重实验臂 SRM 审计" width="100%" />
</p>

门户以 `#F8FAFC` 浅色画布搭配顶部固定导航栏呈现，加载时探测同源 `GET /healthz`（超时 1,500 ms），连接本机服务时切换至实时计算模式，离线打开时回退到内联快照。首屏汇总 78 组实验 / 24,153 行严格 `LAG` 检查点 / 99 去重实验臂（SRM `PASS 87 / FAIL 12`）与 198 项冻结历史回放计划（`GO 9 / NO_GO 165 / BLOCK 24`）；左侧对照 `fixed_welch`（4 / 83 / 12）与 `msprt`（5 / 82 / 12）裁决及 4 类原因码，右侧 SRM 散点图支持全量 `0%–100%` 与聚焦 `48%–52%` 切换，并标注 3 个偏离最大的离群臂 `54a85a/v0 (2.99%)`、`81761c/v2 (88.67%)` 与 `eeefa3/v3 (66.64%)`。

<table>
  <tr>
    <td width="100%" valign="top">
      <img src="docs/portal_sequential.png" alt="序贯轨迹回放与评审证据链核验：12 条精选实验轨迹与字段路径核对表" width="100%" style="height: auto;" />
      <p align="center"><b>序贯轨迹与证据链</b><br>内置 12 条回放轨迹（<code>fixed_welch</code> 6 条 + <code>msprt</code> 6 条）。截图聚焦 <code>retro_162a38_variant_1_msprt</code>（<code>metric_1</code>，<code>delta_min = 0.0020</code>，末期 <code>L70</code>）：虽然 <code>L62</code> 锁定首次越界且近似 <code>p_av = 0.008402</code>，但效应量 <code>δ_hat = 0.001404</code> 未达业务门槛（<code>SRM p = 0.686472</code>，辅助贝叶斯后验达标概率 <code>3.69%</code>），最终仍裁决 <code>NO_GO / INSUFFICIENT_EVIDENCE</code>（<code>review_only=true</code>）；右侧支持对数/线性切换对比 <code>p_av</code> 与原始 Welch p，底部 9 行字段路径核对（JSON-Pointer）逐行显示「数值一致 ✓」。</p>
    </td>
  </tr>
  <tr>
    <td width="100%" valign="top">
      <img src="docs/portal_copilot.png" alt="实验前功效设计与 AI 决策参谋工作台：样本量 MDE 曲线与 7 个场景卡片" width="100%" style="height: auto;" />
      <p align="center"><b>实验设计与 AI 参谋</b><br>左侧为二元转化率/连续均值样本量与 MDE 计算器（图示 <code>p0 = 10.0%</code>、<code>MDE = 1.0 pp</code>、<code>α = 0.05 (双侧)</code>、<code>Power = 80%</code>、日均流量 <code>10,000</code> → 每臂 <code>14,128</code>、总样本 <code>28,256</code>、预计 <code>3 天</code>）及 <code>design_grid</code> 多基线敏感性曲线（支持对数/线性 Y 轴切换，连接本机服务时调用 <code>POST /v1/design</code>）。右侧提供 7 类场景快捷卡片（<code>HOLD</code> / <code>NO_GO</code> / <code>BLOCK</code> / <code>GO</code> / <code>PLAN</code> / <code>CLARIFY</code>），图示离线确定性路由结果 <code>036afc · fixed_welch · L4</code>（<code>HOLD / WAIT_PLANNED_LOOK</code>，效应量 <code>-0.000792</code>、<code>Welch p = 0.392985</code>、<code>Holm p = 1.000000</code>、<code>BH p = 0.834854</code>、<code>SRM p = 0.201994</code>），9 行字段路径核对全部「数值一致 ✓」。</p>
    </td>
  </tr>
  <tr>
    <td width="100%" valign="top">
      <img src="docs/portal_eval.png" alt="96 题统计驱动 AI Eval 在线配对评测报告：System A vs System B、McNemar 检验与 10,000 次分层 Bootstrap CI" width="100%" style="height: auto;" />
      <p align="center"><b>96 题 AI Eval 在线配对评测</b><br>顶部横幅与元数据标签展示 <code>online_96_v1</code>（<code>online_live_llm_paired_ab</code>，同模型 <code>deepseek-v4.1-flash-1214</code>，<code>T=0.0</code>）：96 题冻结夹具系统配对中 System A（纯 Prompt）尝试 96 题（含 <code>case_033</code> 超时），System B 在线调用 LLM 92 题、其余 4 题由确定性入口前置处理（<code>case_069</code>–<code>071</code> 参数校验拦截、<code>case_072</code> 缺上下文直接澄清）。5 项指标卡界面按 1 位小数四舍五入显示决策准确率 <code>91.7% → 99.0%</code>（<code>+7.3 pp</code>，精确 McNemar <code>p=0.039063</code>）、高风险门禁召回 <code>96.7% → 100.0%</code>（<code>+3.3 pp</code>）、误阻断率 <code>0.0% → 0.0%</code>、金标必填数值容差通过率 <code>35.9% → 98.9%</code>（<code>+63.0 pp</code>，<code>p=1.06e-16</code>）、证据链校验通过率 <code>99.0%</code>（含 4 次前置拦截/澄清免核验，实际经核验器校验 <code>91/92</code>；95% CI <code>[96.9%, 100.0%]</code>）；中部双图按 6 个评测类别（如实验前规划 <code>56% vs 100%</code>、贝叶斯辅助 <code>100% vs 88%</code>）与 5 项核心指标分组对照，下部给出配对推断明细表、<code>failures.csv</code> 错误分布（A: 82 项，B: 3 项）与固化 <code>cases_sha256</code> / <code>gold_sha256</code> 的 Manifest 审计表。</p>
    </td>
  </tr>
</table>

## 快速运行

仓库内已提交 [`outputs/portal_snapshot.json`](outputs/portal_snapshot.json) 与编译后的 [`portal/index.html`](portal/index.html)，无需启动数据库也能直接用浏览器打开。如需重新编译门户或重跑仿真：

```bash
# 重新编译单文件 Apache ECharts 双模交互门户（纯标准库，无前端构建依赖）
python scripts/build_portal.py

# 运行固定周期 vs 序贯方法蒙特卡洛仿真与敏感性矩阵生成
python scripts/run_method_simulation.py
```

<details>
<summary>本机 API 启动、Docker Compose 演示、PostgreSQL 校验与测试命令</summary>

<br>

```bash
# 安装项目与开发依赖
python -m pip install -e ".[dev]"

# 启动本机 FastAPI 演示服务并挂载 portal/index.html（http://127.0.0.1:8000）
python -m experiment_copilot.cli serve --host 127.0.0.1 --port 8000

# 如需接入本机 PostgreSQL 18，请通过环境变量提供连接串（示例占位符）
export DATABASE_URL="postgresql://<user>:<password>@localhost:5432/<dbname>"
python -m experiment_copilot.cli bootstrap --demo --db

# 使用真实 ASOS Parquet 导出快照（跳过数据库时使用内存仓储）
python -m experiment_copilot.cli export --parquet data/raw/asos_digital_experiments_dataset.parquet --out outputs/portal_snapshot.json

# 运行 96 题离线确定性回归评测
python -m experiment_copilot.cli eval --mode offline --out outputs/eval

# 本机 Docker Compose 演示（PostgreSQL 18 + bootstrap + FastAPI + Nginx）
docker compose up --build

# 静态代码检查与测试套件
python -m ruff check .
python -m pytest -q
```

CI 流水线见 [`.github/workflows/ci.yml`](.github/workflows/ci.yml)，在 `postgres:18-alpine` service 容器中执行 Ruff 检查、Pytest、两次幂等 `bootstrap --demo --db`、96 题离线回归和门户快照导出。

</details>

## 系统架构与 API

<p align="center">
  <img src="docs/architecture_flow.png" alt="AI A/B 实验诊断与统计方法仿真架构图：ASOS 聚合检查点、PG 18 LAG 防泄露视图、样本量规划、确定性统计引擎、198 项冻结历史回放门禁、96 题在线 LLM 夹具评测、字段路径核对与双模 ECharts 门户" width="100%" />
</p>

### 统计与防泄露设计要点

1. **避免未来数据泄露的窗口口径**：PostgreSQL 18 视图 [`sql/02_views.sql`](sql/02_views.sql) 中的 `exp.v_series` 仅使用 `LAG` 回溯先前检查点以检测样本回退（`flag_sample_rollback`），不使用 `LEAD` 或末期快照值；所有回放与 API 诊断均按 `as_of_look` 截断。
2. **去重 SRM 卡方审计**：同一实验臂下 4 个指标共享曝光样本量。`exp.v_arm_counts` 按 `(batch_id, experiment_id, arm_id, look)` 聚合检查跨指标计数冲突（ASOS 全量 `0` 冲突），并执行 50/50 单自由度卡方检验。偏离最大的 4 个实验臂：
   - `54a85a / variant_0`：对照组 `3,320,536` vs 处理组 `102,316`，处理组占比 `2.99%`（`SRM_FAIL`）
   - `81761c / variant_2`：对照组 `1,876,887` vs 处理组 `14,690,234`，处理组占比 `88.67%`（`SRM_FAIL`）
   - `eeefa3 / variant_3`：对照组 `708,824` vs 处理组 `1,415,810`，处理组占比 `66.64%`（`SRM_FAIL`）
   - `c3d89d / variant_2`：对照组 `5,791,379` vs 处理组 `4,965,423`，处理组占比 `46.16%`（`SRM_FAIL`）
3. **固定周期与近似序贯并行回放**：每条实验臂同时冻结 `fixed_welch`（附 Holm 与 BH 校正）与**样本方差代入近似 `msprt`**（输出随时有效 `p_av` 与首次越界 `first_crossing` 锁定）。如 `retro_162a38_variant_1_msprt` 在 `L62` 锁定首次越界，但效应量 `0.001404` 低于 `delta_min = 0.002`，仍标 `BELOW_BUSINESS_MDE` 并建议 `NO_GO`。
4. **字段路径核对（JSON-Pointer）**：每张 `GoNoGoDecisionCard` 的 `Evidence` 数组记录结果字段路径（如 `/srm_p`、`/effect`、`/sequence/p_av`、`/ci/low`）、`call_id`、`unit`、`raw` 与 `display`。服务端核验器按路径回查确定性工具的原始 JSON 输出，模型漏报必选路径或改写数字即拒收。

### 本机演示 REST API 清单

路由位于 [`src/experiment_copilot/api/routes.py`](src/experiment_copilot/api/routes.py)，输入输出基于 Pydantic v2（`extra="forbid"`、`allow_inf_nan=False`），定义在 [`src/experiment_copilot/api/schemas.py`](src/experiment_copilot/api/schemas.py)：

| 方法与路径 | 职责 | 关键输入 / 输出 |
| :--- | :--- | :--- |
| `GET /healthz` | 门户离线/本机模式探测 | 返回 `ready`、`data_source`、`version` |
| `GET /v1/experiments` | 分页查询批次内实验与计划列表 | `batch_id`、`offset`、`limit` → `ExperimentPage` |
| `GET /v1/experiments/{experiment_id}/series` | 读取指定检查点前的累计轨迹 | `batch_id`、`arm_id`、`metric_id`、`as_of_look` → `Series` |
| `POST /v1/design` | 固定周期等分流样本量与 MDE 双向规划 | `DesignRequest`（`mde` 与 `n_per_arm` 互斥）→ `DesignResult` |
| `POST /v1/diagnose` | 执行单检查点确定性统计诊断 | `AnalysisRequest` → `Diagnosis` |
| `POST /v1/copilot/decide` | 生成经字段路径核对的决策卡 | `CopilotRequest`（`analysis` 与 `design` 互斥）→ `GoNoGoDecisionCard` |

异常映射集中在 [`src/experiment_copilot/api/main.py`](src/experiment_copilot/api/main.py)：`404`（未找到）、`409`（快照冲突）、`422`（参数校验失败）、`502`（证据核验失败）、`503`（上游不可用）。

## 96 题在线 LLM 夹具配对评测

评测运行 `online_96_v1` 使用冻结的离线夹具题集 [`eval/cases.jsonl`](eval/cases.jsonl) 与金标 [`eval/gold.jsonl`](eval/gold.jsonl)（`eval/` 下含 `80` 份夹具文件），在同一在线模型 `deepseek-v4.1-flash-1214`（`temperature=0.0`，`prompt_version=v1.1.0`）上执行 **96 题冻结夹具系统配对**：System A（纯 Prompt）尝试 96 题（含 `case_033` 超时）；System B 在线调用 LLM 92 题，其余 4 题由确定性入口前置处理（`case_069`–`071` 参数校验拦截，见 [`run.py`](src/experiment_copilot/evaluation/run.py#L138-L151)；`case_072` 缺上下文直接澄清，见 [`router.py`](src/experiment_copilot/copilot/router.py#L90-L126)）。

> [!NOTE]
> 这里衡量的是“在同一冻结题集上，给同一个 LLM 接上确定性统计工具和字段路径核对后，答错和算错减少了多少”，**不是线上用户流量 A/B 实验**，也不代表业务指标提升。统计推断采用双侧精确 McNemar 检验与按主类分层 `10,000` 次配对 Bootstrap 95% CI（`seed=2026`）：

| 评测指标 | 角色 | n | System A（纯 Prompt） | System B（工具 + 核验） | 增益 Δ (B − A) | Δ 95% Bootstrap CI | 分歧对 (仅A / 仅B) | 精确 McNemar p |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | :---: | ---: |
| `decision_accuracy` | primary | 96 | 91.67% (88/96) `[87.50%, 95.83%]` | 98.96% (95/96) `[96.88%, 100.00%]` | **+7.29 pp** | `[+2.08, +12.50] pp` | 1 / 8 | **0.0391**（`0.039063`） |
| `gate_recall` | exploratory | 30 | 96.67% (29/30) `[90.00%, 100.00%]` | 100.00% (30/30) `[100.00%, 100.00%]` | +3.33 pp | `[0.00, +10.00] pp` | 0 / 1 | 1.0000 |
| `false_block_rate`（越低越好） | exploratory | 66 | 0.00% (0/66) `[0.00%, 0.00%]` | 0.00% (0/66) `[0.00%, 0.00%]` | 0.00 pp | `[0.00, 0.00] pp` | 0 / 0 | 1.0000 |
| `numeric_zero_hallucination`（金标必填数值容差通过率） | exploratory | 92 | 35.87% (33/92) `[27.17%, 44.57%]` | 98.91% (91/92) `[96.74%, 100.00%]` | **+63.04 pp** | `[+53.26, +72.83] pp` | 1 / 59 | **1.06e-16** |
| `evidence_chain_pass_rate` | exploratory | 96 | — | 98.96% (95/96) `[96.88%, 100.00%]`（含 4 次前置拦截/澄清免核验，实际经核验器校验 91/92，`case_095` 因漏报 `/srm_p` 被拒） | N/A（仅 B） | — | — | — |

6 个评测类别决策准确率（System A → System B）：`pre_experiment_design`（16 题）`56.25% → 100.00%`、`peeking_sequential`（20 题）`95.00% → 100.00%`（A 在 `case_033` 超时）、`srm_trap`（20 题）`100.00% → 100.00%`、`endpoint_multiplicity`（16 题）`100.00% → 100.00%`、`untestable_boundary`（16 题）`100.00% → 100.00%`、`bayesian_auxiliary`（8 题）`100.00% → 87.50%`（诚实失败：`case_095` 因漏报 `/srm_p` 被核验器拒收）。

错误明细见 [`outputs/eval/online_96_v1/failures.csv`](outputs/eval/online_96_v1/failures.csv)（A: 82 项，B: 3 项均来自 `case_095`）；离线确定性回归保留在 [`outputs/eval/offline_96_v1/`](outputs/eval/offline_96_v1/)（96/96 通过）。Manifest 哈希（[`outputs/eval/online_96_v1/manifest.json`](outputs/eval/online_96_v1/manifest.json)）：
- `cases_sha256`: `e57bce00f68c66dc965c076f42c219215c33aa1384c0168385f361fedf87570b`
- `gold_sha256`: `3f0f4005b9956b64f73008c39edb69c4f8ab41077ed869a862f480fd937eaf8b`

**评测口径与透明度说明**：
- **金标必填数值容差通过率**：原始产物键名仍保留为 `numeric_zero_hallucination`，但其评分器（[`run.py`](src/experiment_copilot/evaluation/run.py#L321)）仅遍历金标 `required_values` 做容差与单位核对，**不代表任意自由文本中的通用“零幻觉”**。
- **ID 词面线索披露**：[`eval/cases.jsonl`](eval/cases.jsonl) 中包含具描述性的实验/上下文 ID（例如第 26 行 `eval_msprt_hold_1`、第 73 行 `eval_end_go_1`），可能在 Prompt 中提供词面提示。后续轮次应在重评前匿名化所有 Prompt、上下文与夹具 ID。
- **运行留痕边界**：在线运行记录仅基于仓库内保存的评测产物（`outputs/eval/online_96_v1/`），不含独立供应商侧日志。

## 目录结构

```text
ai-experiment-decision-copilot/
├── .github/workflows/ci.yml             # CI：PostgreSQL 18、Ruff、Pytest、幂等入库与离线回归
├── artifacts/                           # 方法仿真明细 CSV 与 72 行 ASOS 优先评审队列
├── reports/                             # 方法权衡、失效边界与 review_only 治理报告
├── docs/                                # business_review_memo.md、架构图与 4 张门户截图
├── config/plans.yaml                    # 冻结实验计划配置
├── sql/                                 # PostgreSQL 18 建表、LAG 防泄露视图与口径核查
├── src/experiment_copilot/
│   ├── api/                             # 本机 FastAPI 演示路由、Pydantic v2 校验与应用工厂
│   ├── copilot/                         # 离线/在线问答路由与字段路径核对（JSON-Pointer）
│   ├── data/                            # ASOS Parquet、合成演示批次与双仓储实现
│   ├── decision/                        # 门禁决策规则与编排服务
│   ├── evaluation/                      # 96 题评测执行器与配对 McNemar / Bootstrap 统计
│   ├── portal/export.py                 # 脱敏快照导出器
│   └── stats/                           # srm / welch / msprt / obf / bayes / design / multiplicity / method_simulation
├── eval/                                # 96 题冻结夹具题集、金标与 80 份夹具文件
├── outputs/                             # portal_snapshot.json、online_96_v1 与 offline_96_v1 产物
├── scripts/                             # build_portal.py 与 run_method_simulation.py
├── portal/index.html                    # 编译生成的双模交互门户（747.1 KB）
├── compose.yaml / Dockerfile            # 本机 Docker Compose 演示镜像
└── tests/                               # 统计、接口契约、方法仿真与评测测试
```

## 局限性声明

- **原型定位**：个人专题研究原型，无线上随机分流、真实指标埋点回传、灰度自动回滚或生产级 SLA。
- **聚合快照限制（不可执行 CUPED）**：ASOS 数据集仅含累计均值、方差与样本量，无用户级明细与协变量，无法执行异常值截尾、聚类稳健标准误、异质性分群或 CUPED。
- **近似 mSPRT 与人工复核**：198 项历史回放中的 mSPRT 均为样本方差代入近似且原始停止规则不可事后核实，全部标记 `review_only = true`。
- **离线夹具评测与单模型范围**：`online_96_v1` 仅为单模型家族（`deepseek-v4.1-flash-1214`）在固定夹具题集上的系统配对（含 4 题前置免核验、`case_033` 超时与 `case_095` 核验失败），且 `eval/cases.jsonl` 存在具描述性 ID 词面线索，运行留痕仅基于本地保存的评测产物。
- **大样本 SRM 灵敏度**：千万级样本量下极小比例偏离也会令卡方显著（`[48%, 52%]` 内仍有 8 个 `SRM_FAIL` 臂），排查需结合 `p_value` 与绝对偏离量。
- **静态门户图表库外链**：[`portal/index.html`](portal/index.html) 内联全部快照数据，但引用 Apache ECharts 5.5.1 CDN。

## 参考与数据来源

- 数据集：ASOS Digital Experiments Dataset（NeurIPS 2021 Datasets and Benchmarks Track，78 组历史实验 / 24,153 行累计检查点）
- 方法文献：Johari, R., Koomen, P., Pekelis, L., & Walsh, D. (2017). *Peeking at A/B Tests: Why it matters, and what to do about it*. Proceedings of KDD 2017.
- 主要依赖：[FastAPI](https://fastapi.tiangolo.com/) · [Pydantic v2](https://docs.pydantic.dev/) · [PostgreSQL 18](https://www.postgresql.org/) · [SciPy](https://scipy.org/) · [Apache ECharts](https://echarts.apache.org/) · [Pytest](https://docs.pytest.org/) · [Ruff](https://docs.astral.sh/ruff/)
- 配套文档：[`docs/business_review_memo.md`](docs/business_review_memo.md) · [`reports/experiment_method_tradeoff_report.md`](reports/experiment_method_tradeoff_report.md) · [`docs/architecture_spec.md`](docs/architecture_spec.md)
