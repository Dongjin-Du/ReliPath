"""One-sided binomial planning for IID paths with zero observed events."""

from __future__ import annotations

import math
from dataclasses import dataclass

from .contract import number


def zero_event_runs(target, confidence=0.95):
    """Fewest paths giving a strict one-sided upper bound below target."""
    p, c = number(target, "target"), number(confidence, "confidence")
    if not (0 < p < 1 and 0 < c < 1):
        raise ValueError("target 与 confidence 均应在 (0,1) 内")
    n = math.log1p(-c) / math.log1p(-p)
    if n >= 2**53 - 1:
        raise ValueError("目标概率过小，超出支持的整数精度")
    runs = math.floor(n) + 1
    while -math.expm1(math.log1p(-c) / runs) >= p:
        runs += 1
    while runs > 1 and -math.expm1(math.log1p(-c) / (runs - 1)) < p:
        runs -= 1
    return runs


@dataclass(frozen=True)
class RunPlan:
    runs: int
    seed: int
    level: str
    snapshots: tuple[float, ...]
    target: float | None
    confidence: float | None


def entries(raw):
    return tuple(part.strip() for part in raw.replace("，", ",").split(",")) if raw else ()


def make_plan(options):
    import secrets

    start = options.setdefault("start", 0.0)
    end = options.get("end")
    if end is None or round(end, 12) <= round(start, 12):
        raise ValueError("system.end 必填且必须晚于 start")
    seed = options.setdefault("seed", secrets.randbits(48))
    if seed < 0:
        raise ValueError("seed 不能为负")
    snapshots = tuple(number(t, "snapshots") for t in entries(options.get("snapshots")))
    if any(t < start or t > end for t in snapshots) or len(snapshots) != len(set(snapshots)):
        raise ValueError("snapshots 不可重复且须在起止范围内")
    runs = options.get("runs", 1)
    target = options.get("target")
    confidence = options.get("confidence", 0.95) if target is not None else None
    if runs <= 0:
        raise ValueError("runs 必须是正整数")
    if target is not None:
        runs = zero_event_runs(target, confidence)
    return RunPlan(runs, seed, options.get("level", "STANDARD"), snapshots, target, confidence)
