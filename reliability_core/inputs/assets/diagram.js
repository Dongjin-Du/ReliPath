"use strict";
// Components are edge labels in the solver. An incoming wire is gated by
// its destination. A wire into OUT repeats the final gate without a new draw.
const IN = "@in",
  OUT = "@out",
  port = (id) => "unit:" + id;
function edge(a, b) {
  return { kind: "edge", source: a, target: b, id: (b === OUT ? a : b).slice(5) };
}
function pumpStation() {
  return copy(config.pump);
}
let zoom = 1,
  pan = { x: 0, y: 0 },
  connect = false,
  origin = null,
  undo = [],
  curveTimer,
  curveVersion = 0;
function resetDiagram() {
  zoom = 1;
  pan = { x: 0, y: 0 };
  connect = false;
  origin = null;
  undo = [];
}
function remember() {
  undo.push({ data: copy(data), chosen });
  if (undo.length > 15) undo.shift();
}
function undoDiagram() {
  if (!undo.length) return;
  ({ data, chosen } = undo.pop());
  connect = false;
  origin = null;
  changed(true);
  render();
}
function attr(p, id) {
  return Object.hasOwn(p.layout || {}, id) ? p.layout[id] : {};
}
function annotate(id, values) {
  data.layout = { ...data.layout, [id]: { ...attr(data, id), ...values } };
}
function partLabel(p, id) {
  const name = attr(p, id).label;
  return zh
    ? new Map([
        ["Filter", "过滤器"],
        ["Pump A", "泵 A"],
        ["Pump B", "泵 B"],
        ["Valve", "阀门"],
      ]).get(name) ||
        name ||
        id
    : name || id;
}
function resolved(p, id) {
  const row = p.components.find((r) => r.id === id) || {},
    v = { ...p.defaults };
  for (const scope of ["group", "component"]) {
    for (const o of p.overrides || []) {
      if (
        o.scope === scope &&
        o.id === (scope === "group" ? row.group : id) &&
        Object.hasOwn(schema.defaults, o.field) &&
        o.value != null
      )
        v[o.field] = o.value;
    }
  }
  if (row.age != null) v.age = row.age;
  return v;
}
function override(id, k, value) {
  const row = data.components.find((p) => p.id === id);
  if (k === "age") delete row.age;
  data.overrides = data.overrides.filter(
    (o) => !(o.scope === "component" && o.id === id && o.field === k),
  );
  if (value !== "") data.overrides.push({ scope: "component", id, field: k, value });
  changed();
}
function topology(p) {
  const type = p.system.topology || "series",
    ids = p.components.map((c) => port(c.id)),
    wires = [];
  if (type === "network") {
    const edges = p.links.filter((r) => r.kind === "edge");
    const valid = new Set(ids);
    if (
      p.system.source !== IN ||
      p.system.sink !== OUT ||
      edges.some(
        (e) =>
          (e.source !== IN && !valid.has(e.source)) ||
          (e.target !== OUT && !valid.has(e.target)) ||
          (e.source === IN && e.target === OUT) ||
          edge(e.source, e.target).id !== e.id,
      )
    )
      return null;
    return edges.map((e) => [e.source, e.target]);
  }
  if (type === "series") ids.forEach((id, i) => wires.push([ids[i - 1] || IN, id]));
  if (type === "series" && ids.length) wires.push([ids.at(-1), OUT]);
  if (type === "parallel") ids.forEach((id) => wires.push([IN, id], [id, OUT]));
  return ["parallel", "series"].includes(type) ? wires : null;
}
function applyWires(wires) {
  Object.assign(data.system, { topology: "network", source: IN, sink: OUT });
  data.links = [...data.links.filter((r) => r.kind !== "edge"), ...wires.map(([a, b]) => edge(a, b))];
  changed(true);
}
function setTopology(type) {
  const prev = data.system.topology || "series";
  if (prev === type) return;
  const wires = topology(data);
  if (type === "network" && wires) {
    remember();
    applyWires(wires);
    return;
  }
  if (
    data.links.some((r) => ["edge", "cut"].includes(r.kind)) &&
    !confirm(
      tr(
        "Replace structural links? Shocks and cascades stay in place.",
        "替换结构连线和割集？冲击和连锁关系会保留。",
      ),
    )
  )
    return;
  remember();
  data.links = data.links.filter((r) => !["edge", "cut"].includes(r.kind));
  data.system.topology = type;
  delete data.system.source;
  delete data.system.sink;
  if (type === "network") applyWires([]);
  if (type === "k_of_n") data.system.k ??= 1;
  connect = false;
  origin = null;
  changed(true);
}
function addComponent() {
  if (data.components.length >= 512) return notify(tr("Limit of 512 components", "最多 512 个部件"));
  if (data.matrix != null)
    return notify(
      tr("Resize the matrix and positions together in Settings.", "请在设置中同时调整矩阵与位置表。"),
    );
  remember();
  let n = 1;
  while (data.components.some((v) => v.id === "C" + n)) n++;
  chosen = "C" + n;
  data.components.push({ id: chosen });
  data.system.n = data.components.length;
  changed(true);
  origin = null;
  connect = !!topology(data) && data.system.topology === "network";
  render();
  if (connect)
    notify(
      tr(
        "Wire the new component into the system. Click a source, then its destination.",
        "请把新部件接入系统。先点起点，再点终点。",
      ),
      true,
    );
}
function removeComponent() {
  if (data.components.length < 2 || data.matrix != null)
    return notify(
      tr(
        "Keep one component. Edit matrix projects in Settings.",
        "至少保留一个部件。矩阵项目请在模型设置中调整。",
      ),
    );
  if (
    !confirm(
      tr(
        "Remove this position and its links, overrides and correlations?",
        "移除此位置及其连线、覆盖值和相关关系？",
      ),
    )
  )
    return;
  remember();
  const id = chosen;
  data.components = data.components.filter((r) => r.id !== id);
  data.system.n = data.components.length;
  data.links = data.links.filter(
    (r) =>
      r.id !== id &&
      !(r.kind === "cascade" && r.source === id) &&
      !(r.kind === "edge" && r.source === port(id)),
  );
  data.pairs = data.pairs.filter((r) => r.left !== id && r.right !== id);
  data.overrides = data.overrides.filter((r) => !(r.scope === "component" && r.id === id));
  delete data.layout[id];
  chosen = data.components[0]?.id;
  connect = false;
  origin = null;
  changed(true);
  render();
}
function wireClick(key) {
  if (!origin) {
    if (key === OUT) return;
    origin = key;
    render();
    return;
  }
  const a = origin;
  origin = null;
  if (key === a || key === IN || (a === IN && key === OUT)) {
    render();
    return;
  }
  const wires = topology(data);
  if (!wires.some(([s, t]) => s === a && t === key)) {
    remember();
    applyWires([...wires, [a, key]]);
  }
  render();
}
function nodePositions(p, wires) {
  const ids = p.components.map((c) => port(c.id)),
    rank = new Map([[IN, 0]]),
    pending = new Map(),
    next = new Map();
  for (const [a, b] of wires || []) {
    if (!next.has(a)) next.set(a, []);
    next.get(a).push(b);
    pending.set(b, (pending.get(b) || 0) + 1);
  }
  const todo = [IN, ...ids.filter((id) => !pending.get(id))];
  // Longest path on an acyclic diagram. Cyclic or arbitrary imported networks
  // still run through the solver and can be presented as a component inventory.
  for (const a of todo)
    for (const b of next.get(a) || []) {
      rank.set(b, Math.max(rank.get(b) || 0, (rank.get(a) ?? 1) + 1));
      pending.set(b, pending.get(b) - 1);
      if (!pending.get(b)) todo.push(b);
    }
  const layers = new Map();
  ids.forEach((id, i) => {
    const k = wires ? rank.get(id) || 1 : (i % Math.ceil(Math.sqrt(ids.length * 1.7))) + 1;
    if (!layers.has(k)) layers.set(k, []);
    layers.get(k).push(id);
  });
  const cols = Math.max(1, ...layers.keys()),
    rows = Math.max(1, ...[...layers.values()].map((v) => v.length));
  const width = Math.max(960, cols * 256 + 160),
    height = Math.max(434, rows * 129 + 125);
  const points = new Map([
    [IN, [52, height / 2]],
    [OUT, [width - 52, height / 2]],
  ]);
  for (const [k, layer] of layers)
    layer.forEach((id, i) => {
      const meta = attr(p, id.slice(5)),
        x = Number(meta.x),
        y = Number(meta.y);
      points.set(id, [
        Number.isFinite(x) ? x : 80 + ((width - 160) * (k - 0.5)) / cols,
        Number.isFinite(y)
          ? y
          : height / 2 + (i - (layer.length - 1) / 2) * Math.min(174, (height - 124) / rows),
      ]);
    });
  return { points, width, height };
}
const partPaths = {
  filter: "M2 5H38L24 22V33L16 38V22Z",
  pump: "M34 19A15 15 0 1 1 19 4H37V12H32M10 32L4 38H36L29 31M24 19A5 5 0 1 1 14 19A5 5 0 1 1 24 19",
  valve: "M2 10L38 33V10L2 33ZM20 21V4M10 4H30",
  part: "M20 2L37 11V30L20 39L3 30V11ZM3 11L20 21L37 11M20 21V39",
};
function accessible(g, title, action) {
  g.setAttribute("tabindex", 0);
  g.setAttribute("aria-label", title);
  g.setAttribute("role", "button");
  g.addEventListener("click", action);
  g.onkeydown = (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      action(e);
    }
  };
}
function diagram(p, frame = null) {
  const wires = topology(p),
    { points, width, height } = nodePositions(p, wires);
  const board = box("board"),
    scene = svg("svg", {
      class: "scene",
      viewBox: "0 0 " + width + " " + height,
      role: "group",
      "aria-label": tr("System topology", "系统拓扑"),
    });
  const world = svg("g");
  scene.append(world);
  board.append(scene);
  const movable = !frame && !connect;
  const title = box(
      "board-head",
      el("span", wires ? tr("System topology", "系统拓扑") : tr("Component inventory", "部件列表")),
    ),
    legend = el("span", frame ? label(frame.code) : label(p.system.topology || "series"), "badge");
  title.append(legend);
  if (!frame) {
    const check = button(
      result ? tr("Valid model", "验证通过") : tr("Check model", "检查输入"),
      validate,
      result ? "validated" : "",
      "check",
      "valid",
    );
    title.append(check);
  }
  board.append(title);
  let drag,
    ignoreClick = false;
  const positions = new Map(points),
    paths = [],
    nodes = new Map();
  function paint() {
    world.setAttribute(
      "transform",
      `translate(${width / 2 + pan.x} ${height / 2 + pan.y}) scale(${zoom}) translate(${-width / 2} ${-height / 2})`,
    );
    for (const [k, g] of nodes)
      g.setAttribute("transform", "translate(" + positions.get(k).join(" ") + ")");
    for (const [a, b, path, hit] of paths) {
      let [x, y] = positions.get(a),
        [u, v] = positions.get(b);
      x += a === IN ? 10 : 91;
      u -= b === OUT ? 10 : 91;
      const d =
        u >= x
          ? `M${x} ${y} H${(x + u) / 2} V${v} H${u}`
          : `M${x} ${y} h18 V${Math.min(y, v) - 61} H${u - 18} V${v} H${u}`;
      path.setAttribute("d", d);
      hit.setAttribute("d", d);
    }
  }
  function dragStart(e, key) {
    if (!movable || e.button !== 0) return;
    drag = {
      key,
      start: point(e),
      initial: key ? [...positions.get(key)] : [pan.x, pan.y],
      moved: false,
    };
    scene.setPointerCapture(e.pointerId);
  }
  function point(e) {
    return new DOMPoint(e.clientX, e.clientY).matrixTransform(scene.getScreenCTM().inverse());
  }
  scene.onpointerdown = (e) => {
    if (e.target === scene) dragStart(e, null);
  };
  scene.onpointermove = (e) => {
    if (!drag) return;
    const { start, initial, key } = drag,
      now = point(e),
      dx = now.x - start.x,
      dy = now.y - start.y;
    if (!drag.moved && Math.abs(dx) + Math.abs(dy) < 4) return;
    drag.moved = true;
    if (key) positions.set(key, [Math.round(initial[0] + dx / zoom), Math.round(initial[1] + dy / zoom)]);
    else pan = { x: initial[0] + dx, y: initial[1] + dy };
    paint();
  };
  scene.onpointercancel = () => {
    drag = null;
    render();
  };
  scene.onpointerup = () => {
    if (!drag) return;
    const { key, moved } = drag;
    drag = null;
    if (key) {
      if (moved) {
        remember();
        const [x, y] = positions.get(key);
        annotate(key.slice(5), { x, y });
        changed(true);
      }
      chosen = key.slice(5);
      ignoreClick = true;
      render();
      setTimeout(() => (ignoreClick = false), 0);
    }
  };
  if (wires) {
    wires.forEach(([a, b], i) => {
      const path = svg("path", { class: "wire", "marker-end": "url(#tip)" }),
        hit = svg("path", { class: "wire-hit" });
      paths.push([a, b, path, hit]);
      world.append(path, hit);
      if (connect)
        accessible(hit, tr("Disconnect ", "断开 ") + a + " → " + b, () => {
          remember();
          applyWires(wires.filter((_, j) => j !== i));
          origin = null;
          render();
        });
    });
    const def = svg("defs"),
      marker = svg("marker", {
        id: "tip",
        markerWidth: 5,
        markerHeight: 5,
        refX: 5,
        refY: 2.5,
        orient: "auto",
      });
    marker.append(svg("path", { d: "M0 0L5 2.5L0 5Z", fill: "#abcddd" }));
    def.append(marker);
    scene.prepend(def);
    for (const k of [IN, OUT]) {
      const g = svg("g", { class: "terminal" + (origin === k ? " current" : "") });
      g.append(
        svg("circle", { r: 11 }),
        svg("text", { y: 35, "text-anchor": "middle" }, k === IN ? "IN" : "OUT"),
      );
      if (connect) accessible(g, k === IN ? "IN" : "OUT", () => wireClick(k));
      nodes.set(k, g);
      world.append(g);
    }
  }
  for (const part of p.components) {
    const id = String(part.id),
      key = port(id),
      name = String(partLabel(p, id)),
      s = String(attr(p, id).label || "").toLowerCase();
    const state = frame ? frame.state.get(id) : "";
    const cls = frame
      ? (frame.focus.has(id) ? "focus " : "") + (state || "")
      : (connect ? origin === key : chosen === id)
        ? "current"
        : "";
    const g = svg("g", { class: "part " + cls, "data-id": id });
    g.append(
      svg("title", {}, name + " · " + id + (state ? " · " + state : "")),
      svg("rect", { x: -91, y: -42, width: 182, height: 84, rx: 9 }),
      svg("path", {
        d: partPaths[
          s.includes("pump") ? "pump" : s === "filter" ? "filter" : s === "valve" ? "valve" : "part"
        ],
        transform: "translate(-75 -20)",
        class: "part-icon",
      }),
      svg("path", { d: "M-22 -23V23", class: "divider" }),
      svg("text", { x: -8, y: name === id ? 7 : -4, class: "part-title" }, shortName(name)),
    );
    if (name !== id) g.append(svg("text", { x: -8, y: 22, class: "part-id" }, shortName(id)));
    if (!frame) {
      accessible(g, name + " · " + id, () => {
        if (ignoreClick) return;
        if (connect) wireClick(key);
        else {
          chosen = id;
          render();
        }
      });
      g.onpointerdown = (e) => dragStart(e, key);
    }
    nodes.set(key, g);
    world.append(g);
  }
  function fit() {
    const coords = [...positions.values()],
      xs = coords.map((pt) => pt[0]),
      ys = coords.map((pt) => pt[1]);
    zoom = Math.min(
      1,
      width / (Math.max(...xs) - Math.min(...xs) + 104),
      height / (Math.max(...ys) - Math.min(...ys) + 190),
    );
    pan = {
      x: ((width - Math.min(...xs) - Math.max(...xs)) * zoom) / 2,
      y: ((height - Math.min(...ys) - Math.max(...ys)) * zoom) / 2,
    };
    paint();
  }
  const left = box("board-tools"),
    right = box("board-tools");
  if (!frame) {
    function mode(c) {
      connect = c;
      origin = null;
      render();
    }
    const u = tool(tr("Undo diagram change", "撤销结构修改"), undoDiagram, "undo");
    u.disabled = !undo.length;
    left.append(
      tool(tr("Move", "移动"), () => mode(false), "move", connect ? "" : "on"),
      u,
    );
    if (wires)
      left.append(
        button(tr("Connect", "连线"), () => mode(!connect), connect ? "on" : "", "link", "connect"),
      );
    left.append(tool(tr("Add component", "添加部件"), addComponent, "plus"));
  }
  right.append(
    tool(
      tr("Zoom out", "缩小"),
      () => {
        zoom = Math.max(0.18, zoom / 1.25);
        paint();
      },
      "minus",
    ),
    tool(tr("Fit", "适应画布"), fit, "fit"),
    tool(
      tr("Zoom in", "放大"),
      () => {
        zoom = Math.min(50, zoom * 1.25);
        paint();
      },
      "plus",
    ),
  );
  if (frame) left.append(el("span", tr("Event ", "事件 ") + frame.id + "  /  " + frame.code));
  board.append(box("board-foot", left, right));
  paint();
  if (connect && !frame)
    board.append(
      el(
        "div",
        origin
          ? tr("Select destination", "点击终点")
          : tr("Select source or click a wire to remove it", "点击起点，或点击连线移除"),
        "wire-tip",
      ),
    );
  return board;
}
function shortName(s) {
  const n = /[^\x00-\x7F]/.test(s) ? 5 : 9;
  return s.length > n ? s.slice(0, n - 1) + "…" : s;
}
function drawCurve(node, id) {
  clearTimeout(curveTimer);
  const version = ++curveVersion;
  node.replaceChildren(el("small", tr("Updating…", "正在计算…")));
  curveTimer = setTimeout(async () => {
    try {
      const v = resolved(data, id);
      const { x, y, winner } = await post("/curve", {
        defaults: v,
        samples: data.samples.filter((r) => r.sample === v.sample),
      });
      if (version !== curveVersion || !node.isConnected) return;
      const plot = svg("svg", {
        viewBox: "0 0 332 165",
        class: "curve",
        role: "img",
        "aria-label": tr("Survival by age", "生存概率曲线"),
      });
      for (let i = 0; i <= 4; i++) {
        const y0 = 11 + 31 * i;
        plot.append(
          svg("path", { d: `M44 ${y0}H321`, stroke: "#d5e0e4" }),
          svg("text", { x: 38, y: y0 + 4, "text-anchor": "end" }, 100 - i * 25 + "%"),
          svg(
            "text",
            { x: 44 + i * 69.25, y: 156, "text-anchor": i === 4 ? "end" : i ? "middle" : "start" },
            fmt(+((x.at(-1) * i) / 4).toPrecision(3)),
          ),
        );
      }
      const line = x
        .map(
          (t, i) =>
            (i ? "L" : "M") +
            (44 + (t / x.at(-1)) * 277).toFixed(2) +
            " " +
            (135 - y[i] * 124).toFixed(2),
        )
        .join("");
      plot.append(
        svg("path", { d: line + "V135H44Z", fill: "#22bb9c30" }),
        svg("path", { d: line, fill: "none", stroke: "#008570", "stroke-width": 2.4 }),
      );
      node.replaceChildren(
        box(
          "row",
          el("span", tr("Survival probability", "生存概率")),
          el(
            "small",
            (winner ? label(winner.family) + " · " : "") +
              tr("Age", "年龄") +
              " (" +
              unit(data.system.time_unit) +
              ")",
          ),
        ),
        plot,
      );
    } catch (e) {
      if (version === curveVersion) node.replaceChildren(el("small", message(e.message), "warning"));
    }
  }, 175);
}
function inspector() {
  const id = chosen,
    v = resolved(data, id),
    chart = box("curve-area"),
    meta = attr(data, id);
  const panel = box(
    "panel inspector",
    box("row", el("small", tr("Selected component", "当前部件"), "over"), el("b", id, "chip")),
  );
  const name = el("input", null, "part-name");
  name.value = partLabel(data, id);
  name.setAttribute("aria-label", tr("Display name", "显示名称"));
  name.oninput = () => {
    annotate(id, { label: name.value.trim() || id });
    changed();
    $("inventory")?.replaceChildren(inventory());
    const label = Array.from(document.querySelectorAll("[data-id]"))
      .find((n) => n.dataset.id === id)
      ?.querySelector("text");
    if (label) label.textContent = partLabel(data, id).slice(0, 12);
  };
  panel.append(name);
  function field(k) {
    const def = schema.defaults[k];
    const field = el("label", fieldName(k, def, v)),
      x = control(v, k, def, (value) => {
        override(id, k, value);
        if (["family", "sample", "p1", "p2"].includes(k)) drawCurve(chart, id);
        $("inventory")?.replaceChildren(inventory());
      });
    if (k === "family") x.onchange = () => render();
    else
      x.onchange = () => {
        if (!x.value) render();
      };
    field.append(x);
    return field;
  }
  panel.append(
    field("family"),
    box("duo", ...["p1", "p2", "sample"].filter((k) => visible(k, v)).map(field)),
    chart,
  );
  const extras = details(tr("Policy, costs & initial state", "策略、费用和初始状态"));
  const fields = box(
    "duo",
    ...Object.keys(schema.defaults)
      .filter((k) => !["family", "p1", "p2", "sample"].includes(k))
      .map(field),
  );
  extras.append(
    fields,
    button(
      tr("Reset overrides", "恢复继承值"),
      () => {
        if (
          !confirm(
            tr("Restore group and default values for this component?", "恢复此部件的分组与默认值？"),
          )
        )
          return;
        data.overrides = data.overrides.filter((r) => r.scope !== "component" || r.id !== id);
        delete data.components.find((r) => r.id === id).age;
        changed();
        render();
      },
      "plain",
    ),
    button(tr("Remove component", "移除部件"), removeComponent, "plain danger"),
  );
  panel.append(extras);
  drawCurve(chart, id);
  return panel;
}
function inventory() {
  return table(
    [
      "ID",
      tr("Component", "部件"),
      tr("Lifetime", "寿命模型"),
      tr("Initial age", "初始年龄"),
      tr("Inspect every", "检测间隔"),
      tr("Threshold", "干预阈值"),
    ],
    data.components.map(({ id }) => {
      const v = resolved(data, id),
        u = " " + unit(data.system.time_unit);
      return [
        id,
        partLabel(data, id),
        label(v.family),
        fmt(v.age ?? 0) + u,
        +v.continuous ? tr("Continuous", "连续") : +v.every ? fmt(v.every) + u : "—",
        pct(v.threshold ?? 1),
      ];
    }),
    (i) => {
      chosen = data.components[i].id;
      render();
      $("title").scrollIntoView({ block: "start" });
    },
    data.components.findIndex((c) => c.id === chosen),
  );
}
function modelPage() {
  const ids = new Set(data.components.map((c) => c.id));
  if (!ids.size || ids.has(undefined) || ids.has("") || ids.size !== data.components.length) {
    editor.append(
      el(
        "p",
        tr(
          "Each component needs a unique ID. Check the positions table.",
          "每个部件需要唯一编号，请检查部件位置表。",
        ),
        "warning",
      ),
      button(tr("Positions", "部件位置"), () => switchTo("components")),
    );
    return;
  }
  if (!ids.has(chosen)) chosen = data.components[0].id;
  const mode = select(
    schema.system.topology[1].map((k) => [k, label(k)]),
    data.system.topology || "series",
    (v) => {
      setTopology(v);
      render();
    },
    tr("Topology", "结构"),
  );
  const board = diagram(data);
  if (!topology(data)) {
    board.append(
      button(
        tr("Edit logic in settings", "在设置中编辑逻辑"),
        () => switchTo(data.system.topology === "k_of_n" ? "system" : "links"),
        "wire-tip",
      ),
    );
  }
  const inv = box("inventory", inventory());
  inv.id = "inventory";
  editor.append(
    box("workspace", board, inspector()),
    box(
      "row list-head",
      el("h2", tr("Components", "部件")),
      box("actions", mode, button(tr("Add component", "添加部件"), addComponent, "", "plus", "add")),
    ),
    inv,
  );
  if (data.stages.length)
    editor.append(
      el(
        "p",
        tr("The table shows values before stage overrides.", "表中为应用阶段策略前的设置。"),
        "muted",
      ),
    );
}
