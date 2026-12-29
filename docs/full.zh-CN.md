# relipath · 完整使用手册
[English](full.en.md) · [工程师快速入门](quickstart.zh-CN.md) · [项目主页](../README.md)

**0.1.0.dev4 · Python 3.10 及以上 · 本地 CPU 计算**

一个**位置**对应系统中一个固定的部件位。换新水泵会改变该位置的**安装代次**，位置编号保持不变。一条**路径**记录整个系统在观察期内的演化，可能经历多次换新。一个**批次**是同一项目的 M 条路径。选维护策略之前，先写清楚什么情况算丧失服务能力。

| 任务 | 章节 |
| --- | --- |
| 理解计算过程 | [1. 内部结构](#architecture) · [2. 项目格式](#project) |
| 建立物理模型 | [3. 全部字段](#inputs) · [4. 寿命模型](#life) · [5. 统计依赖与系统逻辑](#structure) |
| 设计策略 | [6. 检测、维修与阶段](#policy) · [7. 事件时钟与失效判据](#clock) |
| 扩展或复核单次模拟 | [8. Python API](#api) · [9. 输出字典](#results) · [10. 事件与日志](#events) |
| 估计风险与费用 | [11. 批量执行](#batch) · [12. 统计与风险](#risk) |
| 接入与验证 | [13. 本地 HTTP API](#http) · [14. 核验与边界](#checks) |

[输入与批量模拟手册](input-api.zh-CN.md)和[单次模拟手册](manual.zh-CN.md)提供配套算例，示例均使用合成数据。

<a id="architecture"></a>
## 1. 从设备清单到结果分布

```text
.xlsx ── load_excel ──┐
JSON / editor ────────┼── prepare ── Prepared ── run ────── Result
Python dict ──────────┘               │                       ↑
                                      └── run_many ── Batch ── replay(id)
                                                        ├── records → CSV
                                                        └── statistics → risk + metrics
Python System ──────────────────────── simulate ──────────── Result
```

| 层次与实现文件 | 责任与数据流 |
| --- | --- |
| [字段](../reliability_core/inputs/schema.py) · [Excel](../reliability_core/inputs/excel.py) · [校验](../reliability_core/inputs/contract.py) | 读取值，校验名称与类型，按位置行序合并组设置和位置设置。 |
| [预处理](../reliability_core/inputs/preprocess.py) · [拟合](../reliability_core/inputs/fitting.py) · [依赖](../reliability_core/inputs/relations.py) · [样本量](../reliability_core/inputs/planning.py) | 每次准备时复用同一样本模型的拟合结果。装配有序部件、结构、抽样器、阶段、运行计划与核对报告。此处尚未执行模拟。 |
| [模型](../reliability_core/models.py) · [寿命](../reliability_core/lifetime.py) · [引擎](../reliability_core/engine.py) | 各路径独立保存部件状态、随机流和按时间排序的事件堆。同刻事件按类型归组。执行前检查失效时钟、读数凭据和阶段编号，跳过已失效的安排。 |
| [记录](../reliability_core/records.py) · [选列](../reliability_core/outputs.py) | 事件发生时累计计数与费用。日志等级控制细节。批次开始前确定要提取的标量和列名。 |
| [执行器](../reliability_core/executor.py) · [抽样加速](../reliability_core/sampling.py) · [后处理](../reliability_core/postprocess.py) | 分配种子，对支持的分布复用条件分位数计算，按路径编号收集结果，逐列汇总有效观测。 |
| [网页服务](../reliability_core/inputs/web.py) · [批次管理](../reliability_core/inputs/jobs.py) · [前端](../reliability_core/inputs/assets/) | 本机服务管理一个内存批次。表单提交的是输入副本，之后修改表单不影响已提交的计算。 |

[Windows 启动器](https://github.com/Dongjin-Du/ReliPath/tree/main/portable)启动随包的 Python 进程，打开本地地址并管理子进程。源码版可用终端或 Python 服务对象控制，两者使用同一套模拟模型。

<a id="project"></a>
## 2. 项目格式与完整调用

Windows 启动步骤见[快速入门](quickstart.zh-CN.md)。使用源码时在仓库根目录执行 `python -m pip install .`。下列各段 Python 均可独立运行。

```python
from reliability_core.inputs import prepare

spec = {
    "system": {"n": 1, "end": 11, "seed": 42, "level": "DETAILED"},
    "defaults": {"family": "fixed", "p1": 3, "every": 10, "threshold": 0.8,
                 "failure_cost": 10000, "maintenance_cost": 1000, "inspection_cost": 100}
}
project = prepare(spec)
result = project.run()
assert result.summary["total_cost"] == 33100
assert result.summary["system_failures"] == 3
assert result.components["P1"]["instance"] == 4
assert result.periods[10]["inspection_cost"] == 100
print(result.timeline(codes=["E03", "E08"]))
```

项目是一个字典。`system` 和 `defaults` 是对象，六张可选明细表是行对象数组。稠密相关模式另用顶层 `matrix`。未知字段会报错，空白或 null 的单值字段按未填处理。用有限数、整数次数、0/1 标志和区分大小写的编号。全项目统一时间、币种和坐标单位。程序不换算单位，不计通胀与贴现。

### 图形建模和事件回放

“项目 → 泵站示例”加载含两台并联泵的合成示例。点击图块可以修改该部件的局部设置。曲线显示新件在寿命为正条件下的生存概率，即使在役件已有初龄，横轴也从零起算。“恢复继承值”会移除该部件的局部设置和初龄。“模型设置”提供全部输入表。项目 JSON 中可选的顶层 `layout` 以部件 ID 为键，每项可填显示名称 `label` 和范围为 ±1,000,000 的绘图坐标 `x`、`y`。拖动只改图面位置，物理坐标、寿命相关性和费用不受影响。

点击“连线”，先选起点再选终点。直接点击已有的线可移除它。编辑串联或并联的连线后，系统转为有向网络。图形模式保留端点 `@in` 和 `@out`，每个部件用 `unit:<id>` 表示。每条入边要求目标部件可用。通往 OUT 的末边复用最后一个部件的状态和寿命，无需额外抽样。每个图块都须能从 IN 到达，并能通往 OUT。模拟前要确认方向及旁路，旁路可能使单个部件失效后系统仍然可用。割集、K 取 N 及任意边标签的网络通过设置表编辑逻辑，仍可在部件清单中编辑参数。结构撤销最多保留 15 步，修改参数后会重置。

“模拟”在本机服务中保留一个批次。“保存批次输入”导出提交时规范化的模型和主种子，不受之后修改草稿的影响。点击分布图中有记录的条形，再选一条路径“回放”。程序用提交的模型和该条种子重新执行，日志为 `DETAILED`，不采集快照。滑杆依事件顺序移动，同一时刻的事件也能逐个核对。部件失效时系统可能仍正常，系统状态变化请看 E03 和 E04。右侧分别列出截至当前事件的费用和整条路径的最终结果。“加入比较”在当前标签页最多保留 4 份摘要。请先导出原始 CSV 和批次输入再清除批次。刷新会丢失草稿与比较摘要，已完成批次在清除或退出本机服务前仍可访问。

### Excel 与 JSON

使用[英文模板](../reliability_core/inputs/assets/template-en.xlsx)或[中文模板](../reliability_core/inputs/assets/template.xlsx)，保留全部 8 个原表名。前两表从第 5 行填 B 列，C 列字段名必须全部保留。其他表保留第 5 行英文字段名，从第 6 行开始录入。清空示例行，把公式粘贴为值。时间填数值，有前导零的编号填文本。读取时跳过空行，拒绝公式。上限为压缩后 8 MiB、展开后 32 MiB、256 个压缩条目。请勿加密或使用宏。

| 工作表 → 项目键 | 字段与行含义 |
| --- | --- |
| 系统设置 → `system` | 项目、时间、拓扑、依赖与运行参数，见第 3 节。 |
| 部件默认 → `defaults` | 全局部件参数，见第 3 节。 |
| 部件位置 → `components` | 必填 `id`，可选 `group`、`x`、`y`、`z`、`age`。行序确定矩阵索引。编号唯一且不含逗号。 |
| 局部设置 → `overrides` | `scope` 取 `group` 或 `component`。填对应 `id`、部件默认字段名 `field` 和覆盖值 `value`。同一范围、编号、字段只能赋值一次。 |
| 寿命记录 → `samples` | 样本组 `sample`、正观察时长 `time`、失效标志 `failed`。1 为实际失效，0 为右删失。 |
| 相关关系 → `pairs` | 位置编号 `left`、`right` 和系数 `rho`。每对位置只填一次。 |
| 结构事件 → `links` | `kind`、`source`、`target`、`id`。各类型含义见第 5 节。 |
| 维护阶段 → `stages` | 依次填 `name`、`until`、`value`，可覆盖 `every`、`threshold`、`preventive`、`corrective`，见第 6 节。 |

依次合并默认值、组覆盖、位置覆盖，最后读取位置行初龄。位置行和位置级覆盖同时填初龄会报错。阶段策略随后生效。网页保存的 JSON 只含项目输入。另存种子、软件版本、所选输出、CSV 和 Python 回调。项目文件可能含原始观测数据。

<a id="inputs"></a>
## 3. 全部项目字段

### `system`

| 字段 | 默认值或规则 |
| --- | --- |
| `name` | 可选项目名称。 |
| `n` | 正整数，省略时按位置行数推算。无位置行时必须填 n，自动生成 P1 至 PN。 |
| `start`, `end` | 起点默认 0，终点必填且严格晚于起点。均为绝对时刻，含两端。 |
| `time_unit`, `period` | 标签默认 `year`，汇总宽度默认 1，须为正，仅影响分期核算。 |
| `topology`, `k`, `source`, `sink` | 默认 `series`，其他四种选项及对应参数见第 5 节。 |
| `max_failures` | 空表示不限。非负整数 m 允许 m 次系统故障，第 m + 1 次即停。 |
| `mode`, `kind` | 默认 `independent`、`spearman`，见第 5 节。 |
| `rho`, `length`, `kernel` | 统一系数在 [−1, 1] 内，相关长度为正，空间核默认 `exponential`。各自按对应模式使用。 |
| `seed` | 非负整数。留空时自动生成 48 位种子，检查输入后记录实际值。 |
| `level`, `snapshots` | 默认 `STANDARD`，不设快照。快照填任务期内不重复的绝对时刻，可用逗号分隔或列表。 |
| `runs` | 计划路径数为正整数，默认 1。 |
| `target`, `confidence` | 目标概率在 (0, 1) 内，按零事故规划 M，覆盖 runs。单侧置信水平在 (0, 1) 内，默认 0.95。未填目标时预处理忽略该置信设置。 |

### `defaults`

| 字段 | 有效设置 |
| --- | --- |
| `family`, `p1`, `p2`, `sample` | 每个位置必须有寿命模型，按第 4 节填写参数或样本组。 |
| `age`, `speed`, `failed` | 初始有效年龄 0，老化速率 1，初始损坏标志 0。年龄与速率非负，标志为 1 时在起点处理故障。 |
| `every`, `at`, `continuous` | 默认不检测。正检测间隔、递增的绝对时刻表、理想连续监测（1）三选一。项目中间隔填 0 表示关闭周期检测。 |
| `on_failure_of` | 默认无联检。列出哪些位置失效时触发本位置检测。本字段与 `at` 支持逗号分隔的文本或列表。 |
| `threshold`, `noise` | 有限阈值，默认 1.0。每次读数加独立零均值正态误差，标准差非负，默认 0。 |
| `preventive`, `corrective`, `extension` | 预防和故障动作都默认 `replace`。选择延寿须填正增量，见第 6 节。 |
| `inspection_duration`, `repair_duration`, `replacement_duration` | 分别是获得读数、延寿、换新所需时间。全部非负，默认 0。 |
| `online` | 默认 1 表示施工时其他位置可继续服务。0 表示在此处施工时强制全系统停机。 |
| `failure_cost`, `maintenance_cost`, `inspection_cost` | 按每件失效、每件开工、每件完检分别收费。单价非负，均默认 0。 |

<a id="life"></a>
## 4. 寿命分布与样本拟合

| `family` | 参数及单位 |
| --- | --- |
| `fixed` | `p1` 为总有效寿命，严格大于初龄。 |
| `weibull` | 正形状参数 `p1`，正尺度参数 `p2`，尺度与时间同单位。 |
| `lognormal` | 寿命自然对数的均值 `p1` 和正标准差 `p2`。 |
| `exponential` | `p1` 为单位时间正失效率，平均寿命为 1/p1。 |
| `gamma` | 正形状参数 `p1` 和正尺度参数 `p2`，尺度与时间同单位。 |
| `fatigue` | Birnbaum–Saunders 疲劳寿命，形状 `p1`、尺度 `p2` 均为正，位置为零。 |
| `normal` | 原始正态分布的均值 `p1` 和正标准差 `p2`。抽样以活过当前年龄为条件，初龄为零也一样。 |
| `empirical` | 指定完整寿命 `sample`。在活过初龄的观测中等权抽取，重复值保留权重。 |
| `kde` | 指定至少两个不同完整寿命的 `sample`。对数时间上的高斯混合核带宽为 sd(log t) × n^(−1/5)。 |
| `fit` | 指定 `sample`，至少 3 条实际失效且失效时刻至少有 2 个不同值。允许右删失，选排名第一的分布。 |

初龄为 a，生存函数为 S，均匀抽样值为 u，总寿命上限 L 满足 `S(L) = S(a) × (1 − u)`。模型在 a 处必须仍有正生存概率，且 L > a。仅在部件在役时按“速率 × 经过时间”增加有效年龄。速率为零会暂停常规老化，外部冲击仍可导致损坏。

`compare_lifetimes` 默认比较 Weibull、对数正态、Gamma、指数和疲劳寿命分布，位置参数固定为零。指数失效率等于失效数除以总暴露时间。假设右删失非信息性。将不同失效时刻按顺序分为最多 `bins` 组，组内末时刻作为边界。用 Kaplan–Meier 生存曲线的下降量给出区间概率，末尾保留剩余尾部质量。同刻删失者仍计入该时刻的风险集。

观测概率质量为 P，候选分布质量为 Q，令 H = (P + Q)/2。评分为 `[KL₂(P,H) + KL₂(Q,H)] / 2`，单位 bit，同一网格下越小越好。排名用的是拟合数据。采用模型前请另查尾部、分箱敏感性及独立观测。实际失效少于 20 条或部分候选失败时会提示警告。

<a id="structure"></a>
## 5. 统计依赖、拓扑与联合事件

寿命矩阵描述**如何联合抽样**，拓扑决定**能否继续提供服务**。冲击在指定时刻造成损坏，连锁关系负责传播损坏。校准时避免同一物理机制重复计入。

| `mode` | 输入与含义 |
| --- | --- |
| `independent` | 无矩阵，各位置寿命使用独立均匀随机数。 |
| `constant` | `rho` 用于全部非对角元。 |
| `pairs` | 至少一行，不可自相关，未列出的配对系数为零。 |
| `matrix` | JSON 或 Python 的顶层 `matrix` 按位置顺序给出。Excel 不含稠密矩阵表。 |
| `spatial` | 所有位置填写相同且非空的坐标轴集合。欧氏距离为 d，`exponential` 取 exp(−d/length)，`gaussian` 取 exp(−(d/length)²)。Python 可用 `kernel(d)` 直接给系数。 |
| `custom` | 限 Python。传入 `dependence(seed, generation, n)`，返回 N 个 [0, 1) 内的均匀随机数。相同入参必须返回同一向量。 |

`pairs` 表与 `matrix` 数组仅用于对应模式。相关矩阵应为有限的 N × N 对称矩阵，对角为 1。系数 r 按 `spearman` 的 `2 sin(πr/6)`、`kendall` 的 `sin(πr/2)` 或 `latent` 的 r 转为潜在高斯相关。转换后矩阵须半正定。潜在相关通常与寿命 Pearson 相关不同。并列值和固定寿命会限制可观察的秩相关。

各位置独立记录安装代次，从 1 开始。即使安装日期不同，同为第 g 代的部件也使用该代的同一随机向量。换新时不会自动按邻件当前读数做条件抽样。

| `topology` 或 `links.kind` | 规则 |
| --- | --- |
| `series` / `parallel` | 分别要求全部在役或至少一个在役。 |
| `k_of_n` | 至少 `k` 个在役，k 为 1 至 N 的整数。 |
| `network` / `edge` | 从系统 `source` 至 `sink` 须存在有向通路。每条有向边用一行 `source` → `target` 对应位置 `id`。完好时须连通。 |
| `cuts` / `cut` | `source` 为割集名，每行一个位置 `id`。任一割集内全部位置不可用即失去服务。`target` 留空。 |
| `shock` | `source` 为任务期内绝对时刻，`target` 为事故名，`id` 为受影响位置。同刻同名合并，只击中在役件。 |
| `cascade` | `source` 为起因位置，`id` 为下一受损位置，`target` 留空。不可自身触发或重复。逐轮传播至无新增损坏。 |

<a id="policy"></a>
## 6. 检测、施工与阶段切换

周期检测从进入阶段后一个间隔开始。换新不会重置该时钟。`at` 使用严格递增的绝对时刻，初始阶段可含起点，后续阶段只排未来日期。`on_failure_of` 可叠加于周期或日历计划。同一位置同时收到多个请求只测一次。不在役或等待读数时跳过新请求。

完检时计算有效年龄除以当前寿命上限，应用观测模型和误差，读数 ≥ `threshold` 即按预防策略处理。读数不自动截断。读数完成前或同刻失效，该次读数作废且不收费。连续监测要求阈值严格在 0 与 1 之间、有实际预防动作、检测耗时为零、精确观测、无联检、无决策和排期回调。只有越界才计一次检测。

| 动作 | 完工时如何处理 |
| --- | --- |
| `replace` | 装入新一代，初龄归零，清空前次读数，按安装时适用的寿命模型抽样。技术升级在安装时生效。 |
| `extend` | 预防延寿在当前上限上加 `extension`，故障后延寿在当前年龄上加。保留代次与年龄。 |
| `relative` | 规则同上，增量为 `extension × 本代安装时的初始寿命上限`。反复延寿不会复利叠加基数。 |
| `none` | 不开工。已损坏的位置保持故障，阶段切换不会自动补修。 |

损坏发生时收故障费，换新或延寿开工时收维护费，读数完成时收检测费。施工可能跨过终点。施工期间该位置不可用且不老化，即使全系统停运，其他在役件仍继续老化。模型没有班组、库存或排队约束。

**阶段。** 无阶段行时使用 `base`。名称唯一，除末行外每行填写 `until` 和 `value`。`time` 表示严格递增、晚于起点且不超过终点的绝对时刻。`cost` 用正累计费用。`failures`、`system_failures`、`inspections`、`replacements` 用正整数累计件次或次数。末行两触发字段留空。处理完一批实际事件才检查阈值，可能超支。计数跨阶段累计，可在同一时刻连续切换。

阶段表的改动应用于所有位置并向后继承。阶段内显式设置 `every` 会清除日历与连续监测，保留联检。停用常规检测与维修可填 `every=0`、`preventive="none"`、`corrective="none"`。若联检也要停，须另外移除触发关系。在途工单继续，已开始的检测按开始时的策略处理读数。

<a id="clock"></a>
## 7. 事件时钟与失效判据

事件时钟按选定单位保留 12 位小数。间隔必须在舍入后仍能推进时间。同一批次内按以下次序处理。

1. 把经过的停机时间分摊到各汇总期，处理到期完工、安装和系统重评。
2. 合并初始损坏、寿命到期和冲击，逐轮处理连锁。先判断系统故障，再考虑瞬时修复。超出 `max_failures` 即在此停止。
3. 处理检测和有效读数，随后安排预防和故障工单。工期为零的工单立即完成。
4. 应用定期环境变化。在有效物理事件批次或阶段切换批次检查阶段与 `stop`。未触发终止条件时，待同刻事件处理完毕再保存所请求的快照。

`failed_when(performance)` 为真且**至少一个部件实际损坏**时，系统进入故障。恢复前只计一次。单纯计划停机降低可用率，不增加故障次数。瞬时修复可以同时产生故障与恢复，停机时长为零。计划施工与真实损坏重叠时仍可能满足两个故障条件。即使结构评分为正，`online=False` 也可能强制停机。

第 1 期含起点，以后各期左开右闭。起点 0、间隔 1 时，第 3 年整的事件计入第 3 期。末期可能不完整。指定精确时刻请用 `end` 或定时阶段。自定义条件在事件处求值，不会遍历每个日历时刻。

<a id="api"></a>
## 8. Python 公共 API

### `reliability_core.inputs`

| 调用或对象 | 返回值与限制 |
| --- | --- |
| `example()`, `template_bytes(language="zh-CN")` | 分别返回新的合成示例字典和随包工作簿字节，传入 `language="en"` 可获取英文模板。 |
| `load_excel(source)` | 接受文件名、Path 或 bytes，返回项目字典。再用 `prepare` 校验模型。 |
| `compare_lifetimes(times, failed=None, *, candidates=..., bins=8)` | 一维正时长，标志默认全为失效。从第 4 节五种候选中选不重复的模型，分箱数为整数且 ≥2。返回 `n`、`failures`、`censored`、`edges`、`observed`、`ranking`、`skipped`。每个排名项含 `family`、`parameters`、`js`、`mass`。跳过的模型对应失败原因。 |
| `pair_table(components, correlation)` | 每对位置计算一次 `correlation(row_a, row_b)`，返回可填入 `pairs` 的行列表。 |
| `zero_event_runs(target, confidence=0.95)` | 返回第 12 节零事故设计所需的最小整数 M。 |
| `prepare(spec, *, kernel=None, dependence=None, max_components=None)` | 返回 `Prepared`。位置数上限可选，核函数和自定义抽样器须配合相应模式。 |
| `RunPlan(runs, seed, level, snapshots, target, confidence)` | 执行计划。未设目标时，预处理生成的目标和置信设置均为 None。 |
| `Prepared(system, plan, spec, report, matrix)` | 编译后的 `System`、`RunPlan`、规范化项目、核对报告和转换前的只读输入相关矩阵。独立和自定义抽样时矩阵为 None。 |
| `Prepared.run(*, seed=None)`, `Prepared.run_many(**options)` | 前者产生一份 `Result`，默认用计划种子。后者按下文 `execute` 的参数产生 `Batch`。 |
| `launch(*, port=0, open_browser=True, on_exit=None)` | 开启后台服务，端口 0 表示自动选空闲端口。通过 `editor.url` 取地址，`editor.batch` 取已完成批次或 None，`editor.close()` 关闭。 |

`Prepared.report` 包含 `plan`、`order`、`resolved`（应用阶段和隐含模型默认值之前）、按样本组列出的 `fits`、`warnings`、`versions`（NumPy 与 SciPy）、`mode`、`kind`、`matrix_preview`（至多 10 × 10 或 None）、`python_hooks`（外部函数名称）。`Prepared.spec` 含实际种子和自动位置。重载时需再次提供外部函数。

### `reliability_core`

下列构造器以空集合表示未配置的序列或映射。星号后为仅限关键字的参数。Python 中关闭周期检测用 `Policy(every=None)`，输入编译器会把项目中的零间隔转为 None。

```text
simulate(system, *, seed=None, level="STANDARD", snapshots=()) -> Result
Component(name, life, policy=Policy(), cost=Cost(), age=0, failed=False,
          inspection_duration=0, repair_duration=0, replacement_duration=0,
          online=True, speed=1, upgrades=())
Cost(failure=0, maintenance=0, inspection=0)
Policy(every=None, at=(), threshold=1.0, preventive="replace", corrective="replace",
       observe=None, error=None, decide=None, next_time=None, on_failure_of=(),
       continuous=False)
Extension(amount, relative=False)
Reading(time, name, measured, previous)
System(components, end, start=0, time_unit="year", structure=series,
       failed_when=lost, bands=(), max_failures=inf, shocks=(), cascades={},
       stages=(Stage("base"),), dependence=None, environment_step=None,
       environment=None, load_transfer=None, stop=None, period=1)
Shock(time, targets, label="common cause")
Stage(name, policies={}, until=None)
Status(time, stage, failures, system_failures, replacements, repairs,
       inspections, visits, total_cost, performance)
Empirical(samples)   Factory(draw, key=None)   GaussianCopula(correlation, kind="spearman")
series(working)   parallel(working)   k_of_n(k)   cut_sets(*groups)   network(edges, source, sink)
```

- `Component.life` 可用正总寿命、`Empirical`、具备 `sf(age)` 和 `isf(q)` 的分布、通过 `conditional(age, u)` 返回总寿命上限的对象或 `Factory`。`Factory.draw(rng)` 每次安装生成模型。给定 key 后，单条路径内同键的所有位置和各代复用首次模型。`upgrades` 为按生效日期递增的（日期，寿命模型）序列。初始安装时刻取起点减初龄。
- `Empirical.values` 是按升序保存的正寿命元组，保留重复值。`Empirical.conditional(age, u)` 返回存活至初龄的总寿命。`GaussianCopula.root` 保存潜在相关矩阵的分解因子，可用 `root @ root.T` 还原该矩阵。
- `GaussianCopula` 可按 `(seed, generation, n)` 调用。`structure(working)` 把有序在役布尔元组映射为有限性能分。`series` 和 `parallel` 直接求值，另三个辅助函数返回判据函数。割集用从零开始的位置索引。网络整数方阵中 −1 表示无边，其他值为从零开始的位置索引，源汇为节点索引。`failed_when(score)` 默认分数 ≤ 0。`bands` 为递增性能边界，等于边界进入高档。
- `shocks` 可用 `Shock` 序列，或用 `shocks(rng)` 每条路径生成一次日程。目标和 `cascades` 按位置名称指定。`environment(time, working)` 从起点开始每隔正数 `environment_step` 调用，两者成对设置。`load_transfer(time, working)` 在非终止的系统重评时调用。二者返回位置名到非负速率或新连续分布的映射。非在役件和本刻已到期的部件跳过更新。
- 风险转移要求新旧分布均有 `logsf`，新分布有 `isf`。累计风险 H = −log S，更新时保持 `H_new(L_new) − H_new(age) = H_old(L_old) − H_old(age)`。技术升级用于下一次符合日期的安装，风险转移作用于在役件。
- `observe(fraction, age, time, rng)` 返回基础读数，`error(rng, fraction, time)` 加入误差。`decide(reading)` 返回 `"replace"`、`"none"` 或 `Extension`。`previous` 是本代上一次读数或 None。`next_time(reading, rng)` 给出严格晚于当前的绝对时刻或 None，需先安排首次检测。`Extension.draw(rng, limit)` 使用正数或 `amount(rng, limit)` 取值，limit 为安装时原始寿命。相对延寿再乘此上限。
- `Stage.policies` 按位置名替换整套策略，未列位置继承原策略。`until` 为绝对时刻或谓词 `until(status)`，末阶段必须为 None。`stop(status)` 返回真时提前终止。`Status.repairs` 指延寿次数。建议回调不依赖隐含的可变状态，使用传入的随机数生成器。

<a id="results"></a>
## 9. 单条路径输出字典

`Result(summary, components, periods, events, inspections, system_history, snapshots, debug)` 保存字典和列表。`summary` 对应实际观察到的整条路径。`components[name]` 跨代累计同一位置。`periods[j]` 按到达过的汇总期统计，从第 1 期开始。各日志等级都可用这些表核账。

| 三表共有字段 | 含义 |
| --- | --- |
| `failures` | 损坏件次，同一位置可多次失效。 |
| `inspections` | 获得读数的检测件次。 |
| `preventive`, `corrective` | 分别为预防性换新和故障后换新的开工件次。 |
| `replacements`, `extensions` | 换新数等于预防和故障换新之和。延寿按开工件次单列。 |
| `failure_cost`, `maintenance_cost`, `inspection_cost`, `total_cost` | 三类累计金额及其总和。 |
| `downtime` | 汇总和分期指系统不可用时长，分位置指该位置不在役时长。因重叠与冗余，不宜直接加总。 |

| 范围与字段 | 含义 |
| --- | --- |
| `system_failures`, `visits` | 仅汇总和分期。系统进入故障状态的次数及完成读数的批次数。一批可以测多件。 |
| `seed`, `start_time`, `end_time`, `time_unit` | 仅汇总。实际种子、观测起止时刻与单位标签。 |
| `termination_reason` | 汇总。`horizon` 为到期，`failure_limit` 为超过允许次数，`stop_condition` 为满足用户停止条件。 |
| `first_failure_time`, `censored` | 汇总。首次系统故障的绝对时刻。未观察到时为 None，此时删失标志为 True。 |
| `uptime`, `availability` | 汇总。观察时长减去停机时长得到运行时长，再除以观察时长得到可用率。零时长可用率为 None。 |
| `stage`, `performance`, `operating` | 汇总。末阶段名称、末态结构评分及是否运行。 |
| `state` | 位置。`up` 在役，`failed` 损坏，`preventive` 预防换新中，`corrective` 故障换新中，`extending` 延寿中。 |
| `instance`, `installed` | 位置。当前代次及安装时刻，换新完工之前仍属于旧件。 |
| `age`, `limit`, `remaining` | 位置。有效年龄、当前总上限、剩余有效寿命。已损坏未恢复时余量为零，剩余日历时间取决于后续速率。 |
| `last_inspection`, `last_measurement` | 位置。本代最近一次完检时刻与读数。尚未完检时两者为 None。 |

### 追溯一项决策

```python
from reliability_core import Component, Policy, System, simulate

unit = Component("A", 10, policy=Policy(every=4, threshold=0.75))
r = simulate(System([unit], 12), seed=12, level="DETAILED", snapshots=(5,))
visit = next(e for e in r.events if e.code == "E08" and e.time == 8)
assert r.details(visit.id)[0].measured == 0.8
assert r.actions_for(visit.id)[0].code == "E09"
assert r.snapshots[5].resume().summary == r.summary
```

- `Result.timeline(*, codes=None, start=None, end=None, limit=25)` 返回预览文本，两端均包含。可传单个编号或一组编号。正整数显示上限不减少实际存储量。
- `Result.details(event_id)` 返回成员元组，E08 返回已保存的观测。找不到编号时抛出 KeyError。`Result.actions_for(event_id)` 返回直接关联的 E09、E10、E11 批次。
- `snapshots[t]` 保存 `Snapshot`，包含 `time`、在途工单、随机流状态和此前历史。`Snapshot.resume(*, stages=None)` 返回新的 Result。传入的新阶段从快照时刻开始。汇总包含历史，比较后续增量须扣除此前累计值。若此前已经故障，分支后首次故障需从事件表另查。

<a id="events"></a>
## 10. 历史记录、诊断与事件编号

`Level` 取 0–4。`simulate` 可接收等级或名称。`NONE`（0）保留计数和请求的快照。`CRITICAL`（1）保留 E03、E04、E06、E07、E16、E17。`STANDARD`（2，默认）记录全部批次、成员变化与系统历史。`DETAILED`（3）增加逐件读数。`DEBUG`（4）增加诊断。日志不消耗随机数。

| `CODES` 编号 | 写入条件 |
| --- | --- |
| E01 | 开始，数量为位置总数。 |
| E02 | 同轮部件损坏，逐件收取故障费。 |
| E03 | 进入系统故障状态，即时恢复也记录。 |
| E04 | 退出故障状态，关联上一次进入事件。 |
| E05 | 性能跨档，若本次重评已记录 E03 或 E04 则省略。 |
| E06 | 冲击命中至少一个在役位置，损坏收费见 E02。 |
| E07 | 连锁传播到下一轮目标。 |
| E08 | 检测完成批次，含件数、决策数及检测费。 |
| E09 | 预防性换新开始。 |
| E10 | 故障后换新开始。 |
| E11 | 延寿开始，成员明细含增量。 |
| E12 | 非零工期的工作完工。瞬时动作不另记完工行。 |
| E13 | 阶段切换时应用策略覆盖。 |
| E14 | 阶段切换，包含前后名称。 |
| E15 | 换新时安装了升级版本。 |
| E16 | 触发提前终止条件。 |
| E17 | 结束路径，含提前结束。 |

```text
events[]          Event(id, time, stage, code, count, note, cost, parents, members)
event.members[]   Member(name, instance, before, after, age, limit, cost, added)
inspections[]     Observation(event_id, time, component, instance, true_fraction,
                              measured, threshold, action)
system_history[]  (time, performance, down, stage)
debug[]           (time, "schedule", kind, due)
                  (time, "process", counts_by_kind)
                  (time, "install", name, instance, age, limit)
                  (time, "aging", name, age, speed, limit)
                  (time, "decision", name, true_fraction, measured, threshold, action)
```

`Event.label` 对应 `CODES[code]`。编号仅在本路径内有效，可能不连续，`parents` 可指向被省略的事件。`count` 为受影响成员数或一次系统事件。`cost` 已是整批费用，再加明细将重复计费。系统历史记录初始状态和性能或停机状态变化。仅阶段改变可能只见于 E14。两种延寿在观测表中均标为 `extend`。

若 10,000 个完好位置每年全检，持续 50 年且无其他变化，默认历史仅有 52 行（起点、50 批检测、终点）。实际检测为 500,000 件次。详细模式额外保存 500,000 条读数。统计分布用批次记录，需要追查时再复跑指定路径。

<a id="batch"></a>
## 11. 批量接口、复现与 CSV

```text
Outputs(summary=DEFAULT_METRICS, components=(), periods=(),
        component_ids=None, period_ids=None)
execute(project, *, outputs=None, runs=None, workers="auto", extra=None,
        progress=None, cancelled=None, optimized=True, chunk_size=None) -> Batch
Batch(project, records, metrics, elapsed, workers)
summarize(batch, *, confidence=None) -> dict
```

```python
from reliability_core import Outputs, execute, summarize
from reliability_core.inputs import example, prepare

p = prepare(example())
selection = Outputs(summary=("total_cost", "system_failures"),
                    components=("remaining",), component_ids=("P1",),
                    periods=("inspections",), period_ids=(1, 5))
b = execute(p, outputs=selection, workers=1, runs=64)
row = b.records[16]
assert row["run_id"] == 17
assert row["component[P1].remaining"] == b.replay(17).components["P1"]["remaining"]
assert row["period[5].inspections"] == b.replay(17).periods[5]["inspections"]
print(summarize(b)["risk"])
b.to_csv("paths.csv")
```

| 参数 | 行为 |
| --- | --- |
| `project`, `runs` | 传入 Prepared。显式路径数仅覆盖本次计划，整数范围为 1 至 2⁴⁹ − 1。可用内存限制通常远低于此值。 |
| `outputs` | 可传 Outputs 或汇总字段列表、元组。选项见第 9 节。去除重复项，含自定义项在内至少选一项。每行已有 `seed`。 |
| `component_ids`, `period_ids` | 在 Outputs 中按位置名称和从 1 开始的整数期号筛选。省略则对全部位置或时段展开已选指标。 |
| `workers` | `"auto"` 按可用 CPU 自动选择，最多 8 个。正整数指定进程数上限，实际不超过 M。1 为串行。 |
| `chunk_size` | 每个并行任务的路径数为正整数，省略时自动调整。 |
| `optimized` | True 跳过不需要的明细、日志及快照。False 为每条路径生成完整 Result 再取列。 |
| `extra` | 新标识符到 `function(result)` 的映射。返回单个有限数、布尔值、字符串或 None。不能与保留或汇总字段重名。启用完整 Result 计算。 |
| `progress`, `cancelled` | 主进程从零开始调用 `progress(completed, total)`。检查到 `cancelled()` 为真时抛出 `concurrent.futures.CancelledError`，不返回部分批次。 |

默认选择 `system_failures`、`failures`、`replacements`、`extensions`、`inspections`、`total_cost`、`downtime`、`availability` 和 `first_failure_time`。`Batch.records` 是字典列表，每行开头固定有 `run_id`、`seed`、`end_time`、`termination_reason` 和 `censored`。其余列直接用指标名或 `component[P1].remaining`、`period[5].inspections` 这样的名称。已到达但无事件的时段计数为零，未到达的时段为 None。

- `Batch.project` 保留已准备的输入，`metrics` 指列入统计的指标名，`elapsed` 为执行秒数，`workers` 是选定的并发进程数。`Batch.replay(run_id)` 使用保存的种子和原日志、快照设置复跑。编号从 1 开始，列表索引从 0 开始。
- 路径 1 使用计划种子。其余种子按编号分配且批内不重复。自动模式可用最初至多 8 条路径估计并行收益，这些路径计入正式结果。主进程最多排队两倍于进程数的任务块，按提交顺序收集。子进程限制数值库线程。复跑时保持输入、版本和回调行为一致。
- `Batch.csv_chunks()` 分块生成 UTF-8 字节，开头带 BOM。`Batch.to_csv(path)` 写入或覆盖文件并返回 Path。None 导出为空单元格。去除前导空白后以电子表格公式字符开头的文本会加保护性单引号。表格软件中长种子列按文本导入。

<a id="risk"></a>
## 12. 统计、删失与风险

`Batch.statistics(*, confidence=None)` 等价于 `summarize(batch, confidence=...)`。置信水平在 (0, 1) 内，省略时用计划值或 0.95。返回 `n`（完成路径数）、`metrics`（逐列报告）、`risk` 和 `termination`（停止原因频数）。

| 报告字段 | 解释 |
| --- | --- |
| `n`, `missing`, `kind` | 有效数、缺失数与类型 `empty`、`category` 或 `number`。缺失不补零。首次系统故障时刻只对已观察到的故障统计。 |
| `mean`, `std`, `se` | 数值均值、以 n − 1 为分母的样本标准差和均值标准误 std/√n。n = 1 时后两项为 None。 |
| `min`, `p05`, `median`, `p95`, `max` | 极值和线性插值的经验分位数。中间 90% 描述路径差异，均值的不确定性另看标准误。 |
| `frequencies` | 每项含 `value`、`count` 和有效值中的 `fraction`。用于分类、常量和跨度不超过 30 的整数列。 |
| `histogram` | 其余数值列返回 `edges`、`counts`。最多 min(24, ceil(√n)) 箱。各箱左闭右开，末箱含右端。 |
| `risk.hits`, `early`, `unknown` | 分别是出现过系统故障的路径数、提前结束数、提前结束且尚未出现系统故障的路径数。 |
| `risk.probability`, `confidence`, `upper` | 故障路径比例、单侧置信水平及精确 Clopper–Pearson 上限。若 unknown > 0，概率和上限均为 None。 |
| `risk.target`, `below_target` | 目标概率与是否满足严格上限要求的标志。上限严格小于目标为真，任一项缺失时标志为 None。 |

设独立路径数 M，至少发生一次系统故障的路径数 h，置信水平 c。当 0 < h < M 时，上限为 Beta(h + 1, M − h) 的 c 分位数。全部命中时为 1，零命中时为 `1 − (1 − c)^(1/M)`。一条路径故障六次也只贡献一次命中。概率对应完整任务期，例如整整 50 年。

```python
from reliability_core.inputs import zero_event_runs
m = zero_event_runs(0.0001, confidence=0.95)
assert m == 29956
assert 1 - 0.05**(1/m) < 0.0001 <= 1 - 0.05**(1/(m-1))
```

29,956 条零命中路径的要求以预先固定的策略、样本量和事件定义为前提。对多个检测间隔筛优会改变推断条件。请换用新种子做独立确认。区间度量给定模型下的蒙特卡洛抽样波动，不包含模型选错和参数校准误差。估算全期预算要让路径运行至终点。首故即停会丢失后续工单，也可能遗漏该次故障的修复费。

<a id="http"></a>
## 13. 本地 HTTP API 与限额

`python -m reliability_core.inputs --port 0 --no-browser` 会打印所分配的地址。使用完整的 `http://127.0.0.1:<port>`。Origin 须省略或与该地址同源。服务仅限本机使用。这些接口供网页使用，可能随预览版变化。除工作簿导入外，提交 UTF-8 JSON，类型为 `Content-Type: application/json`。使用精确路径，不附查询字符串。

| 路径 | 请求与响应 |
| --- | --- |
| `GET /`, `/app.js`, `/language.js`, `/diagram.js`, `/replay.js`, `/batch.js`, `/style.css` | 本机网页及静态资源。 |
| `GET /guide`, `GET /template.xlsx`, `GET /template-en.xlsx` | 分别返回双语 HTML 手册和可下载的工作簿字节。 |
| `GET /schema` | 返回 `schema`、`example`、`pump`、`outputs`。输出目录含 `summary`、`components`、`periods`、`defaults`、`max_workers`、`max_runs`。 |
| `POST /import` | 以 `application/octet-stream` 提交 XLSX 原始字节，返回解析项目，仍须校验。 |
| `POST /prepare`, `POST /run` | 直接提交项目。均返回 `report`。试跑还返回 `summary` 与最多 15 批事件的 `timeline` 预览。 |
| `POST /curve` | 输入项目形式的单部件寿命配置，将展开值填入 `defaults`，可附 `samples`。返回年龄 `x`、生存概率 `y` 和最佳拟合 `winner` 或空值。 |
| `POST /trace` | 发送项目，返回空的 `run_id`、`project`、`summary` 和带检测读数 `observations` 的有序 `events`。事件与读数合计上限 25,000 条。 |
| `POST /batch/project` | 发送 `id`，获取已完成批次的规范化项目，包含主种子。 |
| `POST /batch/paths` | 发送 `id`、`metric`、从零起算的分组 `bin` 和偏移 `offset`。返回 `id`、`total` 和最多 20 条 `items`，含 `run_id`、`value` 和 `seed`。分箱使用原始边界值，仅最后一箱包含右端点。 |
| `POST /batch/replay` | 发送 `id` 和从 1 开始的 `run_id`。返回对应路径的回放，`summary` 含原路径种子。 |
| `POST /batch` | 提交 `project`，可选 `outputs`（Outputs 五字段）和 `workers`。返回运行状态与 `id`。 |
| `GET /batch` | 获取当前状态，初始为 `{"state":"empty"}`。可选的 `trend` 按路径编号列出完成数和累计故障比例。轮询至完成、取消或错误。 |
| `GET /batch/{id}/raw.csv` | 按当前已完成编号下载 CSV 流。编号无效或尚不可下载返回 404。 |
| `POST /batch/cancel`, `POST /batch/clear` | 提交 `{"id":"…"}`。取消异步完成，请等终态再清除。两者都返回状态。 |

运行批次含 `state`、`id`、`completed`、`total`、`seed`、`name`、`start`、`end`、`unit`、`requested_workers` 和 `outputs`。轮询时增加秒数 `elapsed`。`done` 增加 `workers`、`elapsed`、`statistics`、`preview`（至多 5 行 14 列）与 `columns`。`error` 附错误信息。`cancelled` 不提供部分统计。一次只保留一个批次，新建前必须清除旧批次。

```python
import json
from urllib.request import Request, build_opener, ProxyHandler
from reliability_core.inputs import launch

editor = launch(open_browser=False)
client = build_opener(ProxyHandler({}))
try:
    with client.open(editor.url + "schema", timeout=10) as response:
        spec = json.load(response)["example"]
    req = Request(editor.url + "prepare", data=json.dumps(spec).encode(),
                  headers={"Content-Type": "application/json"})
    with client.open(req, timeout=10) as response:
        assert json.load(response)["report"]["order"] == ["P1", "P2", "P3"]
finally:
    editor.close()
```

Windows 启动器另启用 `POST /exit`，将 `GET /schema` 返回的本次 `exit_token` 放入 `X-Workbench-Token`。有效请求返回 `{"closing":true}`。源码服务仅在启动时提供 on_exit 回调后启用该端点，收到有效请求时执行该回调。桌面版导出批次后请用退出按钮关闭。

**限额。** 请求体非空且至多 8 MiB。最多 512 个位置、1,024 行结构事件、六表合计 20,000 条明细、50 个阶段、10,000 个时段。网页种子和 M 须小于 2⁵³。试跑允许 8 个快照，在检查点核对 15 秒时间预算。网页每路径检测、失效、延寿与换新合计限 50,000 件次。批次最多 200,000 条路径，进程上限为 8 与可用 CPU 数的较小值，含保留字段在内至多 2,000 列、4,000,000 个单元格。超出时可用 Python API。

校验失败通常返回 HTTP 400 和 `error`。403 检查主机与来源，404 检查路径或批次编号，415 检查媒体类型。提交成功以后后台批次仍可能进入 `error`。

<a id="checks"></a>
## 14. 核验与工程边界

1. 运行[快速入门](quickstart.zh-CN.md)两份验算例。分别按位置和时段汇总费用，都应等于整条路径的费用。重叠的部件停机时间不可直接相加。
2. 独立指数寿命串联系统无干预、无冲击时，任务时长 T 内至少一次故障的概率可用 `1 − exp(−T × 各失效率之和)` 核对。检查每个位置的初龄、失效模型与时钟。
3. 固定种子比较 `workers=1` 与自动模式。抽一行用 `replay` 核对。若路径报错，记录编号和种子，按完整模型复跑，对照时钟精度检查各耗时。跨依赖版本须另核验随机结果。
4. 归档输入文件、规范化配置、拟合排名、软件版本、策略、输出列、种子和 CSV。蒙特卡洛结果依赖指定模型，不能替代安全认证。本版不提供自动策略寻优、资源调度或 GPU 计算。

[输入和批量示例](input-api.zh-CN.md) · [单次模拟示例](manual.zh-CN.md) · [回到内部结构](#architecture)
