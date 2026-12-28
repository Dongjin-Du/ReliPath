# 可靠性模拟基座使用手册

[English](manual.en.md) · [完整手册](full.zh-CN.md) · [工程师快速入门](quickstart.zh-CN.md)

**单次模拟 · Python 3.10+ · 开发版 0.1.0.dev2**　[输入 API、Excel 与本地网页](input-api.zh-CN.md) · [配套 Notebook](../Single_Run.ipynb) · [模型定义](../reliability_core/models.py) · [事件实现](../reliability_core/engine.py)

一段管道每隔十年才检一次，期间坏了三次，账上应该有几笔费用？两台泵各停两年，并联运行时全站停了多久？已经维护了三十年的设施，今天开始停维还能撑多久？本手册用可核对的算例回答这些问题。

**使用方法**　每个 Python 代码框都能单独运行。先读工程假设，再改输入。代码里的 `assert` 是对原始示例的验算，修改参数后请同步更新预期值。

| 我现在想做什么 | 从这里开始 |
|---|---|
| 第一次上手，从自己的设备表建立模型 | [01 跑通与核账](#start) · [02 输入与单位](#model) |
| 录入旧设备、寿命样本或不确定的参数 | [03 寿命与初龄](#life) · [04 相关性与共因事故](#dependence) |
| 模拟冗余、降级、连锁失效和环境变化 | [05 系统结构](#topology) · [06 动态老化](#aging) |
| 设检测误差、动态复检、延寿或换新 | [07 检测与决策](#inspection) · [08 维修与停机](#repair) |
| 模拟经费中断或比较两种策略 | [09 阶段、预算与快照](#stages) |
| 读懂同一时刻的多行记录，控制日志量 | [10 时间顺序](#clock) · [11 日志等级](#levels) · [12 事件字典](#events) · [13 追溯与复跑](#queries) |
| 导出统计，解释概率与风险 | [14 输出与对账](#outputs) · [15 从路径到风险](#risk) |
| 查参数、排查结果异常 | [16 输入速查](#reference) · [17 故障排查与适用范围](#checks) |

<a id="start"></a>
## 01　跑通第一条管道，逐笔核账

下载并解压 [main 分支源码](https://github.com/Dongjin-Du/pipeline-scheduler/archive/refs/heads/main.zip)，在根目录打开 `Single_Run.ipynb`。使用本地浏览器批量运行时，请打开 `Input_Workbench.ipynb` 并参阅[输入与批量模拟手册](input-api.zh-CN.md)。[历史版 Streamlit 原型](https://github.com/Dongjin-Du/pipeline-scheduler/tree/archive/streamlit-prototype)保留了旧算法和配套说明。

- **Jupyter**　先把 `%pip install -e .` 放在独立单元格运行，重启内核。装好后从第一格开始执行。安装命令会按 `pyproject.toml` 配置所需依赖。
- **普通 Python 环境**　在项目根目录执行 `python -m pip install .`。建议用独立虚拟环境，先核对 Notebook 所用的解释器。
- **版本核对**　下例打印实际导入位置和依赖版本。若显示旧工作目录，先修正内核或路径再解读结果。

```python
import sys
import numpy
import scipy
import reliability_core

print(sys.executable)
print(reliability_core.__file__)
print(numpy.__version__, scipy.__version__)
```

### 一次运行应满足什么条件

一件设备的每一代都恰好能用 3 年。每 10 年做一次检测，已消耗寿命达到 80% 时预防性更换。发生故障立即换新，费用按每次损坏 10,000、每次维护 1,000、每件检测 100 计算。观察 11 年。

```python
from reliability_core import Component, Cost, Policy, System, simulate

pipe = Component(
    name="A", life=3,
    policy=Policy(every=10, threshold=0.8),
    cost=Cost(failure=10_000, maintenance=1_000, inspection=100),
)
run = simulate(System([pipe], end=11), seed=42)
print(run.timeline())
s = run.summary
assert [e.time for e in run.events if e.code == "E03"] == [3, 6, 9]
assert (s["failures"], s["replacements"], s["inspections"]) == (3, 3, 1)
assert s["total_cost"] == 33_100
assert run.components["A"]["remaining"] == 1
```

| 年份 | 现场发生的事 | 当次费用 | 累计费用 |
|---|---|---:|---:|
| 0 | 初始件投入运行，安装费未计入 | 0 | 0 |
| 3 | 第 1 代故障，换为第 2 代 | 11,000 | 11,000 |
| 6 | 第 2 代故障，换为第 3 代 | 11,000 | 22,000 |
| 9 | 第 3 代故障，换为第 4 代 | 11,000 | 33,000 |
| 10 | 第 4 代已运行 1 年，消耗 1/3，继续服役 | 100 | 33,100 |
| 11 | 观察结束，第 4 代已运行 2 年 | 0 | 33,100 |

**为什么可用度是 100%，却有 3 次系统事故？** 瞬时换新的停机区间长度为零。离散事件仍记录 3 次从正常进入故障的转换。问“是否出过事故”请查 `system_failures > 0`，问“停了多长时间”请查 `downtime`。两者都要保留。

<a id="model"></a>
## 02　把设备清单变成输入

每个物理位置对应一个 `Component`。同一个位置换新后 `name` 不变，`instance` 从 1 递增。工单追踪用位置名和代次共同标识一件实物。`System` 收集这些位置及其共同遵守的结构和阶段规则。`simulate` 接收完整系统并返回一次运行的 `Result`。

### 从 N 行表格录入

例如三段管道从日历年 2025 开始观察。表中的寿命是新件的总有效寿命。年龄表示开始时已消耗的有效年数。本例假设此前每年消耗一个寿命年。

| 位置 | 总寿命 | 已服役 | 检测周期 | 换新耗时 | 故障损失 | 换新或延寿单价 | 检测单价 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 上游 | 12 | 3 | 2 | 0.25 | 20,000 | 1,500 | 100 |
| 中段 | 8 | 6 | 1 | 0.5 | 50,000 | 2,000 | 120 |
| 下游 | 15 | 0 | 无 | 0.25 | 15,000 | 1,000 | 80 |

```python
from reliability_core import Component, Cost, Policy, System, simulate

rows = [
    ("上游", 12, 3, 2,    0.25, 20_000, 1_500, 100),
    ("中段",  8, 6, 1,    0.50, 50_000, 2_000, 120),
    ("下游", 15, 0, None, 0.25, 15_000, 1_000,  80),
]
parts = [
    Component(name, life=life, age=age, replacement_duration=duration,
              policy=Policy(every=interval, threshold=0.8), cost=Cost(f, m, i))
    for name, life, age, interval, duration, f, m, i in rows
]
r = simulate(System(parts, start=2025, end=2027, period=1), seed=8)
print(r.timeline())
assert r.summary["inspections"] == 3
assert r.summary["visits"] == 2
assert r.summary["preventive"] == 1
assert r.summary["total_cost"] == 2_340
assert r.summary["downtime"] == 0.5
assert r.summary["system_failures"] == 0
```

中段到 2026 年的读数为 7/8，触发预防换新。串联系统因此计划停机半年。2027 年上游和中段同批完成两项检测。费用为 2,000 + 2 × 120 + 100。下游没有计划检测，发生故障时仍会按默认策略换新。

### 建模前先统一四个口径

1. **时间**　`end` 是绝对终点。2025 年起运行 2 年应填 2027。`time_unit` 只标记单位。若统一采用年，7 天的工期可按项目约定换成 `7 / 365`。若改用天，所有寿命、初龄、期间长度、检测间隔与日期都要一起换算。
2. **部件顺序**　位置名唯一。`components[0]` 同时对应相关矩阵第 0 行及第 0 列、割集中的 0 和网络矩阵中标号为 0 的边。换顺序时同步调整索引。按名称指定的策略和冲击不依赖排序。
3. **成本**　全程采用同一币种和价格基准。若现场报表的事故总损失 11,000 已含 1,000 换新费，应填 `Cost(10_000, 1_000, ...)`。共同事故的整笔损失若重复赋给每个受损件，会被重复累计。
4. **起点**　初始完好件默认年龄 0。`failed=True` 会把该件在起点作为一次故障处置，可能产生 E02、损失费和立即换新。即便初始故障，初始化仍要求可抽得超过初龄的有效寿命。若只想表示此前停机的余额，当前接口没有单独的初始在途工单参数。

<a id="life"></a>
## 03　寿命、初龄和参数不确定性

### 一件已经运行了八年的设备

令 T 为一件新设备的总寿命，S(t) 为存活到 t 之后的概率。已知设备在年龄 a 仍然服役，未来还能工作超过 u 的条件概率为 **S(a + u) / S(a)**。独立部件的初始抽样按这个条件分布处理。确定性寿命必须严格大于初龄。

```python
from reliability_core import Component, Empirical, Policy, System, simulate

life = Empirical([3, 5, 8, 12, 12, 16])
a = Component("旧件", life, age=8, policy=Policy(corrective="none"))
r = simulate(System([a], end=1), seed=7)
item = r.components["旧件"]
assert item["limit"] in (12, 16)
assert item["remaining"] in (3, 7)
print(item["limit"], item["age"], item["remaining"])
```

样本里的 8 刚好到达失效点，因此排除。可选项为 12、12、16，抽到 12 的条件概率为 2/3。重复值代表样本权重。若所有样本都不超过初龄，模拟会报错。不要用最大观测寿命硬补尾部。

> **数据审查**　`Empirical` 适合完整、正值的总寿命样本。尚未失效的在役年数属于右删失观测，直接当成故障时间会低估寿命。可用[输入模块](input-api.zh-CN.md)中的 `fit` 处理独立右删失。若已有数据是当前时刻的剩余寿命分布，再给 `age` 传原服役年龄会重复调整。首次安装与以后换新可能还需要不同的模型。

### 如何传入分布与参数 θ

| 已知信息 | `life` 的写法 | 易混项 |
|---|---|---|
| 作手算验收 | `life=12` | 每代固定用 12 个有效时间单位 |
| Weibull 形状 k、尺度 λ | `weibull_min(c=k, scale=lam)` | 尺度 λ 是累计失效概率约 63.2% 对应的时间 |
| 指数失效率 λ | `expon(scale=1/rate)` | `scale` 是平均寿命 |
| 对数寿命均值 μ、标准差 σ | `lognorm(s=sigma, scale=exp(mu))` | μ、σ 位于自然对数空间 |
| Birnbaum–Saunders 形状 α、尺度 β | `fatiguelife(c=alpha, scale=beta)` | 默认零位置下，β 是中位数 |
| 无解析分布 | `Empirical(samples)` | 对满足初龄条件的样本有放回抽样 |

上表的分布来自 `scipy.stats`，`exp` 可从 `math` 导入。一般分布对象要实现 `sf(age)` 和 `isf(probability)`。也可自定义 `conditional(age, u)`，输入一个 [0, 1) 的分位数 u，返回严格超过初龄的**总寿命**。基座不会把负寿命擅自修正成一个很小的正值。

```python
from scipy.stats import weibull_min
from reliability_core import Component, Factory, System, simulate

def choose_model(rng):
    scale = rng.uniform(25, 35)
    return weibull_min(c=2.4, scale=scale)

lot = Factory(choose_model, key="lot-17")
parts = [Component("A", lot), Component("B", lot),
         Component("C", Factory(choose_model))]
r = simulate(System(parts, end=1), seed=31)
print({k: v["limit"] for k, v in r.components.items()})
```

A 与 B 在这一条路径里共用一次抽出的尺度参数，各自再抽寿命。C 每次安装都重新确定尺度。`key` 在一次运行内全局共享，换新也会沿用，不能用同一个键表达两个版本。若需要独立批次，请设置不同键。`Factory` 返回确定数值时，共享键就会直接共享该寿命值。

### 换新时才应用升级

```python
from reliability_core import Component, System, simulate

part = Component("泵", 4, upgrades=((5, 10),), replacement_duration=1)
r = simulate(System([part], end=7), seed=10)
assert [(e.code, e.time) for e in r.events if e.code == "E15"] == [("E15", 5)]
assert r.components["泵"]["remaining"] == 8
```

第 4 年损坏并开工，第 5 年完工安装，恰好符合新版本日期。第 7 年时新件已服役 2 年。初始件的估算安装日期为 `start - age`，在历史老化速率不为 1 时，需要检查这个近似对版本选择的影响。

<a id="dependence"></a>
## 04　相关寿命、共因事故和连锁故障

### 先弄清哪一类依赖需要建模

| 工程事实 | 输入 | 直接影响 |
|---|---|---|
| 一批零件共用未知材料参数 | `Factory(..., key=...)` | 共享一次参数抽样 |
| 两个位置寿命长短往往同步 | `dependence=GaussianCopula(...)` | 联合寿命分位数 |
| 一次洪水同时击中多个位置 | `shocks` | 在指定时刻强制受影响的在役件失效 |
| A 坏了立即导致 B 坏 | `cascades` | 同一时间向其他在役件传播 |
| A 坏了以后 B 负载翻倍，仍能继续运行 | `load_transfer` | 后续老化速度或风险模型 |
| 必须同时有两台泵可用 | `structure=k_of_n(2)` | 由部件状态判定系统是否正常 |

同一种物理原因既放进寿命拟合参数，又作为外部冲击加入，可能重复计算风险。建议先列明历史样本中已经包含哪些事故。

### 不同边缘分布能共用一张矩阵吗

可以。先确定每个部件的寿命分布，再决定分位数之间的相关性。以下 A 为 Weibull，B 为对数正态。0.6 表示目标 Spearman 秩相关系数。

```python

from scipy.stats import lognorm, weibull_min
from reliability_core import Component, GaussianCopula, System, simulate

parts = [
    Component("A", weibull_min(c=2.5, scale=30)),
    Component("B", lognorm(s=0.35, scale=25)),
]
joint = GaussianCopula([[1, 0.6], [0.6, 1]], kind="spearman")
r = simulate(System(parts, end=2, dependence=joint), seed=10)
print([v["limit"] for v in r.components.values()])
```

- 矩阵为 N × N，对称、对角线为 1，元素属于 [−1, 1]。转换后的潜在高斯相关矩阵须半正定。完全正相关可以产生奇异矩阵，程序允许半正定。
- `spearman` 和 `kendall` 分别按 2 sin(πρ/6) 和 sin(πτ/2) 转换为高斯相关。`latent` 直接指定潜在标准正态变量的相关矩阵。实际寿命的 Pearson 相关要针对边缘分布另行校准，不能直接填进 `latent`。
- 同代次共用一组分位数。A 第 2 代与 B 第 2 代相关，即使二者安装日期不同。A 第 2 代与仍在役的 B 第 1 代不继承这一组相关。若物理依赖来自持续性场地环境，需显式建立共同环境或自定义联合模型。
- 带初龄时先定义各自的条件边缘再耦合。这个假设通常不同于对原始联合分布施加“所有设备均已存活至当前年龄”的联合条件。离散寿命存在并列秩，实际秩相关也可能偏离设定值。
- 自定义 `dependence(seed, generation, n)` 必须给出长度 n 的 [0, 1) 分位数向量。同一组参数多次调用应返回同一向量，因为不同位置可能在不同日历时间安装同代零件。

### 从洪水追到全站失效

```python
from reliability_core import Component, Policy, Shock, System, parallel, simulate

parts = [Component(k, 30, Policy(corrective="none")) for k in "ABC"]
s = System(parts, end=6, structure=parallel,
           shocks=[Shock(2, ("A", "B"), "flood")],
           cascades={"B": ("C",)})
r = simulate(s, seed=9)
print(r.timeline())
assert (r.summary["failures"], r.summary["system_failures"]) == (3, 1)
assert r.summary["downtime"] == 4
for e in r.events:
    if e.code in {"E06", "E07", "E02", "E03"}:
        print(e.id, e.code, e.parents, [m.name for m in e.members])
```

第 2 年洪水先击中 A、B，再由 B 传到 C。三个部件都坏了，三路并联系统只进入一次故障状态。E06、E07 表示起因和传播，损坏件与故障费在 E02 统计。`parents` 指向上游事件批次，若同一批次包含多个部件，要结合 `cascades` 判断具体传播边。

`shocks` 也可传 `function(rng)`，初始化时抽取整张冲击时间表。冲击只会击中当时处于 `up` 的位置。`cascades` 定义即时、确定性的传播规则，同一轮里不会让已经损坏的设备再次损坏。

<a id="topology"></a>
## 05　同一批设备为何有不同的系统寿命

### 双泵对照实验

两台泵各需要 2 年更换。A 在第 2 年损坏，B 在第 3 年损坏。换新后寿命均足够长。两次工单的时间区间分别为 [2, 4) 和 [3, 5)。

```text
年份          0       1       2       3       4       5       6
A 停机                        [===============)
B 停机                                [===============)
串联停机                      [=======================)
并联停机                              [=======)
```

```python
from reliability_core import Component, Cost, Shock, System, parallel, series, simulate

parts = [Component(k, 50, replacement_duration=2, cost=Cost(1000, 100, 0))
         for k in ("A", "B")]
accidents = [Shock(2, ("A",)), Shock(3, ("B",))]
for structure, first, down in [(series, 2, 3), (parallel, 3, 1)]:
    system = System(parts, end=6, structure=structure, shocks=accidents)
    r = simulate(system, seed=7)
    s = r.summary
    assert s["first_failure_time"] == first and s["downtime"] == down
    assert s["system_failures"] == 1 and s["total_cost"] == 2200
    print(structure.__name__, s["uptime"], s["availability"])
```

| 判断口径 | 首次系统失效 | 恢复 | 系统停机 | 时间可用度 |
|---|---:|---:|---:|---:|
| 串联，任一泵损坏就停 | 2 | 5 | 3 年 | 50% |
| 并联，两泵全坏才停 | 3 | 4 | 1 年 | 83.33% |

部件停机时间合计 4 件年。串联系统算停机区间的并集，并联系统算交集。两种方案的直接费用相同，因为本例只对两次损坏和两次维护收费。若希望停产带来额外损失，需要另行评价，基座没有自动按停机时长计价。

### 如何选择结构函数

| 现场判据 | 输入 |
|---|---|
| 任一不可用即停 | `series`，默认 |
| 至少一件可用即可 | `parallel` |
| 五台中至少三台可用 | `k_of_n(3)`，N 由组件列表给出 |
| A 故障或 B、C 同时故障就停 | `cut_sets([0], [1, 2])`，部件顺序 A、B、C |
| 源点到汇点存在可用通路 | `network(matrix, source, sink)` |
| 剩余供给能力低于合同负荷 | 自定义 `structure` 与 `failed_when` |

### 用两种方式表达同一张网络

一条路径为 0 → 1 → 2，分别经过 A、B。另一条路径由 C 直接从 0 通往 2。网络矩阵大小由**节点数**决定，矩阵元素为**部件索引**。−1 表示无边，0 代表第一个部件。无向通道可在两个方向填同一个索引。

```python
from itertools import product
from reliability_core import network, cut_sets

flow = network([[-1,  0,  2],
                [-1, -1,  1],
                [-1, -1, -1]], source=0, sink=2)
cuts = cut_sets([0, 2], [1, 2])
for working in product([False, True], repeat=3):
    assert flow(working) == cuts(working)
assert flow((True, True, False)) == 1
assert flow((True, False, False)) == 0
```

这个例子穷举全部 8 种状态来验算割集。网络函数只判断有无通路，不求流量、水头或容量。矩阵的一个格子只能指定一条边。并行的多条独立边可通过中间节点展开，或改用自定义函数。

### 多状态设备与降级报警

```python
from reliability_core import Component, Policy, Shock, System, simulate

parts = [Component(k, 50, Policy(corrective="none")) for k in "ABC"]
def capacity(working):
    return sum(w for w, up in zip((0.5, 0.3, 0.2), working) if up)

s = System(parts, end=5, structure=capacity,
           failed_when=lambda score: score < 0.6, bands=(0.6, 0.9),
           shocks=[Shock(1, ("C",)), Shock(3, ("B",))])
r = simulate(s, seed=3)
assert [(e.code, e.time) for e in r.events if e.code in {"E03","E05"}] == [
    ("E05", 1), ("E03", 3)]
print(r.system_history)
```

C 损坏使剩余能力降到 80%，记录一次 E05。B 再损坏，能力降至 50%，触发 E03。同次评估以系统故障为先。`bands` 只分档和控制日志量。`failed_when` 决定失效判据。若要求能力恰好 60% 也失效，可将小于改为小于等于。

<a id="aging"></a>
## 06　环境、载荷与动态老化

### 速度模型

速度 v 表示每个日历时间单位消耗多少有效寿命。在两次更新之间，年龄增加量等于 v 乘以时间增量。0 表示暂停老化，1 表示按日历老化。下面的部件在头两年消耗 2 年寿命，余下 8 年以两倍速度消耗，因此第 6 年失效。

```python
from reliability_core import Component, System, simulate

s = System([Component("A", 10)], end=8, max_failures=0, environment_step=1,
           environment=lambda t, up: {"A": 1 if t < 2 else 2})
r = simulate(s, seed=11)
assert r.summary["first_failure_time"] == 6
assert r.summary["termination_reason"] == "failure_limit"
```

环境从起始时刻开始更新，之后每隔 `environment_step` 检查一次。若真实变化发生在第 2.2 年而步长为 1 年，回调到第 3 年才看到变化。建议比较步长减半前后的关键事件时刻，直到误差在研究容许范围内。**步长只约束环境回调。** 自然失效按当前模型计算的到期时刻处理。

### 载荷转移

```python
from reliability_core import Component, Policy, System, parallel, simulate

keep_failed = Policy(corrective="none")
s = System([Component("A", 1, keep_failed), Component("B", 5, keep_failed)],
           end=6, structure=parallel,
           load_transfer=lambda t, up: {"B": 1 if up[0] else 2})
r = simulate(s, seed=12)
assert r.summary["first_failure_time"] == 3
assert r.summary["downtime"] == 3
```

A 第 1 年损坏，B 剩 4 年有效寿命。承担额外负荷后，B 再运行 2 年就失效。若 A 会修复，回调中也要写明恢复正常的速度。只在 A 故障时返回 2、恢复时返回空字典，会保留上一次速度。

### 换分布时如何保留已积累的风险

对连续寿命模型，累积风险 H(a) = −ln S(a)。在有效年龄 a 处更换风险模型，记当前抽出的寿命上限为 L，更新后的上限为 L′。基座求解

**H新(L′) − H新(a) = H旧(L) − H旧(a)**

这保留了本次抽样中尚未用完的风险量。下例将指数分布的平均寿命从 50 改为 25，失效率翻倍，在切换点之后的剩余时间减半。

```python
from math import isclose
from scipy.stats import expon
from reliability_core import Component, System, simulate

a = Component("A", expon(scale=50))
limit = simulate(System([a], end=1), seed=5).components["A"]["limit"]
assert limit > 1
s = System([a], end=limit, environment_step=1, max_failures=0,
           environment=lambda t, up: {"A": expon(scale=25)} if t == 1 else {})
changed = simulate(s, seed=5)
assert isclose(changed.summary["first_failure_time"], 1 + (limit - 1) / 2)
```

旧分布需要 `logsf`，新分布还要有 `isf`。固定寿命、经验样本和离散分布不适合这个连续风险公式。回调只更新当前在役件，省略的位置沿用既有状态。换新时寿命分布从安装版本重新取得，若恶劣环境长期持续，应在后续更新中继续施加相应规则。环境和载荷回调同时修改同一位置时要留意覆盖顺序，见 [时间顺序](#clock)。

<a id="inspection"></a>
## 07　从真实损伤到检测决策

### 检测计划、读数和行动各由谁决定

- **何时去测**　`every` 设固定间隔，`at` 指定绝对时刻，`on_failure_of` 在指定位置发生部件故障时联检。未给计划时没有例行检测。
- **实际测到什么**　先算真实消耗比例 x = 有效年龄 / 当前寿命上限。默认观测为 x。若提供 `observe`，先生成仪器输出，再加上 `error` 返回的误差。
- **如何处置**　默认在读数大于或等于 `threshold` 时执行 `preventive`。提供 `decide` 会直接采用它的返回值，内置阈值不再另行触发。部件实际失效时直接使用 `corrective`。
- **下次什么时候来**　若提供 `next_time`，它从本次读数决定下一次绝对检测时刻，返回 `None` 表示不再追加。建议用 `every` 给出首次等待时间，避免再叠加固定日历。

### 误差如何改变成本和失效记录

两件设备同时在第 8 年受检，门槛为 0.8。用固定偏差检验决策边界，避免随机噪声掩盖逻辑。

```python
from reliability_core import Component, Cost, Policy, System, simulate

fee = Cost(failure=1000, maintenance=100, inspection=10)
high = Policy(at=(8,), threshold=0.8, error=lambda rng, x, t: 0.10)
low  = Policy(at=(8,), threshold=0.8, error=lambda rng, x, t: -0.10)
s = System([Component("A", 11, high, fee), Component("B", 9, low, fee)], end=10)
r = simulate(s, seed=24, level="DETAILED")
for obs in r.inspections:
    print(obs.component, round(obs.true_fraction, 3), round(obs.measured, 3), obs.action)
assert [o.action for o in r.inspections] == ["replace", "none"]
assert r.summary["first_failure_time"] == 9
assert r.summary["total_cost"] == 1220
```

| 位置 | 真实消耗 | 读数 | 决策与后果 |
|---|---:|---:|---|
| A | 0.727 | 0.827 | 提前换新，旧件还剩 3 年有效寿命 |
| B | 0.889 | 0.789 | 未触发，1 年后故障换新 |

合计两次检测、一笔故障损失、两笔维护费。此处的“提前”和“漏检”均相对于精确门槛判据。只有模拟器知道真实比例，真实设施上需要独立的检查证据来评估测量误差。

**随机误差**可写成 `error=lambda rng, x, t: rng.normal(0, 0.05)`。基座不自动把读数截在 0 到 1 之间。若仪器带饱和限制，可在 `observe` 内完成加噪和截断，并保持 `error=None`。当读数为毫米、振幅或压力时，阈值必须与读数同单位。

### 读数越大，下次检查越早

```python
from reliability_core import Component, Extension, Policy, System, simulate

def decide(reading):
    if reading.measured >= 0.9:
        return "replace"
    if reading.measured >= 0.7:
        return Extension(2)
    return "none"

def next_visit(reading, rng):
    gap = 1 if reading.measured >= 0.5 else 3
    return reading.time + gap

policy = Policy(every=2, decide=decide, next_time=next_visit)
r = simulate(System([Component("A", 10, policy)], end=7), seed=15, level="DETAILED")
assert [o.time for o in r.inspections] == [2, 5, 6, 7]
assert r.summary["extensions"] == 1
assert r.components["A"]["limit"] == 12
```

`Reading` 只含 `time`、`name`、`measured` 和该件上一次读数 `previous`。首次为 `None`，换新后清空。第 5 年读数达到 0.5，下一次检查设为第 6 年。若返回 1，表示“第 1 年检查”，会因时间倒退而报错。若使用自定义决策，检测记录里的 `threshold` 仍是策略配置值，解释动作要查看 `decide` 逻辑。

### 什么时候算一次检测

| 情况 | 本版处理 |
|---|---|
| `at=(0,)` 且从 0 开始 | 初始阶段可以在起点检测，单个元素的元组需要尾逗号 |
| 同时有定期和联检请求 | 同批同一位置只处理一次 |
| 检测需 0.5 年 | 第 2 年开始，第 2.5 年读数并收费，期间仍老化 |
| 读数完成前或同一时刻失效 | 取消这次未完成读数，故障优先，不收本次检测费 |
| 预约时已处在维修或检测中 | 跳过该次请求，不排队。固定周期保持原日历 |
| `continuous=True, threshold=0.8` | 直接安排理想阈值越界事件。仅在越界时记一次检测，不按传感器采样率计费 |

连续监测要求 0 < 阈值 < 1、零检测耗时和有效的预防动作。不能搭配噪声、自定义读数或决策、联检及自适应日历。长期传感器的固定运行费用需单独核算。

<a id="repair"></a>
## 08　维修、延寿与计划停机

### 换新和延寿如何改变下一次检测

| 行动 | 工单结束后的状态 | 下次检测的分母 |
|---|---|---|
| `"replace"` | 安装代次加 1，年龄归零，按安装日期抽新寿命 | 新件抽出的寿命 |
| `Extension(5)` | 保留代次与年龄，增加 5 个有效寿命单位 | 更新后的上限 |
| `Extension(0.5, relative=True)` | 增量等于安装时原始寿命的一半，每次都用同一基数 | 更新后的上限 |
| `Extension(function)` | 调用 `function(rng, original_limit)`，结果须为正值 | 更新后的上限 |
| `"none"` | 检测后保留现状，实际损坏后则保持故障状态 | 未修复前不再安排有效读数 |

预防延寿加在旧上限上，故障后延寿从故障时的有效年龄起算。一次事故可能令部件在自然寿命耗尽之前损坏，后者的计算会舍弃事故前尚未消耗的余量。

```python
from reliability_core import Component, Extension, Policy, System, simulate

p = Policy(at=(8, 12), threshold=0.8, preventive=Extension(0.5, relative=True))
r = simulate(System([Component("A", 10, p)], end=13), seed=4, level="DETAILED")
assert [o.true_fraction for o in r.inspections] == [0.8, 0.8]
assert [e.members[0].added for e in r.events if e.code == "E11"] == [5, 5]
assert r.components["A"]["limit"] == 20
assert r.components["A"]["instance"] == 1
```

第一次读数为 8/10，第二次为 12/15。每次都增加 5 年，最终上限是 20 年。这两次动作记在 `extensions`，`replacements` 仍为零。若预算按所有工单统计，记得把两者相加。

### 旁路能否让设备边修边运行

两台并联泵，A 第 2 年开始计划换新，工期 1 年，B 全程正常。

```python
from reliability_core import Component, Policy, System, parallel, simulate

for online, expected in [(True, 0), (False, 1)]:
    pump_a = Component("A", 10, Policy(at=(2,), threshold=0.2),
                       replacement_duration=1, online=online)
    r = simulate(System([pump_a, Component("B", 10)], end=4, structure=parallel), seed=1)
    assert r.summary["downtime"] == expected
    assert r.summary["system_failures"] == 0
    assert r.components["A"]["downtime"] == 1
    assert r.components["B"]["age"] == 4
```

`online` 作用在**被维修位置**。True 允许其余部件按拓扑维持服务。False 在该位置工单期间强制系统停机。两种情况下 A 都退出可用集合并暂停老化。B 仍按原速率老化，若希望停机期间 B 也暂停，需在载荷或环境模型中明确设定速度。

当拓扑判为丧失功能且至少有一件处于损坏状态时，基座记系统故障。纯计划停机扣减时间可用度，不计事故。混合工况中，损坏件与计划停机可能共同造成丧失功能，不能仅看某一张工单认定事故原因。

<a id="stages"></a>
## 09　预算中断与同历史分支

### 经费花完后停止维护

下例规定累计花费达到 65 时切换策略。A 第 2 年失效，触发 B 联检。失效费 50、联检费 5、换新费 10，刚好达到预算。第 4 年 A 再次损坏，无人维修。

```python
from reliability_core import Component, Cost, Policy, Stage, System, simulate

a = Component("A", 2, cost=Cost(50, 10, 0))
b = Component("B", 20, Policy(on_failure_of=("A",)), Cost(0, 0, 5))
off = Policy(corrective="none")
rules = [
    Stage("maintain", until=lambda s: s.total_cost >= 65),
    Stage("stop", {"A": off, "B": off}),
]
r = simulate(System([a, b], end=6, stages=rules), seed=5)
assert [e.time for e in r.events if e.code == "E14"] == [2]
assert r.summary["downtime"] == 2
assert r.summary["total_cost"] == 115
print(r.timeline(codes=["E08", "E13", "E14", "E03"]))
```

**为什么有 65 的预算却花了 115？** 条件在当批工作安排完成后才检查，已开始的工作保留。之后仍可能发生损坏并产生事故损失。预算触发策略切换并不能保证总成本不超限。若仅停用计划检查，`Policy()` 仍会自动故障换新。全面停维要显式指定 `corrective="none"`。

### 第 30 年从同一历史出发

一件设备总寿命 12 年，每隔 10 年检测，阈值 0.9。第 10、20、30 年分别观察到 10/12、8/12、6/12，均未达到阈值。第 12、24 年发生了故障换新。站在第 30 年末看，第 3 代已运行 6 年。下面三条路径都从这个状态出发。

```python
from reliability_core import Component, Policy, Stage, System, simulate

pipe = Component("A", 12, Policy(every=10, threshold=0.9))
original = simulate(System([pipe], end=45), seed=42, snapshots=[30])
checkpoint = original.snapshots[30]
assert checkpoint.resume().events == original.events
paths = {
    "原样继续": checkpoint.resume(),
    "停维": checkpoint.resume(stages=[Stage("off", {"A": Policy(corrective="none")})]),
    "加强检查": checkpoint.resume(stages=[
        Stage("watch", {"A": Policy(every=2, threshold=0.8)})
    ]),
}

def after_switch(result):
    first = next((e.time for e in result.events
                  if e.code == "E03" and e.time > checkpoint.time), None)
    end = result.summary["end_time"]
    duration = (end if first is None else first) - checkpoint.time
    return duration, first is None, result.summary["downtime"]

assert after_switch(paths["原样继续"]) == (6, False, 0)
assert after_switch(paths["停维"]) == (6, False, 9)
assert after_switch(paths["加强检查"]) == (15, True, 0)
```

| 路径 | 第 30 年后首个系统故障 | 观察到的无故障时长 | 切换后的停机 |
|---|---|---:|---:|
| 原样继续 | 第 36 年，即时换新 | 6 年 | 0 年 |
| 停止维护 | 第 36 年，不再维修 | 6 年 | 9 年 |
| 每两年检测，阈值改为 0.8 | 第 34 年提前换新，至第 45 年未见系统故障 | 至少 15 年，右删失 | 0 年 |

**这个例子的关键**是原样继续与停维的首次事故时间相同，事故后果却很不同。第三条路径在观察结束时仍可用，只能断言已观察到 15 年无新故障。不能将 15 年当作真实失效时间。

1. 快照保存到该时刻处理完成后的状态，含随机流、在途工作、待处理事件和既有记录。第 30 年当次检查仍按旧策略执行。分支不撤销已经开工的任务。
2. 分支保留原终点和整条历史。`summary["first_failure_time"]` 仍是第 12 年。切换后的首次失效应在 `STANDARD` 或 `CRITICAL` 日志里查切换时刻之后的 E03。若切换时已经停机，先定义是否排除这条路径或从恢复时刻重新计时。
3. 上例切换之前停机时间为零，因此全程 `downtime` 恰好等于切换后的停机。一般情况要扣除共同前缀，跨界停机区间须截断。分支复用同一过去并不保证不同决策后的每一次抽样都严格配对。
4. 快照仅在内存中供 `resume()` 使用。保留越多时间点、此前的详细记录越多，内存开销越大。提前终止后不会生成后续快照。

<a id="clock"></a>
## 10　同时发生多件事时先算哪一件

一次模拟处理至终点，包括终点当时应发生的事件，以及最后一次检测至终点之间的故障。时钟按 12 位小数舍入。不要设置小到舍入后无法推进的间隔。

| 同一时刻的顺序 | 处理内容 | 可能影响 |
|---|---|---|
| 1 | 完成此前已开始的工单，恢复可用状态 | 同时刻的外部冲击可以击中新装设备 |
| 2 | 收集自然失效、共同原因和即时传播，判定系统故障 | 即时换新也先记录事故。超过允许次数立即终止，当批不再开维修工单 |
| 3 | 处理有效读数和联检 | 同一位置已损坏则不再检测，不收该次检测费 |
| 4 | 开工并计维护费，零工期动作当场完成 | 实际完工次数与开工次数可能不同 |
| 5 | 若到环境更新时间，调整速度或风险模型 | 载荷转移在各次系统状态评估时触发，环境回调可能再调整 |
| 6 | 检查阶段转换和自定义停止条件 | 这批的支出已经计入，不能追溯取消 |
| 7 | 保存请求的快照，正常到期时汇总 | 同一时刻追加的事件处理完再拍快照 |

**截止时间的三个不同含义**

- `end=50` 表示模拟到时刻 50。`max_failures=0` 会在首次系统故障时提前终止。`max_failures=1` 允许第一次故障继续处理，第二次才终止。默认不限制。
- `Stage("s1", until=30)` 直接创建绝对时刻 30 的切换点。`until=lambda s: s.time >= 30` 只在相应物理批次后检查，若第 30 年没有事件，可能更晚才切换。自定义 `stop` 同样不连续轮询。
- `period=1` 只控制统计区间，不能用来驱动检测或触发阶段。序号从 1 开始，首期包含起始时刻，以后左开右闭。例如第 3 年整发生的失效记在第 3 期。跨期停机按重叠时长分摊。

<a id="levels"></a>
## 11　要保留多少记录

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
## 12　事件字典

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
## 13　看摘要，按编号展开，必要时复跑

```python
from reliability_core import Component, Policy, System, simulate

run = simulate(System([Component("A", 3, Policy(every=10))], end=11), seed=42)
# 默认最多显示 25 行。不改变后台记录。
print(run.timeline(codes=["E02", "E03", "E04"], start=2, end=7, limit=10))
print(run.components["A"])
print(run.periods[3])  # 第三个统计区间
failure = next(e for e in run.events if e.code == "E02")
print(run.details(failure.id))
```

下例有三件设备，A 换新、B 延寿、C 通过。将受检数量放大到一万件、23 件换新、5 件延寿，检测与决策仍只占 E08、E09、E11 三行，前提是同一批完成且没有附加事件。

```python
from reliability_core import Component, Extension, Policy, System, simulate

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


<a id="outputs"></a>
## 14　读懂结果、逐年核账和导出

### 从问题找到结果对象

| 想知道什么 | 先查哪里 | 如何取值 |
|---|---|---|
| 本次运行何时结束，是否提前停止 | `r.summary` | 全程统计字典 |
| A 位置换过几代，末状态如何 | `r.components["A"]` | 按唯一位置名查询 |
| 第三年支出多少，有几次故障 | `r.periods[3]` | 按从 1 开始的期号查询 |
| 一次洪水怎样引发系统停机 | `r.events` | 批次记录，沿 `parents` 查询 |
| 读数、真值与动作是否一致 | `r.inspections` | `DETAILED` 或 `DEBUG` 下逐件读取 |
| 哪些区间系统不能提供服务 | `r.system_history` | 从状态变化点重建区间 |
| 从哪一刻可以接着算 | `r.snapshots` | 用实际快照时刻作键 |
| 为什么某件被安排在这个日期 | `r.debug` | 仅 `DEBUG`，用于程序诊断 |

### 汇总字段字典

下表第一组字段在 `summary`、`periods[j]` 和 `components[name]` 中都有。数值为各自范围内的计数或合计值。

| 字段 | 定义 |
|---|---|
| `failures` | 发生的部件损坏件次，同一部件不同代次的事故分别计数 |
| `inspections` | 完成检测并取得读数的件次 |
| `preventive`、`corrective` | 预防性与故障后换新开工件次 |
| `replacements` | 以上两项之和，不含延寿 |
| `extensions` | 延寿工单开工件次，含预防和故障后延寿 |
| `failure_cost` | 按损坏件累计的事故费 |
| `maintenance_cost` | 换新和延寿开工时累计的维护费 |
| `inspection_cost` | 完成检测时累计的检测费 |
| `total_cost` | 三项费用之和 |
| `downtime` | 汇总与分期中为系统不可用时长。部件字典中为该位置不在役时长 |

下表的前两项同时出现在 `summary` 和 `periods[j]` 中，其余只出现在 `summary`。

| 字段 | 定义 |
|---|---|
| `system_failures` | 系统进入故障状态的次数，持续失效期间不会反复计数 |
| `visits` | 完成读数的批次数。同一时刻不同设备完成读数可合在一起，不能据此推算出车次数 |
| `start_time`、`end_time`、`time_unit` | 实际观察起止与单位标签。`end_time` 可能早于输入终点 |
| `termination_reason` | `horizon` 正常到期、`failure_limit` 超出允许次数、`stop_condition` 满足用户停止条件 |
| `first_failure_time`、`censored` | 首次系统故障的绝对时刻，未观察到时为 `None` 且 `censored=True`。这两个字段只描述首次系统故障 |
| `uptime`、`availability` | 实际观察长度减去停机时间，以及正常运行时间占实际观察长度的比例。观察长度为零时可用度为 `None` |
| `stage`、`performance`、`operating` | 末阶段名称、终点性能值、终点是否处于运行状态。强制停机时性能值可能仍大于零 |
| `seed` | 本次运行实际使用的随机种子。未指定时自动生成并记录 |

`components[name]` 还包含下列末状态字段。

| 字段 | 定义 |
|---|---|
| `instance`、`installed` | 当前安装代次与安装时间。工单尚未完成时仍为旧件 |
| `state` | `up` 在役、`failed` 损坏待处置、`preventive` 预防换新中、`corrective` 故障换新中、`extending` 延寿中 |
| `age`、`limit`、`remaining` | 有效年龄、当前有效寿命上限、剩余有效寿命。损坏未恢复时余量记 0。`speed` 改变时，余量与日历年数可能不同 |
| `last_inspection`、`last_measurement` | 当前实例最近一次完成检测的时刻与读数。尚未测过或刚换新时均为 `None` |

### 三种费用如何对账

对每个位置 i，先用该位置的价格乘对应次数，再跨位置相加。检查年度分摊是否与全程合计一致。以下部件在第 0.75 年损坏，换新耗时 1.5 年，工单跨越三个统计期。

```python
from math import isclose
from reliability_core import Component, Cost, System, simulate

a = Component("A", 0.75, cost=Cost(100, 20, 1), replacement_duration=1.5)
r = simulate(System([a], end=2.5), seed=2)
s = r.summary
assert [row["downtime"] for row in r.periods.values()] == [0.25, 1, 0.25]
assert [row["total_cost"] for row in r.periods.values()] == [120, 0, 0]
assert isclose(sum(v["total_cost"] for v in r.components.values()), s["total_cost"])
assert isclose(sum(v["total_cost"] for v in r.periods.values()), s["total_cost"])
assert isclose(sum(e.cost for e in r.events), s["total_cost"])  # 需完整收费事件
assert isclose(s["uptime"] + s["downtime"], s["end_time"] - s["start_time"])
assert s["replacements"] == s["preventive"] + s["corrective"]
```

工单按开工时刻一次计费，时间按实际占用分摊。若工期跨出观察终点，工单已计一笔，E12 可能尚未出现。`NONE` 和 `CRITICAL` 会省略收费事件，不能用这两个等级的日志逐行核账。

### 只调整单价，什么时候需要重跑

如果价格没有参与分支选择、维护决策或停止规则，就可以在保留逐件统计后重新计价。例如下方单价调整后，三次损坏、三次换新、一次检测共计 3 × 15,000 + 3 × 1,200 + 80 = 48,680。

```python
from reliability_core import Component, Cost, Policy, System, simulate

a = Component("A", 3, Policy(every=10), Cost(10000, 1000, 100))
r = simulate(System([a], end=11), seed=42, level="NONE")
prices = {"A": Cost(15000, 1200, 80)}
new_cost = sum(
    row["failures"] * prices[name].failure
    + (row["replacements"] + row["extensions"]) * prices[name].maintenance
    + row["inspections"] * prices[name].inspection
    for name, row in r.components.items()
)
assert new_cost == 48_680
```

若有 `until=lambda s: s.total_cost >= budget`，新价格可能改变停维时间。此时必须重跑。若要按每位置每年重算不同单价，全程部件表与年度汇总表也不能自动还原每个位置每年的交叉计数，尤其是合并的检测批次。事前请保留详细读数和动作明细。

### 导出供 Excel 使用的逐期表

以下例子只依赖 Python 标准库和基座。默认写入内存，取消最后一行的注释才会在当前目录创建文件。建议同时保留原始配置、位置顺序、随机种子、代码版本和依赖版本。

```python
import csv
from io import StringIO
from pathlib import Path
from reliability_core import Component, System, simulate

r = simulate(System([Component("A", 3)], end=11), seed=42)
rows = [dict(seed=r.summary["seed"], period=j, **row) for j, row in r.periods.items()]
buffer = StringIO(newline="")
writer = csv.DictWriter(buffer, fieldnames=list(rows[0]))
writer.writeheader()
writer.writerows(rows)
print(buffer.getvalue().splitlines()[:2])
# Path("periods.csv").write_bytes(buffer.getvalue().encode("utf-8-sig"))
```

<a id="risk"></a>
## 15　从一条路径到可靠性问题

### 先定义分子和分母

| 工程问题 | 每条路径提取的量 | 多条路径如何合并 |
|---|---|---|
| 50 年内发生过至少一次系统故障的概率 | `int(system_failures > 0)` | 同一任务期、达到判据或完整随访的独立路径取均值 |
| 平均每条路径故障几次 | `system_failures` | 同一完整观察期取均值 |
| 观察期有多大比例时间可运行 | `uptime` 与实际观察时长 | 等时长时可取可用度均值，不等长时先明确按时长加权还是按路径加权 |
| 年度是否需要超过 5 次换新 | 第 j 期 `replacements > 5` | 在完整观察到第 j 期的样本中按目标人群定义统计 |
| 维护 30 年后停止维护的剩余寿命 | 切换后首次 E03 与切换时间之差，另存删失标志 | 分析条件生存曲线，明确切换时正常运行的入组条件 |

**提前终止会改变问题。** `max_failures=0` 适合计算任务期首次失效指标。它在首个系统故障时立即停止，后续工单、检测和费用不再发生在该路径中。用这条路径估计全寿命维修预算会漏掉后续成本。若因其他条件提前结束且尚未出现故障，不能把它算成完整 50 年安全运行。

### 用解析解检查独立串联系统

以两件独立指数寿命部件为例，平均寿命分别为 3 年和 6 年。观察 2 年，无预防维修。串联系统的首次失效概率为 **1 − exp[−2 × (1/3 + 1/6)] ≈ 0.6321**。下例在基座外写一个短循环，用于理解抽样误差。这里只验证一个已知答案的简单模型。

```python
from math import exp, sqrt
from scipy.stats import expon
from reliability_core import Component, System, simulate

s = System([Component("A", expon(scale=3)), Component("B", expon(scale=6))],
           end=2, max_failures=0)
n = 1000
hits = sum(simulate(s, seed=i, level="NONE").summary["system_failures"] > 0
           for i in range(n))
p = 1 - exp(-2 * (1/3 + 1/6))
se = sqrt(p * (1 - p) / n)
print("模拟比例", hits/n, "理论值", p, "理论标准误", se)
assert abs(hits/n - p) < 5 * se
```

这里选 5 倍理论标准误做宽松的回归检查，不能把它当成工程验收阈值。重复同一个种子只会重复同一条路径。比较方案时应保留每一条路径的成组统计，成本、检测次数及事故次数往往相关。

### 零次事故能否支持万分之一的要求

对预先固定的策略和样本量 M，在 M 条独立、同分布且完整观测任务成败的路径上，若没有任何一条发生系统故障，单侧 95% 精确二项置信上限为 **1 − 0.05^(1/M)**。

```python
from math import expm1, log

def upper_zero(m):
    return -expm1(log(0.05) / m)

assert upper_zero(29_955) >= 1e-4
assert upper_zero(29_956) < 1e-4
print(upper_zero(10_000), upper_zero(29_956))
```

10,000 次零事故时上限仍约为 0.000300。至少 29,956 次且全部零事故才可使该上限小于 0.0001。若出现事故，应采用适用非零次数的二项区间。若先从很多策略中挑选最优者，应另取独立样本验证最终方案。反复查看结果并随时停止需要专门的序贯方法。

抽样置信区间只描述在所给模型下的随机模拟误差。寿命尾部、共因事件、测量误差或维修时长假设错误，都可能使真实风险偏离模型。以上例子不构成安全认证。

<a id="reference"></a>
## 16　输入与回调速查

### 调用入口

`simulate(system, *, seed=None, level="STANDARD", snapshots=())` 返回一个 `Result`。`level` 接受等级名、0–4 或 `Level` 枚举。`snapshots` 为观察区间内请求的绝对时间序列。种子建议使用非负整数。

### Component 与 Cost

| 字段 | 默认 | 约束或作用 |
|---|---|---|
| `name`、`life` | 必填 | 位置名非空且唯一，寿命见 [03](#life) |
| `policy`、`cost` | `Policy()`、`Cost()` | 每个位置独立配置 |
| `age`、`failed` | 0、False | 初龄非负。True 在起点触发故障处理 |
| `inspection_duration` | 0 | 非负，读数完成时计费 |
| `repair_duration` | 0 | 非负，用于延寿 |
| `replacement_duration` | 0 | 非负，用于预防和故障换新 |
| `online` | True | 接受 0 或 1，见 [08](#repair) |
| `speed` | 1 | 非负有效老化速度 |
| `upgrades` | 空元组 | 严格递增的 `(生效时刻, 寿命模型)` 对 |
| `Cost(failure, maintenance, inspection)` | 全 0 | 三个有限非负单价，顺序为故障、维护、检测 |

### Policy 与 Reading

| 字段 | 默认 | 约束或返回值 |
|---|---|---|
| `every`、`at`、`continuous` | None、空元组、False | 最多启用一项。间隔为正，日历严格递增 |
| `on_failure_of` | 空元组 | 触发联检的位置名列表，写成 `("A",)` |
| `threshold` | 1.0 | 读数等于门槛也触发。默认精确读数下，到达寿命终点会先故障 |
| `preventive`、`corrective` | 均为 `"replace"` | 动作见 [08](#repair) |
| `observe(fraction, age, time, rng)` | None | 返回读数，默认真实消耗比例 |
| `error(rng, fraction, time)` | None | 返回加性误差，默认 0 |
| `decide(reading)` | None | 返回换新、延寿或不行动，替代默认比较 |
| `next_time(reading, rng)` | None | 返回严格晚于当前的绝对时刻或 None |
| `Reading` 字段 | 由基座传入 | `time`、`name`、`measured`、`previous` |

### System 与 Stage

| 字段 | 默认 | 约束或作用 |
|---|---|---|
| `components`、`end` | 必填 | 非空位置序列，终点严格晚于起点 |
| `start`、`time_unit`、`period` | 0、year、1 | 统计期长度严格为正 |
| `structure(working)` | `series` | 接收与组件顺序一致的布尔元组，返回有限性能值 |
| `failed_when(score)`、`bands` | ≤ 0、空元组 | 等级边界严格递增，恰等于边界时计入较高档 |
| `max_failures` | 无穷 | 非负整数或正无穷，超过允许次数终止 |
| `shocks`、`cascades` | 空序列、空字典 | `Shock(time, targets, label)` 或冲击表生成器，传播字典按名引用 |
| `dependence(seed, generation, n)` | None | 默认独立，代次从 1 起 |
| `environment_step`、`environment(t, working)` | 均 None | 必须一起配置。正步长，返回按名称索引的新速度或连续分布 |
| `load_transfer(t, working)` | None | 系统状态评估时更新老化参数，返回格式同上 |
| `stages` | 单阶段 base | 按序配置，每个阶段名称唯一。除最后阶段外都必须给 `until` |
| `stop(status)` | None | 返回真时，在该次物理批次处理后提前终止 |
| `Stage(name, policies, until)` | 名称必填 | `policies` 为位置名到完整 `Policy` 的映射。未列位置继承，列出的位置整项替换。进入阶段后周期重新起算 |
| `Status` 字段 | 由基座传入 | `time`、`stage`、`failures`、`system_failures`、`replacements`、`repairs`、`inspections`、`visits`、`total_cost`、`performance`。其中 `repairs` 对应统计表的 `extensions` |

### 返回对象的便捷方法

| 方法 | 用途 |
|---|---|
| `r.timeline(codes=None, start=None, end=None, limit=25)` | 返回筛选后的预览文本。起止时刻都包括在内，`codes` 接受单个编号或编号列表 |
| `r.details(event_id)` | 返回该批次的部件状态变化，E08 返回已保存的观测值 |
| `r.actions_for(event_id)` | 返回其直接触发的 E09、E10、E11 批次 |
| `r.snapshots[t].resume()` | 从同一状态恢复，保留历史与随机流 |
| `r.snapshots[t].resume(stages=[...])` | 从快照时刻开始应用新的阶段序列 |

<a id="checks"></a>
## 17　结果异常时从哪里查起

| 现象 | 优先检查 | 处理 |
|---|---|---|
| 找不到 `reliability_core` | 当前内核与工作目录 | 下载完整分支，在含 `pyproject.toml` 的根目录安装并重启内核 |
| `No observations survived initial age` | 经验样本是否全都 ≤ 初龄 | 检查总寿命与剩余寿命的口径，补充可支持该年龄段的资料 |
| `Lifetime must exceed initial age` | 固定寿命或自定义分位数函数 | 确认输出总寿命严格大于已耗年龄 |
| `Invalid latent correlation matrix` | 矩阵转换后是否半正定 | 检查位置顺序和相关类型，回到原始数据复核。不要静默修改相关系数 |
| `... must advance time ...` | 是否把间隔当成绝对日期返回 | 返回当前时间加正间隔，检查与 12 位小数时钟的相容性 |
| 定期检测次数偏少 | 失效时间、工期、阶段切换与终点 | 检查读数完成时刻、未完工检测和日历重置。先缩小案例再开 `DEBUG` |
| 配置 `Policy()` 后还在维修 | `corrective` 的默认值 | 如需停维，指定 `Policy(corrective="none")` |
| 系统故障少于部件故障 | 拓扑、同时损坏、连续故障区间 | 沿 E06、E07、E02、E03 的父事件链核对 |
| 停机时间小于部件合计 | 并联系统或工单重叠 | 对照 [双泵时间轴](#topology)，按系统状态区间计算 |
| 首次失效时间早于快照时刻 | 分支保留公共前缀 | 过滤 `e.time > snapshot.time` 后查第一条 E03 |
| 看不到逐件读数 | 日志等级与事件编号 | 原始配置加同一 `seed` 复跑 `DETAILED`。标准级仅保留动作明细与末状态读数 |
| 提前终止后找不到未来快照 | 实际结束时刻与 `termination_reason` | 只访问实际保存的键，不为未观察年份补零 |

### 提交一份工程结果前

- 用一个确定性寿命和一张已知拓扑手算首次故障、维修完成与费用。确认每个部件的位置顺序、时间单位和价格单位。
- 分清计划停机、部件损坏、系统丧失功能和事故后果。把失效定义、允许事故次数、停维条件与删失处理写进报告。
- 分别改变工期、检测偏差、初龄、依赖和环境步长，检查决策是否只在某个脆弱假设下成立。用独立数据核对模型适用性。
- 保留输入、种子、软件版本以及必要的事件明细。自定义回调会在本机执行，只使用可信代码。

**当前边界**　`simulate` 每次用 CPU 运行一条路径。寿命拟合、右删失样本处理和批量执行见[输入与批量模拟手册](input-api.zh-CN.md)。本版不含任意边缘的 Pearson 校准、自动策略优化器和 GPU 后端。维护资源冲突、排队和库存也不会自动限制工单。手册中给出的费率和故障日期均为教学假设。

[回到第一例](#start) · [事件字典](#events) · [配套 Notebook](../Single_Run.ipynb)
