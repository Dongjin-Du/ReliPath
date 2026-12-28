"""Select named scalar outputs and preserve one wide, aligned record per path."""

from __future__ import annotations

from dataclasses import dataclass
from math import ceil, isfinite
from numbers import Integral, Real

from .engine import clock
from .records import Aggregate, Totals

DEFAULT_METRICS = (
    "system_failures",
    "failures",
    "replacements",
    "extensions",
    "inspections",
    "total_cost",
    "downtime",
    "availability",
    "first_failure_time",
)
SUMMARY = (
    *Aggregate().as_dict(),
    "first_failure_time",
    "availability",
    "uptime",
    "operating",
    "performance",
    "stage",
    "termination_reason",
    "censored",
    "start_time",
    "end_time",
    "time_unit",
)
COMPONENT = (
    *Totals().as_dict(),
    "state",
    "instance",
    "installed",
    "age",
    "limit",
    "remaining",
    "last_inspection",
    "last_measurement",
)
PERIOD = tuple(Aggregate().as_dict())
IDENTIFIERS = ("run_id", "seed", "end_time", "termination_reason", "censored")


def _names(items, permitted, label):
    if isinstance(items, str) or not isinstance(items, (list, tuple)):
        raise ValueError(f"{label} 需要列表或元组")
    if len(set(items)) != len(items):
        raise ValueError(f"{label} 不能重复")
    for item in items:
        if item not in permitted:
            raise ValueError(f"{label} 未知选项 {item}")
    return tuple(items)


@dataclass(frozen=True)
class Outputs:
    """Choose fields and optionally limit the positions or reporting periods."""

    summary: tuple[str, ...] = DEFAULT_METRICS
    components: tuple[str, ...] = ()
    periods: tuple[str, ...] = ()
    component_ids: tuple[str, ...] | None = None
    period_ids: tuple[int, ...] | None = None


def _scalar(value):
    if value is None or isinstance(value, (str, bool)):
        return value
    if isinstance(value, Integral):
        return int(value)
    if isinstance(value, Real) and isfinite(value):
        return float(value)
    raise ValueError("输出应为有限标量、文本、布尔值或 None")


class Projection:
    """Resolve the output schema once, before starting any path."""

    def __init__(self, system, outputs, extra=None, *, max_columns=None):
        if outputs is None:
            outputs = Outputs()
        if not isinstance(outputs, Outputs):
            outputs = Outputs(summary=outputs)
        self.summary = _names(outputs.summary, SUMMARY, "summary")
        comp = _names(outputs.components, COMPONENT, "components")
        per = _names(outputs.periods, PERIOD, "periods")
        names = tuple(c.name for c in system.components)
        span = clock(system.end) - clock(system.start)
        number = max(1, ceil(round(span / system.period, 12))) if per else 0
        ids = (
            names
            if outputs.component_ids is None
            else _names(outputs.component_ids, set(names), "component_ids")
        )
        periods = range(1, number + 1)
        if per and outputs.period_ids is not None:
            periods = _names(outputs.period_ids, periods, "period_ids")
            if any(type(i) is not int for i in periods):
                raise ValueError("period_ids 必须为正整数")
        if (comp and not ids) or (per and not periods):
            raise ValueError("所选指标需要至少一个位置或时段")
        self.extra = dict(extra or {})
        if not all(
            isinstance(k, str) and k.isidentifier() and callable(f) for k, f in self.extra.items()
        ):
            raise ValueError("自定义指标需要有效字段名和回调函数")
        if not (self.summary or comp or per or self.extra):
            raise ValueError("请至少选择一项输出")
        columns = (
            len(ids) * len(comp)
            + len(periods) * len(per)
            + len(set(self.summary).union(IDENTIFIERS))
        )
        if max_columns is not None and columns > max_columns:
            raise ValueError("所选输出过多，请减少指标、位置、时段或路径数")
        self.component_ids = frozenset(ids) if comp else frozenset()
        self.period_ids = tuple(periods) if per else ()
        self.components = tuple((f"component[{i}].{key}", i, key) for i in ids for key in comp)
        self.periods = tuple((f"period[{i}].{key}", i, key) for i in self.period_ids for key in per)
        if self.extra.keys() & set((*SUMMARY, *IDENTIFIERS)):
            raise ValueError("自定义指标与基座字段重名")
        self.metrics = (
            *self.summary,
            *(c[0] for c in self.components),
            *(c[0] for c in self.periods),
            *self.extra,
        )

    def record(self, run_id, result):
        summary = result.summary
        row = {"run_id": run_id}
        for name in (*IDENTIFIERS[1:], *self.summary):
            row[name] = summary[name]
        for field, name, key in self.components:
            row[field] = result.components[name][key]
        for field, index, key in self.periods:
            row[field] = result.periods[index][key] if index in result.periods else None
        for field, func in self.extra.items():
            row[field] = _scalar(func(result))
        return row
