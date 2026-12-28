"""Contract, survival statistics and end-to-end entry-point equivalence."""

import json
import math
from http.client import HTTPConnection
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pytest
from scipy.spatial.distance import jensenshannon

from reliability_core.inputs import (
    compare_lifetimes,
    example,
    launch,
    load_excel,
    pair_table,
    prepare,
    template_bytes,
    zero_event_runs,
)


def fixed(n=2, **options):
    return {
        "system": {"n": n, "seed": 11, "end": 10, **options},
        "defaults": {"family": "fixed", "p1": 4},
    }


def test_no_mutation_no_draw_and_save_replay():
    spec = fixed()
    del spec["system"]["seed"]
    p = prepare(spec)
    assert "components" not in spec and "seed" not in spec["system"]
    assert p.report["order"] == ["P1", "P2"]
    assert p.plan.runs == 1 and p.matrix is None
    assert prepare(json.loads(json.dumps(p.spec))).run().events == p.run().events
    assert p.run(seed=3).summary["seed"] == 3
    assert p.run().summary["failures"] == 4


def test_censoring_ties_tail_and_true_divergence():
    fit = compare_lifetimes([1, 1, 2, 4, 5], [1, 0, 1, 1, 0], candidates=["exponential"])
    assert fit["edges"] == [1, 2, 4]
    # First drop 1/5. At risk at the second failure: 3, at the third: 2.
    assert fit["observed"] == pytest.approx([0.2, 0.8 / 3, 0.8 / 3, 0.8 / 3])
    row = fit["ranking"][0]
    assert row["parameters"]["p1"] == pytest.approx(3 / 13)
    assert row["mass"][-1] == pytest.approx(math.exp(-4 * 3 / 13))
    assert row["js"] == pytest.approx(jensenshannon(fit["observed"], row["mass"], base=2) ** 2)


def test_candidate_selection_is_replayable():
    x = [3, 4, 5, 9, 11, 13, 17, 18, 26, 31, 32]
    fit = compare_lifetimes(x, bins=4)
    assert len(fit["edges"]) == 4
    assert sum(fit["observed"]) == pytest.approx(1)
    ranks = fit["ranking"]
    assert len(ranks) == 5 and not fit["skipped"]
    assert all(sum(row["mass"]) == pytest.approx(1) for row in ranks)
    assert ranks == sorted(ranks, key=lambda row: row["js"])
    for row in ranks:
        p = prepare(
            {
                "system": {"n": 1, "end": 10},
                "defaults": {"family": row["family"], **row["parameters"]},
            }
        )
        assert p.system.components[0].life.sf(32) == pytest.approx(row["mass"][-1])


@pytest.mark.parametrize(
    "times,flags",
    [
        ([1, 2, 3], [1, 1]),
        ([1, 1, 1], None),
        ([1, 2, 3], [0, 0, 1]),
        ([1, 2, 3], [1, 1, 2]),
        ([1, 2, 0], None),
        ([1, 2, float("inf")], None),
        ([[1, 2, 3]], None),
    ],
)
def test_bad_samples(times, flags):
    with pytest.raises(ValueError):
        compare_lifetimes(times, flags)


@pytest.mark.parametrize("method", ["empirical", "kde"])
def test_complete_data_only(method):
    d = example()
    d["defaults"]["family"] = method
    with pytest.raises(ValueError, match="右删失"):
        prepare(d)
    d["samples"] = [r for r in d["samples"] if r["failed"]]
    d["defaults"]["age"] = 20
    p = prepare(d)
    law = p.system.components[0].life
    assert law is p.system.components[-1].life
    assert 20 < law.conditional(20, 0.01) <= law.conditional(20, 0.9)
    assert p.run().summary["end_time"] == 30


def test_group_then_instance_then_stage():
    s = fixed(3, snapshots=[2, 4])
    s.update(
        components=[dict(id=c, group="G") for c in "ABC"],
        overrides=[
            dict(scope="component", id="B", field="every", value=0),
            dict(scope="group", id="G", field="every", value=1),
        ],
        stages=[
            dict(name="funded", until="inspections", value=4),
            dict(name="off", every=0, corrective="none"),
        ],
    )
    p = prepare(s)
    assert [c.policy.every for c in p.system.components] == [1, None, 1]
    result = p.run()
    assert result.summary["stage"] == "off"
    assert result.summary["inspections"] == 4
    assert result.summary["replacements"] == 0
    assert result.summary["first_failure_time"] == 4
    assert set(result.snapshots) == {2, 4}


def test_extension_and_budget():
    s = fixed(1)
    s["defaults"].update(
        every=2,
        threshold=0.5,
        preventive="relative",
        extension=0.5,
        maintenance_cost=20,
        inspection_cost=2,
    )
    s["stages"] = [
        dict(name="work", until="cost", value=22),
        dict(name="off", every=0, corrective="none"),
    ]
    summary = prepare(s).run().summary
    assert summary["first_failure_time"] == 6
    assert summary["extensions"] == 1 and summary["total_cost"] == 22


def test_shock_and_cascade_are_not_correlation():
    s = fixed(3, topology="parallel", max_failures=0)
    s["links"] = [dict(kind="shock", source=2, target="flood", id=p) for p in ("P1", "P2")]
    s["links"].append(dict(kind="cascade", source="P2", id="P3"))
    p = prepare(s)
    assert p.matrix is None and len(p.system.shocks) == 1
    result = p.run().summary
    assert result["end_time"] == 2 and result["system_failures"] == 1
    assert result["failures"] == 3 and not result["replacements"]


def test_network_cut_and_k():
    s = fixed(2, topology="network", source="L", sink="R")
    s["links"] = [
        dict(kind="edge", source="L", target="M", id="P1"),
        dict(kind="edge", source="M", target="R", id="P2"),
    ]
    assert not prepare(s).system.structure([True, False])
    s["system"]["topology"] = "cuts"
    s["links"] = [dict(kind="cut", source="A", id=i) for i in ("P1", "P2")]
    assert prepare(s).system.structure([True, False])
    assert not prepare(s).system.structure([False, False])
    assert prepare(fixed(3, topology="k_of_n", k=2)).system.structure([True, False, True])


@pytest.mark.parametrize("kind", ["spearman", "kendall", "latent"])
def test_paired_matrix_constant_and_callable(kind):
    d = fixed(mode="pairs", kind=kind)
    d["defaults"] = {"family": "weibull", "p1": 2, "p2": 4}
    d["components"] = [dict(id="east", x=0), dict(id="west", x=1)]
    d["pairs"] = pair_table(d["components"], lambda a, b: 0.5 ** abs(a["x"] - b["x"]))
    base = prepare(d)
    assert base.matrix.tolist() == [[1, 0.5], [0.5, 1]]
    del d["pairs"]
    d["system"]["mode"] = "matrix"
    assert prepare(dict(d, matrix=base.matrix)).run().events == base.run().events
    d["system"].update(mode="constant", rho=0.5)
    assert np.array_equal(prepare(d).matrix, base.matrix)
    d["system"]["mode"] = "spatial"
    assert prepare(d, kernel=lambda r: 0.5**r).run().summary == base.run().summary
    d["system"]["mode"] = "custom"
    assert prepare(d, dependence=base.system.dependence).run().events == base.run().events
    with pytest.raises(ValueError, match="uniforms"):
        prepare(d, dependence=lambda seed, g, n: [1.0, 0.5]).run()


def test_bad_pairs():
    s = fixed(3, mode="pairs")
    s["pairs"] = [dict(left="P1", right="P2", rho=0.9), dict(left="P1", right="P3", rho=0.9)]
    with pytest.raises(ValueError, match="半正定"):
        prepare(s)
    s["pairs"][1] = dict(left="P2", right="P1", rho=0.9)
    with pytest.raises(ValueError, match="重复"):
        prepare(s)
    s["pairs"][1]["right"] = "missing"
    with pytest.raises(ValueError, match="未知位置"):
        prepare(s)


@pytest.mark.parametrize(
    "change",
    [
        {"other": 0},
        {"components": [{"id": "x"}]},
        {"components": [{"id": "x"}, {"id": "x"}]},
        {"matrix": [[1]]},
        {"system": {"end": "nan", "n": 1}},
        {"system": {"n": 2.5, "end": 1}},
        {"defaults": {"family": "fixed", "p1": 1, "age": 1}},
        {"defaults": {"family": "normal", "p1": 4, "p2": 0}},
        {"defaults": {"family": "fixed", "p1": 3, "every": 1, "at": "0,2"}},
        {"defaults": {"family": "fixed", "p1": 3, "on_failure_of": "P9"}},
        {"defaults": {"family": "fixed", "p1": 3, "noise": -1}},
        {"system": {"n": 2, "end": 2, "mode": "custom"}},
        {"stages": [{"name": "last", "until": "time", "value": 1}]},
        {"links": [{"kind": "cascade", "source": "P3", "id": "P1"}]},
        {"overrides": [{"scope": "component", "id": "P1", "field": "p1", "value": 1}] * 2},
    ],
)
def test_reject_invalid_projects(change):
    with pytest.raises(ValueError):
        prepare(fixed() | change)


def test_plan_strict_bound():
    assert zero_event_runs(0.5, 0.75) == 3
    assert zero_event_runs(1e-4) == 29956
    p = prepare(fixed(runs=10, target=1e-4))
    assert p.plan.runs == 29956 and p.report["warnings"]
    with pytest.raises(ValueError):
        zero_event_runs(0)


def test_workbook_reader(tmp_path):
    path = tmp_path / "test.xlsx"
    path.write_bytes(template_bytes())
    assert load_excel(path) == example()
    with pytest.raises(ValueError):
        load_excel(b"invalid")
    # Feed the reader a tiny invalid XML fixture with a formula, never execute it.
    from reliability_core.inputs.excel import _rows

    with ZipFile(BytesIO(template_bytes())) as book:

        class Fake:
            def read(self, _):
                return b'<worksheet><sheetData><row><c r="B5"><f>1+2</f></c></row></sheetData></worksheet>'

        assert book.testzip() is None
        with pytest.raises(ValueError, match="B5"):
            _rows(Fake(), {"test": "fake"}, [], "test")


def test_browser_workbook_api_same_path():
    server = launch(open_browser=False)

    def request(path, raw=None, content_type="application/json", status=200, **headers):
        client = HTTPConnection("127.0.0.1", server.server_port, timeout=15)
        try:
            client.request(
                "GET" if raw is None else "POST",
                path,
                body=raw,
                headers={"Content-Type": content_type, **headers},
            )
            response = client.getresponse()
            assert response.status == status
            return response.read()
        finally:
            client.close()

    try:
        assert b"app.js" in request("/")
        manual = request("/guide")
        assert "relipath · 工程师快速入门".encode() in manual
        assert b"relipath" in request("/") and b'nonce="' in manual
        assert b'id="full-en"' in manual and b'id="full-zh-CN"' in manual
        assert b"policy-A.json" in manual and b"policy-B.json" in manual
        assert request("/guide") != manual
        assert json.loads(request("/schema"))["example"] == example()
        workbook = request("/template.xlsx")
        assert workbook == template_bytes()
        project = json.loads(request("/import", workbook, "application/octet-stream"))
        assert project == example()
        data = json.dumps(project).encode()
        preview = json.loads(request("/prepare", data))
        run = json.loads(request("/run", data))
        direct = prepare(example())
        assert preview["report"] == run["report"] == json.loads(json.dumps(direct.report))
        assert run["summary"] == direct.run().summary
        assert run["timeline"] == direct.run().timeline(limit=15)
        request("/run", data, Origin="https://foreign.invalid", status=403)
        request("/schema", Host="foreign.invalid", status=403)
        request("/unknown", status=404)
        request("/run", b"{}", "text/plain", 415)
        request("/run", b"{", status=400)
        request("/run", json.dumps(fixed(513)), status=400)
        request("/run", json.dumps(fixed(period=0.0001)), status=400)
    finally:
        server.close()


def test_input_guide_examples(tmp_path, monkeypatch):
    import re

    guide = Path(__file__).resolve().parents[1] / "docs/input-api.zh-CN.md"
    source = guide.read_text(encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    snippets = re.findall(r"^```python\n(.*?)\n```", source, re.M | re.S)
    assert len(snippets) >= 5
    for code in snippets:
        exec(compile(code, str(guide), "exec"), {})
