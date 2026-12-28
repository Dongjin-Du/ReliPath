# 可靠性模拟基座使用手册

**单次运行 · 开发版 0.1**　[打开演示 Notebook](../Single_Run.ipynb)　|　[日志等级](#levels)　|　[事件字典](#events)　|　[查询和复跑](#queries)　|　[建模约定](#model)

一次 `simulate` 调用生成一条系统历史。想回答“这一次什么时候坏、换了哪件、花了多少”，先查 `summary` 和 `timeline()`。要估计 50 年失效概率，还需多次独立运行及统计分析。

## 1　先跑一个能手算的例子

下载整个仓库，在根目录打开 `Single_Run.ipynb`。需要 Python 3.10 以上、NumPy 和 SciPy。缺少依赖时，在 Notebook 中单独运行 `%pip install -e .`，再重启内核。

```python
from reliability_core import Component, Cost, Policy, System, simulate

pipe = Component(
    name="A",
    life=3,
    policy=Policy(every=10, threshold=0.8),
    cost=Cost(failure=10_000, maintenance=1_000, inspection=100),
)
system = System([pipe], end=11)
run = simulate(system, seed=42)
print(run.timeline())
print(run.summary)
```

每个新件都服役 3 年，第 3、6、9 年先失效再换新。第 10 年测到的寿命消耗比例为 1/3，低于 0.8。第 11 年末剩余有效寿命为 1 年。合计 3 次事故、3 次换新、1 次检测，费用为 3 × (10,000 + 1,000) + 100 = **33,100**。

本例更换耗时为零，时间可用度为 100%，但系统已发生 3 次失效。检查“任务期内有没有炸过”应看 `system_failures > 0` 或 `first_failure_time`。不能从可用度推断整个任务期间从未失效。

<a id="levels"></a>
## 2　要保留多少记录

**先决定将来要查到多细。** 统计计数、事件历史、状态快照是三个独立的输出。日志等级不参与抽样或维修决策。普通单次调用默认 `STANDARD`。大量重复时可显式指定 `level="NONE"`。

| 数值 | 名称 | 保留内容 | 适合的问题 |
|---|---|---|---|
| 0 | `NONE` | 汇总、各部件末状态与统计、分期统计、主动请求的快照 | 每年换了多少件，花了多少钱 |
| 1 | `CRITICAL` | 加入 E03、E04、E06、E07、E16、E17 | 系统何时失效，是否发生共因事故 |
| 2 | `STANDARD` | 完整批次事件表、涉及变化的部件明细、系统状态变化 | 哪几个部件触发更换，何时恢复 |
| 3 | `DETAILED` | 再保存每次完成检测的逐件真值、读数、阈值和决策 | 哪次检测把健康件判成了待更换件 |
| 4 | `DEBUG` | 再保存事件排程、处理批次、安装寿命、老化更新、决策中间量 | 排查模型与策略，建议短时小系统使用 |

所有等级均返回同一套结果字段。关闭日志时 `events`、`inspections`、`system_history`、`debug` 为空，`summary`、`components`、`periods` 仍可查。按需申请的快照也可以在零级日志下继续模拟。较低等级没有保存的逐件数据无法从汇总反推，可用原配置和种子复跑。

**规模示例**　10,000 件每年全检一次，50 年内无故障、无维修、无阶段或性能等级变化。检测计数为 500,000，检测批次为 50。`STANDARD` 只写 52 行，分别是开始、50 次 E08 和结束。`DETAILED` 仍有 52 行主表，另存 500,000 条测量明细。若事故频发，批次和受影响部件数量仍会增加。显示上限不会限制内存占用。

<a id="events"></a>
## 3　事件字典

每条主表记录包括 `id`、`time`、`stage`、`code`、`count`、`note`、`cost`、`parents` 和按需展开的 `members`。`count` 是该批影响的部件数或单个系统事件。先看事件类型再作加总。ID 在同一条路径内有效，过滤等级后可以不连续。上游 ID 可能指向当前等级省略的记录。

| 编号 | 何时写入 | 合并与计数规则 |
|---|---|---|
| E01 | 开始运行 | 全系统一行，数量为初始部件数 |
| E02 | 部件失效 | 同时刻同一传播轮次合并，每个部件收一次故障费 |
| E03 | 系统进入故障状态 | 每个故障区间记一次，即时换新也保留。数量不等于损坏部件数 |
| E04 | 退出故障状态 | 关联此前的系统失效与恢复工作。计划停机仍可能限制实际运行 |
| E05 | 性能跨越用户指定的等级边界 | 给定 `bands` 才启用。同一状态更新已记 E03 或 E04 时省略 |
| E06 | 共同原因冲击击中在役件 | 每次有效冲击一行。损坏和收费看随后的 E02 |
| E07 | 前一轮失效引发新的连锁失效 | 每一传播轮次一行，已失效部件不会再次触发同一轮事故 |
| E08 | 检测完成并取得读数 | 同一时刻同一处理批次合并，含受检件数、决策数量及检测费 |
| E09 | 预防性换新开始 | 同批合并，按件计维护费 |
| E10 | 故障后换新开始 | 同批合并，故障损失另见 E02 |
| E11 | 延寿开始 | 同批合并，明细列出延寿量，费用归入维护费 |
| E12 | 非零耗时的维修或更换完成 | 同时完成的工单合并，零耗时不再多写一行 |
| E13 | 进入新阶段并应用部件策略覆盖表 | 一行列出覆盖数量，可查部件名。初始配置不记为切换 |
| E14 | 阶段切换 | 一次切换一行，保留原阶段和目标阶段 |
| E15 | 换新时实际装入升级版本 | 按安装批次记录。仅到达技术升级日期不写入 |
| E16 | 提前终止 | 记录超出允许失效次数或自定义停止条件 |
| E17 | 结束运行 | 正常到期和提前终止都保留一行 |

普通时钟推进、未跨等级的性能检查、常规老化、单个合格读数、费用累计和未来事件排程都不会单独占用标准事件表。系统状态变化历史单独存储。避免按日志行数统计部件失效数，也不要将 E06 或 E07 与 E02 重复计费。

<a id="queries"></a>
## 4　看摘要，按编号展开，必要时复跑

```python
# 默认最多显示 25 行。不改变后台记录。
print(run.timeline(codes=["E02", "E03", "E04"], start=2, end=7, limit=10))
print(run.components["A"])
print(run.periods[3])  # 第三个统计区间
failure = next(e for e in run.events if e.code == "E02")
print(run.details(failure.id))
```

下例有三件设备，A 换新、B 延寿、C 通过。将受检数量放大到一万件、23 件换新、5 件延寿，检测与决策仍只占 E08、E09、E11 三行，前提是同一批完成且没有附加事件。

```python
from reliability_core import Extension

routine = Policy(at=(8,), threshold=0.8)
extend = Policy(at=(8,), threshold=0.8, preventive=Extension(2))
batch = System([
    Component("A", 10, routine),
    Component("B", 10, extend),
    Component("C", 20, routine),
], end=9)
standard = simulate(batch, seed=7)
visit = next(e for e in standard.events if e.code == "E08")
print(standard.timeline())
for action in standard.actions_for(visit.id):
    print(action.label, standard.details(action.id))

# 想看 C 为什么没有更换，复跑并打开逐件读数。
detail = simulate(batch, seed=standard.summary["seed"], level="DETAILED")
assert standard.summary == detail.summary
print(detail.details(visit.id))
```

- `actions_for(id)` 返回由指定事件直接触发的维修或换新批次。`details(id)` 展开批次内的部件或观测值。E08 在标准级返回空元组，表示未保留逐件读数。不存在的 ID 会引发 `KeyError`。
- `name` 标识物理位置，`instance` 从 1 起标识该位置的安装代次。E09 和 E10 记录旧件，换新完成后代次加一，延寿不换代。工单的 `age`、`limit`、`added` 可用于核算退役时剩余寿命和延寿量。
- `system_history` 的每行依次是时刻、性能、是否停机、阶段，保存初始值和变化点。精确查阶段切换时间请看 E14。
- 同一随机路径的复跑要求配置、代码与依赖版本一致。自定义函数要使用传入的随机数生成器，避免全局随机数、外部时钟和可变闭包。日志等级可以变化。

<a id="model"></a>
## 5　输入与物理约定

用一个 `Component` 表示一个物理位置。`System` 中的顺序决定拓扑与相关矩阵的索引。全部时间、寿命和间隔使用同一单位，`time_unit` 是标签。金额也使用同一币种。

| 需要描述的量 | 输入方式 |
|---|---|
| 寿命和服役起点 | `life` 可用正数、SciPy 冻结分布、`Empirical(samples)` 或实现 `conditional(age, u)` 的对象。初始有效年龄 `age` 默认为 0，按寿命严格大于该年龄的条件抽取。初始 `failed=True` 视为起始时刻的故障，按策略处置 |
| 参数与技术升级 | `Factory(draw)` 每次安装时调用 `draw(rng)` 得到寿命模型。相同 `key` 在一次运行中共用首次结果。`upgrades=((生效时间, 新模型), ...)` 按安装时间选版本，已安装的部件保持原版本 |
| 依赖 | 默认独立。`GaussianCopula(R, kind)` 支持 `spearman`、`kendall` 和潜在高斯相关 `latent`。同一安装代次共享一组分位数，不同代次独立。也可传入确定性的 `dependence(seed, generation, n)`，返回 N 个位于 [0,1) 的分位数 |
| 结构 | 默认 `series`，还可选 `parallel`、`k_of_n(k)`、`cut_sets([0, 1], [2])`、`network(matrix, source, sink)`。有向网络矩阵元素为从零开始的部件索引，−1 代表无边。自定义 `structure(working)` 接收可用状态元组，返回性能数值。`failed_when(score)` 默认判定性能不大于 0 |
| 共因与连锁故障 | `shocks` 传入 `Shock(time, targets, label)` 序列或生成时间表的 `function(rng)`。`cascades={"A": ("B", "C")}` 定义同一时刻确定性传播，自动去重 |
| 老化 | `speed` 默认为 1。环境按 `environment_step` 从起始时刻更新，`load_transfer` 在系统状态评估时更新。两类回调接收 `(time, working)`，返回从部件名到新速度或连续寿命分布的映射。分布更新按当前有效年龄保留剩余累积风险，适用具有 `logsf` 和 `isf` 的连续分布 |
| 检测计划 | `Policy(every=2)` 定期，`at=(1, 3, 7)` 指定绝对时间，`on_failure_of=("A",)` 按故障触发。`every` 配合 `next_time(reading, rng)` 设置首次间隔与后续绝对时刻。`continuous=True` 仅支持无误差、零时长、阈值在 (0,1) 的精确越界检测 |
| 观测与决策 | 默认以有效年龄除以当前寿命上限，达到 `threshold` 即执行预防策略。可提供 `observe(fraction, age, time, rng)` 和加性 `error(rng, fraction, time)`。`decide(reading)` 只接收时间、部件名、本次读数与上次读数 |
| 维修 | `preventive` 和 `corrective` 分别指定检测后及故障后行动，可选 `"replace"`、`"none"`、`Extension(5)`、`Extension(0.2, relative=True)` 或 `Extension(function)`。函数接收随机数生成器和原始寿命。两种策略默认换新，默认无计划检测 |
| 耗时与运行 | `inspection_duration`、`replacement_duration`、`repair_duration` 默认 0。`online=True` 允许其他部件继续运行，系统是否可用还受拓扑限制。设为 False 时，该位置维修期间全系统停机，其他部件仍按各自速率老化 |
| 费用 | `Cost(failure, maintenance, inspection)` 分别按损坏件、开始维护件、完成检测件收费。延寿与换新共用维护单价。系统失效不重复计费 |
| 阶段与终止 | `Stage(name, policies, until)` 覆盖指定部件策略，其余继承。周期从阶段入口重新起算。末阶段不填 `until`。数值切换点采用绝对时间，函数条件在物理事件批次后检查。`max_failures=0` 在第一次系统失效后、故障维修开始前终止 |

### 时间与计数边界

1. 处理至终点当时发生的事件，包括最后一次检测到期末之间的失效。时钟保留 12 位小数。相同时刻依次处理既有工单完工、自然及共因故障和连锁反应、故障判定、检测读数、维修安排、环境更新、阶段切换、快照。即时维修仍先记故障。
2. 检测期间继续老化，完成时取值、计数和收费。完成前部件失效则取消未完成读数。忙碌或已失效的部件跳过新检测。跨阶段已开始的检测沿用原决策规则。
3. 工作中的部件退出可用集合，维修期间该件暂停老化。拓扑判为失效且存在损坏件时记系统故障。纯计划停机只影响可用度。重叠停机按系统实际不可用时间计一次。
4. 预防延寿加在当前寿命上限上，故障后延寿从故障时的有效年龄起算。比例延寿每次以安装时原始寿命为基数。后续检测以更新后的上限作分母。`remaining` 是当前模型下剩余有效寿命，未来环境可改变实际失效日期。
5. `periods` 从 1 编号，由 `period` 控制长度，默认 1。首期包含起始时刻，之后左开右闭。跨期停机按时间分摊。提前终止时只报告已观察区间，不能把未观察的年份填零。

## 6　保存历史并从同一时刻分支

```python
from reliability_core import Stage

base = simulate(system, seed=42, snapshots=[5])
checkpoint = base.snapshots[5]
assert checkpoint.resume().events == base.events
stopped = checkpoint.resume(stages=[
    Stage("no-maintenance", {"A": Policy(corrective="none")})
])
print(stopped.timeline(start=5))
```

快照在内存中保存部件、在途工作、待处理事件、随机流与既有记录。恢复保留原终点。分支从快照后改变策略，不会撤销已经开始的工作。若要测停维后的剩余寿命，应在分支之后寻找第一次 E03，并减去分支时刻。此前已经发生过的故障仍留在累计统计中。终点前未发生新故障时为右删失。快照会复制已有记录，请按需指定时间点。

## 7　适用范围

这是单次路径的 CPU 参考实现。输入是准备好的模型，未包含样本拟合、任意边缘分布的 Pearson 相关校准、批量蒙特卡洛、置信区间或优化器。相关初龄采用各自条件边缘再耦合，与给定联合在役证据的完整后验可能不同。离散分布存在并列值，实测秩相关也可能变化。自定义回调在本机执行，仅使用可信代码。

演示数据仅供检验计数与事件时序。实际设施的安全评估还需要用工程数据校准寿命、依赖、检测与维修模型，并独立验证。
