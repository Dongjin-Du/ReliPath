"""Parity with the single-run engine, replay, statistics, export and local batch API."""

from __future__ import annotations

import csv
import io
import json
import math
from concurrent.futures import CancelledError
from dataclasses import replace
from http.client import HTTPConnection
from time import monotonic, sleep

import numpy as np
import pytest
from scipy.stats import beta

from reliability_core import Outputs, execute, summarize
from reliability_core.inputs import example, launch, prepare
from reliability_core.outputs import COMPONENT, PERIOD, SUMMARY
from reliability_core.postprocess import describe


def project(**changes):
    return prepare(
        {
            "system": {"n": 2, "end": 8, "runs": 11, "seed": 105, **changes},
            "defaults": {
                "family": "weibull",
                "p1": 2.3,
                "p2": 4,
                "every": 2,
                "threshold": 0.8,
                "noise": 0.03,
                "age": 1,
                "replacement_duration": 0.1,
                "inspection_cost": 10,
                "maintenance_cost": 25,
                "failure_cost": 100,
            },
        }
    )


def test_rows_and_replay_and_csv(tmp_path):
    p = project(level="DETAILED", snapshots="3")
    out = Outputs(
        summary=["failures", "total_cost"],
        components=["state", "age"],
        component_ids=["P2"],
        periods=["total_cost"],
        period_ids=[1, 4],
    )
    batch = p.run_many(outputs=out)
    assert len(batch.records) == 11
    assert len({id(r) for r in batch.records}) == 11
    assert len({r["seed"] for r in batch.records}) == 11
    assert batch.records[0]["seed"] == 105
    assert batch.replay(1).events == p.run().events
    for i, row in enumerate(batch.records, 1):
        path = batch.replay(i)
        assert 3 in path.snapshots and path.events
        assert row["run_id"] == i
        assert row["failures"] == path.summary["failures"]
        assert row["component[P2].age"] == path.components["P2"]["age"]
        assert row["period[4].total_cost"] == path.periods[4]["total_cost"]
        assert "inspections" not in row and "component[P1].age" not in row
    path = batch.to_csv(tmp_path / "results.csv")
    with path.open(encoding="utf-8-sig", newline="") as f:
        records = list(csv.DictReader(f))
    assert len(records) == len(batch.records)
    assert [int(r["seed"]) for r in records] == [r["seed"] for r in batch.records]
    with pytest.raises(ValueError):
        batch.replay(0)


def test_parallel_is_ordered_and_seed_prefix_stable():
    p = project()
    progress = []
    a = execute(p, runs=24, workers=2, chunk_size=3, progress=lambda n, m: progress.append((n, m)))
    b = p.run_many(runs=30, workers=1)
    assert a.records == b.records[:24]
    assert progress == sorted(progress) and progress[0] == (0, 24) and progress[-1] == (24, 24)
    assert a.workers == 2 and b.workers == 1
    assert a.records == p.run_many(runs=24, workers=1, optimized=False).records


@pytest.mark.parametrize(
    ("family", "p1", "p2"),
    [
        ("weibull", 1.92, 8.5),
        ("gamma", 2.0, 3.0),
        ("exponential", 0.2, None),
        ("normal", 5.0, 2.0),
        ("lognormal", 1.7, 0.8),
        ("fatigue", 0.55, 6.0),
        ("fixed", 5.0, None),
        ("empirical", None, None),
        ("kde", None, None),
        ("fit", None, None),
    ],
)
def test_projection_matches_full_paths(family, p1, p2):
    d = example()
    d["system"].update(end=16, runs=13, level="DEBUG")
    d["defaults"].update(family=family, p1=p1, p2=p2, age=1.53)
    if family in ("empirical", "kde"):
        d["samples"] = [r for r in d["samples"] if r["failed"]]
    d["links"] = [
        dict(kind="shock", source=5, target="storm", id="P1"),
        dict(kind="cascade", source="P1", id="P3"),
    ]
    d["stages"] = [
        dict(name="start", until="time", value=9),
        dict(name="stop", every=0, corrective="none"),
    ]
    p = prepare(d)
    options = Outputs(summary=SUMMARY, components=COMPONENT, periods=PERIOD)
    full = p.run_many(outputs=options, optimized=False, workers=1)
    fast = p.run_many(outputs=options, workers=1)
    assert full.records == fast.records
    projected = p.run_many(outputs=SUMMARY, workers=1)
    for row, complete in zip(projected.records, full.records, strict=True):
        assert row == {key: complete[key] for key in row}


def test_extra_metric_and_custom_sampler():
    p = project()

    def same_rank(seed, generation, n):
        return np.full(n, np.random.default_rng([seed, generation]).random())

    p = replace(p, system=replace(p.system, dependence=same_rank))
    a = p.run_many(outputs=[], extra={"event_count": lambda r: len(r.events)}, workers=2)
    assert all(row["event_count"] == len(a.replay(row["run_id"]).events) for row in a.records)
    assert set(a.statistics()["metrics"]) == {"event_count"}
    with pytest.raises(RuntimeError, match="路径 1"):
        p.run_many(extra={"bad": lambda r: [4, 2]}, workers=1)


def test_censoring_missing_periods_and_single_observation():
    s = {"system": dict(n=1, end=8, max_failures=0), "defaults": dict(family="fixed", p1=2)}
    p = prepare(s)
    out = Outputs(summary=["stage", "first_failure_time", "total_cost"], periods=["failures"])
    b = p.run_many(outputs=out)
    row = b.records[0]
    assert row["period[1].failures"] == 0 and row["period[2].failures"] == 1
    assert row["period[3].failures"] is None
    assert b.statistics()["metrics"]["period[3].failures"] == dict(n=0, missing=1, kind="empty")
    assert b.statistics()["metrics"]["total_cost"]["std"] is None
    assert b.statistics()["risk"]["upper"] == 1.0
    assert b.statistics()["risk"]["early"] == 1
    assert b.statistics()["metrics"]["stage"]["frequencies"] == [
        dict(value="base", count=1, fraction=1.0)
    ]
    assert b"\xef\xbb\xbf" == next(b.csv_chunks())[:3]


def test_unresolved_outcome_withholds_probability():
    p = project()
    p = replace(p, system=replace(p.system, stop=lambda status: True))
    risk = p.run_many().statistics()["risk"]
    assert risk["unknown"] == 11 and risk["probability"] is None and risk["upper"] is None


def test_exact_bounds_and_zero_target():
    p = prepare(
        {
            "system": {"n": 1, "end": 50, "target": 0.1, "seed": 20},
            "defaults": {"family": "fixed", "p1": 70},
        }
    )
    b = p.run_many()
    risk = summarize(b)["risk"]
    assert risk["hits"] == 0 and risk["upper"] == pytest.approx(1 - 0.05 ** (1 / p.plan.runs))
    assert (
        risk["below_target"]
        and not p.run_many(runs=p.plan.runs - 1).statistics()["risk"]["below_target"]
    )
    assert b.statistics()["metrics"]["first_failure_time"]["n"] == 0
    s = project(end=3, mode="constant", rho=0.25).run_many(runs=200).statistics(confidence=0.9)
    k = s["risk"]["hits"]
    assert 0 < k < 200
    assert s["risk"]["upper"] == pytest.approx(beta.ppf(0.9, k + 1, 200 - k))
    assert s["metrics"]["first_failure_time"]["n"] == k


def test_descriptive_statistics():
    stats = describe([0, 1, 2, None])
    assert stats["n"] == 3 and stats["missing"] == 1
    assert stats["mean"] == stats["median"] == stats["std"] == 1
    assert stats["se"] == pytest.approx(1 / math.sqrt(3))
    assert stats["p05"] == pytest.approx(0.1) and stats["p95"] == pytest.approx(1.9)
    assert sum(v["count"] for v in stats["frequencies"]) == 3
    hist = describe([0.0, 0.5, 0.9, 1.0])["histogram"]
    assert hist["counts"] == [1, 3]
    assert describe([True, False, True])["frequencies"][1]["count"] == 2


def test_csv_formula_safety_preserves_memory():
    p = project()
    p = replace(p, system=replace(p.system, stages=(replace(p.system.stages[0], name="=2+3"),)))
    b = p.run_many(outputs=["stage"])
    assert b.records[0]["stage"] == "=2+3"
    assert "'=2+3" in next(b.csv_chunks()).decode("utf-8-sig")


@pytest.mark.parametrize(
    "options",
    [
        {"outputs": []},
        {"outputs": ["missing"]},
        {"outputs": "total_cost"},
        {"workers": 0},
        {"runs": 0},
        {"outputs": Outputs(components=["age"], component_ids=["missing"])},
        {"outputs": Outputs(periods=["failures"], period_ids=[0])},
        {"outputs": ["failures", "failures"]},
        {"extra": {"seed": lambda r: 1}},
    ],
)
def test_invalid_selection(options):
    with pytest.raises(ValueError):
        project().run_many(**options)


def test_cancellation_has_no_partial_statistics():
    progress = []
    with pytest.raises(CancelledError):
        project().run_many(
            workers=1,
            progress=lambda n, m: progress.append(n),
            cancelled=lambda: len(progress) >= 4,
        )
    assert progress == [0, 1, 2, 3]


def test_workbench_job_and_csv():
    server = launch(open_browser=False)

    def request(path="/batch", payload=None, status=200):
        client = HTTPConnection("127.0.0.1", server.server_port, timeout=15)
        try:
            client.request(
                "GET" if payload is None else "POST",
                path,
                body=None if payload is None else json.dumps(payload),
                headers={"Content-Type": "application/json"},
            )
            response = client.getresponse()
            raw = response.read()
            assert response.status == status, raw[:300]
            return json.loads(raw) if "json" in response.getheader("Content-Type") else raw
        finally:
            client.close()

    try:
        assert request()["state"] == "empty"
        spec = example()
        spec["system"].update(runs=23)
        payload = dict(project=spec, outputs=dict(summary=["total_cost", "failures"]), workers=1)
        info = request(payload=payload)
        end = monotonic() + 10
        while info["state"] == "running" and monotonic() < end:
            sleep(0.025)
            info = request()
        assert info["state"] == "done" and info["completed"] == 23
        assert len(server.batch.records) == 23
        assert "records" not in info
        expected = prepare(spec).run_many(outputs=["total_cost", "failures"], workers=1)
        assert expected.statistics() == info["statistics"]
        key = info["id"]
        request(payload=payload, status=400)
        raw = request(f"/batch/{key}/raw.csv")
        assert raw == b"".join(expected.csv_chunks())
        assert len(list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))) == 23
        assert request("/batch/clear", dict(id=key))["state"] == "empty"
        assert server.batch is None
        request(f"/batch/{key}/raw.csv", status=404)
        request(payload=dict(payload, outputs={"summary": ["missing"]}), status=400)
        spec["system"]["runs"] = 1000000
        request(payload=payload, status=400)
    finally:
        server.close()
