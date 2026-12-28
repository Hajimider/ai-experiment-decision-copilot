<div align="center">

# AI A/B 实验历史诊断与样本量规划原型

A/B 实验历史统计诊断、样本量规划、字段路径核对（JSON-Pointer）与受控 LLM 问答双模门户

[![Live Portal](https://img.shields.io/badge/Live%20Portal-GitHub%20Pages-222222?logo=githubpages&logoColor=white)](https://hajimider.github.io/ai-experiment-decision-copilot/)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)](src/experiment_copilot/api/routes.py)
[![PostgreSQL 18](https://img.shields.io/badge/PostgreSQL-18-336791?logo=postgresql&logoColor=white)](sql/01_schema.sql)
[![Apache ECharts](https://img.shields.io/badge/Portal-Apache%20ECharts%205.5-2563EB?logo=apacheecharts&logoColor=white)](https://hajimider.github.io/ai-experiment-decision-copilot/)
[![ASOS Dataset](https://img.shields.io/badge/ASOS-78%20Experiments%20%2F%20198%20Plans-0F172A)](outputs/portal_snapshot.json)
[![AI Eval](https://img.shields.io/badge/Eval-96%20Cases%20Online%20LLM%20A%2FB-7C3AED)](outputs/eval/online_96_v1/manifest.json)
[![Pytest](https://img.shields.io/badge/Pytest-18%20passed-059669?logo=pytest&logoColor=white)](tests/)
[![Ruff](https://img.shields.io/badge/Ruff-All%20checks%20passed-2563EB?logo=ruff&logoColor=white)](pyproject.toml)

[在线静态门户](https://hajimider.github.io/ai-experiment-decision-copilot/) · [结果速览](#结果速览) · [快速运行](#快速运行) · [交互门户视图](#交互门户视图) · [系统架构与 API](#系统架构与-api) · [统计与证据核验设计](#统计与证据核验设计) · [96 题在线 LLM 夹具配对评测](#96-题在线-llm-夹具配对评测) · [目录结构](#目录结构) · [局限性声明](#局限性声明) · [参考与数据来源](#参考与数据来源)

</div>

---

本仓库是一个 **A/B 实验历史诊断、样本量规划与受控 LLM 问答原型**（不是线上分流、流量实验投放或自动上线系统）。它基于公开的 ASOS Digital Experiments 数据集（78 组历史实验、24,153 行累计检查点），演示如何把“统计计算”和“大语言模型（LLM）表述”拆开：所有数值先由确定性代码算出，再要求 LLM 引用结果并通过服务端字段路径核对（JSON-Pointer），尽量减少数字改写、漏报或跳过检查门禁。

> [!IMPORTANT]
> **前置口径说明（阅读结果前必看）**：
> 1. **近似序贯与人工复核标记**：ASOS 198 项历史回放中的 mSPRT 采用**样本方差代入近似**，且原始实验的停止规则无法事后核实，因此全部结果统一标记为 `review_only = true`，仅供历史复核与方法学习，不能当作真实自动上线结论。
> 2. **无用户级明细**：ASOS 仅提供**聚合检查点**（累计均值、方差与样本量），**不包含用户级明细日志，因此不能做 CUPED 方差缩减或异常值截尾（Winsorization）**。
> 3. **评测对象边界**：96 题配对评测（`online_96_v1`）是在**冻结离线夹具题集上对同一在线 LLM 做的真实调用对照**（无工具纯 Prompt vs 工具调用 + 证据核验），**不是线上用户流量 A/B 实验**，也不代表业务转化提升。

数据与统计链路方面，PostgreSQL 18 视图（仅使用 `LAG` 回溯先前检查点，不引入未来数据）与 Python 统计模块负责 SRM 卡方审计、固定周期 Welch 检验、近似 mSPRT 序贯检验、BH/Holm 多重假设校正和样本量规划。本机 FastAPI 演示接口在输出决策卡前逐字段核对证据路径。[`outputs/portal_snapshot.json`](outputs/portal_snapshot.json) 经标准库脚本编译为单文件 Apache ECharts 门户 [`portal/index.html`](portal/index.html)，同时支持离线快照浏览与同源本机 API 联动。

<p align="center">
  <img src="docs/portal_overview.png" alt="AI A/B 实验历史诊断与样本量规划原型门户总览：78 组实验、24,153 行检查点、198 项冻结历史回放计划分布与 99 去重实验臂 SRM 审计" width="100%" />
</p>

门户以 `#F8FAFC` 浅色画布搭配顶部固定导航栏呈现，加载时探测同源 `GET /healthz`（超时 1,500 ms），连接本机服务时切换至实时计算模式，离线打开时回退到内联快照。首屏汇总 78 组实验 / 24,153 行严格 `LAG` 检查点 / 99 去重实验臂（SRM `PASS 87 / FAIL 12`）与 198 项冻结历史回放计划（`GO 9 / NO_GO 165 / BLOCK 24`）；左侧对照 `fixed_welch`（4 / 83 / 12）与 `msprt`（5 / 82 / 12）裁决及 4 类原因码，右侧 SRM 散点图支持全量 `0%–100%` 与聚焦 `48%–52%` 切换，并标注 3 个偏离最大的离群臂 `54a85a/v0 (2.99%)`、`81761c/v2 (88.67%)` 与 `eeefa3/v3 (66.64%)`。

## 结果速览

以下数据均直接读取自 [`outputs/portal_snapshot.json`](outputs/portal_snapshot.json)（批次 `asos_bdf88b27185d`）与 [`outputs/eval/online_96_v1/metrics.json`](outputs/eval/online_96_v1/metrics.json)：

| 维度 | 统计结果 | 细分分布 / 口径备注 |
| :--- | ---: | :--- |
| 数据集规模 | 78 实验 / 24,153 行检查点 | 99 去重实验臂 / 396 序列（4 指标），`count_conflict = 0`；仅聚合快照，无用户级明细 |
| SRM 审计（去重 99 臂，50/50） | PASS 87 / FAIL 12 | 4 臂超出 `[48%, 52%]`；8 个大样本微偏 `SRM_FAIL` 位于 `[48%, 52%]` 内 |
| 冻结历史回放计划（`retrospective`） | 198 计划 | `fixed_welch` 99 + 近似 `msprt` 99；全部标记 `review_only = true` |
| 回放建议动作分布（198 计划） | GO 9 / NO_GO 165 / BLOCK 24 | `fixed_welch`：GO 4 / NO_GO 83 / BLOCK 12；`msprt`：GO 5 / NO_GO 82 / BLOCK 12 |
| 回放原因码分布（198 计划） | 4 类原因码 | `INSUFFICIENT_EVIDENCE` 151 / `SRM_FAIL` 24 / `HARM` 14 / `PRIMARY_PASS` 9 |
| 96 题在线 LLM 夹具对照（`online_96_v1`） | 决策准确率 A `91.67%` (88/96) → B `98.96%` (95/96) | Δ `+7.29 pp`（Bootstrap 95% CI `[+2.08, +12.50] pp`，精确 McNemar **`p = 0.0391`**）；金标必填数值容差通过率 A `35.87%` (33/92) → B `98.91%` (91/92)（Δ `+63.04 pp`，**`p = 1.06e-16`**）；门禁召回 A `96.67%` → B `100.00%`；误阻断 `0.00%` → `0.00%`；证据链通过 `98.96%` (95/96，含 4 次前置拦截/澄清免核验，实际经核验器校验 91/92，`case_095` 因漏报 `/srm_p` 被拒) |
| 门户产物与自动化检查 | 单文件 747.1 KB | `ruff check .` 通过，`pytest -q` 18 passed |

> [!NOTE]
> `online_96_v1` 为 **96 题冻结夹具系统配对**（同一在线模型 `deepseek-v4.1-flash-1214`，`temperature=0.0`）：System A（纯 Prompt）尝试 96 题（含 `case_033` 超时）；System B 在线调用 LLM 92 题，其余 4 题由确定性入口前置处理（`case_069`–`071` 参数校验拦截、`case_072` 缺上下文直接澄清）。全部真实失败都已落盘：System A 出现 8 题决策错（含 `case_033` 1 次上游请求超时）和 59 题金标必填数值偏差/漏报；System B 真实失败 1 题（`case_095`，模型漏报 `/srm_p` 字段路径，被服务端核验器拒绝）。线上运行记录均基于本地保存的评测产物，不包含独立供应商侧日志。

## 快速运行

在线静态演示直达：[**https://hajimider.github.io/ai-experiment-decision-copilot/**](https://hajimider.github.io/ai-experiment-decision-copilot/)

仓库内已提交 [`outputs/portal_snapshot.json`](outputs/portal_snapshot.json) 与编译后的 [`portal/index.html`](portal/index.html)，无需启动数据库也能直接用浏览器打开。如需重新编译门户：

```bash
# 重新编译单文件 Apache ECharts 双模交互门户（纯标准库，无前端构建依赖）
python scripts/build_portal.py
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

CI 流水线见 [`.github/workflows/ci.yml`](.github/workflows/ci.yml)，在 `postgres:18-alpine` service 容器中执行 Ruff 检查、18 项 Pytest、两次幂等 `bootstrap --demo --db`、96 题离线回归和门户快照导出。

</details>

## 交互门户视图

门户 [`portal/index.html`](portal/index.html) 由 [`scripts/build_portal.py`](scripts/build_portal.py) 编译生成，包含 4 个视图：

- **总览与 SRM 审计**（见开篇图）：顶部为 5 张汇总指标卡，中部并排放置 198 项冻结历史回放计划的动作/原因码柱图与 99 个去重实验臂 SRM 散点图（支持 `0%–100%` 全量与 `48%–52%` 聚焦切换，仅标注偏离最大的 3 个离群点），底部是可筛选、排序和分页的明细表。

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

## 系统架构与 API

<p align="center">
  <img src="docs/architecture_flow.png" alt="AI A/B 实验历史诊断与样本量规划架构图：ASOS 聚合检查点、PG 18 LAG 防泄露视图、样本量规划、确定性统计引擎、198 项冻结历史回放门禁、96 题在线 LLM 夹具评测、字段路径核对与双模 ECharts 门户" width="100%" />
</p>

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

## 统计与证据核验设计

1. **避免未来数据泄露的窗口口径**：PostgreSQL 视图 [`sql/02_views.sql`](sql/02_views.sql) 中的 `exp.v_series` 仅使用 `LAG` 回溯先前检查点以检测样本回退（`flag_sample_rollback`），不使用 `LEAD` 或末期快照值；所有回放与 API 诊断都按 `as_of_look` 截断。
2. **去重 SRM 卡方审计**：同一实验臂下的 4 个指标共享曝光样本量。`exp.v_arm_counts` 按 `(batch_id, experiment_id, arm_id, look)` 聚合检查跨指标计数冲突（本次 ASOS 全量为 `0` 冲突），并执行 50/50 单自由度卡方检验。偏离最大的 4 个实验臂（源自 `outputs/portal_snapshot.json`）：
   - `54a85a / variant_0`：对照组 `3,320,536` vs 处理组 `102,316`，处理组占比 `2.99%`（`SRM_FAIL`）
   - `81761c / variant_2`：对照组 `1,876,887` vs 处理组 `14,690,234`，处理组占比 `88.67%`（`SRM_FAIL`）
   - `eeefa3 / variant_3`：对照组 `708,824` vs 处理组 `1,415,810`，处理组占比 `66.64%`（`SRM_FAIL`）
   - `c3d89d / variant_2`：对照组 `5,791,379` vs 处理组 `4,965,423`，处理组占比 `46.16%`（`SRM_FAIL`）
3. **固定周期与近似序贯并行回放**：每条实验臂同时冻结 `fixed_welch`（附带 Holm 与 BH 校正）和**样本方差代入近似 `msprt`**（输出随时有效 `p_av` 与首次越界 `first_crossing` 锁定）。例如 `retro_162a38_variant_1_msprt` 在 `L62` 触发首次越界锁定，但由于效应量（`0.001404`）低于业务门槛 `delta_min = 0.002`，仍标记 `BELOW_BUSINESS_MDE` 并建议 `NO_GO`。由于原始停止规则无法事后核实，所有 198 项计划都标记 `review_only = true`。
4. **字段路径核对（JSON-Pointer）**：每张 `GoNoGoDecisionCard` 的 `Evidence` 数组都记录结果字段的路径（JSON-Pointer，例如 `/srm_p`、`/effect`、`/sequence/p_av`、`/ci/low`）、工具调用编号 `call_id`、单位 `unit`、精确十进制字符串 `raw` 和展示值 `display`。服务端核验器按路径回查确定性工具的原始 JSON 输出：只要模型漏报必选路径或改写数字，就会直接拒收并返回错误。

## 96 题在线 LLM 夹具配对评测

评测运行 `online_96_v1` 使用冻结的离线夹具题集 [`eval/cases.jsonl`](eval/cases.jsonl) 与金标 [`eval/gold.jsonl`](eval/gold.jsonl)，在同一在线模型 `deepseek-v4.1-flash-1214`（`temperature=0.0`，`prompt_version=v1.1.0`）上执行 **96 题冻结夹具系统配对**：System A（纯 Prompt）尝试 96 题（含 `case_033` 超时）；System B 在线调用 LLM 92 题，其余 4 题由确定性入口前置处理（`case_069`–`071` 参数校验拦截，见 [`run.py`](src/experiment_copilot/evaluation/run.py#L138-L151)；`case_072` 缺上下文直接澄清，见 [`router.py`](src/experiment_copilot/copilot/router.py#L90-L126)）：
- **System A（纯 Prompt 基线）**：不提供统计工具，由在线 LLM 直接阅读题面输出判断与数值；
- **System B（工具调用 + 核验）**：在线 LLM 调用确定性统计工具，输出结果再经过服务端字段路径核对（JSON-Pointer）。

> [!TIP]
> 这里衡量的是“在同一冻结题集上，给同一个 LLM 接上确定性统计工具和字段路径核对后，答错和算错减少了多少”，**不是线上用户流量 A/B 实验**。统计推断采用双侧精确 McNemar 检验与按主类分层 `10,000` 次配对 Bootstrap 95% CI（`seed=2026`）：

| 评测指标 | 角色 | n | System A（纯 Prompt） | System B（工具 + 核验） | 增益 Δ (B − A) | Δ 95% Bootstrap CI | 分歧对 (仅A / 仅B) | 精确 McNemar p |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | :---: | ---: |
| `decision_accuracy` | primary | 96 | 91.67% (88/96) `[87.50%, 95.83%]` | 98.96% (95/96) `[96.88%, 100.00%]` | **+7.29 pp** | `[+2.08, +12.50] pp` | 1 / 8 | **0.0391**（`0.039063`） |
| `gate_recall` | exploratory | 30 | 96.67% (29/30) `[90.00%, 100.00%]` | 100.00% (30/30) `[100.00%, 100.00%]` | +3.33 pp | `[0.00, +10.00] pp` | 0 / 1 | 1.0000 |
| `false_block_rate`（越低越好） | exploratory | 66 | 0.00% (0/66) `[0.00%, 0.00%]` | 0.00% (0/66) `[0.00%, 0.00%]` | 0.00 pp | `[0.00, 0.00] pp` | 0 / 0 | 1.0000 |
| `numeric_zero_hallucination`（金标必填数值容差通过率） | exploratory | 92 | 35.87% (33/92) `[27.17%, 44.57%]` | 98.91% (91/92) `[96.74%, 100.00%]` | **+63.04 pp** | `[+53.26, +72.83] pp` | 1 / 59 | **1.06e-16** |
| `evidence_chain_pass_rate` | exploratory | 96 | — | 98.96% (95/96) `[96.88%, 100.00%]`（含 4 次前置拦截/澄清免核验，实际经核验器校验 91/92，`case_095` 因漏报 `/srm_p` 被拒） | N/A（仅 B） | — | — | — |

6 个评测类别决策准确率（System A → System B）：
- `pre_experiment_design`（16 题）：`56.25% → 100.00%`（A 漏报样本量/天数/MDE 或在 `case_070` 放行非法参数）
- `peeking_sequential`（20 题）：`95.00% → 100.00%`（A 在 `case_033` 上游超时）
- `srm_trap`（20 题）：`100.00% → 100.00%`
- `endpoint_multiplicity`（16 题）：`100.00% → 100.00%`
- `untestable_boundary`（16 题）：`100.00% → 100.00%`
- `bayesian_auxiliary`（8 题）：`100.00% → 87.50%`（**诚实失败案例**：System B 在 `case_095` 上因模型漏报 `/srm_p` 被核验器直接拦截为 `EVIDENCE_VERIFICATION_FAILED`）

错误明细见 [`outputs/eval/online_96_v1/failures.csv`](outputs/eval/online_96_v1/failures.csv)：System A 共 82 条错误记录（`MISSING_REQUIRED_VALUE=45, VALUE_MISMATCH=35, DECISION_MISMATCH=2`），主要集中在 mSPRT `p_av` / OBF 边界 / 贝叶斯后验概率 / SRM `p` 的数值偏差与漏报（另含 `case_033` 超时）；System B 共 3 条错误记录，全部来自 `case_095`（`MISSING_REQUIRED_VALUE=2` 为 `/adjusted/holm` 与 `/bayes/probability`，`DECISION_MISMATCH=1` 为 `ERROR:EVIDENCE_VERIFICATION_FAILED`）。离线确定性回归基准保留在 [`outputs/eval/offline_96_v1/`](outputs/eval/offline_96_v1/)（96/96 通过，用于 CI 回归检查）。

内容摘要哈希（见 [`outputs/eval/online_96_v1/manifest.json`](outputs/eval/online_96_v1/manifest.json)）：
- `cases_sha256`: `e57bce00f68c66dc965c076f42c219215c33aa1384c0168385f361fedf87570b`
- `gold_sha256`: `3f0f4005b9956b64f73008c39edb69c4f8ab41077ed869a862f480fd937eaf8b`

**指标口径与评测透明度说明**：
- **金标必填数值容差通过率**：原始产物键名仍保留为 `numeric_zero_hallucination`，但其评分器（[`src/experiment_copilot/evaluation/run.py`](src/experiment_copilot/evaluation/run.py#L321)）仅遍历金标 `required_values` 做容差与单位核对，**不代表任意自由文本中的通用“零幻觉”**。
- **ID 词面线索披露**：[`eval/cases.jsonl`](eval/cases.jsonl) 中包含具描述性的实验/上下文 ID（例如第 26 行 `eval_msprt_hold_1`、第 73 行 `eval_end_go_1`），可能在 Prompt 中提供词面提示。因此当前 `online_96_v1` 结果仅作为该固定题集上的系统配对对照，后续轮次应在重评前匿名化所有 Prompt、上下文与夹具 ID。
- **运行留痕边界**：在线运行记录仅基于仓库内保存的评测产物（`outputs/eval/online_96_v1/`），不含独立供应商侧日志。

## 目录结构

```text
ai-experiment-decision-copilot/
├── .github/workflows/ci.yml             # CI：PostgreSQL 18、Ruff、Pytest、幂等入库与离线回归
├── compose.yaml                         # 本机 Docker Compose 演示：db / bootstrap / api / web
├── Dockerfile                           # Python 3.11-slim 服务镜像
├── pyproject.toml                       # 包配置、依赖与 Ruff / Pytest 规则
├── config/plans.yaml                    # 冻结实验计划配置
├── sql/                                 # PostgreSQL 18 建表、LAG 防泄露视图与口径核查
├── src/experiment_copilot/
│   ├── api/                             # 本机 FastAPI 演示路由、Pydantic v2 校验与应用工厂
│   ├── copilot/                         # 离线/在线问答路由与字段路径核对（JSON-Pointer）
│   ├── data/                            # ASOS Parquet、合成演示批次与双仓储实现
│   ├── decision/                        # 门禁决策规则与编排服务
│   ├── evaluation/                      # 96 题评测执行器与配对 McNemar / Bootstrap 统计
│   ├── portal/export.py                 # 脱敏快照导出器
│   └── stats/                           # srm / welch / msprt / obf / bayes / design / multiplicity
├── eval/                                # 96 题冻结夹具题集、金标与 80 份夹具文件
├── outputs/                             # portal_snapshot.json、online_96_v1 与 offline_96_v1 产物
├── scripts/build_portal.py              # 纯标准库单文件 Apache ECharts 门户编译器
├── portal/index.html                    # 编译生成的双模交互门户（747.1 KB）
├── docs/                                # 架构图（SVG/PNG）、架构说明与 4 张门户截图
└── tests/                               # 18 项统计、接口契约与评测测试
```

## 局限性声明

- **原型定位**：本项目用于本科/校招阶段的统计方法验证与受控 LLM 工具调用演示，不包含线上随机分流、真实指标埋点回传、权限审计或生产级 SLA。
- **聚合快照限制（无 CUPED）**：ASOS 数据集仅提供累计均值、方差与样本量，不包含用户级明细日志，无法实施异常值截尾（Winsorization）或协变量回归方差缩减（CUPED）。
- **近似 mSPRT 与不可核实停止规则**：所有 198 项 ASOS 历史回放中的 mSPRT 均为**样本方差代入近似**，且原始实验的停止规则无法事后核实，因此全部标记 `APPROXIMATE_SEQUENTIAL` 与 `review_only = true`，仅供人工复核。
- **离线夹具评测与单模型范围**：`online_96_v1` 为 96 题冻结夹具系统配对（System A 尝试 96 题，含 `case_033` 超时；System B 在线调用 LLM 92 题 + 4 题确定性入口前置处理），并非线上用户流量实验；目前仅评测 `deepseek-v4.1-flash-1214` 单一模型家族，跨模型泛化仍需补充运行。真实失败已完整保留（System A 在 `case_033` 超时 1 次，System B 在 `case_095` 因漏报 `/srm_p` 被核验器拦截 1 次）。
- **夹具 ID 线索与证据边界**：`eval/cases.jsonl`（如第 26 行 `eval_msprt_hold_1`、第 73 行 `eval_end_go_1`）包含具描述性的实验/上下文 ID，可能带来词面提示；当前 `online_96_v1` 仅作固定题集配对对照，后续评测应匿名化全部 Prompt、上下文及夹具 ID 后重跑。此外，在线运行记录基于本地保存的评测产物（无独立供应商侧日志），且“金标必填数值容差通过率”仅核对金标必填数值字段，不对任意自由文本作通用零幻觉承诺。
- **大样本 SRM 灵敏度**：千万级样本量下极小的分流比例偏差也会使卡方检验显著（`[48%, 52%]` 内仍有 8 个 `SRM_FAIL` 臂），排查时需同时结合 `p_value` 与绝对比例偏离量判断。
- **静态门户图表库外链**：[`portal/index.html`](portal/index.html) 内联全部数据快照，但图表库引用 Apache ECharts 5.5.1 CDN；完全断网且无浏览器缓存时需改用本地静态脚本。

## 参考与数据来源

- 数据集：ASOS Digital Experiments Dataset（NeurIPS 2021 Datasets and Benchmarks Track，78 组历史实验 / 24,153 行累计检查点）
- 方法文献：Johari, R., Koomen, P., Pekelis, L., & Walsh, D. (2017). *Peeking at A/B Tests: Why it matters, and what to do about it*. Proceedings of KDD 2017.
- 主要依赖：[FastAPI](https://fastapi.tiangolo.com/) · [Pydantic v2](https://docs.pydantic.dev/) · [PostgreSQL 18](https://www.postgresql.org/) · [SciPy](https://scipy.org/) · [Apache ECharts](https://echarts.apache.org/) · [Pytest](https://docs.pytest.org/) · [Ruff](https://docs.astral.sh/ruff/)
- 架构说明：[`docs/architecture_spec.md`](docs/architecture_spec.md)
