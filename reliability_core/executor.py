"""Ordinary Monte Carlo with deterministic path IDs, bounded work queues and replay."""

from __future__ import annotations

import csv
import io
from collections import deque
from concurrent.futures import CancelledError, TimeoutError
from dataclasses import dataclass, field
from pathlib import Path
from time import perf_counter
from typing import TYPE_CHECKING

import numpy as np
from loky import ProcessPoolExecutor, cpu_count

from .engine import _Engine
from .outputs import Projection
from .records import Level
from .sampling import prepare_draws

if TYPE_CHECKING:
    from .inputs import Prepared


def _jobs(seed, count):
    # Path 1 matches the interactive preview. All other seeds fit in 15 decimal
    # digits so spreadsheet imports preserve them. Resolve collisions in ID order.
    source = np.random.default_rng([seed, 97143])
    seen = {seed}
    yield 1, seed
    for i in range(2, count + 1):
        value = int(source.integers(1 << 49))
        while value in seen:
            value = int(source.integers(1 << 49))
        seen.add(value)
        yield i, value


def _csv_value(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


@dataclass
class Batch:
    """A completed in-memory batch. CSV never materializes an extra copy of all rows."""

    project: Prepared = field(repr=False)
    records: list[dict] = field(repr=False)
    metrics: tuple[str, ...]
    elapsed: float
    workers: int

    def replay(self, run_id):
        if type(run_id) is not int or not 1 <= run_id <= len(self.records):
            raise ValueError("run_id 超出范围")
        return self.project.run(seed=self.records[run_id - 1]["seed"])

    def statistics(self, *, confidence=None):
        from .postprocess import summarize

        return summarize(self, confidence=confidence)

    def csv_chunks(self):
        buffer = io.StringIO(newline="")
        writer = csv.writer(buffer)
        fields = tuple(self.records[0])
        buffer.write("\ufeff")
        writer.writerow(fields)
        for row in self.records:
            writer.writerow(_csv_value(row[k]) for k in fields)
            if buffer.tell() >= 65536:
                yield buffer.getvalue().encode("utf-8")
                buffer.seek(0)
                buffer.truncate()
        if buffer.tell():
            yield buffer.getvalue().encode("utf-8")

    def to_csv(self, path):
        target = Path(path)
        with target.open("wb") as out:
            out.writelines(self.csv_chunks())
        return target


class _Runner:
    def __init__(self, system, plan, projection, optimized):
        self.system = system
        self.plan = plan
        self.select = projection
        self.fast = optimized and not projection.extra
        self.draws = prepare_draws(self.system) if self.fast else None

    def __call__(self, job):
        run_id, seed = job
        try:
            if self.fast:
                result = _Engine(
                    self.system,
                    seed,
                    Level.NONE,
                    (),
                    component_ids=self.select.component_ids,
                    period_ids=self.select.period_ids,
                    draws=self.draws,
                ).run()
            else:
                from .engine import simulate

                result = simulate(
                    self.system, seed=seed, level=self.plan.level, snapshots=self.plan.snapshots
                )
            return self.select.record(run_id, result)
        except Exception as exc:
            raise RuntimeError(f"路径 {run_id} (seed={seed}) 运行失败 · {exc}") from exc


_worker = None


def _init_worker(system, plan, projection, optimized):
    global _worker
    _worker = _Runner(system, plan, projection, optimized)


def _run_chunk(jobs):
    return [_worker(job) for job in jobs]


def _check_cancel(cancelled):
    if cancelled is not None and cancelled():
        raise CancelledError("已取消，未将部分路径计入统计")


def _parallel(project, projection, optimized, workers, jobs, size, cancelled):
    from itertools import islice

    # A separate, spawn-safe pool also works in notebooks and the web server.
    # The fitted system crosses process boundaries once per worker, not per path.
    pool = ProcessPoolExecutor(
        max_workers=workers,
        initializer=_init_worker,
        initargs=(project.system, project.plan, projection, optimized),
        env={
            k: "1"
            for k in (
                "OPENBLAS_NUM_THREADS",
                "OMP_NUM_THREADS",
                "MKL_NUM_THREADS",
                "VECLIB_MAXIMUM_THREADS",
                "BLIS_NUM_THREADS",
            )
        },
    )
    pending = deque()
    finished = False
    try:
        while True:
            _check_cancel(cancelled)
            while len(pending) < workers * 2:
                chunk = list(islice(jobs, size))
                if not chunk:
                    break
                pending.append(pool.submit(_run_chunk, chunk))
            if not pending:
                finished = True
                break
            try:
                values = pending[0].result(timeout=0.15)
            except TimeoutError:
                continue
            pending.popleft()
            yield values
    finally:
        pool.shutdown(wait=True, kill_workers=not finished)


def execute(
    project,
    *,
    outputs=None,
    runs=None,
    workers="auto",
    extra=None,
    progress=None,
    _observe=None,
    cancelled=None,
    optimized=True,
    chunk_size=None,
):
    """Run a prepared model M times. Progress receives (completed, requested)."""
    total = project.plan.runs if runs is None else runs
    if type(total) is not int or not 1 <= total < 1 << 49:
        raise ValueError("runs 必须是介于 1 与 2^49−1 的整数")
    if workers != "auto" and (type(workers) is not int or workers < 1):
        raise ValueError("workers 必须为 auto 或正整数")
    if chunk_size is not None and (type(chunk_size) is not int or chunk_size < 1):
        raise ValueError("chunk_size 必须为正整数")
    _check_cancel(cancelled)
    start = perf_counter()
    projection = Projection(project.system, outputs, extra)
    jobs = _jobs(project.plan.seed, total)
    records = []

    observed = 0

    def report():
        nonlocal observed
        if _observe and len(records) > observed:
            _observe(records[observed:])
            observed = len(records)
        if progress:
            progress(len(records), total)

    report()
    auto = workers == "auto"
    count = min(8, cpu_count(), total) if auto else min(workers, total)
    if auto or count == 1:
        runner = _Runner(project.system, project.plan, projection, optimized)
        if count > 1:
            # Time real paths, reuse every pilot observation, never stop on outcomes.
            before = perf_counter()
            for _ in range(min(8, total)):
                _check_cancel(cancelled)
                records.append(runner(next(jobs)))
            seconds = (perf_counter() - before) / len(records)
            remaining = total - len(records)
            count = min(count, max(1, int(remaining * seconds / 2)), max(1, remaining // 2))
            report()
    if count == 1:
        for job in jobs:
            _check_cancel(cancelled)
            records.append(runner(job))
            report()
    else:
        size = chunk_size or max(1, min(128, (total - len(records)) // (count * 12)))
        if auto and chunk_size is None:
            size = min(size, max(1, int(0.20 / max(1e-9, seconds))))
        for group in _parallel(project, projection, optimized, count, jobs, size, cancelled):
            records.extend(group)
            report()
    _check_cancel(cancelled)
    return Batch(project, records, projection.metrics, perf_counter() - start, count)
