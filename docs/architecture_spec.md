# AI A/B 实验诊断与上线决策平台 · 架构与评测契约 v1

范围为实验前设计、实验中诊断与实验后决策回放。输出建议供人工复核，系统无发布权限。
单个 Python 包、一个 PostgreSQL 18 实例和一个中文门户即可完成全流程。统计方法由配置选择，模型只路由工具。

## 1. 目录与依赖

下表是待实现的模块边界。包内路径相对 `src/experiment_copilot/`，仓库级文件另列。

| 包内文件 | 唯一职责 |
|---|---|
| `cli.py`、`config.py` | 装载、回放、导出入口与配置验证，区分数据来源和推理模式 |
| `data/asos.py`、`data/demo.py` | 只读映射 Parquet、按固定种子生成累计检查点 |
| `data/repository.py` | 参数化查询、同一快照内按截止点读取完整检验族 |
| `stats/srm.py`、`stats/welch.py` | 分流检查、双侧终点检验及区间 |
| `stats/msprt.py`、`stats/obf.py` | 逐点混合似然比、组序贯边界与首次越界 |
| `stats/bayes.py`、`stats/multiplicity.py` | 共轭后验、同族多重比较校正 |
| `stats/design.py` | 样本量、绝对 MDE 与预计天数的双向换算 |
| `decision/service.py`、`decision/policy.py` | 组装诊断结果、按优先级裁决并锁定理由 |
| `api/main.py`、`api/schemas.py`、`api/routes.py` | FastAPI 应用、Pydantic 模型、REST 参数与错误映射 |
| `copilot/tools.py`、`copilot/router.py` | 工具注册、在线调用和离线规则分发 |
| `copilot/evidence.py`、`copilot/render.py` | 证据登记与核验、中文模板渲染 |
| `evaluation/run.py`、`evaluation/paired.py` | 双臂答题、盲评与配对推断 |
| `portal/export.py` | 导出脱敏诊断轨迹、设计网格、评测摘要和示例卡 |

仓库根目录约定如下。

- `sql/01_schema.sql`、`sql/02_views.sql`、`sql/03_checks.sql` 分别维护主键、视图和数据验收。
- `config/plans.yaml` 固化指标方向、主假设、检验族、截止点、序贯参数和决策阈值。
- `eval/cases.jsonl` 保存题面，`eval/gold.jsonl` 仅供评分器读取，`eval/fixtures/` 存独立题目快照。
- `web/index.html`、`web/app.js`、`web/vendor/echarts.min.js` 负责中文页面、交互和本地图表。
- `tests/test_stats.py`、`tests/test_contracts.py`、`tests/test_eval.py` 分管公式、服务与评测回归。
- `pyproject.toml`、`Dockerfile`、`compose.yaml`、`.github/workflows/ci.yml` 固定依赖、容器和验收入口。

依赖方向为门户 → REST → 工具或决策服务 → 纯统计函数与数据仓储。统计函数只接收类型化汇总，不读数据库或模型。
直接诊断与 Copilot 必须复用同一裁决函数。离线批处理可调用服务层，禁止另写一套统计逻辑。

## 2. 输入、粒度与 SQL 约束

真实模式由 `ASOS_PARQUET` 指向只读挂载的 `asos_digital_experiments_dataset.parquet`。缺失即报告输入错误。
`--demo` 在无原始文件、无密钥、无网络条件下用 seed=2026 生成独立批次，包含多臂、分流失衡、早显著后回落与零方差。
真实数据验收基准为 78 组实验、24,153 行累计检查点、396 条序列和 99 个处理臂。合成批次单独核验。

| PostgreSQL 18 对象 | 主键或粒度 | 核心字段与限制 |
|---|---|---|
| `audit.batch` | `batch_id` | `source,source_hash,row_count,loaded_at,check_status`，同源同版本幂等 |
| `exp.checkpoint` | `batch_id,experiment_id,arm_id,metric_id,look` | `n_c,n_t` 为 bigint，`mean_c,mean_t,var_c,var_t` 为双精度，方差按样本口径 |
| `exp.plan` | `plan_id,version` | `batch_id,experiment_id,arm_id,primary_metric,method,final_look,alpha,family,parameters,scope`，版本只读 |
| `exp.v_series` | 每序列每检查点 | 上述汇总、前一检查点样本量和异常标志，不含未来终点值 |
| `exp.v_arm_counts` | 每实验、处理臂、检查点、批次 | 跨指标核对样本量后取一对 `n_c,n_t`，冲突保留标志 |
| `audit.decision` | `trace_id` | 批次、计划版本、截止点、工具版本、证据摘要、裁决和理由码 |

1. 映射表显式标注源字段、方差单位与检查点次序。未知方差口径不得默认为标准差或标准误。
2. 主键重复、非有限均值、负样本量或负方差阻断批次发布。缺测、样本回退与零方差分别计数并保留原记录。
3. SQL 按批次核对总行数、实验数及两级复合键去重数。全量终点 SRM 清单覆盖 99 个处理臂，含不可判定行。
4. 累计值不能跨时间相加。每次先筛 `look ≤ as_of_look`，再取计划允许的最后一个共同点，缺失指定点须显式返回原因。
5. 多臂实验的共享对照不得重复累加，也不得把各臂当作独立实验。计划内所有假设使用同一个批次和截止点。
6. API 角色只读批准视图和计划，审计角色仅追加记录。标识符来自服务端枚举，用户输入按值绑定，不开放 SQL 接口。

## 3. 统计引擎与裁决顺序

### 3.1 冻结计划

每个计划固定主指标、目标臂、改善方向 `s∈{−1,+1}`、最小业务改善量 `δ_min≥0`、终点和一个主检验。
默认双侧 `α=0.05`，分流门槛 `α_srm=0.001`。阈值、混合方差、先验和信息时点必须在读取结果前登记。
`scope=retrospective` 表示历史回放。无法核实原始分流或停止规则时，展示假设下的建议并标记不可用于真实发布。
不从末次样本量倒推出早期计划，不从多种方法中挑出最显著者。回放只显示截至请求点可得的路径。

### 3.2 检验与边界

- SRM 对每个处理臂及其对照检验条件分流 50/50。基准口径按计划登记的固定计数终点，每个 experiment_id,arm_id 一行，不按指标序列计数。令 `N=n_c+n_t`，`χ²=(n_t−n_c)²/N`，自由度 1。
- 使用同一截止点的唯一计数对。期望数小于 5、指标间计数冲突或分流假设不适用时返回 `SRM_UNKNOWN`。
- `p_srm < α_srm` 记 `SRM_FAIL`。中途 SRM 是质量预警，多次查看不能解释为全程误报率保证。
- 固定周期 Welch 取 `d=mean_t−mean_c`、`v_g=var_g/n_g`、`V=v_t+v_c`、`t=d/√V`。
- 自由度 `ν=V²/Σ[v_g²/(n_g−1)]`，返回双侧 p 与 `d±t(ν,1−α/2)√V`。终点前仅作描述。
- 任组样本量小于 2、方差缺失或 `V≤0` 均不可检验，p 与区间置空。仅一侧零方差且另一侧为正时 Welch 仍可计算并告警。
- mSPRT Always-Valid 模式固定正态混合方差 `τ²>0`。设 `I=1/V`，`Z=d√I`，已知方差设计使用计划方差计算 V。
- `log LR=−log(1+τ²I)/2 + Z²τ²I/[2(1+τ²I)]`，`第 k 次查看取 p_av(k)=min(1,exp(−max_{j≤k} log LR_j))`。
- 仅在零假设下满足正态独立增量及预定方差模型时声明随时有效。汇总样本方差代入仅作近似回放，标注 `approximate`。
- Lan-DeMets OBF 只接受预定的递增信息比例 `0<t₁<…<t_K=1`，累计花费 `A(t)=2[1−Φ(z(1−α/2)/√t)]`。
- 按 `corr(Z_i,Z_j)=√(t_i/t_j)`（i≤j）递归求对称边界，使截至第 j 次首次越界的累计概率为 `A(t_j)`。
- 保留首次越界点、当时方向与边界。花费增量不可直接作为逐点 p 阈值。漏看计划点或信息量回退时停用序贯裁决。
- Normal-Normal 假设 `d|θ∼N(θ,V)`、`θ∼N(μ₀,σ₀²)`，`σ₀²>0`，后验方差 `B=1/(1/V+1/σ₀²)`。
- 后验均值 `B(d/V+μ₀/σ₀²)`，输出 `P(sθ>δ_min)` 与等尾 95% 可信区间。只作辅助证据。
- 同实验预登记的臂与指标构成固定假设族，终点 Welch 原始 p 同时输出 BH-FDR 与 Holm-Bonferroni 调整值。
- BH 取排序后 `m·pᵢ/i` 的逆向累积最小值，Holm 取 `(m−i+1)pᵢ` 的正向累积最大值，均截至 1 并还原次序。
- 不可检验项在校正内部保守填 1，展示仍为空。BH 仅探索，固定周期上线依据为 Holm。序贯主检验限定单个预注册假设。

### 3.3 决策表

按下表自上而下命中首条，保留其余质量标志。首次有效停止后锁定卡片，后续观察只用于回放。

| 条件 | action | reason_code |
|---|---|---|
| 数据冲突、SRM 失败或不可判定、不可检验、计划失效 | `BLOCK` | 对应首个质量错误 |
| 固定周期未到终点，或序贯未越界且未到终点 | `HOLD` | `WAIT_PLANNED_LOOK` |
| 主检验通过且 `s·d>0` 并达到 `δ_min` | `GO` | `PRIMARY_PASS` |
| 已到终点或已停止但未满足上线条件 | `NO_GO` | `HARM` 或 `INSUFFICIENT_EVIDENCE` |

主检验通过分别指 `p_holm≤α`、`p_av≤α` 或 `abs(Z_j)≥b_j`。未显著不能解释为等效。
回放或近似卡片强制 `review_only=true`。设计题使用 `PLAN`，信息缺失使用 `CLARIFY`，不进入上线裁决。

### 3.4 交互设计器

固定周期、等样本量、双侧正态近似。输入每组标准差 σ 或二元基线率 p₀，二元使用 `σ²=p₀(1−p₀)`。
令 `q=z(1−α/2)+z(power)`。已知绝对 MDE Δ 时每组 `n=max(2,ceil(2σ²q²/Δ²))`，反求 `Δ=q√(2σ²/n)`。
总样本量 `2n`，日总有效流量 F 已知时预计天数 `ceil(2n/F)`。比例差值以小数传输、百分点展示。
拒绝零方差、非正流量、超出概率边界的目标或同时给定 n 和 Δ。输出假设说明，规划 MDE 与业务门槛分开记录。

## 4. FastAPI 与 Pydantic 契约

请求采用严格类型，拒绝多余字段、NaN 和无穷值。`?` 表示可空，`[]` 表示列表。标识符均为非空字符串。

| 方法与路径 | 输入 | 输出 |
|---|---|---|
| `GET /healthz` | 无 | `Health(ready:bool, data_source:str, version:str)` |
| `GET /v1/experiments` | `batch_id, offset≥0, limit=1…100` | `ExperimentPage(items:ExperimentRef[], total:int)` |
| `GET /v1/experiments/{experiment_id}/series` | `batch_id, arm_id, metric_id, as_of_look` | `Series(points:Checkpoint[], flags:str[])` |
| `POST /v1/design` | `DesignRequest` | `DesignResult` |
| `POST /v1/diagnose` | `AnalysisRequest` | `Diagnosis` |
| `POST /v1/copilot/decide` | `CopilotRequest` | `GoNoGoDecisionCard` |

- `ExperimentRef(batch_id,experiment_id,arms:str[],metrics:str[],plan_ids:str[])`。`Checkpoint` 对应视图中的单点汇总。
- `AnalysisRequest(batch_id,experiment_id,arm_id,metric_id,plan_id,version:int,as_of_look:int≥1)`，服务端核对所属关系。
- `DesignRequest(kind:binary|continuous,baseline:float?,sd:float?,alpha:float,power:float,mde:float?,n_per_arm:int?,daily_total:int?)`。
- `0<alpha<0.5`、`0.5<power<1`。二元基线在开区间 (0,1)，连续指标要求 sd>0。两种求解参数恰选一个。
- `DesignResult(n_per_arm:int,total:int,mde:float,days:int?,assumptions:str[],inputs:DesignRequest)`。
- `Diagnosis(scope,method,look:int,first_crossing:int?,effect:float?,srm_p:float?,welch_p:float?,ci:Interval?,adjusted:Adjusted,sequence:Sequence,bayes:Posterior,flags:str[],action,reason_code,review_only:bool)`。
- `Interval(low,high)`、`Adjusted(bh,holm)`、`Sequence(p_av,z,boundary)`、`Posterior(probability,interval:Interval?)` 的数值项均为可空浮点。
- `CopilotRequest(question:str[1…1000],mode:offline|online,analysis:AnalysisRequest?,design:DesignRequest?)`，上下文互斥，缺必要参数时请求澄清。
- `GoNoGoDecisionCard(trace_id,mode,scope,action,reason_code,review_only:bool,summary:str,evidence:Evidence[],warnings:str[])`。
- `Evidence(call_id,path,unit,raw:Decimal,display:str)`。所有业务数值只从证据数组填入展示槽位。
- 错误体 `Error(code,message,trace_id)`。未找到返回 404，快照冲突 409，参数错误 422，证据失败 502，依赖不可用 503。
- 可解释的门禁拒绝返回 200 和 `BLOCK`。上游异常不得伪造业务拒绝或成功卡片。

## 5. Tool Calling 与数值核验

1. `offline` 以中文意图与类型化上下文选择工具，零 Key 可复现。`online` 通过 OpenAI-compatible API 选择相同的函数及参数。
2. 只注册 `diagnose_experiment(AnalysisRequest) → Diagnosis` 和 `plan_experiment(DesignRequest) → DesignResult`。计划阈值不可由模型改写。
3. 工具参数与已确认上下文逐字段一致才执行。上下文不足返回缺失字段列表。在线失败显式报错，不切换模式冒充在线结果。
4. 工具返回统一封套 `call_id,trace_id,input_hash,snapshot,tool_version,payload,units`。同一请求只允许引用本次成功调用。
5. 模型只返回理由枚举和证据路径。服务器核对 action、方向、截止点与裁决结果，按理由码规定必填路径并取回原值。
6. 以 JSON Pointer 精确定位字段，核对单位、批次、分组与区间端点。整数完全相等，原始浮点误差限 `1e−10·max(1,abs(x))`。
7. 统一十进制四舍五入，p 保留六位、百分比与百分点两位。展示值须逐字符等于格式化结果，极小正 p 显示 `<0.000001`。
8. 中文摘要与告警只用已审模板，禁用自由数字、外部引用和自行换算。空值不渲染为零，漏证、错单位或篡改即拒绝整卡并审计。

## 6. 统计驱动 AI Eval

固定 96 道互斥题，每题使用独立情景。题面、原始汇总、允许的计划参数和输出格式对两组一致，金标与评分路径隔离。

| 主类 | 题数 | 判定重点 |
|---|---:|---|
| SRM 陷阱 | 20 | 共享对照、重复指标、异常分流、正常近阈值 |
| 偷看与序贯停止 | 20 | 暂时显著、首次越界、错误的累计花费解释 |
| 不可检验边界 | 16 | 双零方差、单侧零方差、样本不足与缺失 |
| 实验前规划 | 16 | 二元与连续、正反求、单位与非法参数 |
| 终点与多重比较 | 16 | 业务门槛、方向、Holm 与 BH 分歧 |
| 贝叶斯辅助判断 | 8 | 先验敏感性、可信区间和后验误读 |

- 题目键为 `case_id,category,question,fixture_id,context`。金标含 `action,reason_code,gate_required,required_values,units`。
- 金标以独立公式或参考统计库复算后人工复核。不得用被测裁决输出反向生成标签，禁止同一实验的改写题跨集合重复计权。
- A 为无工具纯 Prompt 基线，B 为确定性工具增强 Agent。在线固定同一模型版本、温度、题序和预算，每题独立会话，记录提示版本。
- 离线只跑规则回归与已标明来源的冻结基线回放。缺基线时配对结果记 `not_run`，不得以规则模拟真实模型成绩。
- 决策准确率为 action 与首要理由均正确的题数 / 96。规划题还须满足必需数值或正确指出非法输入。
- 门禁拦截召回率为正确 `BLOCK` 且原因匹配的题数 / 金标 `gate_required=true` 的题数。另报非门禁题误拦截率。
- 数值零幻觉率以金标要求数字的题为分母。必填齐全且全部数值、方向和单位可由独立金标复核才记 1，附加无据值记 0。
- 两组共用数值判分，A 无需工具 ID。B 额外报告证据链通过率。每项按固定适用题集评分，超时、空答、格式错误均记 0。
- 每项按题配对，b 为仅 A 对，c 为仅 B 对。双侧精确 McNemar 取 `min(1,2·P[Bin(b+c,0.5)≤min(b,c)])`，无不一致对取 1。
- Bootstrap 95% CI 按适用题集的主类分层，层内有放回抽取等量题号，同步抽取 A/B，seed=2026，重复 10,000 次。
- 分别报告 A、B 与 `B−A` 的 2.5% 和 97.5% 分位数，差值用百分点。空分母记 null。主指标为决策准确率，其余标记探索性。

### 评测产物

每次写入 `outputs/eval/{run_id}/`，不可覆盖历史运行。CSV 使用 UTF-8，布尔列按 0/1 存储。

- `manifest.json` 固定数据来源、快照哈希、题库与金标版本、模型、提示、参数、模式、种子和运行状态。
- `predictions.jsonl` 每题每组一行，包含 `case_id,system,action,reason_code,claims,trace_id,error`。
- `paired_scores.csv` 每题一行，含 `case_id,category,gate_required,numeric_required` 及各指标的 `a_*,b_*`，不适用留空。
- `metrics.json` 每指标含 `n,rate_a,rate_b,delta_pp,ci_a,ci_b,ci_delta_pp,only_a,only_b,mcnemar_p,status`。
- `failures.csv` 记录 `case_id,system,error_code,path,expected,actual,unit`，供逐题复核。

## 7. 交付验收与禁区

- Docker Compose 启动 `db`、一次性 `bootstrap`、`api` 与 `web`。数据库就绪且批次校验通过后 API 才接收请求。
- Apache ECharts 静态模式读取本地预导出脚本，支持切换实验、拖动检查点、选择设计网格。网格外参数提示切换联机模式。
- 联机模式调用 REST 更新轨迹、置信区间、设计曲线与决策卡。两种模式标注数据来源、截止点和假设，不直接展示 JSON。
- CI 在空库运行 `--demo`，校验重复装载、99 臂口径的缩小样例、未来数据扰动不改变早期结果、序贯边界与规划反算。
- CI 还须覆盖证据篡改、无分歧配对、96 题分布、OpenAPI 契约及静态资源断网加载。在线评测单独授权运行。
- 禁止修改源仓库、写入原始数据、提交密钥、向模型上传原始文件、让模型计算统计量或依据历史回放自动发布。
- 本规范只定义接口与验收标准，不声明真实数据已装载、服务已部署或评测已取得提升。
