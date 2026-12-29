"""Strict, shared coercion and field diagnostics for the three front ends."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from math import isfinite

from .schema import DEFAULTS, SYSTEM, TABLES


def number(value, key):
    try:
        result = float(value)
        if not isfinite(result) or isinstance(value, bool):
            raise ValueError
        return result
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"{key} 需要有限数值") from None


def convert(value, kind, key):
    if isinstance(value, (list, tuple)):
        if key.rsplit(".", 1)[-1] not in {"snapshots", "at", "on_failure_of"}:
            raise ValueError(f"{key} 不接受数组")
        value = ",".join(map(str, value))
    if isinstance(value, (Mapping, set)):
        raise ValueError(f"{key} 需要单值")
    text = str(value).strip()
    if kind == "text":
        return text
    if kind == "float":
        return number(value, key)
    if kind == "int":
        try:
            precise = Decimal(text)
            if (
                precise.is_finite()
                and abs(precise) < 10**32
                and precise == precise.to_integral_value()
            ):
                return int(precise)
        except InvalidOperation:
            pass
        raise ValueError(f"{key} 需要整数（最多 32 位）")
    if kind == ["0", "1"] and value in (0, 1, "0", "1"):
        return int(value)
    if text not in kind:
        raise ValueError(f"{key} 可选值为 {', '.join(kind)}")
    return text


def require(row, field, label):
    if field not in row or row[field] == "":
        raise ValueError(f"{label}.{field} 必填")
    return row[field]


def _parse(mapping, fields, path):
    if not isinstance(mapping, Mapping):
        raise ValueError(f"{path} 需要键值表")
    unknown = set(mapping) - fields.keys()
    if unknown:
        raise ValueError(f"{path} 未知字段 {unknown}")
    return {
        k: convert(v, fields[k][1], f"{path}.{k}")
        for k, v in mapping.items()
        if v is not None and str(v).strip()
    }


def parse(spec):
    if not isinstance(spec, Mapping) or set(spec) - {
        "system",
        "defaults",
        "matrix",
        "layout",
        *TABLES,
    }:
        raise ValueError("项目应为字典，顶层仅接受 system、defaults、matrix、layout 与六张明细表")
    parsed = {
        "system": _parse(spec.get("system", {}), SYSTEM, "system"),
        "defaults": _parse(spec.get("defaults", {}), DEFAULTS, "defaults"),
    }
    for name, (_, _, fields) in TABLES.items():
        rows = spec.get(name, [])
        if not isinstance(rows, (list, tuple)):
            raise ValueError(f"{name} 必须是行列表")
        parsed[name] = [_parse(row, fields, f"{name}[{i}]") for i, row in enumerate(rows)]
    # Screen coordinates never enter physical distances or the copula.
    if "layout" in spec:
        layout = spec["layout"]
        if not isinstance(layout, Mapping):
            raise ValueError("layout must map IDs to visual properties")
        parsed["layout"] = {}
        for key, item in layout.items():
            fields = {"x": ("", "float"), "y": ("", "float"), "label": ("", "text")}
            row = _parse(item, fields, "layout." + str(key))
            if any(abs(row.get(k, 0)) > 1000000 for k in ("x", "y")):
                raise ValueError("Layout position out of bounds")
            parsed["layout"][key] = row
    return parsed


def resolve_rows(data, *, max_components=None):
    system, parts = data["system"], data["components"]
    n = system.setdefault("n", len(parts))
    if not n or n < 0 or (parts and n != len(parts)):
        raise ValueError("system.n 必须为正，填写部件位置时须与行数相等")
    if max_components and n > max_components:
        raise ValueError(f"网页最多支持 {max_components} 个位置，请使用 Python API")
    if not parts:
        parts = data["components"] = [{"id": f"P{i + 1}"} for i in range(n)]
    ids = {require(row, "id", f"components[{i}]") for i, row in enumerate(parts)}
    if len(ids) != n or any("," in name or "，" in name for name in ids):
        raise ValueError("部件位置编号不可重复或包含逗号")
    groups = {row["group"] for row in parts if "group" in row}
    changes = defaultdict(dict)
    for i, row in enumerate(data["overrides"]):
        path = f"overrides[{i}]"
        scope, name, key, value = (require(row, k, path) for k in ("scope", "id", "field", "value"))
        if name not in (ids if scope == "component" else groups):
            raise ValueError(f"{path} 未知对象 {name}")
        group = changes[scope, name]
        if key in group:
            raise ValueError(f"{path} 重复指定 {name}.{key}")
        group[key] = convert(value, DEFAULTS[key][1], path + "." + key)
    resolved = {}
    for row in parts:
        name = row["id"]
        direct = changes["component", name]
        if "age" in row and "age" in direct:
            raise ValueError(f"{name}.age 同时在位置表与局部设置填写")
        values = {**data["defaults"], **changes["group", row.get("group")], **direct}
        if "age" in row:
            values["age"] = row["age"]
        resolved[name] = values
    return resolved
