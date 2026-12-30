# -*- coding: utf-8 -*-
"""
build_font.py — 从第一页手写扫描件里挑出的 13 个字形样本，生成个人手写字体 TTF。

输入: page1_0_Img1.jpg（扫描件）、手工挑选的字形包围盒与基线（clean 掩码坐标系）
输出: MyHand-Regular.ttf（0-9 . - /）
"""
import os
import sys
import math
import numpy as np
import cv2

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.pens.cu2quPen import Cu2QuPen

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(HERE)
SRC_DIR = os.path.join(SKILL_DIR, 'assets', 'handwriting_source')
PAGE = os.environ.get('HW_PAGE') or next(
    (p for p in (os.path.join(HERE, 'page1_0_Img1.jpg'), os.path.join(SRC_DIR, 'page1_0_Img1.jpg')) if os.path.exists(p)),
    os.path.join(SRC_DIR, 'page1_0_Img1.jpg'))
CLEAN = os.environ.get('HW_CLEAN') or next(
    (p for p in (os.path.join(HERE, 'clean.png'), os.path.join(SRC_DIR, 'clean.png')) if os.path.exists(p)),
    os.path.join(SRC_DIR, 'clean.png'))
OUT = os.environ.get('HW_FONT_OUT') or os.path.join(SKILL_DIR, 'assets', 'fonts', 'MyHand-Regular-v2.ttf')

UPEM = 1000
PX_TO_UNITS = 12.0          # 1 像素 -> 12 字体单位（典型数字高 ~58px -> ~700 units）
ASCENT_UNITS = 800
DESCENT_UNITS = -200
TYP_ASC = 800
TYP_DESC = -200

# char: (x, y, w, h, baseline_y)  —— 坐标来自 page1（2480x3508）去线掩码
EXEMPLARS = {
    '0': (1508, 1145, 19, 21, 1179),
    '1': (976, 1118, 8, 62, 1173),
    '2': (860, 1227, 30, 51, 1278),
    '3': (883, 1332, 19, 56, 1389),
    '4': (1475, 1123, 29, 64, 1179),
    '5': (954, 1017, 35, 55, 1072),
    '6': (1444, 1117, 22, 57, 1179),
    '7': (1526, 1125, 19, 62, 1179),
    '8': (923, 1229, 23, 50, 1278),
    '9': (878, 1010, 27, 63, 1072),
    '.': (960, 1257, 6, 7, 1278),
    '-': (2062, 724, 17, 5, 733),
    '/': (1174, 2485, 23, 57, 2544),
    '~': (2154, 1654, 21, 12, 1682),
}

GLYPH_NAMES = {
    '0': 'zero', '1': 'one', '2': 'two', '3': 'three', '4': 'four',
    '5': 'five', '6': 'six', '7': 'seven', '8': 'eight', '9': 'nine',
    '.': 'period', '-': 'hyphen', '/': 'slash', '~': 'asciitilde',
}

# 每个字形的步进宽（像素）：字形墨迹宽 + 自然间隙
ADV_GAP_PX = {
    '0': 8.0, '1': 9.0, '2': 7.0, '3': 7.0, '4': 6.0, '5': 6.0,
    '6': 7.0, '7': 7.0, '8': 7.0, '9': 7.0,
    '.': 8.0, '-': 7.0, '/': 7.0, '~': 6.0,
}


def extract_contours(gray, clean, box, pad=2, up=6, thresh=95):
    """返回 (contours_px, hierarchy)，contours 为原图像素坐标 (N,2)；含外轮廓与孔洞。
    只保留 clean 掩码（已去表格线）里该字形范围内的墨迹，避免把邻近表格线/别的笔画带进来。
    """
    x, y, w, h, base = box
    H, W = gray.shape
    x0 = max(0, x - pad)
    y0 = max(0, y - pad)
    x1 = min(W, x + w + pad)
    y1 = min(H, y + h + pad)
    reg = gray[y0:y1, x0:x1]
    cm = (clean[y0:y1, x0:x1] > 0).astype(np.uint8)
    # 只允许字形组件周围 1px 的抗锯齿边缘参与
    cm = cv2.dilate(cm, np.ones((3, 3), np.uint8), iterations=1)
    ink = (255.0 - reg.astype(np.float32)) * cm
    big = cv2.resize(ink, ((x1 - x0) * up, (y1 - y0) * up), interpolation=cv2.INTER_CUBIC)
    big = np.where(big > 15, big, 0)
    binimg = (big >= thresh).astype(np.uint8) * 255
    contours, hier = cv2.findContours(binimg, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    out = []
    info = []
    if hier is None:
        return out, info
    hier = hier[0]
    for i, c in enumerate(contours):
        pts = c.reshape(-1, 2).astype(np.float64)
        if len(pts) < 6:
            continue
        pts[:, 0] = pts[:, 0] / up + x0
        pts[:, 1] = pts[:, 1] / up + y0
        out.append(pts)
        info.append((int(hier[i][3]), cv2.contourArea(c) / (up * up)))
    return out, info


def resample_closed(pts, step=1.1):
    """按弧长均匀重采样闭合折线。"""
    p = np.vstack([pts, pts[0]])
    d = np.sqrt(((np.diff(p, axis=0)) ** 2).sum(1))
    cum = np.concatenate([[0.0], np.cumsum(d)])
    total = cum[-1]
    if total < 1e-6:
        return pts
    n = max(8, int(round(total / step)))
    ts = np.linspace(0, total, n, endpoint=False)
    out = np.zeros((n, 2))
    out[:, 0] = np.interp(ts, cum, p[:, 0])
    out[:, 1] = np.interp(ts, cum, p[:, 1])
    return out


def signed_area(pts):
    x = pts[:, 0]
    y = pts[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def draw_contour(pen, pts, tension=1.0):
    """闭合 Catmull-Rom 样条 -> 三次贝塞尔，写入 pen（粗调用来生成圆滑曲线）。"""
    n = len(pts)
    pen.moveTo((float(pts[0][0]), float(pts[0][1])))
    for i in range(n):
        p0 = pts[(i - 1) % n]
        p1 = pts[i]
        p2 = pts[(i + 1) % n]
        p3 = pts[(i + 2) % n]
        c1 = p1 + (p2 - p0) * (tension / 6.0)
        c2 = p2 - (p3 - p1) * (tension / 6.0)
        pen.curveTo((float(c1[0]), float(c1[1])), (float(c2[0]), float(c2[1])),
                    (float(p2[0]), float(p2[1])))
    pen.closePath()


def build_glyph(gray, clean, ch, box):
    x, y, w, h, base = box
    contours, info = extract_contours(gray, clean, box)
    # 过滤太小的噪点轮廓（面积 < 1.2 px^2）
    keep = [(c, inf) for c, inf in zip(contours, info) if inf[1] >= 1.2]
    s = PX_TO_UNITS
    ox = float(x) - 1.0  # 字体原点：墨迹左边界左移 1px

    def to_units(p):
        u = np.empty_like(p)
        u[:, 0] = (p[:, 0] - ox) * s
        u[:, 1] = (float(base) - p[:, 1]) * s
        return u

    ttpen = TTGlyphPen(None)
    qpen = Cu2QuPen(ttpen, max_err=2.0, reverse_direction=False)
    glyph_contours = []
    for c, (parent, area) in keep:
        pts = resample_closed(c, 1.1)
        u = to_units(pts)
        # 方向：外轮廓(TrueType 顺时针，面积为负)，孔洞逆时针(面积为正)
        a = signed_area(u)
        is_outer = (parent == -1)
        if is_outer and a > 0:
            u = u[::-1]
        if (not is_outer) and a < 0:
            u = u[::-1]
        glyph_contours.append(u)
        draw_contour(qpen, u)
    glyph = ttpen.glyph()
    # 度量：lsb = 最左 x 最小值；advance = 墨迹宽 + 间隙
    allx = np.concatenate([c[:, 0] for c in glyph_contours]) if glyph_contours else np.array([0.0])
    minx = float(allx.min()) if len(allx) else 0.0
    adv = (w + ADV_GAP_PX.get(ch, 7.0)) * s
    glyph.recalcBounds(None)
    lsb = glyph.xMin if glyph.numberOfContours > 0 else 0
    return glyph, int(round(adv)), int(lsb)


def build_font(out_path):
    gray = cv2.imread(PAGE, cv2.IMREAD_GRAYSCALE)
    clean = cv2.imread(CLEAN, cv2.IMREAD_GRAYSCALE)
    assert gray is not None and clean is not None, PAGE
    fb = FontBuilder(UPEM, isTTF=True)
    order = ['.notdef', 'space']
    chars = ['.', '-', '0', '1', '2', '3', '4', '5', '6', '7', '8', '9', '/', '~']
    names = {}
    for ch in chars:
        gn = GLYPH_NAMES[ch]
        names[ch] = gn
        order.append(gn)
    fb.setupGlyphOrder(order)
    # cmap
    cmap = {ord(ch): gn for ch, gn in names.items()}
    cmap[0x20] = 'space'
    fb.setupCharacterMap(cmap)

    glyphs = {}
    metrics = {}
    # 空字形
    empty = TTGlyphPen(None).glyph()
    glyphs['.notdef'] = empty
    metrics['.notdef'] = (500, 0)
    glyphs['space'] = TTGlyphPen(None).glyph()
    metrics['space'] = (300, 0)

    for ch in chars:
        gn = names[ch]
        g, adv, lsb = build_glyph(gray, clean, ch, EXEMPLARS[ch])
        glyphs[gn] = g
        metrics[gn] = (adv, lsb)
        print('glyph', ch, gn, 'adv', adv, 'lsb', lsb, 'contours', g.numberOfContours)

    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics(metrics)
    fb.setupHorizontalHeader(ascent=ASCENT_UNITS, descent=DESCENT_UNITS, lineGap=0)
    zh_name = '我的手写体 Regular'
    fb.setupNameTable({
        'familyName': 'HandWriteSelf',
        'styleName': 'Regular',
        'uniqueFontIdentifier': 'HandWriteSelf-Regular;1.0',
        'fullName': zh_name,
        'psName': 'HandWriteSelf-Regular',
        'version': 'Version 1.000',
        'copyright': 'Personal handwriting font generated from own scanned handwriting.',
    })
    fb.setupOS2(sTypoAscender=TYP_ASC, sTypoDescender=TYP_DESC, sTypoLineGap=0,
                usWinAscent=860, usWinDescent=240, sxHeight=360, sCapHeight=730,
                usWeightClass=400, usWidthClass=5, fsType=0, achVendID='HWSL',
                fsSelection=0x40, panose=dict(bFamilyType=2, bSerifStyle=0, bWeight=5, bProportion=0,
                                              bContrast=0, bStrokeVariation=0, bArmStyle=0, bLetterForm=0,
                                              bMidline=0, bXHeight=0))
    fb.setupPost(isFixedPitch=0, underlinePosition=-100, underlineThickness=50)
    fb.setupMaxp()
    fb.save(out_path)
    print('saved', out_path, os.path.getsize(out_path))


if __name__ == '__main__':
    build_font(OUT)
