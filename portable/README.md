# relipath · Windows portable build

For an existing Windows 10 or 11 x64 computer, use the [ready-to-run download](../README.md). Extract the entire directory and open `relipath.exe`. The two example projects and the bilingual HTML manual work offline. The binary is an unsigned preview.

## Build from source

Use a clean Linux x64 environment with Python 3.12. From the repository root run the following commands. The manual is already tracked, so the manual build is needed only after changes to the guides, workbook, project examples or version.

```console
python -m pip install ".[docs,test]" ziglang==0.13.0
python tools/build_guide.py
python -m pytest -q
python portable/build.py
```

The builder verifies each archive against [runtime.lock.json](runtime.lock.json), cross-compiles the Windows controller and writes the ZIP and `SHA256SUMS.txt` under `dist/windows/`. Cached archives in `build/windows/` can be reused after verification. The generated ZIP contains the isolated interpreter, numerical dependencies and their license notices. It does not require a Python installation on the target machine.

## Verify the extracted program

The [Windows workflow](../.github/workflows/windows-portable.yml) runs [the smoke test](smoke_windows.py) on a Windows runner. For a local check, pass the generated ZIP path to `python portable/smoke_windows.py` on Windows with `psutil` installed in the test interpreter. The harness starts the packaged controller without opening a browser and checks both policies, Excel import, single and parallel paths, cancellation and child-process cleanup.

The controller starts a loopback-only service and tracks the worker processes. Closing a browser tab leaves the service running. Use the exit button in either window to close it after exporting your data.
