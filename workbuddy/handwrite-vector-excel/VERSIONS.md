# VERSIONS.md — 版本清单（2026-12-24 10:10 v1.7 v4 纯黑+大格增强版）

每次重新打包后按本清单核对三处副本，md5 不一致即为未同步。

## 成品 exe

| 项 | 值 |
|---|---|
| 版本标记 | v1.7-v4-black-merged（2026-12-24：输出固定纯黑，标红只作标记；合并大格自动叠加 `vec_angle+3 / vec_baseline+1.5 / cell_jitter+10` → 默认 4 / 2.5 / 45；字形沿用 v1.6/v3：C9~C16 + `vec_scale=150 / vec_bold=0 / global_scale=0.78`，`SETTINGS_VERSION=4`，GUI 说明文案更新） |
| 大小 | 33,510,391 B |
| md5 | `90d5d785fa73e1a69b54cdf31f579ba1` |

三处副本必须同为上述 md5：

1. `D:/WORKBUDDY/data/2026-12-22-15-55-36/HandyWriteExcel/dist/HandyWriteExcel.exe`（本次由 `dist9` 复制）
2. `D:/front/HandyWriteExcel.exe`
3. `C:/Users/hd/.workbuddy/skills/handwrite-vector-excel/assets/HandyWriteExcel.exe`

## 脚本（工程目录 与 skill\scripts 两处一致）

| 文件 | md5 |
|---|---|
| `hw_core.py` | `bc0cc065df9c61f69c337778ace3a087`（`SETTINGS_VERSION=4`、`MERGED_CELL_BOOSTS`、`RenderParams.clone(**overrides)`、`for_merged_cell()`） |
| `hw_excel.py` | `a23c2d13a0d4dd98a8844886205b288e`（固定 `j.rgb=(0,0,0)` 纯黑；标记 `j.merged`；合并格调用 `for_merged_cell()`；`cell_jitter/ink_height_ratio` 取增强后的 `cell_params`） |
| `hw_gui.py` | `412e47d3f1706a97440ab6925d084ae0`（说明文案注明输出纯黑 + 合并大格自动增强；滑块仍为 7+1 个） |
| `inject_selection.py`（仅 skill） | `0e5bcd59859250e17cfdda6292fa7492` |
| `setup_env.py`（仅 skill） | `1f14dbe78ef304f56669bfc294ced017`（注释更新为 v4；默认仍写 C9~C16 + `settings_v: 4`） |
| `build_font.py`（仅 skill） | `2f08e84f4c8882fc4492445026f2c8ba`（本轮未改） |

## 测试与文档

| 文件 | 说明 / md5 |
|---|---|
| `tests/test_regression.py` | 32 项回归测试（新增 `BlackAndMergedCellTest`；`DefaultsTest` 增加合并大格增强 4/2.5/45、0 值保持关闭、范围夹紧；版本断言改 4）md5 `48ab87c81b32e60817bb5ebdce8c5f7a` |
| `SKILL.md` | 补充 v4 最终行为：纯黑输出、合并大格自动增强、`settings_v: 4`、排障与 32 项测试，md5 `9cfcf1db5277cf5c7644f74311f4326d` |
| `references/usage.md` | 说明 v4 自动规则、纯黑输出、旧配置迁移与最终标定记录，md5 `c072cb709f93490f94460f0283adf6be` |
| `references/architecture.md` | 管线补充 `for_merged_cell`/`MERGED_CELL_BOOSTS`、`collect_jobs` 标记 `merged`、固定黑 RGB、配置 v4，md5 `9b9925de58fe7fa4bdf893e5431c0a01` |
| `使用说明.md`（工程目录） | 更新 v4 说明并追加 2026-12-24 记录，md5 `f10876e01c79859a9c4c52faa1a0d48c` |
| 字体 `assets/fonts/MyHand-Regular-v2.ttf` | md5 `1483ab9b106bd0a098d4acc4145a3e17`（本轮未改动） |

## 本轮变更（2026-12-24，v1.7 / v4）

**需求**：`CJL262400001.xlsx` 标红格转手写体，用户要求 ①上下大格子的字加一点随机上下波动和倾斜，更像本人写的；②把所有的字改成黑色；确认效果后要求“把这个设置更新到 skill 和软件，以后按这个来”。

**合入的 v4 行为**
- **纯黑输出**：`hw_excel.collect_jobs` 不再读取 `cell.Font.Color`，固定 `j.rgb=(0,0,0)`；`render_cell_image` 的兜底汉字同样纯黑。标红等字体颜色只作为目标格标记，结果一律黑色。
- **合并大格自动增强**：`collect_jobs` 对 `cell.MergeCells` 的锚点标记 `j.merged=True`；`process_selection` 对合并格调用 `RenderParams.for_merged_cell()`，在全局值上叠加 `MERGED_CELL_BOOSTS = {vec_angle:3.0, vec_baseline:1.5, cell_jitter:10.0}`。默认 `1/1/35 → 4/2.5/45`（逐字随机倾斜 ±4°、逐字上下波动、整格随机偏移）；对应项为 0 时保持关闭，自定义值按 `VEC_RANGES` 夹紧。
- **参数与配置**：全局默认不变（沿用 v3）；`RenderParams.clone(seed=None, **overrides)`；`process_selection` 的 `cell_jitter/ink_height_ratio` 改用 `cell_params`；`SETTINGS_VERSION=4`，旧配置（`<4`）加载忽略旧渲染参数、沿用默认字体勾选，保存写 `settings_v: 4`；`setup_env.py` 默认配置已写入 `settings_v: 4`。
- **GUI**：界面说明新增“输出一律纯黑（标红等只用于标记目标格）；合并大格自动增强随机上下波动与倾斜”；滑块默认值不变（扭曲 6、视觉缩放 150、加粗 0、角度 1、基线 1、间距 0、格内浮动 35、字号缩放 78%）。
- **文档**：`SKILL.md`、`references/usage.md`、`references/architecture.md`、工程 `使用说明.md` 与 `VERSIONS.md` 同步 v4。
- **验证**：对 `CJL262400001.xlsx` 的 145 个标红格（130 小格 + 15 合并大格）用新默认（seed=20261224）重新注入：145 格 / 554 字 / 0 错误；145 张 PNG 与用户确认的 `CJL262400001_手写.xlsx` 像素级 md5 集合完全一致（145/145），全部像素 RGB=(0,0,0)；非红格内容、合并区域、行高列宽未变；原文件未改动。回归测试：skill 32 项通过（1 skip）、工程 32 项通过（3 skip）；新 exe 启动截图确认界面说明与滑块默认值。

## 上一版（2026-12-23 17:30 v1.6，最终标定版，已被 v1.7 取代）

**需求**：用户确认下午调参的「大格统一版」字形「可以了」，要求把最后一版（skill 里 14:11 / 17:22 的引擎改动 + 最终配置）合入 skill 与软件（工程源码、exe、文档、分发包）。

**合入的最终标定（v3，`SETTINGS_VERSION = 3`）**
- 默认参数：`vec_intensity=6, vec_scale=150, vec_angle=1, vec_baseline=1, vec_spacing=0, vec_bold=0, global_scale=0.78, ink_height_ratio=1.0, thin_factor=0.0, base_thin=0.0, thin_mix=1.0, big_ink_lighten=0.0, big_ink_alpha=1.0, big_edge_cut=0.0, big_edge_gain=1.0, cell_jitter=35`；默认字体 `C9~C16` 八款（`DEFAULT_FONT_FILES` / `pick_default_fonts`，不含 MyHand）。
- `hw_core.py`：新增 `global_scale`（全局字号缩放 0.4–1.3）、`ink_height_ratio`（0.3–1.0）、`thin_factor` / `base_thin` / `thin_mix`（大格腐蚀变细，`rasterize_contours(dilate_px<0)` → `_erode_disk` 圆盘腐蚀，`thin_mix` 连续混合）、`big_ink_lighten` / `big_ink_alpha` / `big_edge_cut` / `big_edge_gain`（仅大行高格：淡墨/透明/硬边收细）；`row_factor` 按行高分三段（>=26pt→1.10、22~26pt→1.24、其余 `clamp(1+(h/18.95-1)*0.90, 0.90, 1.70)`）；空格 0.52em；安全边距 2.2pt / 1.6pt；`compute_char_norms` 保留但停用（仅整字体归一化）。
- `hw_excel.py`：`render_cell_image` 调用透传 `ink_height_ratio`。
- `hw_gui.py`：新增百分比滑块「字号缩放 %」（40–130，默认 78）；配置加载/保存保留全部 15 个参数（浮点不取整、按 `VEC_RANGES` 夹紧）；旧配置（`settings_v < 3`，含 v2 的 160/加粗22）加载时忽略旧渲染参数、改用 v3 默认值（字体勾选保留），保存写 `settings_v: 3`；默认字体选择改用 `pick_default_fonts`。
- `setup_env.py`：默认 `--fonts all` 只写 C9~C16（不含 MyHand；没有 C 字体才退回全部），仅 `--fonts myhand` 才安装/写 MyHand 并支持 `--move-old-fonts`。
- `inject_selection.py`：默认参数取 `DEFAULT_VEC_SETTINGS`，字体回退改用 `pick_default_fonts`。

**验收数据**（本人手写原稿，180dpi；skill 工作区 `D:\WORKBUDDY\data\2026-12-23-09-48-04` 的最终样张 `珊\CJL262400001_大格统一版.pdf`）
- 小格字高中位数 31px（手写 30px，占行高 47px 的 64%）；大格 43px（手写 43px，占 68px 的 63%）；
- 上下大格统一后 TOP 35 / BOT_loss 34 / BOT_rate 34 / BOT_total 35px；大小格笔画宽度一致（≈2.0px@180dpi），纯黑实边不发虚。

**验证（本轮）**
- 回归测试：skill 目录 31 项通过（1 项 GUI 源码检查在 skill 目录 skip）；工程目录 31 项通过（3 项 setup_env 专项在工程目录 skip，skill 目录已覆盖）。
- 默认参数与最终配置逐像素一致：`RenderParams()` 与 `RenderParams.from_settings(最终 handywrite_excel.json)` 对 `340.1`（18.95pt 行）、`6659.5`（27pt 行）、`6.7`（24pt 行）渲染结果 `np.array_equal=True`。
- 新 exe 启动截图确认界面显示：扭曲 6、视觉缩放 150、加粗 0、字号缩放 78%、已勾选 8 款（C9~C16）；在隐藏 Excel 独立实例中用工程新默认参数对桌面原表 `CJL262400001.xlsx` 的副本注入 `B8:I10,B11:K11,B13:K26,B29:I31`：145 格 / 554 字 / 0 错误 / 10.3 s，形状 145，导出 PDF 目视正常。

## 上一版（2026-12-23 09:30 v1.5，已被 v1.6 取代）

exe 33,504,474 B，md5 `95defca20e1c6583d3821b62e5cf5487`：vec_scale 160 + vec_bold 22 加粗标定（打印对照后判定偏大偏粗，已改回细笔，详见 `使用说明.md` 09:30 补充）。

## 上一版（2026-12-23 08:55 v1.4-fix，已被取代）

exe 33,503,588 B，md5 `3587b91c5836c087474d2b21ab363a53`。含：合并单元格图片名 `HW_<左上>_<右下>` 前缀匹配替换、多 WPS 窗口 `assert_foreground_target` 防连错、重复注入替代文字 `HWE1|` 取回原文字重绘（详见 `使用说明.md` 08:20 / 08:55 补充）。

## 复现命令

```bash
python -m unittest discover -s tests -v            # 在工程目录 / skill 根目录运行
python scripts/inject_selection.py --dry-run       # 预览选区（含 skipped_image / replaced）
python scripts/inject_selection.py                 # 按最终默认参数注入
python scripts/inject_selection.py --scale 150 --bold 0 --intensity 6 --jitter 35   # 显式指定（与默认一致）
```

## 分发包

| 项 | 值 |
|---|---|
| `..\dist\handwrite-vector-excel.zip` | 34,009,xxx B（由 skill 目录重新打包，内含本清单 v1.7、v1.7 exe 与 v4 脚本；最终大小/md5 见交付说明） |
