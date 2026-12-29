"use strict";
let zh = navigator.language.toLowerCase().startsWith("zh");
try {
  const pref =
    localStorage.getItem("relipath.lang") || document.cookie.match(/(?:^|; )relipath_lang=(en|zh)/)?.[1];
  if (pref) zh = pref === "zh";
} catch {
  /* Local storage may be disabled. */
}
const tr = (en, cn) => (zh ? cn : en);
function toggleLanguage() {
  zh = !zh;
  try {
    localStorage.setItem("relipath.lang", zh ? "zh" : "en");
    document.cookie =
      "relipath_lang=" + (zh ? "zh" : "en") + "; Max-Age=31536000; Path=/; SameSite=Strict";
  } catch {
    /* The switch still works for this page. */
  }
  render();
}
const english = {
  name: "Project name",
  n: "Components",
  start: "Start time",
  end: "End time",
  time_unit: "Time unit",
  period: "Reporting period",
  topology: "Topology",
  k: "Minimum working",
  source: "Source",
  sink: "Sink",
  max_failures: "Allowed system failures",
  mode: "Lifetime dependence",
  kind: "Correlation type",
  rho: "Correlation",
  length: "Correlation length",
  kernel: "Spatial kernel",
  seed: "Seed",
  level: "Log level",
  runs: "Paths (M)",
  target: "Target probability",
  confidence: "Confidence level",
  snapshots: "Snapshot times",
  family: "Lifetime distribution",
  p1: "Parameter 1",
  p2: "Parameter 2",
  sample: "Sample group",
  age: "Initial age",
  speed: "Aging rate",
  failed: "Initially failed",
  every: "Inspection interval",
  at: "Calendar times",
  on_failure_of: "Inspect after failure of",
  continuous: "Continuous monitoring",
  threshold: "Action threshold",
  noise: "Measurement error SD",
  inspection_duration: "Inspection time",
  preventive: "Preventive action",
  corrective: "Corrective action",
  extension: "Life extension",
  repair_duration: "Repair time",
  replacement_duration: "Replacement time",
  online: "Online maintenance",
  failure_cost: "Failure cost",
  maintenance_cost: "Maintenance cost",
  inspection_cost: "Inspection cost",
  id: "ID",
  group: "Group",
  x: "X",
  y: "Y",
  z: "Z",
  scope: "Scope",
  field: "Field",
  value: "Value",
  time: "Observed lifetime",
  left: "First ID",
  right: "Second ID",
  targetNode: "Target",
  until: "Trigger",
};
const helpText = {
  n: "Generated IDs if the component table is empty",
  end: "Absolute time after start",
  time_unit: "No automatic conversion",
  period: "Positive interval",
  k: "Only for k-out-of-n",
  max_failures: "Blank for unlimited. Zero stops at first failure.",
  mode: "Separate from the system topology",
  rho: "From −1 to 1",
  length: "Same units as physical coordinates",
  seed: "Leave blank for a random seed",
  level: "Replay always includes observations",
  target: "Optional. Overrides M using the zero-event bound",
  confidence: "Default 0.95 when target is set",
  snapshots: "Comma-separated times",
  age: "Survived to this age at the start",
  speed: "1 for normal aging, 0 to pause",
  every: "Zero disables periodic inspection",
  at: "Comma-separated absolute times",
  on_failure_of: "Comma-separated component IDs",
  continuous: "Switch off periodic inspections first",
  threshold: "Life consumed, e.g. 0.8 for 80%",
  noise: "Additive normal error, zero for exact measurements",
  extension: "Time or fraction of original life",
  online: "Can the system run during work?",
  maintenance_cost: "Charged when work starts",
  inspection_cost: "Per completed component inspection",
  sample: "Use a group from Lifetime samples",
};
const tableTitles = {
  system: ["Project settings", "系统设置"],
  defaults: ["Component defaults", "部件默认"],
  components: ["Positions", "部件位置"],
  overrides: ["Overrides", "局部设置"],
  samples: ["Lifetime samples", "寿命记录"],
  pairs: ["Correlations", "相关关系"],
  links: ["Connections & events", "结构事件"],
  stages: ["Stages", "维护阶段"],
  report: ["Model checks", "输入核对"],
};
const tableHints = {
  components:
    "Enter one row per position. Coordinates describe physical distance. Dragging a block never changes them.",
  overrides:
    "Individual settings take priority over group settings and defaults. Enter the value in the field’s native units.",
  samples:
    "One lifetime per observation. Mark failure as 1 or right censoring as 0. Clear the synthetic observations before use.",
  pairs: "Use Pairs dependence. List each pair once. Unlisted correlations are zero.",
  links:
    "Edge uses origin, destination and ID. Cut uses set name and ID. Shock uses time, event name and ID. Cascade uses triggering and affected IDs.",
  stages:
    "Enter stages in order. Leave the final trigger and value empty. The inspection clock restarts at each stage.",
};
const names = {
  weibull: ["Weibull", "威布尔"],
  lognormal: ["Lognormal", "对数正态"],
  normal: ["Normal", "正态"],
  exponential: ["Exponential", "指数"],
  gamma: ["Gamma", "伽马"],
  fatigue: ["Fatigue life", "疲劳寿命"],
  fixed: ["Fixed", "固定寿命"],
  empirical: ["Empirical", "经验抽样"],
  fit: ["Fit from samples", "样本拟合"],
  kde: ["Log KDE", "对数核密度"],
  parallel: ["Parallel", "并联"],
  series: ["Series", "串联"],
  network: ["Network", "有向网络"],
  cuts: ["Cut sets", "割集"],
  k_of_n: ["K out of N", "至少 K 件"],
  independent: ["Independent", "独立"],
  spatial: ["Spatial", "空间"],
  constant: ["Constant", "等相关"],
  matrix: ["Matrix", "矩阵"],
  pairs: ["Pairs", "成对"],
  custom: ["Custom Python", "自定义 Python"],
  extend: ["Extend", "固定延寿"],
  relative: ["Relative extension", "比例延寿"],
  replace: ["Replace", "换新"],
  none: ["None", "无"],
  0: ["No", "否"],
  1: ["Yes", "是"],
  edge: ["Edge", "边"],
  cut: ["Cut", "割集"],
  shock: ["Shock", "共同冲击"],
  cascade: ["Cascade", "连锁"],
  component: ["Component", "部件"],
  group: ["Group", "组"],
  gaussian: ["Gaussian", "高斯"],
  latent: ["Latent", "潜在高斯"],
  horizon: ["Horizon", "达到终点"],
  max_failures: ["Failure limit", "超出故障限制"],
};
const label = (k) => (Object.hasOwn(names, k) ? tr(...names[k]) : String(k ?? "—"));
const families = {
  fixed: ["Lifetime", "固定寿命"],
  weibull: ["Shape β", "形状 β", "Scale η", "尺度 η"],
  lognormal: ["Log mean μ", "对数均值 μ", "Log SD σ", "对数标准差 σ"],
  exponential: ["Rate λ", "失效率 λ"],
  gamma: ["Shape α", "形状 α", "Scale θ", "尺度 θ"],
  fatigue: ["Shape α", "形状 α", "Scale β", "尺度 β"],
  normal: ["Mean μ", "均值 μ", "SD σ", "标准差 σ"],
};
function fieldName(k, def, row) {
  if ((k === "p1" || k === "p2") && families[row.family]) {
    const i = k === "p1" ? 0 : 2;
    if (families[row.family][i]) return tr(...families[row.family].slice(i, i + 2));
  }
  return tr(english[k] || k, def[0]);
}
const chineseDiagnostics = {
  "Invalid diagram connection": "连线与对应部件不匹配，请检查结构事件表",
  "Connect each component between IN and OUT: ": "以下部件未接入从 IN 到 OUT 的通路，请检查连线：",
  "Batch unavailable": "此批次不可用",
  "Unknown metric": "未知指标",
  "Invalid batch or path ID": "批次或路径编号无效",
  "Invalid bin or offset": "分组或起点无效",
  "Invalid bin": "分组无效",
  "Lifetime curve exceeds numerical precision": "寿命曲线超出数值精度范围",
  "Replay exceeds 25,000 entries. Use the Python API.": "回放超过 25,000 条记录，请使用 Python API",
  "Layout position out of bounds": "图形位置超出范围",
  "layout must map IDs to visual properties": "layout 必须使用部件编号作为键",
};
function message(s) {
  if (zh) {
    for (const [part, translation] of Object.entries(chineseDiagnostics))
      if (s.startsWith(part)) return translation + s.slice(part.length);
    return s;
  }
  if (!/[\u3400-\u9fff]/.test(s)) return s;
  for (const [part, translation] of englishDiagnostics) s = s.replaceAll(part, translation);
  return s;
}
const diagnostics = {
  不接受数组: "cannot be an array",
  需要单值: "requires one value",
  可选值为: "must be one of",
  需要键值表: "must be an object",
  未知字段: "unknown fields",
  必须是行列表: "must be an array of records",
  同时在位置表与局部设置填写: "is set in both the position and override tables",
  "工作簿过大、加密或包含不支持的二进制内容": "Workbook too large, encrypted or unsupported.",
  "无法解析 Excel，请使用未加密的 .xlsx 模板":
    "Cannot read the workbook. Use an unencrypted .xlsx template.",
  "缺少工作表「": "Missing worksheet “",
  "」，请下载最新模板": "”. Download the latest template.",
  请将公式粘贴为值: "paste formulas as values",
  仅支持文本和数值: "use text or numbers",
  重复单元格: "duplicate cell",
  "字段名缺失、未知或重复": "missing, unknown or duplicate key",
  缺少字段行: "missing rows for",
  "请保留「": "Keep all field names in row 5 of “",
  "」第 5 行的全部英文字段名": "”.",
  " 行超出模板列": " extends beyond the template columns",
  " 第 ": " row ",
  需要至少一个坐标轴: "requires at least one coordinate axis",
  "超出 [-1,1]": "is outside [-1,1]",
  "相关关系表只用于 mode=pairs，请清空该表或更改模式":
    "Clear the Pairs table or select Pairs dependence.",
  "需要 mode=": "requires mode=",
  "需要通过 Python 传入 dependence 函数": "requires a Python dependence function",
  "需要顶层 matrix 数组，可通过 JSON 或 Python 输入，或改用 pairs 表":
    "Provide a top-level matrix array or use Pairs.",
  需要至少一行相关关系: "requires at least one pair",
  重复或自相关: "duplicate or self-pair",
  相关矩阵须为: "Expected a matrix of",
  有限数值: "finite numbers",
  "相关系数须在 [-1,1]，转换后的潜在高斯矩阵必须半正定。":
    "Use correlations in [-1,1]. The latent Gaussian matrix must be positive semidefinite. ",
  "需要 network 且每条有向边只能指定一次": "use Network with unique directed edges",
  "需要 cuts 且同一割集内不允许重复位置": "use Cut sets with unique components in each set",
  不能重复或触发自身: "duplicate or self-triggering cascade",
  事故时刻超出范围: "shock outside the horizon",
  同一事故的位置重复: "duplicate component in shock",
  "连续监测要求检测耗时为 0": "Continuous monitoring requires zero inspection time.",
  初龄: "Initial",
  包含未知位置: "contains an unknown component",
  "末阶段须留空 until 和 value": "Leave until and value blank in the final stage.",
  "非末阶段请填写 until 和 value": "enter until and value for every non-final stage",
  切换时刻须递增且在模拟时段内: "stage times must increase within the horizon",
  "触发值须为正，次数须为整数": "use positive triggers and integer counts",
  必须为正: "must be positive",
  须为正: "must be positive",
  网页最多支持: "The workbench supports up to",
  "个位置，请使用 Python API": "components. Use Python for larger models.",
  网页单批最多: "At most",
  "条，请使用 Python API": "paths in the browser. Use the Python API for more.",
  "网页支持至多 10,000 个汇总区间": "The workbench supports up to 10,000 periods.",
  "已有批次，请先导出并清除旧批次": "Export and clear the previous batch first.",
  "该批次已失效，请刷新": "Batch expired. Refresh the page.",
  请先停止正在运行的批次: "Cancel the batch first.",
  "网页最多 50 个阶段": "The workbench supports up to 50 stages.",
  "网页最多 1,024 条结构事件、20,000 条明细，请使用 Python API":
    "Limit of 1,024 links and 20,000 rows. Use Python for larger models.",
  "试跑超出网页预览范围，请缩短时段或使用 Python API":
    "Preview limit exceeded. Shorten the horizon or use Python.",
  "网页端 seed 和 M 需小于 2^53，请用 Python 保留更大整数":
    "Use seed and M below 2^53. Python supports larger values.",
  "单条路径超过网页的 50,000 件次限制，请缩短时段或使用 Python API":
    "Over 50,000 actions in one path. Shorten the horizon or use Python.",
  "与 confidence 均应在 (0,1) 内": "and confidence must lie strictly between 0 and 1",
  "目标概率过小，超出支持的整数精度": "Risk target exceeds the supported integer precision.",
  不可重复且须在起止范围内: "must be unique and within the horizon",
  拟合至少需要两个不同的失效时刻: "Fitting needs two distinct failure times.",
  "拟合至少需要 3 条实际失效记录": "Fitting needs at least three observed failures.",
  所有候选分布均拟合失败: "Fitting failed for all candidates",
  至少需要两个不同的完整寿命: "requires two distinct complete lifetimes",
  在此年龄无可分辨的存活概率: "has negligible survival at this age",

  必填且必须晚于: "is required and must be later than",
  "位置 ": "Component ",
  未知位置: "unknown component",
  固定寿命须大于初始年龄: "Lifetime must exceed initial age",
  必须是有限正数: "must be positive and finite",
  需要有限参数: "requires a finite parameter",
  "需要整数（最多 32 位）": "requires an integer up to 32 digits",
  需要有限数值: "requires a finite number",
  不能为负: "must be nonnegative",
  "有效失效记录较少或有候选拟合失败，排名仅供初筛。":
    "Limited failures or an unsuccessful fit. Treat the ranking as preliminary.",
  部件位置编号不可重复或包含逗号: "IDs must be unique and cannot contain commas.",
  "必须为正，填写部件位置时须与行数相等": "must be positive and match the position count",
  "相关矩阵须对称且对角为 1": "The matrix must be symmetric with unit diagonal.",
  "已按零事故目标重新计算 M，覆盖手填 runs。": "The target replaces the requested path count.",
  "未设置 target，忽略 confidence。": "Confidence is ignored without a target.",
  "固定寿命不参与随机抽样，其相关系数不会改变寿命。": "Correlation has no effect on a fixed lifetime.",
  在所有部件完好时仍无法连通: "has no working path between the terminals",
  源汇必须是边表中的不同节点: "requires distinct source and sink nodes present in the edge list",
  必须是正整数: "must be a positive integer",
  "必须在 1 到 N 之间": "must be between 1 and N",
  初始年龄超出可计算的存活范围: "Initial age exceeds the survival range",
  未找到寿命样本组: "Missing lifetime sample group",
  "含右删失记录，请使用 fit 或另选完整寿命样本":
    "contains censored observations. Use Fit or complete lifetimes.",
  "必须大于 0": "must be greater than zero",
  须非负: "must be nonnegative",
  必填: "is required",
  未知对象: "unknown ID",
  重复指定: "duplicate setting",
};

const englishDiagnostics = Object.entries(diagnostics).sort(([a], [b]) => b.length - a.length);
