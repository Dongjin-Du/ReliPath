"""Logging is a projection of the physical run. It never schedules events or makes draws."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum


class Level(IntEnum):
    NONE = 0
    CRITICAL = 1
    STANDARD = 2
    DETAILED = 3
    DEBUG = 4


CODES = {
    "E01": "start",
    "E02": "component failure",
    "E03": "system failure",
    "E04": "recovery",
    "E05": "performance band change",
    "E06": "common cause",
    "E07": "cascade",
    "E08": "inspection",
    "E09": "preventive replacement",
    "E10": "corrective replacement",
    "E11": "life extension",
    "E12": "work completed",
    "E13": "policy change",
    "E14": "stage change",
    "E15": "upgrade installed",
    "E16": "early stop",
    "E17": "end",
}
CRITICAL = {"E03", "E04", "E06", "E07", "E16", "E17"}


@dataclass(frozen=True, slots=True)
class Member:
    name: str
    instance: int
    before: str
    after: str
    age: float
    limit: float
    cost: float = 0
    added: float = 0


@dataclass(frozen=True, slots=True)
class Event:
    id: int
    time: float
    stage: str
    code: str
    count: int
    note: str
    cost: float
    parents: tuple[int, ...] = field(repr=False)
    members: tuple[Member, ...] = field(repr=False)

    @property
    def label(self):
        return CODES[self.code]


@dataclass(frozen=True, slots=True)
class Observation:
    event_id: int
    time: float
    component: str
    instance: int
    true_fraction: float
    measured: float
    threshold: float
    action: str


@dataclass
class Totals:
    failures: int = 0
    inspections: int = 0
    preventive: int = 0
    corrective: int = 0
    extensions: int = 0
    failure_cost: float = 0
    maintenance_cost: float = 0
    inspection_cost: float = 0
    downtime: float = 0

    @property
    def replacements(self):
        return self.preventive + self.corrective

    @property
    def total_cost(self):
        return self.failure_cost + self.maintenance_cost + self.inspection_cost

    def as_dict(self):
        # All counters are scalar. Copying them needs no recursive deepcopy.
        return dict(vars(self), replacements=self.replacements, total_cost=self.total_cost)


@dataclass
class Aggregate(Totals):
    system_failures: int = 0
    visits: int = 0


@dataclass(frozen=True)
class Result:
    summary: dict
    components: dict
    periods: dict
    events: list[Event]
    inspections: list[Observation]
    system_history: list
    snapshots: dict
    debug: list

    def __repr__(self):
        return (
            f"Result(components={len(self.components)}, events={len(self.events)}, "
            f"observations={len(self.inspections)}, summary={self.summary!r})"
        )

    def timeline(self, *, codes=None, start=None, end=None, limit=25):
        """Preview selected batches without rendering their member lists."""
        if not isinstance(limit, int) or limit < 1:
            raise ValueError("limit must be a positive integer")
        if isinstance(codes, str):
            codes = {codes}
        lines = ["ID      Time       Code  Event                       Count   Cost"]
        for e in self.events:
            if codes is not None and e.code not in codes:
                continue
            if (start is not None and e.time < start) or (end is not None and e.time > end):
                continue
            if len(lines) > limit:
                lines.append("... (narrow the time range or increase limit)")
                break
            note = e.note if len(e.note) <= 60 else e.note[:57] + "..."
            lines.append(
                f"{e.id:<7} {e.time:<10g} {e.code}   {e.label:<27} {e.count:>5}   {e.cost:g}  {note}".rstrip()
            )
        return "\n".join(lines)

    def actions_for(self, event_id):
        """Return action batches directly triggered by the given event."""
        return tuple(
            e for e in self.events if event_id in e.parents and e.code in ("E09", "E10", "E11")
        )

    def details(self, event_id):
        event = next((e for e in self.events if e.id == event_id), None)
        if event is None:
            raise KeyError(event_id)
        if event.code == "E08":
            return tuple(r for r in self.inspections if r.event_id == event_id)
        return event.members


@dataclass
class Log:
    level: Level
    seq: int = 0
    events: list = field(default_factory=list)
    observations: list = field(default_factory=list)
    system: list = field(default_factory=list)
    debug: list = field(default_factory=list)

    def emit(self, time, stage, code, *, count=1, note="", parents=(), members=(), cost=None):
        self.seq += 1
        if self.level >= Level.STANDARD or (self.level == Level.CRITICAL and code in CRITICAL):
            self.events.append(
                Event(
                    self.seq,
                    time,
                    stage,
                    code,
                    count,
                    note,
                    sum(m.cost for m in members) if cost is None else cost,
                    tuple(dict.fromkeys(p for p in parents if p)),
                    tuple(members),
                )
            )
        return self.seq
