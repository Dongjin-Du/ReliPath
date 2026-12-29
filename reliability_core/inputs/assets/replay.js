"use strict";
let replayData = null,
  eventIndex = 0,
  playTimer;
const eventsEN = [
  "",
  "Start",
  "Component failure",
  "System failure",
  "Recovery",
  "Performance change",
  "Common cause",
  "Cascade",
  "Inspection",
  "Preventive replacement",
  "Corrective replacement",
  "Life extension",
  "Work completed",
  "Policy change",
  "Stage change",
  "Upgrade installed",
  "Early stop",
  "End",
];
const eventsZH = [
  "",
  "起点",
  "部件失效",
  "系统故障",
  "系统恢复",
  "性能变化",
  "共同原因",
  "连锁失效",
  "检测",
  "预防换新",
  "故障换新",
  "延寿",
  "完工",
  "策略变化",
  "阶段切换",
  "升级",
  "提前停止",
  "终点",
];
function eventName(e) {
  return tr(eventsEN, eventsZH)[+e.code.slice(1)];
}
function involved(e) {
  return [...new Set([...e.members.map((m) => m.name), ...e.observations.map((o) => o.component)])];
}
function runTrace(runId) {
  return task(async () => {
    const response =
      runId != null
        ? await post("/batch/replay", { id: job.id, run_id: runId })
        : await post("/trace", data);
    if (runId == null) data.system.seed = response.summary.seed;
    replayData = response;
    eventIndex = Math.max(
      0,
      response.events.findIndex((e) => e.code === "E02"),
    );
    if (!eventIndex && response.events.length > 2) eventIndex = 1;
    zoom = 1;
    pan = { x: 0, y: 0 };
    switchTo("replay");
  });
}
function stopPlayback() {
  clearInterval(playTimer);
  playTimer = null;
}
function replayFrame() {
  const { events, project } = replayData,
    ev = events[eventIndex],
    state = new Map();
  const policies = new Map(project.components.map(({ id }) => [id, resolved(project, id)]));
  let total = 0,
    failed = false;
  for (let i = 0; i <= eventIndex; i++) {
    const e = events[i];
    total += e.cost;
    if (e.code === "E03") failed = true;
    if (e.code === "E04") failed = false;
    for (const m of e.members) {
      if (e.code === "E02") state.set(m.name, "failed");
      if (e.code === "E12") state.delete(m.name);
      if (["E09", "E10", "E11"].includes(e.code)) {
        const duration = policies.get(m.name)[
          e.code === "E11" ? "repair_duration" : "replacement_duration"
        ];
        if (+duration > 0) state.set(m.name, "repairing");
        else state.delete(m.name);
      }
    }
  }
  return { state, focus: new Set(involved(ev)), total, failed, ...ev };
}
function replayPage() {
  if (!replayData) {
    editor.append(
      box(
        "panel empty",
        icon("play"),
        el("h2", tr("Inspect a single path", "查看单条路径")),
        el(
          "p",
          tr(
            "Run the current model or select a path from a simulation histogram.",
            "试跑当前模型，或在批量模拟的直方图中选取一条路径。",
          ),
        ),
      ),
    );
    return;
  }
  const { summary: s, events, project, run_id } = replayData;
  const name = tr("Path ", "路径 ") + (run_id ?? 1) + " · " + tr("Seed ", "种子 ") + s.seed;
  const slot = box("replay-viewport"),
    info = box("panel inspector"),
    list = box("history"),
    counter = el("b");
  const track = el("input");
  track.type = "range";
  track.min = 0;
  track.max = events.length - 1;
  track.step = 1;
  track.id = "scrubber";
  track.setAttribute("aria-label", tr("Event number", "事件序号"));
  const playback = tool(
    tr("Play or pause", "播放或暂停"),
    () => {
      if (playTimer) {
        stopPlayback();
        refresh();
        return;
      }
      if (eventIndex === events.length - 1) eventIndex = 0;
      playTimer = setInterval(() => {
        if (eventIndex >= events.length - 2) stopPlayback();
        eventIndex = Math.min(eventIndex + 1, events.length - 1);
        refresh();
      }, 800);
      refresh();
    },
    "play",
    "primary circle",
  );
  function seek(i) {
    stopPlayback();
    eventIndex = Math.max(0, Math.min(i, events.length - 1));
    refresh();
  }
  track.oninput = () => seek(+track.value);
  const controls = box(
    "playbar",
    tool(tr("Previous event", "上一事件"), () => seek(eventIndex - 1), "back"),
    playback,
    tool(tr("Next event", "下一事件"), () => seek(eventIndex + 1), "next"),
    track,
    counter,
  );
  const current = el("span", name, "muted");
  editor.append(
    box("workspace replay", box("player", slot, controls), info),
    box("row list-head", el("h2", tr("Event history", "事件历史")), current),
    list,
    details(tr("Full path summary", "本次完整汇总"), el("pre", JSON.stringify(s, null, 2))),
  );
  function refresh() {
    const frame = replayFrame(),
      u = unit(s.time_unit),
      bad = ["E02", "E03", "E06", "E07"].includes(frame.code);
    playback.replaceChildren(icon(playTimer ? "pause" : "play"));
    track.value = eventIndex;
    counter.textContent = eventIndex + 1 + " / " + events.length;
    slot.replaceChildren(diagram(project, frame));
    const eventLabel = el("b", fmt(frame.time) + " " + u, bad ? "chip alert" : "chip");
    const kv = (key, value) => box("row kv", el("span", key), el("b", value));
    info.replaceChildren(
      box("row", el("small", tr("Selected event", "当前事件"), "over"), eventLabel),
      el("h2", eventName(frame)),
      el("p", [...frame.focus].join(", ") || frame.stage, "muted"),
      kv(tr("Event cost", "本次费用"), fmt(frame.cost)),
      kv(tr("Cost so far", "累计费用"), fmt(frame.total)),
      kv(tr("System failure active", "系统故障中"), frame.failed ? tr("Yes", "是") : tr("No", "否")),
      el("hr"),
      el(
        "small",
        tr("Full run", "整条路径") + " · " + fmt(s.start_time) + " – " + fmt(s.end_time) + " " + u,
        "over",
      ),
      kv(tr("System failures", "系统故障"), fmt(s.system_failures)),
      kv(tr("Availability", "可用率"), pct(s.availability)),
      el("strong", fmt(s.total_cost), "big"),
      el("small", tr("Total cost", "总费用")),
    );
    if (frame.parents.length)
      info.append(
        box(
          "actions",
          el("small", tr("Causes", "来源")),
          ...frame.parents.map((id) => button("#" + id, () => seek(id - 1), "plain")),
        ),
      );
    if (frame.observations.length)
      info.append(
        table(
          ["ID", tr("Reading", "读数"), tr("Action", "动作")],
          frame.observations.map((o) => [o.component, pct(o.measured), label(o.action)]),
        ),
      );
    const first = Math.floor(eventIndex / 12) * 12,
      chunk = events.slice(first, first + 12);
    list.replaceChildren(
      table(
        [
          "#",
          tr("Time", "时间"),
          tr("Component", "部件"),
          tr("Event", "事件"),
          tr("Stage", "阶段"),
          tr("Cost", "费用"),
        ],
        chunk.map((e) => [
          e.id,
          fmt(e.time) + " " + u,
          involved(e).join(", ") || "—",
          eventName(e),
          e.stage,
          fmt(e.cost),
        ]),
        (i) => seek(first + i),
        eventIndex - first,
      ),
    );
    const actions = box("actions");
    if (first > 0) actions.append(button(tr("Previous", "上一页"), () => seek(first - 1)));
    if (first + 12 < events.length) actions.append(button(tr("Next", "下一页"), () => seek(first + 12)));
    list.append(actions);
  }
  refresh();
}
