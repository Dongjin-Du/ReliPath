"""Descriptive statistics and fixed-horizon system failure inference."""

from __future__ import annotations

import math
from collections import Counter
from numbers import Real

import numpy as np
from scipy.special import betaincinv

from .engine import clock


def _frequency(values):
    counts = Counter(values)
    return [
        {"value": key, "count": counts[key], "fraction": counts[key] / len(values)}
        for key in sorted(counts)
    ]


def describe(values):
    """One aligned field. Missing results do not enter numerical summaries."""
    data = [x for x in values if x is not None]
    report = {"n": len(data), "missing": len(values) - len(data)}
    if not data:
        return dict(report, kind="empty")
    if all(isinstance(x, str) for x in data) or all(isinstance(x, (bool, np.bool_)) for x in data):
        return dict(report, kind="category", frequencies=_frequency(data))
    if not all(isinstance(x, Real) and not isinstance(x, bool) and math.isfinite(x) for x in data):
        raise ValueError("同名输出需要同类数据，数值须有限")
    a = np.asarray(data, dtype=float)
    lo, p05, p50, p95, hi = np.quantile(a, [0, 0.05, 0.5, 0.95, 1]).tolist()
    std = float(a.std(ddof=1)) if len(data) > 1 else None
    report.update(
        kind="number",
        mean=float(a.mean()),
        std=std,
        se=std / math.sqrt(len(data)) if std is not None else None,
        min=lo,
        p05=p05,
        median=p50,
        p95=p95,
        max=hi,
    )
    # Preserve exact frequencies for small discrete supports. Continuous bins
    # use the usual left-closed convention, with the final right endpoint included.
    if hi == lo or (hi - lo <= 30 and np.equal(a, np.floor(a)).all()):
        report["frequencies"] = _frequency(data)
    else:
        bins = min(24, math.ceil(math.sqrt(len(data))))
        # Near-constant downtimes can differ by just one floating-point step.
        edges = np.unique(np.linspace(lo, hi, bins + 1))
        counts, edges = np.histogram(a, bins=edges)
        report["histogram"] = dict(counts=counts.tolist(), edges=edges.tolist())
    return report


def _risk(records, end, confidence, target):
    n = len(records)
    hits = sum(not row["censored"] for row in records)
    early = sum(row["end_time"] < end for row in records)
    unknown = sum(row["censored"] and row["end_time"] < end for row in records)
    probability = upper = None
    if not unknown:
        probability = hits / n
        if hits == 0:
            upper = -math.expm1(math.log1p(-confidence) / n)
        elif hits == n:
            upper = 1.0
        else:
            upper = float(betaincinv(hits + 1, n - hits, confidence))
    return dict(
        hits=hits,
        unknown=unknown,
        early=early,
        probability=probability,
        confidence=confidence,
        upper=upper,
        target=target,
        below_target=upper < target if target is not None and upper is not None else None,
    )


def summarize(batch, *, confidence=None):
    """Summarize every selected column, preserving risk sets and field alignment."""
    plan = batch.project.plan
    if confidence is None:
        confidence = plan.confidence if plan.confidence is not None else 0.95
    if not isinstance(confidence, Real) or not 0 < confidence < 1:
        raise ValueError("confidence 必须在 (0,1) 内")
    if not batch.records:
        raise ValueError("没有已完成的路径")
    metrics = {}
    for key in batch.metrics:
        try:
            metrics[key] = describe([r[key] for r in batch.records])
        except ValueError as exc:
            raise ValueError(f"{key} · {exc}") from exc
    return dict(
        n=len(batch.records),
        metrics=metrics,
        risk=_risk(batch.records, clock(batch.project.system.end), confidence, plan.target),
        termination=_frequency([r["termination_reason"] for r in batch.records]),
    )
