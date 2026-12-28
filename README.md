# Pipeline Scheduler

**Monte Carlo reliability and maintenance simulation for repairable systems**

How much would more frequent inspections cost? Would they prevent a system outage? Model the lifetimes of individual components, specify how the system operates when components fail, and compare inspection and maintenance policies over a fixed horizon.

[**Download Windows x64 ZIP · 53 MiB**](https://raw.githubusercontent.com/Dongjin-Du/pipeline-scheduler/4ba5e3df7ea57cf609674194569192fb5d277510/PipelineScheduler-0.1.0-dev2-Windows-x64.zip) · [SHA-256](https://raw.githubusercontent.com/Dongjin-Du/pipeline-scheduler/4ba5e3df7ea57cf609674194569192fb5d277510/PipelineScheduler-0.1.0-dev2-Windows-x64.zip.sha256) · [Release notes](https://github.com/Dongjin-Du/pipeline-scheduler/releases/tag/v0.1.0-dev2) · [Excel template](reliability_core/inputs/assets/template.xlsx)

## Start here

| What you need | English | Simplified Chinese |
| --- | --- | --- |
| Run two policies, check the numbers and export results | [Engineer quick start](docs/quickstart.en.md) | [Engineer quick start](docs/quickstart.zh-CN.md) |
| Look up every input, output, public API and internal module | [Full manual](docs/full.en.md) | [Full manual](docs/full.zh-CN.md) |
| Fit lifetimes, specify dependence and run batches | [Input and batch guide](docs/input-api.en.md) | [Input and batch guide](docs/input-api.zh-CN.md) |
| Trace failures, inspections, repairs and policy changes | [Single-run guide](docs/manual.en.md) | [Single-run guide](docs/manual.zh-CN.md) |

**Offline reading.** Open the [bilingual HTML manual](docs/PipelineScheduler-Guide-EN-ZH.html) on GitHub and choose **Download raw file**. Open the saved file in your browser. It includes both guides, the worked examples, two importable projects and the Excel template. Use the language switch to keep your place.

**Windows 10 or 11, x64.** Extract the entire portable ZIP, keep `runtime` beside `PipelineScheduler.exe` and double-click the executable. The unsigned preview opens a Chinese-language interface in your default browser. The English quick start maps the buttons to their on-screen labels. The small `.sha256` file is an optional checksum. GitHub's source archives do not include the executable.

**Python 3.10 or newer.** Extract the [source ZIP](https://github.com/Dongjin-Du/pipeline-scheduler/archive/refs/heads/main.zip) and run the following commands in the directory containing `pyproject.toml`. You can also use the [input notebook](Input_Workbench.ipynb) or the [single-run notebook](Single_Run.ipynb).

```console
python -m pip install .
python -m reliability_core.inputs
```

The server listens on `127.0.0.1`. Save inputs as JSON and download the raw CSV before stopping it. Calculations and records stay on the local machine.

## Check the model by hand

A component lasts exactly three years. A failure costs 10,000, a replacement 1,000 and an inspection 100. Work is instantaneous. What happens over 11 years?

| Policy | Inspection rule | Failures | Replacements | Inspections | Total cost |
| --- | --- | ---: | ---: | ---: | ---: |
| [A](docs/examples/policy-A.json) | Every 10 years, replace at 80% consumed | 3 | 3 | 1 | 33,100 |
| [B](docs/examples/policy-B.json) | Every 2 years, replace at 60% consumed | 0 | 5 | 5 | 5,500 |

Policy A fails in years 3, 6 and 9. Policy B replaces the component at age two, when it has consumed two thirds of its life. Both have 100% availability because each replacement takes zero time. This small example checks accounting and shows why availability alone can hide failures. The assumed prices and lifetimes are synthetic.

## Estimate risk and inspect a path

The built-in project has three sections in series, spatial dependence, one right-censored observation and different inspection intervals. The input compiler fits candidate lifetime laws once. The executor reuses that system for each simulated path.

```python
from reliability_core import Outputs
from reliability_core.inputs import example, prepare

project = prepare(example())
fields = Outputs(
    summary=("system_failures", "inspections", "replacements", "total_cost"),
    components=("failures",), component_ids=("P3",),
    periods=("total_cost",), period_ids=(1, 5, 10),
)
batch = project.run_many(outputs=fields, runs=1000, workers="auto")
report = batch.statistics()
print(report["risk"])
print(report["metrics"]["total_cost"]["p95"])
print(batch.replay(17).timeline(limit=5))
batch.to_csv("paths.csv")
```

The risk estimate counts paths with at least one system failure. Its one-sided upper confidence bound assumes independent paths and a policy and sample size chosen in advance. Check lifetime tails, dependence and the failure definition against engineering evidence. Validate a policy selected during exploration on an independent batch.

## How it works

- **Inputs.** The workbook, local editor and Python dictionaries share [one compiler](reliability_core/inputs/preprocess.py). Lifetime fits use binned Jensen–Shannon divergence for screening. A Gaussian copula or a custom sampler supplies dependent lifetimes.
- **One path.** The [discrete-event engine](reliability_core/engine.py) handles failures between inspections, common shocks, cascades, nonzero work times and changes of policy. Structure and lifetime dependence are separate inputs.
- **Many paths.** The [executor](reliability_core/executor.py) assigns reproducible seeds, chooses CPU workers and retains selected scalar fields. [Postprocessing](reliability_core/postprocess.py) reports empirical distributions and an exact binomial risk bound.

The current model has no automatic policy optimizer, GPU execution, crew queues or inventory limits. Source and portable builds share the simulation model. The Windows launcher lives on the [portable branch](https://github.com/Dongjin-Du/pipeline-scheduler/tree/feature/windows-portable).

## Verification and history

Run these commands from the source root. The benchmark compares full collection, selected outputs and automatic parallel execution on the same paths.

```console
python -m pip install ".[test]"
python -m pytest -q
python -m benchmarks.monte_carlo --runs 1000
```

The [original Streamlit prototype](https://github.com/Dongjin-Du/pipeline-scheduler/tree/archive/streamlit-prototype) retains its own dependencies and inspection-step conventions at [commit 32106226](https://github.com/Dongjin-Du/pipeline-scheduler/commit/3210622607a3861eab772ca4e74563f38bbc72a4). Its event timing and cost rules differ from this implementation.
