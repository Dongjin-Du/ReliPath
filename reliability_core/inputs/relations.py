"""Compile lifetime dependence separately from structure and joint events."""

from __future__ import annotations

from collections import defaultdict
from math import dist, exp

import numpy as np

from .. import GaussianCopula, Shock, cut_sets, k_of_n, network, parallel, series
from .contract import number, require


def pair_table(components, correlation):
    """Evaluate a user rule once per unordered pair, preserving the input order."""
    from itertools import combinations

    rows = list(components)
    ids = [str(require(row, "id", f"components[{i}]")).strip() for i, row in enumerate(rows)]
    if len(set(ids)) != len(ids) or not all(ids):
        raise ValueError("位置编号为空或有重复")
    result = []
    for i, j in combinations(range(len(rows)), 2):
        rho = number(correlation(rows[i], rows[j]), f"correlation({ids[i]},{ids[j]})")
        if abs(rho) > 1:
            raise ValueError(f"correlation({ids[i]},{ids[j]}) 超出 [-1,1]")
        result.append(dict(left=ids[i], right=ids[j], rho=rho))
    return result


def _position(index, row, key, label):
    name = require(row, key, label)
    if name not in index:
        raise ValueError(f"{label}.{key} 未知位置 {name}")
    return name


def _spatial(rows, options, kernel):
    axes = [k for k in "xyz" if any(k in row for row in rows)]
    if not axes:
        raise ValueError("spatial 需要至少一个坐标轴")
    points = [tuple(require(row, k, row["id"]) for k in axes) for row in rows]
    if kernel is None:
        length = require(options, "length", "system")
        if length <= 0:
            raise ValueError("system.length 必须大于 0")
        power = 2 if options.get("kernel") == "gaussian" else 1

        def builtin(distance):
            return exp(-((distance / length) ** power))

        kernel = builtin
    matrix = np.eye(len(rows))
    for i, a in enumerate(points):
        for j in range(i):
            matrix[i, j] = matrix[j, i] = number(kernel(dist(a, points[j])), f"kernel({i},{j})")
    return matrix


def dependence_model(data, index, raw_matrix, kernel, dependence):
    options, rows, pairs = data["system"], data["components"], data["pairs"]
    n = len(rows)
    mode = options.get("mode", "independent")
    if pairs and mode != "pairs":
        raise ValueError("相关关系表只用于 mode=pairs，请清空该表或更改模式")
    if raw_matrix is not None and mode != "matrix":
        raise ValueError("matrix 需要 mode=matrix")
    if kernel is not None and (not callable(kernel) or mode != "spatial"):
        raise ValueError("kernel 应是 mode=spatial 下的函数")
    if dependence is not None and mode != "custom":
        raise ValueError("dependence 需要 mode=custom")
    if mode == "independent":
        return None, None
    if mode == "custom":
        if not callable(dependence):
            raise ValueError("custom 需要通过 Python 传入 dependence 函数")
        return dependence, None
    if mode == "matrix":
        if raw_matrix is None:
            raise ValueError("需要顶层 matrix 数组，可通过 JSON 或 Python 输入，或改用 pairs 表")
        matrix = np.array(raw_matrix, dtype=float)
    elif mode == "spatial":
        matrix = _spatial(rows, options, kernel)
    elif mode == "constant":
        rho = require(options, "rho", "system")
        if abs(rho) > 1:
            raise ValueError("system.rho 超出 [-1,1]")
        matrix = np.full((n, n), rho, dtype=float)
        np.fill_diagonal(matrix, 1.0)
    else:
        if not pairs:
            raise ValueError("pairs 需要至少一行相关关系")
        matrix = np.eye(n)
        seen = set()
        for i, row in enumerate(pairs):
            label = f"pairs[{i}]"
            a, b = sorted(index[_position(index, row, k, label)] for k in ("left", "right"))
            if a == b or (a, b) in seen:
                raise ValueError(f"{label} 重复或自相关")
            seen.add((a, b))
            matrix[a, b] = matrix[b, a] = require(row, "rho", label)
    if matrix.shape != (n, n) or not np.isfinite(matrix).all():
        raise ValueError(f"相关矩阵须为 {n} × {n} 有限数值")
    if not np.allclose(matrix, matrix.T, rtol=0, atol=1e-12) or not np.allclose(
        matrix.diagonal(), 1.0, rtol=0, atol=1e-12
    ):
        raise ValueError("相关矩阵须对称且对角为 1")
    try:
        model = GaussianCopula(matrix, options.get("kind", "spearman"))
    except ValueError as exc:
        raise ValueError(
            "相关系数须在 [-1,1]，转换后的潜在高斯矩阵必须半正定。" + str(exc)
        ) from exc
    matrix.setflags(write=False)
    return model, matrix


def _network(edges, options, index):
    src, dst = (require(options, k, "system") for k in ("source", "sink"))
    nodes = sorted({node for edge in edges for node in edge})
    if src == dst or src not in nodes or dst not in nodes:
        raise ValueError("network 源汇必须是边表中的不同节点")
    # Only the workbench's reserved terminals use component-labelled vertices.
    # Hand-written networks use arbitrary vertices and edge labels.
    if (src, dst) == ("@in", "@out") and all(
        v in (src, dst) or v.startswith("unit:") for v in nodes
    ):
        outgoing, incoming = defaultdict(list), defaultdict(list)
        for (a, b), gate in edges.items():
            name = (a if b == dst else b)[5:]
            if a == dst or b == src or gate != index.get(name):
                raise ValueError("Invalid diagram connection")
            outgoing[a].append(b)
            incoming[b].append(a)

        def reachable(root, adjacency):
            seen, stack = {root}, [root]
            while stack:
                for neighbor in adjacency[stack.pop()]:
                    if neighbor not in seen:
                        seen.add(neighbor)
                        stack.append(neighbor)
            return seen

        connected = reachable(src, outgoing) & reachable(dst, incoming)
        missing = [name for name in index if "unit:" + name not in connected]
        if missing:
            raise ValueError("Connect each component between IN and OUT: " + ", ".join(missing))
    pos = {node: i for i, node in enumerate(nodes)}
    adjacency = np.full((len(pos), len(pos)), -1, dtype=int)
    for (a, b), i in edges.items():
        adjacency[pos[a], pos[b]] = i
    result = network(adjacency, pos[src], pos[dst])
    if not result([True] * options["n"]):
        raise ValueError("network 在所有部件完好时仍无法连通")
    return result


def structure_and_events(data, index):
    options = data["system"]
    topology = options.get("topology", "series")
    cuts, edges, hits, cascades = defaultdict(list), {}, defaultdict(list), defaultdict(list)
    for i, row in enumerate(data["links"]):
        label = f"links[{i}]"
        name = _position(index, row, "id", label)
        kind, source = (require(row, k, label) for k in ("kind", "source"))
        if kind == "edge":
            edge = (source, require(row, "target", label))
            if topology != "network" or edge in edges:
                raise ValueError(f"{label} 需要 network 且每条有向边只能指定一次")
            edges[edge] = index[name]
        elif kind == "cut":
            if topology != "cuts" or index[name] in cuts[source]:
                raise ValueError(f"{label} 需要 cuts 且同一割集内不允许重复位置")
            cuts[source].append(index[name])
        elif kind == "cascade":
            _position(index, row, "source", label)
            if name == source or name in cascades[source]:
                raise ValueError(f"{label} 不能重复或触发自身")
            cascades[source].append(name)
        else:
            t = number(source, label + ".source")
            if not options["start"] <= t <= options["end"]:
                raise ValueError(f"{label} 事故时刻超出范围")
            targets = hits[t, require(row, "target", label)]
            if name in targets:
                raise ValueError(f"{label} 同一事故的位置重复")
            targets.append(name)
    if topology == "network":
        structure = _network(edges, options, index)
    elif topology == "cuts":
        structure = cut_sets(*cuts.values())
    elif topology == "k_of_n":
        k = require(options, "k", "system")
        if not 1 <= k <= len(index):
            raise ValueError("system.k 必须在 1 到 N 之间")
        structure = k_of_n(k)
    else:
        structure = series if topology == "series" else parallel
    return dict(
        structure=structure,
        shocks=tuple(Shock(t, tuple(targets), label) for (t, label), targets in hits.items()),
        cascades={a: tuple(b) for a, b in cascades.items()},
    )
