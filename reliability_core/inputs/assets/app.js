"use strict";
const $ = (id) => document.getElementById(id),
  editor = $("editor");
const copy = (value) => structuredClone(value);
function el(tag, text, cls) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}
function box(cls, ...children) {
  const node = el("div", null, cls);
  node.append(...children);
  return node;
}
function svg(tag, attrs = {}, content) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (content != null) node.textContent = content;
  return node;
}
const icons = {
  play: "M6 3L20 12 6 21Z",
  open: "M4 15V20H20V15M12 16V3M7 8L12 3 17 8",
  save: "M4 15V20H20V15M12 3V16M7 11L12 16 17 11",
  globe: "M22 12A10 10 0 1 1 2 12A10 10 0 1 1 22 12M2 12H22M12 2C5 8 5 16 12 22C19 16 19 8 12 2",
  book: "M12 6Q7 3 2 5V19Q7 17 12 20Q17 17 22 19V5Q17 3 12 6V20",
  plus: "M5 12H19M12 5V19",
  minus: "M5 12H19",
  fit: "M3 9V3H9M15 3H21V9M21 15V21H15M9 21H3V15",
  link: "M7 17L17 7M8 18A3 3 0 1 1 2 18A3 3 0 1 1 8 18M22 6A3 3 0 1 1 16 6A3 3 0 1 1 22 6",
  move: "M12 2V22M2 12H22M9 5L12 2 15 5M5 9L2 12 5 15M19 9L22 12 19 15M9 19L12 22 15 19",
  check: "M4 12L10 18 20 6",
  exit: "M11 3H4V21H11M9 12H22M16 6L22 12 16 18",
  gear: "M3 7H8M12 7H21M10 4V10M3 17H13M17 17H21M15 14V20",
  undo: "M3 10L8 5M3 10L8 15M3 10H15Q21 10 21 16V19",
  arrow: "M5 9L12 16 19 9",
  back: "M18 4L7 12 18 20M5 4V20",
  next: "M6 4L17 12 6 20M19 4V20",
  pause: "M8 5V19M16 5V19",
};
function icon(name) {
  const node = svg("svg", {
    viewBox: "0 0 24 24",
    width: 18,
    height: 18,
    fill: "none",
    stroke: "currentColor",
    "stroke-width": 1.8,
    "stroke-linecap": "round",
    "stroke-linejoin": "round",
    "aria-hidden": "true",
  });
  node.append(svg("path", { d: icons[name] }));
  return node;
}
function button(title, fn, cls = "", symbol, id) {
  const b = el("button", title, cls);
  b.type = "button";
  b.onclick = fn;
  if (symbol) b.prepend(icon(symbol));
  if (id) b.id = id;
  return b;
}
function tool(title, fn, symbol, cls = "") {
  const b = button("", fn, cls, symbol);
  b.title = title;
  b.setAttribute("aria-label", title);
  return b;
}
function anchor(title, url, cls = "") {
  const a = el("a", title, cls);
  a.href = url;
  return a;
}
function select(options, value, fn, title) {
  const x = el("select");
  for (const [k, v] of options) x.add(new Option(v, k));
  x.value = value;
  x.onchange = () => fn(x.value);
  x.setAttribute("aria-label", title);
  return x;
}
function table(head, rows, choose, highlight = -1) {
  const t = el("table");
  const tr = t.createTHead().insertRow();
  head.forEach((x) => tr.append(el("th", x)));
  const body = t.createTBody();
  rows.forEach((values, i) => {
    const line = body.insertRow();
    if (i === highlight) line.className = "highlight";
    if (choose) {
      line.classList.add("click");
      line.onclick = () => choose(i);
      line.tabIndex = 0;
      line.onkeydown = (e) => {
        if (e.key === "Enter") choose(i);
      };
    }
    values.forEach((x) => line.insertCell().append(x ?? "—"));
  });
  return box("scroll", t);
}
function details(title, ...children) {
  const d = el("details");
  d.append(el("summary", title), ...children);
  return d;
}
function stats(items) {
  return box("stats", ...items.map(([k, v]) => box("stat", el("small", k), el("strong", v ?? "—"))));
}
const fmt = (x) =>
  x == null || x === "" || !Number.isFinite(+x)
    ? "—"
    : (+x).toLocaleString(zh ? "zh-CN" : "en-US", { maximumSignificantDigits: 6 });
const pct = (x) => (x == null ? "—" : fmt(100 * x) + "%");
const unit = (u) => (["年", "year", "yr", "years"].includes(u || "year") ? tr("yr", "年") : u);
function notify(text = "", good = false) {
  const node = $("notice");
  node.hidden = !text;
  node.className = good ? "success" : "";
  node.replaceChildren(
    el("span", message(text)),
    button("×", () => notify(), "plain"),
  );
  if (text && !good) node.scrollIntoView({ block: "nearest" });
}
let config,
  schema,
  data,
  dirty = false,
  result,
  revision = 0,
  active = "model",
  page = 0,
  chosen = "P1",
  busy = false;
const tabs = {
  model: ["Model", "建模"],
  batch: ["Simulation", "模拟"],
  replay: ["Replay", "回放"],
  compare: ["Compare", "比较"],
};
const sections = {
  system: [
    [["Project & time", "项目与时间"], "name n time_unit start end period"],
    [["System failure", "系统失效"], "topology k source sink max_failures"],
    [["Lifetime dependence", "部件寿命依赖"], "mode kind rho length kernel"],
    [["Sample size & logging", "样本量与日志"], "runs target confidence seed level snapshots"],
  ],
  defaults: [
    [["Lifetime & initial state", "寿命与初始状态"], "family p1 p2 sample age speed failed"],
    [
      ["Inspections", "检测策略"],
      "every at on_failure_of continuous threshold noise inspection_duration",
    ],
    [
      ["Maintenance", "维护动作"],
      "preventive corrective extension repair_duration replacement_duration online",
    ],
    [["Unit costs", "每件次费用"], "failure_cost maintenance_cost inspection_cost"],
  ],
};
function changed(diagramChange = false) {
  if (!diagramChange) {
    undo = [];
    origin = null;
  }
  dirty = true;
  revision++;
  result = null;
  notify();
  if ($("valid")) {
    $("valid").textContent = tr("Check model", "检查输入");
    $("valid").className = "";
  }
}
function switchTo(key) {
  active = key;
  page = 0;
  notify();
  render();
  window.scrollTo(0, 0);
}
function control(row, k, def, set) {
  const kind = def[1],
    title = fieldName(k, def, row),
    list = Array.isArray(kind);
  const x = el(list ? "select" : "input");
  x.name = k;
  x.setAttribute("aria-label", title);
  if (list) {
    const choices = ["", ...kind];
    if (row[k] != null && !choices.includes(String(row[k]))) choices.push(String(row[k]));
    for (const val of choices)
      x.add(
        new Option(
          val === ""
            ? "—"
            : k === "field"
              ? fieldName(val, schema.defaults[val] || [val], row)
              : label(val),
          val,
        ),
      );
  } else if (kind !== "text") {
    x.type = "number";
    x.step = kind === "int" ? "1" : "any";
  }
  x.value = row[k] ?? "";
  x.oninput = () => {
    if (set) {
      set(x.value);
      return;
    }
    if (x.value === "") delete row[k];
    else row[k] = x.value;
    changed();
  };
  return x;
}
function visible(key, { mode, topology, family }) {
  if (key === "k") return topology === "k_of_n";
  if (["source", "sink"].includes(key)) return topology === "network";
  if (key === "kind") return ![undefined, "independent", "custom"].includes(mode);
  if (key === "rho") return mode === "constant";
  if (["length", "kernel"].includes(key)) return mode === "spatial";
  if (key === "sample") return ["fit", "empirical", "kde"].includes(family);
  if (key === "p1" || key === "p2") return Boolean(families[family]?.[key === "p1" ? 0 : 2]);
  return true;
}
function fields() {
  const row = data[active];
  for (const [title, keys] of sections[active]) {
    const grid = box("fields");
    for (const k of keys.split(" ").filter((k) => visible(k, row))) {
      const def = schema[active][k],
        field = el("label", fieldName(k, def, row)),
        x = control(row, k, def);
      if (["mode", "topology", "family"].includes(k)) x.onchange = () => render();
      if (k === "topology") x.oninput = () => setTopology(x.value);
      if (k === "mode")
        x.oninput = () => {
          if (data.matrix != null && x.value !== "matrix") {
            if (!confirm(tr("Discard the current correlation matrix?", "移除当前相关矩阵？"))) {
              x.value = row.mode;
              return;
            }
            delete data.matrix;
          }
          row.mode = x.value;
          changed();
        };
      field.append(x, el("small", tr(helpText[k] || "", def[2])));
      grid.append(field);
    }
    editor.append(box("panel", el("h3", tr(...title)), grid));
    if (keys.startsWith("mode") && row.mode === "matrix") {
      const x = el("textarea");
      x.rows = 4;
      x.value = typeof data.matrix === "string" ? data.matrix : JSON.stringify(data.matrix || []);
      x.oninput = () => {
        try {
          data.matrix = JSON.parse(x.value);
        } catch {
          data.matrix = x.value;
        }
        changed();
      };
      editor.append(
        el("p", tr("N × N JSON matrix in component order", "按部件顺序填写 N × N 的 JSON 数组")),
        x,
      );
    }
    if (keys.startsWith("mode") && row.mode === "custom")
      editor.append(
        el("p", tr("Custom samplers require Python.", "自定义抽样需使用 Python。"), "warning"),
      );
  }
}
function grid() {
  const fields = schema.tables[active][2],
    rows = data[active],
    size = 40;
  const cols = Object.entries(fields),
    tab = active;
  page = Math.min(page, Math.max(0, Math.ceil(rows.length / size) - 1));
  const start = page * size;
  function mutate(fn) {
    fn();
    if (tab === "components" && rows.length) data.system.n = rows.length;
    changed();
    render();
  }
  const head = cols.map(([k, v]) =>
    tr(
      {
        samples: { failed: "Failure observed" },
        links: { kind: "Type", source: "Origin / set / time", target: "Destination / shock" },
        stages: { name: "Stage" },
      }[tab]?.[k] ||
        english[k] ||
        k,
      v[0],
    ),
  );
  editor.append(
    el("p", tr(tableHints[tab], schema.tables[tab][1]), "muted"),
    table(
      ["#", ...head, ""],
      rows
        .slice(start, start + size)
        .map((row, j) => [
          start + j + 1,
          ...cols.map(([k, v]) => control(row, k, v)),
          button(tr("Remove", "移除"), () => mutate(() => rows.splice(start + j, 1)), "plain danger"),
        ]),
    ),
  );
  const actions = box(
    "actions",
    button(
      tr("Add row", "添加一行"),
      () =>
        mutate(() => {
          rows.push({});
          page = Math.floor((rows.length - 1) / size);
        }),
      "",
      "plus",
    ),
  );
  if (start)
    actions.append(
      button(tr("Previous", "上一页"), () => {
        page--;
        render();
      }),
    );
  if (start + size < rows.length)
    actions.append(
      button(tr("Next", "下一页"), () => {
        page++;
        render();
      }),
    );
  if (rows.length)
    actions.append(
      button(
        tr("Clear table", "清空本表"),
        () => {
          if (confirm(tr("Remove all rows?", "确定清空本表？"))) mutate(() => (rows.length = 0));
        },
        "plain danger",
      ),
    );
  editor.append(actions);
}
function report() {
  if (!result) {
    editor.append(button(tr("Validate inputs", "检查输入"), validate, "primary"));
    return;
  }
  const r = result;
  editor.append(
    stats([
      [tr("Components", "部件数"), r.order.length],
      [tr("Planned paths", "计划样本量"), fmt(r.plan.runs)],
      [tr("Seed", "随机种子"), r.plan.seed],
      [tr("Log level", "日志等级"), r.plan.level],
    ]),
  );
  for (const w of r.warnings) editor.append(el("p", message(w), "warning"));
  for (const [key, fit] of Object.entries(r.fits)) {
    editor.append(
      el("h3", tr("Lifetime fit", "寿命拟合") + " · " + key),
      el(
        "p",
        fmt(fit.failures) +
          tr(" failures, ", " 条失效，") +
          fmt(fit.censored) +
          tr(" right censored. Lowest JS divergence used.", " 条右删失。取 JS 散度最小者。"),
      ),
      table(
        [tr("Model", "模型"), "JS (bit)", "p1", "p2"],
        fit.ranking.map((f) => [label(f.family), fmt(f.js), fmt(f.parameters.p1), fmt(f.parameters.p2)]),
        null,
        0,
      ),
    );
  }
  if (r.matrix_preview)
    editor.append(
      el("h3", tr("Correlation matrix · first 10", "相关矩阵 · 前 10 个位置")),
      table(
        ["ID", ...r.order.slice(0, 10)],
        r.matrix_preview.map((v, i) => [r.order[i], ...v.map(fmt)]),
      ),
    );
  editor.append(
    el("h3", tr("Before stage overrides", "应用阶段策略前")),
    table(
      [
        "ID",
        ...[
          "family",
          "age",
          "every",
          "threshold",
          "failure_cost",
          "maintenance_cost",
          "inspection_cost",
        ].map((k) => fieldName(k, schema.defaults[k], {})),
      ],
      r.order.map((k) => {
        const a = r.resolved[k];
        return [
          k,
          label(a.family),
          a.age ?? 0,
          a.every ?? 0,
          a.threshold ?? 1,
          a.failure_cost ?? 0,
          a.maintenance_cost ?? 0,
          a.inspection_cost ?? 0,
        ];
      }),
    ),
    details(tr("Full report", "展开的配置与版本"), el("pre", JSON.stringify(r, null, 2))),
  );
}
async function post(route, payload, binary = false) {
  const res = await fetch(route, {
    method: "POST",
    headers: { "Content-Type": binary ? "application/octet-stream" : "application/json" },
    body: binary ? payload : JSON.stringify(payload),
  });
  if (!res.headers.get("content-type")?.includes("json")) throw Error("HTTP " + res.status);
  const reply = await res.json();
  if (!res.ok) throw Error(reply.error || "HTTP " + res.status);
  return reply;
}
async function task(fn) {
  if (busy) return;
  busy = true;
  document.body.setAttribute("aria-busy", "true");
  document.querySelector("main").inert = true;
  notify();
  try {
    await fn();
  } catch (e) {
    notify(e.message);
  } finally {
    busy = false;
    document.querySelector("main")?.removeAttribute("inert");
    document.body.removeAttribute("aria-busy");
  }
}
function validate() {
  return task(async () => {
    result = (await post("/prepare", data)).report;
    data.system.seed = result.plan.seed;
    switchTo("report");
  });
}
function proceed() {
  return !dirty || confirm(tr("Replace unsaved edits?", "当前修改尚未保存，继续将覆盖输入。"));
}
function openProject(project, focus) {
  if (!project || typeof project !== "object" || Array.isArray(project))
    throw Error(tr("Select a project JSON file", "请选择项目 JSON 文件"));
  const tables = Object.keys(schema.tables);
  if (
    Object.keys(project).some((k) => !["system", "defaults", "layout", "matrix", ...tables].includes(k))
  )
    throw Error(tr("Unknown project fields", "未知项目字段"));
  project.system ??= {};
  project.defaults ??= {};
  project.layout ??= {};
  for (const k of tables) {
    project[k] ??= [];
    if (!Array.isArray(project[k])) throw Error(k + tr(" must be an array", " 必须是表格"));
  }
  const rows = [
    project.system,
    project.defaults,
    project.layout,
    ...tables.flatMap((k) => project[k]),
    ...Object.values(project.layout),
  ];
  if (
    rows.some(
      (r) =>
        !r ||
        typeof r !== "object" ||
        Array.isArray(r) ||
        Object.values(r).some(
          (v) => v !== null && typeof v === "object" && !Array.isArray(v) && r !== project.layout,
        ),
    )
  )
    throw Error(tr("Invalid project rows", "项目行无效"));
  if (project.components.length > 512 || tables.reduce((n, k) => n + project[k].length, 0) > 20000)
    throw Error(tr("Web limit: 512 components and 20,000 rows", "网页最多 512 个部件和 20,000 行明细"));
  if (!project.components.length && project.system.n > 0 && project.system.n <= 512) {
    project.components = Array.from({ length: +project.system.n }, (_, i) => ({ id: "P" + (i + 1) }));
  }
  if (project.components.some((p) => typeof p.id !== "string" && typeof p.id !== "number"))
    throw Error(tr("Each component needs an ID", "每个部件都需要编号"));
  project.components.forEach((p) => (p.id = String(p.id).trim()));
  data = project;
  chosen = focus || data.components[0]?.id;
  selection = { summary: [...catalog.defaults], components: [], periods: [] };
  resetDiagram();
  replayData = null;
  changed();
  dirty = false;
  switchTo("model");
}
function download(obj, name) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(obj, null, 2)], { type: "application/json" }));
  const a = anchor("", url);
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}
function projectMenu() {
  const menu = details(tr("Project", "项目"));
  menu.className = "menu";
  menu.firstChild.append(icon("arrow"));
  const fresh = {
    system: {
      name: tr("New project", "新建项目"),
      n: 1,
      end: 50,
      time_unit: "year",
      topology: "series",
      mode: "independent",
      runs: 1000,
    },
    defaults: { family: "weibull", p1: 2.5, p2: 12, every: 2, threshold: 0.8 },
  };
  const line = copy(config.example);
  if (!zh) Object.assign(line.system, { name: "Water pipeline A", time_unit: "year" });
  const choose = (p, id) => () => {
    if (proceed()) openProject(copy(p), id);
  };
  menu.append(
    box(
      "dropdown",
      button(tr("New project", "新建"), choose(fresh), "", "plus", "fresh"),
      button(tr("Pump station", "泵站示例"), choose(pumpStation(), "P1"), "", "link"),
      button(tr("Pipeline example", "管线示例"), choose(line), "", "link", "reset"),
      button(
        tr("Import Excel / JSON", "导入 Excel / JSON"),
        () => {
          if (proceed()) $("file").click();
        },
        "",
        "open",
        "load",
      ),
      anchor(tr("Excel template", "下载 Excel 模板"), zh ? "/template.xlsx" : "/template-en.xlsx"),
      button(
        tr("Save project JSON", "保存 JSON"),
        () => {
          download(data, "relipath-project.json");
          dirty = false;
        },
        "",
        "save",
        "save",
      ),
    ),
  );
  return menu;
}
function header() {
  const mainTab = tabs[active] ? active : "model";
  document.documentElement.lang = tr("en", "zh-CN");
  document.title = "relipath · " + tr(...tabs[mainTab]);
  $("tabs").replaceChildren(
    ...Object.entries(tabs).map(([k, words]) => {
      const b = button(tr(...words), () => switchTo(k), k === mainTab ? "selected" : "", null, k);
      if (k === mainTab) b.setAttribute("aria-current", "page");
      return b;
    }),
  );
  const guide = anchor(tr("Help", "使用手册"), "/guide#quickstart-" + document.documentElement.lang);
  guide.prepend(icon("book"));
  guide.target = "_blank";
  guide.rel = "noopener";
  $("links").replaceChildren(button(tr("EN", "中文"), toggleLanguage, "", "globe", "language"), guide);
  $("language").title = tr("切换到中文", "Switch to English");
  if (config.exit_token) $("links").append(tool(tr("Exit", "退出程序"), exitApp, "exit"));
  const title =
    active === "model"
      ? tr("System model", "系统建模")
      : active === "replay"
        ? tr("Event replay", "事件回放")
        : tr(...(tabs[active] || tableTitles[active]));
  const group = box("actions");
  if (mainTab === "model") {
    group.append(
      button(
        active === "model" ? tr("Settings", "模型设置") : tr("Diagram", "结构图"),
        () => switchTo(active === "model" ? "system" : "model"),
        "",
        "gear",
      ),
      button(tr("Run once", "试跑一次"), () => runTrace(), "", "play", "run"),
      button(tr("Run simulation", "批量模拟"), () => switchTo("batch"), "primary", "play", "simulate"),
    );
  }
  if (mainTab === "batch" && job.state === "done")
    group.append(csvLink(), button(tr("Pin to compare", "加入比较"), pinBatch, "primary", "plus"));
  if (mainTab === "replay")
    group.append(
      button(tr("Replay current model", "试跑当前模型"), () => runTrace(), "primary", "play", "run"),
    );
  const titleProject =
    mainTab === "batch" && job.state !== "empty"
      ? job.name
      : mainTab === "replay" && replayData
        ? replayData.project.system.name
        : data.system.name;
  const crumb = box("crumb", projectMenu(), el("span", "/"), el("span", projectName(titleProject)));
  $("title").replaceChildren(box("heading", box("titles", crumb, el("h1", title)), group));
}
function projectName(name) {
  return (
    {
      "Water pipeline A": tr("Water pipeline A", "输水管线 A"),
      "输水管线 A": tr("Water pipeline A", "输水管线 A"),
      "Pump station": tr("Pump station", "泵站"),
    }[name] ||
    name ||
    tr("Untitled", "未命名")
  );
}
function render() {
  stopPlayback();
  header();
  editor.replaceChildren();
  if (!tabs[active]) {
    const nav = box("subnav");
    for (const k of Object.keys(tableTitles))
      nav.append(button(tr(...tableTitles[k]), () => switchTo(k), active === k ? "selected" : ""));
    editor.append(nav);
    if (active === "report") report();
    else if (sections[active]) fields();
    else grid();
    editor.append(
      box("actions", button(tr("Validate inputs", "检查输入"), validate, "primary", "check", "prepare")),
    );
  } else ({ model: modelPage, batch: renderBatch, replay: replayPage, compare: comparePage })[active]();
}
async function exitApp() {
  if (!confirm(tr("Exit and discard unsaved inputs and batch data?", "退出并清除未保存的输入和批次？")))
    return;
  const res = await fetch("/exit", {
    method: "POST",
    headers: { "X-Workbench-Token": config.exit_token },
  });
  if (!res.ok) return notify(tr("Use the launcher to exit", "请通过启动窗口退出"));
  clearTimeout(timer);
  stopPlayback();
  window.onbeforeunload = null;
  document.body.replaceChildren(
    box("ended", el("h1", "relipath"), el("p", tr("You can close this tab.", "现在可以关闭此标签页。"))),
  );
}
async function init() {
  config = await (await fetch("/schema")).json();
  schema = config.schema;
  catalog = config.outputs;
  editor.onsubmit = (e) => e.preventDefault();
  document.addEventListener("click", (e) => {
    if (!e.target.closest(".menu summary")) document.querySelector(".menu")?.removeAttribute("open");
  });
  $("file").onchange = async () => {
    const file = $("file").files[0];
    if (!file) return;
    $("file").value = "";
    await task(async () => {
      if (file.size > 8388608) throw Error(tr("File exceeds 8 MiB", "文件超过 8 MiB"));
      openProject(
        /\.xlsx$/i.test(file.name)
          ? await post("/import", file, true)
          : JSON.parse((await file.text()).replace(/^\uFEFF/, "")),
      );
    });
  };
  window.onbeforeunload = (e) => {
    if (dirty) {
      e.preventDefault();
      e.returnValue = true;
    }
  };
  openProject(pumpStation(), "P1");
  await restoreBatch();
}
init().catch((e) => notify(e.message));
