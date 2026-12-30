# 从手写扫描件重建个人手写字体

适用：换了一个人的笔迹，或想调整字形/粗细时。当前默认字体由 `assets/handwriting_source/page1_0_Img1.jpg` 生成（第 1 页真实手写，300dpi 2480×3508）。

## 输入

- 扫描件：`HW_PAGE`（默认 `assets/handwriting_source/page1_0_Img1.jpg`），灰度或彩色均可，300dpi。
- 去表格线掩码：`HW_CLEAN`（默认 `assets/handwriting_source/clean.png`）。做法：二值化 `gray<150` →
  形态学开运算提取长横/长竖线并膨胀 → `ink & ~lines`，保存为 0/255 PNG。
- 每个字形的样本框：`EXEMPLARS` 字典，格式 `'字符': (x, y, w, h, baseline_y)`，坐标在 clean 掩码坐标系（像素）。
  要求：框内只含该字形墨迹（尽量挑干净、无断笔、无表格线粘连的样本）；`baseline_y` 是该行的基线像素 y 坐标。

当前 13 个字符的框（可在 `scripts/build_font.py` 查看/修改）：

`0 1 2 3 4 5 6 7 8 9 . - / ~`，其中 `~` 取自规范值列“79~58”的波浪号 `(2154,1654,21,12,1682)`。

## 步骤

1. 准备扫描件和 clean 掩码；若换人，先按上面方法生成新的 clean.png，并在图上量取各字符框（可用 OpenCV 连通域 + 可视化网格挑选）。
2. 修改 `scripts/build_font.py` 顶部的 `PAGE/CLEAN` 路径（或设环境变量 `HW_PAGE`、`HW_CLEAN`）、`EXEMPLARS`、`ADV_GAP_PX`（步进 = 墨迹宽 + 自然间隙，单位像素）。
3. 关键参数：
   - `PX_TO_UNITS = 12.0`：1 扫描像素 = 12 字体单位（UPEM=1000），使 57px 高的原稿数字 ≈ 684 units；
   - `extract_contours(..., thresh=95)`：在 6× 三次插值放大的墨迹强度 `255-gray` 上取 `>= thresh` 的边界；
     **thresh 越小笔画越粗**。原稿笔画/字高≈0.062–0.078；thresh=95 渲染后≈0.06–0.09（匹配）；thresh=140 只有≈0.04（偏细）。
4. 生成字体：

   ```bash
   # 依赖 opencv-python-headless + fonttools + numpy（用装有 cv2 的 python，本机为 `python`）
   python <skill>/scripts/build_font.py
   # 输出默认 assets/fonts/MyHand-Regular-v2.ttf（也可用 HW_FONT_OUT 指定）
   ```

   注：TTF 的 head.modified 时间戳每次不同，所以重建后文件哈希会变、大小与字形一致，属正常。

   脚本处理：亚像素轮廓 → 弧长重采样 1.1px → Catmull-Rom 闭合样条转二次贝塞尔（`Cu2QuPen`，max_err=2.0）→
   TrueType 方向修正（外轮廓顺时针/孔洞逆时针）→ `FontBuilder` 写 UPEM 1000、ascent 800、descent -200、
   name/fullName=“我的手写体 Regular”、OS/2 weight 400、cmap 含 `space` 与各字形。
5. 安装并生效：

   ```bash
   # 先用任务管理器/命令结束占用字体的程序：HandyWriteExcel.exe 等
   python <skill>/scripts/setup_env.py          # 或手动复制到 D:\front\new\MyHand-Regular-v2.ttf
   ```

   注意：`D:\front\new` 里只放这一款手写体；旧通用字体放 `D:\front\_old_fonts_disabled`（在扫描目录之外）。
6. 验证：
   - `python -c "import sys; sys.path.insert(0,'scripts'); import hw_core as hc; lib=hc.FontLibrary(); lib.scan(hc.load_config_ini_font_dirs()); rec=lib.get_rec('MyHand-Regular-v2.ttf'); print(rec.has_char('~'), [round(rec.advance(c),1) for c in '0123'])"`
   - 用 WPS 窄列表实测注入并导出 PDF（见 `references/architecture.md` 第 6 节）；
   - 对比原稿：字高约占行高 60%（默认 vec_scale=140）、笔画细而均匀、单行不出格。
7. 若更换了字形集合（比如还要加 `:` `%` `,`），在 `EXEMPLARS`、`GLYPH_NAMES`、`ADV_GAP_PX`、`chars` 中同步添加后重跑。

## 常见问题

- **字形带进表格线**：样本框离表格线太近。先确认 clean 掩码已去掉线，或把框缩小到墨迹 bbox 内缩 1–2px。
- **断笔/少笔画**：样本原图笔画太淡或阈值太高。降低 thresh 或换一个更清晰的样本。
- **孔洞被填实**（如 0/6/8/9 的孔没了）：`cv2.findContours` 用 `RETR_CCOMP` 已保留孔洞；检查样本框是否切到了别的笔画导致层次异常。
- **方向错乱（字形发黑/自交）**：`build_font.py` 已按 signed_area 修正外轮廓/孔洞方向；若手改轮廓代码需保持 TrueType 方向约定。
- **找不到字体/覆盖失败**：进程占用。`taskkill //IM HandyWriteExcel.exe //F` 后重试；文件名必须为 `MyHand-Regular-v2.ttf` 或同步改配置。
