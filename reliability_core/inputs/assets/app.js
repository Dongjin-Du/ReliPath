"use strict";
const $ = id => document.getElementById(id);
function el(tag, text, cls) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}
const sections = {
  system: [
    ["项目与时间", "name n time_unit start end period"],
    ["系统失效", "topology k source sink max_failures"],
    ["部件寿命依赖", "mode kind rho length kernel"],
    ["样本量与日志", "runs target confidence seed level snapshots"]
  ],
  defaults: [
    ["寿命与初始状态", "family p1 p2 sample age speed failed"],
    ["检测策略", "every at on_failure_of continuous threshold noise inspection_duration"],
    ["维护动作", "preventive corrective extension repair_duration replacement_duration online"],
    ["每件次费用", "failure_cost maintenance_cost inspection_cost"]
  ]
};
const families = {
  fixed: ["固定寿命"], weibull:["形状 k","尺度 λ"], lognormal:["对数均值 μ","对数标准差 σ"],
  exponential:["失效率 λ"], gamma:["形状 a","尺度 θ"], fatigue:["形状 α","尺度 β"], normal:["均值 μ","标准差 σ"]
};
const titles = {system:"系统设置",defaults:"部件默认",report:"检查与试跑",batch:"批量模拟"};
const hints = {
  system:"从时间和系统结构开始。坐标、寿命数据和维护阶段可在左侧各表填写。",
  defaults:"以下值适用于全部部件。组别或单件差异请填入局部设置。"
};
let schema, example, data, result, active = "system", dirty = false, page = 0, busy = false;
const perPage = 50;
const editor = $("editor");
editor.onsubmit = e => e.preventDefault();
function notify(message="") {
  $("notice").hidden = !message;
  $("notice").textContent = message;
}
function changed() {
  dirty = true;
  result = null;
  $("state").textContent = "已编辑 · 需要检查";
  $("project").textContent = data.system.name || "未命名项目";
  notify();
}
function switchTo(key) {
  active = key;
  page = 0;
  render();
  window.scrollTo(0,0);
  document.querySelector(".selected").scrollIntoView({block:"nearest",inline:"center"});
}
function nav() {
  $("tabs").replaceChildren();
  const keys = ["system","defaults",...Object.keys(schema.tables),"report","batch"];
  keys.forEach((key,i)=>{
    const button = el("button",undefined,key===active?"selected":"");
    button.append(el("span",String(i+1).padStart(2,"0")),titles[key]);
    if (schema.tables[key]) button.append(el("b",data[key].length));
    button.onclick=()=>switchTo(key);
    if (active===key) button.setAttribute("aria-current","page");
    $("tabs").append(button);
  });
}
function control(row,key,[title,kind]) {
  const list = Array.isArray(kind);
  const x = el(list?"select":"input");
  x.name=key;
  x.setAttribute("aria-label",title);
  if (list) {
    const choices=["",...kind];
    if (row[key]!=null && !choices.includes(String(row[key]))) choices.push(String(row[key]));
    choices.forEach(value=>x.add(new Option(value||"—",value)));
  } else if (kind!=="text") {
    x.type="number"; x.step=kind==="int"?"1":"any";
  }
  x.value=row[key]??"";
  x.oninput=()=>{
    if (x.value==="") delete row[key];
    else row[key]=x.value;
    if (key==="mode" && x.value!=="matrix") delete data.matrix;
    changed();
  };
  if (["topology","mode","family"].includes(key)) x.onchange=()=>render();
  return x;
}
function visible(key,row) {
  const {mode,topology,family}=row;
  if (key==="k") return topology==="k_of_n";
  if (["source","sink"].includes(key)) return topology==="network";
  if (key==="kind") return ![undefined,"independent","custom"].includes(mode);
  if (key==="rho") return mode==="constant";
  if (["length","kernel"].includes(key)) return mode==="spatial";
  if (key==="sample") return ["fit","empirical","kde"].includes(family);
  if (key==="p1"||key==="p2") return Boolean(families[family]?.[key==="p1"?0:1]);
  return true;
}
function fields() {
  const row=data[active];
  for (const [title,names] of sections[active]) {
    const block=el("fieldset"), grid=el("div",undefined,"fields");
    block.append(el("legend",title),grid);
    names.split(" ").filter(k=>visible(k,row)).forEach(key=>{
      const [label,kind,hint]=schema[active][key];
      const name=key==="p1"||key==="p2"?families[row.family][key==="p1"?0:1]:label;
      const field=el("label",name);
      field.append(control(row,key,[name,kind]),el("small",hint));
      grid.append(field);
    });
    editor.append(block);
    if (title==="部件寿命依赖" && row.mode==="custom")
      block.append(el("p","自定义抽样函数需从 Python 调用 prepare，网页不会执行外部代码。","warning"));
    if (title==="部件寿命依赖" && row.mode==="matrix") {
      const matrix=el("textarea");
      matrix.rows=5; matrix.placeholder="[[1,0.3],[0.3,1]]";
      matrix.setAttribute("aria-label","相关矩阵 JSON");
      matrix.value=typeof data.matrix==="string"?data.matrix:JSON.stringify(data.matrix||[]);
      matrix.oninput=()=>{
        try {data.matrix=JSON.parse(matrix.value);}
        catch {data.matrix=matrix.value;}
        changed();
      };
      block.append(el("small","按部件顺序填写 N × N 的 JSON 数组"),matrix);
    }
  }
}
function table(head,rows,highlight=false) {
  const div=el("div",undefined,"scroll"), t=el("table");
  const tr=t.createTHead().insertRow();
  head.forEach(x=>tr.append(el("th",x)));
  const body=t.createTBody();
  rows.forEach((values,i)=>{
    const line=body.insertRow();
    if (highlight && !i) line.className="toprank";
    values.forEach(x=>line.insertCell().append(x??"—"));
  });
  div.append(t);editor.append(div);
}
function button(label,fn) {
  const b=el("button",label);b.type="button";b.onclick=fn;return b;
}
function grid() {
  const fields=schema.tables[active][2], rows=data[active];
  page=Math.min(page,Math.max(0,Math.ceil(rows.length/perPage)-1));
  const start=page*perPage;
  table(["#",...Object.values(fields).map(x=>x[0]),""],rows.slice(start,start+perPage).map((row,j)=>{
    const i=start+j;
    return [i+1,...Object.entries(fields).map(([k,v])=>control(row,k,v)),
      button("移除",()=>{rows.splice(i,1);changed();render();})];
  }));
  const tools=el("div",undefined,"actions");
  tools.append(button("＋ 添加一行",()=>{
    rows.push({}); page=Math.floor((rows.length-1)/perPage);
    changed();render();editor.querySelector("tbody tr:last-child :is(input,select)")?.focus();
  }));
  if (start>0) tools.append(button("上一页",()=>{page--;render();}));
  if (start+perPage<rows.length) tools.append(button("下一页",()=>{page++;render();}));
  if (rows.length) tools.append(button("清空本表",()=>{
    if (confirm("清空当前表的 "+rows.length+" 条记录？")) {rows.length=0;changed();render();}
  }));
  editor.append(tools);
}
function stats(map) {
  const area=el("div",undefined,"stats");
  Object.entries(map).forEach(([label,value])=>{
    const tile=el("div");tile.append(el("small",label),el("strong",value));area.append(tile);
  });
  editor.append(area);
}
function details(title,text) {
  const d=el("details");d.append(el("summary",title),el("pre",text));editor.append(d);
}
const fmt=x=>typeof x==="number"?Number(x.toPrecision(6)).toString():"—";
function report() {
  if (!result) {
    editor.append(el("p","选择下方的「检查输入」查看基座将收到的参数，或试跑一次查看事件。","muted"));
    return;
  }
  const {report:r,summary:s,timeline}=result;
  if (s) {
    editor.append(el("h3","单次路径 · "+s.start_time+" – "+s.end_time+" "+s.time_unit));
    stats({"部件失效":s.failures,"系统故障":s.system_failures,"换新":s.replacements,"延寿":s.extensions,
           "检测件次":s.inspections,"总费用":fmt(s.total_cost)});
    editor.append(el("p","仅一条路径，不能据此判断是否达到目标概率。","muted"));
    details("前 15 条事件记录",timeline);
    details("本次完整汇总",JSON.stringify(s,null,2));
  }
  editor.append(el("h3","输入核对"));
  stats({"部件数":r.order.length,"计划路径 M":r.plan.runs.toLocaleString(),"随机种子":r.plan.seed,"日志":r.plan.level});
  if (r.plan.target!=null) editor.append(el("p","要求 "+(100*r.plan.confidence)+"% 单侧置信上限严格低于 "+r.plan.target+"。仅在预先确定策略、独立完整试验且零事故时适用。","muted"));
  r.warnings.forEach(w=>editor.append(el("p",w,"warning")));
  for (const [id,fit] of Object.entries(r.fits)) {
    editor.append(el("h3","寿命分布比较 · "+id),
      el("p",fit.failures+" 条失效，"+fit.censored+" 条右删失。按 Jensen–Shannon 散度从小到大排序，首行用于模拟。","muted"));
    table(["候选模型","JS 散度 (bit)","参数 1","参数 2"],fit.ranking.map(x=>[x.family,fmt(x.js),fmt(x.parameters.p1),fmt(x.parameters.p2)]),true);
    details("分箱、概率质量与未完成的拟合",JSON.stringify(fit,null,2));
  }
  if (r.matrix_preview) {
    const ids=r.order.slice(0,10);
    editor.append(el("h3","相关矩阵 · "+r.kind+" · 前 "+ids.length+" 个位置"));
    table(["位置",...ids],r.matrix_preview.map((x,i)=>[ids[i],...x.map(fmt)]));
  }
  editor.append(el("h3","各位置起始配置 · 应用阶段策略前"));
  table(["位置","模型","初龄","检测间隔","阈值","故障费","维护费","检测费"],r.order.map(id=>{
    const v=r.resolved[id];
    return [id,v.family,v.age??0,v.every??0,v.threshold??1,v.failure_cost??0,v.maintenance_cost??0,v.inspection_cost??0];
  }));
  details("展开的设置与版本",JSON.stringify(r,null,2));
}
function render() {
  nav();editor.replaceChildren();
  $("batch").hidden=active==="batch";
  const title=el("div",undefined,"title");
  title.append(el("h2",titles[active]));
  if (schema.tables[active]) title.append(el("small",data[active].length+" 条记录"));
  editor.append(title);
  if (active==="batch") return renderBatch();
  if (active==="report") return report();
  editor.append(el("p",hints[active]||schema.tables[active][1],"hint"));
  if (sections[active]) fields(); else grid();
}
function start(project,source) {
  if (!project || typeof project!=="object" || Array.isArray(project)) throw Error("请选择项目配置文件");
  const known=["system","defaults",...Object.keys(schema.tables),"matrix"];
  if (Object.keys(project).some(k=>!known.includes(k))) throw Error("项目含未知字段，请核对输入 API 手册。");
  ["system","defaults"].forEach(k=>{project[k]??={};});
  Object.keys(schema.tables).forEach(k=>{
    project[k]??=[];
    if (!Array.isArray(project[k])) throw Error(k+" 必须是表格");
  });
  const rows=[project.system,project.defaults,...Object.keys(schema.tables).flatMap(k=>project[k])];
  if (rows.some(row=>!row||typeof row!=="object"||Array.isArray(row))) throw Error("项目字段格式错误");
  data=project;
  if (selection) {
    delete selection.component_ids;
    delete selection.period_ids;
  }
  $("source").textContent=source;
  changed();dirty=false;$("state").textContent="待检查";
  switchTo("system");
}
async function post(url,body,mime="application/json") {
  const res=await fetch(url,{method:"POST",headers:{"Content-Type":mime},body});
  const reply=await res.json();
  if (!res.ok) throw Error(reply.error||"输入无法处理");
  return reply;
}
function cleaned() {
  return structuredClone(data);
}
async function check(route) {
  if (!editor.reportValidity() || busy) return;
  busy=true;notify();
  $("state").textContent="正在处理…";
  document.querySelector("main").inert=true;
  try {
    result=await post(route,JSON.stringify(cleaned()));
    data.system.seed=result.report.plan.seed;
    $("state").textContent=route==="/run"?"试跑完成 · 1 条路径":"输入已通过检查";
    switchTo("report");
  } catch(e) {
    result=null;notify(e.message);$("state").textContent="请修正输入";
    if (active==="report") render();
    $("notice").scrollIntoView({block:"center"});
  } finally {busy=false;document.querySelector("main").inert=false;}
}
async function init() {
  const config=await (await fetch("/schema")).json();
  ({schema,example,outputs:catalog}=config);
  if (config.exit_token) {
    $("exit").hidden=false;
    $("exit").onclick=async()=>{
      if(!confirm("确定退出可靠性工作台？正在运行的计算会停止，未保存的输入和批次数据将丢失。")) return;
      try {
        const res=await fetch("/exit",{method:"POST",headers:{"X-Workbench-Token":config.exit_token}});
        if(!res.ok) throw Error("无法退出");
        clearTimeout(timer);
        window.onbeforeunload=null;
        const panel=el("main",undefined,"ended");
        panel.append(el("h1","已请求退出工作台"),el("p","现在可以关闭这个标签页。下次使用时，请双击 PipelineScheduler.exe。"));
        document.body.replaceChildren(panel);
      } catch {alert("请通过 Pipeline Scheduler 启动窗口退出程序。");}
    };
  }
  selection={summary:[...catalog.defaults],components:[],periods:[]};
  for (const [key,x] of Object.entries(schema.tables)) titles[key]=x[0];
  start(structuredClone(example),"合成示例");
  $("prepare").onclick=()=>check("/prepare");
  $("run").onclick=()=>check("/run");
  $("batch").onclick=()=>switchTo("batch");
  restoreBatch();
  const proceed=()=>!dirty||confirm("当前修改尚未保存，继续将覆盖输入。");
  $("fresh").onclick=()=>{if(proceed()) start({system:{n:1,end:50,time_unit:"年",topology:"series",mode:"independent"},
    defaults:{family:"fixed",p1:10}},"新建项目");};
  $("reset").onclick=()=>{if(proceed()) start(structuredClone(example),"合成示例");};
  $("load").onclick=()=>{if(proceed()) $("file").click();};
  $("file").onchange=async()=>{
    const file=$("file").files[0];if (!file) return;
    $("file").value="";
    try {
      if (file.size>8388608) throw Error("文件超过 8 MiB");
      const project=/\.xlsx$/i.test(file.name)?await post("/import",file,"application/octet-stream"):JSON.parse(await file.text());
      start(project,file.name);
    } catch(e) {notify(e.message);}
  };
  $("save").onclick=()=>{
    if (!editor.reportValidity()) return;
    const url=URL.createObjectURL(new Blob([JSON.stringify(cleaned(),null,2)],{type:"application/json"}));
    const a=el("a");a.href=url;a.download="reliability-project.json";a.click();
    setTimeout(()=>URL.revokeObjectURL(url),10000);dirty=false;
  };
  window.onbeforeunload=e=>{if(dirty){e.preventDefault();e.returnValue=true;}};
}
init().catch(e=>notify(e.message));
