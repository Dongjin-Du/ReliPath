"""Contract tests for the local visual editor and drill-down from distributions."""

import json
from importlib.resources import files
from itertools import product

import numpy as np
import pytest

from reliability_core.inputs import load_excel, prepare, template_bytes
from reliability_core.inputs.jobs import Jobs
from reliability_core.inputs.web import _process


@pytest.fixture
def pump():
    path = files("reliability_core.inputs").joinpath("assets", "pump-station.json")
    return json.loads(path.read_text(encoding="utf-8"))


def post(route, obj, jobs=None):
    return _process("/" + route, json.dumps(obj).encode(), jobs)


def test_diagram_truth_table_and_layout(pump):
    original = prepare(pump)
    for f, a, b, v in product((False, True), repeat=4):
        assert original.system.structure([f, a, b, v]) == (f and (a or b) and v)
    pump["layout"]["P2"].update(x=-150, y=350, label="Pump 2")
    edited = prepare(pump)
    assert original.run().summary == edited.run().summary
    assert edited.spec["layout"] == pump["layout"]
    pump["layout"]["P2"]["x"] = 1e20
    with pytest.raises(ValueError, match="bounds"):
        prepare(pump)


def test_disconnected_branch_and_wrong_gate(pump):
    pump["links"][1]["id"] = "P2"
    with pytest.raises(ValueError, match="connection"):
        prepare(pump)
    pump["links"].pop(1)
    with pytest.raises(ValueError, match="P1"):
        prepare(pump)


def test_bilingual_workbooks():
    english = load_excel(template_bytes("en"))
    chinese = load_excel(template_bytes())
    assert english.pop("system")["time_unit"] == "year"
    assert chinese.pop("system")["time_unit"] == "年"
    assert english == chinese
    assert prepare(load_excel(template_bytes("en"))).run().summary["total_cost"] == 8500


@pytest.mark.parametrize("family", ["fixed", "weibull", "normal", "empirical", "fit", "kde"])
def test_curve(family):
    raw = {
        "defaults": {"family": family, "p1": 2, "p2": 3, "sample": "s"},
        "samples": [{"sample": "s", "time": t, "failed": 1} for t in (3, 2, 5, 8)],
    }
    result = post("curve", raw)
    assert result["x"][0] == 0 and result["y"][0] == 1
    assert np.all(np.diff(result["x"]) >= 0)
    assert np.all(np.diff(result["y"]) <= 1e-12)
    if family == "fixed":
        assert result["y"] == [1, 1, 0, 0, 0]
    if family == "fit":
        assert result["winner"]["family"]


def test_replay_matches_submitted_batch_and_bins(pump):
    pump["system"].update(runs=48, level="NONE")
    jobs = Jobs()
    key = {"id": post("batch", {"project": pump, "workers": 1}, jobs)["id"]}
    jobs.thread.join(timeout=30)
    status = jobs.status()
    assert status["state"] == "done", status.get("error")
    stats = status["statistics"]
    assert status["trend"][-1] == [48, stats["risk"]["probability"]]
    records = jobs.fetch(key["id"]).records
    pump["defaults"]["failure_cost"] = 99
    saved = post("batch/project", key, jobs)
    assert saved["defaults"]["failure_cost"] == 10000
    assert prepare(saved).run().summary["total_cost"] == records[0]["total_cost"]
    for metric in ("total_cost", "failures", "first_failure_time", "inspections"):
        values = stats["metrics"][metric]
        counts = (
            values["histogram"]["counts"]
            if "histogram" in values
            else [v["count"] for v in values["frequencies"]]
        )
        ids = []
        for i, n in enumerate(counts):
            for offset in range(0, max(n, 1), 20):
                page = post("batch/paths", dict(key, metric=metric, bin=i, offset=offset), jobs)
                assert page["total"] == n
                assert len(page["items"]) == min(n - offset, 20)
                ids.extend(item["run_id"] for item in page["items"])
        assert sorted(ids) == [r["run_id"] for r in records if r[metric] is not None]
    trace = post("batch/replay", dict(key, run_id=2), jobs)
    assert trace["summary"]["seed"] == records[1]["seed"]
    assert trace["summary"]["total_cost"] == records[1]["total_cost"]
    events = trace["events"]
    assert any(e["observations"] for e in events)
    assert [e["time"] for e in events] == sorted(e["time"] for e in events)
    assert sum(e["cost"] for e in events) == records[1]["total_cost"]
    for bad in (0, -1, True, 49):
        with pytest.raises(ValueError, match="path ID"):
            post("batch/replay", dict(key, run_id=bad), jobs)
    post("batch/clear", key, jobs)
    with pytest.raises(ValueError, match="unavailable"):
        post("batch/project", key, jobs)
