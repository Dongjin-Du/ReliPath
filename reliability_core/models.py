"""Inputs for one realization. All durations share the same time unit."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from math import inf, isfinite
from typing import Any

import numpy as np


def positive(value, name, *, allow_zero=False):
    if not isfinite(value) or value < 0 or (not allow_zero and value == 0):
        raise ValueError(f"Invalid {name}: {value!r}")
    return float(value)


@dataclass(frozen=True)
class Cost:
    failure: float = 0
    maintenance: float = 0
    inspection: float = 0

    def __post_init__(self):
        for name, v in vars(self).items():
            positive(v, name, allow_zero=True)


@dataclass(frozen=True)
class Extension:
    """Additional effective life, a fraction of original life, or a callable (rng, limit)."""

    amount: float | Callable
    relative: bool = False

    def draw(self, rng, limit):
        x = self.amount(rng, limit) if callable(self.amount) else self.amount
        return positive(x, "extension") * (limit if self.relative else 1)


Action = str | Extension


def check_action(action):
    if not isinstance(action, Extension) and action not in ("replace", "none"):
        raise ValueError(f"Unknown action {action!r}")


@dataclass(frozen=True)
class Reading:
    """Observable decision inputs. Neither the latent limit nor true damage is exposed."""

    time: float
    name: str
    measured: float
    previous: float | None


@dataclass(frozen=True)
class Policy:
    """Inspection times are anchored to stage entry. A fixed calendar uses absolute times."""

    every: float | None = None
    at: tuple[float, ...] = ()
    threshold: float = 1.0
    preventive: Action = "replace"
    corrective: Action = "replace"
    observe: Callable | None = None  # (true fraction, effective age, time, rng)
    error: Callable | None = None  # (rng, true fraction, time) -> additive error
    decide: Callable | None = None  # Reading -> action
    next_time: Callable | None = None  # (Reading, rng) -> absolute time or None
    on_failure_of: tuple[str, ...] = ()
    continuous: bool = False  # exact, noiseless threshold crossing

    def __post_init__(self):
        if self.every is not None:
            positive(self.every, "inspection interval")
        if sum((self.every is not None, bool(self.at), self.continuous)) > 1:
            raise ValueError("Select only one of every, at and continuous")
        if any(not isfinite(t) for t in self.at) or list(self.at) != sorted(set(self.at)):
            raise ValueError("Inspection times must be finite and strictly increasing")
        if not isfinite(self.threshold):
            raise ValueError("Non-finite threshold")
        if self.continuous and (
            not 0 < self.threshold < 1
            or self.error
            or self.observe
            or self.decide
            or self.next_time
            or self.on_failure_of
            or self.preventive == "none"
        ):
            raise ValueError(
                "Continuous monitoring requires an exact, actionable threshold in (0,1)"
            )
        check_action(self.preventive)
        check_action(self.corrective)


@dataclass(frozen=True)
class Component:
    name: str
    life: Any  # positive number, empirical model, frozen distribution, or factory
    policy: Policy = field(default_factory=Policy)
    cost: Cost = field(default_factory=Cost)
    age: float = 0
    failed: bool = False
    inspection_duration: float = 0
    repair_duration: float = 0
    replacement_duration: float = 0
    online: bool = True  # whether working on this position allows the rest to operate
    speed: float = 1
    upgrades: tuple[tuple[float, Any], ...] = ()

    def __post_init__(self):
        if not self.name:
            raise ValueError("Empty component name")
        for k in ("age", "inspection_duration", "repair_duration", "replacement_duration", "speed"):
            positive(getattr(self, k), k, allow_zero=True)
        dates = [t for t, _ in self.upgrades]
        if any(not isfinite(t) for t in dates) or dates != sorted(set(dates)):
            raise ValueError("Upgrades require increasing dates")
        if self.online not in (False, True):
            raise ValueError("online must be 0 or 1")


@dataclass(frozen=True)
class Shock:
    time: float
    targets: tuple[str, ...]
    label: str = "common cause"


@dataclass(frozen=True)
class Status:
    time: float
    stage: str
    failures: int
    system_failures: int
    replacements: int
    repairs: int
    inspections: int
    visits: int
    total_cost: float
    performance: float


@dataclass(frozen=True)
class Stage:
    """Overrides persist until changed. A transition is evaluated after each physical batch."""

    name: str
    policies: dict[str, Policy] = field(default_factory=dict)
    until: float | Callable[[Status], bool] | None = None


def series(working):
    return float(all(working))


def parallel(working):
    return float(any(working))


def k_of_n(k):
    if not isinstance(k, int) or k < 1:
        raise ValueError("k must be a positive integer")

    def evaluate(working):
        if k > len(working):
            raise ValueError("k exceeds number of components")
        return float(sum(working) >= k)

    return evaluate


def cut_sets(*groups):
    """Minimal cut sets of zero-based component indices."""
    sets = tuple(tuple(g) for g in groups)
    if not sets or not all(sets) or any(i < 0 for g in sets for i in g):
        raise ValueError("Specify nonempty cut sets of nonnegative indices")

    def evaluate(working):
        return float(all(any(working[i] for i in group) for group in sets))

    return evaluate


def network(edges, source, sink):
    """Directed graph. Entry (i,j) is the component index carrying that edge, or -1."""
    a = np.asarray(edges)
    if (
        a.ndim != 2
        or a.shape[0] != a.shape[1]
        or not np.issubdtype(a.dtype, np.integer)
        or a.min(initial=-1) < -1
        or not 0 <= source < len(a)
        or not 0 <= sink < len(a)
    ):
        raise ValueError("Invalid directed network")
    links = [[(j, int(k)) for j, k in enumerate(row) if k >= 0] for row in a]

    def evaluate(working):
        if np.max(a, initial=-1) >= len(working):
            raise ValueError("Unknown component index")
        seen, todo = {source}, [source]
        while todo:
            for dest, k in links[todo.pop()]:
                if dest not in seen and working[k]:
                    seen.add(dest)
                    todo.append(dest)
        return float(sink in seen)

    return evaluate


def lost(performance):
    return performance <= 0


@dataclass(frozen=True)
class System:
    components: Sequence[Component]
    end: float
    start: float = 0
    time_unit: str = "year"
    structure: Callable = series
    failed_when: Callable = lost
    bands: tuple[float, ...] = ()
    max_failures: int | float = inf
    shocks: Sequence[Shock] | Callable = ()  # callable(rng) draws a schedule once
    cascades: dict[str, tuple[str, ...]] = field(default_factory=dict)
    stages: Sequence[Stage] = field(default_factory=lambda: (Stage("base"),))
    dependence: Callable | None = None  # (seed, generation, n) -> uniform vector
    environment_step: float | None = None
    environment: Callable | None = None  # (time, working) -> mapping of name to speed or hazard law
    load_transfer: Callable | None = None  # (time, working) -> same, after status changes
    stop: Callable[[Status], bool] | None = None
    period: float = 1

    def __post_init__(self):
        if not isfinite(self.start) or not isfinite(self.end) or self.end <= self.start:
            raise ValueError("Require finite start < end")
        positive(self.period, "reporting period")
        if self.max_failures != inf and (
            not isinstance(self.max_failures, int) or self.max_failures < 0
        ):
            raise ValueError("max_failures must be a nonnegative integer or infinity")
        names = {p.name for p in self.components}
        if not names or len(names) != len(self.components):
            raise ValueError("Need unique component names")
        if not self.stages or len({s.name for s in self.stages}) != len(self.stages):
            raise ValueError("Need unique stage names")
        for j, s in enumerate(self.stages):
            if not s.name or (s.until is None) != (j == len(self.stages) - 1):
                raise ValueError("Only the final stage must have no transition")
            if s.until is not None and not callable(s.until) and not isfinite(s.until):
                raise ValueError("Invalid stage time")
            if set(s.policies) - names:
                raise ValueError("Unknown component in stage")
        if (self.environment_step is None) != (self.environment is None):
            raise ValueError("environment and environment_step must be supplied together")
        if self.environment_step is not None:
            positive(self.environment_step, "environment_step")
        if sorted(set(self.bands)) != list(self.bands) or not all(map(isfinite, self.bands)):
            raise ValueError("Invalid performance bands")
        if set(self.cascades) - names or any(set(g) - names for g in self.cascades.values()):
            raise ValueError("Unknown cascade target")
