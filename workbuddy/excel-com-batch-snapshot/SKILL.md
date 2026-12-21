---
name: excel-com-batch-snapshot
description: 批量生成含 RAND() 等易失公式的 Excel/WPS 模板快照——每次打开刷新两次、把指定 sheet 冻结为纯数值、清除报错与红色标记、另存为一系列编号文件（如 4.xlsx–30.xlsx），并可汇总各文件的指定单元格区域。适用于：用户要求"每次打开刷新这个表格，把某 sheet 全选复制粘贴为纯数值使数据不再变动，再另存为 N 份"、批量生成检测/试验数据、去重校验、跨文件汇总。仅限本机 Windows + WPS/Excel COM 环境（pywin32）。
agent_created: true
---

# Excel COM 批量快照生成（WPS/Excel 易失公式模板）

## 概述

处理"模板 + 随机公式 → 批量导出多份干净数值文件"这一类任务。典型场景：一份检测数据模板含数百个 `RAND()`，用户要 27 份数据各不相同的副本，且指定 sheet 不能再变、不能有 `#VALUE!`/`#REF!` 报错、不能有标红单元格，最后把各文件的某块数据汇总成一张表。

**关键认知**：`openpyxl` 不计算公式，无法生成新的随机数据；必须用 COM 驱动本机 WPS/Excel 的真实计算引擎。本机 `Excel.Application` 实为 WPS（`app.Path` 指向 Kingsoft WPSOFFICE，Version 12.0），其 COM 接口是 Excel 兼容子集——具体差异见 `references/wps_com_notes.md`。

## 本次工作使用的工具链

| 工具 | 用途 |
|---|---|
| `Skill(xlsx)` | 加载 Excel 处理指引；但其 `recalc.py`(LibreOffice) 方案**不适用于易失公式+冻结数值**场景 |
| `Bash` / `PowerShell` | 检查文件与目录、查进程、找 Python/pip、清理临时文件 |
| `Write` / `Edit` / `Read` | 编写诊断与生成脚本、写工作记忆 |
| Python + `win32com.client`（pywin32） | 核心：COM 自动化打开、重算、复制粘贴数值、清空错误格、另存 |
| `TaskOutput` / 后台任务 | 长耗时批量任务放后台跑，避免前台超时 |
| `present_files` | 交付汇总表/样例文件 |

## 工作流决策树

- 用户要"刷新 N 次另存多份数值文件" → 走【批量生成】
- 用户要"把多份文件的某个 sheet/区域汇总" → 走【跨文件汇总】
- 首次接触一个陌生模板 → 必须先走【模板诊断】，不要直接批量生成

## 步骤 0：模板诊断（必做）

先用 `scripts/probe_template.py` 摸清模板，再决定生成策略。**不要假设 sheet 名与用户口述一致**——用户说"执行标准选择页"，实际 sheet 名是 `执行标选择页`。脚本会输出：

1. 全部 sheet 名、各 sheet 公式数、易失函数（`RAND(`/`RANDBETWEEN(` 等）计数；
2. 每个 sheet 的已用区域地址；
3. 连续多轮刷新中，错误值单元格坐标与负值坐标是否稳定；
4. `DisplayFormat.Interior.Color` 中标红（值 255 = BGR 红）的单元格。

**判断错误类型**（决定能否靠重抽解决）：
- **随机错误**：每轮错误数/位置变化 → 可靠"刷新到干净样本"规避。
- **系统错误**：每轮固定相同坐标报错（本例：水洗 X30/Y30/X31/Y31 固定 4 个 `#DIV/0!`，执行标选择页固定 7 个）→ 重抽永远抽不到干净样本，必须主动清空这些格。
- 两者往往并存：随机负值触发主表标红 + 系统错误恒在。

## 步骤 1：批量生成（核心顺序不能错）

使用 `scripts/generate_snapshots.py`，通过 JSON 配置驱动。

**黄金流程（每份文件）**：

1. 打开源模板（每次都从源重新 Open，ReadOnly=False），设 `app.Calculation = -4105`（自动）、`DisplayAlerts=False`、`AskToUpdateLinks=False`、`EnableEvents=False`、`ScreenUpdating=False`。
2. 一组"刷新两次"= `wb.RefreshAll(); app.CalculateFullRebuild()` 做两遍；循环做组，直到目标 sheet 无负值（一般 1 组，上限比如 100 组）。
3. **先冻结、后清理**（关键！）：把目标 sheet（及需要干净的其它 sheet）的 `UsedRange` 用 `Copy()` + `PasteSpecial(Paste=-4163 /*xlPasteValues*/)` 粘成纯数值，失败则回退 `ur.Value = ur.Value`。
4. 冻结**之后**再扫描错误格并置空 `cell.Value = ""`。顺序反了（先清空再冻结）会在清空时触发重算，把错误重新生成并冻结进去——这是本次踩的最大坑。
5. 校验：两个 sheet 均无错误值、无负值、无残留公式；MD5 记录快照指纹；`SaveAs(FileFormat=51)`。
6. 关闭后**重新打开**保存的文件再校验一遍（错误/负值/公式数必须全 0）。失败则删除该文件、整份重试（最多 4 次）。
7. 最终检查所有快照 MD5 唯一。

## 步骤 2：跨文件汇总

使用 `scripts/build_summary.py`，配置里给出源文件目录、文件名列表、目标 sheet、各字段的**绝对行号与列号**。

- 从诊断结果里确定字段坐标（本例：`执行标选择页` 中筛孔尺寸 H36:V36、标准级配下限行37/波浪行38/上限行39、实际通过率 H40:V40、符合粒级 H41、公称最大粒级 S41）。
- 合并上下限为 `下限～上限` 的易读形式；整数去掉 `.0`。
- 汇总表结构：标题行 → 表头行（字段名 + 文件名列）→ 固定信息行（标准级配范围）→ 每文件一行（A 列文件名，后续各字段）。
- 加表头底色、自动筛选、冻结窗格。

## 步骤 3：验证与交付

- 独立脚本 `scripts/verify_snapshots.py` 重新打开每一份文件，检查错误/负值/公式/红色单元格/快照唯一性。
- 交付时用 `present_files` 展示汇总表和一份样例。

## 必须遵守的坑位清单

1. **先冻结后清理**，顺序不可颠倒。
2. **错误值判定**：COM 读回的错误是 `< -2_000_000_000` 的整数（如 -2146826273 = `#DIV/0!`），不是字符串。用 `is_err()` 判断。
3. **批量读取**：用 `UsedRange.Value` 一次取二维元组；逐格 COM 访问 4000+ 格要 5 分钟，批量读取不到 1 秒。
4. **大量公式工作簿**（本例 9 万公式）重算很快（0.3s/次），慢的是逐格 COM 调用。
5. **WPS 不支持** `Workbook.FullCalcOnLoad`、`Worksheet.ConditionalFormatting`；但 `Range.DisplayFormat.Interior.Color` 和 `Range.FormatConditions.Count` 可用。
6. **隐藏锁文件** `~$N.xlsx` 由 WPS 自动生成，安全删除策略可能拒绝移除；如实告知用户不影响交付即可，不要强行绕过。
7. 长任务放后台（`run_in_background`），用 `TaskOutput` 等待，避免前台超时被杀。
8. **不要修改源模板**：每次从源重新打开，保存只写到新路径。

## 资源

- `scripts/generate_snapshots.py` — 配置驱动的批量生成（含刷新、冻结、清理、校验、唯一性）。
- `scripts/verify_snapshots.py` — 独立复核脚本。
- `scripts/probe_template.py` — 模板诊断脚本。
- `scripts/build_summary.py` — 跨文件汇总脚本。
- `references/wps_com_notes.md` — WPS COM 兼容性细节、错误码、性能数据与本次踩坑全记录。
