"""Time the complete execution loop on identical paths, excluding fitting and export."""

from __future__ import annotations

import argparse
from statistics import median
from time import perf_counter

from reliability_core.inputs import example, prepare


def benchmark(runs, repeats):
    project = prepare(example())
    print("Synthetic 3-position line; 30 years; seed 42; paths:", runs, flush=True)
    reference = None
    for name, options in (
        ("Full result, one process", dict(workers=1, optimized=False)),
        ("Selected fields, one process", dict(workers=1)),
        ("Selected fields, automatic", dict(workers="auto")),
    ):
        elapsed = []
        analyses = []
        for _ in range(repeats):
            batch = project.run_many(runs=runs, **options)
            elapsed.append(batch.elapsed)
            if reference is None:
                reference = batch.records
            elif batch.records != reference:
                raise AssertionError("Per-path outputs changed")
            start = perf_counter()
            stats = batch.statistics()
            analyses.append(perf_counter() - start)
        print(
            f"{name:34} {batch.workers} process(es)  "
            f"paths {median(elapsed):.3f}s  stats {median(analyses):.3f}s  "
            f"paths with failure {stats['risk']['hits']}",
            flush=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=1000)
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    benchmark(args.runs, args.repeats)
