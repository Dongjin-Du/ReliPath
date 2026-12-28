"""Serializable input contract used by the browser and the workbook."""

from __future__ import annotations

FAMILIES = [
    "fixed",
    "weibull",
    "lognormal",
    "exponential",
    "gamma",
    "fatigue",
    "normal",
    "empirical",
    "fit",
    "kde",
]
ACTIONS = ["replace", "extend", "relative", "none"]

# label, type (or choices), hint
SYSTEM = {
    "name": ("项目名称", "text", "用于区分配置"),
    "n": ("部件数 N", "int", "与位置表行数一致。无位置表时生成 P1 到 PN"),
    "start": ("起始时刻", "float", "默认为 0"),
    "end": ("结束时刻", "float", "绝对时刻，须晚于起点"),
    "time_unit": ("时间单位", "text", "全模型统一，不自动换算"),
    "period": ("汇总间隔", "float", "正数，默认 1"),
    "topology": (
        "系统结构",
        ["series", "parallel", "k_of_n", "network", "cuts"],
        "串联、并联、至少 K 件、网络或割集",
    ),
    "k": ("最少在役件数", "int", "仅 k_of_n 使用"),
    "source": ("网络源点", "text", "network 使用节点名"),
    "sink": ("网络汇点", "text", "network 使用节点名"),
    "max_failures": ("允许系统故障数", "int", "留空表示不限，0 表示首故即停"),
    "mode": (
        "寿命依赖",
        ["independent", "pairs", "spatial", "constant", "matrix", "custom"],
        "独立、成对表、空间、等相关、矩阵或用户函数",
    ),
    "kind": ("相关类型", ["spearman", "kendall", "latent"], "秩相关或潜在高斯相关"),
    "rho": ("统一相关系数", "float", "仅 constant 使用，范围 −1 至 1"),
    "length": ("空间相关长度", "float", "仅 spatial 使用，与坐标同单位"),
    "kernel": ("空间函数", ["exponential", "gaussian"], "指数衰减或高斯衰减"),
    "seed": ("随机种子", "int", "留空自动生成，重跑请保存该值"),
    "level": ("日志等级", ["NONE", "CRITICAL", "STANDARD", "DETAILED", "DEBUG"], "默认按批次记录"),
    "runs": ("计划样本量 M", "int", "批量模拟按此值运行，试跑只执行一条路径"),
    "target": ("目标概率", "float", "留空使用 M。填写后按零事故计算 M"),
    "confidence": ("单侧置信水平", "float", "仅填写目标概率时使用，默认 0.95"),
    "snapshots": ("快照时刻", "text", "多个时刻用英文逗号分开"),
}
DEFAULTS = {
    "family": ("寿命模型", FAMILIES, "fit 比较分布，empirical 直接抽样，kde 对数核密度"),
    "p1": ("参数 1", "float", "固定寿命、形状、对数均值、失效率或正态均值"),
    "p2": ("参数 2", "float", "尺度或标准差。固定及指数分布不使用"),
    "sample": ("样本组", "text", "fit、empirical 和 kde 关联寿命记录"),
    "age": ("初始有效年龄", "float", "非负，抽取存活至该年龄的条件寿命"),
    "speed": ("老化速率", "float", "1 为正常，0 为暂停"),
    "failed": ("起点已损坏", ["0", "1"], "1 在起点记录并处理一次故障"),
    "every": ("检测间隔", "float", "0 关闭定期检测"),
    "at": ("检测日历", "text", "绝对时刻，用英文逗号分开"),
    "on_failure_of": ("联检触发位置", "text", "多个部件名用英文逗号分开"),
    "continuous": ("连续监测", ["0", "1"], "1 启用理想越界检测，需关闭定期检测"),
    "threshold": ("更换阈值", "float", "消耗比例达到此值即行动，例如 0.8"),
    "noise": ("观测误差标准差", "float", "加性零均值正态误差，0 为精确"),
    "inspection_duration": ("检测耗时", "float", "读数完成时收费"),
    "preventive": ("预防动作", ACTIONS, "换新、固定延寿、比例延寿或不处理"),
    "corrective": ("故障动作", ACTIONS, "全面停维时设为 none"),
    "extension": ("延寿增量", "float", "固定时长或原始寿命的比例"),
    "repair_duration": ("延寿工期", "float", "与系统使用同一时间单位"),
    "replacement_duration": ("换新工期", "float", "与系统使用同一时间单位"),
    "online": ("允许在线维修", ["0", "1"], "0 在该位置维修时强制系统停机"),
    "failure_cost": ("故障损失", "float", "每个损坏件的额外损失"),
    "maintenance_cost": ("维护单价", "float", "每次换新或延寿开工"),
    "inspection_cost": ("检测单价", "float", "每件次完检"),
}
TABLES = {
    "components": (
        "部件位置",
        "一行一个位置，顺序决定矩阵索引。全表留空时按 N 自动编号。坐标全列同单位。",
        {
            "id": ("位置编号", "text"),
            "group": ("所属组", "text"),
            "x": ("X 坐标", "float"),
            "y": ("Y 坐标", "float"),
            "z": ("Z 坐标", "float"),
            "age": ("初始年龄", "float"),
        },
    ),
    "overrides": (
        "局部设置",
        "位置优先于组，组优先于默认。field 使用部件默认页中的英文字段名。",
        {
            "scope": ("范围", ["group", "component"]),
            "id": ("组名或位置名", "text"),
            "field": ("字段", list(DEFAULTS)),
            "value": ("覆盖值", "text"),
        },
    ),
    "samples": (
        "寿命记录",
        "一行一件。time 与系统同单位，1 为失效，0 为右删失。使用自有数据前请清空示例。",
        {
            "sample": ("样本组", "text"),
            "time": ("观察时长", "float"),
            "failed": ("失效标志", ["0", "1"]),
        },
    ),
    "pairs": (
        "相关关系",
        "每对位置只填一次。未列出的相关系数取 0。使用时将寿命依赖选为 pairs。",
        {"left": ("位置一", "text"), "right": ("位置二", "text"), "rho": ("相关系数", "float")},
    ),
    "links": (
        "结构事件",
        "edge 填源点、终点、位置。cut 填割集名和位置。shock 填时刻、事故名、位置。cascade 填起因与受影响位置。",
        {
            "kind": ("类型", ["edge", "cut", "shock", "cascade"]),
            "source": ("源点、割集或时刻", "text"),
            "target": ("终点或事故名", "text"),
            "id": ("关联位置", "text"),
        },
    ),
    "stages": (
        "维护阶段",
        "按阶段顺序填写。末阶段不填触发条件与数值。新周期从阶段入口起算。",
        {
            "name": ("阶段名称", "text"),
            "until": (
                "切换条件",
                ["time", "cost", "failures", "system_failures", "inspections", "replacements"],
            ),
            "value": ("触发值", "float"),
            "every": ("检测间隔", "float"),
            "threshold": ("阈值", "float"),
            "preventive": ("预防动作", ACTIONS),
            "corrective": ("故障动作", ACTIONS),
        },
    ),
}
SCHEMA = {"system": SYSTEM, "defaults": DEFAULTS, "tables": TABLES}


def example():
    """A small, entirely synthetic line with one censored lifetime sample."""
    return {
        "system": dict(
            name="输水管线 A",
            n=3,
            start=0,
            end=30,
            time_unit="年",
            period=1,
            topology="series",
            mode="spatial",
            kind="spearman",
            length=150,
            kernel="exponential",
            seed=42,
            level="STANDARD",
            runs=1000,
        ),
        "defaults": dict(
            family="fit",
            sample="S1",
            age=0,
            speed=1,
            failed=0,
            every=3,
            threshold=0.8,
            continuous=0,
            noise=0.03,
            inspection_duration=0,
            preventive="replace",
            corrective="replace",
            repair_duration=0,
            replacement_duration=0.1,
            online=1,
            failure_cost=10000,
            maintenance_cost=1000,
            inspection_cost=100,
        ),
        "components": [
            dict(id=f"P{i + 1}", group=g, x=100 * i, y=0) for i, g in enumerate(["A", "A", "B"])
        ],
        "overrides": [dict(scope="group", id="B", field="every", value=2)],
        "samples": [
            dict(sample="S1", time=t, failed=int(t != 31))
            for t in (6, 9, 11, 12, 14, 15, 16, 17, 19, 21, 24, 26, 28, 31, 35, 40)
        ],
        "pairs": [],
        "links": [],
        "stages": [],
    }
