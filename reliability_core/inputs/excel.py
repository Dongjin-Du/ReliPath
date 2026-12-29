"""Value-only reader for the published .xlsx data contract."""

from __future__ import annotations

import io
import posixpath
import re
import zipfile
from importlib.resources import files
from pathlib import Path
from xml.etree.ElementTree import ParseError
from zlib import error as ZlibError

from defusedxml import ElementTree

from .schema import DEFAULTS, SYSTEM, TABLES

MAX_BYTES = 8 * 1024**2


def template_bytes(language="zh-CN"):
    """Return the downloadable workbook shipped with this package."""
    if language not in {"en", "zh-CN"}:
        raise ValueError("Expected en or zh-CN")
    name = "template-en.xlsx" if language == "en" else "template.xlsx"
    return files(__package__).joinpath("assets", name).read_bytes()


def _strings(node):
    return "".join(child.text or "" for child in node.iterfind(".//{*}t"))


def _sheets(book):
    rels = ElementTree.fromstring(book.read("xl/_rels/workbook.xml.rels"))
    refs = {
        r.attrib["Id"]: posixpath.normpath(posixpath.join("xl", r.attrib["Target"])).lstrip("/")
        for r in rels
        if r.get("TargetMode") != "External"
    }
    workbook = ElementTree.fromstring(book.read("xl/workbook.xml"))
    shared = []
    if "xl/sharedStrings.xml" in book.namelist():
        shared = [_strings(s) for s in ElementTree.fromstring(book.read("xl/sharedStrings.xml"))]
    paths = {}
    for sheet in workbook.findall(".//{*}sheet"):
        ref = next(v for k, v in sheet.attrib.items() if k.endswith("}id"))
        paths[sheet.attrib["name"]] = refs[ref]
    return shared, paths


def _rows(book, paths, shared, title):
    if title not in paths:
        raise ValueError(f"缺少工作表「{title}」，请下载最新模板")
    sheet = ElementTree.fromstring(book.read(paths[title]))
    rows = {}
    for cell in sheet.iterfind(".//{*}sheetData/{*}row/{*}c"):
        address = cell.attrib["r"]
        if cell.find("{*}f") is not None:
            raise ValueError(f"{title}!{address} 请将公式粘贴为值")
        kind = cell.get("t", "n")
        if kind == "inlineStr":
            value = _strings(cell)
        else:
            value = cell.findtext("{*}v")
            if not value:
                continue
            if kind == "s":
                idx = int(value)
                if not 0 <= idx < len(shared):
                    raise ValueError(f"{title}!{address} 字符串索引越界")
                value = shared[idx]
            elif kind in ("n", "b"):
                value = float(value)
                if value.is_integer():
                    value = int(value)
            elif kind != "str":
                raise ValueError(f"{title}!{address} 仅支持文本和数值")
        if str(value).strip():
            col, row = re.fullmatch(r"([A-Z]+)([0-9]+)", address).groups()
            record = rows.setdefault(int(row), {})
            if col in record:
                raise ValueError(f"{title}!{address} 重复单元格")
            record[col] = value
    return dict(sorted(rows.items()))


def _read(book):
    members = book.infolist()
    if (
        len(members) > 256
        or sum(m.file_size for m in members) > 32 * 1024**2
        or len(set(book.namelist())) != len(members)
        or any(m.flag_bits & 1 or m.filename.lower().endswith(".bin") for m in members)
    ):
        raise ValueError("工作簿过大、加密或包含不支持的二进制内容")
    shared, paths = _sheets(book)
    data = {}
    for section, title, fields in (
        ("system", "系统设置", SYSTEM),
        ("defaults", "部件默认", DEFAULTS),
    ):
        if "System" in paths:
            title = section.title()
        rows = _rows(book, paths, shared, title)
        result = data[section] = {}
        seen = set()
        for i, row in rows.items():
            if i < 5:
                continue
            key = row.get("C")
            if key not in fields or key in seen:
                raise ValueError(f"{title}!C{i} 字段名缺失、未知或重复")
            seen.add(key)
            if "B" in row:
                result[key] = row["B"]
        if seen != fields.keys():
            raise ValueError(f"{title} 缺少字段行 {fields.keys() - seen}")
    for section, (title, _, fields) in TABLES.items():
        if "System" in paths:
            title = section.title()
        rows = _rows(book, paths, shared, title)
        header = rows.get(5, {})
        if len(header) != len(fields) or set(header.values()) != fields.keys():
            raise ValueError(f"请保留「{title}」第 5 行的全部英文字段名")
        records = data[section] = []
        for i, row in rows.items():
            if i > 5:
                if row.keys() - header.keys():
                    raise ValueError(f"{title} 第 {i} 行超出模板列")
                records.append({header[k]: v for k, v in row.items()})
    return data


def load_excel(source):
    """Load a filename, path or bytes. Pass the resulting dict to prepare()."""
    if isinstance(source, bytes):
        stream = io.BytesIO(source)
        size = len(source)
    else:
        stream = Path(source)
        size = stream.stat().st_size
    if size > MAX_BYTES:
        raise ValueError("Excel 文件超过 8 MiB")
    try:
        with zipfile.ZipFile(stream) as book:
            return _read(book)
    except (
        zipfile.BadZipFile,
        KeyError,
        IndexError,
        AttributeError,
        ParseError,
        StopIteration,
        NotImplementedError,
        ZlibError,
        EOFError,
    ) as exc:
        raise ValueError("无法解析 Excel，请使用未加密的 .xlsx 模板") from exc
