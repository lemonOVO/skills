# -*- coding: utf-8 -*-
"""
hw_excel.py — 把 HandyWrite 矢量重绘注入到 Excel / WPS 表格（ET）选中的单元格里。

流程（逐单元格）：
  1. 读取选区（支持多区域、合并单元格，自动与 UsedRange 取交集，空单元格直接跳过）
  2. 若文字里含有字体库可绘制的字符（如数字），把整格文字渲染成透明 PNG：
       可绘制字符 -> 矢量重绘（随机字体 + 扭曲 + 旋转/缩放）
       其余字符   -> 用单元格原字体原样绘制（汉字不会丢）
  3. 先插入图片并锚定到单元格，再清空单元格文字（失败时不会破坏原文字）
"""

import os
import io
import re
import json
import time
import base64
import datetime

import pythoncom
import pywintypes

try:
    import win32com.client as win32
except Exception:  # pragma: no cover
    win32 = None

import hw_core as hc


PROGIDS = ('Excel.Application', 'KET.Application', 'Ket.Application', 'ET.Application', 'KWPS.Application')

# 对齐常量
XL_GENERAL = 1
XL_LEFT = -4131
XL_CENTER = -4108
XL_RIGHT = -4152
XL_TOP = -4160
XL_BOTTOM = -4107

MAX_SCAN_CELLS = 30000
MAX_PROCESS_CELLS = 2000

# 生成的图片形状名前缀（HW_<单元格地址>，如 HW_B13）；形状 AlternativeText 里记录原文字，
# 便于对同一选区重复执行时取回原文字重新绘制，而不是把已转换的格子当成空单元格。
SHAPE_PREFIX = 'HW_'
ALT_PREFIX = 'HWE1|'


def encode_shape_text(text, is_num):
    """把单元格原文字压进形状的替代文字（前缀 + base64 JSON）。"""
    payload = json.dumps({'t': str(text), 'n': bool(is_num)}, ensure_ascii=False,
                         separators=(',', ':')).encode('utf-8')
    return ALT_PREFIX + base64.urlsafe_b64encode(payload).decode('ascii')


def find_hw_shape(shapes_by_name, key):
    """按单元格地址找已生成的 HW_ 图片；兼容合并单元格（形状名 HW_<左上地址>_<右下地址>）。"""
    if not key:
        return None
    sh = shapes_by_name.get(SHAPE_PREFIX + key)
    if sh is not None:
        return sh
    pref = SHAPE_PREFIX + key + '_'
    cands = [v for k, v in shapes_by_name.items() if k.startswith(pref)]
    if len(cands) == 1:
        return cands[0]
    return None


def decode_shape_text(shape):
    """从 HW_ 形状的替代文字还原 (text, is_num)；旧版图片/无记录返回 None。"""
    try:
        alt = str(shape.AlternativeText or '')
    except Exception:
        return None
    if not alt.startswith(ALT_PREFIX):
        return None
    try:
        body = alt[len(ALT_PREFIX):].encode('ascii')
        body += b'=' * (-len(body) % 4)
        obj = json.loads(base64.urlsafe_b64decode(body).decode('utf-8'))
        text = obj.get('t', None)
        if text is None:
            return None
        return str(text), bool(obj.get('n', False))
    except Exception:
        return None


class SpreadsheetError(Exception):
    pass


def connect_spreadsheet():
    """连接当前正在运行的 Excel / WPS 表格（只附着，不新开进程）。返回 (app, progid)"""
    if win32 is None:
        raise SpreadsheetError('未安装 pywin32，无法连接 Excel / WPS。')
    pythoncom.CoInitialize()
    last = None
    for pid in PROGIDS:
        try:
            app = win32.GetActiveObject(pid)
        except Exception as e:
            last = e
            continue
        try:
            n = app.Workbooks.Count
            # 确认是表格类应用（ET/KET 等）
            ver = app.Version
            return app, pid
        except Exception as e:
            last = e
            continue
    raise SpreadsheetError(
        '未能连接到正在运行的 Excel / WPS 表格。\n\n'
        '请先打开 Excel 或 WPS 表格并加载文档，再用鼠标选中要处理的单元格/区域，然后重试。\n'
        '（本程序只附加到已运行的表格窗口，不会自己新建空白文档）')


def _top_spreadsheet_window_title():
    """按 Z 序找最靠前的可见表格窗口（Excel/WPS 的 XLMAIN 窗口）的标题；找不到返回 None。"""
    try:
        import win32gui
    except Exception:
        return None
    found = []
    try:
        h = win32gui.GetTopWindow(0)
        while h:
            try:
                if win32gui.IsWindowVisible(h) and win32gui.GetClassName(h) == 'XLMAIN':
                    t = win32gui.GetWindowText(h)
                    if t:
                        found.append(t)
                        break
            except Exception:
                pass
            h = win32gui.GetWindow(h, 2)  # GW_HWNDNEXT
    except Exception:
        return None
    return found[0] if found else None


def _clean_window_title(title):
    """去掉窗口标题末尾的「 - WPS Office」「 - WPS 表格」「 - Excel」等后缀。"""
    t = re.sub(r'\s*-\s*(WPS Office|WPS 表格|WPS盘|WPS|Excel).*$', '', str(title)).strip()
    return t


def assert_foreground_target(app):
    """防止连错窗口：同时开多个 WPS 窗口时，COM 只会连到其中一个实例。

    比较「Z 序最靠前的表格窗口标题」与 COM 实例的 ActiveWorkbook.Name；
    不一致就报错提示，避免把另一个工作簿当成当前表格来注入。
    """
    title = _top_spreadsheet_window_title()
    if not title:
        return
    expect = _clean_window_title(title)
    try:
        act_name = str(app.ActiveWorkbook.Name)
    except Exception:
        act_name = ''
    if act_name and (expect == act_name or expect.startswith(act_name)):
        return
    if act_name:
        raise SpreadsheetError(
            '连接到的不是当前表格窗口。\n\n'
            '您正在查看：%s\n程序连接到：%s\n\n'
            '这通常是同时打开了多个 WPS 窗口（整合模式/多个表格窗口）导致的，程序只能连到其中一个实例。\n'
            '请关闭多余的 WPS 表格窗口，只保留要处理的这一个，然后再点「开始注入」。' % (expect or title, act_name))
    raise SpreadsheetError(
        '未能连接到当前打开的表格《%s》。\n\n'
        '可能是同时打开了多个 WPS 窗口，或该窗口处于 WPS 整合模式的其他实例中。\n'
        '请关闭多余的 WPS 窗口，只保留要处理的这一个表格后重试。' % (expect or title))


def _format_plain_number(v):
    try:
        if isinstance(v, bool):
            return 'TRUE' if v else 'FALSE'
        if isinstance(v, int):
            return str(v)
        if isinstance(v, float):
            if abs(v - round(v)) < 1e-9 and abs(v) < 1e15:
                return str(int(round(v)))
            return ('%.10g' % v)
        if isinstance(v, (datetime.datetime, datetime.date, pywintypes.TimeType if hasattr(pywintypes, 'TimeType') else datetime.date)):
            return v.strftime('%Y/%m/%d')
    except Exception:
        pass
    return None


def _cell_display_text(cell):
    """返回 (显示文字, 是否数字类)。空单元格返回 (None, False)。"""
    try:
        raw = cell.Value
    except Exception:
        return None, False
    if raw is None:
        return None, False
    if isinstance(raw, str):
        if raw.strip() == '':
            return None, False
        return raw, False
    # 数字 / 日期 / 布尔：优先用单元格的显示格式（Text），过窄显示 ### 时退回原始值
    disp = None
    try:
        disp = cell.Text
    except Exception:
        disp = None
    if (not disp) or ('#' in str(disp)):
        fmt = _format_plain_number(raw)
        if fmt is None:
            fmt = str(raw)
        disp = fmt
    return str(disp), True


class _Job(object):
    __slots__ = ('r', 'c', 'text', 'is_num', 'font', 'size', 'rgb', 'ha', 'va', 'wrap', 'indent',
                 'left', 'top', 'width', 'height', 'ref_addr', 'replace_shape', 'merged')

    def __init__(self):
        pass


def collect_jobs(app, status_cb=None, active_fonts=None):
    """扫描选区，返回 (ws, jobs, scanned, skipped_empty, skipped_nochar, skipped_image, too_big_msg)

    active_fonts: 参与判断「是否含可绘制字符」的字体列表；不传时沿用最近一次
    process_selection 设置的 _CURRENT_FONTS（供 --dry-run 等只读预览传入）。
    skipped_image: 选区里已是本工具的图片、但取不到原文字（旧版生成）的格子数。
    新版生成的 HW_ 图片会在 AlternativeText 里保存原文字，重复注入时自动取回并替换旧图。
    """
    fonts_use = list(active_fonts) if active_fonts is not None else _CURRENT_FONTS
    try:
        sel = app.Selection
    except Exception:
        raise SpreadsheetError('当前没有选中的单元格区域。')
    try:
        sel_addr = sel.Address
        sel_areas = sel.Areas
        n_areas = sel_areas.Count
    except Exception:
        raise SpreadsheetError('当前选中的不是单元格区域。\n请用鼠标框选要处理的单元格（或按住 Ctrl 多选区域）后再试。')

    try:
        ws = sel.Worksheet
    except Exception:
        ws = None
    if ws is None:
        try:
            ws = app.ActiveSheet
        except Exception:
            ws = None
    if ws is None:
        raise SpreadsheetError('无法获取当前工作表。')

    try:
        used = ws.UsedRange
        ur1 = int(used.Row)
        uc1 = int(used.Column)
        ur2 = ur1 + int(used.Rows.Count) - 1
        uc2 = uc1 + int(used.Columns.Count) - 1
    except Exception:
        ur1, uc1, ur2, uc2 = 1, 1, 1048576, 16384

    # 先统计选区实际与 UsedRange 的交集大小，防止整列选择时扫描百万行
    rects = []
    total_cells = 0
    for i in range(1, n_areas + 1):
        a = sel_areas.Item(i)
        r1, c1 = int(a.Row), int(a.Column)
        r2 = r1 + int(a.Rows.Count) - 1
        c2 = c1 + int(a.Columns.Count) - 1
        r1 = max(r1, ur1)
        c1 = max(c1, uc1)
        r2 = min(r2, ur2)
        c2 = min(c2, uc2)
        if r2 >= r1 and c2 >= c1:
            rects.append((r1, c1, r2, c2))
            total_cells += (r2 - r1 + 1) * (c2 - c1 + 1)
    if total_cells == 0:
        return ws, [], 0, 0, 0, None
    if total_cells > MAX_SCAN_CELLS:
        return ws, [], total_cells, 0, 0, (
            '选区过大（与已用区域相交的单元格约 %d 个，上限 %d 个）。\n请缩小选区后分批处理。' % (total_cells, MAX_SCAN_CELLS))

    # 工作表里已有的 HW_ 图片（重复注入场景）
    shapes_by_name = {}
    try:
        n_shapes = int(ws.Shapes.Count)
        for si in range(1, n_shapes + 1):
            try:
                sh = ws.Shapes.Item(si)
                nm = str(sh.Name)
            except Exception:
                continue
            if nm.startswith(SHAPE_PREFIX):
                shapes_by_name[nm] = sh
    except Exception:
        shapes_by_name = {}

    jobs = []
    scanned = 0
    skipped_empty = 0
    skipped_nochar = 0
    skipped_image = 0
    cells = ws.Cells
    for (r1, c1, r2, c2) in rects:
        for r in range(r1, r2 + 1):
            for c in range(c1, c2 + 1):
                scanned += 1
                if scanned % 500 == 0 and status_cb:
                    status_cb(0, 0, '正在扫描选区… %d / %d' % (scanned, total_cells))
                try:
                    cell = cells(r, c)
                    txt, is_num = _cell_display_text(cell)
                except Exception:
                    continue
                replace_name = None
                if txt is None:
                    # 文字已被上次注入的 HW_ 图片替代：尝试取回原文字，实现重复注入（重新生成）
                    key = None
                    try:
                        key = str(cell.Address).replace('$', '').replace(':', '_')
                    except Exception:
                        key = None
                    sh = find_hw_shape(shapes_by_name, key)
                    if sh is None:
                        skipped_empty += 1
                        continue
                    orig = decode_shape_text(sh)
                    if orig is None or not str(orig[0]).strip() or not hc.has_convertible_chars(orig[0], fonts_use):
                        skipped_image += 1
                        continue
                    txt, is_num = orig[0], orig[1]
                    # 记录旧图片真实名称（合并单元格的图片名为 HW_<左上>_<右下>）
                    try:
                        replace_name = str(sh.Name)
                    except Exception:
                        replace_name = SHAPE_PREFIX + key
                elif not hc.has_convertible_chars(txt, fonts_use):
                    skipped_nochar += 1
                    continue
                # 合并单元格：只处理左上角锚点；标记 merged 供「合并大格」自动增强波动/倾斜
                merged = False
                try:
                    if cell.MergeCells:
                        ref = cell.MergeArea
                        # 只处理合并区域左上角的锚点单元格
                        if int(ref.Row) != r or int(ref.Column) != c:
                            continue
                        merged = True
                    else:
                        ref = cell
                except Exception:
                    ref = cell
                j = _Job()
                j.r, j.c = r, c
                j.text = txt
                j.is_num = is_num
                j.ref_addr = str(ref.Address)
                j.replace_shape = replace_name
                try:
                    j.font = str(cell.Font.Name or '宋体')
                except Exception:
                    j.font = '宋体'
                try:
                    j.size = float(cell.Font.Size or 11.0)
                except Exception:
                    j.size = 11.0
                # 字体颜色不再决定笔迹颜色：标红等颜色只用于标记目标格，生成内容一律纯黑
                j.rgb = (0, 0, 0)
                j.merged = merged
                try:
                    ha = int(cell.HorizontalAlignment)
                except Exception:
                    ha = XL_GENERAL
                if ha == XL_LEFT:
                    j.ha = 'left'
                elif ha == XL_CENTER:
                    j.ha = 'center'
                elif ha == XL_RIGHT:
                    j.ha = 'right'
                else:
                    j.ha = 'general'
                try:
                    va = int(cell.VerticalAlignment)
                except Exception:
                    va = XL_CENTER
                if va == XL_TOP:
                    j.va = 'top'
                elif va == XL_BOTTOM:
                    j.va = 'bottom'
                else:
                    j.va = 'center'
                try:
                    j.wrap = bool(cell.WrapText)
                except Exception:
                    j.wrap = False
                try:
                    j.indent = int(cell.IndentLevel or 0)
                except Exception:
                    j.indent = 0
                try:
                    j.left = float(ref.Left)
                    j.top = float(ref.Top)
                    j.width = float(ref.Width)
                    j.height = float(ref.Height)
                except Exception:
                    continue
                if j.width <= 0 or j.height <= 0:
                    continue
                jobs.append(j)
    return ws, jobs, scanned, skipped_empty, skipped_nochar, skipped_image, None


_CURRENT_FONTS = []


def process_selection(app, font_lib, active_fonts, params, progress_cb=None):
    """执行注入。progress_cb(done, total, text) 可为 None。返回统计 dict"""
    global _CURRENT_FONTS
    _CURRENT_FONTS = active_fonts
    assert_foreground_target(app)
    t0 = time.time()
    stats = {'cells': 0, 'chars': 0, 'skipped_empty': 0, 'skipped_nochar': 0, 'skipped_image': 0,
             'replaced': 0, 'errors': [], 'scanned': 0}

    ws, jobs, scanned, sk_empty, sk_nochar, sk_image, err = collect_jobs(app, progress_cb, active_fonts=active_fonts)
    stats['scanned'] = scanned
    stats['skipped_empty'] = sk_empty
    stats['skipped_nochar'] = sk_nochar
    stats['skipped_image'] = sk_image
    if err:
        raise SpreadsheetError(err)
    stats['cells_total'] = len(jobs)
    if not jobs:
        return stats
    if len(jobs) > MAX_PROCESS_CELLS:
        raise SpreadsheetError('需要转换的单元格约 %d 个，超过单次上限 %d 个，请分批处理。' % (len(jobs), MAX_PROCESS_CELLS))

    old_su = None
    try:
        old_su = app.ScreenUpdating
        app.ScreenUpdating = False
    except Exception:
        old_su = None
    done = 0
    temp_files = []
    try:
        for j in jobs:
            png = None
            try:
                # 传入固定 seed 时按单元格位置派生独立随机流：同一张表重复注入结果逐像素一致，
                # 且某格失败/重试不影响其它格子的随机序列。
                cell_params = params
                if getattr(params, 'seed', None) is not None and hasattr(params, 'clone'):
                    cell_params = params.clone(seed=hc.derive_seed(params.seed, j.r, j.c))
                # 合并大格（如上下大格）自动增强随机上下波动 + 倾斜 + 格内浮动
                if getattr(j, 'merged', False) and hasattr(cell_params, 'for_merged_cell'):
                    cell_params = cell_params.for_merged_cell()
                img, conv, total = hc.render_cell_image(
                    j.text, font_lib, active_fonts, cell_params,
                    cell_w_pt=j.width, cell_h_pt=j.height,
                    font_name=j.font, font_size_pt=j.size, font_rgb=j.rgb,
                    h_align=j.ha, v_align=j.va, wrap=j.wrap, is_numeric=j.is_num,
                    indent_pt=8.0 * max(0, j.indent),
                    cell_jitter=getattr(cell_params, 'cell_jitter', 35.0),
                    ink_height_ratio=getattr(cell_params, 'ink_height_ratio', 1.0))
                png = hc.save_png_temp(img)
                temp_files.append(png)
                old_shape = None
                if getattr(j, 'replace_shape', None):
                    try:
                        old_shape = ws.Shapes.Item(j.replace_shape)
                    except Exception:
                        old_shape = None
                # 旧图先临时改名，防止新图同名冲突；新图成功后再删掉
                old_renamed = False
                if old_shape is not None:
                    try:
                        old_shape.Name = 'HWX_%d_%d' % (j.r, j.c)
                        old_renamed = True
                    except Exception:
                        old_renamed = False
                shape = None
                try:
                    shape = ws.Shapes.AddPicture(png, False, True, j.left, j.top, j.width, j.height)
                    try:
                        shape.LockAspectRatio = 0
                    except Exception:
                        pass
                    shape.Left = j.left
                    shape.Top = j.top
                    shape.Width = j.width
                    shape.Height = j.height
                    try:
                        shape.Placement = 1  # xlMoveAndSize：随单元格移动/缩放
                    except Exception:
                        pass
                    # 记录原文字：下次对同一选区重复注入时可取回重新生成
                    try:
                        alt = encode_shape_text(j.text, j.is_num)
                        if len(alt) <= 250:
                            shape.AlternativeText = alt
                    except Exception:
                        pass
                    # 图片锚定成功后再清空原文字（单元格为空时 ClearContents 也不会出错）
                    ws.Range(j.ref_addr).ClearContents()
                    if old_shape is not None:
                        try:
                            old_shape.Delete()
                        except Exception:
                            pass
                    try:
                        shape.Name = 'HW_' + str(j.ref_addr).replace('$', '').replace(':', '_')
                    except Exception:
                        pass
                    stats['cells'] += 1
                    stats['chars'] += conv
                    if old_shape is not None:
                        stats['replaced'] += 1
                except Exception:
                    # 失败回滚：删掉新图，恢复旧图名字
                    if shape is not None:
                        try:
                            shape.Delete()
                        except Exception:
                            pass
                    if old_shape is not None and old_renamed:
                        try:
                            old_shape.Name = j.replace_shape
                        except Exception:
                            pass
                    raise
            except Exception as e:
                stats['errors'].append('R%dC%d: %s' % (j.r, j.c, e))
            finally:
                if png and os.path.exists(png):
                    try:
                        os.remove(png)
                    except Exception:
                        pass
            done += 1
            if progress_cb:
                progress_cb(done, len(jobs), '已处理 %d / %d 个单元格…' % (done, len(jobs)))
    finally:
        try:
            if old_su is not None:
                app.ScreenUpdating = old_su
        except Exception:
            pass
        for p in temp_files:
            if os.path.exists(p):
                try:
                    os.remove(p)
                except Exception:
                    pass
    stats['seconds'] = round(time.time() - t0, 2)
    return stats
