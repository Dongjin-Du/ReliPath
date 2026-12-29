"""Render the bilingual relipath manual from the eight Markdown guides."""

import base64
import html
import re
from pathlib import Path

from markdown import markdown

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
REPO = "https://github.com/Dongjin-Du/ReliPath"
BLOB = REPO + "/blob/main/"
GUIDES = ("quickstart", "full", "input-api", "manual")
LABELS = {
    "en": ("Quick start", "Full manual", "Input & batch examples", "Single-run examples"),
    "zh-CN": ("快速入门", "完整手册", "输入与批量示例", "单次模拟示例"),
}


def encoded(path):
    return base64.b64encode(path.read_bytes()).decode("ascii")


def link(href, key):
    """Retain external references and embed projects for offline use."""
    href = html.unescape(href).removeprefix(BLOB + "docs/")
    path, _, anchor = href.partition("#")
    if path.startswith("https://"):
        return f'href="{html.escape(href)}"'
    if not path:
        return f'href="#{key}--{anchor}"'
    if path.endswith("README.md"):
        return f'href="{REPO}"'
    if path.endswith(".md"):
        target = path[:-3].replace(".", "-")
        return f'href="#{target}' + (f"--{anchor}" if anchor else "") + '"'
    local = (DOCS / path).resolve()
    relative = local.relative_to(ROOT).as_posix()
    if local.name == "template-en.xlsx":
        return f'download="reliability-input-en.xlsx" class="workbook-en" href="data:application/vnd.openxmlformats-officedocument.spreadsheetml.sheet;base64,{encoded(local)}"'
    if local.suffix == ".xlsx":
        return f'download="reliability-input.xlsx" class="workbook" href="{BLOB}{relative}"'
    if local.suffix == ".json":
        return f'download="{local.name}" href="data:application/json;base64,{encoded(local)}"'
    return f'href="{BLOB}{relative}"'


def section(lang, name, version):
    key = f"{name}-{lang}"
    raw = (DOCS / f"{name}.{lang}.md").read_text(encoding="utf-8")
    raw = raw.replace(
        "On GitHub, use **Download raw file** on each file page.",
        "The links above save copies from this offline manual.",
    ).replace(
        "在 GitHub 文件页点击 **Download raw file**。", "点击上面的链接即可把示例保存到本机。"
    )
    body = markdown(raw, extensions=["tables", "fenced_code", "sane_lists"])
    body = re.sub(r'href="([^"]*)"', lambda m: link(m[1], key), body)
    # Different chapters reuse anchors such as "start" and "risk".
    body = re.sub(r'<a id="([^"]+)"></a>', lambda m: f'<a id="{key}--{m[1]}"></a>', body)
    body = re.sub(r'<p>\s*<a id="([^"]*)"></a>\s*</p>', r'<a id="\1"></a>', body)
    body = body.replace("<table>", '<div class="table"><table>').replace(
        "</table>", "</table></div>"
    )
    headings = []

    def heading(match):
        part = f"{key}--s{len(headings) + 1}"
        label = re.sub(r"<[^>]*>", "", match[1])
        label = re.sub(r"^[0-9]+[.　 ]+", "", label)
        headings.append(f'<a href="#{part}">{label}</a>')
        return f'<h2 id="{part}">{match[1]}</h2>'

    body = re.sub(r"<h2>(.*?)</h2>", heading, body)
    nav = "".join(
        f'<a href="#{d}-{lang}" class="{"selected" if d == name else ""}">{label}</a>'
        for d, label in zip(GUIDES, LABELS[lang], strict=True)
    )
    title = "本页目录" if lang == "zh-CN" else "ON THIS PAGE"
    label = LABELS[lang][GUIDES.index(name)]
    return (
        f'<section lang="{lang}" id="{key}"><nav>{nav}<h4>{title}</h4>'
        f'<div class="toc">{"".join(headings)}</div></nav>'
        f'<article><div class="over">{version} &nbsp; / &nbsp; {label}</div>'
        f"{body}</article></section>"
    )


def main():
    config = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    version = re.search(r'^version = "([^"]+)"', config, re.M)[1]
    template = Path(__file__).with_name("guide-template.html").read_text(encoding="utf-8")
    workbook = ROOT / "reliability_core/inputs/assets/template.xlsx"
    parts = [section(lang, name, version) for lang in LABELS for name in GUIDES]
    page = template.replace("{{ARTICLES}}", "\n".join(parts)).replace(
        "{{WORKBOOK}}", encoded(workbook)
    )
    ids = re.findall(r'\bid="([^"]+)"', page)
    missing = set(re.findall(r'href="#([^"]+)"', page)) - set(ids)
    if missing or len(ids) != len(set(ids)):
        raise ValueError(f"Duplicate or missing section IDs: {missing}")
    target = DOCS / "relipath-guide.html"
    target.write_text(page, encoding="utf-8", newline="\n")
    print(target, target.stat().st_size)


if __name__ == "__main__":
    main()
