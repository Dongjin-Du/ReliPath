# Pipeline Scheduler

**Monte Carlo reliability and maintenance simulation**

How often will a system fail over 50 years? How much will inspections and replacements cost? Simulate a repairable system under a maintenance policy, inspect the distribution of outcomes and replay any path by ID. The discrete-event engine handles failures at their actual event times, including repeated failures between inspections.

[Download source ZIP](https://github.com/Dongjin-Du/pipeline-scheduler/archive/refs/heads/main.zip) · [Excel template](reliability_core/inputs/assets/template.xlsx) · [输入与批量模拟手册](docs/input-api.zh-CN.md) · [基座手册与事件字典](docs/manual.zh-CN.md) · [Input workbench](Input_Workbench.ipynb) · [Single-run walkthrough](Single_Run.ipynb)

## Start the local workbench

Use Python 3.10 or later. Extract the source ZIP and open [Input_Workbench.ipynb](Input_Workbench.ipynb) in local Jupyter. The first two code cells install the package and open the workbench in your browser. To start it from a terminal, run these commands in the extracted directory.

```console
python -m pip install .
python -m reliability_core.inputs
```

The workbench uses a local server on `127.0.0.1`. Begin with the synthetic three-section pipeline, enter values in the form or import a completed workbook. Select **批量模拟** to run multiple paths and download the raw CSV. Save the project as JSON and export results before stopping the server.

The editor, Excel reader and Python API share one compiler. Fit positive lifetime models with right censoring, compare them using binned Jensen–Shannon divergence, then inspect the component settings and dependence matrix before sampling. You can supply a table of pairwise correlations, a spatial kernel or a custom joint sampler.

```python
from reliability_core.inputs import example, prepare

project = prepare(example())
print(project.report["fits"]["S1"]["ranking"][0])
print(project.run().summary)
```

Use `prepare(load_excel("project.xlsx"))` with `load_excel` imported from `reliability_core.inputs` to read a completed template. The planned sample size is separate from the single path executed by `run()`. A ranking based on the same data used for fitting is a screening tool. Validate the model and tail behavior independently.

## Run a batch and inspect individual paths

```python
from reliability_core import Outputs
from reliability_core.inputs import example, prepare

project = prepare(example())
fields = Outputs(summary=("failures", "inspections", "replacements", "total_cost"),
                 periods=("failures",), period_ids=(1, 5, 10))
batch = project.run_many(outputs=fields, workers="auto")
print(batch.records[0])
print(batch.statistics()["metrics"]["total_cost"])
print(batch.replay(17).timeline(limit=5))
batch.to_csv("paths.csv")
```

The fitted system is reused across M independent paths. Keep each selected scalar in memory, aligned by path ID. Only requested periods and positions appear in the raw records. Replay uses the stored seed and original logging settings. Download CSV before clearing the batch or stopping the local server.

Use `python -m benchmarks.monte_carlo --runs 1000` from the project root to compare full single-run collection, selected fields and automatic parallelism. The benchmark checks every recorded field on every path. See the [execution and statistics guide](docs/input-api.zh-CN.md#batch) for performance settings and censoring conventions.

## A case you can check by hand

After installing the package, open [Single_Run.ipynb](Single_Run.ipynb) for a guided example or run this calculation.

```python
from reliability_core import Component, Cost, Policy, System, simulate

pipe = Component("A", life=3, policy=Policy(every=10, threshold=0.8),
                 cost=Cost(failure=10_000, maintenance=1_000, inspection=100))
result = simulate(System([pipe], end=11), seed=42)
print(result.timeline(codes=["E03", "E08"]))
assert result.summary["total_cost"] == 33_100
```

The pipe fails in years 3, 6 and 9. At the only inspection in year 10, the current pipe has consumed one third of its life. Instant replacements give zero downtime while all three failures still count.

## Control the size of the history

| Level | Retained information |
|---|---|
| NONE | Summary, per-position and per-period statistics, requested snapshots |
| CRITICAL | System failures, recoveries, common causes, cascades and termination |
| STANDARD (default) | Batches with member details for changes and a system state history |
| DETAILED | Also individual inspection readings and decisions |
| DEBUG | Also scheduling, aging and decision diagnostics |

Call `result.timeline(limit=10)` to preview batches, `result.details(event_id)` to inspect members, or `result.actions_for(event_id)` for linked maintenance. A yearly visit to 10,000 healthy positions over 50 years produces 500,000 component checks and 52 standard rows. Reuse the same seed and inputs to replay a path at another level.

## Scope and checks

The `reliability_core` package runs on the CPU. The fixed-horizon system failure estimate uses an exact one-sided binomial upper limit. Validate physical assumptions and model uncertainty independently. Automated policy search and GPU execution remain separate work.

Install with `python -m pip install ".[test]"` and run `python -m pytest -q`. Tests cover event clocks, logging invariance, topology, conditional lifetimes, correlated draws, recovery, snapshots, branching and an analytical exponential survival benchmark.

## Source layout

| Location | Contents |
|---|---|
| [reliability_core/](reliability_core/) | System models, discrete-event engine, lifetime sampling, batch execution, field selection and statistics |
| [reliability_core/inputs/](reliability_core/inputs/) | Input validation, lifetime fitting, dependence, Excel import and local web server |
| [reliability_core/inputs/assets/](reliability_core/inputs/assets/) | Browser interface and example workbook |
| [docs/](docs/) | Chinese API reference, engineering examples and event dictionary |
| [tests/](tests/) and [benchmarks/](benchmarks/) | Correctness checks and local performance comparisons |

## Historical version

The [original Streamlit prototype](https://github.com/Dongjin-Du/pipeline-scheduler/tree/archive/streamlit-prototype) is preserved with its own installation instructions and dependencies at [commit 32106226](https://github.com/Dongjin-Du/pipeline-scheduler/commit/3210622607a3861eab772ca4e74563f38bbc72a4). Its inspection-step model uses different event and cost conventions. Use that snapshot when revisiting earlier prototype results.
