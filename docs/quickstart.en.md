# relipath · Engineer quick start

[中文](quickstart.zh-CN.md) · [Full manual](full.en.md) · [Project home](../README.md)

**0.1.0.dev4 · No programming required.** Start with a known answer. Then replace the assumptions with your own data.

## 1. Open the local workbench

**Windows x64** — [Download the portable ZIP](https://raw.githubusercontent.com/Dongjin-Du/ReliPath/downloads/relipath-0.1.0-dev4-Windows-x64.zip). Choose **Extract All**, keep the `runtime` folder in place and run `relipath.exe`. No Python or Excel installation is needed. The preview is unsigned. Follow your organization's software policy. If the browser stays closed, copy the `127.0.0.1` address from the launch window. The [checksum](https://raw.githubusercontent.com/Dongjin-Du/ReliPath/downloads/SHA256SUMS.txt) is optional.

**From source** — With Python 3.10 or newer, run `python -m pip install .` and then `python -m reliability_core.inputs` in the extracted project directory. Leave the terminal open.

### Explore the pump station

The first page shows two pumps in parallel between a filter and a valve. All numbers are synthetic. Select the globe for English or Chinese. Select **Pump A**, change its Weibull scale and watch the survival curve. Dragging a block changes the drawing only. Open **Policy, costs & initial state** to edit the inspection interval. Choose **Run once** to see events, costs and operating status. Select any row to move the replay to that event.

To try a third pump, choose **Add component**. The editor enters **Connect** mode. Click the filter, the new block, the new block again and the valve, in that order. Select **Connect** to leave wiring mode. Choose **Check model**. In wiring mode you can also click an existing line to remove it. Save the model under **Project → Save project JSON**. Use **Project → Pump station** to restore the example.

## 2. Check two policies

Use the two files in the portable ZIP’s `examples` folder, or save [Policy A](examples/policy-A.json) and [Policy B](examples/policy-B.json) as JSON files. On GitHub, use **Download raw file** on each file page. Use the controls below to replace the current model.

| Button in the workbench | What to do |
| --- | --- |
| **Project → Import Excel / JSON** | Import `policy-A.json`. Check that the project now reads **Inspection check A**. |
| **Check model** | Validate. Expect one component, one path, seed 42 and an inspection interval of 10 years. |
| **Run once** | Use **Event history** and **Full path summary** to check dates and cost. |
| **Project → Import Excel / JSON** | Import `policy-B.json`, check the inputs and run once again. |

Both policies cover years 0–11. The lifetime is exactly 3 years. Each failure costs 10,000, each replacement 1,000 and each inspection 100.

| Expected result | A · inspect every 10 years at a threshold of 0.8 | B · every 2 years at 0.6 |
| --- | --- | --- |
| Failure years | 3, 6, 9 | None |
| Replacement years | 3, 6, 9 | 2, 4, 6, 8, 10 |
| Completed inspections | 1 | 5 |
| Total cost | 30,000 + 3,000 + 100 = **33,100** | 5,000 + 500 = **5,500** |

At year 10 in A the installed component is only one year old. In B it is replaced at age two each time. Both have zero downtime because the work is instantaneous. These fixed lifetimes check the calculation. To see a distribution, use the next example.

## 3. Run a batch and save it

1. Choose **Model → Project → Pipeline example**, then **Check model**. Confirm three sections and 30 years. The limited sample warning is expected.
2. Select **Simulation**. Leave M at 1,000, the seed at 42 and CPU workers at **Automatic**. Press **Start simulation**.
3. **Mission failure risk** measures the share of paths with at least one system failure. Its upper bound reflects sampling uncertainty. Under **Distribution**, select **Total cost**. Click a bar with paths, then **Replay**. Return to **Simulation** to see the batch again.
4. Choose **Export CSV** and **Save batch inputs**. Record the version and chosen outputs. **Pin to compare** keeps a summary while you return to **Simulation**, choose **Clear batch**, change a policy in **Model** and run again. **Compare** holds up to four summaries in this tab until refresh. For a fair comparison keep the system, time horizon, units and cost assumptions fixed.
5. Save any edits using **Project → Save project JSON**. Use **Exit** to stop the Windows app, or Ctrl+C for the source server. Closing a tab leaves the server running.

## 4. Use your data

Choose **Project → New project** or fill in the [workbook](../reliability_core/inputs/assets/template-en.xlsx). Remove sample rows, preserve all eight sheet names and headers, paste values and use one time unit. Verify the topology and costs. Leave `max_failures` blank for full-horizon budgets and `target` blank for a manually chosen M. An entered target overrides M.

A zero count alone cannot establish a safety claim. Before making a decision, check the [risk assumptions](full.en.md#risk) and [failure rules](full.en.md#clock).
