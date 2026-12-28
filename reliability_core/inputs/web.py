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

from markdown import markdown

from .excel import MAX_BYTES, load_excel, template_bytes
from .jobs import CATALOG, Jobs
from .preprocess import prepare
from .schema import SCHEMA, TABLES, example


def guide_html():
    asset = files(__package__).joinpath("assets", "guide.md")
    source = (
        asset
        if asset.is_file()
        else Path(__file__).resolve().parents[2] / "docs/input-api.zh-CN.md"
    )
    body = markdown(source.read_text(encoding="utf-8"), extensions=["tables", "fenced_code", "toc"])
    return (
        """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>可靠性模拟 · 输入 API 手册</title><style>
    body{max-width:920px;margin:4vw auto;padding:0 4vw 6vw;font:16px/1.85 system-ui;color:#193246}
    h1,h2,h3{line-height:1.4}h2{border-top:2px solid #167c76;padding-top:1em;margin-top:2em}
    a{color:#096762}code{background:#eff5f5;padding:.15em;overflow-wrap:anywhere}
    pre{background:#142e43;color:#edf9fb;padding:1.2em;overflow:auto;border-radius:10px}
    pre code{background:transparent}td,th{padding:.55em;text-align:left;border-bottom:1px solid #ccd8df}
    th{background:#e7f3f1}table{display:block;overflow:auto;border-collapse:collapse}
    blockquote{margin:1em 0;padding:.2em 1em;background:#ffefd3;border-left:4px solid #ad640e}
    @media print{pre{white-space:pre-wrap}table{overflow:visible}tr,pre{break-inside:avoid}}
    </style><body>"""
        + body
        + "</body></html>"
    )


def _preview(project):
    system = project.system
    if (system.end - system.start) / system.period > 10000 or len(project.plan.snapshots) > 8:
        raise ValueError("网页试跑最多 10,000 个汇总区间和 8 个快照，更多请用 Python")
    started = time.monotonic()

    def guard(status):
        count = status.inspections + status.failures + status.repairs + status.replacements
        if count > 50000 or time.monotonic() - started > 15:
            raise ValueError("试跑超出网页预览范围，请缩短时段或使用 Python API")
        return False

    result = replace(project, system=replace(system, stop=guard)).run()
    return {"summary": result.summary, "timeline": result.timeline(limit=15)}


def _process(route, payload, jobs):
    if route == "/import":
        return load_excel(payload)
    raw = json.loads(payload.decode("utf-8-sig"))
    if route in {"/batch/cancel", "/batch/clear"}:
        if not isinstance(raw, dict):
            raise ValueError("需要批次编号")
        return jobs.control(route.rsplit("/", 1)[1], raw.get("id"))
    if route == "/batch":
        if not isinstance(raw, dict) or set(raw) - {"project", "outputs", "workers"}:
            raise ValueError("需要 project、outputs、workers")
        options, workers = raw.get("outputs", {}), raw.get("workers", "auto")
        raw = raw.get("project")
    if not isinstance(raw, dict) or any(not isinstance(raw.get(k, []), list) for k in TABLES):
        raise ValueError("请选择项目 JSON")
    if len(raw.get("links", [])) > 1024 or sum(len(raw.get(k, [])) for k in TABLES) > 20000:
        raise ValueError("网页最多 1,024 条结构事件、20,000 条明细，请使用 Python API")
    if len(raw.get("stages", [])) > 50:
        raise ValueError("网页最多 50 个阶段")
    project = prepare(raw, max_components=512)
    if project.plan.seed >= 2**53 or project.plan.runs >= 2**53:
        raise ValueError("网页端 seed 和 M 需小于 2^53，请用 Python 保留更大整数")
    if route == "/batch":
        return jobs.start(project, options, workers)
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
        self.send_response(code)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'",
        )
        if self.path == "/template.xlsx":
            self.send_header("Content-Disposition", 'attachment; filename="reliability-input.xlsx"')
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self):
        if not self._valid():
            return self.send_error(403)
        if self.path == "/template.xlsx":
            return self._send(
                template_bytes(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        if self.path == "/schema":
            return self._send(
                dict(
                    schema=SCHEMA,
                    example=example(),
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
