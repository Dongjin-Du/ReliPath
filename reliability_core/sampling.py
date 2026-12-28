"""Precompute repeated conditional quantile work for built-in frozen lifetimes."""

from __future__ import annotations

from collections import defaultdict

import numpy as np
from scipy import stats
from scipy.special import gammainccinv, ndtri

_FROZEN = type(stats.expon())
_TINY = np.finfo(float).tiny


def _inverse(law):
    # Only the exact SciPy families and parameter conventions built by inputs.law.
    # Other laws retain their own sf/isf, conditional or Factory path.
    family = type(law.dist)
    scale = law.kwds.get("scale", 1.0)
    if family is type(stats.expon) and not law.args and set(law.kwds) == {"scale"}:
        return lambda q: -np.log(q) * scale
    if family is type(stats.norm) and len(law.args) == 2 and not law.kwds:
        mu, sigma = law.args
        return lambda q: -ndtri(q) * sigma + mu
    if len(law.args) != 1 or set(law.kwds) != {"scale"}:
        return None
    shape = law.args[0]
    if family is type(stats.weibull_min):
        # Keep the same array power operation used by SciPy for length-one inputs.
        power = 1.0 / shape
        return lambda q: np.power(-np.log([q]), power)[0] * scale
    if family is type(stats.lognorm):
        return lambda q: np.exp(-shape * ndtri(q)) * scale
    if family is type(stats.gamma):
        return lambda q: gammainccinv(shape, q) * scale
    return None


def _conditional(law, ages):
    inverse = _inverse(law)
    if inverse is None:
        return None
    survival = {age: float(law.sf(age)) for age in ages}
    if not all(s > 0 for s in survival.values()):
        return None
    limits = {a: (s, np.nextafter(s, 0.0)) for a, s in survival.items()}

    def draw(age, u):
        if age not in limits:
            s = float(law.sf(age))
            if s <= 0:
                raise ValueError("Initial age outside distribution support")
            limits[age] = (s, np.nextafter(s, 0.0))
        s, below = limits[age]
        return inverse(max(_TINY, min(below, s * (1 - u))))

    return draw


def prepare_draws(system):
    """Map only supported native distributions to shortcuts, local to this process."""
    ages = defaultdict(set)
    for part in system.components:
        if type(part.life) is _FROZEN and not part.upgrades:
            ages[part.life].update((part.age, 0.0))
    return {
        id(law): draw
        for law, values in ages.items()
        if (draw := _conditional(law, values)) is not None
    }
