# relipath · From field data to a Monte Carlo batch

[中文](input-api.zh-CN.md) · [Full field and API reference](full.en.md) · [Engineer quick start](quickstart.en.md) · [Single-run examples](manual.en.md)

**0.1.0.dev4** · Each Python block runs independently after `python -m pip install .` from the source root. Use a working directory where it is safe to write the example files.

[Workbook](#start) · [Overrides](#schema) · [Fitting](#lifetime) · [Dependence](#dependence) · [Structure](#structure) · [Inspection](#maintenance) · [Stages](#stages) · [Sample size](#plan) · [Extensions](#api) · [Diagnostics](#errors) · [Batches](#batch)

<a id="start"></a>
## 1. Check a workbook before running it

Start with [the packaged template](../reliability_core/inputs/assets/template-en.xlsx) or choose **Project → Pipeline example** after starting `python -m reliability_core.inputs`. The synthetic water line has three sections in series. A failure at any section interrupts service. P1 and P2 have three-year intervals, while P3 has a two-year interval. The sections share a lifetime sample, and use a spatial rank correlation model with spacing 100 and length 150. The threshold is 0.8 and replacement takes 0.1 years.

The workbook is an input format. Importing it does not change its contents. Read the [sheet map](full.en.md#project) before entering your data. In particular, preserve the original sheet names and the keys on the template. A text ID such as `P001` is safer than a numeric ID with custom formatting.

```python
from pathlib import Path
from reliability_core.inputs import example, load_excel, prepare, template_bytes

path = Path("demo-input.xlsx")
path.write_bytes(template_bytes('en'))
spec = load_excel(path)
assert spec['defaults'] == example()['defaults']
p = prepare(spec)
assert p.report["order"] == ["P1", "P2", "P3"]
assert [c.policy.every for c in p.system.components] == [3, 3, 2]
assert p.report["fits"]["S1"]["censored"] == 1
print(p.plan)
print(p.run().timeline(limit=6))
```

`load_excel` reads values. `prepare` resolves and validates them without simulating a path. Compare `p.report["order"]` with the order of your correlation data. Inspect the fit diagnostics, plan and final settings for each position. Save any generated seed.

<a id="schema"></a>
## 2. Override one property for an entire group

The default interval is four. The group reduces it to two. One member has a stricter interval of one. The initial ages live on the position rows. An additional direct override of either age would be ambiguous and is rejected.

```python
from reliability_core.inputs import prepare

spec = {
    "system": {"end": 15, "seed": 8},
    "defaults": {"family": "fixed", "p1": 12, "every": 4, "threshold": 0.8},
    "components": [{"id": "north", "group": "existing", "age": 2},
                   {"id": "south", "group": "existing", "age": 6}],
    "overrides": [
        {"scope": "group", "id": "existing", "field": "every", "value": 2},
        {"scope": "component", "id": "south", "field": "every", "value": 1}
    ]
}
p = prepare(spec)
assert [c.policy.every for c in p.system.components] == [2, 1]
assert [c.age for c in p.system.components] == [2, 6]
```

For a new system choose one time unit, define the observation window and use one price basis. A position keeps its ID after renewal. If positions are generated from `n`, reference them as P1, P2 and so on. See the [field dictionary](full.en.md#inputs) for every default and flag.

<a id="lifetime"></a>
## 3. Fit lifetimes with right censoring

A unit still in service contributes exposure. Mark its observed duration with `failed=0`. This example has one failure and one censor at time 1. Both are at risk immediately before time 1. The tail mass after the last failure is 4/15.

```python
from reliability_core.inputs import compare_lifetimes

fit = compare_lifetimes([1, 1, 2, 4, 5], [1, 0, 1, 1, 0],
                        candidates=["exponential", "weibull"], bins=3)
print(fit["edges"], fit["observed"])
for row in fit["ranking"]:
    print(row["family"], row["parameters"], row["js"])
assert fit["failures"] == 3 and fit["censored"] == 2
assert abs(fit["observed"][-1] - 4/15) < 1e-12
```

Read `edges` together with `observed`. In each candidate's `mass` the last entry is the probability beyond the last edge. Compare this tail as well as the overall divergence. The first successful candidate in the sorted ranking is used by `family="fit"`. The in-sample score is sensitive to the grid. Check candidate stability on independent data. The [lifetime table](full.en.md#life) lists units, all ten families and the fitting assumptions.

<a id="dependence"></a>
## 4. Supply a pair table or a function

Suppose two positions in the same group share exposure. `pair_table` emits one row per unordered pair. This rule is illustrative. An N-position system produces N(N−1)/2 rows, so use explicit sparse pairs for large inventories where missing pairs truly have zero correlation.

```python
from reliability_core.inputs import example, pair_table, prepare

spec = example()
spec["system"].update(mode="pairs", kind="spearman")
def rule(a, b):
    return 0.6 if a["group"] == b["group"] else 0.1

spec["pairs"] = pair_table(spec["components"], rule)
p = prepare(spec)
assert spec["pairs"][0] == {"left": "P1", "right": "P2", "rho": 0.6}
assert p.matrix[0, 1] == 0.6 and p.matrix[0, 2] == 0.1
print(p.matrix)
```

A spatial kernel receives Euclidean distance in coordinate units. It returns the requested correlation in the selected convention. For a custom joint sampler, the deterministic key is the path seed and installation generation. Here both positions receive the same percentile, producing equal lifetimes for identical marginal laws.

```python
import math
import numpy as np
from reliability_core.inputs import prepare

spec = {
    "system": {"end": 20, "seed": 7, "mode": "spatial"},
    "defaults": {"family": "weibull", "p1": 2, "p2": 25},
    "components": [{"id": "left", "x": 0}, {"id": "right", "x": 100}]
}
spatial = prepare(spec, kernel=lambda d: math.exp(-d / 200))
assert math.isclose(spatial.matrix[0, 1], math.exp(-0.5))

def same_rank(seed, generation, n):
    u = np.random.default_rng([seed, generation, 531]).random()
    return np.full(n, u)

spec["system"]["mode"] = "custom"
joined = prepare(spec, dependence=same_rank)
r = joined.run()
assert r.components["left"]["limit"] == r.components["right"]["limit"]
```

Store the function source alongside the project JSON. Check that every output is in [0, 1) and that repeated calls for a generation agree. A matrix that passes pairwise range checks may still fail the [latent matrix test](full.en.md#structure).

<a id="structure"></a>
## 5. Trace a common cause and a cascade

The three positions are in parallel. At year 12 a flood damages P1 and P2. Failure of P2 takes P3 down. All three component failures contribute to a single system failure. A zero allowance stops at that instant.

```python
from reliability_core.inputs import prepare

spec = {
    "system": {"n": 3, "topology": "parallel", "end": 50, "max_failures": 0},
    "defaults": {"family": "fixed", "p1": 80},
    "links": [
        {"kind": "shock", "source": 12, "target": "flood", "id": "P1"},
        {"kind": "shock", "source": 12, "target": "flood", "id": "P2"},
        {"kind": "cascade", "source": "P2", "id": "P3"}
    ]
}
s = prepare(spec).run().summary
assert (s["failures"], s["system_failures"], s["end_time"]) == (3, 1, 12)
```

Changing `topology` changes service requirements. To model reachability, fill in directed edges and name the source and sink. To model known failure combinations, use cut groups. Use the [single-run graph example](manual.en.md#topology) to compare a small graph and its cut sets over every status combination.

<a id="maintenance"></a>
## 6. Make the inspection model measurable

Use an error standard deviation in consumed-life units. An error of 0.03 corresponds to three percentage points of standard deviation. To model biased instruments, saturation or a different signal unit, see [custom measurements](manual.en.md#inspection). Set inspection duration to the delay before a reading is available. Failure cancels a pending reading. Use the two imported [quick-start policies](quickstart.en.md) to verify billing before adding noise.

<a id="stages"></a>
## 7. Stop maintaining when a budget is reached

The inspections at years 4 and 8 cost 50 each. At year 8 the preventive replacement costs 900. This reaches the threshold. The new unit lasts to year 18, when the first system failure occurs. Costs here exclude any later failure loss because the example leaves that unit price at zero.

```python
from reliability_core.inputs import prepare

spec = {
    "system": {"n": 1, "end": 50, "seed": 2},
    "defaults": {"family": "fixed", "p1": 10, "every": 4, "threshold": 0.8,
                 "inspection_cost": 50, "maintenance_cost": 900},
    "stages": [
        {"name": "funded", "until": "cost", "value": 1000},
        {"name": "stop", "every": 0, "preventive": "none", "corrective": "none"}
    ]
}
s = prepare(spec).run().summary
assert s["inspections"] == 2 and s["replacements"] == 1
assert s["total_cost"] == 1000 and s["first_failure_time"] == 18
```

A budget trigger changes future decisions only. Existing commitments can carry over. The [branching example](manual.en.md#stages) compares future policies from the same realized history, including installed components and pending work.

<a id="plan"></a>
## 8. Plan a zero-event demonstration

Choose the exposure window and event definition first. A 50-year path yields one observation of whether the system ever failed during those 50 years. Replaying it with the same seed adds no independent evidence.

```python
from reliability_core.inputs import zero_event_runs

assert zero_event_runs(0.0001, 0.95) == 29956
assert zero_event_runs(0.5, 0.75) == 3
```

The second assertion tests strict inequality. Two zero-hit paths give exactly 0.5 at 75% confidence, so three are required. If any event occurs, calculate the actual [binomial upper bound](full.en.md#risk). A planning calculation alone does not establish compliance.

<a id="api"></a>
## 9. Save a project and add Python-only behavior

Archive `Prepared.spec` to capture normalized values, generated IDs and the actual seed. In this example the saved project reproduces its original events. An instrument returning only 90% of the actual consumed fraction then changes the preventive decision. A separate upgrade is available for installations from year 4 onward.

```python
import json
from dataclasses import replace
from pathlib import Path
from reliability_core.inputs import prepare

spec = {"system": {"n": 1, "end": 6, "seed": 44},
        "defaults": {"family": "fixed", "p1": 8, "every": 2, "threshold": 0.75}}
p = prepare(spec)
file = Path("project.json")
file.write_text(json.dumps(p.spec, ensure_ascii=False), encoding="utf-8")
again = prepare(json.loads(file.read_text(encoding="utf-8")))
assert again.run().events == p.run().events

def measurement(true_fraction, age, time, rng):
    return true_fraction * 0.9

c = p.system.components[0]
policy = replace(c.policy, observe=measurement)
component = replace(c, policy=policy, upgrades=((4, 12.0),))
custom = replace(p, system=replace(p.system, components=(component,)))
assert p.run().summary["replacements"] == 1
assert custom.run().summary["replacements"] == 0
```

The modified system is a new Python object. Saving `p.spec` does not serialize the function or the replacement dataclasses. Document those changes separately. The [public API](full.en.md#api) describes each supported hook. The [local HTTP reference](full.en.md#http) covers form submission, batch polling, cancellation and CSV download.

<a id="errors"></a>
## 10. Diagnose a rejected project

| Symptom | First check |
| --- | --- |
| Row count disagrees with `n` | Remove leftover sample rows or infer n from a complete position table. |
| Error at `overrides[0]` | Index 0 is the first nonempty data row. It is row 6 in an unmodified worksheet. |
| Sample missing | Compare `sample` IDs after group and position overrides. Check leading zeros. |
| Censored sample rejected | Empirical and KDE sampling require complete lifetimes. Investigate informative censoring before using a fitted model. |
| Matrix rejected | Confirm row order, diagonal, omitted pairs and conversion to a positive semidefinite latent matrix. |
| Charges continue after a policy switch | Inspect corrective work, triggers, delayed readings, existing jobs and failure loss. |
| A repeat differs | Compare seeds, input rows, callback versions and libraries used for fitting and factorization. |
| Few history rows | The web preview shows 15 batches. Check the log level, path termination and member details. |

<a id="batch"></a>
## 11. Export and reproduce a batch

Select summary fields for all paths, remaining life at two positions, and counts and costs for three periods. Row index 16 belongs to path ID 17. Compare the projected row with a fresh, full replay before exporting the table.

```python
from reliability_core import Outputs, execute, summarize
from reliability_core.inputs import example, prepare

p = prepare(example())
fields = Outputs(
    summary=("failures", "system_failures", "replacements", "inspections", "total_cost"),
    components=("failures", "remaining"), component_ids=("P1", "P3"),
    periods=("inspections", "total_cost"), period_ids=(1, 5, 10)
)
batch = execute(p, outputs=fields, runs=100, workers="auto")
assert len(batch.records) == 100
row = batch.records[16]
assert row["run_id"] == 17
single = batch.replay(17)
assert single.summary["total_cost"] == row["total_cost"]
assert single.components["P3"]["remaining"] == row["component[P3].remaining"]
assert single.periods[5]["inspections"] == row["period[5].inspections"]
report = summarize(batch)
print(report["metrics"]["total_cost"])
print(report["risk"])
batch.to_csv("paths.csv")
```

The raw table stays in memory until released. A projection with C output columns and M paths stores approximately M × C scalar cells plus Python overhead. The web preview shows the first five rows with up to 14 columns. The download includes all selected records.

### Add a custom budget flag

```python
from reliability_core.inputs import prepare

p = prepare({"system": {"n": 1, "end": 11, "seed": 42, "runs": 4},
             "defaults": {"family": "fixed", "p1": 3, "failure_cost": 10}})
batch = p.run_many(outputs=["total_cost"], workers=1,
                   extra={"over_budget": lambda r: r.summary["total_cost"] > 25})
assert all(row["total_cost"] == 30 and row["over_budget"] for row in batch.records)
print(batch.statistics()["metrics"]["over_budget"])
```

A custom function sees the full Result and must return a scalar with a consistent type or None. A boolean column receives a frequency table. Keep callback functions serializable when using multiple workers. `workers=1` is helpful for debugging.

### Read the inference report

Use `report["risk"]` for the full-horizon probability, `report["metrics"]` for each selected distribution and `report["termination"]` to understand early endings. Empty future periods must remain missing. Cost percentiles after early stops describe costs through those stops. Consult the [execution options](full.en.md#batch) and [statistics dictionary](full.en.md#risk) before comparing policies.

For a local performance check run `python -m benchmarks.monte_carlo --runs 1000` from the repository root. The benchmark holds paths fixed while comparing full results, selected outputs and automatic multiprocessing. The fastest setting depends on model complexity, CPU availability and selected columns.
