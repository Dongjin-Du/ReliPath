# Engineer quick start

[中文](quickstart.zh-CN.md) · [Full manual](full.en.md) · [Project home](../README.md)

**0.1.0.dev2 · No programming required.** Start with a known answer. Then replace the assumptions with your own data.

## 1. Open the local workbench

**Windows x64** — [Download the portable ZIP](https://raw.githubusercontent.com/Dongjin-Du/pipeline-scheduler/4ba5e3df7ea57cf609674194569192fb5d277510/PipelineScheduler-0.1.0-dev2-Windows-x64.zip). Choose **Extract All**, keep the `runtime` folder in place and run `PipelineScheduler.exe`. No Python or Excel installation is needed. The preview is unsigned. Follow your organization's software policy. If the browser stays closed, copy the `127.0.0.1` address from the launch window. The [checksum](https://raw.githubusercontent.com/Dongjin-Du/pipeline-scheduler/4ba5e3df7ea57cf609674194569192fb5d277510/PipelineScheduler-0.1.0-dev2-Windows-x64.zip.sha256) is optional.

**From source** — With Python 3.10 or newer, run `python -m pip install .` and then `python -m reliability_core.inputs` in the extracted project directory. Leave the terminal open.

## 2. Check two policies

Save [Policy A](examples/policy-A.json) and [Policy B](examples/policy-B.json) as JSON files. On GitHub, use **Download raw file** on each file page. The workbench opens on a different, three-section example. Use the controls below to replace it.

| Button in the workbench | What to do |
| --- | --- |
| **导入 Excel / JSON** | Import `policy-A.json`. Check that the project now reads **Inspection check A**. |
| **检查输入** | Validate. Expect one component, one path, seed 42 and an inspection interval of 10 years. |
| **试跑一次** | Run once. Expand **前 15 条事件记录** for the timeline and **本次完整汇总** for the summary. |
| **导入 Excel / JSON** | Import `policy-B.json`, check the inputs and run once again. |

Both policies cover years 0–11. The lifetime is exactly 3 years. Each failure costs 10,000, each replacement 1,000 and each inspection 100.

| Expected result | A · inspect every 10 years at a threshold of 0.8 | B · every 2 years at 0.6 |
| --- | --- | --- |
| Failure years | 3, 6, 9 | None |
| Replacement years | 3, 6, 9 | 2, 4, 6, 8, 10 |
| Completed inspections | 1 | 5 |
| Total cost | 30,000 + 3,000 + 100 = **33,100** | 5,000 + 500 = **5,500** |

At year 10 in A the installed component is only one year old. In B it is replaced at age two each time. Both have zero downtime because the work is instantaneous. These fixed lifetimes check the calculation. To see a distribution, use the next example.

## 3. Run a batch and save it

1. Choose **载入示例** (load example), then **检查输入**. Confirm three sections and 30 years. The small sample warning is expected for these synthetic data.
2. Select **批量模拟** (batch). Leave **路径数 M** at 1,000, **主种子** at 42 and the worker setting at **自动选择** (automatic). Press **开始模拟** (start).
3. Read **任务期故障概率** as the fraction of paths with at least one system failure. **单侧上限** is an upper confidence bound. Select **总费用** in the distribution menu for cost. Its P95 is a cost percentile.
4. Choose **下载原始 CSV** for 1,000 data rows and **保存 JSON** for the inputs. Record the program version and selected columns separately. Only then use **清除批次** (clear). Close the program with **退出程序** or stop the source server with Ctrl+C. Closing a tab leaves the server running.

## 4. Use your data

Choose **新建** (new) or fill in the [workbook](../reliability_core/inputs/assets/template.xlsx). Remove sample rows, preserve all eight sheet names and headers, paste values and use one time unit. Verify the topology and costs. Leave `max_failures` blank for full-horizon budgets and `target` blank for a manually chosen M. An entered target overrides M.

A zero count alone cannot establish a safety claim. Before making a decision, check the [risk assumptions](full.en.md#risk) and [failure rules](full.en.md#clock).
