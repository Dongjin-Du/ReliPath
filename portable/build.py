"""Build the portable x64 directory from hash-pinned official runtime archives."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import struct
import subprocess
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

import ziglang
from icon import icon

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
RUNTIME = HERE / "runtime.lock.json"
NAME = "relipath"
ZIP_NAME = NAME + "-0.1.0-dev4-Windows-x64.zip"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def download(entry, cache):
    target = cache / entry["name"]
    if not target.exists():
        for attempt in range(3):
            try:
                with urllib.request.urlopen(entry["url"], timeout=120) as src:
                    data = src.read()
                if hashlib.sha256(data).hexdigest() != entry["sha256"]:
                    raise ValueError("Download integrity error: " + entry["name"])
                target.write_bytes(data)
                break
            except OSError:
                if attempt == 2:
                    raise
                time.sleep(2**attempt)
    if digest(target) != entry["sha256"]:
        raise ValueError("Cache integrity error: " + entry["name"])
    return target


def controller(folder, output):
    compiler = Path(ziglang.__file__).parent / "zig"
    if subprocess.check_output([compiler, "version"], text=True).strip() != "0.13.0":
        raise ValueError("Use ziglang==0.13.0")
    for name in ("launcher.c", "launcher.rc", "launcher.manifest"):
        shutil.copyfile(HERE / name, folder / name)
    (folder / "app.ico").write_bytes(icon())
    subprocess.run([compiler, "rc", "--", "launcher.rc", "launcher.res"], cwd=folder, check=True)
    subprocess.run(
        [
            compiler,
            "cc",
            "-target",
            "x86_64-windows-gnu",
            "-municode",
            "-Os",
            "-s",
            "-Wall",
            "-Wl,--subsystem,windows",
            "launcher.c",
            "launcher.res",
            "-lshell32",
            "-luser32",
            "-lgdi32",
            "-o",
            NAME + ".exe",
        ],
        cwd=folder,
        check=True,
    )
    binary = bytearray((folder / (NAME + ".exe")).read_bytes())
    pe = struct.unpack_from("<I", binary, 60)[0]
    if (
        binary[pe : pe + 6] != b"PE\x00\x00\x64\x86"
        or struct.unpack_from("<H", binary, pe + 92)[0] != 2
    ):
        raise ValueError("Expected a Windows x64 GUI executable")
    # Normalize the linker's COFF timestamp in this unsigned build for reproducibility.
    struct.pack_into("<I", binary, pe + 8, 0)
    output.write_bytes(binary)


def unpack(archive, into):
    with zipfile.ZipFile(archive) as source:
        for entry in source.infolist():
            path = PurePosixPath(entry.filename)
            if (
                path.is_absolute()
                or ".." in path.parts
                or "\\" in entry.filename
                or ":" in entry.filename
            ):
                raise ValueError("Unexpected archive member")
            if entry.is_dir():
                continue
            # Preserve metadata and licenses, omit upstream package test suites.
            if "tests" in path.parts and not any(p.endswith(".dist-info") for p in path.parts):
                continue
            if any(p.endswith(".data") for p in path.parts):
                raise ValueError("This wheel requires a full installer")
            destination = into / path
            destination.parent.mkdir(parents=True, exist_ok=True)
            with source.open(entry) as inp, destination.open("xb") as out:
                shutil.copyfileobj(inp, out)


def assemble(work, cache):
    folder = work / NAME
    runtime = folder / "runtime"
    libs = runtime / "packages"
    libs.mkdir(parents=True)
    controller(work, folder / (NAME + ".exe"))
    for entry in json.loads(RUNTIME.read_text(encoding="utf8")):
        archive = download(entry, cache)
        unpack(archive, runtime if archive.suffix == ".zip" else libs)
    # Explicit search paths exclude the user's environment and working directory.
    (runtime / "python314._pth").write_bytes(b"python314.zip\r\n.\r\npackages\r\nimport site\r\n")
    for file in ["desktop.py", "sitecustomize.py"]:
        shutil.copyfile(HERE / file, runtime / file)
    source = ROOT / "reliability_core"
    package = libs / "reliability_core"
    for file in source.rglob("*"):
        if (
            file.is_file()
            and file.suffix in (".py", ".html", ".css", ".js", ".xlsx", ".json")
            and "__pycache__" not in file.parts
        ):
            dest = package / file.relative_to(source)
            dest.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(file, dest)
    assets = package / "inputs/assets"
    guide = ROOT / "docs/relipath-guide.html"
    shutil.copyfile(guide, assets / guide.name)
    shutil.copyfile(guide, folder / guide.name)
    (folder / "examples").mkdir()
    shutil.copyfile(assets / "pump-station.json", folder / "examples/pump-station.json")
    for name in ("policy-A.json", "policy-B.json"):
        shutil.copyfile(ROOT / "docs/examples" / name, folder / "examples" / name)
    shutil.copyfile(assets / "template-en.xlsx", folder / "reliability-input-en.xlsx")
    shutil.copyfile(assets / "template.xlsx", folder / "reliability-input.xlsx")
    start = (HERE / "START.txt").read_text(encoding="utf8").replace("\n", "\r\n")
    (folder / "START.txt").write_bytes(start.encode("utf-8-sig"))
    compiler = Path(ziglang.__file__).parent
    shutil.copyfile(compiler / "LICENSE", runtime / "Zig-LICENSE.txt")
    shutil.copyfile(compiler / "lib/libc/mingw/COPYING", runtime / "MinGW-COPYING.txt")
    shutil.copyfile(RUNTIME, runtime / "runtime.lock.json")
    (runtime / "NOTICE.txt").write_bytes(
        b"relipath - https://github.com/Dongjin-Du/ReliPath\r\n"
        b"Python embeddable distribution: LICENSE.txt (search paths configured for this app).\r\n"
        b"NumPy, SciPy, loky, cloudpickle and defusedxml: see each package's\r\n"
        b"packages/*.dist-info directory and included third-party license files.\r\n"
        b"Zig/MinGW runtime notices: Zig-LICENSE.txt and MinGW-COPYING.txt.\r\n"
        b"Upstream source locations and distribution hashes: runtime.lock.json.\r\n"
    )
    return folder


def archive_tree(folder, dest):
    # Hash the ordered member manifest as well as the ZIP. The former is stable
    # across deflate implementations, even if their compressed bytes differ.
    manifest = hashlib.sha256()
    with zipfile.ZipFile(dest, "w") as out:
        for file in sorted(p for p in folder.rglob("*") if p.is_file()):
            name = file.relative_to(folder.parent).as_posix()
            data = file.read_bytes()
            entry = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            entry.create_system = 0
            entry.external_attr = 32
            out.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
            manifest.update(name.encode("utf-8") + b"\0" + hashlib.sha256(data).digest())
    with zipfile.ZipFile(dest) as check:
        if check.testzip() is not None:
            raise ValueError("Bad ZIP member")
    checksum = digest(dest)
    dest.with_name("SHA256SUMS.txt").write_text(f"{checksum}  {dest.name}\n", encoding="ascii")
    print(f"ZIP  {checksum}  {dest.stat().st_size:,} bytes")
    print("Extracted content SHA256", manifest.hexdigest())
    print("Controller SHA256", digest(folder / (NAME + ".exe")))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist" / "windows")
    parser.add_argument("--cache", type=Path, default=ROOT / "build" / "windows")
    args = parser.parse_args()
    for folder in (args.output, args.cache):
        folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        folder = assemble(Path(temp), args.cache)
        archive_tree(folder, args.output / ZIP_NAME)


if __name__ == "__main__":
    main()
