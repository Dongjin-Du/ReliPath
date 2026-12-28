"use strict";
// Batch results belong to the submitted project, even while the form is edited.
let catalog, selection, job={state:"empty"}, workers="auto", timer, pendingBatch=false;
const metricsZH={
  failures:"部件失效",system_failures:"系统故障",inspections:"检测件次",visits:"检测批次",
  replacements:"换新",preventive:"预防换新",corrective:"故障后换新",extensions:"延寿",
  failure_cost:"故障损失",maintenance_cost:"维护费用",inspection_cost:"检测费用",total_cost:"总费用",
  downtime:"停机时长",uptime:"运行时长",availability:"可用率",first_failure_time:"首次系统故障时刻",
  stage:"结束阶段",time_unit:"时间单位",termination_reason:"结束原因",censored:"未观察到系统故障",
  start_time:"开始时刻",end_time:"结束时刻",performance:"末态性能",operating:"终点运行",
  instance:"安装代次",installed:"安装时刻",state:"末态",age:"有效年龄",limit:"寿命上限",
  remaining:"剩余寿命",last_inspection:"末次检测时刻",last_measurement:"末次检测读数"
};
function metricName(key) {
  const split=key.lastIndexOf(".");
  if (split<0) return metricsZH[key]||key;
  const prefix=key.slice(0,split).replace(/^component\[/,"位置 ").replace(/^period\[/,"时段 ").slice(0,-1);
  return prefix+" · "+metricsZH[key.slice(split+1)];
}
const pct=x=>x==null?"—":fmt(100*x)+"%";
function outputOptions(group,title) {
  const d=el("details",undefined,"pick-group"), header=el("summary");
  const count=()=>{header.textContent=title+" · "+selection[group].length+" 项";};
  d.open=group==="summary";
  const list=el("div",undefined,"pick-list");
  for (const key of catalog[group]) {
    const label=el("label");
    const x=el("input");
    x.type="checkbox";x.value=key;x.name=group;
    x.checked=selection[group].includes(key);
    x.onchange=()=>{
      selection[group]=[...list.querySelectorAll("input:checked")].map(v=>v.value);
      count();
    };
    label.title=key;label.append(x,metricsZH[key]||key);list.append(label);
  }
  count();d.append(header,list);
  if (group!=="summary") {
    const comp=group==="components", field=comp?"component_ids":"period_ids";
    const input=el("input");
    input.placeholder=comp?"位置编号，如 P1,P3，留空取全部":"时段序号，如 1,5,10，留空取全部";
    input.setAttribute("aria-label",comp?"位置编号筛选":"时段序号筛选");
    input.value=(selection[field]||[]).join(",");
    input.oninput=()=>{
      const tokens=input.value.split(/[,，]/).map(x=>x.trim()).filter(Boolean);
      if (!tokens.length) delete selection[field];
      else selection[field]=comp?tokens:tokens.map(Number);
    };
    d.append(input);
  }
  editor.append(d);
}
function batchForm() {
  editor.append(el("p","每条路径保存一行原始数据。路径编号、随机种子、结束时刻、结束原因和删失标志始终保留。","hint"));
  const grid=el("div",undefined,"fields batch-settings");
  const n=el("label","路径数 M"), seed=el("label","主种子"), w=el("label","本机并行进程");
  const m=control(data.system,"runs",schema.system.runs);
  m.min=1;m.placeholder="1";m.max=catalog.max_runs;
  if (data.system.target!=null) {
    m.disabled=true;m.value=result?.report?.plan?.runs??"";
    m.placeholder="按目标概率计算";
    n.append(m,el("small","系统设置中的目标概率会覆盖 M。"));
  } else n.append(m);
  const s=control(data.system,"seed",schema.system.seed);s.placeholder="留空自动生成";s.min=0;
  seed.append(s);
  const count=el("select");count.name="workers";
  count.add(new Option("自动选择","auto"));
  for (let i=1;i<=catalog.max_workers;i++) count.add(new Option(String(i),String(i)));
  count.value=workers;
  count.onchange=()=>{workers=count.value==="auto"?"auto":Number(count.value);};
  w.append(count);grid.append(n,seed,w);editor.append(grid);
  editor.append(el("h3","选择要记录的输出"));
  outputOptions("summary","系统汇总");
  outputOptions("components","分部件");
  outputOptions("periods","分时段");
  const go=button("开始模拟 ▷",startBatch);go.className="primary";go.id="launch";
  const tools=el("div",undefined,"actions start-row");
  tools.append(go,el("small","统计完成后可导出 CSV。运行期间可以切换章节。"));
  editor.append(tools);
}
async function startBatch() {
  if (pendingBatch||!editor.reportValidity()) return;
  if (!["summary","periods","components"].some(k=>selection[k].length)) {
    notify("请至少选择一项输出");return;
  }
  pendingBatch=true;notify();clearTimeout(timer);
  if (!selection.components.length) delete selection.component_ids;
  if (!selection.periods.length) delete selection.period_ids;
  $("launch").disabled=true;$("state").textContent="正在准备批次…";
  const project=cleaned();
  try {
    job=await post("/batch",JSON.stringify({project,workers,outputs:selection}));
    if (JSON.stringify(project)===JSON.stringify(data)) data.system.seed=job.seed;
    if(active==="batch") render();
    await restoreBatch();
  } catch(e) {
    notify(e.message);$("state").textContent="未能启动批次";
    $("notice").scrollIntoView({block:"center"});
    if($("launch")) $("launch").disabled=false;
  } finally {pendingBatch=false;}
}
async function restoreBatch() {
  clearTimeout(timer);
  const previous=job.state;
  try {
    const res=await fetch("/batch",{cache:"no-store"});
    if (!res.ok) throw Error("无法查询批次");
    job=await res.json();
    if (job.state==="running") {
      $("state").textContent="批量模拟 · "+job.completed+" / "+job.total;
      timer=setTimeout(restoreBatch,450);
    } else if (job.state==="done") $("state").textContent="模拟完成 · "+job.total+" 条路径";
    else if (job.state!=="empty") $("state").textContent=job.state==="cancelled"?"批次已取消":"批次失败";
    if (active==="batch" && (previous!==job.state||job.state==="running")) render();
  } catch(e) {notify(e.message+"，请检查本机服务后刷新页面。");}
}
async function manageBatch(action) {
  if(action==="clear"&&job.state==="done"&&!confirm("清除内存中的整批数据？需要留档请先下载 CSV。")) return;
  clearTimeout(timer);
  try {
    job=await post("/batch/"+action,JSON.stringify({id:job.id}));
    if (job.state==="empty") $("state").textContent="批次已清除";
    if (active==="batch") render();
    if (job.state==="running") timer=setTimeout(restoreBatch,250);
  } catch(e) {notify(e.message);await restoreBatch();}
}
function drawDistribution(box,key,stat) {
  box.replaceChildren();
  if (!stat.n) {
    box.append(el("p","没有观测值，分布留空。","muted"));
    return;
  }
  const rows=[];
  if (stat.histogram) {
    const {counts,edges}=stat.histogram;
    counts.forEach((count,i)=>rows.push(["["+fmt(edges[i])+", "+fmt(edges[i+1])+(i===counts.length-1?"]":")"),count]));
  } else stat.frequencies.forEach(f=>rows.push([String(f.value),f.count]));
  const max=Math.max(...rows.map(x=>x[1]));
  const list=el("div",undefined,"histogram");
  for (const [name,count] of rows) {
    const line=el("div",undefined,"bar-row");
    const track=el("div",undefined,"track"), value=el("div",undefined,"fill");
    value.style.width=(100*count/max)+"%";
    track.append(value);
    line.append(el("span",name),track,el("span",count.toLocaleString()+" · "+pct(count/stat.n)));
    list.append(line);
  }
  box.append(el("small","有效 "+stat.n+" 条，缺失 "+stat.missing+" 条。条长按频数缩放，比例按有效样本计算。"),list);
  if (key==="first_failure_time") box.append(el("p","此分布只包含观测到首次系统故障的路径，不能直接当作全体平均寿命。","warning"));
}
function batchResults() {
  const {metrics,risk:r}=job.statistics;
  const links=el("div",undefined,"actions batch-links");
  const csv=el("a","下载原始 CSV ↓","download");
  csv.href="/batch/"+job.id+"/raw.csv";csv.download="";
  links.append(csv,button("清除批次",()=>manageBatch("clear")));
  editor.append(links);
  stats({"完成路径":job.total.toLocaleString(),"执行时间":job.elapsed.toFixed(2)+" 秒","进程":job.workers,
         "发生系统故障":r.hits.toLocaleString(),"任务期故障概率":pct(r.probability),
         [pct(r.confidence)+" 单侧上限"]:pct(r.upper)});
  if(r.unknown) editor.append(el("p","有 "+r.unknown+" 条路径提前结束且未发生系统故障，任务期结果未知，概率与上限留空。","warning"));
  else {
    editor.append(el("p","按任务期内至少发生一次系统故障的路径计数。单侧上限采用精确二项法，假定策略和样本量预先确定。","muted"));
    if(r.target!=null) editor.append(el("p","目标 "+pct(r.target)+"，本批次置信上限"+(r.below_target?"低于目标。":"未低于目标。"),"warning"));
  }
  if (r.early) editor.append(el("p",r.early+" 条路径提前结束。费用与件次只累计到停止时刻，未到达的时段留空，最后一个时段可能不完整。","warning"));
  const names=Object.keys(metrics);
  const select=el("select");
  select.setAttribute("aria-label","分布指标");
  names.forEach(k=>select.add(new Option(metricName(k),k)));
  const graph=el("div",undefined,"distribution");
  const update=()=>drawDistribution(graph,select.value,metrics[select.value]);
  select.value=names.includes("total_cost")?"total_cost":names[0];select.onchange=update;update();
  const title=el("div",undefined,"title chart-head");
  title.append(el("h3","经验分布"),select);
  editor.append(title,graph,el("h3","同名指标统计"));
  table(["指标","有效","缺失","均值","样本标准差","均值标准误","最小","P05","中位数","P95","最大"],
    names.map(k=>{
      const s=metrics[k], btn=button(metricName(k),()=>{select.value=k;update();title.scrollIntoView({block:"start"});});
      btn.className="metric-link";btn.title=k;
      return [btn,s.n,s.missing,...["mean","std","se","min","p05","median","p95","max"].map(f=>fmt(s[f]))];
    }));
  editor.append(el("p","点击指标查看频数。P05 与 P95 是样本分位数。分类项只列频数与占比。首次故障时刻仅统计已发生系统故障的路径。","muted"));
  editor.append(el("h3","原始记录预览"),el("p","展示前 5 行、最多 14 列。完整 CSV 共 "+job.total+" 行、"+job.columns+" 列。","muted"));
  const fields=Object.keys(job.preview[0]);
  table(fields,job.preview.map(row=>fields.map(k=>row[k]==null?"—":String(row[k]))));
}
function renderBatch() {
  if (job.state==="empty") return batchForm();
  editor.append(el("p",(job.name||"未命名项目")+"　·　"+job.start+" – "+job.end+" "+job.unit+
    "　·　种子 "+job.seed+"　·　结果对应提交时的输入","hint"));
  if (job.state==="running") {
    const progress=el("progress");
    progress.max=job.total;progress.value=job.completed;
    editor.append(el("h3","正在模拟　"+job.completed.toLocaleString()+" / "+job.total.toLocaleString()),
      progress,el("p","已用 "+(job.elapsed||0).toFixed(1)+" 秒。完成后自动显示统计。","muted"),
      button("取消计算",()=>manageBatch("cancel")));
  } else if (job.state==="done") batchResults();
  else editor.append(el("p",job.error||"批次已取消。部分路径没有进入统计。","warning"),
                      button("返回设置",()=>manageBatch("clear")));
}
