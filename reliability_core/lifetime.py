"""Lifetime laws use quantiles so one draw also works with a copula."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from math import pi

import numpy as np
from scipy.special import ndtr

from .models import positive


@dataclass(frozen=True)
class Empirical:
    """Equal weights per observation, including ties."""

    values: tuple[float, ...]

    def __init__(self, samples):
        values = tuple(sorted(positive(v, "lifetime") for v in samples))
        if not values:
            raise ValueError("Empty sample")
        object.__setattr__(self, "values", values)

    def conditional(self, age, u):
        from bisect import bisect_right

        i = bisect_right(self.values, age)
        n = len(self.values) - i
        if not n:
            raise ValueError("No observations survived initial age")
        return self.values[i + min(n - 1, int(u * n))]


@dataclass(frozen=True)
class Factory:
    """Draw distribution parameters per installation, or per run with a shared key."""

    draw: Callable
    key: str | None = None


class GaussianCopula:
    """One latent vector per installation generation, stable across asynchronous renewals."""

    def __init__(self, correlation, kind="spearman"):
        r = np.asarray(correlation, dtype=float)
        if (
            r.ndim != 2
            or r.shape[0] != r.shape[1]
            or not np.allclose(r, r.T)
            or not np.allclose(r.diagonal(), 1)
            or not np.all(np.abs(r) <= 1)
        ):
            raise ValueError("Expected a symmetric correlation matrix with unit diagonal")
        if kind == "spearman":
            r = 2 * np.sin(pi * r / 6)
        elif kind == "kendall":
            r = np.sin(pi * r / 2)
        elif kind != "latent":
            raise ValueError("Use spearman, kendall or latent Gaussian correlations")
        values, vectors = np.linalg.eigh(r)
        if values.min() < -1e-10:
            raise ValueError("Invalid latent correlation matrix")
        self.root = vectors * np.sqrt(values.clip(min=0))

    def __call__(self, seed, generation, n):
        if self.root.shape != (n, n):
            raise ValueError("Correlation dimension mismatch")
        rng = np.random.default_rng([seed, generation, 8247])
        return ndtr(self.root @ rng.standard_normal(n))


class Sampler:
    def __init__(self, seed, n, dependence, draws=None):
        self.draws = draws
        self.rng = np.random.default_rng([seed, 1])
        self.seed, self.n, self.dependence = seed, n, dependence
        self.shared = {}
        self.generation = None

    def uniform(self, i, generation):
        if self.dependence is None:
            return self.rng.random()
        if generation != self.generation:
            self.row = np.asarray(self.dependence(self.seed, generation, self.n), dtype=float)
            if self.row.shape != (self.n,) or not np.all((0 <= self.row) & (self.row < 1)):
                raise ValueError("Expected N uniforms in [0,1)")
            self.generation = generation
        return self.row[i]

    def draw(self, law, age, i, generation):
        if isinstance(law, Factory):
            if law.key is None:
                law = law.draw(self.rng)
            else:
                if law.key not in self.shared:
                    self.shared[law.key] = law.draw(self.rng)
                law = self.shared[law.key]
        if isinstance(law, (int, float, np.number)):
            limit = float(law)
        else:
            u = self.uniform(i, generation)
            if self.draws and id(law) in self.draws:
                limit = self.draws[id(law)](age, u)
            elif hasattr(law, "conditional"):
                limit = law.conditional(age, u)
            else:
                survival = float(law.sf(age))
                if survival <= 0:
                    raise ValueError("Initial age outside distribution support")
                limit = law.isf(
                    max(np.finfo(float).tiny, min(np.nextafter(survival, 0), survival * (1 - u)))
                )
        if not positive(limit, "sampled lifetime") > age:
            raise ValueError("Lifetime must exceed initial age")
        return law, float(limit)


def transfer_hazard(old, new, age, limit):
    """Carry the residual integrated hazard to a new continuous law at the same age."""
    if not hasattr(old, "logsf") or not hasattr(new, "logsf"):
        raise ValueError("Hazard updates require continuous logsf/isf laws")
    remaining = positive(old.logsf(age) - old.logsf(limit), "residual hazard")
    updated = new.isf(np.exp(new.logsf(age) - remaining))
    positive(updated - age, "remaining time under the new hazard")
    return float(updated)
