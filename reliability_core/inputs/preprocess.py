"""Translate a project description into a complete core System and one-run options."""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import asdict, dataclass
from functools import partial

import numpy as np
import scipy

from .. import Component, Cost, Empirical, Extension, Policy, Stage, System, simulate
from .contract import number, parse, require, resolve_rows
from .fitting import LogKDE, compare_lifetimes, law
from .planning import RunPlan, entries, make_plan
from .relations import dependence_model, structure_and_events


@dataclass(frozen=True)
class Prepared:
    system: System
    plan: RunPlan
    spec: dict
    report: dict
    matrix: np.ndarray | None

    def run_many(self, **options):
        """Run the plan with the same options as reliability_core.execute."""
        from ..executor import execute

        return execute(self, **options)

    def run(self, *, seed=None):
        """One trajectory. Omit seed to replay this plan's first path."""
        return simulate(
            self.system,
            seed=self.plan.seed if seed is None else seed,
            level=self.plan.level,
            snapshots=self.plan.snapshots,
        )


class _Lifetimes:
    def __init__(self, rows, report):
        self.records = defaultdict(list)
        self.cache = {}
        self.report = report
        for i, row in enumerate(rows):
            path = f"samples[{i}]"
            group, time, failed = (require(row, k, path) for k in ("sample", "time", "failed"))
            if time <= 0:
                raise ValueError(f"{path}.time 必须为正")
            self.records[group].append((time, failed))

    def get(self, values):
        family = require(values, "family", "life")
        if family not in ("empirical", "kde", "fit"):
            key = (family, values.get("p1"), values.get("p2"))
            if key not in self.cache:
                self.cache[key] = law(*key)
            return self.cache[key]
        group = require(values, "sample", "life")
        key = family, group
        if key in self.cache:
            return self.cache[key]
        if group not in self.records:
            raise ValueError(f"未找到寿命样本组 {group}")
        times, flags = zip(*self.records[group], strict=True)
        if family == "fit":
            result = self.report["fits"][group] = compare_lifetimes(times, flags)
            winner = result["ranking"][0]
            model = law(winner["family"], **winner["parameters"])
            if result["failures"] < 20 or result["skipped"]:
                self.report["warnings"].append(
                    f"{group} 有效失效记录较少或有候选拟合失败，排名仅供初筛。"
                )
        else:
            if not all(flags):
                raise ValueError(f"{group} 含右删失记录，请使用 fit 或另选完整寿命样本")
            model = Empirical(times) if family == "empirical" else LogKDE(times)
        self.cache[key] = model
        return model


def _noise(rng, true, t, *, sigma):
    return rng.normal(0, sigma)


def _action(values, key):
    action = values.get(key, "replace")
    if action in ("extend", "relative"):
        amount = require(values, "extension", key)
        if amount <= 0:
            raise ValueError("extension 须为正")
        return Extension(amount, relative=action == "relative")
    return action


def _policy(v, names):
    sigma = v.get("noise", 0)
    if sigma < 0:
        raise ValueError("noise 须非负")
    triggers = entries(v.get("on_failure_of"))
    if set(triggers) - names.keys():
        raise ValueError("on_failure_of 包含未知位置")
    if v.get("continuous") and v.get("inspection_duration"):
        raise ValueError("连续监测要求检测耗时为 0")
    return Policy(
        every=v.get("every") or None,
        threshold=v.get("threshold", 1.0),
        at=tuple(number(x, "at") for x in entries(v.get("at"))),
        continuous=bool(v.get("continuous")),
        on_failure_of=triggers,
        error=partial(_noise, sigma=sigma) if sigma else None,
        preventive=_action(v, "preventive"),
        corrective=_action(v, "corrective"),
    )


def _component(name, v, models, index):
    try:
        model = models.get(v)
        age = v.get("age", 0.0)
        if age < 0:
            raise ValueError("初龄 age 须非负")
        if isinstance(model, float) and model <= age:
            raise ValueError("固定寿命须大于初始年龄")
        if hasattr(model, "conditional"):
            model.conditional(age, 0.5)
        elif hasattr(model, "sf") and not model.sf(age) > 0:
            raise ValueError("初始年龄超出可计算的存活范围")
        cost = Cost(*(v.get(k + "_cost", 0) for k in ("failure", "maintenance", "inspection")))
        return Component(
            name,
            model,
            _policy(v, index),
            cost,
            age,
            bool(v.get("failed")),
            **{
                k: v[k]
                for k in ("inspection_duration", "repair_duration", "replacement_duration", "speed")
                if k in v
            },
            online=bool(v.get("online", 1)),
        )
    except (ValueError, ArithmeticError) as exc:
        raise ValueError(f"位置 {name} · {exc}") from exc


def _reached(status, *, key, value):
    return getattr(status, key) >= value


def _stages(data, values, index):
    previous = data["system"]["start"]
    settings = values.copy()
    result = []
    for i, row in enumerate(data["stages"]):
        path = f"stages[{i}]"
        name = require(row, "name", path)
        trigger, value = row.get("until"), row.get("value")
        if i == len(data["stages"]) - 1:
            if trigger is not None or value is not None:
                raise ValueError("末阶段须留空 until 和 value")
            until = None
        elif trigger is None or value is None:
            raise ValueError(f"{path} 非末阶段请填写 until 和 value")
        elif trigger == "time":
            if not previous < value <= data["system"]["end"]:
                raise ValueError(f"{path} 切换时刻须递增且在模拟时段内")
            previous = until = value
        else:
            if value <= 0 or (trigger != "cost" and not value.is_integer()):
                raise ValueError(f"{path} 触发值须为正，次数须为整数")
            until = partial(
                _reached, key="total_cost" if trigger == "cost" else trigger, value=value
            )
        updates = {
            k: row[k] for k in ("every", "threshold", "preventive", "corrective") if k in row
        }
        policies = {}
        if updates:
            # Explicit interval selects the periodic clock, including 0 for off.
            if "every" in updates:
                updates.update(at="", continuous=0)
            for key, base in settings.items():
                settings[key] = {**base, **updates}
                policies[key] = _policy(settings[key], index)
        result.append(Stage(name, policies, until))
    return tuple(result) or (Stage("base"),)


def prepare(spec, *, kernel=None, dependence=None, max_components=None):
    """Validate and expand without sampling lifetimes or executing trajectories."""
    data = parse(spec)
    options = data["system"]
    plan = make_plan(options)
    values = resolve_rows(data, max_components=max_components)
    index = {name: i for i, name in enumerate(values)}
    warnings = []
    if plan.target is not None and "runs" in options:
        warnings.append("已按零事故目标重新计算 M，覆盖手填 runs。")
    if plan.target is None and "confidence" in options:
        warnings.append("未设置 target，忽略 confidence。")
    report = dict(
        plan=asdict(plan),
        order=list(index),
        resolved=values,
        fits={},
        warnings=warnings,
        versions=dict(numpy=np.__version__, scipy=scipy.__version__),
        mode=options.get("mode", "independent"),
        kind=options.get("kind", "spearman"),
        python_hooks=[
            k for k, v in (("kernel", kernel), ("dependence", dependence)) if v is not None
        ],
    )
    structure = structure_and_events(data, index)
    model, matrix = dependence_model(data, index, spec.get("matrix"), kernel, dependence)
    if report["mode"] == "matrix":
        data["matrix"] = matrix.tolist()
    report["matrix_preview"] = None if matrix is None else matrix[:10, :10].tolist()
    models = _Lifetimes(data["samples"], report)
    components = tuple(_component(name, v, models, index) for name, v in values.items())
    if matrix is not None and any(isinstance(part.life, float) for part in components):
        warnings.append("固定寿命不参与随机抽样，其相关系数不会改变寿命。")
    system = System(
        components,
        options["end"],
        start=options["start"],
        time_unit=options.get("time_unit", "year"),
        period=options.get("period", 1.0),
        max_failures=options.get("max_failures", math.inf),
        dependence=model,
        stages=_stages(data, values, index),
        **structure,
    )
    return Prepared(system, plan, data, report, matrix)
