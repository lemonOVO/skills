# WPS/Excel COM 实战笔记（2026-12-17 批量快照任务总结）

## 本机环境事实

- `win32com.client.DispatchEx("Excel.Application")` 返回的是 **WPS Office**：
  - `app.Name == "Microsoft Excel"`（兼容伪装）
  - `app.Version == "12.0"`
  - `app.Path` 指向 `C:\Users\hd\AppData\Local\Kingsoft\WPSOFFICE\...\office6`
- `pywin32` 可用；`openpyxl`/`pandas` 在这台机的默认 Python 里**未安装**（`pip show openpyxl` 为空），Skill(xlsx) 声称预装不成立——不要依赖。
- Python 路径：`C:\Users\hd\.workbuddy\binaries\python\versions\3.13.12\python.exe`；`python -X utf8` 避免中文路径乱码。

## COM API 兼容性矩阵

| API | 支持情况 | 备注 |
|---|---|---|
| `Workbooks.Open(path, UpdateLinks=0)` | ✅ | 建议显式 `UpdateLinks=0` |
| `app.Calculation = -4105` | ✅ | xlCalculationAutomatic |
| `wb.RefreshAll()` | ✅ | 外部数据刷新（本例无连接，但仍调用） |
| `app.CalculateFullRebuild()` | ✅ | 真正触发 633 个 RAND() 重算的关键 |
| `wb.FullCalcOnLoad` / `wb.ForceFullCalc` | ❌ | AttributeError，别用 |
| `ws.UsedRange.Value` | ✅ | 一次读二维元组，性能关键 |
| `Range.Copy()` + `Range.PasteSpecial(Paste=-4163)` | ✅ | xlPasteValues，冻结数据首选 |
| `Range.Value = Range.Value` | ✅ | PasteSpecial 失败时的回退方案 |
| `ws.UsedRange.SpecialCells(-4123)` | ✅ | xlCellTypeFormulas；无公式时抛异常，需 try/except |
| `ws.UsedRange.SpecialCells(16)` | ❌ | xlCellTypeErrors 参数无效，改用扫描 Value |
| `ws.ConditionalFormatting` | ❌ | `<unknown>.ConditionalFormatting` |
| `ws.FormatConditions` | ⚠️ | 属性对象存在，但 `cf.Count` 访问抛异常 |
| `cell.FormatConditions.Count` | ✅ | 单元格级别可用 |
| `cell.DisplayFormat.Interior.Color` | ✅ | 能读到条件格式生效后的颜色；纯红 = 255 (BGR) |
| `cell.Interior.Color` | ✅ | 静态底色；白 = 16777215.0 |
| `wb.SaveAs(path, FileFormat=51)` | ✅ | 51 = xlOpenXMLWorkbook (.xlsx) |

## 单元格错误值的表示

COM 把错误值读成**大负整数**，不是字符串：

- `-2146826273` = `#DIV/0!`
- 判定函数：`is_err(x) = isinstance(x, int) and x < -2_000_000_000`

因此：
- 不要把负值检查 `x < 0` 直接套在所有数值上——错误码也是负数，会误判为"负值"。必须先 `is_err()` 再判断真实负值。
- 错误格定位靠扫描 `UsedRange.Value` 的二维元组，`SpecialCells(16)` 不可用。

## 性能数据（本例约 9 万公式、35 个 sheet）

- 打开模板：约 2 秒
- 一次 `RefreshAll + CalculateFullRebuild`：约 0.15 秒（很快）
- 两遍刷新（用户口述的"刷新两次"）：约 0.3 秒
- 逐格 COM 访问 4000+ 单元格：约 5 分钟 ← **最大性能陷阱**
- `UsedRange.Value` 一次读 3564 格：毫秒级
- 复制+粘贴数值冻结一个 sheet：约 1.5 秒
- 单份文件全流程（含保存后重开复核）：约 8 秒；27 份约 4 分钟

**结论**：所有批量扫描都用 `UsedRange.Value` 一次取回，在 Python 里遍历；逐格 COM 只在"少量已知坐标"时使用（如清空 4~7 个错误格、抽样检查标红）。

## 本次踩坑全记录

### 1. 先冻结 vs 先清理的顺序（最关键）

错误做法：先清空错误格 → 再冻结。
- 清空错误格时其余公式仍在，WPS 立即重算，把系统错误重新生成出来；
- 随后冻结把这些新错误固化成数值 → 保存后仍有 `#VALUE!`/`#REF!`。

正确做法：**先冻结所有目标 sheet 为纯数值，再清空错误格**。此时无公式可重算，清理结果稳定。

### 2. 系统性错误 vs 随机错误

- 随机错误：负值/报错位置每轮变化 → 可靠刷新重抽规避。
- 系统错误：固定坐标恒报错（本例水洗 X30/Y30/X31/Y31 四个 `#DIV/0!`，执行标选择页 7 个）→ 重抽 30 轮都抽不到干净样本，必须主动清空。
- 判断方法：连续 6~30 轮刷新，比较错误坐标集合是否稳定。

### 3. 冻结后其它 sheet 仍需处理

用户只要求冻结"水洗"，但"执行标选择页"的系统错误在打开时会重新出现。要把**所有用户关心不能有错的 sheet 一起冻结**，否则保存后重开又报错。

### 4. sheet 名与用户口述不一致

用户说"执行标准选择页"，实际是 `执行标选择页`。必须先列 sheet 名核对，不要直接按口述名字索引——COM 会抛 `Com_error (-2147352565)`。

### 5. 保存后必须重新打开复核

内存里校验通过 ≠ 文件保存后正确。每份文件 SaveAs 后关闭，再 ReadOnly 打开检查：错误 0、负值 0、公式 0。失败即删除该文件整份重试。

### 6. 隐藏锁文件

WPS 打开文件时生成 `~$N.xlsx`（165 B）。安全删除策略（genie-trash）可能拒绝删除，报错 `SAFE_DELETE_FAIL_CLOSED`。不要强行绕过，如实告知用户"不影响交付"。

### 7. 长任务放后台

27 份约 4 分钟，超过前台默认 120s 超时。用 `run_in_background=true`，再用 `TaskOutput(block=true, timeout=600000)` 等待。不要轮询。

### 8. 关掉 WPS 交互干扰

打开前统一设置：
```python
app.Visible = False
app.DisplayAlerts = False
app.AskToUpdateLinks = False
app.EnableEvents = False
app.ScreenUpdating = False
```
否则更新链接/兼容性对话框会卡住自动化。

## 跨文件汇总的坐标映射经验

从诊断输出里找"字段标签"所在的单元格（如 `筛孔尺寸(mm)` 在 D36，数据在 H36:V36）。同一块区域常有多行结构（下限/波浪/上限），合并为 `下限～上限` 字符串时整数要去掉 `.0`（`90.0` → `90`）。汇总表加表头底色、AutoFilter、FreezePanes 提升可用性。
