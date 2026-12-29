# relipath · 可靠性模拟 · 输入 API 手册

[English](https://github.com/Dongjin-Du/ReliPath/blob/main/docs/input-api.en.md) · [完整手册](https://github.com/Dongjin-Du/ReliPath/blob/main/docs/full.zh-CN.md) · [工程师快速入门](https://github.com/Dongjin-Du/ReliPath/blob/main/docs/quickstart.zh-CN.md)

**开发版 0.1.0.dev4　|　Python 3.10 及以上　|　Excel、浏览器与 Python 共用同一套输入规则**

把结构、寿命和维护假设交给 `prepare`，得到可以直接模拟的 `System`、一次试跑所需的选项和供人核对的报告。拟合、输入检查与模拟分别执行。只点“检查输入”不会抽取一次系统寿命。

[开始使用](#start) · [字段与优先级](#schema) · [寿命与散度](#lifetime) · [相关性与函数](#dependence) · [结构与事故](#structure) · [检测与维修](#maintenance) · [维护阶段](#stages) · [样本量](#plan) · [API 与输出](#api) · [排错](#errors) · [批量执行与统计](#batch)

<a id="start"></a>
## 01　从三段管线开始

这是一个完全合成的例子。P1、P2、P3 串联，任一处失效都会使管线失效。三处用同一组历史记录拟合寿命，间距 100，相关长度 150。P1、P2 每 3 年检测一次，P3 每 2 年一次。检测读数达到 0.8 就换新。换新工期为 0.1 年。

**Windows 免安装版**　完整解压后双击 relipath.exe，保留旁边的 runtime 文件夹。使用免安装版可跳过 Python 和 Jupyter 安装。

**本地浏览器。** 使用源码时，下载并解压整个源码包，使用本机 Jupyter 打开根目录的 `Input_Workbench.ipynb`。首次执行安装单元格，再执行“打开本地网页”。启动后可直接在网页填写，不需要 Excel。只有首次安装依赖通常需要联网。未安装 Jupyter 时，在解压后的项目目录中依次运行以下两条命令。

```text
python -m pip install .
python -m reliability_core.inputs
```

浏览器没有自动打开时，使用程序打印的 `http://127.0.0.1:端口/`。命令行用 Ctrl+C 停止服务。网页只监听本机，适用于在自己电脑上运行的 Python。远程 Notebook 的本机地址属于远程电脑。

1. 首次打开显示泵站。用“项目 → 管线示例”切换到本节算例。点“检查输入”，确认部件顺序、样本数、秩相关矩阵、各位置的检测间隔和费用。
2. 点“试跑一次”。检查系统故障、部件失效、换新、延寿、检测及费用。在回放页逐条核对事件。页面上的 M 表示计划样本量，本次只跑一条路径。要执行全部 M 次，点“批量模拟”并选择输出，见第 11 节。
3. 用“项目 → 新建”开始自己的项目，初始模型含一个服从威布尔分布的部件，任务期 50 年。逐项替换为你的工程数据。用“保存 JSON”留档，之后可以导入继续编辑。关闭前请主动保存。
4. 网页接受已填写的模板和项目 JSON。Excel 负责批量录入，JSON 保存网页修改。网页不会回写原始工作簿。

**Excel。** 在“项目”菜单下载模板，或直接使用源码中的 `reliability_core/inputs/assets/template.xlsx`。保留 8 张表名、字段名及表头。前两张表从第 5 行起填写 B 列，C 列是固定字段名。后六张从第 6 行起填写数据，第 5 行是必需的英文字段。浅黄区域预设了 100 行，下方可继续输入，新增行可能没有下拉提示。明细表全空行跳过。使用真实数据前清除示例数据，特别是寿命记录和局部设置。

- 只读取值。先将公式复制并粘贴为数值，再另存为未加密的 `.xlsx`。不用宏、外部数据源、日期格式或单元格合并。日历时间请转为统一数值，例如用 2026.5 表示某一约定年中时点。
- 位置 ID、样本组、节点名建议用文本，例如 `P001`，防止前导零丢失。文本会去除两端空白，名称区分大小写。长随机种子请存为文本，避免 Excel 自动舍入。
- 单个文件最多 8 MiB，解压后总量最多 32 MiB、256 个压缩条目。工作簿入口仅服务于本模板。请使用来源可靠的输入。

**Python。** 以下每个 Python 代码段都可以单独运行。这个例子把随包模板写入当前目录，再读回并与内置示例逐项对照。

```python
from pathlib import Path
from reliability_core.inputs import example, load_excel, prepare, template_bytes

path = Path("demo-input.xlsx")
path.write_bytes(template_bytes())
spec = load_excel(path)
assert spec == example()
p = prepare(spec)
assert p.report["order"] == ["P1", "P2", "P3"]
assert [c.policy.every for c in p.system.components] == [3, 3, 2]
assert p.report["fits"]["S1"]["censored"] == 1
print(p.plan)
print(p.run().timeline(limit=6))
```

<a id="schema"></a>
## 02　输入结构、单位与优先级

Python 和 JSON 的项目顶层是一个字典。`system`、`defaults` 是键值表，其余六个明细项是由行字典组成的列表。另可提供 `matrix` 二维数组。空值、`None` 或空字符串采用缺省行为，数值 0 有实际意义。未知字段会报错。

| Excel 表 | 项目键 | 一行或一项表示 |
|---|---|---|
| 系统设置 | `system` | 任务期、拓扑、依赖方式、种子、日志和 M |
| 部件默认 | `defaults` | 所有位置共享的参数 |
| 部件位置 | `components` | 一个物理位置，更换后编号不变 |
| 局部设置 | `overrides` | 一个组或一个位置的单个字段 |
| 寿命记录 | `samples` | 一件历史样品的一条寿命或右删失记录 |
| 相关关系 | `pairs` | 一对位置的寿命相关系数 |
| 结构事件 | `links` | 一条有向边、割集成员、共因事故目标或连锁关系 |
| 维护阶段 | `stages` | 一段维护策略与离开条件 |

### 系统设置

| 字段 | 默认或必需条件 | 解释 |
|---|---|---|
| `name` | 可空 | 项目标识，保存在配置里 |
| `n` | 可由位置行数推断 | 正整数。没有位置表时必填，自动命名为 P1 到 PN |
| `start`、`end` | 0、必填 | 起止绝对时刻，含两个端点，终点晚于起点 |
| `time_unit`、`period` | year、1 | 全部时间共用同一单位。汇总间隔为正数，从 start 起算 |
| `topology` | series | 支持 series、parallel、k_of_n、network、cuts |
| `k`、`source`、`sink` | 按结构填写 | 最少在役件数，或有向网络的源、汇节点名 |
| `max_failures` | 空表示不限 | 允许的系统故障次数。超过时提前结束，0 在第一次系统故障处停止 |
| `mode`、`kind` | independent、spearman | 寿命依赖构造方式和相关系数语义，见第 04 节 |
| `rho`、`length`、`kernel` | 按模式填写 | 等相关系数、空间长度、衰减函数 |
| `seed` | 留空生成 | 非负整数。检查完成时保存实际种子，再复跑同一条路径 |
| `level` | STANDARD | NONE、CRITICAL、STANDARD、DETAILED、DEBUG。依次增加关键事件、批次、单件读数和内部诊断 |
| `snapshots` | 空 | 任务期内互不重复的绝对时刻。逗号分隔或 Python 数组 |
| `runs` | 1 | 正整数，手填计划样本量 |
| `target`、`confidence` | 空、0.95 | 概率各在 (0,1)，填写 target 后按零事故方案重算 M |

### 从默认配置展开 N 个部件

`components` 每行填写唯一的 `id`，可选 `group`、`x`、`y`、`z` 和 `age`。位置顺序决定矩阵行列和自定义抽样向量顺序。一个位置只能属于一个组。ID 不能含逗号。空间模式下，启用的每个坐标轴都要为所有位置填全。

`overrides` 每行包含 `scope`（group 或 component）、`id`（组名或位置名）、`field`（部件默认页的字段名）和 `value`。**部件默认 → 组 → 单件**，右侧优先。同一层级同一对象同一字段重复赋值报错。位置表的 age 属于单件层，不能同时用单件覆盖重复指定。修改模型族时请同步核对继承的 p1、p2 和 sample。

```python
from reliability_core.inputs import prepare

spec = {
    "system": {"end": 15, "seed": 8},
    "defaults": {"family": "fixed", "p1": 12, "every": 4, "threshold": 0.8},
    "components": [{"id": "北", "group": "旧段", "age": 2},
                   {"id": "南", "group": "旧段", "age": 6}],
    "overrides": [
        {"scope": "group", "id": "旧段", "field": "every", "value": 2},
        {"scope": "component", "id": "南", "field": "every", "value": 1}
    ]
}
p = prepare(spec)
assert [c.policy.every for c in p.system.components] == [2, 1]
assert [c.age for c in p.system.components] == [2, 6]
```

<a id="lifetime"></a>
## 03　寿命模型、历史数据与散度

每个位置展开后需要 `family`。寿命参数描述**从全新到失效的总有效寿命**。`age` 是初始有效年龄，默认 0，不能为负。初装会在已经存活到 age 的条件下抽取总寿命。若数据已经是剩余寿命，请先调整建模口径，避免重复扣除初龄。`speed` 是有效年龄增长率，默认 1，0 表示暂停。`failed=1` 在起点记录并处理一次故障，默认 0。即便起点已坏，初装参数仍须有效。

| family | p1 | p2 | 解释 |
|---|---|---|---|
| fixed | 固定寿命 | — | 必须大于初龄 |
| weibull | 形状 k | 尺度 λ | 存活函数 exp(−(t/λ)^k) |
| exponential | 失效率 λ | — | 均值 1/λ，失效率单位为时间的倒数 |
| lognormal | ln(T) 的均值 μ | ln(T) 的标准差 σ | 使用自然对数，中位数 exp(μ) |
| gamma | 形状 a | 尺度 θ | 均值 aθ |
| fatigue | 形状 α | 尺度 β | Birnbaum–Saunders，SciPy fatiguelife |
| normal | 均值 μ | 标准差 σ | 依存活条件取正寿命，均值是截断前参数 |
| empirical | — | — | 指定 sample，完整记录等权重抽样，保留重复值 |
| kde | — | — | 指定 sample，完整记录在对数时间上作高斯核平滑，Scott 带宽，至少两个不同值 |
| fit | — | — | 指定 sample，按散度选择拟合分布并送入基座 |

均值可取任意有限值，形状、尺度、寿命、失效率和标准差须为正。`samples` 的三列是 `sample`、`time`、`failed`。这里的 failed 描述历史记录，1 为观察到失效，0 为观察截止仍存活。time 使用从安装开始的正时长，不能填公历年份。例如在第 31 年结束跟踪且仍正常的样品填写 `S1, 31, 0`。直接抽样与 KDE 都拒绝把这条记录当成 31 年寿命。

### 比较方法

`compare_lifetimes(times, failed=None, *, candidates=..., bins=8)` 接收等长一维数组。省略 failed 表示全部失效。默认候选依次为 weibull、lognormal、gamma、exponential、fatigue，允许传入其中的非空子集。至少需要三条实际失效和两个不同的失效时刻。bins 是不小于 2 的整数。

1. 采用固定位置参数为 0 的极大似然拟合。右删失记录贡献存活概率。指数分布的失效率等于实际失效数除以总观察时长。假设样品来自同一总体，右删失机制独立且无信息性。
2. 用 Kaplan–Meier 估计经验存活曲线。同一时刻失效与删失并存时，两者均计入该时刻风险集。将不同失效时刻排序，按个数尽量均分为至多 bins 组，每组最后一个时刻作为区间右端点。
3. 对经验曲线与每个候选曲线计算同一组区间的概率质量。有限区间左开右闭，最后单独保留超过末个失效时刻的尾部。没有把未观察到的后续寿命分配到任意确定时刻。
4. 令 P 为经验质量，Q 为模型质量，H = (P + Q)/2。**JS = [KL(P ‖ H) + KL(Q ‖ H)] / 2**，用以 2 为底的对数，单位 bit，范围 0 到 1。返回散度本身。SciPy 的 `jensenshannon` 返回其平方根，核对时需要平方。
5. 按 JS 升序排列，完全相同时保留候选顺序。`fit` 用首行参数。同一项目、同一组数据只拟合一次。经验重采样与 KDE 是可直接选择的生成模型，不参加同一份数据上的参数族排名。

```python
from reliability_core.inputs import compare_lifetimes

fit = compare_lifetimes([1, 1, 2, 4, 5], [1, 0, 1, 1, 0],
                        candidates=["exponential", "weibull"], bins=3)
print(fit["edges"], fit["observed"])
for row in fit["ranking"]:
    print(row["family"], row["parameters"], row["js"])
assert fit["failures"] == 3 and fit["censored"] == 2
assert abs(fit["observed"][-1] - 4/15) < 1e-12
```

返回的 `n`、`failures`、`censored` 为记录数，`edges` 为有限右端点，`observed` 和每个候选的 `mass` 都含最后一格尾部。`ranking` 中的 `parameters` 可以直接按参数表使用。`skipped` 记录未能完成拟合的候选及错误。全部失败时停止。拟合结果可在 `p.report["fits"][组名]` 查看。

> **工程判断。** 这是样本内分布初筛。分箱、组别划分、少量失效和删失比例均可能改变排序。失效少于 20 条时的提示仅用于提醒。无信息性删失假设若不成立，或存在左截断、区间删失、重复测量，请先做相应的生存分析。涉及低概率长尾外推时，应做独立验证和多模型敏感性分析，不能把最低散度直接当作安全保证。

<a id="dependence"></a>
## 04　相关关系表、空间模型与自定义函数

**统计相关描述寿命怎样一起变化。** 两件同时受到一次洪水冲击，或者一件失效后引发另一件故障，应分别在下一节填写 shock 和 cascade。若历史寿命记录含同一类事故，注意避免重复计入风险。

| system.mode | 填写内容 | 模型 |
|---|---|---|
| independent | 无 | 默认独立，不分配稠密矩阵 |
| constant | `rho` | 所有不同位置共用同一个系数 |
| pairs | `pairs` 表 | 每行 `left`、`right`、`rho`，只填一次，不写自身，未列位置对取 0 |
| matrix | 顶层 `matrix` | N × N 二维数组，按位置表顺序，用 Python、JSON 或网页输入。Excel 可改填 pairs |
| spatial | 坐标、`length`、`kernel` | 欧氏距离 d，相关长度 L 为正。默认 exponential 取 exp(−d/L)，gaussian 取 exp(−(d/L)²) |
| custom | Python 的 `dependence` | 用户直接提供联合抽样器，负责边际均匀性及可重复性 |

前四种含矩阵的构造方式（constant、pairs、matrix、spatial）使用高斯 Copula。`kind=spearman` 把目标秩相关 r 转为 2 sin(πr/6)，`kendall` 转为 sin(πr/2)，`latent` 直接输入潜在高斯相关。系数在 [−1,1] 内，矩阵对称、对角为 1，转换后的矩阵必须半正定。程序会拒绝不合法组合，不自动改写工程假设。固定寿命不会受相关系数影响。离散寿命、并列值与存活条件都可能使观测相关性不同于输入。

每一代安装共用一个联合向量。不同位置更换时间可以不同。位置更换后保留相同相关规则，各安装代次分别取样。它描述同代安装的潜在抽样关系，不能直接解释为任意时刻在役部件的横截面相关。稠密矩阵需要 O(N²) 存储和通常 O(N³) 的特征分解时间。

### 用自己的公式生成关系表

`pair_table(components, correlation)` 对每个无序位置对调用一次 `correlation(left_row, right_row)`，返回可查看、可保存的行列表。函数可读取两行中的组别、坐标，也可查询自己保管的材料批次表。相同位置对只求值一次，规则应对称。独立填写 `pairs` 时也用相同格式。

```python
from reliability_core.inputs import example, pair_table, prepare

spec = example()
spec["system"].update(mode="pairs", kind="spearman")
def rule(a, b):
    return 0.6 if a["group"] == b["group"] else 0.1

spec["pairs"] = pair_table(spec["components"], rule)
p = prepare(spec)
assert spec["pairs"][0] == {"left": "P1", "right": "P2", "rho": 0.6}
assert p.matrix[0, 1] == 0.6 and p.matrix[0, 2] == 0.1
print(p.matrix)
```

### 自定义空间衰减或联合抽样

`kernel(distance)` 接收非负距离，返回一个系数，替代内置的 length 和 kernel 计算。对角固定为 1。若函数还依赖位置属性，可使用上面的 pair_table。自定义联合抽样器 `dependence(seed, generation, n)` 接收整数种子、安装代次和位置数，按位置顺序返回形状为 (n,) 的 [0,1) 均匀边际样本。基座可能再次请求同一代，必须对相同实参返回相同向量。

```python
import math
import numpy as np
from reliability_core.inputs import prepare

spec = {
    "system": {"end": 20, "seed": 7, "mode": "spatial"},
    "defaults": {"family": "weibull", "p1": 2, "p2": 25},
    "components": [{"id": "左", "x": 0}, {"id": "右", "x": 100}]
}
spatial = prepare(spec, kernel=lambda d: math.exp(-d / 200))
assert math.isclose(spatial.matrix[0, 1], math.exp(-0.5))

def same_rank(seed, generation, n):
    u = np.random.default_rng([seed, generation, 531]).random()
    return np.full(n, u)

spec["system"]["mode"] = "custom"
joined = prepare(spec, dependence=same_rank)
r = joined.run()
assert r.components["左"]["limit"] == r.components["右"]["limit"]
```

Python 函数是可信的本地代码。Excel、网页和 JSON 仅传数据。`p.spec` 不序列化函数，用自定义函数时应将函数源码、版本与参数一同归档。对于自定义空间函数，也可将 `p.matrix.tolist()` 另存为顶层 matrix，并把 mode 切到 matrix，继续使用相同 kind。

<a id="structure"></a>
## 05　结构、共因冲击和连锁失效

`topology=series` 需要全部正常，`parallel` 需要至少一件正常，`k_of_n` 需要至少 k 件正常，1 ≤ k ≤ N。`network` 检查有向可达性，`cuts` 检查给定割集是否有一组全部失效。以下四种行都使用 `links` 的四列。

| kind | source | target | id |
|---|---|---|---|
| edge | 起点节点名 | 终点节点名 | 承担该边的部件编号 |
| cut | 割集名称 | 留空 | 此割集的一个成员 |
| shock | 绝对事件时刻 | 事故名称 | 事故影响的位置 |
| cascade | 起因位置编号 | 留空 | 随之失效的位置 |

网络的同向边只允许一条，需要平行边时可引入中间节点。源点与汇点必须不同，所有部件正常时必须连通。有相同割集名的行合成一个割集。shock 同时刻同名的行合成一次事故。同一位置在同一批次只发生一次失效。cascade 可传递到更多位置。确定性事故日历在所有路径中相同，若事故是否发生本身随机，应使用基座的 `System.shocks(rng)` 回调。

```python
from reliability_core.inputs import prepare

spec = {
    "system": {"n": 3, "topology": "parallel", "end": 50, "max_failures": 0},
    "defaults": {"family": "fixed", "p1": 80},
    "links": [
        {"kind": "shock", "source": 12, "target": "洪水", "id": "P1"},
        {"kind": "shock", "source": 12, "target": "洪水", "id": "P2"},
        {"kind": "cascade", "source": "P2", "id": "P3"}
    ]
}
s = prepare(spec).run().summary
assert (s["failures"], s["system_failures"], s["end_time"]) == (3, 1, 12)
```

<a id="maintenance"></a>
## 06　检测、维修与费用

时间单位必须统一。若任务期用年、维修工期以天统计，应事先约定并换算。费用均为每件次的非负常数，采用同一币种，不折现。

| defaults 字段 | 默认 | 行为 |
|---|---|---|
| `every` | 0 | 正数表示固定间隔。0 关闭定期检测。每阶段从入口重新计时 |
| `at` | 空 | 严格递增的绝对时刻列表，可用逗号分隔 |
| `continuous` | 0 | 1 表示无误差、零检测耗时的理想越界监测，阈值严格在 (0,1)，预防动作须有效 |
| `on_failure_of` | 空 | 逗号分隔的其他位置编号。触发件失效时联检本件 |
| `threshold` | 1 | 观测到的已消耗寿命比例达到阈值时执行预防动作 |
| `noise` | 0 | 非负标准差。每次读数加入独立零均值正态误差。0 为精确观测 |
| `inspection_duration` | 0 | 检测耗时，完成读数时计费 |
| `preventive`、`corrective` | replace | 分别对应阈值越界和故障后的动作 |
| `extension` | 动作为延寿时必填 | 正时长或正比例 |
| `repair_duration`、`replacement_duration` | 0 | 分别为延寿、换新的工期 |
| `online` | 1 | 0 时施工强制全系统停机。1 时其余位置能否维持运行仍由拓扑决定 |
| `failure_cost` | 0 | 每个损坏件的一次额外事故损失 |
| `maintenance_cost` | 0 | 每次换新或延寿开工计费一次 |
| `inspection_cost` | 0 | 每件次完成检测计费一次 |

定期、日历、连续三种时钟最多选一种。联检可以配合定期或日历，连续监测不能附加联检。`replace` 换新并重抽寿命。`extend` 增加固定有效寿命，`relative` 增加初装寿命乘以 extension 的量，`none` 表示不处理。失效后不处理的部件保持失效。预防延寿加在当前寿命上限上，故障后延寿从故障时的有效年龄起算。

<a id="stages"></a>
## 07　预算和阶段切换

没有 `stages` 时全程使用起始策略。每行的 `name` 必填且唯一。非末阶段须同时填 `until`、`value`，末阶段两列留空。time 表示递增的绝对时刻，其余条件在一个物理事件批次处理完毕后按**任务开始以来的累计量**判断，大于等于即切换。费用可能因整批作业超过阈值，已经开工的工单继续执行。

| until | value 的意义 |
|---|---|
| time | 起点之后且不晚于终点的时刻 |
| cost | 三类总费用达到的正数 |
| failures、system_failures | 累计部件失效次数、累计系统故障次数 |
| inspections、replacements | 累计完检件次、累计换新次数，后者不含延寿 |

每阶段可统一修改 `every`、`threshold`、`preventive`、`corrective`。未填写的策略字段沿用上一阶段。显式写 every 会取代原有日历和连续时钟，0 关闭这些时钟。联检独立存在。若要在某阶段关闭已有联检或只调整某些位置，请通过基座的 `Stage.policies` 传入完整策略。

```python
from reliability_core.inputs import prepare

spec = {
    "system": {"n": 1, "end": 50, "seed": 2},
    "defaults": {"family": "fixed", "p1": 10, "every": 4, "threshold": 0.8,
                 "inspection_cost": 50, "maintenance_cost": 900},
    "stages": [
        {"name": "有预算", "until": "cost", "value": 1000},
        {"name": "停维", "every": 0, "preventive": "none", "corrective": "none"}
    ]
}
s = prepare(spec).run().summary
assert s["inspections"] == 2 and s["replacements"] == 1
assert s["total_cost"] == 1000 and s["first_failure_time"] == 18
```

第 4、8 年各检一次。第 8 年完成换新后花满 1,000，切换到停维。新件在第 18 年失效，因此从停维到首次失效的时长为 10 年。若任务终点仍未失效，剩余时长是右删失观测，应保留删失标志。

<a id="plan"></a>
## 08　规划 M 与解释罕见事件

`zero_event_runs(target, confidence=0.95)` 按独立同分布的二项试验计算零事故时所需的最小整数 M。一次试验是**一个完整任务期内是否至少发生一次指定事件**。例如 50 年内是否发生系统故障，每条路径只贡献一个是或否。单侧置信上限为 1 − (1 − confidence)^(1/M)，要求其严格小于 target。

```python
from reliability_core.inputs import zero_event_runs

assert zero_event_runs(0.0001, 0.95) == 29956
assert zero_event_runs(0.5, 0.75) == 3
```

95% 单侧置信水平下，至少 29,956 条独立路径全部零事故才满足该上限要求。计划样本量不能证明系统满足要求。发生任何事故后要改用适合非零事件的二项区间。相同种子重跑同一路径不能增加独立样本数。先选出最优策略再验证时，请使用独立验证样本。模型假设、参数估计误差和输入数据偏差均不计入上述区间。

<a id="api"></a>
## 09　Python API、输出与扩展

统一从 `reliability_core.inputs` 导入。以下是对外支持的接口。

| 调用 | 返回与用途 |
|---|---|
| `example()` | 每次新建一份三段管线合成示例字典 |
| `template_bytes()` | 随安装包提供的 .xlsx 字节 |
| `load_excel(source)` | 接收文件名、Path 或原始 bytes，返回项目字典。结构解析后还要调用 prepare |
| `compare_lifetimes(times, failed=None, *, candidates=..., bins=8)` | 第 03 节的拟合排名和分箱报告 |
| `pair_table(components, correlation)` | 按第 04 节生成的成对关系表 |
| `zero_event_runs(target, confidence=0.95)` | 零事故方案的最小路径数 |
| `prepare(spec, *, kernel=None, dependence=None, max_components=None)` | 返回 Prepared，未指定 max_components 时 Python 端没有网页的位置数限制 |
| `launch(*, port=0, open_browser=True, on_exit=None)` | 在后台线程启动本机编辑器，0 自动选端口。返回对象的 url 为网页地址，close() 关闭服务 |

### Prepared 的内容

| 属性或方法 | 说明 |
|---|---|
| `p.system` | 已按顺序装配的 System。components 含寿命、策略、价格、年龄及工期，system 还包含结构判据、依赖、共因事故、连锁关系和阶段 |
| `p.plan` | RunPlan 的 runs、seed、level、snapshots、target 和 confidence。未启用零事故方案时后二者为 None |
| `p.matrix` | 转换至潜在高斯前的完整只读相关矩阵，独立与 custom 模式为 None |
| `p.spec` | 经过类型转换、写入种子和自动位置的可保存配置。原始输入不被修改。保留原始样本，分享前请审查 |
| `p.report` | order、resolved、fits、warnings、plan、mode、kind、matrix_preview、versions、python_hooks。resolved 为部件分层合并后的字段，未填的基座默认值请查 system。预览矩阵至多 10 × 10 |
| `p.run(*, seed=None)` | 调用单次基座并返回 Result。默认使用计划种子，传入新非负整数可重跑另一条路径。不会自动执行 M 次 |

`Result` 含 summary、components、periods、events、inspections、system_history、snapshots、debug。前者的 failures 是损坏件次，system_failures 是系统进入故障的次数。replacements 为预防和故障后换新之和，extensions 单列。inspections 是完检件次，visits 为检测批次。`timeline(limit=10)` 可预览记录，`details(event_id)` 可查批次成员。基座使用手册 `docs/manual.zh-CN.md` 另附全部事件字典与时间顺序。

### 配置归档与高级回调

```python
import json
from dataclasses import replace
from pathlib import Path
from reliability_core.inputs import prepare

spec = {"system": {"n": 1, "end": 6, "seed": 44},
        "defaults": {"family": "fixed", "p1": 8, "every": 2, "threshold": 0.75}}
p = prepare(spec)
file = Path("project.json")
file.write_text(json.dumps(p.spec, ensure_ascii=False), encoding="utf-8")
again = prepare(json.loads(file.read_text(encoding="utf-8")))
assert again.run().events == p.run().events

def measurement(true_fraction, age, time, rng):
    return true_fraction * 0.9

c = p.system.components[0]
policy = replace(c.policy, observe=measurement)
component = replace(c, policy=policy, upgrades=((4, 12.0),))
custom = replace(p, system=replace(p.system, components=(component,)))
assert p.run().summary["replacements"] == 1
assert custom.run().summary["replacements"] == 0
```

同样的方法可传入自定义损伤函数、`Factory` 随机参数、`System.structure`、`environment`、`load_transfer` 或 `stop`。高级回调签名与限制见基座手册第 16 节。阶段内的显式策略会覆盖部件初始策略。直接替换对象后的配置、报告与 JSON 不会自动反向更新，请把扩展脚本与输入版本一并保留。

### 本机网页接口

[完整接口表](full.zh-CN.md)列出可视化接口。在同一本机服务地址下，GET `/schema` 返回字段和示例，`/template.xlsx` 下载模板，`/guide` 打开中英双语手册。POST `/import` 发送 application/octet-stream 的 Excel 原始字节并返回项目字典。POST `/prepare` 和 `/run` 使用 application/json 项目字典，分别返回 report 或 report、summary 和 timeline。字段校验失败时返回 HTTP 400 和 error。仅供本地编辑器使用，服务不提供账户、远程部署或共享存储。

网页最多 512 个位置、1,024 条结构事件、50 个阶段、20,000 条明细，种子和 M 小于 2⁵³。网页试跑最多 10,000 个汇总区间和 8 个快照，处理期间按事件批次检查 15 秒及 50,000 件次操作上限。超过时请缩短预览时段或在 Python 中运行。这些限制用于避免浏览器误触过大的计算。

<a id="errors"></a>
## 10　常见排查

| 遇到的问题 | 检查顺序 |
|---|---|
| system.n 与行数不符 | 删除多余示例行，或留空 n 让程序按有编号的位置行数推断 |
| `overrides[0]` 等错误 | 行号从 0 开始，表示首条非空数据。在未插入空行的模板中对应第 6 行 |
| 未找到样本组 | 对照 defaults.sample、局部覆盖和 samples.sample。样本组 01 与 1 要保持相同文本写法 |
| 已有删失记录，empirical 或 kde 被拒绝 | 使用 fit 建模。若删失与风险相关，请先完成专门分析 |
| 相关矩阵无效 | 检查位置顺序、重复对、缺省的零相关和 kind。每个系数单独合法仍可能无法同时成立 |
| 计划停维后仍有收费 | 检查 corrective、联检、已开工工单、已安排读数以及事故损失。every=0 只针对检测时钟 |
| 更改输入后结果不同 | 保存实际种子、模型参数、Python 及 NumPy/SciPy 版本和回调。特征分解与优化器在不同平台可能产生差异 |
| 只看见少量历史行 | 批次合并不减少件次。检查日志等级、提前终止原因与结果筛选。仅旧版兼容接口 /run 预览前 15 个批次，回放页可翻页 |

<a id="batch"></a>
## 11　执行 M 次、查看分布与导出原始记录

**网页操作。** 点“批量模拟”，填写路径数 M、主种子和进程数。若系统设置有目标概率，M 由第 08 节的规划公式决定，可先点“检查输入”查看计划。选择系统汇总项，还可以展开分部件、分时段，勾选指标并填写编号列表。点击“开始模拟”后可以到其他章节继续查看项目。

提交时的输入固定下来，之后的编辑不会改变正在运行的批次。完成后，网页显示实际的路径数、耗时、进程数、经验分布、同名指标统计和原始记录预览。切换下拉框或点击统计表的指标名，可以更换分布图。若关心每一年内的费用，选“分时段 → 总费用”，汇总间隔设为 1 年，时段编号留空。

服务在本机内存中保存一批结果，刷新页面可以重新查看这批结果。网页上的项目草稿不会随结果自动恢复。请在刷新前保存项目 JSON，并在清除批次、重启服务或关闭 Notebook 内核前下载 CSV。取消后只保留状态，未完成批次不参与推断。完成计算后，启动服务的 Notebook 可直接通过 `editor.batch` 访问同一份 Batch，无需重新执行。尚未完成或已清除时该属性为 None。

### 选列和记录格式

```python
from reliability_core import Outputs, execute, summarize
from reliability_core.inputs import example, prepare

p = prepare(example())
fields = Outputs(
    summary=("failures", "system_failures", "replacements", "inspections", "total_cost"),
    components=("failures", "remaining"), component_ids=("P1", "P3"),
    periods=("inspections", "total_cost"), period_ids=(1, 5, 10)
)
batch = execute(p, outputs=fields, runs=100, workers="auto")
assert len(batch.records) == 100
row = batch.records[16]
assert row["run_id"] == 17
single = batch.replay(17)
assert single.summary["total_cost"] == row["total_cost"]
assert single.components["P3"]["remaining"] == row["component[P3].remaining"]
assert single.periods[5]["inspections"] == row["period[5].inspections"]
report = summarize(batch)
print(report["metrics"]["total_cost"])
print(report["risk"])
batch.to_csv("paths.csv")
```

每条路径在 `batch.records` 中保存为一份独立的字典，按 1 到 M 的顺序排列。字典的同名键构成跨路径的一列。不要单独打乱或排序其中一列，否则会破坏费用、检测次数和故障次数之间的配对关系。

| 选项 | 如何填写 |
|---|---|
| `summary` | 系统指标名列表。默认包括 system_failures、failures、replacements、extensions、inspections、total_cost、downtime、availability、first_failure_time |
| `components` | 逐位置记录的字段列表，默认空。可选各类件次、费用、downtime、instance、installed、state、age、limit、remaining、last_inspection、last_measurement |
| `component_ids` | 已配置的位置名，例如 P1、P3。省略表示所有位置 |
| `periods` | 逐时段记录的字段列表，默认空。可选各类件次、费用、downtime、system_failures、visits |
| `period_ids` | 从 1 起算的整数区间编号，省略表示所有时段。第 1 段含起点，以后为左开右闭区间 |

所有可选的字段名见 `reliability_core.outputs` 的 `SUMMARY`、`COMPONENT`、`PERIOD`。若只需要系统层面的少数值，可简写为 `p.run_many(outputs=["failures", "total_cost"])`。只记录部件或时段时设置 `summary=()`。没有选中的字段不会占用每条原始记录的空间。

**五个保留字段** 为 run_id、seed、end_time、termination_reason、censored。censored 为真表示截至本次停止时尚未观察到首次系统故障。组件字段和时段字段带前缀，例如 `component[P1].failures`、`period[5].total_cost`。达到预计终点前已停止的路径，未到达时段记为 None，CSV 中留空。已到达但无事件的时段计为 0。停止所在时段可能只覆盖部分时间。设置 max_failures=0 后，故障即停的累计费用不代表完整任务期的费用。

CSV 以 UTF-8 BOM 编码，列头为上述字段名，第一行之后每行一个样本，含中文、逗号或引号的内容由标准 CSV 规则处理。以公式前缀开头的文本在导出时加单引号保护，内存中的原文不变。CSV 按块写出，执行期间不自动写入磁盘。重跑还应保留原始配置、依赖版本和自定义代码。

### 执行器参数

`p.run_many(**options)` 与 `execute(p, **options)` 等效，返回 Batch。参数 p 来自 `prepare(spec)`。每批只预处理一次，拟合出的模型固定供所有路径使用。如果希望传播参数估计的不确定性，请在基座层配置 Factory 或抽样方案。

| 关键字 | 默认值 | 含义 |
|---|---|---|
| `runs` | None | 使用计划的 M。显式传入正整数会覆盖本次样本量，统计按实际路径数计算 |
| `outputs` | None | 使用默认九个指标。也可传 Outputs 或系统指标列表 |
| `workers` | auto | 自动选择 CPU 进程数。1 为单进程，正整数可手动指定上限 |
| `chunk_size` | None | 每个并行任务处理的路径数，默认按耗时和任务量调整，手填时必须是正整数 |
| `progress` | None | 父进程按 `progress(completed, total)` 回报，首个值是 0。并行时按块递增 |
| `cancelled` | None | 无参函数返回真时请求停止，抛出 concurrent.futures.CancelledError |
| `optimized` | True | 普通批量只计算需要的输出，不生成详细事件日志和快照。False 使用完整单次模拟再取列 |
| `extra` | None | 自定义列名到回调的字典，回调接收完整 Result，返回单个数值、布尔、文本或 None。会启用完整单次模拟 |

```python
from reliability_core.inputs import prepare

p = prepare({"system": {"n": 1, "end": 11, "seed": 42, "runs": 4},
             "defaults": {"family": "fixed", "p1": 3, "failure_cost": 10}})
batch = p.run_many(outputs=["total_cost"], workers=1,
                   extra={"over_budget": lambda r: r.summary["total_cost"] > 25})
assert all(row["total_cost"] == 30 and row["over_budget"] for row in batch.records)
print(batch.statistics()["metrics"]["over_budget"])
```

`batch.metrics` 保存统计列名，`batch.project` 保留本次项目，`batch.workers` 为采用的进程数。`batch.elapsed` 记录执行耗时，含进程启动和汇集，不含前置拟合、后处理或写 CSV。`batch.replay(run_id)` 按保存的种子和原项目的日志等级与快照设置重建一条完整路径，适合追溯费用最高的一次事故。第一条路径使用主种子，后续种子从独立的 NumPy 随机流依次派生并查重。改变进程数、分块、选列或增大 M 不改变已有编号的种子。用户回调必须使用传入的随机源，避免依赖可变全局状态和执行先后顺序。

### 如何读后处理报告

`batch.statistics(confidence=0.95)` 或 `summarize(batch, confidence=0.95)` 读取内存中的原始记录。省略 confidence 时沿用计划中的置信水平，无计划值时用 0.95。结果包含 n、metrics、risk 和 termination。termination 是各终止原因的频数及占比。

| 返回值 | 解释 |
|---|---|
| `metrics[列名].n`、`missing` | 有效条数与缺失条数。全缺失标为 empty，不补成零 |
| `mean`、`std`、`se` | 有效值的均值、分母为 n−1 的样本标准差、均值标准误 std/√n。只有一条有效记录时后两者留空 |
| `min`、`p05`、`median`、`p95`、`max` | 极值与线性插值的经验分位数。P05 到 P95 描述路径差异，不能当作均值的置信区间 |
| `frequencies`、`histogram` | 分类和小范围整数列给出频数与占比，连续列给出分箱边界和计数。图中区间左闭右开，最末一格含右端点 |
| `risk.hits`、`probability` | 至少发生一次系统故障的路径数及其占比，一条路径多次故障仍只贡献一次 |
| `risk.early`、`unknown` | 提前停止的路径数，其中未观察到任何系统故障的条数。后者非零时整批任务期概率和上限留空 |
| `risk.upper`、`below_target` | 单侧 Clopper–Pearson 精确二项上限。设置目标后标出上限是否严格小于该值 |

若 k 条路径观察到系统故障，0 < k < M 时单侧上限取 Beta(k+1, M−k) 分布在置信水平处的分位数。k=0 时采用第 08 节公式，k=M 时上限为 1。假设任务期结局完整可判、策略固定、各路径独立同分布。首次故障时刻的均值与分位数只针对观测到故障的路径，不能用它们替代包含右删失样本的总体寿命估计。提前停算会改变成本、件次和时段统计的解释。

### 本地性能与资源

自动模式最多探测 8 条真实路径，计时样本也进入最终记录。短任务避免启动额外进程。长任务最多使用本机可用的 8 个 CPU 进程，子进程内限制常见数值库的线程数，减少嵌套并行开销。自定义回调需要能被子进程序列化，使用本地资源句柄时优先选单进程。为核对加速路径，安装后在源码根目录运行 `python -m benchmarks.monte_carlo --runs 1000`，脚本逐条比较完整单次计算、优化单进程与自动模式的原始结果。

内存占用随路径数和选中列数增长。网页单批上限为 200,000 条路径、2,000 列、4,000,000 个单元格，三个条件同时适用。每条路径还受 10,000 个汇总区间及按事件批次检查的 50,000 件次操作上限约束。大系统建议先勾选必要的指标和少数关键位置。Python 端可自行分配资源。

本机接口 `POST /batch` 接收 project、outputs 和 workers，`GET /batch` 返回进度或统计摘要。`GET /batch/{id}/raw.csv` 下载完整原始表。`POST /batch/cancel`、`POST /batch/clear` 接收含 id 的 JSON 字典。启动新批次前请先导出并清除旧批次。该接口仅面向本机使用。
