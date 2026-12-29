# relipath · Full manual
[中文](full.zh-CN.md) · [Engineer quick start](quickstart.en.md) · [Project home](../README.md)

**0.1.0.dev4 · Python 3.10+ · Local CPU execution**

One **position** is one place in the system. Installing a new pump changes its **instance** and keeps its position. One **path** tracks the entire system across the observation window, including successive installations. A **batch** is M paths for one project. Define what counts as loss of service before choosing a maintenance policy.

| Task | Reference |
| --- | --- |
| Understand the calculation | [1. Architecture](#architecture) · [2. Project format](#project) |
| Specify the physical model | [3. Inputs](#inputs) · [4. Lifetimes](#life) · [5. Dependence and system logic](#structure) |
| Design a policy | [6. Inspection, work and stages](#policy) · [7. Clock and failure rules](#clock) |
| Extend or audit a path | [8. Python API](#api) · [9. Results](#results) · [10. Events](#events) |
| Estimate risk and cost | [11. Batch execution](#batch) · [12. Statistics and risk](#risk) |
| Integrate and check | [13. Local HTTP API](#http) · [14. Checks and limits](#checks) |

Worked examples accompany the [input and batch guide](input-api.en.md) and [single-run guide](manual.en.md). All examples use synthetic data.

<a id="architecture"></a>
## 1. From an asset inventory to a distribution

```text
.xlsx ── load_excel ──┐
JSON / editor ────────┼── prepare ── Prepared ── run ────── Result
Python dict ──────────┘               │                       ↑
                                      └── run_many ── Batch ── replay(id)
                                                        ├── records → CSV
                                                        └── statistics → risk + metrics
Python System ──────────────────────── simulate ──────────── Result
```

| Layer and implementation | Responsibility and data ownership |
| --- | --- |
| [schema](../reliability_core/inputs/schema.py) · [Excel](../reliability_core/inputs/excel.py) · [contract](../reliability_core/inputs/contract.py) | Read values, enforce names and types, resolve group and position settings in row order. |
| [prepare](../reliability_core/inputs/preprocess.py) · [fitting](../reliability_core/inputs/fitting.py) · [relations](../reliability_core/inputs/relations.py) · [planning](../reliability_core/inputs/planning.py) | Fit each referenced sample model once per preparation. Build ordered components, structure, sampler, stages, run plan and audit report. No trajectory is run here. |
| [models](../reliability_core/models.py) · [lifetime](../reliability_core/lifetime.py) · [engine](../reliability_core/engine.py) | A path owns a fresh set of units, random streams and a heap of event times. Events at one time are grouped by kind. Stale due times, inspection tickets and stage epochs are checked before use. |
| [records](../reliability_core/records.py) · [outputs](../reliability_core/outputs.py) | Counters accumulate as events occur. Logging controls detail. A projection selects scalar fields and resolves names before the batch starts. |
| [executor](../reliability_core/executor.py) · [sampling](../reliability_core/sampling.py) · [postprocess](../reliability_core/postprocess.py) | Assign seeds, reuse conditional quantiles where supported, collect rows in ID order and aggregate each metric over its observed values. |
| [web](../reliability_core/inputs/web.py) · [jobs](../reliability_core/inputs/jobs.py) · [assets](../reliability_core/inputs/assets/) | A loopback server manages one in-memory job. Forms send a copy of the inputs. Editing a form cannot alter a running batch. |

The [Windows controller](https://github.com/Dongjin-Du/ReliPath/tree/main/portable) starts a bundled Python process and opens the loopback URL. The controller manages child processes. The source installation uses a terminal or a Python server handle. Both run the same simulation model.

<a id="project"></a>
## 2. Project format and a complete run

For Windows startup, see the [quick start](quickstart.en.md). For source, run `python -m pip install .` in the repository root. The following Python blocks each run independently.

```python
from reliability_core.inputs import prepare

spec = {
    "system": {"n": 1, "end": 11, "seed": 42, "level": "DETAILED"},
    "defaults": {"family": "fixed", "p1": 3, "every": 10, "threshold": 0.8,
                 "failure_cost": 10000, "maintenance_cost": 1000, "inspection_cost": 100}
}
project = prepare(spec)
result = project.run()
assert result.summary["total_cost"] == 33100
assert result.summary["system_failures"] == 3
assert result.components["P1"]["instance"] == 4
assert result.periods[10]["inspection_cost"] == 100
print(result.timeline(codes=["E03", "E08"]))
```

A project is a mapping. Use `system` and `defaults` objects, six optional arrays of row objects an optional presentation object `layout` and, for dense dependence only, a top-level `matrix`. Unknown fields fail validation. Blank or null scalar entries are omitted. Use finite numbers, integer counts, 0/1 flags and case-sensitive identifiers. Use a single time unit, one currency and consistent spatial units. No automatic conversion, inflation or discounting occurs.

### Visual model and replay

**Project → Pump station** loads a synthetic example with two parallel pumps. **Model** edits the draft. Select a component to set its overrides and see its as-new survival law conditional on positive life. The plot uses age from zero, even when an installed component already has age. **Reset overrides** restores inherited values and clears that component's age. **Settings** exposes the input tables. Moving a block edits only the optional JSON `layout` object, keyed by component ID. Each value accepts a display `label` and drawing coordinates `x`, `y` within ±1,000,000. Physical coordinates, lifetime dependence and costs stay unchanged.

**Connect** takes an origin click and a destination click. Click a wire to remove it. Editing the wiring of a series or parallel diagram converts it to a directed network. The visual format reserves `@in` and `@out`, with one `unit:<id>` node per position. Each incoming edge requires its destination component. The final edge to OUT requires the last component again, using that same state and lifetime. Every drawn component must be reachable from IN and able to reach OUT. Check flow direction and redundancy before simulating. A bypass can keep a system operating after failure of a component. Use the tables for cut sets, K-out-of-N logic and networks with arbitrary edge labels. Their component inventory remains editable. Undo covers up to 15 diagram changes and resets after parameter edits.

**Simulation** keeps one batch on the server. **Save batch inputs** captures its normalized project and master seed even if the draft changes. Select a nonempty distribution bar and choose a path in the list. **Replay** reruns that seed on the submitted model at `DETAILED` level without snapshots. The scrubber follows event order, including events at the same time. A failed component can leave the system operational. Check E03 and E04 for system transitions. The side panel distinguishes cumulative cost through the current event from full-path totals. **Pin to compare** stores up to four summaries in the current tab. Export CSV and batch inputs before clearing raw records. Refreshing loses the draft and comparisons. A completed batch remains available until cleared or the local server exits.

### Excel and JSON

Use the [English template](../reliability_core/inputs/assets/template-en.xlsx) or the [Chinese template](../reliability_core/inputs/assets/template.xlsx). Keep all eight original worksheet names. Enter values in column B from row 5 on the first two sheets, leaving every key in C. Keep the English field names on row 5 of the other sheets and enter rows from 6. Remove example rows. Paste formulas as values. Use numeric times and text IDs to preserve leading zeros. The reader skips empty rows and rejects formulas. Limits are 8 MiB compressed, 32 MiB expanded and 256 archive entries. Avoid encryption and macros.

| Worksheet → key | Fields and row meaning |
| --- | --- |
| System / 系统设置 → `system` | Project, time, structure, dependence and run settings in section 3. |
| Defaults / 部件默认 → `defaults` | Shared component fields in section 3. |
| Components / 部件位置 → `components` | Required `id`. Optional `group`, `x`, `y`, `z`, `age`. Row order defines matrix indices. Unique IDs without commas. |
| Overrides / 局部设置 → `overrides` | `scope` is `group` or `component`. Supply matching `id`, a defaults key as `field` and its `value`. One assignment per scope, ID and field. |
| Samples / 寿命记录 → `samples` | `sample` group, positive `time`, `failed` 1 for an observed failure or 0 for right censoring. |
| Pairs / 相关关系 → `pairs` | Position IDs `left`, `right` and coefficient `rho`. Each unordered pair appears once. |
| Links / 结构事件 → `links` | `kind`, `source`, `target`, `id`. Meaning depends on the event type in section 5. |
| Stages / 维护阶段 → `stages` | Ordered `name`, `until`, `value` and optional `every`, `threshold`, `preventive`, `corrective`. See section 6. |

Resolve defaults → group → component, then apply the row age. Giving age both on a position row and as a component override is an error. Stage changes apply later. The web editor saves project JSON only. Archive the seed, software versions, selected outputs, CSV and any Python callbacks separately. Project files may contain raw observations.

<a id="inputs"></a>
## 3. All project fields

### `system`

| Field | Default or rule |
| --- | --- |
| `name` | Optional project label. |
| `n` | Positive integer. Inferred from rows if omitted. Without rows, supply n to create P1 through PN. |
| `start`, `end` | Start defaults to 0. End is required and strictly later. Both are absolute and included. |
| `time_unit`, `period` | Label `year` and positive reporting width 1. The interval controls accounting only. |
| `topology`, `k`, `source`, `sink` | Default `series`. See section 5 for the other four choices and required arguments. |
| `max_failures` | Blank allows unlimited system failures. Nonnegative integer m stops on failure m + 1. |
| `mode`, `kind` | Default `independent` and `spearman`. See section 5. |
| `rho`, `length`, `kernel` | Common coefficient in [−1, 1], positive correlation length, spatial kernel (default `exponential`). Used by the corresponding modes only. |
| `seed` | Nonnegative integer. Omit for a generated 48-bit seed. Record the value after validation. |
| `level`, `snapshots` | Default `STANDARD` and no snapshots. Unique absolute times within the horizon. Accept comma-separated text or a list. |
| `runs` | Positive planned number of paths, default 1. |
| `target`, `confidence` | With target in (0, 1), compute M for zero hits, overriding runs. One-sided confidence in (0, 1) defaults to 0.95. Ignored without target at preparation. |

### `defaults`

| Field | Effective setting |
| --- | --- |
| `family`, `p1`, `p2`, `sample` | Every position needs a lifetime family and the parameters or group in section 4. |
| `age`, `speed`, `failed` | Initial effective age 0, aging rate 1, initially failed flag 0. Age and speed are nonnegative. A flag of 1 triggers failure handling at start. |
| `every`, `at`, `continuous` | No inspections by default. Choose one positive interval, an increasing list of absolute times or ideal monitoring (1). Zero interval in the project disables periodic visits. |
| `on_failure_of` | No triggers by default. List of position IDs whose failure requests a check here. This and `at` accept comma-separated text or a list. |
| `threshold`, `noise` | Finite threshold 1.0. Independent additive zero-mean Gaussian reading error with nonnegative standard deviation 0 by default. |
| `preventive`, `corrective`, `extension` | Both actions default to `replace`. Extension actions require a positive amount. See section 6. |
| `inspection_duration`, `repair_duration`, `replacement_duration` | Time to read, extend life and replace respectively. All nonnegative, default 0. |
| `online` | Default 1 allows other positions to serve during work. Zero forces system downtime during work at this position. |
| `failure_cost`, `maintenance_cost`, `inspection_cost` | Nonnegative unit prices per component failure, work start and completed reading. Default 0 each. |

<a id="life"></a>
## 4. Lifetime laws and sample fitting

| `family` | Parameters in input units |
| --- | --- |
| `fixed` | `p1` = total effective lifetime, strictly greater than initial age. |
| `weibull` | Positive shape `p1`, positive scale `p2` in time units. |
| `lognormal` | Mean `p1` and positive standard deviation `p2` of natural log lifetime. |
| `exponential` | `p1` = positive rate per unit time. Mean life is 1/p1. |
| `gamma` | Positive shape `p1` and scale `p2`. Use scale in time units. |
| `fatigue` | Birnbaum–Saunders, positive shape `p1` and scale `p2`, location zero. |
| `normal` | Unconditional mean `p1` and positive standard deviation `p2`. Sampling conditions on survival past age, even at age zero. |
| `empirical` | Name a `sample` of complete lifetimes. Draw with equal observation weights among survivors. Repeated observations retain their weight. |
| `kde` | Name a complete `sample` with at least two distinct lifetimes. A Gaussian mixture in log time uses bandwidth sd(log t) × n^(−1/5). |
| `fit` | Name a `sample` with ≥3 actual failures at ≥2 distinct times. Accepts right-censored observations. Select the first ranked fit. |

For initial age a and survival function S, a uniform draw u gives the total limit L by `S(L) = S(a) × (1 − u)`. The model must have positive survival at a and return L > a. Age grows by speed × elapsed time only while the position is up. At zero speed, ordinary aging stops. Shocks can still damage the unit.

`compare_lifetimes` fits Weibull, lognormal, gamma, exponential and fatigue laws by default, with location fixed at zero. The exponential rate is failures divided by total exposure. Treat right censoring as non-informative. Split distinct failure times into at most `bins` ordered groups and use their last times as edges. Kaplan–Meier drops give interval mass, with remaining survival in a final open tail. Censors at a failure time stay in the risk set for that failure.

For observed mass P and fitted mass Q, let H = (P + Q)/2. The score in bits is `[KL₂(P,H) + KL₂(Q,H)] / 2`. Lower is better on this grid. The ranking uses the fitting data. Check tails, alternative binning and independent observations before adopting a law. Fit warnings include fewer than 20 observed failures or skipped candidates.

<a id="structure"></a>
## 5. Dependence, topology and joint events

The lifetime matrix describes **what is sampled together**. The topology specifies **whether service remains possible**. A shock forces damage at a time. A cascade propagates damage. Do not count one physical mechanism twice when calibrating them.

| `mode` | Required input and interpretation |
| --- | --- |
| `independent` | No matrix. Independent lifetime uniforms. |
| `constant` | Set `rho` on every off-diagonal entry. |
| `pairs` | At least one row. No self pairs. Unlisted pairs default to zero. |
| `matrix` | JSON/Python top-level `matrix` in component order. No dense matrix sheet in Excel. |
| `spatial` | All positions must supply the same nonempty subset of x, y, z. Let d be Euclidean distance. `exponential` gives exp(−d/length), `gaussian` gives exp(−(d/length)²). Python `kernel(d)` can supply a coefficient instead. |
| `custom` | Python only. Provide `dependence(seed, generation, n)` returning N uniforms in [0, 1). Return the same vector for the same inputs. |

Use `pairs` rows and `matrix` only in their respective modes. A correlation matrix is finite, N × N, symmetric, with unit diagonal. Convert each coefficient r to latent Gaussian correlation using `2 sin(πr/6)` for `spearman`, `sin(πr/2)` for `kendall` or r for `latent`. The converted matrix must be positive semidefinite. The latent coefficient is generally different from Pearson correlation of lifetimes. Ties and fixed lives limit the observable rank association.

Each position uses its own installation count, starting at 1. Generation g draws use the same vector for g even when installations occur on different dates. This does not condition a replacement on the current measured state of its neighbors.

| `topology` or `links.kind` | Rule |
| --- | --- |
| `series` / `parallel` | All positions / at least one position must be up. |
| `k_of_n` | At least `k` positions up, integer 1 through N. |
| `network` / `edge` | Service needs a directed route from system `source` to `sink`. A link maps `source` → `target` to one position `id`. One row per directed edge. The intact network must connect. |
| `cuts` / `cut` | Group rows by cut name in `source`, one position `id` per row. Loss occurs if all positions of any group are down. Leave `target` blank. |
| `shock` | `source` = absolute time within the window, `target` = shock label, `id` = affected position. Equal time and label form one event. Only up positions can be hit. |
| `cascade` | `source` = failed position, `id` = next position hit, `target` unused. No self or duplicate arcs. Propagate in rounds until no new damage. |

<a id="policy"></a>
## 6. Inspection, work and stage changes

A periodic schedule starts one interval after stage entry. Changing an instance does not reset this clock. A calendar `at` uses strictly increasing absolute times. The initial stage accepts a visit at the start. Later stages schedule future dates only. `on_failure_of` can request inspections in addition to periodic or calendar dates. Simultaneous requests for one position are merged. A unit that is down or awaiting a reading skips a new request.

At completion, compute effective age / current limit, apply the observation and error models and compare the reading with `threshold` using ≥. Measurements are not clipped. Failure before or at completion invalidates the pending reading and its fee. Continuous monitoring requires an actionable threshold strictly between zero and one, zero duration, exact observation, no triggers and no decision or scheduling callbacks. Only crossings count as inspections.

| Action | When work finishes |
| --- | --- |
| `replace` | Install a new instance at age zero. Clear earlier readings and sample the applicable law. A change in the upgrade schedule applies at installation. |
| `extend` | Add `extension` to the current limit for preventive work or to current age for corrective work. Keep the instance and age. |
| `relative` | As above, with increment `extension × original installation limit`. Repeated extensions do not compound the base. |
| `none` | No work starts. A failed position stays failed. Entering a stage does not automatically repair it. |

Bill component damage at failure, work at the start of each replacement or extension, and inspection at the completed reading. Work can span the horizon. During work the affected unit is unavailable and does not age. Other up units continue aging even if the system is down. No crew, stock or queue constraints are imposed.

**Stages.** Without rows the stage is `base`. Names must be unique. Each nonfinal row specifies `until` and `value`. Choose `time` for increasing absolute dates after start and up to end, `cost` for a positive cumulative total or `failures`, `system_failures`, `inspections`, `replacements` for positive integer cumulative counts. Leave both trigger fields blank on the last row. A threshold is evaluated after a physical batch. Costs can overshoot it and counters carry over. Several stages can pass at the same time.

Row edits apply to all positions and persist. Specifying `every` in a stage clears the calendar and continuous mode. It leaves joint inspection triggers intact. To stop routine and corrective work use `every=0`, `preventive="none"` and `corrective="none"`. Remove joint triggers as well if all inspections must cease. Pending work continues. A pending reading uses the policy in effect when it started.

<a id="clock"></a>
## 7. Event clock and failure rules

The event clock rounds to 12 decimal places in the chosen unit. Use intervals that still advance the clock after rounding. In one time batch the engine proceeds in this order.

1. Allocate elapsed downtime across reporting intervals and finish due work, including installation and reassessment.
2. Collect initial damage, due lifetime failures and shocks. Resolve cascades in rounds. Assess system failure before any instant correction. Exceeding `max_failures` stops the path here.
3. Resolve inspections and valid readings, then start preventive and corrective jobs. Apply zero-duration completions immediately.
4. Apply scheduled environmental changes. Check stage changes and `stop` at qualifying physical or transition batches. Capture a requested snapshot after same-time work settles if no terminal condition has fired.

A system failure begins when `failed_when(performance)` is true **and** at least one component is broken. Count entry once until recovery. Planned outages alone reduce availability without adding failures. Instant correction can produce a failure and recovery with zero downtime. A mixed outage can still meet both failure conditions. `online=False` can force downtime even at a positive structure score.

Period 1 includes the start. Later periods are (left, right]. An event exactly at year 3 belongs to period 3 if start is 0 and width is 1. The last period may be short. To stop at a precise time, use `end` or a timed stage. A custom predicate is checked at events, so it need not run at every calendar instant.

<a id="api"></a>
## 8. Public Python API

### `reliability_core.inputs`

| Call or object | Result and constraints |
| --- | --- |
| `example()`, `template_bytes(language="zh-CN")` | Fresh synthetic project dictionary and workbook bytes. Use `language="en"` for the English template. |
| `load_excel(source)` | Accept a filename, Path or bytes. Return a project dictionary. Call `prepare` next to validate the model. |
| `compare_lifetimes(times, failed=None, *, candidates=..., bins=8)` | Positive 1D times. Flags default to all failures. Choose distinct candidates from section 4's five fitted laws, integer bins ≥2. Returns `n`, `failures`, `censored`, `edges`, `observed`, `ranking` and `skipped`. Each ranking item has `family`, `parameters`, `js` and `mass`. Skipped candidates map to errors. |
| `pair_table(components, correlation)` | Evaluate `correlation(row_a, row_b)` once per unordered pair. Return a list ready for `pairs`. |
| `zero_event_runs(target, confidence=0.95)` | Return the minimum integer M for the zero-event design in section 12. |
| `prepare(spec, *, kernel=None, dependence=None, max_components=None)` | Return a `Prepared`. Optional position limit. The kernel and custom sampler require their associated modes. |
| `RunPlan(runs, seed, level, snapshots, target, confidence)` | Execution settings. Without a target both target and confidence are None at preparation. |
| `Prepared(system, plan, spec, report, matrix)` | Compiled `System`, `RunPlan`, normalized project, audit data and read-only input correlation matrix before conversion. The matrix is None for independent and custom sampling. |
| `Prepared.run(*, seed=None)`, `Prepared.run_many(**options)` | One `Result` using the plan seed unless overridden, or a `Batch` using the `execute` options below. |
| `launch(*, port=0, open_browser=True, on_exit=None)` | Start a background server. Port zero selects a free port. Use `editor.url`, `editor.batch` (completed batch or None) and `editor.close()`. |

`Prepared.report` contains `plan`, `order`, `resolved` (before stage changes and implicit model defaults), `fits` by sample, `warnings`, `versions` (NumPy and SciPy), `mode`, `kind`, `matrix_preview` (at most 10 × 10 or None) and `python_hooks` (names of injected functions). `Prepared.spec` contains the actual seed and generated positions. Supply external hooks again when loading it.

### `reliability_core`

Constructor defaults below use empty collections for optional lists and mappings. Asterisks mark keyword-only arguments. Use `Policy(every=None)` to disable periodic inspection in Python. The compiler translates a project interval of zero to None.

```text
simulate(system, *, seed=None, level="STANDARD", snapshots=()) -> Result
Component(name, life, policy=Policy(), cost=Cost(), age=0, failed=False,
          inspection_duration=0, repair_duration=0, replacement_duration=0,
          online=True, speed=1, upgrades=())
Cost(failure=0, maintenance=0, inspection=0)
Policy(every=None, at=(), threshold=1.0, preventive="replace", corrective="replace",
       observe=None, error=None, decide=None, next_time=None, on_failure_of=(),
       continuous=False)
Extension(amount, relative=False)
Reading(time, name, measured, previous)
System(components, end, start=0, time_unit="year", structure=series,
       failed_when=lost, bands=(), max_failures=inf, shocks=(), cascades={},
       stages=(Stage("base"),), dependence=None, environment_step=None,
       environment=None, load_transfer=None, stop=None, period=1)
Shock(time, targets, label="common cause")
Stage(name, policies={}, until=None)
Status(time, stage, failures, system_failures, replacements, repairs,
       inspections, visits, total_cost, performance)
Empirical(samples)   Factory(draw, key=None)   GaussianCopula(correlation, kind="spearman")
series(working)   parallel(working)   k_of_n(k)   cut_sets(*groups)   network(edges, source, sink)
```

- `Component.life` accepts a positive total lifetime, `Empirical`, a distribution with `sf(age)` and `isf(q)`, an object with `conditional(age, u)` returning a total limit, or `Factory`. `Factory.draw(rng)` returns a law per installation. With a key the first law for that key is reused across positions and generations within one path. `upgrades` is an increasing sequence of (date, law) pairs. Initial installation time is start − age.
- `Empirical.values` is the sorted tuple of positive samples, including repeated values. `Empirical.conditional(age, u)` returns a surviving total lifetime. `GaussianCopula.root` holds a factor of the latent correlation matrix. Reconstruct that matrix using `root @ root.T`.
- `GaussianCopula` is callable as `(seed, generation, n)`. `structure(working)` maps an ordered boolean tuple to a finite performance score. `series` and `parallel` evaluate directly. The other three helpers return functions. Cut groups contain zero-based position indices. A square integer network matrix uses −1 for no edge and zero-based position indices otherwise. Network source and sink are node indices. `failed_when(score)` defaults to score ≤ 0. `bands` are increasing performance boundaries, equality enters the higher band.
- Supply a sequence of `Shock` records or `shocks(rng)` returning a schedule once per path. Targets and `cascades` use position names. `environment(time, working)` starts at the initial tick and repeats every positive `environment_step`. Supply both together. `load_transfer(time, working)` runs on nonterminal system assessments. Each returns a mapping from names to nonnegative speeds or new continuous laws. Updates skip down units and failures already due.
- Hazard transfer requires `logsf` on both laws and `isf` on the new law. For cumulative hazard H = −log S, preserve `H_new(L_new) − H_new(age) = H_old(L_old) − H_old(age)`. A technology upgrade affects a future installation. Hazard transfer changes the active unit.
- `observe(fraction, age, time, rng)` returns the base reading. `error(rng, fraction, time)` adds a deviation. `decide(reading)` returns `"replace"`, `"none"` or `Extension`. `previous` is the prior measurement on this instance or None. `next_time(reading, rng)` schedules a strictly later absolute time or returns None. Provide a first visit. `Extension.draw(rng, limit)` evaluates a positive constant or `amount(rng, limit)` using the original installation limit, multiplying by that limit if relative.
- `Stage.policies` maps names to complete policies. Unlisted positions inherit their policies. `until` is an absolute time or a predicate `until(status)` except on the final stage, where it must be None. `stop(status)` returns true to terminate. `Status.repairs` counts extensions. Use callbacks with no hidden mutable state and draw from the supplied generators.

<a id="results"></a>
## 9. Single-path output dictionary

`Result(summary, components, periods, events, inspections, system_history, snapshots, debug)` stores dictionaries and lists. `summary` covers the entire observed path. `components[name]` aggregates one position across all generations. `periods[j]` aggregates one reached reporting period, starting at 1. Use these tables for accounting regardless of log level.

| All three tables | Meaning |
| --- | --- |
| `failures` | Damaged component instances, including repeat failures at a position. |
| `inspections` | Completed readings, one per component checked. |
| `preventive`, `corrective` | Replacement starts before failure and after failure respectively. |
| `replacements`, `extensions` | Total replacements = preventive + corrective. Extensions count separate life-extension jobs started. |
| `failure_cost`, `maintenance_cost`, `inspection_cost`, `total_cost` | Accrued amounts. Total equals the sum of the three categories. |
| `downtime` | System unavailable time in summary and periods. Non-up time of one position in components. Overlaps and redundancy prevent simple addition. |

| Scope | Meaning |
| --- | --- |
| `system_failures`, `visits` | Summary and periods only. Entries into system failure and batches of completed readings. One visit may contain many inspections. |
| `seed`, `start_time`, `end_time`, `time_unit` | Summary only. Actual seed and observation bounds, with the chosen time label. |
| `termination_reason` | Summary. `horizon` for the scheduled end, `failure_limit` when the allowance is exceeded, `stop_condition` for a user predicate. |
| `first_failure_time`, `censored` | Summary. Absolute first system failure time. If none observed, time is None and censored is True. |
| `uptime`, `availability` | Summary. Observed span minus downtime, and uptime divided by span. Availability is None at zero span. |
| `stage`, `performance`, `operating` | Summary. Final stage name, structure score and operating flag. |
| `state` | Component. `up`, `failed`, `preventive`, `corrective` or `extending`. The final three denote ongoing work. |
| `instance`, `installed` | Component. Current generation and its installation time. Until replacement completes these still identify the old unit. |
| `age`, `limit`, `remaining` | Component. Effective age, current total limit and remaining effective life. Broken units have zero remaining life. Calendar time depends on future speeds. |
| `last_inspection`, `last_measurement` | Component. Latest reading time and value for this instance. Both are None until a reading completes. |

### Trace a decision

```python
from reliability_core import Component, Policy, System, simulate

unit = Component("A", 10, policy=Policy(every=4, threshold=0.75))
r = simulate(System([unit], 12), seed=12, level="DETAILED", snapshots=(5,))
visit = next(e for e in r.events if e.code == "E08" and e.time == 8)
assert r.details(visit.id)[0].measured == 0.8
assert r.actions_for(visit.id)[0].code == "E09"
assert r.snapshots[5].resume().summary == r.summary
```

- `Result.timeline(*, codes=None, start=None, end=None, limit=25)` returns text. Both endpoints count. Pass one code or a collection. The positive display limit does not reduce stored history.
- `Result.details(event_id)` returns a tuple of members, or saved observations for E08. Missing event IDs raise KeyError. `Result.actions_for(event_id)` returns directly linked E09, E10 and E11 batches.
- `snapshots[t]` holds a `Snapshot` with `time`, pending work, generator states and the history prefix. `Snapshot.resume(*, stages=None)` returns a new Result. A replacement stage sequence starts at the snapshot. Preserve the prefix when checking total costs and subtract its totals for forward-only comparisons. Compare post-branch first failures using events if the original path has already failed.

<a id="events"></a>
## 10. History, diagnostics and event codes

`Level` accepts values 0–4. Pass a level or its name to `simulate`. `NONE` (0) keeps counters and requested snapshots. `CRITICAL` (1) keeps E03, E04, E06, E07, E16 and E17. `STANDARD` (2, default) keeps all event batches, member changes and system history. `DETAILED` (3) adds individual readings. `DEBUG` (4) adds diagnostics. Logging does not consume random draws.

| Code in `CODES` | When recorded |
| --- | --- |
| E01 | Start, with the number of positions. |
| E02 | Damage in one propagation round. Charge each damaged position. |
| E03 | Entry into system failure, including instant recovery cases. |
| E04 | Exit from system failure, linked to its entry. |
| E05 | Performance band change when the same assessment did not emit E03 or E04. |
| E06 | A shock hits at least one up position. See E02 for the damage charge. |
| E07 | A cascade propagates to another round of targets. |
| E08 | Batch of completed readings with the number checked, decisions and charge. |
| E09 | Preventive replacements start. |
| E10 | Corrective replacements start. |
| E11 | Life extensions start. Member details include the increment. |
| E12 | Nonzero-duration work finishes. Instant work has no separate completion row. |
| E13 | Policy overrides applied at a stage change. |
| E14 | Stage change, including the old and new names. |
| E15 | A replacement installs a new revision. |
| E16 | Early termination condition fired. |
| E17 | End of path, including an early end. |

```text
events[]          Event(id, time, stage, code, count, note, cost, parents, members)
event.members[]   Member(name, instance, before, after, age, limit, cost, added)
inspections[]     Observation(event_id, time, component, instance, true_fraction,
                              measured, threshold, action)
system_history[]  (time, performance, down, stage)
debug[]           (time, "schedule", kind, due)
                  (time, "process", counts_by_kind)
                  (time, "install", name, instance, age, limit)
                  (time, "aging", name, age, speed, limit)
                  (time, "decision", name, true_fraction, measured, threshold, action)
```

`Event.label` looks up `CODES[code]`. IDs are local to one path and may have gaps. `parents` may point to omitted events. `count` is the affected group size or a single system event. `cost` is the batch charge, so adding member amounts again would double count. State history records initialization and changes to performance or downtime status. A stage-only change may appear only in E14. In the observation table both extension variants use `extend`.

For 10,000 healthy positions checked annually for 50 years with no other changes, the default history stores 52 rows (start, 50 visits and end). There are 500,000 inspections. Detailed logging adds 500,000 readings. Use batch records for distributions and replay selected paths to inspect their history.

<a id="batch"></a>
## 11. Batch API, reproducibility and CSV

```text
Outputs(summary=DEFAULT_METRICS, components=(), periods=(),
        component_ids=None, period_ids=None)
execute(project, *, outputs=None, runs=None, workers="auto", extra=None,
        progress=None, cancelled=None, optimized=True, chunk_size=None) -> Batch
Batch(project, records, metrics, elapsed, workers)
summarize(batch, *, confidence=None) -> dict
```

```python
from reliability_core import Outputs, execute, summarize
from reliability_core.inputs import example, prepare

p = prepare(example())
selection = Outputs(summary=("total_cost", "system_failures"),
                    components=("remaining",), component_ids=("P1",),
                    periods=("inspections",), period_ids=(1, 5))
b = execute(p, outputs=selection, workers=1, runs=64)
row = b.records[16]
assert row["run_id"] == 17
assert row["component[P1].remaining"] == b.replay(17).components["P1"]["remaining"]
assert row["period[5].inspections"] == b.replay(17).periods[5]["inspections"]
print(summarize(b)["risk"])
b.to_csv("paths.csv")
```

| Argument | Behavior |
| --- | --- |
| `project`, `runs` | Use a Prepared project. A supplied run count overrides its plan for this call. Integer range 1 through 2⁴⁹ − 1. Memory limits are much smaller. |
| `outputs` | Use Outputs or a list/tuple of summary fields. See section 9. No duplicates. Choose at least one metric, including extras. `seed` is already present in every row. |
| `component_ids`, `period_ids` | Inside Outputs, limit to known names and 1-based integer periods. Omit to expand the selected fields over all positions or periods. |
| `workers` | `"auto"` chooses up to 8 available CPUs. A positive integer requests at most that many processes and no more than M. One runs serially. |
| `chunk_size` | Positive paths per parallel task or adaptive when omitted. |
| `optimized` | True skips unrequested detail, logs and snapshots while collecting selected results. False collects each full Result before extracting fields. |
| `extra` | Mapping of new identifier to `function(result)`. Return one finite number, boolean, string or None. Avoid reserved and summary names. Enables full Result collection. |
| `progress`, `cancelled` | Parent calls `progress(completed, total)` from zero. A true `cancelled()` raises `concurrent.futures.CancelledError` at a check. No partial Batch is returned. |

Default selected fields are `system_failures`, `failures`, `replacements`, `extensions`, `inspections`, `total_cost`, `downtime`, `availability` and `first_failure_time`. `Batch.records` is a list of dictionaries. Every row starts with `run_id`, `seed`, `end_time`, `termination_reason` and `censored`. The remaining columns use the exact metric names or `component[P1].remaining` and `period[5].inspections` syntax. A reached period with zero events has zero counts. An unreached period has None.

- `Batch.project` retains the prepared inputs. `metrics` names the columns to summarize. `elapsed` is execution time in seconds. `workers` reports the selected concurrency. `Batch.replay(run_id)` runs the stored seed with the original log level and snapshots. IDs start at 1 while the list starts at 0.
- Path 1 uses the plan seed. Later seeds are unique within the batch and assigned in ID order. Automatic mode can time up to eight initial paths to estimate useful parallelism. These paths count toward M. The parent queues at most two chunks per worker and collects in submission order. Worker processes restrict numerical library threads. Keep input, versions and callback behavior fixed for replay.
- `Batch.csv_chunks()` yields blocks of UTF-8 bytes, with a BOM at the start. `Batch.to_csv(path)` writes or replaces the file and returns a Path. None becomes an empty cell. Text beginning with a spreadsheet formula character after leading whitespace gets a protective apostrophe. Treat long seed values as text in spreadsheets.

<a id="risk"></a>
## 12. Statistics, censoring and risk

`Batch.statistics(*, confidence=None)` is equivalent to `summarize(batch, confidence=...)`. Supply a confidence in (0, 1). Omitting it uses the plan's value or 0.95. Return keys are `n` (completed paths), `metrics` (per-column reports), `risk` and `termination` (frequencies of stopping reasons).

| Report fields | Interpretation |
| --- | --- |
| `n`, `missing`, `kind` | Nonmissing count, missing count and type `empty`, `category` or `number`. Missing values never become zero. Summaries of first failure time cover observed failures only. |
| `mean`, `std`, `se` | Numeric mean, sample standard deviation with denominator n − 1 and standard error std/√n. The last two are None at n = 1. |
| `min`, `p05`, `median`, `p95`, `max` | Extremes and linearly interpolated percentiles. The central 90% describes variation between paths, distinct from uncertainty in their mean. |
| `frequencies` | Entries contain `value`, `count` and `fraction` among valid values. Used for categories, constants and integer ranges of width ≤30. |
| `histogram` | `edges` and `counts` for other numeric data. Up to min(24, ceil(√n)) bins. Intervals include the left endpoint and only the final interval includes its right endpoint. |
| `risk.hits`, `early`, `unknown` | Paths with any system failure, paths ending before the horizon, and early endings without a known failure respectively. |
| `risk.probability`, `confidence`, `upper` | Hits divided by all paths, one-sided confidence level and exact Clopper–Pearson upper bound. If unknown > 0, probability and upper are None. |
| `risk.target`, `below_target` | Planned probability threshold. The flag means upper is strictly below target. None when either operand is unavailable. |

For M independent paths and h paths with at least one system failure, the upper bound at confidence c is the c quantile of Beta(h + 1, M − h) when 0 < h < M. With all hits it is 1. With zero hits it is `1 − (1 − c)^(1/M)`. One path with six outages contributes one hit. This probability refers to the full modeled horizon, even when that horizon spans 50 years.

```python
from reliability_core.inputs import zero_event_runs
m = zero_event_runs(0.0001, confidence=0.95)
assert m == 29956
assert 1 - 0.05**(1/m) < 0.0001 <= 1 - 0.05**(1/(m-1))
```

The required 29,956 zero-hit paths assume a fixed policy, sample size and event definition. Screening many inspection intervals and choosing the best changes the inference. Use an independent confirmation batch with a fresh seed. The interval quantifies Monte Carlo sampling variation under the model. It excludes errors in model choice and calibration. For a full budget, let paths reach the horizon. Stopping at first failure discards later work and may omit the corrective work at that failure.

<a id="http"></a>
## 13. Local HTTP API and limits

`python -m reliability_core.inputs --port 0 --no-browser` prints the assigned URL. Use that exact `http://127.0.0.1:<port>` host. The server accepts an absent Origin or the matching origin only. Keep the service local. These endpoints back the browser and may change with the preview. Send UTF-8 JSON with `Content-Type: application/json` except for workbook imports. Use exact paths without a query string.

| Route | Request and response |
| --- | --- |
| `GET /`, `/app.js`, `/language.js`, `/diagram.js`, `/replay.js`, `/batch.js`, `/style.css` | Local interface and static resources. |
| `GET /guide`, `GET /template.xlsx`, `GET /template-en.xlsx` | Bilingual HTML manual and downloadable workbook bytes respectively. |
| `GET /schema` | `schema`, `example`, `pump` and `outputs`. The output catalog includes `summary`, `components`, `periods`, `defaults`, `max_workers` and `max_runs`. |
| `POST /import` | Raw XLSX bytes as `application/octet-stream`. Returns the parsed project. Validate separately. |
| `POST /prepare`, `POST /run` | Send the project directly. Both return `report`. Run also returns `summary` and a `timeline` preview of up to 15 batches. |
| `POST /curve` | Project with one component's resolved lifetime in `defaults` and optional `samples`. Returns age `x`, survival `y` and fitted `winner` or null. |
| `POST /trace` | Project → `run_id` (null), `project`, `summary` and ordered `events` including `observations`. Replay is limited to 25,000 events plus observations combined. |
| `POST /batch/project` | Send `id` to retrieve the completed batch's normalized project including seed. |
| `POST /batch/paths` | Send `id`, `metric`, zero-based `bin` and `offset`. Returns `id`, `total` and up to 20 `items` with `run_id`, `value`, `seed`. Uses unrounded edges, including the right edge only for the last bin. |
| `POST /batch/replay` | Send `id` and one-based `run_id`. Returns the trace for that path with its original seed in `summary`. |
| `POST /batch` | Send `project`, optional `outputs` using the five Outputs fields and optional `workers`. Returns the running job with its `id`. |
| `GET /batch` | Current job status, initially `{"state":"empty"}`. Optional `trend` lists completed counts and cumulative failure fractions in path order. Poll until the job is done, cancelled or in error. |
| `GET /batch/{id}/raw.csv` | Stream the CSV for the current completed ID. Unknown or unavailable batches return 404. |
| `POST /batch/cancel`, `POST /batch/clear` | Send `{"id":"…"}`. Cancellation is asynchronous. Wait for a terminal status before clearing. Both return status. |

A running job includes `state`, `id`, `completed`, `total`, `seed`, `name`, `start`, `end`, `unit`, `requested_workers` and `outputs`. Polling adds `elapsed` in seconds. A `done` job adds `workers`, `elapsed`, `statistics`, `preview` (up to five rows and 14 columns) and `columns`. `error` includes an error message. `cancelled` has no usable partial statistics. Only one job can be retained at a time. Clear before submitting another job.

```python
import json
from urllib.request import Request, build_opener, ProxyHandler
from reliability_core.inputs import launch

editor = launch(open_browser=False)
client = build_opener(ProxyHandler({}))
try:
    with client.open(editor.url + "schema", timeout=10) as response:
        spec = json.load(response)["example"]
    req = Request(editor.url + "prepare", data=json.dumps(spec).encode(),
                  headers={"Content-Type": "application/json"})
    with client.open(req, timeout=10) as response:
        assert json.load(response)["report"]["order"] == ["P1", "P2", "P3"]
finally:
    editor.close()
```

The Windows controller additionally enables `POST /exit`, using the session's `exit_token` from `GET /schema` in `X-Workbench-Token`. A valid request returns `{"closing":true}`. A source server enables this endpoint only when launched with an on_exit callback, which runs when a valid exit request arrives. Use the desktop exit control after exporting the batch.

**Limits.** Requests must be nonempty and at most 8 MiB. Up to 512 positions, 1,024 link rows, 20,000 detail rows across six tables, 50 stages and 10,000 periods. Browser seed and M must be below 2⁵³. Preview allows eight snapshots and checks a 15-second time budget. The web guard checks a per-path sum of at most 50,000 inspections, failures, extensions and replacements. A web batch allows 200,000 paths, min(8, available CPUs) workers, 2,000 columns and 4,000,000 cells including identifiers. Use the Python API when these limits bind.

Validation normally returns HTTP 400 with `error`. Check the host or origin for 403, route or batch ID for 404, and media type for 415. A background job can enter `error` after a successful submission.

<a id="checks"></a>
## 14. Verification and engineering limits

1. Run the two [quick-start checks](quickstart.en.md). Check that component costs and period costs each sum to the path total. Overlapping component downtime is not additive.
2. For independent exponential components in series with no interventions or shocks, check the probability of at least one failure over duration T against `1 − exp(−T × sum(rates))`. Confirm that each position uses the intended age, failure law and clock.
3. Compare `workers=1` and automatic execution using identical seeds. Check a row against `replay`. If a path fails, note its ID and seed, replay with the full model and check durations against clock precision. Avoid comparing random results across dependency versions without verification.
4. For an audit, retain the input files, normalized spec, fit rankings, software versions, policy, selected metrics, seed and CSV. A Monte Carlo result depends on the specified model. It cannot certify safety. Policy search, resource scheduling and GPU execution are outside this version.

[Input and batch examples](input-api.en.md) · [Single-run examples](manual.en.md) · [Back to the top](#architecture)
