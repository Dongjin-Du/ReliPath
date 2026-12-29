"""Read-only projections for the interactive editor, never a second simulation model."""

from dataclasses import asdict, replace
from math import isfinite

import numpy as np
from scipy.special import ndtr

from ..lifetime import Empirical
from .contract import parse
from .fitting import LogKDE
from .preprocess import _Lifetimes


def survival(payload):
    """Plot the as-new survival law, conditional on a positive lifetime."""
    data = parse(payload)
    report = {"fits": {}, "warnings": []}
    life = _Lifetimes(data["samples"], report).get(data["defaults"])
    if isinstance(life, (float, Empirical)):
        values = np.array([life] if isinstance(life, float) else life.values)
        points = np.unique(values)
        if len(points) > 300:
            points = points[np.linspace(0, len(points) - 1, 300, dtype=int)]
        x = np.r_[0, points, values[-1] * 1.08]
        y = 1 - np.searchsorted(values, x, side="right") / len(values)
        x, y = np.repeat(x, 2)[1:], np.repeat(y, 2)[:-1]
    elif isinstance(life, LogKDE):
        x = np.linspace(0, life.conditional(0, 0.995), 101)
        y = np.r_[1.0, [ndtr((life.centers - np.log(v)) / life.width).mean() for v in x[1:]]]
    else:
        sf0 = life.sf(0)
        x = np.linspace(0, life.isf(sf0 * 0.005), 101)
        y = life.sf(x) / sf0
    if not np.isfinite(x).all() or not np.isfinite(y).all() or x[-1] <= 0:
        raise ValueError("Lifetime curve exceeds numerical precision")
    winner = next((fit["ranking"][0] for fit in report["fits"].values()), None)
    return {"x": x.tolist(), "y": y.tolist(), "winner": winner}


def select_paths(jobs, payload):
    """Use the server's exact histogram edges, never the rounded labels on screen."""
    status = jobs.status()
    batch = jobs.fetch(payload.get("id"))
    if not batch or status.get("id") != payload.get("id"):
        raise ValueError("Batch unavailable")
    key, index, offset = (payload.get(k) for k in ("metric", "bin", "offset"))
    if not isinstance(key, str) or key not in batch.metrics:
        raise ValueError("Unknown metric")
    if type(index) is not int or index < 0 or type(offset) is not int or offset < 0:
        raise ValueError("Invalid bin or offset")
    stat = status["statistics"]["metrics"][key]
    if "histogram" in stat:
        edges = stat["histogram"]["edges"]
        if index >= len(edges) - 1:
            raise ValueError("Invalid bin")
        low, high = edges[index : index + 2]
        last = index == len(edges) - 2

        def matches(v):
            return v is not None and low <= v and (v <= high if last else v < high)
    else:
        if index >= len(stat.get("frequencies", [])):
            raise ValueError("Invalid bin")
        value = stat["frequencies"][index]["value"]

        def matches(v):
            return v == value

    hits, items = 0, []
    for row in batch.records:
        if matches(row[key]):
            if offset <= hits < offset + 20:
                items.append(dict(run_id=row["run_id"], value=row[key], seed=row["seed"]))
            hits += 1
    return dict(id=payload["id"], items=items, total=hits)


def trace(project, simulate_preview, *, run_id=None):
    # Replay with observations even when the original path was recorded at NONE.
    plan = replace(project.plan, level="DETAILED", snapshots=())
    result = simulate_preview(replace(project, plan=plan))
    # Bound the serialized trace. Reject rather than silently dropping later events.
    if len(result.events) + len(result.inspections) > 25000:
        raise ValueError("Replay exceeds 25,000 entries. Use the Python API.")
    observations = {}
    for obs in result.inspections:
        observations.setdefault(obs.event_id, []).append(asdict(obs))
    events = []
    for item in result.events:
        row = asdict(item)
        for member in row["members"]:
            if not isfinite(member["limit"]):
                member["limit"] = None
        row["observations"] = observations.get(item.id, [])
        events.append(row)
    return dict(run_id=run_id, project=project.spec, summary=result.summary, events=events)


def replay(jobs, payload, runner):
    batch = jobs.fetch(payload.get("id"))
    run_id = payload.get("run_id")
    if not batch or type(run_id) is not int or not 1 <= run_id <= len(batch.records):
        raise ValueError("Invalid batch or path ID")
    seed = batch.records[run_id - 1]["seed"]
    project = replace(batch.project, plan=replace(batch.project.plan, seed=seed))
    return trace(project, runner, run_id=run_id)
