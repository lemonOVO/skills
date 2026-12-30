---
name: handwrite-vector-excel
description: 调用本地程序把 Excel / WPS 表格中选中的单元格生成为个人手写体图片（伪手写、矢量重绘、HandyWrite 模式二），或从手写扫描件重建/调整个人手写字体与参数。适用于“把表格变成手写体”“调用程序生成手写效果”“Excel 手写注入”“手写体不像/太大太粗/超出格子/自动换行”等请求。
agent_created: true
---

# 表格手写体矢量重绘（HandyWrite Excel 版）

把 WPS 表格 / Excel 中**已选中的单元格**里的数字、标点（`0-9 . - / ~`）用**个人手写字体**逐字矢量化重绘，
整格渲染为透明 PNG 贴在原格上并清空原文字；其它字符（汉字等）用单元格原字体原样绘制，
纯汉字格保持原样。单元格边框、底色、对齐、行高列宽、合并单元格都保留。
**输出笔迹一律纯黑**（v4 起：标红等单元格字体颜色只作为“哪些格要处理”的标记，不再把字写成红色）；
**合并大格（如上下大格）自动增强随机上下波动/倾斜**（v4 起，见下表大格加成）。

与 HandyWrite Pro v10.0 的「模式二：矢量图片重绘」同源，但补上了原版不支持的 Excel 分支，并做了：
单行不折行、按真实墨迹自适应不出格、格内随机浮动、只使用个人手写体（避免多字体混用导致时大时粗）。

## 何时使用

- 用户要求把 Excel / WPS 表格内容生成/转换成**手写体、手写效果、伪手写、手写图片**；
- 要求调用 `HandyWriteExcel.exe` / `handwriter.exe` / HandyWrite 的矢量重绘功能处理表格；
- 要调整手写体的大小、粗细、扭曲、上下左右浮动，或修复“超出格子 / 被裁字 / 自动换行 / 时大时粗 / 不像手写”；
- 要从手写扫描件重建个人手写字体（见 `references/build_font.md`）。

## 运行前检查

1. 已打开 **WPS 表格（.xlsx 等）或 Excel**，并已用代码或界面**选中目标单元格区域**。
   支持不连续多选区、合并单元格、整列选择（自动与 UsedRange 取交集，不会处理空白区域）。
2. 个人手写体已安装且配置正确。若在新环境，先运行一次环境安装（会用 skill 内置字体覆盖当前配置）：

   ```bash
   # 默认 --fonts all：写入字体目录里的 C9~C16 八款本人手写体（最终标定字体库，不含 MyHand），真实混用
   python <skill>/scripts/setup_env.py
   # 只想要个人手写体单字体时（才会安装/启用 MyHand-Regular-v2.ttf）：
   python <skill>/scripts/setup_env.py --fonts myhand --move-old-fonts
   ```

   本机已就绪：字体在 `D:/front/new/`（`C9~C16-Regular.ttf` 八款为默认；`MyHand-Regular-v2/v3` 等仅备用）。
3. 依赖：注入需要 `pywin32`、`numpy`、`pillow`、`fonttools`（本机 `python` 与 `/d/Python/Python312/python.exe` 均可用）；`build_font.py` 还需要 `opencv-python-headless`（本机 WorkBuddy 自带 `python` 已装 cv2，`Python312` 没有，重建字体时用 `python`）。

## 方式 A：无界面注入（推荐，agent 自动化）

在保持选区不动的前提下执行：

```bash
# 先预览（不修改表格）：统计会处理哪些单元格
python <skill>/scripts/inject_selection.py --dry-run

# 正式注入（按当前配置参数）
python <skill>/scripts/inject_selection.py

# 临时覆盖参数（不写回配置）
python <skill>/scripts/inject_selection.py --scale 150 --bold 0 --intensity 6 --jitter 35
```

- 脚本输出 JSON：`active_fonts`、`settings`、`stats.cells`（已转格数）、`stats.chars`（矢量重绘字数）、`errors` 等。
- `stats.cells=0` 且 `skipped_nochar` 很大：选区里没有可绘制字符（字体只有 `0-9 . - / ~`），或字体没加载。
- 脚本不自动保存工作簿；注入后如需保存，由调用方对活动工作簿执行 `Save()`，或提醒用户在 WPS 里 Ctrl+S。
- 可复现：`hc.RenderParams.from_settings(settings, seed=123)` 传入固定 `seed` 后，同一单元格重复渲染逐像素一致；
  `hw_excel.process_selection` 会在 `params.seed` 非空时按单元格坐标派生独立随机流（`hc.derive_seed(seed, r, c)`），
  与处理顺序、失败重试无关。
- 单次上限：扫描 30000 格 / 转换 2000 格，超出会报错提示分批。
- 注入会清空单元格原文字（格子改成透明 PNG 图片、不可编辑）。批量处理前提醒用户备份。
- **可重复执行（v1.2 起）**：新生成的图片形状名 `HW_<地址>`，并在形状 `AlternativeText` 里保存原文字
  （`HWE1|` + base64 JSON）。对同一选区再次注入时，`collect_jobs` 会自动从旧图取回原文字并重新绘制、替换旧图
  （`stats.replaced` 计数，形状数量不增加）。旧版本生成的图片没有原文字记录：`stats.skipped_image > 0`，
  界面会提示「已是手写图片」；此时需撤销（Ctrl+Z）或关闭工作簿不保存重开后再转换。
- `--dry-run` 输出新增 `skipped_image`（已是旧版图片且无原文字）与 `replaced`（本次将重新生成的图片格数）。
- 合并单元格的图片名为 `HW_<左上地址>_<右下地址>`（如 `HW_B29_E29`），重跑时按前缀兼容匹配并用真实形状名替换；不会漏替或重复生成。
- **多 WPS 窗口**：COM `GetActiveObject` 只能连到其中一个实例。`assert_foreground_target` 会比对最前台表格窗口标题与 `ActiveWorkbook.Name`，不一致时报「连接到的不是当前表格窗口」，提示先关闭多余 WPS 窗口只留目标表；单窗口/同窗口多标签页正常。

## 方式 B：给用户用的界面程序

- 程序：`<skill>/assets/HandyWriteExcel.exe`（本机已复制到 `D:\front\HandyWriteExcel.exe`）。
- 流程：表格里框选数值格 → 双击 exe →（默认参数已标定好，一般不用动；可拖 8 个滑块）→ 点「⚡ 开始注入 ⚡」→ 在弹窗点「确定」。
- 自动化优先用方式 A，可读回 JSON 结果；需要截图演示或让用户手动调滑块时再用 exe。
- 注意：exe 运行时长期持有字体文件；**更新字体或配置后若遇到文件占用，先结束 HandyWriteExcel.exe 再操作**。

## 默认参数（与 `%APPDATA%\TPS_Pro_v10\handywrite_excel.json` 一致）

最终标定（v4，2026-12-24 定稿，沿用 v3 2026-12-23 17:30 字形）：**细笔、字偏小、上下留白多**；
字体库用 **C9~C16 八款本人手写体**（不含 MyHand），笔画保持字体原始轮廓粗细（不加粗、不腐蚀、纯黑实边）。
v4 新增：①所有注入结果强制纯黑（忽略单元格字体颜色，标红只用于标记目标格）；
②合并大格自动在滑块值上叠加增强：`vec_baseline +1.5`、`vec_angle +3`、`cell_jitter +10`
（默认 1/1/35 → **4 / 2.5 / 45**；对应项为 0 时保持 0 不增强；`MERGED_CELL_BOOSTS`）。

| 参数 | 默认 | 范围 | 含义 |
|---|---|---|---|
| `vec_scale` 视觉缩放 % | **150** | 80–220 | 同时缩放字形与字距 |
| `global_scale` 字号缩放 | **0.78**（界面显示 78%） | 0.4–1.3 | 直接缩 em 基准（不被格宽自动收缩抵消）：小格字高约格高 64%、大格约 63%，与本人手写一致 |
| 笔迹颜色（v4） | 固定纯黑 `(0,0,0)` | — | 忽略单元格字体颜色；标红/改色只作为选区标记，生成图片与兜底汉字均为纯黑 |
| `vec_bold` 笔迹加粗（粗细） | **0** | 0–100 | 0=字体原始轮廓粗细（最终版不加粗）；>0 在超采样蒙版上圆盘膨胀，每 100 两侧各加宽 2px（4px/pt 下） |
| `vec_intensity` 笔迹扭曲强度 | **6** | 0–100 | 薄板样条扭曲 + 轻微字宽/字高/倾斜随机 |
| `vec_angle` 旋转倾斜角度 | 1（合并大格 4） | 0–30 | 每字 ±角度随机；合并大格自动 +3 |
| `vec_baseline` 基线抖动 | 1（合并大格 2.5） | 0–4 | 每字上下微扰（pt）；合并大格自动 +1.5 |
| `vec_spacing` 间距随机 | 0 | -6–15 | 字距疏密 |
| `cell_jitter` 格内浮动 | 35（合并大格 45） | 0–100 | 整格内容在格内随机左右/上下偏移（按墨迹 bbox 与留白限幅，不会出格）；合并大格自动 +10 |
| `ink_height_ratio` 墨迹高度上限 | 1.0 | 0.3–1.0 | 1.0=按安全边距填满；<1 把墨迹高度限制为格高的该比例（矮字最多放大 1.25 倍） |
| `thin_factor` 大格笔画腐蚀 | 0.0 | 0–5 | 大行高格字形放大后按 `(row_factor-1)*thin_factor` 腐蚀，抵消笔画变粗；最终 0（不腐蚀，避免发虚） |
| `base_thin` 全局基础细笔 | 0.0 | 0–2 | 每侧腐蚀半径（最终像素，渲染分辨率 4px/pt）；最终 0 |
| `thin_mix` 腐蚀混合权重 | 1.0 | 0–1 | 混合未腐蚀/腐蚀后的 alpha，连续调粗细避免整数跳变 |
| `big_ink_lighten` / `big_ink_alpha` | 0 / 1.0 | 0–0.5 / 0.3–1 | 大行高格墨色调淡 / 图片透明度（最终均不改：纯黑不透明） |
| `big_edge_cut` / `big_edge_gain` | 0 / 1.0 | 0–0.45 / 1–3 | 大行高格硬边收细（截弱半透明边再拉对比）；最终 0（不收边） |

行高自适应 `row_factor`（`render_cell_image` 内按 `cell_h_pt` 分段，再乘 `global_scale`）：
`>= 26pt` → 1.10；`22~26pt` → 1.24；其余 `clamp(1 + (h/18.95 - 1) × 0.90, 0.90, 1.70)`（基准行高 18.95pt）。
这样 27pt 样品信息行与 24pt 损耗行的实际字高一致（约 34–35px@180dpi，与手写原稿 43px→缩小后相同）。

语义要点：`vec_scale` 与 `global_scale` 都同时作用于字形大小和步进宽度；`vec_bold>0` 做圆盘膨胀、`thin_px>0` 做圆盘腐蚀（`rasterize_contours(dilate_px=…)` 负值走 `_erode_disk`，4× 超采样下 0.25px 一档）；
最终渲染按**真实墨迹 bbox** 做等比缩小 + 对齐 + 安全边距（左右 **2.2pt**、上下 **1.6pt**），所以不会超出格子或被裁字；空格宽度固定 **0.52em**（「7 15」这类两组数字不粘连）；
多字体混用只做**整字体**归一化（`compute_font_norms`，基准=最矮字体）；`compute_char_norms` 逐字符归一化已停用（会让矮字符单独放大、笔画忽粗忽细）。

调参建议：想更小 → 降 `global_scale`（如 0.70–0.75）或 `vec_scale`；想更大 → 升 `global_scale`（0.85–1.0）；
“太整齐/太假” → 略升 `vec_intensity`（8–10）或 `cell_jitter`（40–50）；“太细/太粗” → 优先微调 `global_scale` 或 `vec_bold`（±5–10），大格更细可试 `thin_factor` 0.3–0.8 + `thin_mix` 1.0，大格更淡可试 `big_edge_cut` 0.3–0.42 / `big_edge_gain` 2–2.6。
**最终标定（v4，2026-12-24 定稿；字形沿用 v3 2026-12-23 17:30）**：对照本人手写原稿（`第一张手写.pdf`、`MX-C6082D_20261223_*.pdf` 系列验收稿）定为 C9~C16 + `vec_scale=150 / vec_bold=0 / global_scale=0.78 / thin_factor=0 / big_* 中性`；v4 新增强制纯黑输出（忽略单元格字体颜色）与合并大格自动增强（`MERGED_CELL_BOOSTS`：角度+3、基线+1.5、浮动+10 → 默认 4/2.5/45，0 保持关闭）。旧版 `handywrite_excel.json`（`settings_v < 4`，含 v2 的 160/加粗 22）加载时自动忽略旧渲染参数、改用 v4 默认值（字体勾选保留），保存后写入 `settings_v: 4`。

## 必须遵守的规则（踩过的坑）

0. **v4 最终行为（2026-12-24 用户确认）**：输出一律纯黑（`hw_excel.collect_jobs` 固定 `j.rgb=(0,0,0)`，
   不再读取 `Font.Color`）；合并单元格在 `collect_jobs` 标记 `j.merged=True`，`process_selection` 用
   `params.for_merged_cell()` 自动叠加 `MERGED_CELL_BOOSTS`。不要改回“按单元格颜色着色”，也不要把大格增强写死成全局默认值
   （小格保持 1/1/35，大格 4/2.5/45）。

1. **多字体真实混用 + 视觉归一化**：勾选几款字体就逐字随机混用几款（“一字一相”）。为避免不同字体字高/粗细差异造成忽大忽粗，
   引擎 `hw_core.compute_font_norms(active_fonts)` 统计每款字体 `0-9` 的墨迹高度中位数与垂直中心中位数：
   取所选字体中**最矮的一款为基准**（不放大整体），其它字体轮廓按 `k=基准高/自身高` 等比缩放（x/y 同比例，笔画粗细随等比变细/变粗），
   垂直中心平移到基准中心，字距步进同步乘 `k`；单字体时不做任何变换（相对大小仍由 `vec_scale` × `global_scale` 决定）。
   最终标定只用 `C9~C16` 八款（`DEFAULT_FONT_FILES` / `pick_default_fonts` 默认选它们，`handywrite_excel.json` 的 `fonts` 也是这 8 款）；
   `MyHand` 字体库（v2/v3）留在 `D:/front/new` 备用，默认不参与（v2 的 0 偏小、v3 的 1/7 过细，用户已确认不用）。
   想只用个人手写体：在 GUI「管理字体库」勾选对应的 MyHand 字体，或把 `fonts` 改成 `["MyHand-Regular-v2.ttf"]`。
   注意 `FontLibrary.scan` 会**递归**扫描子目录——备份目录（如 `D://front//_old_fonts_disabled`）必须放在 `font_dirs` 之外。
2. **始终单行**：忽略单元格 `WrapText`，`render_cell_image` 内部强制 `wrap=False`；超宽整行等比缩小，不折行。
3. **字体文件占用**：`HandyWriteExcel.exe`（以及任何加载该 TTF 的进程）运行时不能覆盖 `D:\front\new\MyHand-Regular-v2.ttf`，
   会报 `Device or resource busy` / `Permission denied`。先 `taskkill //IM HandyWriteExcel.exe //F` 再替换字体。
4. **WPS 的 COM**：WPS 表格注册的是 `Excel.Application`（本机 12.x），`hw_excel.connect_spreadsheet()` 依次尝试
   `Excel.Application / KET / Ket / ET / KWPS`，只附加到已运行实例，不新开。选中的活动对象用 `app.Selection`。
5. **合并单元格去重**：`MergeArea` 与当前格比较要用 `Row/Column` 判断，不能拿 `Address` 字符串直接比（WPS 行为有差异）。
6. **写入顺序**：先 `Shapes.AddPicture` + `LockAspectRatio=0` + 设 `Left/Top/Width/Height` + `Placement=1`，
   成功后再 `ClearContents()`；失败不会丢原文字。
7. **改完引擎/界面后要重新打包**（`hw_gui.py` 单文件 exe）：

   ```bash
   cd <工程目录 HandyWriteExcel>
   /d/Python/Python312/python.exe -m PyInstaller --noconfirm --clean --onefile --windowed \
     --name HandyWriteExcel --icon app.ico --collect-submodules fontTools \
     --hidden-import win32com.client --hidden-import pythoncom --hidden-import pywintypes \
     --hidden-import win32timezone hw_gui.py
   cp dist/HandyWriteExcel.exe /d/front/HandyWriteExcel.exe
   ```

8. **验证收尾**：改完用窄列（约 37.5pt）×矮行（约 18–19.5pt）且 `WrapText=True` 的测试表注入，
   导出 PDF（`wb.ExportAsFixedFormat(0, path)`），用 PyMuPDF 渲染 180dpi 检查：全部单行、不压线不裁字、小格墨迹高约行高 64%、大格（24/27pt 行）约 63% 且上下大格一样高、大小格笔画宽度一致（约 2.0px@180dpi）、纯黑实边不发虚；
   也可运行 `python -m unittest discover -s tests`（31 项，`FinalCalibrationTest` 用数值断言这些比例）。

## 文件说明

| 路径 | 说明 |
|---|---|
| `scripts/inject_selection.py` | 无界面注入当前选区（`--dry-run` 预览） |
| `scripts/setup_env.py` | 写配置：默认 `--fonts all` 写字体目录内 C9~C16 八款（最终标定字体库，不含 MyHand；没有 C 字体才退回全部）；`--fonts myhand` 才安装/写 MyHand 并可用 `--move-old-fonts` 移走非 MyHand 字体 |
| `tests/test_regression.py` | 固定 seed 回归测试（32 项）：v4 默认值/纯黑强制/合并大格增强、逐像素可复现、整字体归一化系数、窄列矮行/大格不出格、加粗/腐蚀/字号缩放、旧配置迁移、setup_env 字体写入、重复注入与合并格 |
| `scripts/hw_core.py` | 渲染引擎：fontTools 轮廓 → TPS 扭曲/旋转/各向异性随机 → 自写扫描线栅格化 → 透明 PNG |
| `scripts/hw_excel.py` | Excel/WPS COM 注入：读选区、逐格渲染、插图锚定、清空原文字 |
| `scripts/hw_gui.py` | 深色 tkinter 界面（滑块 + 管理字体库 + 开始注入） |
| `scripts/build_font.py` | 从扫描件重建个人手写体 TTF（`0-9 . - / ~`，thresh=95） |
| `assets/HandyWriteExcel.exe` | 已打包的 GUI 成品（同 `D:\front\HandyWriteExcel.exe`） |
| `assets/fonts/MyHand-Regular-v2.ttf` | 个人手写体（由 `assets/handwriting_source` 扫描件生成） |
| `assets/handwriting_source/` | 原始手写扫描件 `page1_0_Img1.jpg` 与去表格线掩码 `clean.png` |
| `references/architecture.md` | 渲染管线、配置结构、COM 细节与排障速查 |
| `references/build_font.md` | 扫描件 → 字体的完整步骤（换人的笔迹时用） |
| `references/usage.md` | 面向最终用户的简明使用说明 |

## 常见症状 → 处理

| 症状 | 原因 / 处理 |
|---|---|
| 同一行里有的字又大又粗、有的细 | 旧版逐字随机混用多款字体、未做归一化。当前版本 `compute_font_norms` 已按各字体数字高度/中心归一化（基准=最矮字体）；若仍异常，检查是否跑了旧 exe，或某款字体缺少 0-9 无法统计 |
| 笔迹超出格子 / 顶部被裁 | 旧版本未按墨迹 bbox 兜底或缓存了旧 exe；使用当前 `hw_core.py` 并重打包/替换 exe |
| 内容折成两行 | `wrap` 未强制关闭；当前引擎已强制 `wrap=False`，若仍出现检查是否跑了旧 exe |
| 太大 / 太小 | 调「字号缩放 %」（`global_scale`，默认 78；更小试 70–75，更大试 85–100），其次调 `vec_scale`（默认 150） |
| 太整齐、重复感强 | 合并大格已自动增强（默认 4/2.5/45）；小格可略升 `vec_intensity`（8–10）、`vec_angle`（1–2）、`cell_jitter`（40–50），或多勾几款字体混用 |
| 标红的格生成后还是红字 | v4 起已固定纯黑（忽略 `Font.Color`）；若仍为红色说明跑的是旧 exe/旧 `hw_excel.py`，更新 exe 与 `scripts/hw_excel.py` 后重新注入 |
| 大格不够“手写感”（太齐） | v4 已自动叠加 `MERGED_CELL_BOOSTS`（角度+3、基线+1.5、浮动+10）；如需更强可在合并格上继续调对应滑块，0 值仍保持关闭 |
| 太细 / 太粗 | 最终默认 `vec_bold=0`（字体原始轮廓粗细，对照本人手写已一致）；要整体略粗调 `vec_bold` 5–15，略细调 `global_scale` 或 `thin_mix`/`base_thin`；大格单独偏粗/偏淡用 `thin_factor`、`big_edge_cut`；仍不像再重建字体（`build_font.py` 的 `thresh` 越小越粗） |
| `connect_spreadsheet` 连接失败 | 先打开 WPS 表格/Excel 并加载文档；脚本需在能访问桌面会话的同一用户下运行 |
| 字体覆盖失败 `busy / Permission denied` | 先结束占用进程（`taskkill //IM HandyWriteExcel.exe //F`），再复制字体 |
| 注入了但表格看不到变化 | 图透明、字是黑的；可能选区为空/纯汉字格被跳过；用 `--dry-run` 看 `jobs` |
