# relipath · Single-run guide · Model, trace and audit a repairable system

[中文](manual.zh-CN.md) · [Full manual](full.en.md) · [Engineer quick start](quickstart.en.md) · [Input and batch examples](input-api.en.md)

**0.1.0.dev4** · Each code block is independent. Install with `python -m pip install .` from the source root. The assertions describe the supplied synthetic cases. Recalculate them when changing the assumptions.

| Engineering question | Start here |
| --- | --- |
| Can I reproduce the accounting? | [First run](#start) · [Inventory](#model) |
| Which failure mechanisms should I include? | [Lifetimes](#life) · [Dependence](#dependence) · [Topology](#topology) · [Aging](#aging) |
| How do observations and budgets affect decisions? | [Inspection](#inspection) · [Repair](#repair) · [Stages and branches](#stages) |
| Why did this work order occur? | [Clock](#clock) · [Log levels](#levels) · [Events](#events) · [Replay](#queries) |
| How do I verify the result? | [Outputs](#outputs) · [Risk](#risk) · [API](#reference) · [Troubleshooting](#checks) |

<a id="start"></a>
## 1. Check the first trajectory

Use a local Python installation or [Single_Run.ipynb](../Single_Run.ipynb). Check which copy and dependency versions the notebook imports before interpreting a discrepancy.

```python
import sys
import numpy
import scipy
import reliability_core

print(sys.executable)
print(reliability_core.__file__)
print(numpy.__version__, scipy.__version__)
```

A line is inspected once every ten years. Its service life is three years. The engine replaces the failed component immediately each time. Which costs accrue before year 11?

```python
from reliability_core import Component, Cost, Policy, System, simulate

pipe = Component(
    name="A", life=3,
    policy=Policy(every=10, threshold=0.8),
    cost=Cost(failure=10_000, maintenance=1_000, inspection=100),
)
run = simulate(System([pipe], end=11), seed=42)
print(run.timeline())
s = run.summary
assert [e.time for e in run.events if e.code == "E03"] == [3, 6, 9]
assert (s["failures"], s["replacements"], s["inspections"]) == (3, 3, 1)
assert s["total_cost"] == 33_100
assert run.components["A"]["remaining"] == 1
```

| Year | Event | Charge |
| ---: | --- | ---: |
| 3, 6, 9 | Failure followed by replacement each time | 3 × (10,000 + 1,000) |
| 10 | Inspection at age one, a third of the current limit | 100 |
| 11 | End at age two, one year of effective life remaining | 0 |

Zero delay gives 100% availability. All three failure transitions still count. For the complementary preventive policy see [the quick start](quickstart.en.md).

<a id="model"></a>
## 2. Start from one row per position

The rows below hold a position name, total lifetime, initial effective age, inspection interval, replacement duration and the three unit prices. Observation starts in calendar year 2025. One position receives preventive work. The other inspections incur only reading fees.

```python
from reliability_core import Component, Cost, Policy, System, simulate

rows = [
    ("upstream", 12, 3, 2,    0.25, 20_000, 1_500, 100),
    ("middle",  8, 6, 1,    0.50, 50_000, 2_000, 120),
    ("downstream", 15, 0, None, 0.25, 15_000, 1_000,  80),
]
parts = [
    Component(name, life=life, age=age, replacement_duration=duration,
              policy=Policy(every=interval, threshold=0.8), cost=Cost(f, m, i))
    for name, life, age, interval, duration, f, m, i in rows
]
r = simulate(System(parts, start=2025, end=2027, period=1), seed=8)
print(r.timeline())
assert r.summary["inspections"] == 3
assert r.summary["visits"] == 2
assert r.summary["preventive"] == 1
assert r.summary["total_cost"] == 2_340
assert r.summary["downtime"] == 0.5
assert r.summary["system_failures"] == 0
```

There are three component readings in two visits. The preventive replacement creates half a year of downtime with no damaged component. Before using a site ledger, align the time origin, effective-age basis, service criterion and currency. If an incident total already includes replacement, subtract that portion before supplying the failure price. Applying a whole-incident loss to every affected component also overstates the cost.

<a id="life"></a>
## 3. Existing equipment, uncertain parameters and upgrades

### An eight-year-old survivor

A unit known to have survived eight years must be sampled from observations strictly greater than eight. Two of the three eligible observations equal 12. With equal observation weights that limit has probability two thirds. After another year the possible remaining lives are three and seven.

```python
from reliability_core import Component, Empirical, Policy, System, simulate

life = Empirical([3, 5, 8, 12, 12, 16])
a = Component("existing", life, age=8, policy=Policy(corrective="none"))
r = simulate(System([a], end=1), seed=7)
item = r.components["existing"]
assert item["limit"] in (12, 16)
assert item["remaining"] in (3, 7)
print(item["limit"], item["age"], item["remaining"])
```

### A shared production lot

A and B share a sampled scale through a keyed factory. Their lifetime draws can differ. C gets a fresh law on each installation. A shared key couples parameters over the whole path. Use separate keys for unrelated lots.

```python
from scipy.stats import weibull_min
from reliability_core import Component, Factory, System, simulate

def choose_model(rng):
    scale = rng.uniform(25, 35)
    return weibull_min(c=2.4, scale=scale)

lot = Factory(choose_model, key="lot-17")
parts = [Component("A", lot), Component("B", lot),
         Component("C", Factory(choose_model))]
r = simulate(System(parts, end=1), seed=31)
print({k: v["limit"] for k, v in r.components.items()})
```

### Install an upgrade only at renewal

Failure occurs at year 4. Replacement takes one year. The upgrade becomes available at year 5, the installation time. The newly installed unit therefore has a limit of ten.

```python
from reliability_core import Component, System, simulate

part = Component("pump", 4, upgrades=((5, 10),), replacement_duration=1)
r = simulate(System([part], end=7), seed=10)
assert [(e.code, e.time) for e in r.events if e.code == "E15"] == [("E15", 5)]
assert r.components["pump"]["remaining"] == 8
```

<a id="dependence"></a>
## 4. Correlated lifetimes and joint damage

Two positions with different marginal laws can share a rank correlation. The Gaussian copula supplies percentiles for each installation generation. Keep component order fixed. Check the [matrix interpretation](full.en.md#structure) when comparing observed Pearson correlations with rank targets.

```python

from scipy.stats import lognorm, weibull_min
from reliability_core import Component, GaussianCopula, System, simulate

parts = [
    Component("A", weibull_min(c=2.5, scale=30)),
    Component("B", lognorm(s=0.35, scale=25)),
]
joint = GaussianCopula([[1, 0.6], [0.6, 1]], kind="spearman")
r = simulate(System(parts, end=2, dependence=joint), seed=10)
print([v["limit"] for v in r.components.values()])
```

In the next example a flood hits A and B, then B takes C down. Three component failures and a single system failure are recorded. All units remain down for four years. Read the parent IDs to trace propagation. Count charges on the damage rows.

```python
from reliability_core import Component, Policy, Shock, System, parallel, simulate

parts = [Component(k, 30, Policy(corrective="none")) for k in "ABC"]
s = System(parts, end=6, structure=parallel,
           shocks=[Shock(2, ("A", "B"), "flood")],
           cascades={"B": ("C",)})
r = simulate(s, seed=9)
print(r.timeline())
assert (r.summary["failures"], r.summary["system_failures"]) == (3, 1)
assert r.summary["downtime"] == 4
for e in r.events:
    if e.code in {"E06", "E07", "E02", "E03"}:
        print(e.id, e.code, e.parents, [m.name for m in e.members])
```

<a id="topology"></a>
## 5. Change the service criterion

### Two pumps under the same damage schedule

A is out during [2, 4) and B during [3, 5). In series, downtime is the union of the intervals. In parallel, downtime is their intersection.

```python
from reliability_core import Component, Cost, Shock, System, parallel, series, simulate

parts = [Component(k, 50, replacement_duration=2, cost=Cost(1000, 100, 0))
         for k in ("A", "B")]
accidents = [Shock(2, ("A",)), Shock(3, ("B",))]
for structure, first, down in [(series, 2, 3), (parallel, 3, 1)]:
    system = System(parts, end=6, structure=structure, shocks=accidents)
    r = simulate(system, seed=7)
    s = r.summary
    assert s["first_failure_time"] == first and s["downtime"] == down
    assert s["system_failures"] == 1 and s["total_cost"] == 2200
    print(structure.__name__, s["uptime"], s["availability"])
```

| Structure | First loss of service | Recovery | Downtime | Availability |
| --- | ---: | ---: | ---: | ---: |
| Series | 2 | 5 | 3 | 50% |
| Parallel | 3 | 4 | 1 | 83.33% |

Direct cost remains 2,200 in each model. The engine does not automatically monetize lost production.

### Verify a network against cut sets

Two routes serve the sink. The first needs positions 0 and 1. The second needs position 2 alone. The test enumerates all eight working-state combinations.

```python
from itertools import product
from reliability_core import network, cut_sets

flow = network([[-1,  0,  2],
                [-1, -1,  1],
                [-1, -1, -1]], source=0, sink=2)
cuts = cut_sets([0, 2], [1, 2])
for working in product([False, True], repeat=3):
    assert flow(working) == cuts(working)
assert flow((True, True, False)) == 1
assert flow((True, False, False)) == 0
```

### Degraded performance

Losing the smallest unit drops capacity from 1.0 to 0.8 and crosses an alarm band. Losing the next unit leaves 0.5, below the required 0.6. The failure event has priority over a band-change record in that assessment.

```python
from reliability_core import Component, Policy, Shock, System, simulate

parts = [Component(k, 50, Policy(corrective="none")) for k in "ABC"]
def capacity(working):
    return sum(w for w, up in zip((0.5, 0.3, 0.2), working) if up)

s = System(parts, end=5, structure=capacity,
           failed_when=lambda score: score < 0.6, bands=(0.6, 0.9),
           shocks=[Shock(1, ("C",)), Shock(3, ("B",))])
r = simulate(s, seed=3)
assert [(e.code, e.time) for e in r.events if e.code in {"E03","E05"}] == [
    ("E05", 1), ("E03", 3)]
print(r.system_history)
```

<a id="aging"></a>
## 6. Environmental change and load redistribution

### Change the aging speed

Two ordinary years consume two of ten life units. Doubling the rate consumes the remaining eight in four years. A zero failure allowance stops the path at year 6.

```python
from reliability_core import Component, System, simulate

s = System([Component("A", 10)], end=8, max_failures=0, environment_step=1,
           environment=lambda t, up: {"A": 1 if t < 2 else 2})
r = simulate(s, seed=11)
assert r.summary["first_failure_time"] == 6
assert r.summary["termination_reason"] == "failure_limit"
```

### Transfer load after damage

When A fails at year 1, B has four remaining life units. Doubling B's rate brings the loss of both units to year 3.

```python
from reliability_core import Component, Policy, System, parallel, simulate

keep_failed = Policy(corrective="none")
s = System([Component("A", 1, keep_failed), Component("B", 5, keep_failed)],
           end=6, structure=parallel,
           load_transfer=lambda t, up: {"B": 1 if up[0] else 2})
r = simulate(s, seed=12)
assert r.summary["first_failure_time"] == 3
assert r.summary["downtime"] == 3
```

### Change the underlying hazard law

Changing a continuous hazard law preserves the residual cumulative hazard at the current age. For an exponential law, halving its scale halves the remaining time. This example first recovers the original limit and then checks that identity.

```python
from math import isclose
from scipy.stats import expon
from reliability_core import Component, System, simulate

a = Component("A", expon(scale=50))
limit = simulate(System([a], end=1), seed=5).components["A"]["limit"]
assert limit > 1
s = System([a], end=limit, environment_step=1, max_failures=0,
           environment=lambda t, up: {"A": expon(scale=25)} if t == 1 else {})
changed = simulate(s, seed=5)
assert isclose(changed.summary["first_failure_time"], 1 + (limit - 1) / 2)
```

A change to environmental speed affects the active unit's clock. An installation upgrade changes which law is sampled for a future instance. See the [callback contracts](full.en.md#api) for assumptions and required methods.

<a id="inspection"></a>
## 7. From latent condition to action

### Biased instruments

At year 8 a positive bias makes A cross the observed threshold early. A negative bias makes B appear safe when it is close to failure. It fails in year 9. Two inspections, two work starts and one failure loss account for the total.

```python
from reliability_core import Component, Cost, Policy, System, simulate

fee = Cost(failure=1000, maintenance=100, inspection=10)
high = Policy(at=(8,), threshold=0.8, error=lambda rng, x, t: 0.10)
low  = Policy(at=(8,), threshold=0.8, error=lambda rng, x, t: -0.10)
s = System([Component("A", 11, high, fee), Component("B", 9, low, fee)], end=10)
r = simulate(s, seed=24, level="DETAILED")
for obs in r.inspections:
    print(obs.component, round(obs.true_fraction, 3), round(obs.measured, 3), obs.action)
assert [o.action for o in r.inspections] == ["replace", "none"]
assert r.summary["first_failure_time"] == 9
assert r.summary["total_cost"] == 1220
```

The default measurement is consumed life. If your sensor returns millimeters, use `observe` to convert the signal and set a threshold in millimeters. Include sensor saturation explicitly if needed. `error` adds to the observed value. Using both hooks for the same error source would double the noise.

### Adaptive follow-up

The first inspection is scheduled by `every`. Subsequent decisions use only the Reading supplied to the policy. The callback returns an absolute next time. An observed fraction of 0.7 triggers extension and 0.9 triggers replacement.

```python
from reliability_core import Component, Extension, Policy, System, simulate

def decide(reading):
    if reading.measured >= 0.9:
        return "replace"
    if reading.measured >= 0.7:
        return Extension(2)
    return "none"

def next_visit(reading, rng):
    gap = 1 if reading.measured >= 0.5 else 3
    return reading.time + gap

policy = Policy(every=2, decide=decide, next_time=next_visit)
r = simulate(System([Component("A", 10, policy)], end=7), seed=15, level="DETAILED")
assert [o.time for o in r.inspections] == [2, 5, 6, 7]
assert r.summary["extensions"] == 1
assert r.components["A"]["limit"] == 12
```

If a reading takes time, it is charged only on completion. A failure at the same time takes priority and cancels the pending reading. The [clock rules](full.en.md#clock) list the order for simultaneous events.

<a id="repair"></a>
## 8. Life extension and planned work

A 50% relative extension on a ten-year installation adds five years each time. The denominator for the second reading is the current limit of 15. The base for the second extension is still the original limit of ten.

```python
from reliability_core import Component, Extension, Policy, System, simulate

p = Policy(at=(8, 12), threshold=0.8, preventive=Extension(0.5, relative=True))
r = simulate(System([Component("A", 10, p)], end=13), seed=4, level="DETAILED")
assert [o.true_fraction for o in r.inspections] == [0.8, 0.8]
assert [e.members[0].added for e in r.events if e.code == "E11"] == [5, 5]
assert r.components["A"]["limit"] == 20
assert r.components["A"]["instance"] == 1
```

For preventive work the current limit increases. For corrective extension the new limit is the effective age at failure plus the increment. Neither action resets age. A replacement resets age when it finishes.

### Can the other pump continue serving?

In a parallel design, one pump can maintain service while its partner is replaced. Setting `online=False` forces a service interruption during that work. The affected position is out for one year under either rule.

```python
from reliability_core import Component, Policy, System, parallel, simulate

for online, expected in [(True, 0), (False, 1)]:
    pump_a = Component("A", 10, Policy(at=(2,), threshold=0.2),
                       replacement_duration=1, online=online)
    r = simulate(System([pump_a, Component("B", 10)], end=4, structure=parallel), seed=1)
    assert r.summary["downtime"] == expected
    assert r.summary["system_failures"] == 0
    assert r.components["A"]["downtime"] == 1
    assert r.components["B"]["age"] == 4
```

<a id="stages"></a>
## 9. Budget interruption and policy branches

### What a budget threshold actually controls

At year 2 a failure costs 50, correction costs 10 and the triggered inspection costs 5. The stage changes after that batch. The next failure still incurs 50. A switching threshold of 65 therefore permits a final total of 115.

```python
from reliability_core import Component, Cost, Policy, Stage, System, simulate

a = Component("A", 2, cost=Cost(50, 10, 0))
b = Component("B", 20, Policy(on_failure_of=("A",)), Cost(0, 0, 5))
off = Policy(corrective="none")
rules = [
    Stage("maintain", until=lambda s: s.total_cost >= 65),
    Stage("stop", {"A": off, "B": off}),
]
r = simulate(System([a, b], end=6, stages=rules), seed=5)
assert [e.time for e in r.events if e.code == "E14"] == [2]
assert r.summary["downtime"] == 2
assert r.summary["total_cost"] == 115
print(r.timeline(codes=["E08", "E13", "E14", "E03"]))
```

### Branch at year 30

Continue the realized history under three alternatives. The snapshot retains pending work and random-stream state. Search for system entries **after** the branch date, since `first_failure_time` covers the entire path.

```python
from reliability_core import Component, Policy, Stage, System, simulate

pipe = Component("A", 12, Policy(every=10, threshold=0.9))
original = simulate(System([pipe], end=45), seed=42, snapshots=[30])
checkpoint = original.snapshots[30]
assert checkpoint.resume().events == original.events
paths = {
    "continue": checkpoint.resume(),
    "stop": checkpoint.resume(stages=[Stage("off", {"A": Policy(corrective="none")})]),
    "inspect": checkpoint.resume(stages=[
        Stage("watch", {"A": Policy(every=2, threshold=0.8)})
    ]),
}

def after_switch(result):
    first = next((e.time for e in result.events
                  if e.code == "E03" and e.time > checkpoint.time), None)
    end = result.summary["end_time"]
    duration = (end if first is None else first) - checkpoint.time
    return duration, first is None, result.summary["downtime"]

assert after_switch(paths["continue"]) == (6, False, 0)
assert after_switch(paths["stop"]) == (6, False, 9)
assert after_switch(paths["inspect"]) == (15, True, 0)
```

The continuation and stopped-maintenance branches both experience a new failure six years later. The second branch loses nine years of service. In the third branch 15 years pass without another failure before observation ends. Report that result as right-censored. In examples with pre-branch outages, subtract earlier downtime before comparing post-branch totals.

<a id="clock"></a>
## 10. Simultaneous events

A component with a limit of 10 and a planned inspection at 10 reaches failure first. An inspection scheduled precisely on the failure date cannot prevent it. A replacement completing at 10, by contrast, is already installed when a shock at 10 is evaluated. The stage then in force handles the batch before a timed transition. See the [complete processing order](full.en.md#clock).

<a id="levels"></a>
## 11. Choose how much history to keep

Use `NONE` for counters, `CRITICAL` for system changes and propagation, `STANDARD` for grouped actions, `DETAILED` to audit individual measurements and `DEBUG` to inspect scheduling. The timeline limit affects only printed output. A year of inspections for 10,000 components can occupy one batch row but 10,000 detailed observations.

<a id="events"></a>
## 12. Read event codes

See [all 17 codes and record layouts](full.en.md#events). A typical shock path is E06 → E02 → E03 → E10 → E12 → E04. A cascade can insert E07 and additional E02 rows. Instant work omits E12. A healthy preventive intervention follows E08 → E09 or E11. The final E17 appears at every level that retains events.

<a id="queries"></a>
## 13. Expand and replay selected events

Look up a real event ID in the path. IDs can have gaps when lower log levels omit events.

```python
from reliability_core import Component, Policy, System, simulate

run = simulate(System([Component("A", 3, Policy(every=10))], end=11), seed=42)
# The preview limit changes display only.
print(run.timeline(codes=["E02", "E03", "E04"], start=2, end=7, limit=10))
print(run.components["A"])
print(run.periods[3])  # third reporting interval
failure = next(e for e in run.events if e.code == "E02")
print(run.details(failure.id))
```

One inspection batch can start several kinds of work. Here A is replaced, B is extended and C is retained. Replay with detailed readings to inspect C's decision.

```python
from reliability_core import Component, Extension, Policy, System, simulate

routine = Policy(at=(8,), threshold=0.8)
extend = Policy(at=(8,), threshold=0.8, preventive=Extension(2))
batch = System([
    Component("A", 10, routine),
    Component("B", 10, extend),
    Component("C", 20, routine),
], end=9)
standard = simulate(batch, seed=7)
visit = next(e for e in standard.events if e.code == "E08")
print(standard.timeline())
for action in standard.actions_for(visit.id):
    print(action.label, standard.details(action.id))

# Replay with individual readings to see why C was kept.
detail = simulate(batch, seed=standard.summary["seed"], level="DETAILED")
assert standard.summary == detail.summary
print(detail.details(visit.id))
```

<a id="outputs"></a>
## 14. Reconcile three views of the same cost

A failure at 0.75 starts a 1.5-year replacement. The bill is charged at the start, while downtime is split over three periods. Check each aggregation independently. Adding the totals from the three views together would triple count the bill.

```python
from math import isclose
from reliability_core import Component, Cost, System, simulate

a = Component("A", 0.75, cost=Cost(100, 20, 1), replacement_duration=1.5)
r = simulate(System([a], end=2.5), seed=2)
s = r.summary
assert [row["downtime"] for row in r.periods.values()] == [0.25, 1, 0.25]
assert [row["total_cost"] for row in r.periods.values()] == [120, 0, 0]
assert isclose(sum(v["total_cost"] for v in r.components.values()), s["total_cost"])
assert isclose(sum(v["total_cost"] for v in r.periods.values()), s["total_cost"])
assert isclose(sum(e.cost for e in r.events), s["total_cost"])  # requires all billable events
assert isclose(s["uptime"] + s["downtime"], s["end_time"] - s["start_time"])
assert s["replacements"] == s["preventive"] + s["corrective"]
```

### Reprice a fixed history

Repricing is valid when no decision, stage change or stop rule depends on the changed prices. Otherwise rerun the model. Extensions and replacements both incur the maintenance price.

```python
from reliability_core import Component, Cost, Policy, System, simulate

a = Component("A", 3, Policy(every=10), Cost(10000, 1000, 100))
r = simulate(System([a], end=11), seed=42, level="NONE")
prices = {"A": Cost(15000, 1200, 80)}
new_cost = sum(
    row["failures"] * prices[name].failure
    + (row["replacements"] + row["extensions"]) * prices[name].maintenance
    + row["inspections"] * prices[name].inspection
    for name, row in r.components.items()
)
assert new_cost == 48_680
```

### Export one path by period

The following in-memory CSV contains a row per reporting interval. Use `Batch.to_csv` for one row per simulated path.

```python
import csv
from io import StringIO
from pathlib import Path
from reliability_core import Component, System, simulate

r = simulate(System([Component("A", 3)], end=11), seed=42)
rows = [dict(seed=r.summary["seed"], period=j, **row) for j, row in r.periods.items()]
buffer = StringIO(newline="")
writer = csv.DictWriter(buffer, fieldnames=list(rows[0]))
writer.writeheader()
writer.writerows(rows)
print(buffer.getvalue().splitlines()[:2])
# Path("periods.csv").write_bytes(buffer.getvalue().encode("utf-8-sig"))
```

<a id="risk"></a>
## 15. Check an estimate against theory

For two independent exponential components in series the first-failure rate is the sum of the rates. Over two years the analytical failure probability is 1 − exp(−1). The tolerance below checks the simulation against its expected sampling variability.

```python
from math import exp, sqrt
from scipy.stats import expon
from reliability_core import Component, System, simulate

s = System([Component("A", expon(scale=3)), Component("B", expon(scale=6))],
           end=2, max_failures=0)
n = 1000
hits = sum(simulate(s, seed=i, level="NONE").summary["system_failures"] > 0
           for i in range(n))
p = 1 - exp(-2 * (1/3 + 1/6))
se = sqrt(p * (1 - p) / n)
print("observed proportion", hits/n, "theoretical probability", p, "theoretical standard error", se)
assert abs(hits/n - p) < 5 * se
```

With zero paths showing a system failure, the one-sided upper bound still depends on sample size. These two adjacent counts bracket a strict one-in-ten-thousand requirement at 95% confidence.

```python
from math import expm1, log

def upper_zero(m):
    return -expm1(log(0.05) / m)

assert upper_zero(29_955) >= 1e-4
assert upper_zero(29_956) < 1e-4
print(upper_zero(10_000), upper_zero(29_956))
```

Estimate life-cycle costs on complete trajectories. A policy that stops at the first failure cannot account for the rest of the maintenance horizon. See the [risk reference](full.en.md#risk) for nonzero counts and unknown outcomes.

<a id="reference"></a>
## 16. Where to look up inputs and returns

| Need | Reference |
| --- | --- |
| Component settings, policy terms and defaults | [Project dictionary](full.en.md#inputs) |
| Python classes, functions and callbacks | [Public API](full.en.md#api) |
| Result fields, inspection details and snapshots | [Path outputs](full.en.md#results) |
| Batch selection and replay | [Batch API](full.en.md#batch) |

<a id="checks"></a>
## 17. Troubleshoot before reporting

| Unexpected result | What to check |
| --- | --- |
| Many failures but little downtime | Work duration, redundancy, event timestamps and whether instantaneous work is intended. |
| No preventive work | First scheduled inspection, measurement units, initial age and failure priority at a tie. |
| Extra maintenance after switching | Delayed work, outstanding readings, triggers and the corrective policy on each position. |
| Same seed, different trajectory | Component order, package versions, custom random sources and any changed policy that consumes random draws. |
| Missing later periods | Compare actual `end_time` with the planned end and inspect `termination_reason`. |
| Non-advancing clock | Check time units, rounded durations, adaptive dates and repeated threshold crossings. |

Save the model, random seed, data version and observation window. Review assumptions with an engineer responsible for the system. For fitting and multiple paths, continue to the [input and batch guide](input-api.en.md).
