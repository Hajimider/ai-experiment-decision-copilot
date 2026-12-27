<div align="center">

# AI A/B 实验诊断与上线决策平台

A/B 实验统计诊断、功效规划、JSON-Pointer 证据核验与双模交互门户

[![Live Portal](https://img.shields.io/badge/Live%20Portal-GitHub%20Pages-222222?logo=githubpages&logoColor=white)](https://hajimider.github.io/ai-experiment-decision-copilot/)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)](src/experiment_copilot/api/routes.py)
[![PostgreSQL 18](https://img.shields.io/badge/PostgreSQL-18-336791?logo=postgresql&logoColor=white)](sql/01_schema.sql)
[![Apache ECharts](https://img.shields.io/badge/Portal-Apache%20ECharts%205.5-2563EB?logo=apacheecharts&logoColor=white)](https://hajimider.github.io/ai-experiment-decision-copilot/)
[![ASOS Dataset](https://img.shields.io/badge/ASOS-78%20Experiments%20%2F%20198%20Plans-0F172A)](outputs/portal_snapshot.json)
[![AI Eval](https://img.shields.io/badge/Eval-96%20Cases%20Offline-7C3AED)](outputs/eval/offline_96_v1/manifest.json)
[![Pytest](https://img.shields.io/badge/Pytest-18%20passed-059669?logo=pytest&logoColor=white)](tests/)
[![Ruff](https://img.shields.io/badge/Ruff-All%20checks%20passed-2563EB?logo=ruff&logoColor=white)](pyproject.toml)

[在线静态门户](https://hajimider.github.io/ai-experiment-decision-copilot/) · [结果速览](#结果速览) · [快速运行](#快速运行) · [交互门户视图](#交互门户视图) · [系统架构与 API](#系统架构与-api) · [统计与证据核验设计](#统计与证据核验设计) · [96 题离线评测](#96-题离线评测) · [目录结构](#目录结构) · [局限性声明](#局限性声明) · [参考与数据来源](#参考与数据来源)

</div>

---

本仓库基于 ASOS Digital Experiments 数据集（78 组线上实验、24,153 行累计检查点），实现了一套可复核的 A/B 实验诊断与上线决策工具。上线评审中，分流比例失衡（SRM）和运行期反复查看 p 值经常使常规结论失真；如果直接交给大语言模型生成建议，还容易出现数字改写或跳过门禁的问题。

为避免统计结果与自然语言表述混在一起，所有数值计算都落在确定性代码里。PostgreSQL 18 视图（仅使用 `LAG` 回溯先前检查点，不引入未来数据）与 Python 统计模块负责 SRM 审计、固定周期 Welch 检验、mSPRT 序贯检验、多重假设校正及样本量规划。FastAPI 对外提供强校验 REST 接口，决策卡中的每一项数值都要经过 JSON-Pointer 证据校验。[`outputs/portal_snapshot.json`](outputs/portal_snapshot.json) 经标准库脚本编译为单文件 Apache ECharts 门户 [`portal/index.html`](portal/index.html)，同时支持离线快照浏览与同源后端实时计算。

<p align="center">
  <img src="docs/portal_overview.png" alt="AI A/B 实验诊断与上线决策平台门户总览：78 组实验、24,153 行检查点、198 项冻结计划裁决分布与 99 去重实验臂 SRM 审计" width="100%" />
</p>

门户以 `#F8FAFC` 浅色画布搭配顶部固定导航栏呈现（Swiss Scientific Studio 视觉方案），加载时探测同源 `GET /healthz`（超时 1,500 ms），在线时切换至实时计算模式，离线时回退到内联快照。首屏汇总 78 组实验 / 24,153 行严格 `LAG` 检查点 / 99 去重实验臂（SRM `PASS 87 / FAIL 12`）与 198 项冻结计划（`GO 9 / NO_GO 165 / BLOCK 24`）；左侧对照 `fixed_welch`（4 / 83 / 12）与 `msprt`（5 / 82 / 12）裁决及 4 类原因码，右侧 SRM 散点图支持全量 `0%–100%` 与聚焦 `48%–52%` 切换，直接标注 3 个最极端离群臂 `54a85a/v0 (2.99%)`、`81761c/v2 (88.67%)` 与 `eeefa3/v3 (66.64%)`。

## 结果速览

以下数据均直接读取自 [`outputs/portal_snapshot.json`](outputs/portal_snapshot.json)（批次 `asos_bdf88b27185d`）与 [`outputs/eval/offline_96_v1/metrics.json`](outputs/eval/offline_96_v1/metrics.json)：

| 维度 | 统计结果 | 细分分布 / 备注 |
| :--- | ---: | :--- |
| 数据集规模 | 78 实验 / 24,153 行检查点 | 99 去重实验臂 / 396 序列（4 指标），`count_conflict = 0` |
| SRM 审计（去重 99 臂，50/50） | PASS 87 / FAIL 12 | 4 臂超出 `[48%, 52%]`；8 个大样本微偏 `SRM_FAIL` 位于 `[48%, 52%]` 内 |
| 冻结决策计划（`retrospective`） | 198 计划 | `fixed_welch` 99 + `msprt` 99，全部标记 `review_only = true` |
| 最终动作分布（198 计划） | GO 9 / NO_GO 165 / BLOCK 24 | `fixed_welch`：GO 4 / NO_GO 83 / BLOCK 12；`msprt`：GO 5 / NO_GO 82 / BLOCK 12 |
| 裁决原因码分布（198 计划） | 4 类原因码 | `INSUFFICIENT_EVIDENCE` 151 / `SRM_FAIL` 24 / `HARM` 14 / `PRIMARY_PASS` 9 |
| 96 题离线回归（`offline_96_v1`） | 决策准确率 100.0%（96/96） | 门禁召回 100.0%（30/30）、误阻断 0.0%（0/66）、数值零幻觉 100.0%（92/92） |
| 门户产物与自动化检查 | 单文件 726.9 KB | `ruff check .` 通过，`pytest -q` 18 passed |

> [!NOTE]
> 96 题评测状态为 `offline_regression_only`（`baseline_source = not_run`），仅检验确定性离线路由器与证据核验链路的回归稳定性，不含在线大语言模型基线对照结果。全部 198 项 ASOS 历史回放计划因原始停止规则无法核实，均标记为 `review_only = true`，仅供人工复核。

## 快速运行

在线演示直达：[**https://hajimider.github.io/ai-experiment-decision-copilot/**](https://hajimider.github.io/ai-experiment-decision-copilot/)

仓库内已提交 [`outputs/portal_snapshot.json`](outputs/portal_snapshot.json) 与编译后的 [`portal/index.html`](portal/index.html)，不启动数据库也能用浏览器直接打开。如需重新生成门户，执行：

```bash
# 重新编译单文件 Apache ECharts 双模交互门户（纯标准库，无前端构建依赖）
python scripts/build_portal.py
```

<details>
<summary>API 启动、Docker Compose 部署、PostgreSQL 校验与测试命令</summary>

<br>

```bash
# 安装项目与开发依赖
python -m pip install -e ".[dev]"

# 启动 FastAPI 服务并自动挂载 portal/index.html（在线模式：http://127.0.0.1:8000）
python -m experiment_copilot.cli serve --host 127.0.0.1 --port 8000

# 如需接入 PostgreSQL 18，请通过环境变量提供连接串（示例占位符）
export DATABASE_URL="postgresql://<user>:<password>@localhost:5432/<dbname>"
python -m experiment_copilot.cli bootstrap --demo --db

# 使用真实 ASOS Parquet 导出快照（跳过数据库时为内存仓储）
python -m experiment_copilot.cli export --parquet data/raw/asos_digital_experiments_dataset.parquet --out outputs/portal_snapshot.json

# 运行 96 题离线回归评测
python -m experiment_copilot.cli eval --mode offline --out outputs/eval

# Docker Compose 一键编排（PostgreSQL 18 + bootstrap + FastAPI + Nginx）
docker compose up --build

# 静态代码检查与测试套件
python -m ruff check .
python -m pytest -q
```

CI 流水线见 [`.github/workflows/ci.yml`](.github/workflows/ci.yml)，在 `postgres:18-alpine` service 容器中执行 Ruff 检查、18 项 Pytest、两次幂等 `bootstrap --demo --db`、96 题离线评测和门户快照导出。

</details>

## 交互门户视图

门户 [`portal/index.html`](portal/index.html) 由 [`scripts/build_portal.py`](scripts/build_portal.py) 编译生成，包含 4 个视图：

- **总览与 SRM 审计**（见开篇图）：顶部为 5 张 KPI 卡片，中部并排放置 198 项计划的动作/原因码柱图与 99 个去重实验臂 SRM 散点图（支持 0%–100% 全量与 48%–52% 聚焦切换，仅标注偏离最大的 3 个离群点），底部是可筛选、排序和分页的决策明细表。

<table>
  <tr>
    <td width="100%" valign="top">
      <img src="docs/portal_sequential.png" alt="序贯轨迹回放与评审证据链核验：12 条精选实验轨迹与 JSON-Pointer 校验表" width="100%" style="height: auto;" />
      <p align="center"><b>序贯轨迹与证据链</b><br>内置 12 条回放轨迹（<code>fixed_welch</code> 6 条 + <code>msprt</code> 6 条）。截图聚焦 <code>retro_162a38_variant_1_msprt</code>（<code>metric_1</code>，<code>delta_min = 0.0020</code>，末期 <code>L70</code>）：虽然 <code>L62</code> 锁定首次越界且 <code>p_av = 0.008402</code>，但效应量 <code>δ_hat = 0.001404</code> 未达业务门槛（<code>SRM p = 0.686472</code>，辅助贝叶斯 <code>3.69%</code>），最终仍裁决 <code>NO_GO / INSUFFICIENT_EVIDENCE</code>；右侧支持对数/线性切换对比 <code>p_av</code> 与原始 Welch p，底部 9 行 JSON-Pointer 证据逐字段显示「数值一致 ✓」。</p>
    </td>
  </tr>
  <tr>
    <td width="100%" valign="top">
      <img src="docs/portal_copilot.png" alt="实验前功效设计与 AI 决策参谋工作台：样本量 MDE 曲线与 7 个真实场景决策卡" width="100%" style="height: auto;" />
      <p align="center"><b>实验设计与 AI 参谋</b><br>左侧为二元转化率/连续均值样本量与 MDE 计算器（图示 <code>p0 = 10.0%</code>、<code>MDE = 1.0 pp</code>、<code>α = 0.05</code>、<code>Power = 80%</code>、日均流量 <code>10,000</code> → 每臂 <code>14,128</code>、总样本 <code>28,256</code>、预计 <code>3 天</code>）及 <code>design_grid</code> 多基线敏感性曲线（支持对数/线性 Y 轴切换，在线模式同步调用 <code>POST /v1/design</code>）。右侧提供 7 类场景快捷卡片（<code>HOLD</code> / <code>NO_GO</code> / <code>BLOCK</code> / <code>GO</code> / <code>PLAN</code> / <code>CLARIFY</code>），图示 <code>036afc · fixed_welch · L4</code>（<code>HOLD / WAIT_PLANNED_LOOK</code>，效应量 <code>-0.000792</code>、<code>Welch p = 0.392985</code>、<code>Holm p = 1.000000</code>、<code>BH p = 0.834854</code>），9 行证据链全部「数值一致 ✓」。</p>
    </td>
  </tr>
  <tr>
    <td width="100%" valign="top">
      <img src="docs/portal_eval.png" alt="96 题统计驱动 AI Eval 评测报告：6 大评测类别与 Manifest 契约审计" width="100%" style="height: auto;" />
      <p align="center"><b>96 题 AI Eval 评测</b><br>顶部警示横幅明确标注 <code>offline_regression_only</code> 边界（<code>baseline_source = not_run</code>，未混入在线 LLM 基线结果）。5 项 KPI 展示决策准确率 <code>100.0%</code>（<code>n=96</code>）、高风险门禁召回 <code>100.0%</code>（<code>n=30</code>）、误阻断率 <code>0.0%</code>（<code>n=66</code>）、数值零幻觉 <code>100.0%</code>（<code>n=92</code>）与证据链通过率 <code>100.0%</code>（<code>n=96</code>）；中部拆解 6 大评测类别（20/20/16/16/16/8 题）及 Bootstrap <code>10,000</code> 次置信区间，底部 Manifest 审计表固化 <code>seed = 2026</code> 及 <code>cases_sha256</code> / <code>gold_sha256</code> 可复制哈希。</p>
    </td>
  </tr>
</table>

## 系统架构与 API

<p align="center">
  <img src="docs/architecture_flow.png" alt="AI A/B 实验诊断与上线决策架构图：ASOS 数据批次、PG 18 LAG 防泄露视图、实验前功效设计、确定性统计引擎、198 项冻结门禁、96 题离线评测、JSON-Pointer 证据核验与双模 ECharts 门户" width="100%" />
</p>

### REST API 接口清单

路由位于 [`src/experiment_copilot/api/routes.py`](src/experiment_copilot/api/routes.py)。请求与响应模型定义在 [`src/experiment_copilot/api/schemas.py`](src/experiment_copilot/api/schemas.py)，基于 Pydantic v2，启用 `extra="forbid"` 与 `allow_inf_nan=False`：

| 方法与路径 | 职责 | 关键输入 / 输出 |
| :--- | :--- | :--- |
| `GET /healthz` | 门户双模探测与健康检查 | 返回 `ready`、`data_source`、`version` |
| `GET /v1/experiments` | 分页查询批次内实验与计划列表 | `batch_id`、`offset`、`limit` → `ExperimentPage` |
| `GET /v1/experiments/{experiment_id}/series` | 读取指定检查点前的累计轨迹 | `batch_id`、`arm_id`、`metric_id`、`as_of_look` → `Series` |
| `POST /v1/design` | 固定周期等分流样本量与 MDE 双向规划 | `DesignRequest`（`mde` 与 `n_per_arm` 互斥）→ `DesignResult` |
| `POST /v1/diagnose` | 执行单检查点确定性统计诊断 | `AnalysisRequest` → `Diagnosis` |
| `POST /v1/copilot/decide` | 生成经 JSON-Pointer 核验的决策卡 | `CopilotRequest`（`analysis` 与 `design` 互斥）→ `GoNoGoDecisionCard` |

异常到 HTTP 状态码的映射集中在 [`src/experiment_copilot/api/main.py`](src/experiment_copilot/api/main.py)：`404`（未找到）、`409`（快照冲突）、`422`（领域与参数校验失败）、`502`（证据核验失败）、`503`（上游不可用）。

## 统计与证据核验设计

1. **无未来数据泄露的窗口口径**：PostgreSQL 视图 [`sql/02_views.sql`](sql/02_views.sql) 中的 `exp.v_series` 仅允许使用 `LAG` 回溯先前检查点以检测样本回退（`flag_sample_rollback`），禁止使用 `LEAD` 或末期快照值；所有回放与 API 诊断严格以 `as_of_look` 截断。
2. **去重 SRM 审计**：同一实验臂下 4 个指标共享曝光样本量。`exp.v_arm_counts` 按 `(batch_id, experiment_id, arm_id, look)` 聚合校验跨指标计数冲突（本次 ASOS 全量为 `0` 冲突），并执行 50/50 单自由度卡方检验。极端偏离臂示例（源自 `outputs/portal_snapshot.json`）：
   - `54a85a / variant_0`：对照组 `3,320,536` vs 处理组 `102,316`，处理组占比 `2.99%`（`SRM_FAIL`）
   - `81761c / variant_2`：对照组 `1,876,887` vs 处理组 `14,690,234`，处理组占比 `88.67%`（`SRM_FAIL`）
   - `eeefa3 / variant_3`：对照组 `708,824` vs 处理组 `1,415,810`，处理组占比 `66.64%`（`SRM_FAIL`）
   - `c3d89d / variant_2`：对照组 `5,791,379` vs 处理组 `4,965,423`，处理组占比 `46.16%`（`SRM_FAIL`）
3. **固定周期与序贯检验并行**：每条实验臂同时冻结 `fixed_welch`（附带 Holm 与 BH 校正）和 `msprt`（输出随时有效 `p_av` 与 `first_crossing` 锁定）。例如 `retro_162a38_variant_1_msprt` 在 `L62` 触发首次越界锁定，但由于锁定检查点效应量（`0.001404`）低于业务门槛 `delta_min = 0.002`，仍被标记 `BELOW_BUSINESS_MDE` 并裁决为 `NO_GO`。
4. **JSON-Pointer 数值证据链**：`GoNoGoDecisionCard` 的每条 `Evidence` 记录 `call_id`、JSON-Pointer `path`（如 `/srm_p`、`/effect`、`/sequence/p_av`、`/ci/low`）、`unit`、`raw` 精确十进制字符串和 `display` 展示值。前后端均按路径核对原始数值，避免模型改写或编造指标。

## 96 题离线评测

评测运行 `offline_96_v1` 使用固定题集 [`eval/cases.jsonl`](eval/cases.jsonl) 与金标 [`eval/gold.jsonl`](eval/gold.jsonl)，随机种子 `2026`，Bootstrap 重采样 `10,000` 次：

| 评测指标 | 角色 | 样本数 | 离线结果（B） | 95% Bootstrap CI | 在线基线（A） |
| :--- | :--- | ---: | ---: | ---: | :--- |
| `decision_accuracy` | primary | 96 | 100.0% | `[100.0%, 100.0%]` | `not_run` |
| `gate_recall` | exploratory | 30 | 100.0% | `[100.0%, 100.0%]` | `not_run` |
| `false_block_rate`（越低越好） | exploratory | 66 | 0.0% | `[0.0%, 0.0%]` | `not_run` |
| `numeric_zero_hallucination` | exploratory | 92 | 100.0% | `[100.0%, 100.0%]` | `not_run` |
| `evidence_chain_pass_rate` | exploratory | 96 | 100.0% | `[100.0%, 100.0%]` | `not_run` |

6 个评测类别分布：`peeking_sequential`（20 题）、`srm_trap`（20 题）、`endpoint_multiplicity`（16 题）、`pre_experiment_design`（16 题）、`untestable_boundary`（16 题）、`bayesian_auxiliary`（8 题），离线确定性路由器在全部 6 类上准确率均为 `100.0%`。

内容摘要哈希（见 [`outputs/eval/offline_96_v1/manifest.json`](outputs/eval/offline_96_v1/manifest.json)）：
- `cases_sha256`: `e57bce00f68c66dc965c076f42c219215c33aa1384c0168385f361fedf87570b`
- `gold_sha256`: `3f0f4005b9956b64f73008c39edb69c4f8ab41077ed869a862f480fd937eaf8b`

## 目录结构

```text
ai-experiment-decision-copilot/
├── .github/workflows/ci.yml             # CI：PostgreSQL 18、Ruff、Pytest、幂等入库与离线评测
├── compose.yaml                         # Docker Compose：db / bootstrap / api / web
├── Dockerfile                           # Python 3.11-slim 服务镜像
├── pyproject.toml                       # 包配置、依赖与 Ruff / Pytest 规则
├── config/plans.yaml                    # 冻结实验计划配置
├── sql/                                 # PostgreSQL 18 建表、LAG 防泄露视图与口径核查
├── src/experiment_copilot/
│   ├── api/                             # FastAPI 路由、Pydantic v2 严格契约与应用工厂
│   ├── copilot/                         # 离线/在线决策参谋路由与证据核验
│   ├── data/                            # ASOS Parquet、合成演示批次与双仓储实现
│   ├── decision/                        # 门禁决策策略与编排服务
│   ├── evaluation/                      # 96 题评测执行器与配对 McNemar / Bootstrap 统计
│   ├── portal/export.py                 # 脱敏快照导出器
│   └── stats/                           # srm / welch / msprt / obf / bayes / design / multiplicity
├── eval/                                # 96 题评测集、金标与 96 份夹具文件
├── outputs/                             # portal_snapshot.json 与 offline_96_v1 评测产物
├── scripts/build_portal.py              # 纯标准库单文件 Apache ECharts 门户编译器
├── portal/index.html                    # 编译生成的双模交互门户（726.9 KB）
├── docs/                                # 架构图（SVG/PNG）、架构规范与 4 张门户截图
└── tests/                               # 18 项统计、契约与评测测试
```

## 局限性声明

- **离线评测边界**：当前 `offline_96_v1` 仅验证确定性离线路由与统计工具链，未接入外部 LLM 执行配对对照（`rate_a`、`delta_pp` 与 `mcnemar_p` 均为 `null`）。后续若接入真实模型，应使用 `--mode online --baseline-file` 生成配对检验报告。
- **聚合快照限制**：ASOS 数据集仅提供累计均值、方差与样本量，不包含用户级明细日志，无法实施异常值截尾（Winsorization）或协变量回归方差缩减（CUPED）。
- **近似序贯与历史回放**：回放中的 mSPRT 采用样本方差代入近似计算，且原始实验的停止规则无法事后核实，因此卡片统一标记 `APPROXIMATE_SEQUENTIAL` 与 `review_only = true`，不可直接用于自动上线。
- **大样本 SRM 灵敏度**：千万级样本量下极小的分流比例偏差也会触发卡方检验显著（例如 `[48%, 52%]` 区间内仍有 8 个 `SRM_FAIL` 实验臂），工程排查需结合 `p_value` 与绝对比例偏离量综合判断。
- **静态门户在线图表依赖**：[`portal/index.html`](portal/index.html) 内联全部数据快照，但图表库引用 Apache ECharts 5.5.1 CDN，完全断网且无浏览器缓存时需配合本地静态脚本使用。

## 参考与数据来源

- 数据集：ASOS Digital Experiments Dataset（NeurIPS 2021 Datasets and Benchmarks Track，78 组线上实验 / 24,153 行累计检查点）
- 方法文献：Johari, R., Koomen, P., Pekelis, L., & Walsh, D. (2017). *Peeking at A/B Tests: Why it matters, and what to do about it*. Proceedings of KDD 2017.
- 主要依赖：[FastAPI](https://fastapi.tiangolo.com/) · [Pydantic v2](https://docs.pydantic.dev/) · [PostgreSQL 18](https://www.postgresql.org/) · [SciPy](https://scipy.org/) · [Apache ECharts](https://echarts.apache.org/) · [Pytest](https://docs.pytest.org/) · [Ruff](https://docs.astral.sh/ruff/)
- 架构文档：[`docs/architecture_spec.md`](docs/architecture_spec.md)
