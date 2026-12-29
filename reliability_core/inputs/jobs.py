"""One cancellable in-memory batch per local workbench."""

from __future__ import annotations

import threading
from concurrent.futures import CancelledError
from dataclasses import replace
from secrets import token_hex
from time import perf_counter

from loky import cpu_count

from ..executor import execute
from ..outputs import COMPONENT, DEFAULT_METRICS, PERIOD, SUMMARY, Outputs, Projection

MAX_WORKERS = min(cpu_count(), 8)
MAX_CELLS = 4_000_000
MAX_RUNS = 200_000
CATALOG = dict(
    summary=SUMMARY,
    components=COMPONENT,
    periods=PERIOD,
    defaults=DEFAULT_METRICS,
    max_workers=MAX_WORKERS,
    max_runs=MAX_RUNS,
)


def _guard(status):
    if status.inspections + status.failures + status.repairs + status.replacements > 50000:
        raise ValueError("单条路径超过网页的 50,000 件次限制，请缩短时段或使用 Python API")
    return False


class Jobs:
    def __init__(self):
        self.lock = threading.Lock()
        self.info = {"state": "empty"}
        self.batch = None
        self.thread = None
        self.stop = threading.Event()

    def start(self, project, options, workers):
        if not isinstance(options, dict):
            raise ValueError("outputs 应是字段选择表")
        if workers != "auto" and (type(workers) is not int or not 1 <= workers <= MAX_WORKERS):
            raise ValueError(f"workers 须为 auto 或 1 到 {MAX_WORKERS}")
        total = project.plan.runs
        if total > MAX_RUNS:
            raise ValueError(f"网页单批最多 {MAX_RUNS:,} 条，请使用 Python API")
        system = project.system
        if (system.end - system.start) / system.period > 10000:
            raise ValueError("网页支持至多 10,000 个汇总区间")
        selection = Outputs(**options)
        Projection(system, selection, max_columns=min(2000, MAX_CELLS // total))
        with self.lock:
            if self.info["state"] != "empty":
                raise ValueError("已有批次，请先导出并清除旧批次")
            self.stop = threading.Event()
            self.started = perf_counter()
            self.info = dict(
                state="running",
                id=token_hex(12),
                completed=0,
                total=total,
                seed=project.plan.seed,
                name=project.spec["system"].get("name", "未命名项目"),
                start=system.start,
                end=system.end,
                unit=system.time_unit,
                requested_workers=workers,
                outputs=options,
            )
            self.thread = threading.Thread(
                target=self._run, args=(project, selection, workers), daemon=True
            )
            self.thread.start()
            return dict(self.info)

    def _progress(self, completed, total):
        with self.lock:
            self.info["completed"] = completed

    def _run(self, project, selection, workers):
        count = hits = unknown = 0
        step = max(1, project.plan.runs // 100)
        points = []

        def observe(rows):
            nonlocal count, hits, unknown
            for record in rows:
                count += 1
                hits += not record["censored"]
                unknown += record["censored"] and record["end_time"] < round(project.system.end, 12)
                if count % step == 0 or count == project.plan.runs:
                    points.append([count, None if unknown else hits / count])
            if (points and count == points[-1][0]) or len(rows) > 1:
                with self.lock:
                    self.info["trend"] = list(points)

        try:
            guarded = replace(project, system=replace(project.system, stop=_guard))
            batch = execute(
                guarded,
                outputs=selection,
                workers=workers,
                cancelled=self.stop.is_set,
                progress=self._progress,
                _observe=observe,
            )
            batch.project = project
            stats = batch.statistics()
            preview = [dict(list(row.items())[:14]) for row in batch.records[:5]]
            with self.lock:
                if self.stop.is_set():
                    raise CancelledError
                self.batch = batch
                self.info.update(
                    state="done",
                    workers=batch.workers,
                    elapsed=batch.elapsed,
                    statistics=stats,
                    preview=preview,
                    columns=len(batch.records[0]),
                )
        except CancelledError:
            with self.lock:
                self.info.update(state="cancelled")
        except Exception as exc:
            with self.lock:
                self.info.update(state="error", error=str(exc))

    def status(self):
        with self.lock:
            status = dict(self.info)
            if status["state"] == "running":
                status["elapsed"] = perf_counter() - self.started
            return status

    def control(self, action, key):
        with self.lock:
            if not key or key != self.info.get("id"):
                raise ValueError("该批次已失效，请刷新")
            if action == "cancel":
                if self.info["state"] == "running":
                    self.stop.set()
            elif action == "clear":
                if self.info["state"] == "running":
                    raise ValueError("请先停止正在运行的批次")
                self.batch = None
                self.info = {"state": "empty"}
            return dict(self.info)

    def fetch(self, key):
        with self.lock:
            return self.batch if key == self.info.get("id") else None

    def close(self):
        self.stop.set()
        if self.thread:
            self.thread.join(timeout=5)
        self.batch = None
