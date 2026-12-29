"""Local-only input editor and in-memory Monte Carlo workbench."""

from __future__ import annotations

import json
import secrets
import threading
import time
import webbrowser
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from pathlib import Path

from .excel import MAX_BYTES, load_excel, template_bytes
from .jobs import CATALOG, Jobs
from .preprocess import prepare
from .schema import SCHEMA, TABLES, example
from .visual import replay, select_paths, survival, trace


def guide_html():
    """Use the same bilingual handbook in the source tree, wheel and portable app."""
    source = files(__package__).joinpath("assets", "relipath-guide.html")
    if not source.is_file():
        source = Path(__file__).resolve().parents[2] / "docs/relipath-guide.html"
    return source.read_text(encoding="utf-8")


def _guarded_run(project):
    system = project.system
    if (system.end - system.start) / system.period > 10000 or len(project.plan.snapshots) > 8:
        raise ValueError("网页试跑最多 10,000 个汇总区间和 8 个快照，更多请用 Python")
    started = time.monotonic()

    def guard(status):
        count = status.inspections + status.failures + status.repairs + status.replacements
        if count > 50000 or time.monotonic() - started > 15:
            raise ValueError("试跑超出网页预览范围，请缩短时段或使用 Python API")
        return False

    return replace(project, system=replace(system, stop=guard)).run()


def _preview(project):
    result = _guarded_run(project)
    return {"summary": result.summary, "timeline": result.timeline(limit=15)}


def _process(route, payload, jobs):
    if route == "/import":
        return load_excel(payload)
    raw = json.loads(payload.decode("utf-8-sig"))
    if not isinstance(raw, dict):
        raise ValueError("Expected a project or query object")
    if route == "/batch/project":
        batch = jobs.fetch(raw.get("id"))
        if not batch:
            raise ValueError("Batch unavailable")
        spec = batch.project.spec
        return {**spec, "system": {**spec["system"], "seed": batch.project.plan.seed}}
    if route == "/batch/paths":
        return select_paths(jobs, raw)
    if route == "/batch/replay":
        return replay(jobs, raw, _guarded_run)
    if route in {"/batch/cancel", "/batch/clear"}:
        return jobs.control(route.rsplit("/", 1)[1], raw.get("id"))
    if route == "/batch":
        if set(raw) - {"project", "outputs", "workers"}:
            raise ValueError("需要 project、outputs、workers")
        options, workers = raw.get("outputs", {}), raw.get("workers", "auto")
        raw = raw.get("project")
    if not isinstance(raw, dict) or any(not isinstance(raw.get(k, []), list) for k in TABLES):
        raise ValueError("请选择项目 JSON")
    if len(raw.get("links", [])) > 1024 or sum(len(raw.get(k, [])) for k in TABLES) > 20000:
        raise ValueError("网页最多 1,024 条结构事件、20,000 条明细，请使用 Python API")
    if len(raw.get("stages", [])) > 50:
        raise ValueError("网页最多 50 个阶段")
    if route == "/curve":
        return survival(raw)
    project = prepare(raw, max_components=512)
    if project.plan.seed >= 2**53 or project.plan.runs >= 2**53:
        raise ValueError("网页端 seed 和 M 需小于 2^53，请用 Python 保留更大整数")
    if route == "/batch":
        return jobs.start(project, options, workers)
    if route == "/trace":
        return trace(project, _guarded_run)
    response = {"report": project.report}
    if route == "/run":
        response.update(_preview(project))
    return response


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _valid(self):
        host = f"127.0.0.1:{self.server.server_port}"
        return self.headers.get("Host") == host and self.headers.get("Origin") in (
            None,
            "http://" + host,
        )

    def _send(self, content, mime="application/json; charset=utf-8", code=200):
        if isinstance(content, str):
            content = content.encode()
        if not isinstance(content, bytes):
            content = json.dumps(content, ensure_ascii=False, allow_nan=False).encode()
        # Authorize only the manual's navigation script, never arbitrary inline scripts.
        policy = ""
        if self.path == "/guide" and code == 200:
            nonce = secrets.token_urlsafe(24)
            content = content.replace(
                b'<script id="guide-controls">', f'<script nonce="{nonce}">'.encode(), 1
            )
            policy = f"script-src 'nonce-{nonce}'; "
        self.send_response(code)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            policy
            + "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'",
        )
        if self.path in {"/template.xlsx", "/template-en.xlsx"}:
            suffix = "-en" if self.path == "/template-en.xlsx" else ""
            self.send_header(
                "Content-Disposition", f'attachment; filename="reliability-input{suffix}.xlsx"'
            )
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self):
        if not self._valid():
            return self.send_error(403)
        if self.path in {"/template.xlsx", "/template-en.xlsx"}:
            return self._send(
                template_bytes("en" if self.path == "/template-en.xlsx" else "zh-CN"),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        if self.path == "/schema":
            return self._send(
                dict(
                    schema=SCHEMA,
                    example=example(),
                    pump=json.loads(
                        files(__package__)
                        .joinpath("assets", "pump-station.json")
                        .read_text(encoding="utf-8")
                    ),
                    outputs=CATALOG,
                    exit_token=self.server.exit_token,
                )
            )
        if self.path == "/batch":
            return self._send(self.server.jobs.status())
        if self.path.startswith("/batch/") and self.path.endswith("/raw.csv"):
            key = self.path[len("/batch/") : -len("/raw.csv")]
            batch = self.server.jobs.fetch(key)
            if batch is None:
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", f'attachment; filename="paths-{key}.csv"')
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            try:
                self.wfile.writelines(batch.csv_chunks())
            except (BrokenPipeError, ConnectionResetError):
                pass
            return
        if self.path == "/guide":
            return self._send(guide_html(), "text/html; charset=utf-8")
        assets = {
            "/": ("index.html", "text/html"),
            "/app.js": ("app.js", "text/javascript"),
            "/diagram.js": ("diagram.js", "text/javascript"),
            "/replay.js": ("replay.js", "text/javascript"),
            "/language.js": ("language.js", "text/javascript"),
            "/batch.js": ("batch.js", "text/javascript"),
            "/style.css": ("style.css", "text/css"),
        }
        if self.path not in assets:
            return self.send_error(404)
        name, mime = assets[self.path]
        return self._send(
            files(__package__).joinpath("assets", name).read_bytes(), mime + "; charset=utf-8"
        )

    def do_POST(self):
        if not self._valid():
            return self.send_error(403)
        if self.path == "/exit" and self.server.on_exit is not None:
            # Only a page from this particular desktop session can request exit.
            token = self.headers.get("X-Workbench-Token", "")
            if not token.isascii() or not secrets.compare_digest(token, self.server.exit_token):
                return self.send_error(403)
            self._send({"closing": True})
            self.server.on_exit()
            return
        if self.path not in {
            "/prepare",
            "/trace",
            "/curve",
            "/batch/replay",
            "/batch/project",
            "/batch/paths",
            "/run",
            "/import",
            "/batch",
            "/batch/clear",
            "/batch/cancel",
        }:
            return self.send_error(404)
        mime = "application/octet-stream" if self.path == "/import" else "application/json"
        if self.headers.get_content_type() != mime:
            return self.send_error(415)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= MAX_BYTES:
                raise ValueError("文件为空或超过 8 MiB")
            payload = self.rfile.read(size)
            with self.server.lock:
                response = _process(self.path, payload, self.server.jobs)
            return self._send(response)
        except (ValueError, TypeError, ArithmeticError, RuntimeError, RecursionError) as exc:
            return self._send({"error": str(exc)}, code=400)


class Editor(ThreadingHTTPServer):
    """Loopback only. close() stops the background server started by launch()."""

    def __init__(self, port, on_exit=None):
        super().__init__(("127.0.0.1", port), _Handler)
        self.on_exit = on_exit
        self.exit_token = secrets.token_hex(24) if on_exit is not None else None
        self.lock = threading.Lock()
        self.jobs = Jobs()
        self.url = f"http://127.0.0.1:{self.server_port}/"

    @property
    def batch(self):
        """The last completed web batch, also accessible from the launching notebook."""
        with self.jobs.lock:
            return self.jobs.batch

    def close(self):
        self.shutdown()
        self.jobs.close()
        self.server_close()


def launch(*, port=0, open_browser=True, on_exit=None):
    """Start a local editor from Python or Jupyter. Return the server handle."""
    editor = Editor(port, on_exit=on_exit)
    threading.Thread(target=editor.serve_forever, daemon=True).start()
    if open_browser:
        webbrowser.open(editor.url)
    return editor
