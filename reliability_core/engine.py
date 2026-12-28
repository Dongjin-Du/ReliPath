"""One chronological realization. Events sharing a clock tick are processed in batches."""

from __future__ import annotations

import heapq
from bisect import bisect_right
from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass, field
from math import ceil, inf, isfinite
from secrets import randbits

import numpy as np

from .lifetime import Sampler, transfer_hazard
from .models import (
    Component,
    Extension,
    Policy,
    Reading,
    Status,
    System,
    check_action,
    positive,
)
from .records import Aggregate, Level, Log, Member, Observation, Result, Totals


def clock(t):
    if not isfinite(t):
        raise ValueError("Non-finite event time")
    return round(float(t), 12)


@dataclass
class Unit:
    part: Component
    policy: Policy
    speed: float
    installed: float
    updated: float
    age: float
    instance: int = 1
    original_limit: float = 0
    revision: int = -1
    state: str = "up"
    broken: bool = False
    limit: float = 0
    law: object = None
    due: float = inf
    crossing: float = inf
    pending: int = 0
    last: float | None = None
    last_time: float | None = None
    stats: Totals = field(default_factory=Totals)

    def effective(self, t):
        return self.age + (t - self.updated) * self.speed if self.state == "up" else self.age

    def advance(self, t):
        self.age = self.effective(t)
        if self.state != "up":
            self.stats.downtime += t - self.updated
        self.updated = t

    def change(self, after, cost=0, added=0):
        return Member(
            self.part.name, self.instance, self.state, after, self.age, self.limit, cost, added
        )


class Snapshot:
    """In-memory state including pending work, stream positions and the result prefix."""

    def __init__(self, engine):
        self.time = engine.t
        # Earlier snapshots must not form a recursive chain of deep copies.
        self._engine = deepcopy(engine, {id(engine.snapshots): {}})

    def resume(self, *, stages=None):
        engine = deepcopy(self._engine)
        if stages is not None:
            if (
                not stages
                or stages[-1].until is not None
                or any(s.until is None for s in stages[:-1])
            ):
                raise ValueError("Supply a non-empty branch ending in an open stage")
            engine.change_stage(0, tuple(stages))
            engine.transitions()
        return engine.run()


def simulate(system: System, *, seed=None, level="STANDARD", snapshots=()) -> Result:
    """Simulate one path from system.start through system.end, including both endpoints."""
    if isinstance(level, str):
        level = Level[level.upper()]
    return _Engine(system, seed, Level(level), snapshots).run()


class _Engine:
    def __init__(
        self, system, seed, level, snapshots, *, component_ids=None, period_ids=None, draws=None
    ):
        self.cfg = system
        # None means all positions/periods (the public single-run API). Empty
        # selections skip accounting tables without changing any clock or draw.
        self.component_ids = component_ids
        self.period_ids = period_ids
        self.track_periods = period_ids is None or bool(period_ids)
        self.seed = randbits(64) if seed is None else seed
        self.log = Log(level)
        self.rng = np.random.default_rng([self.seed, 2])
        self.sampler = Sampler(self.seed, len(system.components), system.dependence, draws)
        self.t = self.start = clock(system.start)
        self.end = clock(system.end)
        if self.end <= self.start:
            raise ValueError("Horizon below clock resolution")
        self.queue = []
        self.batches = {}
        self.stages, self.stage_idx, self.epoch = tuple(system.stages), 0, 0
        self.index = {p.name: i for i, p in enumerate(system.components)}
        self.units = [
            Unit(p, p.policy, p.speed, self.t - p.age, self.t, p.age) for p in system.components
        ]
        self.totals = Aggregate()
        self.ticket = 0
        self.periods = defaultdict(Aggregate)
        self.snapshots = {}
        self.first = None
        self.terminal = None
        self.outage_id = None
        self.down = self.failed = False
        self.performance = self.evaluate()
        self.band = bisect_right(system.bands, self.performance)
        self.emit("E01", count=len(self.units))
        self.schedule(self.start, "initial")
        self.schedule(self.end, "end")
        for t in snapshots:
            if not self.start <= clock(t) <= self.end:
                raise ValueError("Snapshot outside horizon")
            self.schedule(t, "snapshot")
        for i in range(len(self.units)):
            self.install(i, initial=True)
        self.set_policies()
        shocks = system.shocks(self.rng) if callable(system.shocks) else system.shocks
        for shock in shocks:
            if not shock.targets or set(shock.targets) - self.index.keys():
                raise ValueError("Shock requires known targets")
            self.schedule(shock.time, "shock", shock)
        if system.environment is not None:
            self.schedule(self.t, "environment")
        if self.log.level >= Level.STANDARD:
            self.log.system.append((self.t, self.performance, False, self.stage.name))

    @property
    def stage(self):
        return self.stages[self.stage_idx]

    def emit(self, code, **kwargs):
        return self.log.emit(self.t, self.stage.name, code, **kwargs)

    def schedule(self, when, kind, payload=None, *, future=False):
        at = clock(when)
        if at < self.t or (future and at <= self.t):
            raise ValueError(f"{kind} must advance time beyond {self.t} (resolution 1e-12)")
        if at > self.end:
            return
        if at not in self.batches:
            heapq.heappush(self.queue, at)
            self.batches[at] = defaultdict(list)
        self.batches[at][kind].append(payload)
        if self.log.level == Level.DEBUG:
            self.log.debug.append((self.t, "schedule", kind, at))

    def period(self, at):
        # First reporting interval includes the initial instant. Others are (left, right].
        return max(1, ceil(round((at - self.start) / self.cfg.period, 12)))

    def elapse(self, until):
        if self.down:
            self.totals.downtime += until - self.t
        if self.down and self.track_periods:
            for j in range(self.period(self.t), self.period(until) + 1):
                left = max(self.t, self.start + (j - 1) * self.cfg.period)
                right = min(until, self.start + j * self.cfg.period)
                self.periods[j].downtime += max(right - left, 0)
        self.t = until
        self.current = self.periods[self.period(self.t)] if self.track_periods else None

    def charge(self, u, kind, cost=0):
        for r in (u.stats, self.totals, self.current):
            if r is None:
                continue
            setattr(r, kind, getattr(r, kind) + 1)
            if kind == "failures":
                r.failure_cost += cost
            elif kind == "inspections":
                r.inspection_cost += cost
            else:
                r.maintenance_cost += cost

    def status(self):
        a = self.totals
        return Status(
            self.t,
            self.stage.name,
            a.failures,
            a.system_failures,
            a.replacements,
            a.extensions,
            a.inspections,
            a.visits,
            a.total_cost,
            self.performance,
        )

    def install(self, i, initial=False):
        u = self.units[i]
        old = u.revision
        if not initial:
            u.instance += 1
            u.age = 0
            u.installed = self.t
            u.last = u.last_time = None
        spec = u.part.life
        for j, (date, model) in enumerate(u.part.upgrades):
            if u.installed >= date:
                u.revision, spec = j, model
        u.law, u.limit = self.sampler.draw(spec, u.age, i, u.instance)
        u.original_limit = u.limit
        if self.log.level == Level.DEBUG:
            self.log.debug.append((self.t, "install", u.part.name, u.instance, u.age, u.limit))
        if not initial:
            self.plan_life(i)
        return u.revision != old

    def plan_life(self, i):
        u = self.units[i]
        old_due, old_cross = u.due, u.crossing
        u.due = u.crossing = inf
        if u.state != "up":
            return
        age = u.effective(self.t)
        if u.speed:
            u.due = clock(self.t + (u.limit - age) / u.speed)
            if u.due != old_due:
                self.schedule(u.due, "failure", i, future=True)
        if u.policy.continuous:
            target = u.policy.threshold * u.limit
            if target <= age:
                u.crossing = self.t
            elif u.speed:
                u.crossing = clock(self.t + (target - age) / u.speed)
            if u.crossing != old_cross and u.crossing != inf:
                self.schedule(u.crossing, "crossing", i)

    def set_policies(self):
        if set(self.stage.policies) - self.index.keys():
            raise ValueError("Unknown component in stage")
        self.triggers = defaultdict(set)
        for i, u in enumerate(self.units):
            p = u.policy = self.stage.policies.get(u.part.name, u.policy)
            for name in p.on_failure_of:
                self.triggers[self.index[name]].add(i)
            if p.every:
                self.schedule(self.t + p.every, "visit", (i, self.epoch), future=True)
            for date in p.at:
                if clock(date) > self.t or (self.epoch == 0 and clock(date) == self.start):
                    self.schedule(date, "visit", (i, self.epoch))
            if u.part.inspection_duration and p.continuous:
                raise ValueError(
                    "Continuous threshold monitoring requires zero inspection duration"
                )
            self.plan_life(i)
        until = self.stage.until
        if until is not None and not callable(until) and clock(until) > self.t:
            self.schedule(until, "transition", self.epoch)

    def change_stage(self, j, new=None):
        old = self.stage.name
        if new is not None:
            self.stages = new
        self.stage_idx = j
        self.epoch += 1
        parent = self.emit("E14", note=f"{old} -> {self.stage.name}")
        if self.stage.policies:
            self.emit(
                "E13",
                count=len(self.stage.policies),
                note="policy overrides",
                members=[self.target(self.index[name]) for name in self.stage.policies],
                parents=(parent,),
            )
        self.set_policies()

    def transitions(self):
        while self.stage_idx + 1 < len(self.stages):
            until = self.stage.until
            if not (until(self.status()) if callable(until) else self.t >= clock(until)):
                break
            self.change_stage(self.stage_idx + 1)
        if self.cfg.stop and self.cfg.stop(self.status()):
            self.terminal = "stop_condition"

    def working(self):
        return tuple(u.state == "up" for u in self.units)

    def evaluate(self):
        score = float(self.cfg.structure(self.working()))
        if not isfinite(score):
            raise ValueError("Non-finite system performance")
        return score

    def environment(self, model):
        for name, value in model(self.t, self.working()).items():
            i = self.index[name]
            u = self.units[i]
            if u.state != "up" or u.due == self.t:
                continue
            u.advance(self.t)
            if hasattr(value, "logsf"):
                u.limit = transfer_hazard(u.law, value, u.age, u.limit)
                u.law = value
            else:
                u.speed = positive(value, "speed", allow_zero=True)
            if self.log.level == Level.DEBUG:
                self.log.debug.append((self.t, "aging", name, u.age, u.speed, u.limit))
            self.plan_life(i)

    def assess(self, parents=()):
        """Test the topology before instant repairs. Planned outages affect availability."""
        old, was_down = self.performance, self.down
        self.performance = self.evaluate()
        lost = bool(self.cfg.failed_when(self.performance))
        failure = lost and any(u.broken for u in self.units)
        self.down = lost or any(
            u.state not in ("up", "failed") and not u.part.online for u in self.units
        )
        band = bisect_right(self.cfg.bands, self.performance)
        if failure and not self.failed:
            self.totals.system_failures += 1
            if self.track_periods:
                self.current.system_failures += 1
            if self.first is None:
                self.first = self.t
            self.outage_id = self.emit("E03", parents=parents)
            if self.totals.system_failures > self.cfg.max_failures:
                self.terminal = "failure_limit"
        elif self.failed and not failure:
            self.emit("E04", parents=(*parents, self.outage_id))
            self.outage_id = None
        elif band != self.band:
            self.emit("E05", note=f"{self.band} -> {band}", parents=parents)
        self.band, self.failed = band, failure
        if (old != self.performance or was_down != self.down) and self.log.level >= Level.STANDARD:
            self.log.system.append((self.t, self.performance, self.down, self.stage.name))
        if self.cfg.load_transfer and not self.terminal:
            self.environment(self.cfg.load_transfer)

    def target(self, i):
        u = self.units[i]
        return Member(u.part.name, u.instance, u.state, u.state, u.effective(self.t), u.limit)

    def failures(self, batch):
        """Return failure event IDs by physical position, including the cascade closure."""
        roots = defaultdict(list)
        initial = batch.get("initial")
        if initial:
            for i, u in enumerate(self.units):
                if u.part.failed:
                    roots[i]
        for i in batch.get("failure", ()):
            if self.units[i].due == self.t:
                roots[i]
        for shock in batch.get("shock", ()):
            affected = sorted(
                {
                    self.index[name]
                    for name in shock.targets
                    if self.units[self.index[name]].state == "up"
                }
            )
            if affected:
                event = self.emit(
                    "E06",
                    note=shock.label,
                    count=len(affected),
                    members=[self.target(i) for i in affected],
                )
                for i in affected:
                    roots[i].append(event)
        failed = {}
        while roots:
            members = []
            ids = []
            parents = []
            for i in sorted(roots):
                u = self.units[i]
                if u.state != "up":
                    continue
                u.advance(self.t)
                fee = u.part.cost.failure
                members.append(u.change("failed", fee))
                self.charge(u, "failures", fee)
                u.state = "failed"
                u.broken = True
                if u.pending and u.policy.next_time and u.policy.every:
                    self.schedule(self.t + u.policy.every, "visit", (i, self.epoch), future=True)
                u.pending = 0
                u.due = u.crossing = inf
                ids.append(i)
                parents.extend(roots[i])
            if not ids:
                break
            event = self.emit("E02", count=len(ids), parents=parents, members=members)
            failed.update(dict.fromkeys(ids, event))
            targets = set()
            for i in ids:
                for dest in self.cfg.cascades.get(self.units[i].part.name, ()):
                    k = self.index[dest]
                    if self.units[k].state == "up":
                        targets.add(k)
            roots = {}
            if targets:
                cascade = self.emit(
                    "E07",
                    count=len(targets),
                    parents=(event,),
                    members=[self.target(k) for k in sorted(targets)],
                )
                roots = {k: [cascade] for k in targets}
        return failed

    def inspect(self, batch, failed):
        due = set()
        for i, epoch in set(batch.get("visit", ())):
            if epoch != self.epoch:
                continue
            due.add(i)
            p = self.units[i].policy
            if p.every and not p.next_time:
                self.schedule(self.t + p.every, "visit", (i, epoch), future=True)
        crossings = {i for i in batch.get("crossing", ()) if self.units[i].crossing == self.t}
        due.update(crossings)
        for k in failed:
            due.update(self.triggers[k])
        ready = {}
        for i, ticket, policy, epoch in batch.get("read", ()):
            u = self.units[i]
            if u.pending == ticket:
                u.pending = 0
                ready[i] = (policy, epoch)
        for i in sorted(due):
            u = self.units[i]
            if u.state != "up" or u.pending or i in ready:
                if u.policy.next_time and u.policy.every and not u.pending and i not in ready:
                    self.schedule(self.t + u.policy.every, "visit", (i, self.epoch), future=True)
                continue
            if u.part.inspection_duration:
                self.ticket += 1
                u.pending = self.ticket
                self.schedule(
                    self.t + u.part.inspection_duration,
                    "read",
                    (i, self.ticket, u.policy, self.epoch),
                    future=True,
                )
            else:
                ready[i] = (u.policy, self.epoch)
        if not ready:
            return {}
        actions = {}
        self.totals.visits += 1
        if self.track_periods:
            self.current.visits += 1
        event_id = self.log.seq + 1
        for i in sorted(ready):
            p, epoch = ready[i]
            u = self.units[i]
            age = u.effective(self.t)
            true = age / u.limit
            y = p.observe(true, age, self.t, self.rng) if p.observe else true
            if p.error:
                y += p.error(self.rng, true, self.t)
            if not isfinite(y):
                raise ValueError("Non-finite measurement")
            if p.decide or p.next_time:
                reading = Reading(self.t, u.part.name, float(y), u.last)
            action = (
                p.decide(reading)
                if p.decide
                else (p.preventive if i in crossings or y >= p.threshold else "none")
            )
            check_action(action)
            u.last, u.last_time = float(y), self.t
            self.charge(u, "inspections", u.part.cost.inspection)
            if action != "none":
                actions[i] = (action, event_id)
            if self.log.level == Level.DEBUG:
                self.log.debug.append(
                    (self.t, "decision", u.part.name, true, y, p.threshold, action)
                )
            if self.log.level >= Level.DETAILED:
                self.log.observations.append(
                    Observation(
                        event_id,
                        self.t,
                        u.part.name,
                        u.instance,
                        true,
                        float(y),
                        p.threshold,
                        "extend" if isinstance(action, Extension) else action,
                    )
                )
            if p.next_time and epoch == self.epoch:
                t = p.next_time(reading, self.rng)
                if t is not None:
                    self.schedule(t, "visit", (i, epoch), future=True)
        if self.log.level == Level.NONE:
            self.log.seq += 1
            return actions
        replacements = sum(a == "replace" for a, _ in actions.values())
        self.emit(
            "E08",
            count=len(ready),
            parents=failed.values(),
            cost=sum(self.units[i].part.cost.inspection for i in ready),
            note=f"{replacements} replacements, {len(actions) - replacements} extensions",
        )
        return actions

    def work(self, actions):
        if not actions:
            return
        groups = defaultdict(list)
        for i, (action, parent) in sorted(actions.items()):
            if action == "none":
                continue
            u = self.units[i]
            u.advance(self.t)
            added = 0
            if isinstance(action, Extension):
                code, state, kind = "E11", "extending", "extensions"
                duration = u.part.repair_duration
                added = action.draw(self.rng, u.original_limit)
            else:
                state = "corrective" if u.broken else "preventive"
                code, kind = ("E10" if u.broken else "E09"), state
                duration = u.part.replacement_duration
            fee = u.part.cost.maintenance
            self.charge(u, kind, fee)
            groups[code].append((i, duration, u.change(state, fee, added), parent))
            u.state = state
            u.due = u.crossing = inf
        instant = []
        parents = []
        delayed = False
        for code, group in groups.items():
            event = self.emit(
                code, count=len(group), members=[g[2] for g in group], parents=[g[3] for g in group]
            )
            parents.append(event)
            for i, duration, member, _ in group:
                job = (i, member.added, event)
                if duration:
                    delayed = True
                    self.schedule(self.t + duration, "complete", job, future=True)
                else:
                    instant.append(job)
        if instant:
            self.complete(instant, instantaneous=True)
        elif delayed:
            self.assess(parents)

    def complete(self, jobs, instantaneous=False):
        members = []
        upgraded = []
        parents = []
        for i, added, event in jobs:
            u = self.units[i]
            parents.append(event)
            u.advance(self.t)
            members.append(u.change("up"))
            u.state = "up"
            if added:
                u.limit = (u.age if u.broken else u.limit) + added
                self.plan_life(i)
            elif self.install(i):
                upgraded.append(u.change("upgraded"))
            u.broken = False
        if not instantaneous:
            parents = [self.emit("E12", count=len(jobs), parents=parents, members=members)]
        if upgraded:
            self.emit("E15", count=len(upgraded), parents=parents, members=upgraded)
        self.assess(parents)

    def run(self):
        repeated = 0
        while self.queue and not self.terminal:
            at = heapq.heappop(self.queue)
            batch = self.batches.pop(at)
            repeated = repeated + 1 if at == self.t else 0
            if repeated > 1000:
                raise RuntimeError("Non-advancing event sequence. Check policies.")
            self.elapse(at)
            if self.log.level == Level.DEBUG:
                self.log.debug.append(
                    (self.t, "process", dict((k, len(v)) for k, v in batch.items()))
                )
            if "complete" in batch:
                self.complete(batch["complete"])
            failed = self.failures(batch)
            if failed or "initial" in batch:
                self.assess(failed.values())
            if not self.terminal:
                previous_visits = self.totals.visits
                actions = self.inspect(batch, failed)
                actions.update(
                    {i: (self.units[i].policy.corrective, parent) for i, parent in failed.items()}
                )
                self.work(actions)
                if "environment" in batch:
                    self.environment(self.cfg.environment)
                    self.schedule(self.t + self.cfg.environment_step, "environment", future=True)
                if (
                    failed
                    or actions
                    or previous_visits != self.totals.visits
                    or "complete" in batch
                    or "environment" in batch
                    or "initial" in batch
                    or self.epoch in batch.get("transition", ())
                ):
                    self.transitions()
            if "snapshot" in batch and not self.terminal:
                if self.t in self.batches:
                    self.schedule(self.t, "snapshot")
                else:
                    self.snapshots[self.t] = Snapshot(self)
        return self.finish()

    def finish(self):
        if self.terminal:
            self.emit("E16", note=self.terminal)
        self.emit("E17", note=self.terminal or "horizon")
        elapsed = self.t - self.start
        data = self.totals.as_dict()
        data.update(
            seed=self.seed,
            start_time=self.start,
            end_time=self.t,
            time_unit=self.cfg.time_unit,
            termination_reason=self.terminal or "horizon",
            first_failure_time=self.first,
            censored=self.first is None,
            stage=self.stage.name,
            uptime=elapsed - self.totals.downtime,
            availability=1 - self.totals.downtime / elapsed if elapsed else None,
            performance=self.performance,
            operating=not self.down,
        )
        components = {}
        for u in self.units:
            if self.component_ids is not None and u.part.name not in self.component_ids:
                continue
            u.advance(self.t)
            components[u.part.name] = dict(
                u.stats.as_dict(),
                instance=u.instance,
                installed=u.installed,
                state=u.state,
                age=u.age,
                limit=u.limit,
                remaining=max(0.0, u.limit - u.age) if not u.broken else 0.0,
                last_inspection=u.last_time,
                last_measurement=u.last,
            )
        periods = {}
        if self.track_periods:
            last = self.period(self.t)
            ids = range(1, last + 1) if self.period_ids is None else self.period_ids
            periods = {j: self.periods[j].as_dict() for j in ids if j <= last}
        return Result(
            data,
            components,
            periods,
            self.log.events,
            self.log.observations,
            self.log.system,
            self.snapshots,
            self.log.debug,
        )
