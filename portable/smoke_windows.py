"""Windows integration checks for the extracted application, without an installed project."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import psutil

OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def http(url, data=None, token=None):
    if isinstance(data, dict):
        data = json.dumps(data).encode()
        mime = "application/json"
    else:
        mime = "application/octet-stream"
    headers = {"Content-Type": mime}
    if token is not None:
        headers["X-Workbench-Token"] = token
    req = urllib.request.Request(url, data=data, headers=headers)
    with OPENER.open(req, timeout=30) as resp:
        raw = resp.read()
        return json.loads(raw) if resp.headers.get_content_type() == "application/json" else raw


def wait_for(test, seconds=60):
    limit = time.monotonic() + seconds
    while time.monotonic() < limit:
        value = test()
        if value:
            return value
        time.sleep(0.1)
    raise TimeoutError(f"Condition not met after {seconds} seconds")


def ready(process):
    line = process.stdout.readline().decode().strip()
    if not re.fullmatch(r"http://127\.0\.0\.1:\d+/", line):
        raise RuntimeError(
            f"Controller startup failed {line!r}: " + process.stderr.read().decode(errors="replace")
        )
    return line


def compare(url, project, workers):
    outputs = dict(
        summary=["system_failures", "failures", "total_cost", "availability"],
        components=["failures"],
        component_ids=["P1"],
        periods=["total_cost"],
        period_ids=[1, 8],
    )
    submitted = http(url + "batch", dict(project=project, outputs=outputs, workers=workers))

    def finished():
        state = http(url + "batch")
        return state if state["state"] != "running" else None

    result = wait_for(finished, 120)
    assert result["state"] == "done", result
    assert result["workers"] == workers and result["completed"] == project["system"]["runs"]
    raw = http(url + "batch/" + submitted["id"] + "/raw.csv")
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    assert len(rows) == result["completed"] == len(set(row["seed"] for row in rows))
    assert int(rows[0]["seed"]) == project["system"]["seed"]
    assert "component[P1].failures" in rows[0] and "period[8].total_cost" in rows[0]
    key = {"id": result["id"]}
    assert result["trend"][-1][0] == len(rows)
    replay = http(url + "batch/replay", {**key, "run_id": 2})
    assert replay["summary"]["total_cost"] == float(rows[1]["total_cost"])
    assert http(url + "batch/project", key)["system"]["seed"] == project["system"]["seed"]
    http(url + "batch/clear", key)
    print("Rows", len(rows), "workers", workers, "CSV", hashlib.sha256(raw).hexdigest(), flush=True)
    return raw, result["statistics"]


def live_pool(parent):
    children = parent.children(recursive=True)
    return children if len(children) >= 3 else None


def test_app(app, force):
    proc = subprocess.Popen(
        [str(app), "--no-browser"],
        cwd=app.parent.parent,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        stdin=subprocess.DEVNULL,
    )
    try:
        url = ready(proc)
        parent = psutil.Process(proc.pid)
        print("Ready", url, "forced exit", force, flush=True)
        schema = http(url + "schema")
        token = schema["exit_token"]
        assert token
        assert b"app.js" in http(url)
        guide = http(url + "guide")
        assert b"run_many" in guide and b"relipath" in guide
        assert b'nonce="' in guide and b'id="quickstart-en"' in guide
        manual = (app.parent / "relipath-guide.html").read_bytes()
        assert b'id="quickstart-zh-CN"' in manual
        for policy, expected in (("A", 33100), ("B", 5500)):
            sample = app.parent / "examples" / f"policy-{policy}.json"
            report = http(url + "run", json.loads(sample.read_text(encoding="utf-8")))
            assert report["summary"]["total_cost"] == expected
            print("Verified policy", policy, "total cost", expected, flush=True)
        book = http(url + "template.xlsx")
        assert book == (app.parent / "reliability-input.xlsx").read_bytes()
        example = http(url + "import", book)
        assert example == schema["example"]
        for asset in ("language.js", "diagram.js", "batch.js", "replay.js"):
            assert http(url + asset)
        english = http(url + "template-en.xlsx")
        assert english == (app.parent / "reliability-input-en.xlsx").read_bytes()
        assert http(url + "import", english)["defaults"] == example["defaults"]
        assert http(url + "curve", schema["pump"])["y"][0] == 1
        path = http(url + "trace", schema["pump"])
        assert path["summary"]["failures"] > 0 and path["events"]
        example["system"]["runs"] = 96
        if not force:
            assert http(url + "run", example)["summary"]["seed"] == example["system"]["seed"]
            assert compare(url, example, 1) == compare(url, example, 2)
            try:
                http(url + "exit", {}, token="wrong")
            except urllib.error.HTTPError as e:
                assert e.code == 403
            else:
                raise AssertionError("Exit accepted an invalid token")
        example["system"]["runs"] = 80000
        started = http(url + "batch", dict(project=example, workers=2))
        family = wait_for(lambda: live_pool(parent))
        wait_for(lambda: http(url + "batch")["completed"] > 0, 60)
        family = parent.children(recursive=True)
        assert len(family) >= 3
        if force:
            proc.kill()
        else:
            http(url + "batch/cancel", {"id": started["id"]})
            wait_for(lambda: http(url + "batch")["state"] == "cancelled")
            http(url + "batch/clear", {"id": started["id"]})
            assert http(url + "exit", {}, token=token) == {"closing": True}
        rc = proc.wait(timeout=25)
        assert force or rc == 0, rc
        _, alive = psutil.wait_procs(family, timeout=15)
        assert not alive, alive
        print("No surviving backend or workers", len(family), flush=True)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=15)


def main(path):
    assert os.name == "nt"
    print("ZIP SHA256", hashlib.sha256(path.read_bytes()).hexdigest())
    with tempfile.TemporaryDirectory(prefix="测试 模拟 ") as folder:
        with zipfile.ZipFile(path) as archive:
            archive.extractall(folder)
        app = Path(folder) / "relipath" / "relipath.exe"
        manifest = hashlib.sha256()
        for file in sorted(
            (p for p in app.parent.rglob("*") if p.is_file()),
            key=lambda p: tuple(p.relative_to(folder).parts),
        ):
            name = file.relative_to(folder).as_posix()
            manifest.update(
                name.encode("utf-8") + b"\0" + hashlib.sha256(file.read_bytes()).digest()
            )
        print("Extracted content SHA256", manifest.hexdigest())
        print("Controller SHA256", hashlib.sha256(app.read_bytes()).hexdigest())
        test_app(app, False)
        test_app(app, True)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
