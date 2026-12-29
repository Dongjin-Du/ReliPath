"use strict";
// Batch results belong to the submitted project, even while the form is edited.
let catalog,
  selection,
  job = { state: "empty" },
  workers = "auto",
  timer,
  pendingBatch = false;
const metricsZH = {
  failures: "部件失效",
  system_failures: "系统故障",
  inspections: "检测件次",
  visits: "检测批次",
  replacements: "换新",
  preventive: "预防换新",
  corrective: "故障后换新",
  extensions: "延寿",
  failure_cost: "故障损失",
  maintenance_cost: "维护费用",
  inspection_cost: "检测费用",
  total_cost: "总费用",
  downtime: "停机时长",
  uptime: "运行时长",
  availability: "可用率",
  first_failure_time: "首次系统故障时刻",
  stage: "结束阶段",
  time_unit: "时间单位",
  termination_reason: "结束原因",
  censored: "未观察到系统故障",
  start_time: "开始时刻",
  end_time: "结束时刻",
  performance: "末态性能",
  operating: "终点运行",
  instance: "安装代次",
  installed: "安装时刻",
  state: "末态",
  age: "有效年龄",
  limit: "寿命上限",
  remaining: "剩余寿命",
  last_inspection: "末次检测时刻",
  last_measurement: "末次检测读数",
};
let pins = [],
  chartKey,
  binRequest = 0;
function metricName(k) {
  const key = k.slice(k.lastIndexOf(".") + 1);
  return (
    (key === k ? "" : k.slice(0, k.lastIndexOf(".")) + " · ") +
    tr(
      key.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase()),
      metricsZH[key] || key,
    )
  );
}
function outputOptions(group, title) {
  const d = details(""),
    header = d.firstChild,
    grid = box("checks");
  function count() {
    header.textContent = title + " · " + selection[group].length;
  }
  for (const key of catalog[group]) {
    const item = el("label"),
      x = el("input");
    x.type = "checkbox";
    x.value = key;
    x.name = group;
    x.checked = selection[group].includes(key);
    x.onchange = () => {
      selection[group] = [...grid.querySelectorAll("input:checked")].map((n) => n.value);
      count();
    };
    item.append(x, metricName(key));
    grid.append(item);
  }
  d.append(grid);
  count();
  if (group !== "summary") {
    const comp = group === "components",
      name = comp ? "component_ids" : "period_ids",
      x = el("input");
    x.placeholder = comp
      ? tr("Component IDs, e.g. P1,P2. Blank for all.", "部件编号，如 P1,P2，留空取全部")
      : tr("Periods, e.g. 1,5,10. Blank for all.", "时段序号，如 1,5,10，留空取全部");
    x.value = (selection[name] || []).join(",");
    x.setAttribute("aria-label", x.placeholder);
    x.oninput = () => {
      const a = x.value
        .split(/[,，]/)
        .map((k) => k.trim())
        .filter(Boolean);
      if (!a.length) delete selection[name];
      else selection[name] = comp ? a : a.map(Number);
    };
    d.append(x);
  }
  return d;
}
function batchForm() {
  const group = box("fields");
  for (const k of ["runs", "seed"]) {
    const field = el("label", fieldName(k, schema.system[k], data.system));
    const x = control(data.system, k, schema.system[k]);
    x.min = k === "runs" ? 1 : 0;
    if (k === "runs") {
      x.max = catalog.max_runs;
      x.placeholder = "1";
      if (data.system.target != null) {
        x.disabled = true;
        x.value = result?.plan.runs ?? "";
        field.append(el("small", tr("Target overrides M", "按目标概率计算")));
      }
    } else x.placeholder = tr("Random", "随机生成");
    field.append(x);
    group.append(field);
  }
  const w = el("label", tr("CPU workers", "本机并行进程"));
  const list = [
    ["auto", tr("Automatic", "自动选择")],
    ...Array.from({ length: catalog.max_workers }, (_, i) => [i + 1, i + 1]),
  ];
  const count = select(list, workers, (v) => (workers = v === "auto" ? v : +v), w.textContent);
  count.name = "workers";
  w.append(count);
  group.append(w);
  editor.append(
    box(
      "panel",
      box(
        "row",
        el("h2", tr("Monte Carlo", "蒙特卡洛模拟")),
        button(tr("Check inputs", "检查输入"), validate, "", "check"),
      ),
      group,
      el(
        "p",
        tr(
          "Each path keeps its ID, seed, end time, stopping reason and censoring flag.",
          "每条路径始终保留编号、种子、结束时刻、结束原因和删失标志。",
        ),
        "muted",
      ),
      button(tr("Start simulation", "开始模拟"), startBatch, "primary", "play", "launch"),
    ),
    box(
      "panel",
      el("h3", tr("Outputs to record", "选择要记录的输出")),
      outputOptions("summary", tr("System", "系统汇总")),
      outputOptions("components", tr("By component", "分部件")),
      outputOptions("periods", tr("By period", "分时段")),
    ),
  );
}
async function startBatch() {
  if (pendingBatch || !editor.reportValidity()) return;
  if (!["summary", "periods", "components"].some((k) => selection[k].length))
    return notify(tr("Choose an output", "请至少选择一项输出"));
  pendingBatch = true;
  clearTimeout(timer);
  notify();
  $("launch").disabled = true;
  if (!selection.components.length) delete selection.component_ids;
  if (!selection.periods.length) delete selection.period_ids;
  const rev = revision;
  try {
    job = await post("/batch", { project: data, outputs: selection, workers });
    if (rev === revision) data.system.seed = job.seed;
    chartKey = null;
    if (active === "batch") render();
    await restoreBatch();
  } catch (e) {
    notify(e.message);
    if ($("launch")) $("launch").disabled = false;
  } finally {
    pendingBatch = false;
  }
}
async function restoreBatch() {
  clearTimeout(timer);
  const prev = job.state;
  try {
    const res = await fetch("/batch", { cache: "no-store" });
    if (!res.ok) throw Error(tr("Cannot read batch", "无法查询批次"));
    job = await res.json();
    if (job.state === "running") timer = setTimeout(restoreBatch, 450);
    if (active === "batch" && (prev !== job.state || job.state === "running")) render();
  } catch (e) {
    notify(e.message);
    if (prev === "running") timer = setTimeout(restoreBatch, 2000);
  }
}
async function manageBatch(action) {
  if (
    action === "clear" &&
    job.state === "done" &&
    !confirm(
      tr(
        "Clear raw records from memory? Export CSV first. Pinned summaries remain in this tab.",
        "清除内存中的原始记录？需要留档请先导出 CSV。已加入比较的汇总将保留在当前标签页。",
      ),
    )
  )
    return;
  clearTimeout(timer);
  try {
    job = await post("/batch/" + action, { id: job.id });
    if (active === "batch") render();
    if (job.state === "running") timer = setTimeout(restoreBatch, 250);
  } catch (e) {
    notify(e.message);
    await restoreBatch();
  }
}
function csvLink() {
  const csv = anchor(tr("Export CSV", "下载原始 CSV"), "/batch/" + job.id + "/raw.csv", "download");
  csv.download = "";
  csv.prepend(icon("save"));
  return csv;
}
function trend() {
  const box1 = box("trend");
  const pts = (job.trend || []).filter(([, p]) => p != null);
  if (!pts.length || job.trend.at(-1)[1] == null) return box1;
  const plot = svg("svg", {
    viewBox: "0 0 700 126",
    role: "img",
    "aria-label": tr("Cumulative failure probability", "累计故障概率"),
  });
  for (const [y, t] of [
    [10, "100%"],
    [60, "50%"],
    [110, "0%"],
  ]) {
    plot.append(
      svg("path", { d: "M50 " + y + "H692", stroke: "#d5e0e4" }),
      svg("text", { x: 45, y: y + 4, "text-anchor": "end" }, t),
    );
  }
  const line = pts
    .map(([m, v], i) => (i ? "L" : "M") + (50 + (640 * m) / job.total) + " " + (110 - v * 100))
    .join("");
  plot.append(svg("path", { d: line, stroke: "#008570", "stroke-width": 2, fill: "none" }));
  box1.append(
    box(
      "row",
      el("b", tr("Running failure estimate", "累计系统故障概率估计")),
      el("span", pct(pts.at(-1)[1])),
    ),
    plot,
    el(
      "small",
      tr(
        "Completed paths in run ID order. Use a prespecified sample size for inference.",
        "按路径编号累计。统计推断需事先确定样本量。",
      ),
    ),
  );
  return box1;
}
function bins(stat) {
  if (stat.histogram) {
    const { counts, edges } = stat.histogram;
    return counts.map((count, i) => [
      "[" + fmt(edges[i]) + ", " + fmt(edges[i + 1]) + (i === counts.length - 1 ? "]" : ")"),
      count,
    ]);
  }
  return (stat.frequencies || []).map((f) => [
    typeof f.value === "number" ? fmt(f.value) : String(f.value),
    f.count,
  ]);
}
async function pathsFor(node, key, index, offset = 0) {
  const req = ++binRequest;
  try {
    const page = await post("/batch/paths", { id: job.id, metric: key, bin: index, offset });
    if (req !== binRequest || page.id !== job.id || !node.isConnected) return;
    const bar = box("actions");
    if (offset)
      bar.append(button(tr("Previous", "上一页"), () => pathsFor(node, key, index, offset - 20)));
    if (offset + 20 < page.total)
      bar.append(button(tr("Next", "下一页"), () => pathsFor(node, key, index, offset + 20)));
    node.replaceChildren(
      box("row", el("h3", fmt(page.total) + tr(" matching paths", " 条匹配路径")), bar),
      table(
        [tr("Path", "路径"), metricName(key), tr("Seed", "种子"), ""],
        page.items.map((r) => [
          r.run_id,
          String(r.value),
          r.seed,
          button(tr("Replay", "回放"), () => runTrace(r.run_id), "plain", "play"),
        ]),
      ),
    );
    node.scrollIntoView({ block: "nearest" });
  } catch (e) {
    notify(e.message);
  }
}
function drawDistribution(node, key, stat) {
  const rows = bins(stat),
    max = Math.max(1, ...rows.map((r) => r[1])),
    plot = box("histogram"),
    paths = box("matches");
  node.replaceChildren();
  if (!stat.n) {
    node.append(el("p", tr("No observations", "没有观测值")));
    return;
  }
  rows.forEach(([range, count], i) => {
    const fill = box("fill");
    fill.style.width = (100 * count) / max + "%";
    const bar = button(
      "",
      () => {
        for (const b of plot.children) b.classList.remove("picked");
        bar.classList.add("picked");
        pathsFor(paths, key, i);
      },
      "bar-row",
    );
    bar.disabled = !count;
    bar.append(
      el("span", range),
      box("track", fill),
      el("span", fmt(count) + " · " + pct(count / stat.n)),
    );
    plot.append(bar);
  });
  node.append(
    el(
      "p",
      tr("Select a bar to inspect its paths. ", "点击条形图查看对应路径。") +
        tr("Observed ", "有效 ") +
        fmt(stat.n) +
        tr(" · Missing ", " · 缺失 ") +
        fmt(stat.missing),
      "muted",
    ),
    plot,
    paths,
  );
  if (key === "first_failure_time")
    node.append(
      el(
        "p",
        tr("Only paths with observed failures enter this distribution.", "仅统计已发生系统故障的路径。"),
        "warning",
      ),
    );
}
function batchResults() {
  const { metrics, risk: r } = job.statistics;
  editor.append(
    stats([
      [tr("Completed", "完成路径"), fmt(job.total)],
      [tr("Time", "耗时"), fmt(job.elapsed) + " s"],
      [tr("Workers", "进程"), job.workers],
      [tr("Failure paths", "发生系统故障"), fmt(r.hits)],
      [tr("Mission failure risk", "任务期故障概率"), pct(r.probability)],
      [pct(r.confidence) + tr(" upper bound", " 单侧上限"), pct(r.upper)],
    ]),
  );
  if (r.unknown)
    editor.append(
      el(
        "p",
        fmt(r.unknown) +
          tr(
            " paths stopped before failure. Risk at the horizon is unknown.",
            " 条路径提前结束且未发生故障，任务期风险未知。",
          ),
        "warning",
      ),
    );
  else
    editor.append(
      el(
        "p",
        tr(
          "At least one system failure per path. The exact one-sided binomial bound assumes independent paths and a prespecified policy and sample size.",
          "按任务期内至少发生一次系统故障的路径计数。单侧精确二项上限假定独立路径、预先确定的策略和样本量。",
        ),
        "muted",
      ),
    );
  if (r.target != null)
    editor.append(
      el(
        "p",
        tr("Target ", "目标 ") +
          pct(r.target) +
          (r.below_target
            ? tr(" · Upper bound below target", " · 单侧上限低于目标")
            : tr(" · Not demonstrated", " · 未证实达标")),
        "warning",
      ),
    );
  if (r.early)
    editor.append(
      el(
        "p",
        fmt(r.early) +
          tr(
            " paths ended early. Costs and counts stop at termination.",
            " 条路径提前结束，费用与件次仅累计到停止时刻。",
          ),
        "warning",
      ),
    );
  const keys = Object.keys(metrics),
    graph = box("distribution");
  if (!keys.includes(chartKey)) chartKey = keys.includes("total_cost") ? "total_cost" : keys[0];
  const set = (k) => {
    chartKey = k;
    drawDistribution(graph, k, metrics[k]);
  };
  if (keys.length) {
    const menu = select(
      keys.map((k) => [k, metricName(k)]),
      chartKey,
      set,
      tr("Metric", "分布指标"),
    );
    const title = box("row", el("h2", tr("Distribution", "经验分布")), menu);
    editor.append(box("panel", title, graph));
    set(chartKey);
    editor.append(
      el("h2", tr("Statistics", "同名指标统计")),
      table(
        [
          tr("Metric", "指标"),
          "n",
          tr("Missing", "缺失"),
          tr("Mean", "均值"),
          "SD",
          "SE",
          "Min",
          "P05",
          "P50",
          "P95",
          "Max",
        ],
        keys.map((k) => [
          button(
            metricName(k),
            () => {
              menu.value = k;
              set(k);
              title.scrollIntoView();
            },
            "plain",
          ),
          ...["n", "missing", "mean", "std", "se", "min", "p05", "median", "p95", "max"].map((f) =>
            fmt(metrics[k][f]),
          ),
        ]),
      ),
    );
  }
  const cols = Object.keys(job.preview[0]);
  editor.append(
    details(tr("Risk convergence", "风险收敛曲线"), trend()),
    details(
      tr("Raw preview · first 5 paths, up to 14 fields", "原始记录预览 · 前 5 行，最多 14 列"),
      table(
        cols,
        job.preview.map((r) => cols.map((k) => String(r[k] ?? "—"))),
      ),
    ),
  );
}
function renderBatch() {
  if (job.state === "empty") return batchForm();
  const row = box(
    "row batch-label",
    el(
      "span",
      projectName(job.name) +
        " · " +
        job.start +
        " – " +
        job.end +
        " " +
        unit(job.unit) +
        " · " +
        tr("Seed ", "种子 ") +
        job.seed +
        tr(" · Submitted model", " · 结果对应提交时的输入"),
    ),
  );
  if (job.state === "done")
    row.append(
      button(
        tr("Save batch inputs", "保存批次输入"),
        async () => {
          try {
            download(await post("/batch/project", { id: job.id }), "relipath-batch.json");
          } catch (e) {
            notify(e.message);
          }
        },
        "plain",
        "save",
      ),
      button(tr("Clear batch", "清除批次"), () => manageBatch("clear"), "plain danger"),
    );
  editor.append(row);
  if (job.state === "running") {
    const progress = el("progress");
    progress.max = job.total;
    progress.value = job.completed;
    editor.append(
      box(
        "panel",
        box(
          "row",
          el("h2", fmt(job.completed) + " / " + fmt(job.total)),
          el("b", fmt(job.elapsed || 0) + " s"),
        ),
        progress,
        trend(),
        button(tr("Cancel", "取消计算"), () => manageBatch("cancel")),
      ),
    );
  } else if (job.state === "done") batchResults();
  else
    editor.append(
      el(
        "p",
        message(job.error || tr("Cancelled. Partial paths excluded.", "已取消，部分路径未进入统计。")),
        "warning",
      ),
      button(tr("Back to setup", "返回设置"), () => manageBatch("clear")),
    );
}
function pinBatch() {
  if (pins.some((p) => p.id === job.id)) return switchTo("compare");
  if (pins.length >= 4)
    return notify(tr("Remove a comparison first. Limit 4.", "比较上限为 4 项，请先移除一项。"));
  const name = prompt(
    tr("Name this policy", "为策略命名"),
    projectName(job.name) + " · " + String.fromCharCode(65 + pins.length),
  );
  if (!name?.trim()) return;
  const {
    id,
    start,
    end,
    unit: u,
    seed,
    total,
    statistics: { metrics, risk },
  } = job;
  const summary = {};
  for (const k of catalog.summary) if (metrics[k]?.kind === "number") summary[k] = copy(metrics[k]);
  pins.push({ id, name: name.trim(), start, end, unit: u, seed, total, risk, metrics: summary });
  switchTo("compare");
}
function comparePage() {
  editor.append(
    box(
      "row",
      el(
        "p",
        tr(
          "Pin a completed batch, export CSV, clear the batch and repeat with a second policy. Pinned summaries live only in this tab until reload.",
          "完成批次后加入比较，导出 CSV，清除批次，再模拟另一策略。比较汇总仅保存到当前标签页刷新前。",
        ),
        "muted",
      ),
      button(tr("Simulation", "批量模拟"), () => switchTo("batch"), "", "play"),
    ),
  );
  if (!pins.length) return;
  if (
    new Set(pins.map((p) => [p.start, p.end, unit(p.unit)].join("/"))).size > 1 ||
    pins.some((p) => p.risk.early)
  )
    editor.append(
      el(
        "p",
        tr(
          "Different horizons, units or early stops. Avoid direct cost comparisons.",
          "时间范围、单位不同或存在提前停止，请勿直接比较费用。",
        ),
        "warning",
      ),
    );
  const rows = [
    [tr("Horizon", "时段"), (p) => p.start + " – " + p.end + " " + unit(p.unit)],
    [tr("Paths", "路径数"), (p) => fmt(p.total)],
    [tr("Seed", "种子"), (p) => p.seed],
    [tr("Failure probability", "故障概率"), (p) => pct(p.risk.probability)],
    [tr("Upper bound", "单侧上限"), (p) => pct(p.risk.upper) + " (" + pct(p.risk.confidence) + ")"],
  ];
  const keys = catalog.summary.filter((k) => pins.some((p) => p.metrics[k]));
  for (const k of keys)
    rows.push([
      metricName(k) + tr(" · Mean", " · 均值"),
      (p) => (k === "availability" ? pct(p.metrics[k]?.mean) : fmt(p.metrics[k]?.mean)),
    ]);
  editor.append(
    table(
      ["", ...pins.map((p) => p.name)],
      [
        ...rows.map(([k, f]) => [k, ...pins.map(f)]),
        [
          "",
          ...pins.map((p, i) =>
            button(
              tr("Remove", "移除"),
              () => {
                pins.splice(i, 1);
                render();
              },
              "plain danger",
            ),
          ),
        ],
      ],
    ),
  );
  if (!keys.length) return;
  const charts = box("panel");
  function show(k) {
    charts.replaceChildren();
    const a = pins.filter((p) => p.metrics[k]);
    const low = Math.min(...a.map((p) => p.metrics[k].p05)),
      high = Math.max(...a.map((p) => p.metrics[k].p95));
    const x = (v) => (high === low ? 50 : ((v - low) / (high - low)) * 100);
    charts.append(
      el(
        "p",
        tr(
          "5th to 95th percentile with median. Common scale across policies.",
          "各策略共用刻度，区间为第 5 至 95 百分位，圆点为中位数。",
        ),
        "muted",
      ),
    );
    for (const p of a) {
      const s = p.metrics[k],
        rail = box("rail"),
        line = box("interval"),
        dot = box("dot");
      line.style.left = x(s.p05) + "%";
      line.style.width = x(s.p95) - x(s.p05) + "%";
      dot.style.left = x(s.median) + "%";
      rail.append(line, dot);
      charts.append(
        box("row", el("b", p.name), el("span", [s.p05, s.median, s.p95].map(fmt).join(" / "))),
        rail,
      );
    }
  }
  const key = keys.includes("total_cost") ? "total_cost" : keys[0];
  editor.append(
    box(
      "row list-head",
      el("h2", tr("Policy comparison", "策略比较")),
      select(
        keys.map((k) => [k, metricName(k)]),
        key,
        show,
        tr("Metric", "指标"),
      ),
    ),
    charts,
  );
  show(key);
}
