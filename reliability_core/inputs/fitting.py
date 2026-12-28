"""Compare continuous lifespan models on a common discrete observation grid."""

from __future__ import annotations

import math
import warnings

import numpy as np
from scipy import stats
from scipy.optimize import brentq
from scipy.special import ndtr, rel_entr

MODELS = {
    "weibull": stats.weibull_min,
    "lognormal": stats.lognorm,
    "gamma": stats.gamma,
    "exponential": stats.expon,
    "fatigue": stats.fatiguelife,
}


def _positive(x, label):
    if x is None or not math.isfinite(x) or x <= 0:
        raise ValueError(f"{label} 必须是有限正数")
    return x


def law(family, p1=None, p2=None):
    """Workbook parameter convention, including log-space mu and sigma."""
    if p1 is None or not math.isfinite(p1):
        raise ValueError(f"{family} 需要有限参数 p1")
    if family == "fixed":
        return _positive(p1, "fixed.p1")
    if family == "exponential":
        return stats.expon(scale=_positive(1 / _positive(p1, "exponential.p1"), "scale"))
    _positive(p2, family + ".p2")
    if family == "normal":
        return stats.norm(p1, p2)
    if family == "lognormal":
        return stats.lognorm(p2, scale=_positive(math.exp(p1), "lognormal.scale"))
    return MODELS[family](_positive(p1, family + ".p1"), scale=p2)


def _empirical_grid(times, events, bins):
    # Include censors in the risk set at their own time, including ties.
    values, index, totals = np.unique(times, return_inverse=True, return_counts=True)
    deaths = np.bincount(index.ravel(), weights=events, minlength=len(values))
    risk = times.size - np.cumsum(totals) + totals
    survival = np.cumprod(1 - deaths / risk)
    positions = np.flatnonzero(deaths)
    if len(positions) < 2:
        raise ValueError("拟合至少需要两个不同的失效时刻")
    last = [g[-1] for g in np.array_split(positions, min(bins, len(positions)))]
    return values[last], -np.diff(np.r_[1.0, survival[last], 0.0])


def _fit(name, data, exposure, count):
    if name == "exponential":
        return {"p1": count / exposure}
    shape, _, scale = MODELS[name].fit(data, floc=0)
    if name == "lognormal":
        return {"p1": math.log(scale), "p2": float(shape)}
    return {"p1": float(shape), "p2": float(scale)}


def compare_lifetimes(times, failed=None, *, candidates=tuple(MODELS), bins=8):
    """Fit positive lifetimes. Return JS divergence in bits, not its square root.

    failed=0 marks right censoring. All candidates share the same intervals
    ending at observed event times and an unbounded final tail interval.
    """
    times = np.asarray(times, dtype=float)
    flags = np.ones_like(times) if failed is None else np.asarray(failed)
    if times.ndim != 1 or not np.isfinite(times).all() or (times <= 0).any():
        raise ValueError("寿命观察值必须是一维有限正数")
    if flags.shape != times.shape or not np.isin(flags, [0, 1]).all():
        raise ValueError("failed 必须为等长的 0/1 向量")
    names = tuple(candidates)
    if not names or len(set(names)) != len(names) or set(names) - MODELS.keys():
        raise ValueError("候选集为空、重复或包含未知分布")
    if type(bins) is not int or bins < 2:
        raise ValueError("bins 须为至少 2 的整数")
    events = flags.astype(bool)
    count = int(events.sum())
    if count < 3:
        raise ValueError("拟合至少需要 3 条实际失效记录")
    cuts, p = _empirical_grid(times, events, bins)
    data = times if events.all() else stats.CensoredData.right_censored(times, ~events)
    ranked, skipped = [], {}
    for name in names:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                parameters = _fit(name, data, float(times.sum()), count)
                dist = law(name, **parameters)
                q = np.r_[np.diff(np.r_[0.0, dist.cdf(cuts)]), dist.sf(cuts[-1])]
                if not np.isfinite(q).all() or (q < 0).any() or not np.isclose(q.sum(), 1):
                    raise ValueError("非法概率质量")
                m = (p + q) / 2
                js = float((rel_entr(p, m) + rel_entr(q, m)).sum() / (2 * math.log(2)))
            ranked.append(
                dict(family=name, parameters=parameters, js=max(0.0, js), mass=q.tolist())
            )
        except (ArithmeticError, ValueError, RuntimeError) as exc:
            skipped[name] = str(exc)
    if not ranked:
        raise ValueError(f"所有候选分布均拟合失败 {skipped}")
    ranked.sort(key=lambda item: item["js"])
    return dict(
        n=len(times),
        failures=count,
        censored=len(times) - count,
        edges=cuts.tolist(),
        observed=p.tolist(),
        ranking=ranked,
        skipped=skipped,
    )


class LogKDE:
    """Gaussian mixture in log time with a single Scott bandwidth."""

    def __init__(self, times):
        self.centers = np.log(times)
        if np.unique(self.centers).size < 2:
            raise ValueError("kde 至少需要两个不同的完整寿命")
        self.width = float(np.std(self.centers, ddof=1) * len(times) ** (-0.2))

    def conditional(self, age, u):
        def survival(z):
            return float(ndtr((self.centers - z) / self.width).mean())

        low = math.log(age) if age else self.centers.min() - 40 * self.width
        s = survival(low)
        if s <= 0:
            raise ValueError("kde 在此年龄无可分辨的存活概率")
        target = min(np.nextafter(s, 0.0), s * (1 - u))
        z = brentq(lambda x: survival(x) - target, low, self.centers.max() + 40 * self.width)
        return max(math.nextafter(age, math.inf), math.exp(z))
