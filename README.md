# Monte Carlo reliability simulation

Simulate repeated lifetimes of a repairable system under a maintenance policy. The discrete-event engine processes each failure at its event time, including multiple replacements between inspections.

[输入 API 手册](docs/input-api.zh-CN.md) · [基座手册与事件字典](docs/manual.zh-CN.md) · [Input workbench](Input_Workbench.ipynb) · [Single-run walkthrough](Single_Run.ipynb)

## Build a project locally

Download this branch and open [Input_Workbench.ipynb](Input_Workbench.ipynb) in a local Jupyter session. Alternatively, install with `python -m pip install .` and start the editor with `python -m reliability_core.inputs`. The local browser interface includes a synthetic project, a [downloadable Excel template](reliability_core/inputs/assets/template.xlsx), JSON import and export, a single-run preview and a batch dashboard with downloadable per-path CSV.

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

Use Python 3.10+ with NumPy and SciPy. Open the notebook from the repository root or install the package locally with `python -m pip install .`.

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

This development branch adds the CPU package `reliability_core` for input preparation, event simulation, Monte Carlo execution and statistics. The fixed-horizon system failure estimate uses an exact one-sided binomial upper limit. Validate physical assumptions and model uncertainty independently. Automated policy search and GPU execution remain separate work.

Install with `python -m pip install ".[test]"` and run `python -m pytest -q`. Tests cover event clocks, logging invariance, topology, conditional lifetimes, correlated draws, recovery, snapshots, branching and an analytical exponential survival benchmark.

## Legacy Streamlit prototype

The existing `app.py` and `core/` still use the older inspection-step simulation. Its displayed cost omits emergency replacements and its search does not enforce a failure probability constraint. Use the notebook above to exercise the new engine. The following instructions apply only to the prototype.

<details>
<summary>Original prototype documentation</summary>

# 🔧 Pipeline Inspection Scheduler

> Reliability-constrained, cost-optimal inspection and replacement planning for pipeline systems — based on the **Bricks Model** (Davis et al. 2021).

![Python](https://img.shields.io/badge/python-3.9%2B-blue)
![Streamlit](https://img.shields.io/badge/streamlit-1.32%2B-red)
![License](https://img.shields.io/badge/license-MIT-green)

---

## What it does

Given a pipeline system, this tool computes the **optimal inspection schedule** and provides a **full cost estimate** over a planning horizon by:

1. Modeling each pipe segment's remaining useful life (RUL) as a random draw from a chosen distribution
2. Simulating the system over time using the **Bricks Model** — segments age, fail, or get replaced at inspection
3. Finding the best inspection interval via **Monte Carlo optimization** or an **adaptive convergence** algorithm
4. Reporting how many inspections and replacements are needed each year and the total cost

---

## Inputs

| Parameter | Description |
|---|---|
| **Number of segments** | Total pipe segments in the system |
| **RUL distribution** | Birnbaum-Saunders, Weibull, Normal, or Lognormal |
| **Distribution parameters** | Shape, scale, mean, std, etc. depending on type |
| **Replacement threshold** | Replace at inspection if remaining RUL / original RUL < threshold |
| **Planning horizon** | Number of years to simulate (e.g. 50 years) |
| **Costs** | Inspection cost per segment, replacement cost per segment |

## Outputs

- **Optimal inspection interval** (first interval + converged steady-state interval)
- **Full inspection schedule** — year-by-year table with # inspected, # replaced, costs
- **Cost estimation** — cumulative cost, breakdown by inspection vs. replacement
- **Charts** — replacement rate over time, cost over time, interval convergence
- **CSV export** of the full schedule

---

## Quickstart

```bash
# 1. Clone
git clone https://github.com/Dongjin-Du/pipeline-scheduler.git
cd pipeline-scheduler

# 2. Install dependencies
pip install -r requirements.txt

# 3. Run
streamlit run app.py
```

Then open [http://localhost:8501](http://localhost:8501) in your browser.

---

## Project Structure

```
pipeline-inspection-scheduler/
│
├── app.py                   # Streamlit web UI
├── requirements.txt
│
└── core/
    ├── __init__.py
    ├── distributions.py     # RUL distribution models (BS, Weibull, Normal, Lognormal)
    ├── simulation.py        # Bricks model, Monte Carlo optimizer, adaptive scheduler
    └── plotting.py          # Matplotlib chart generators
```

---

## Supported RUL Distributions

| Distribution | Parameters | Best for |
|---|---|---|
| **Birnbaum-Saunders** (Fatigue Life) | Shape α, Scale β | Corrosion fatigue — the model from Jangala et al. 2024 |
| **Weibull** | Shape k, Scale λ | General wear-out failure (k > 1) |
| **Normal** | Mean μ, Std σ | Symmetric aging around a known mean life |
| **Lognormal** | Log-mean μ, Log-std σ | Right-skewed lifetimes |

---

## Scheduling Modes

### Adaptive (Paper Method)
Mirrors the behavior described in the paper: starts with short inspection intervals, then adaptively widens them as the replacement rate stabilizes. Reports the *first interval* and the *converged steady-state interval*.

### Optimized (Monte Carlo)
Tries a grid of fixed inspection intervals, runs `n_mc_trials` simulations for each, picks the interval with the lowest average total cost over the planning horizon.

---

## Bricks Model (brief)

Each segment is assigned an independent RUL drawn from the chosen distribution at installation. At each inspection:
- Segments whose `remaining_RUL / original_RUL < threshold` are **replaced** (new RUL drawn)
- Segments that fail between inspections are replaced immediately (emergency)

The system converges to a steady-state health distribution as old cohorts of pipes are replaced over time.

---

## References

- Davis, P. et al. (2021). *Pipeline service life estimation based on the bricks model*
- Jangala, R. et al. (2024). *Probabilistic external corrosion fatigue life (RUL) estimation*
- Birnbaum, Z.W. & Saunders, S.C. (1969). *A new family of life distributions*

---

## License

MIT

</details>
