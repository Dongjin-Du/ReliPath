"""Keep the Chinese guide's independent examples and event reference executable."""

import re
from pathlib import Path

import pytest

from reliability_core import CODES

GUIDE = Path(__file__).resolve().parents[1] / "docs" / "manual.zh-CN.md"
TEXT = GUIDE.read_text(encoding="utf-8")
EXAMPLES = [
    pytest.param(m[1], TEXT.count("\n", 0, m.start()) + 1, id=f"example-{i:02d}")
    for i, m in enumerate(re.finditer(r"^```python\n(.*?)\n```", TEXT, re.M | re.S), 1)
]


@pytest.mark.parametrize(("source", "line"), EXAMPLES)
def test_manual_example(source, line, tmp_path, monkeypatch):
    """Each code fence works from a fresh namespace without prior notebook cells."""
    monkeypatch.chdir(tmp_path)
    exec(compile("\n" * line + source, str(GUIDE), "exec"), {})


def test_reference_and_links():
    assert EXAMPLES
    assert re.findall(r"^\| (E\d\d) \|", TEXT, re.M) == list(CODES)
    targets = re.findall(r'<a id="([^"]+)"></a>', TEXT)
    assert len(targets) == len(set(targets))
    for path in re.findall(r"\]\(([^)]+)\)", TEXT):
        if path.startswith("#"):
            assert path[1:] in targets
        elif not path.startswith("https://"):
            assert (GUIDE.parent / path).is_file()
