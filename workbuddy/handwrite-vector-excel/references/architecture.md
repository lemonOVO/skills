# 架构、配置与排障速查

## 1. 渲染管线（scripts/hw_core.py）

入口 `render_cell_image(text, font_lib, active_fonts, params, cell_w_pt, cell_h_pt, ...)`：

1. **图像尺寸**：`W=ceil(cell_w_pt*4)`，`H=ceil(cell_h_pt*4)`，即 4px/pt（288dpi）；单边 >1400px 时等比降分辨率防爆内存。
2. **字体匹配与混用归一化**：`active_fonts` 原样保留所有勾选字体（去重），每个字符在全部字体中找能画的（`FontRec.has_char`），从候选里**随机挑一款**（逐字混用，一字一相）；找不到用 `font_lib.resolve_system_font(cell.Font.Name)` 回退原字体（`fb`），原样绘制、不扭曲。
   - 多字体时先算 `font_norms = compute_font_norms(active_fonts)`：对每款字体统计 `0-9` 的墨迹高度中位数 `h_em` 与垂直中心 `c_em`（em 比例）；取 `h_em` 最小（最矮）的字体为基准 `(ref_h, ref_c)`。
   - 对每款字体 `k = ref_h / h_em`、`shift = (ref_c - k*c_em) * upem`；基准字体自身 `k=1, shift=0`。
   - `_wrap_text` 计算 hw 字步进时用 `advance * k / upem * em_px * sc`；绘制前把轮廓变为 `x'=x*k, y'=y*k+shift`（同比例缩放，笔画粗细同步等比变化），再做 TPS/旋转/各向异性随机。
   - 单字体时 `font_norms={}`，完全走原逻辑（相对大小由 `vec_scale` × `global_scale` 决定，v4 沿用 v3 最终 150% × 0.78）；`has_convertible_chars` 同样在全部字体池里判断。
   - 仅做整字体归一化；`compute_char_norms`（逐字符归一化）已停用（`char_norms={}`），否则矮字符会被单独放大导致粗细忽粗忽细。
3. **折行/单行**：入口强制 `wrap=False`，只按段落的 `\n` 分行，不自动折行。
4. **字号与行高**：
   - `em_px = font_size_pt*dpi_scale*row_factor*global_scale`；`row_factor` 按 `cell_h_pt` 分段：`>=26pt`→1.10、`22~26pt`→1.24、其余 `clamp(1+(h/18.95-1)*0.90, 0.90, 1.70)`（基准行高 18.95pt；27pt 样品信息行与 24pt 损耗行实际字高一致，小格不变）；
   - 空格宽度固定 `0.52*em_px`（「7 15」两组数字不粘连）；
   - `sc = vec_scale/100 * N(1,0.015)`，夹在 [0.5, 2.6]；advance 与字形都乘 `sc`（多字体再乘各自的 `k`）；
   - `max_sc = max(tok_sc)`（hw token），`em_g = em_px*max_sc`，`line_h = em_g*1.30`，基线按 `em_g_eff` 算；
   - 仅按**宽度**预缩小 `shrink = clamp(avail_w / max_line_w, 0.25, 1)`。
5. **逐字变换（hw）**：
   - (a) TPS 薄板样条扭曲：`vec_intensity` 控制位移幅度；
   - (b) 绕字形 bbox 中心旋转 `U(-vec_angle, vec_angle)`；
   - (c) 各向异性随机：`k=max(0.2, vec_intensity/10)`，`wx~N(1,0.04k)`、`wy~N(1,0.03k)`、`shear~N(0,0.025k)`；
   - (d) 基线抖动 `dy_pt ~ clamp(N(0,0.45*vec_baseline), ±vec_baseline)`。
   - v4 合并大格：`RenderParams.for_merged_cell()` 在全局值上叠加 `MERGED_CELL_BOOSTS`（`vec_angle +3`、`vec_baseline +1.5`、`cell_jitter +10`，默认 → 4 / 2.5 / 45；对应项为 0 保持 0）。
6. **真实墨迹适配（5.4）**：对全部轮廓取 bbox：
   - 超出 `W-2*m_x` 或 `H-2*m_y` 则整体等比缩小（v3 最终 `m_x=2.2pt` 左右、`m_y=1.6pt` 上下，避免笔迹贴线）；
   - `ink_height_ratio<1` 时把目标墨迹高度限制为 `H*ratio`（矮字最多放大 1.25 倍；最终 1.0 不启用）；
   - 再按 `ha`（left/center/right，`general` 时数字→right、文本→left）与 `va`（top/center/bottom）把 bbox 对齐进格内并夹在安全边距内。
7. **格内浮动（5.5）**：`cell_jitter` → 整格轮廓随机平移 `dx∈[-want_x,want_x]`、`dy∈[-want_y,want_y]`，`want_x=0.30*W*jit/100`、`want_y=0.36*H*jit/100`，再按墨迹 bbox 与安全边距夹紧，所以不会移出格子。
8. **栅格化 + 加粗/腐蚀/大格处理**：`rasterize_contours(..., ss=4, dilate_px=bold_px)` 自写 nonzero 扫描线（逐行求交 + 环绕数）得到 4x 超采样蒙版；
   `dilate_px > 0` 圆盘膨胀 `_dilate_disk(buf, k)`，`dilate_px < 0` 圆盘腐蚀 `_erode_disk(buf, k)`（`k = round(|dilate_px|*ss)`，0.25px 一档），先于 4x 降采样，边缘仍抗锯齿；
   `bold_px = vec_bold/100 * 0.5 * dpi_scale`（渲染 4px/pt，每 100 两侧各 2px；v3 最终 `vec_bold=0` 不加粗）。
   - `thin_px = base_thin + max(0, row_factor-1)*thin_factor`；>0 时再用 `dilate_px = bold_px - thin_px` 栅格化一份，按 `thin_mix` 混合两份 alpha（连续调粗细；最终 `thin_factor=base_thin=0` 不腐蚀）。
   - 仅大行高格（`row_factor > 1.01`）：`big_ink_lighten` 把墨色 RGB 向白混、`big_edge_cut/big_edge_gain` 对 alpha 做 `clip((a-cut)/(1-cut)*gain,0,1)` 收细硬边、`big_ink_alpha` 乘透明度；v3/v4 最终均为中性（纯黑实边、不透明）。
   再降到 `(H,W)` 得 alpha，合成 `font_rgb` 的 RGBA 图像。v4 的 `hw_excel` 固定传 `font_rgb=(0,0,0)`，不再读取 `cell.Font.Color`（标红只作标记）。加粗/腐蚀不参与 5.4/5.5 的墨迹 bbox 计算；安全边距（左右 2.2pt、上下 1.6pt）留量足够，0–100 都不会出格（单测 `BoldTest` / `FinalCalibrationTest` 覆盖）。
9. 返回 `(PIL.Image, 已重绘字数 converted, 总字符数 total_chars)`。

字形轮廓来自 TrueType（`fontTools`）：`FontRec.outline(ch)` 缓存 `(N,2)` 折线；坐标 y 向上，渲染时翻转。

## 2. 个人手写体度量（assets/fonts/MyHand-Regular-v2.ttf）

- UPEM 1000；`hhea ascent=800, descent=-200`；1 扫描像素 = 12 单位（300dpi 原稿数字高约 57px ≈ 700 units）。
- 覆盖字符：`0-9 . - / ~`（约 0.25–0.77em 高，`0` 是小圆圈，`~` 取自规范值列“79~58”）。
- 笔画粗细比（2×距离变换中位数 / 字高）：原稿 0.062–0.078；字体 `thresh=95` 渲染后约 0.06–0.09；`thresh=140` 只有 0.04，偏细。
- **v2 标定（2026-12-23 09:30，已被 v3 取代）**：`vec_bold` 整体加粗 + `vec_scale=160`，300dpi 下笔画 3.96px；实际打印仍偏大偏粗，后改回细笔。
- **v4 最终行为（2026-12-24 用户确认，字形沿用 v3）**：所有生成笔迹强制纯黑（忽略单元格字体色）；合并单元格自动用 `for_merged_cell()` 增强随机上下波动/倾斜（默认 `vec_angle 1→4`、`vec_baseline 1→2.5`、`cell_jitter 35→45`，0 值保持关闭）。`hw_excel.collect_jobs` 标记 `j.merged`。
- **v3 最终标定（2026-12-23 17:30，用户确认「字形可以了」）**：不用 MyHand，改 **C9~C16 八款** + 细笔小字：`vec_scale=150, vec_bold=0, global_scale=0.78, thin_factor=0, base_thin=0, big_* 中性`。
  对照本人手写原稿（180dpi）：小格字高 31px（手写 30px，占行高 47px 的 64%）、大格 43px（手写 43px，占 68px 的 63%）；上下大格统一后 TOP 35 / BOT_loss 34 / BOT_rate 34 / BOT_total 35px；大小格笔画宽度一致（≈2.0px@180dpi）、纯黑实边不发虚。
- 显示名（nameID 4）：`我的手写体 Regular`，文件名 `MyHand-Regular-v2.ttf`。
- 可选混用的旧字体 C9~C16：数字字高约 0.88–0.98em、步进约 0.50–0.63em；与手写体（0.68em / 0.35em）混用时，
  归一化系数 `k≈0.69–0.77` 把它们缩到与手写体同高，字距与笔画粗细同步等比变化。

## 3. 配置与文件位置

| 文件 | 用途 |
|---|---|
| `%APPDATA%\TPS_Pro_v10\config.ini` | 原版 HandyWrite 配置；`font_dirs=@Variant(...)` 是 Qt 编码的 QStringList；本机指向 `D:\front\new`；只读解析（`_parse_qvariant_string_list`） |
| `%APPDATA%\TPS_Pro_v10\handywrite_excel.json` | 本工具配置：`{"settings": {...15 个参数..., "cell_jitter": 35}, "fonts": ["C9-Regular.ttf", ..., "C16-Regular.ttf"], "settings_v": 4}`（默认 C9~C16 八款混用；只写一款则单字体渲染、不做归一化；`settings_v < 4` 的旧渲染参数加载时忽略） |
| `%APPDATA%\TPS_Pro_v10\default.tps` | 原版 HandyWrite 的 JSON：`settings`（含 `vec_*`）与 `fonts`；我们也同步写入，改了默认值两处都要改 |
| `D:\front\new\` | 字体扫描目录：`MyHand-Regular-v2.ttf` + `C9~C16-Regular.ttf`（可选混用）。`FontLibrary.scan` 递归扫子目录，备份不要放这里 |
| `D:\front\_old_fonts_disabled\` | 仅剩旧细体 `MyHand-Regular.ttf.old` 备份；`setup_env.py --fonts myhand --move-old-fonts` 才会把非 MyHand 字体移到这里（默认 `--fonts all` 混用模式不移动） |
| `D:\front\HandyWriteExcel.exe` | GUI 成品（= `dist\HandyWriteExcel.exe`） |

`RenderParams.from_settings(settings)`：读取 `DEFAULT_VEC_SETTINGS` 全部 15 个键（`vec_*`、`global_scale`、`ink_height_ratio`、`thin_*`/`base_thin`、`big_*`）+ `cell_jitter`，逐项按 `VEC_RANGES` 夹紧，缺省取 `DEFAULT_VEC_SETTINGS` / `DEFAULT_CELL_JITTER=35`。

## 4. COM 注入（scripts/hw_excel.py）

- `connect_spreadsheet()`：依次 `GetActiveObject('Excel.Application', 'KET.Application', 'Ket.Application', 'ET.Application', 'KWPS.Application')`，返回能读 `Workbooks.Count` 的实例（WPS 表格 12.x 走 `Excel.Application`）。
- `collect_jobs(app)`：
  - 取 `app.Selection`，遍历 `Areas` 与 `UsedRange` 取交集；
  - 上限扫描 30000 格；
  - 用 `cell.MergeCells` + `MergeArea`，按 `Row/Column` 与当前格比较，只处理合并区左上角，并标记 `j.merged = True`（供大格增强）；**v4 不读取 `Font.Color`，固定 `j.rgb=(0,0,0)`（纯黑）**；
  - 跳过空串；不满足 `hc.has_convertible_chars(text, active_fonts)` 的计入 `skipped_nochar`；
  - 读取 `Font.Name/Size`、`HorizontalAlignment`（1 general / -4131 left / -4108 center / -4152 right）、`VerticalAlignment`（-4160 top / -4107 bottom）、`WrapText`（现在被忽略）、`IndentLevel`、`ref.Left/Top/Width/Height`（pt）。
- `process_selection(app, lib, active_fonts, params, progress_cb)`：逐格按坐标派生 seed，合并格再 `cell_params.for_merged_cell()`；逐格渲染 → 存临时 PNG → `ws.Shapes.AddPicture(png, False, True, left, top, width, height)` → `LockAspectRatio=0` → 重设 `Left/Top/Width/Height` → `Placement=1`（xlMoveAndSize）→ `Name='HW_<addr>'` → `ClearContents()`；失败记入 `errors`，临时 PNG 删除。
- 返回值 `stats = {cells, chars, skipped_empty, skipped_nochar, errors, scanned, cells_total, seconds}`。

## 5. 重建与打包

- 渲染/注入源码工程目录：`D:\WORKBUDDY\data\2026-12-22-15-55-36\HandyWriteExcel\`（含 dist、demo、fonts、使用说明.md）。
- 打包命令见 SKILL.md。PyInstaller 使用 `/d/Python/Python312/python.exe`（含 tkinter），单文件约 33.4MB，产物在 `dist\HandyWriteExcel.exe`。
- GUI 参数：`hw_gui.py` 的 `SLIDER_DEFS`、`AppState.load/save_config/active_font_recs`。字体选择逻辑：`AppState.load` 按配置里的 `fonts` 加载全部已勾选字体；`save_config` 保存全部勾选；`FontManagerDialog._ok` 保留全部勾选；`active_font_recs` 返回全部。`AppState` 启动不创建窗口，可在无显示环境下单独实例化调试。
- 改了 `hw_core.py`/`hw_excel.py`/`hw_gui.py` 后，把 `scripts/` 里的副本与工程目录同步，并重打包 exe 更新 `assets/HandyWriteExcel.exe` 与 `D:\front\HandyWriteExcel.exe`。

## 6. 验证脚本模板（WPS）

```python
import win32com.client as w, os
app = w.GetActiveObject('Excel.Application')     # WPS 表格
wb = app.Workbooks.Add(); ws = wb.Worksheets(1)
ws.Columns('B:K').ColumnWidth = 5.6              # ≈37.5pt 窄列
ws.Range('B2:K15').Font.Name = '宋体'; ws.Range('B2:K15').Font.Size = 10.5
ws.Range('B2:K15').HorizontalAlignment = -4108
ws.Range('B2:K15').WrapText = True               # 故意开启，验证仍单行
for r in range(2, 16): ws.Rows(r).RowHeight = 19.5
# ... 填数据，选中 B2:K15，运行 inject_selection.py，保存并导出 PDF：
wb.ExportAsFixedFormat(0, out_pdf)
```

导出后 `pymupdf` 以 300dpi 渲染，检查：行高约 78–82px（19.5pt）时手写数字墨迹高约 48–52px（≈60%）、无内容越线/被裁、每格单行。
多字体混用时另检查各字高度是否一致（归一化后约 0.68–0.78em），不再出现 0.9em 旧字体把字顶满行高的情况。

## 7. 最终版（v4，2026-12-24；字形沿用 v3 2026-12-23 17:30）参数与默认值

`DEFAULT_VEC_SETTINGS` = `{vec_intensity:6, vec_scale:150, vec_angle:1, vec_baseline:1, vec_spacing:0, vec_bold:0, global_scale:0.78, ink_height_ratio:1.0, thin_factor:0.0, base_thin:0.0, thin_mix:1.0, big_ink_lighten:0.0, big_ink_alpha:1.0, big_edge_cut:0.0, big_edge_gain:1.0}`；
`DEFAULT_CELL_JITTER = 35`；`SETTINGS_VERSION = 4`；`MERGED_CELL_BOOSTS = {vec_angle:3.0, vec_baseline:1.5, cell_jitter:10.0}`（合并大格生效后默认 4 / 2.5 / 45）；`DEFAULT_FONT_FILES = C9~C16-Regular.ttf`（`pick_default_fonts()` 默认选它们，没有 C 字体才退回其它）。
GUI：`SLIDER_DEFS` 7 个整数滑块（扭曲/视觉缩放/加粗/角度/基线/间距/格内浮动）+ `PERCENT_SLIDERS` 一个百分比滑块「字号缩放 %」（40~130，对应 `global_scale` 0.40~1.30，默认 78）；
其余高级参数（`ink_height_ratio / thin_factor / base_thin / thin_mix / big_*`）不显示在界面，可写进 `handywrite_excel.json` 的 `settings`（GUI 加载/保存时按 `VEC_RANGES` 夹紧并原样保留）。
`hw_gui.py`/`setup_env.py`/`inject_selection.py` 默认参数均直接取自 `hc.DEFAULT_VEC_SETTINGS`。
