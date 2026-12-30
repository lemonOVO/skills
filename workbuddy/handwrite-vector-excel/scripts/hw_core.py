# -*- coding: utf-8 -*-
"""
hw_core.py — HandyWrite Pro 矢量重绘引擎（Excel / WPS 表格版）

与 HandyWrite Pro v10.0「模式二：矢量图片重绘」同源的渲染思路：
  * 读取同一套字体库（%APPDATA%\\TPS_Pro_v10 下的配置与字体目录）
  * 从 TrueType/OpenType 字体轮廓出发（fontTools 取字形轮廓）
  * 对每个字的轮廓做薄板样条(Thin-Plate Spline)随机扭曲 + 随机旋转/缩放
  * 逐字排布并栅格化为透明背景 PNG

纯 numpy + Pillow + fontTools 实现（不依赖 matplotlib / scipy）。
"""

import os
import io
import json
import math
import glob
import ctypes
import random
import hashlib
import tempfile
import uuid

import numpy as np
from PIL import Image

from fontTools.ttLib import TTFont
from fontTools.pens.basePen import BasePen


# --------------------------------------------------------------------------
# 一、HandyWrite 配置读取
# --------------------------------------------------------------------------

def app_data_dir():
    base = os.environ.get('APPDATA') or os.path.expanduser('~')
    return os.path.join(base, 'TPS_Pro_v10')


def hw_config_ini():
    return os.path.join(app_data_dir(), 'config.ini')


def hw_default_tps():
    return os.path.join(app_data_dir(), 'default.tps')


def our_config_path():
    return os.path.join(app_data_dir(), 'handywrite_excel.json')


# 与 SKILL.md / 使用说明.md / setup_env.py / inject_selection.py 保持一致的默认参数
# v3（2026-12-23 17:30 定稿，对照本人手写原稿标定）：
#   本人手写是细笔、字偏小、上下留白多；最终采用 C9~C16 八款手写体、原始轮廓粗细（不加粗），
#   用 global_scale=0.78 整体缩小字号到与本人手写一致（小格字高约 64% 行高、大格约 63%）；
#   vec_bold=0、thin_factor=0、big_* 中性（不再额外加粗/腐蚀/调淡/收边），纯黑实边。
# v4（2026-12-24 定稿）：
#   1) 生成笔迹一律纯黑（单元格字体颜色只当作选区标记，不再把红字渲染成红色）；
#   2) 合并大格（上下大格）自动在全局参数上叠加上下波动/倾斜/浮动加成：
#      vec_baseline +1.5、vec_angle +3、cell_jitter +10（默认即 2.5 / 4 / 45；对应项为 0 时保持 0）。
DEFAULT_VEC_SETTINGS = {
    'vec_intensity': 6,    # 笔迹扭曲强度 0-100
    'vec_scale': 150,      # 视觉缩放 %  80-220
    'vec_angle': 1,        # 旋转倾斜角度 0-30
    'vec_baseline': 1,     # 基线抖动 (上下) 0-4
    'vec_spacing': 0,      # 间距随机 (疏密) -6..15
    'vec_bold': 0,         # 笔迹加粗 0-100（0=原始轮廓粗细；最终版不加粗）
    'global_scale': 0.78,  # 全局字号缩放 0.4-1.3（直接缩 em 基准，不被格宽自动收缩抵消）
    'ink_height_ratio': 1.0,   # 墨迹高度上限占格高比例 0.3-1.0（1.0=按安全边距填满）
    'thin_factor': 0.0,    # 大行高格子笔画腐蚀系数 0-5（0=不腐蚀）
    'base_thin': 0.0,      # 全局基础细笔量 0-2（每侧腐蚀半径，最终 0：不腐蚀避免发虚）
    'thin_mix': 1.0,       # 腐蚀混合权重 0-1（0=不腐蚀，1=完全按 thin_px 腐蚀）
    'big_ink_lighten': 0.0,    # 大行高格子墨色调淡 0-0.5（0=纯黑）
    'big_ink_alpha': 1.0,      # 大行高格子图片透明度 0.3-1.0（1=不透明）
    'big_edge_cut': 0.0,   # 大行高格子硬边收细 0-0.45（0=不截边）
    'big_edge_gain': 1.0,  # 大行高格子边缘对比增益 1-3
}
DEFAULT_CELL_JITTER = 35.0  # 格内浮动 0-100

# 合并大格（如上下大格）在全局滑块/默认值之上的随机增强量；0 值保持关闭
MERGED_CELL_BOOSTS = {
    'vec_angle': 3.0,      # 默认 1 -> 4（逐字随机倾斜 ±4°）
    'vec_baseline': 1.5,   # 默认 1 -> 2.5（逐字上下波动）
    'cell_jitter': 10.0,   # 默认 35 -> 45（整格随机上下/左右偏移）
}

# 默认字体：C9~C16 本人手写体（最终版只用这 8 款真实手写体混用，不含 MyHand 个人手写体）
DEFAULT_FONT_FILES = ('C9-Regular.ttf', 'C10-Regular.ttf', 'C11-Regular.ttf', 'C12-Regular.ttf',
                      'C13-Regular.ttf', 'C14-Regular.ttf', 'C15-Regular.ttf', 'C16-Regular.ttf')

# 设置结构版本：v2 新增 vec_bold 并重标定 vec_scale；v3 改为对照本人手写原稿的最终标定
# （vec_scale=150、vec_bold=0、global_scale=0.78 等，新增 global_scale 等 9 个参数）；
# v4 定稿「纯黑输出 + 合并大格自动增强上下波动/倾斜」，全局默认值沿用 v3。
# 旧版配置文件（无 settings_v 或 <4）里的渲染参数视为旧标定值，加载时改用新默认值（字体选择保留）。
SETTINGS_VERSION = 4

VEC_RANGES = {
    'cell_jitter': (0, 100),
    'vec_intensity': (0, 100),
    'vec_scale': (80, 220),
    'vec_angle': (0, 30),
    'vec_baseline': (0, 4),
    'vec_spacing': (-6, 15),
    'vec_bold': (0, 100),
    'global_scale': (0.4, 1.3),
    'ink_height_ratio': (0.3, 1.0),
    'thin_factor': (0.0, 5.0),
    'base_thin': (0.0, 2.0),
    'thin_mix': (0.0, 1.0),
    'big_ink_lighten': (0.0, 0.5),
    'big_ink_alpha': (0.3, 1.0),
    'big_edge_cut': (0.0, 0.45),
    'big_edge_gain': (1.0, 3.0),
}

# 需要取整的滑块键（其余为浮点参数）
INT_SETTING_KEYS = ('vec_intensity', 'vec_scale', 'vec_angle', 'vec_baseline', 'vec_spacing',
                    'vec_bold', 'cell_jitter')


def pick_default_fonts(names):
    """从可用字体名里选默认勾选的字体：优先 C9~C16（最终标定的本人手写体库）；
    没有 C 字体时退回非 MyHand 的字体，最后才退回 MyHand / 第一个可用字体。"""
    names = [str(n) for n in (names or [])]
    have = set(names)
    pref = [fn for fn in DEFAULT_FONT_FILES if fn in have]
    if pref:
        return pref
    others = sorted(n for n in names if not n.startswith('MyHand'))
    if others:
        return others
    return sorted(names)[:1]


def _parse_qvariant_string_list(text):
    """解析 QSettings INI 里的 @Variant(...) 形式的 QStringList（Qt 二进制编码）。"""
    idx = text.find('@Variant(')
    if idx < 0:
        # 普通字符串，逗号分隔兜底
        return [s for s in (p.strip() for p in text.split(',')) if s]
    raw = text[idx + len('@Variant('):]
    # 截到最后一个 ')' 之前
    end = raw.rfind(')')
    if end > 0:
        raw = raw[:end]
    try:
        # 把 \0 \n \t \xNN 之类的 Qt 转义还原成字节
        out = bytearray()
        i = 0
        esc_map = {'0': 0, 'a': 7, 'b': 8, 't': 9, 'n': 10, 'v': 11, 'f': 12, 'r': 13,
                   '"': 34, "'": 39, '\\': 92, '?': 63}
        while i < len(raw):
            ch = raw[i]
            if ch == '\\' and i + 1 < len(raw):
                nxt = raw[i + 1]
                if nxt == 'x':
                    j = i + 2
                    hx = ''
                    while j < len(raw) and len(hx) < 2 and raw[j] in '0123456789abcdefABCDEF':
                        hx += raw[j]
                        j += 1
                    out.append(int(hx, 16))
                    i = j
                    continue
                if nxt in esc_map:
                    out.append(esc_map[nxt])
                    i += 2
                    continue
                out.append(ord(nxt))
                i += 2
                continue
            out.append(ord(ch))
            i += 1
        b = bytes(out)
        # 结构: uint32 类型(9) | uint32 元素个数 | N * (uint32 类型(10) | uint32 字节数 | utf-16-be 数据)
        if len(b) < 8:
            return []
        count = int.from_bytes(b[4:8], 'big')
        pos = 8
        res = []
        for _ in range(count):
            if pos + 8 > len(b):
                break
            typ = int.from_bytes(b[pos:pos + 4], 'big')
            n = int.from_bytes(b[pos + 4:pos + 8], 'big')
            pos += 8
            if typ == 10 and 0 <= n <= len(b) - pos:
                s = b[pos:pos + n].decode('utf-16-be', 'ignore')
                pos += n
                res.append(s)
            else:
                break
        return res
    except Exception:
        return []


def load_config_ini_font_dirs():
    p = hw_config_ini()
    if not os.path.exists(p):
        return []
    try:
        try:
            with open(p, 'r', encoding='utf-8') as f:
                lines = f.read().splitlines()
        except UnicodeDecodeError:
            with open(p, 'r', encoding='latin-1') as f:
                lines = f.read().splitlines()
        for ln in lines:
            if ln.startswith('font_dirs='):
                dirs = _parse_qvariant_string_list(ln[len('font_dirs='):])
                cleaned = []
                for d in dirs:
                    d = d.replace('\\', '/').strip()
                    if d and os.path.isdir(d):
                        cleaned.append(os.path.normpath(d))
                return cleaned
    except Exception:
        pass
    return []


def load_default_tps():
    """读取 HandyWrite Pro 的默认配置 default.tps -> (settings, fonts)"""
    p = hw_default_tps()
    if not os.path.exists(p):
        return {}, []
    try:
        with open(p, 'r', encoding='utf-8-sig') as f:
            data = json.load(f)
        return data.get('settings', {}) or {}, data.get('fonts', []) or []
    except Exception:
        return {}, []


def load_our_config():
    p = our_config_path()
    if not os.path.exists(p):
        return None
    try:
        with open(p, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return None


def save_our_config(cfg):
    try:
        os.makedirs(app_data_dir(), exist_ok=True)
        with open(our_config_path(), 'w', encoding='utf-8') as f:
            json.dump(cfg, f, ensure_ascii=False, indent=1)
        return True
    except Exception:
        return False


# --------------------------------------------------------------------------
# 二、字形轮廓（fontTools）
# --------------------------------------------------------------------------

class _ContourPen(BasePen):
    """把字形记录为若干条折线轮廓（曲线按固定段数展开）。"""

    def __init__(self, glyphSet):
        BasePen.__init__(self, glyphSet)
        self.contours = []
        self._cur = []
        self._start = None

    def _moveTo(self, pt):
        if self._cur:
            self.contours.append(self._cur)
        self._cur = [(pt[0], pt[1])]
        self._start = pt

    def _lineTo(self, pt):
        self._cur.append((pt[0], pt[1]))

    def _curveToOne(self, p1, p2, p3):
        x0, y0 = self._cur[-1]
        n = 8
        for i in range(1, n + 1):
            t = i / n
            mt = 1 - t
            x = mt * mt * mt * x0 + 3 * mt * mt * t * p1[0] + 3 * mt * t * t * p2[0] + t * t * t * p3[0]
            y = mt * mt * mt * y0 + 3 * mt * mt * t * p1[1] + 3 * mt * t * t * p2[1] + t * t * t * p3[1]
            self._cur.append((x, y))

    def _qCurveToOne(self, p1, p2):
        x0, y0 = self._cur[-1]
        n = 6
        for i in range(1, n + 1):
            t = i / n
            mt = 1 - t
            x = mt * mt * x0 + 2 * mt * t * p1[0] + t * t * p2[0]
            y = mt * mt * y0 + 2 * mt * t * p1[1] + t * t * p2[1]
            self._cur.append((x, y))

    def _closePath(self):
        if self._cur:
            if self._cur[0] != self._cur[-1]:
                self._cur.append(self._cur[0])
            self.contours.append(self._cur)
            self._cur = []

    def _endPath(self):
        if self._cur:
            self.contours.append(self._cur)
            self._cur = []


class FontRec(object):
    """单个字体文件：cmap、度量、轮廓缓存。"""

    def __init__(self, path, index=0):
        self.path = path
        self.index = index
        self.tt = TTFont(path, fontNumber=index, lazy=True)
        self.upem = int(self.tt['head'].unitsPerEm)
        self.asc = int(self.tt['hhea'].ascent)
        self.desc = int(self.tt['hhea'].descent)
        self.cmap = self.tt.getBestCmap() or {}
        self.glyphset = self.tt.getGlyphSet()
        self._outline_cache = {}
        self._adv_cache = {}
        try:
            self.display_name = self.tt['name'].getDebugName(4) or os.path.splitext(os.path.basename(path))[0]
        except Exception:
            self.display_name = os.path.splitext(os.path.basename(path))[0]
        self.filename = os.path.basename(path)

    def has_char(self, ch):
        return ord(ch) in self.cmap

    def glyph_name(self, ch):
        return self.cmap.get(ord(ch))

    def advance(self, ch):
        if ch in self._adv_cache:
            return self._adv_cache[ch]
        gn = self.glyph_name(ch)
        adv = 0
        if gn is not None:
            try:
                from fontTools.pens.boundsPen import BoundsPen  # noqa
                g = self.glyphset[gn]
                adv = float(g.width)
            except Exception:
                adv = 0.0
        self._adv_cache[ch] = adv
        return adv

    def outline(self, ch):
        """返回 [(N,2) ndarray 轮廓...]（字体坐标，y 向上）。"""
        if ch in self._outline_cache:
            return self._outline_cache[ch]
        gn = self.glyph_name(ch)
        contours = []
        if gn is not None:
            try:
                pen = _ContourPen(self.glyphset)
                self.glyphset[gn].draw(pen)
                if pen._cur:
                    pen.contours.append(pen._cur)
                    pen._cur = []
                contours = [np.asarray(c, dtype=np.float64) for c in pen.contours if len(c) >= 3]
            except Exception:
                contours = []
        self._outline_cache[ch] = contours
        return contours


# 字体名 -> 字体文件（系统字体兜底，用于字体库中缺失的字符，如汉字）
_SYSTEM_FONT_MAP = {
    '宋体': 'simsun.ttc', 'simsun': 'simsun.ttc', '新宋体': 'simsun.ttc', 'nsimsun': 'simsun.ttc',
    'simsun-extb': 'simsun.ttc', '宋体-extb': 'simsun.ttc',
    '微软雅黑': 'msyh.ttc', 'microsoft yahei': 'msyh.ttc', 'microsoft yahei ui': 'msyh.ttc',
    '微软雅黑 light': 'msyhl.ttc', 'microsoft yahei light': 'msyhl.ttc',
    '黑体': 'simhei.ttf', 'simhei': 'simhei.ttf',
    '楷体': 'simkai.ttf', 'kaiti': 'simkai.ttf', '楷体_gb2312': 'simkai.ttf',
    '仿宋': 'simfang.ttf', 'fangsong': 'simfang.ttf', '仿宋_gb2312': 'simfang.ttf',
    '等线': 'deng.ttf', 'dengxian': 'deng.ttf',
    '等线 light': 'dengl.ttf', 'dengxian light': 'dengl.ttf',
    '隶书': 'simli.ttf', 'liSu': 'simli.ttf',
    '幼圆': 'simyou.ttf', 'youyuan': 'simyou.ttf',
    '华文行楷': 'STXINGKA.TTF', 'stxingkai': 'STXINGKA.TTF',
    '华文楷体': 'STKAITI.TTF', 'stkaiti': 'STKAITI.TTF',
    '华文宋体': 'STSONG.TTF', 'stsong': 'STSONG.TTF',
    '华文中宋': 'STZHONGS.TTF', 'stzhongsong': 'STZHONGS.TTF',
    '华文细黑': 'STXIHEI.TTF', 'stxihei': 'STXIHEI.TTF',
    'calibri': 'calibri.ttf', 'calibri light': 'calibril.ttf',
    'arial': 'arial.ttf', 'times new roman': 'times.ttf', 'tahoma': 'tahoma.ttf',
    'verdana': 'verdana.ttf', 'consolas': 'consola.ttf', 'segoe ui': 'segoeui.ttf',
    'cambria': 'cambria.ttc', 'georgia': 'georgia.ttf', 'courier new': 'cour.ttf',
    'microsoft yahei ui light': 'msyhl.ttc',
}


class FontLibrary(object):
    """字体库：扫描目录、加载系统兜底字体。"""

    SKIP_FILES = {'cmr10.ttf', 'cmmi10.ttf', 'cmb10.ttf', 'cmex10.ttf', 'cmss10.ttf', 'cmtt10.ttf', 'cmsy10.ttf',
                  'cmr10.otf', 'cmmi10.otf', 'cmb10.otf', 'cmex10.otf'}

    def __init__(self):
        self.discovered = {}     # filename -> path
        self.recs = {}           # filename -> FontRec (handwriting fonts)
        self.fallback_cache = {} # key -> FontRec / None
        self._system_fonts_cache = None

    # ---- 扫描 HandyWrite 字体目录 ----
    def scan(self, dirs):
        self.discovered = {}
        for d in dirs:
            if not os.path.isdir(d):
                continue
            for root, _sub, files in os.walk(d):
                for fn in files:
                    low = fn.lower()
                    if not (low.endswith('.ttf') or low.endswith('.otf') or low.endswith('.ttc')):
                        continue
                    if low in self.SKIP_FILES:
                        continue
                    if fn not in self.discovered:
                        self.discovered[fn] = os.path.join(root, fn)
        return self.discovered

    def get_rec(self, filename):
        if filename in self.recs:
            return self.recs[filename]
        path = self.discovered.get(filename)
        if not path:
            return None
        try:
            rec = FontRec(path)
        except Exception:
            rec = None
        self.recs[filename] = rec
        return rec

    def available_display(self):
        """返回 [(filename, display_name)]，按文件名排序"""
        out = []
        for fn in sorted(self.discovered.keys()):
            rec = self.get_rec(fn)
            out.append((fn, rec.display_name if rec else os.path.splitext(fn)[0]))
        return out

    # ---- 系统字体兜底 ----
    def _system_fonts_dir(self):
        d = os.path.join(os.environ.get('WINDIR', r'C:\Windows'), 'Fonts')
        return d

    def _build_system_map(self):
        m = {}
        d = self._system_fonts_dir()
        if not os.path.isdir(d):
            return m
        try:
            for fn in os.listdir(d):
                low = fn.lower()
                m.setdefault(low, os.path.join(d, fn))
                stem = os.path.splitext(low)[0]
                m.setdefault(stem, os.path.join(d, fn))
        except Exception:
            pass
        return m

    def resolve_system_font(self, font_name):
        """根据单元格字体名找系统字体文件，返回 FontRec 或 None"""
        key = (font_name or '').strip().lower()
        if key in self.fallback_cache:
            return self.fallback_cache[key]
        rec = None
        try:
            if self._system_fonts_cache is None:
                self._system_fonts_cache = self._build_system_map()
            cand = _SYSTEM_FONT_MAP.get(key)
            if not cand:
                lowmap = {k.lower(): v for k, v in _SYSTEM_FONT_MAP.items()}
                cand = lowmap.get(key)
            path = None
            if cand:
                path = self._system_fonts_cache.get(cand.lower())
            if not path:
                path = self._system_fonts_cache.get(key)
            if path and os.path.exists(path):
                rec = FontRec(path)
            if rec is None:
                # 最后兜底：微软雅黑 / 宋体
                for name in ('msyh.ttc', 'simsun.ttc'):
                    p = self._system_fonts_cache.get(name)
                    if p and os.path.exists(p):
                        try:
                            rec = FontRec(p)
                            break
                        except Exception:
                            pass
        except Exception:
            rec = None
        self.fallback_cache[key] = rec
        return rec


# --------------------------------------------------------------------------
# 三、薄板样条 (TPS) 扭曲
# --------------------------------------------------------------------------

def _tps_kernel(r):
    with np.errstate(divide='ignore', invalid='ignore'):
        out = (r * r) * np.log(r)
    out[r <= 0] = 0.0
    return out


class TpsWarp(object):
    """薄板样条位移场：根据控制点的随机位移，生成整幅轮廓的平滑扭曲。"""

    def __init__(self, ctrl, disp, smoothing=0.0):
        ctrl = np.asarray(ctrl, dtype=np.float64)
        disp = np.asarray(disp, dtype=np.float64)
        n = len(ctrl)
        d = np.sqrt(((ctrl[:, None, :] - ctrl[None, :, :]) ** 2).sum(-1))
        K = _tps_kernel(d)
        if smoothing > 0:
            K = K + np.eye(n) * smoothing
        P = np.hstack([np.ones((n, 1)), ctrl])
        A = np.zeros((n + 3, n + 3), dtype=np.float64)
        A[:n, :n] = K
        A[:n, n:] = P
        A[n:, :n] = P.T
        rhs = np.zeros((n + 3, 2), dtype=np.float64)
        rhs[:n, :] = disp
        try:
            sol = np.linalg.solve(A, rhs)
        except np.linalg.LinAlgError:
            sol = np.linalg.lstsq(A, rhs, rcond=None)[0]
        self.ctrl = ctrl
        self.w = sol[:n, :]
        self.a = sol[n:, :]

    def __call__(self, pts):
        pts = np.asarray(pts, dtype=np.float64)
        d = np.sqrt(((pts[:, None, :] - self.ctrl[None, :, :]) ** 2).sum(-1))
        Kp = _tps_kernel(d)
        return Kp.dot(self.w) + np.hstack([np.ones((len(pts), 1)), pts]).dot(self.a)


def distort_contours(contours, em, intensity, rng):
    """对字形轮廓施加薄板样条随机扭曲（字体坐标，单位=字体单位）。

    intensity: 0-100，对应 UI 上的「笔迹扭曲强度」。
    返回新的轮廓列表（不修改原轮廓）。
    """
    if not contours:
        return []
    if intensity <= 0:
        return [c.copy() for c in contours]
    # 把所有轮廓点拼起来
    pts = np.vstack(contours)
    n = len(pts)
    if n < 6:
        return [c.copy() for c in contours]
    # 沿轮廓累计弧长等距选控制点（控制点落在轮廓上，使笔迹产生自然弯曲）
    seg = np.diff(pts, axis=0)
    seglen = np.sqrt((seg ** 2).sum(1))
    cum = np.concatenate([[0.0], np.cumsum(seglen)])
    total = float(cum[-1])
    if total <= 0:
        return [c.copy() for c in contours]
    k = max(5, min(14, n // 14))
    ts = np.linspace(0, total, k + 1)[:-1] + total / (2 * k)
    idx = np.searchsorted(cum, ts, side='left')
    idx = np.clip(idx, 0, n - 1)
    ctrl = pts[idx].copy()
    # 位移幅度：强度 100 时约 0.075 em
    sigma = em * 0.00075 * float(intensity)
    disp = rng.normal(0.0, sigma, size=(len(ctrl), 2))
    # 轻微整体倾斜/挤压（让每个字姿态不同）
    warp = TpsWarp(ctrl, disp, smoothing=(em * 0.02) ** 2)
    delta = warp(pts)
    # 限制最大位移，避免极端变形
    maxd = em * 0.20
    dlen = np.sqrt((delta ** 2).sum(1))
    big = dlen > maxd
    if big.any():
        delta[big] *= (maxd / dlen[big])[:, None]
    out = []
    pos = 0
    for c in contours:
        m = len(c)
        out.append(c + delta[pos:pos + m])
        pos += m
    return out


# --------------------------------------------------------------------------
# 四、栅格化（nonzero winding 填充 + 超采样抗锯齿）
# --------------------------------------------------------------------------

def _dilate_disk(buf, k):
    """把二值/浮点高分辨率蒙版按半径 k 像素的圆形结构元膨胀（笔迹加粗）。"""
    if k <= 0:
        return buf
    H, W = buf.shape
    pad = np.zeros((H + 2 * k, W + 2 * k), dtype=buf.dtype)
    pad[k:k + H, k:k + W] = buf
    out = buf.copy()
    for dy in range(-k, k + 1):
        for dx in range(-k, k + 1):
            if (dx or dy) and dx * dx + dy * dy <= k * k:
                np.maximum(out, pad[k + dy:k + dy + H, k + dx:k + dx + W], out=out)
    return out


def _erode_disk(buf, k):
    """把高分辨率蒙版按半径 k 像素的圆形结构元腐蚀（笔迹变细）。"""
    if k <= 0:
        return buf
    H, W = buf.shape
    pad = np.ones((H + 2 * k, W + 2 * k), dtype=buf.dtype)
    pad[k:k + H, k:k + W] = buf
    out = buf.copy()
    for dy in range(-k, k + 1):
        for dx in range(-k, k + 1):
            if (dx or dy) and dx * dx + dy * dy <= k * k:
                np.minimum(out, pad[k + dy:k + dy + H, k + dx:k + dx + W], out=out)
    return out


def rasterize_contours(contours_px, w, h, ss=4, dilate_px=0.0):
    """contours_px: 若干 (N,2) 像素坐标轮廓（y 向下）。返回 (h,w) float32 覆盖率 0..1

    dilate_px: 笔迹加粗半径（最终像素）；>0 时在超采样缓冲上做圆盘膨胀再降采样，
    相当于把笔画向两侧各加宽约 dilate_px，边缘仍由 4× 超采样抗锯齿。
    """
    w = int(w)
    h = int(h)
    if w <= 0 or h <= 0 or not contours_px:
        return np.zeros((max(h, 1), max(w, 1)), dtype=np.float32)
    edges = []
    for c in contours_px:
        c = np.asarray(c, dtype=np.float64)
        if len(c) < 2:
            continue
        x0 = c[:, 0] * ss
        y0 = c[:, 1] * ss
        x1 = np.roll(x0, -1)
        y1 = np.roll(y0, -1)
        edges.append(np.stack([x0, y0, x1, y1], axis=1))
    if not edges:
        return np.zeros((h, w), dtype=np.float32)
    E = np.vstack(edges)
    x0, y0, x1, y1 = E[:, 0], E[:, 1], E[:, 2], E[:, 3]
    keep = (y0 != y1)
    x0, y0, x1, y1 = x0[keep], y0[keep], x1[keep], y1[keep]
    if len(x0) == 0:
        return np.zeros((h, w), dtype=np.float32)
    ymin = np.minimum(y0, y1)
    ymax = np.maximum(y0, y1)
    sgn = np.where(y1 > y0, 1.0, -1.0)
    invdy = 1.0 / (y1 - y0)
    W = w * ss
    H = h * ss
    buf = np.zeros((H, W), dtype=np.float32)
    # 逐扫描线求交、按非零环绕规则填充
    for row in range(H):
        y = row + 0.5
        m = (ymin <= y) & (y < ymax)
        if not m.any():
            continue
        xs = x0[m] + (y - y0[m]) * (x1[m] - x0[m]) * invdy[m]
        ds = sgn[m]
        order = np.argsort(xs, kind='mergesort')
        xs = xs[order]
        ds = ds[order]
        wind = 0.0
        start = 0.0
        for xi, di in zip(xs, ds):
            prev = wind
            wind += di
            if prev == 0.0 and wind != 0.0:
                start = xi
            elif prev != 0.0 and wind == 0.0:
                a = int(math.floor(start + 0.5))
                b = int(math.floor(xi + 0.5))
                if a < 0:
                    a = 0
                if b > W:
                    b = W
                if b > a:
                    buf[row, a:b] = 1.0
    # 笔迹加粗：在超采样蒙版上按圆盘膨胀（k 为超采样像素，0.25px 一档），再一起降采样抗锯齿
    if dilate_px:
        k_dil = int(round(abs(float(dilate_px)) * ss))
        if k_dil > 0:
            buf = _dilate_disk(buf, k_dil) if dilate_px > 0 else _erode_disk(buf, k_dil)
    # 超采样降采样
    if ss > 1:
        alpha = buf.reshape(h, ss, w, ss).mean(axis=(1, 3))
    else:
        alpha = buf
    return alpha.astype(np.float32)


# --------------------------------------------------------------------------
# 五、单元格渲染参数与渲染器
# --------------------------------------------------------------------------

class RenderParams(object):
    def __init__(self, vec_intensity=6, vec_scale=150, vec_angle=1,
                 vec_baseline=1, vec_spacing=0, seed=None, cell_jitter=DEFAULT_CELL_JITTER,
                 vec_bold=0, ink_height_ratio=1.0, thin_factor=0.0, base_thin=0.0,
                 thin_mix=1.0, big_ink_lighten=0.0, big_ink_alpha=1.0,
                 big_edge_cut=0.0, big_edge_gain=1.0, global_scale=0.78):
        self.vec_intensity = float(vec_intensity)
        self.vec_scale = float(vec_scale)
        self.vec_angle = float(vec_angle)
        self.vec_baseline = float(vec_baseline)
        self.vec_spacing = float(vec_spacing)
        # 笔迹加粗 0-100：0=字体原始轮廓粗细；每 +100 在渲染分辨率(4px/pt)下笔画两侧各加宽 2px
        self.vec_bold = float(vec_bold)
        # 墨迹高度上限占单元格高度的比例（1.0=按安全边距填满；<1 时缩小，使字迹更接近本人手写大小）
        self.ink_height_ratio = max(0.3, min(1.0, float(ink_height_ratio)))
        # 大行高放大字形时的笔画腐蚀系数（越大越细）
        self.thin_factor = max(0.0, min(5.0, float(thin_factor)))
        # 全局基础细笔量（最终像素，每侧腐蚀半径）：整体让笔画更接近本人细笔手写，不改变字大小
        self.base_thin = max(0.0, min(2.0, float(base_thin)))
        # 腐蚀混合权重 0..1：连续调节笔画粗细，避免整数超采样半径造成的跳变
        self.thin_mix = max(0.0, min(1.0, float(thin_mix)))
        # 大行高格子的墨色调淡比例（0=纯黑，越大越接近本人淡黑笔迹）
        self.big_ink_lighten = max(0.0, min(0.5, float(big_ink_lighten)))
        # 大行高单元格手写图片的透明度（1.0=不透明，越小越淡；墨色仍保持纯黑）
        self.big_ink_alpha = max(0.3, min(1.0, float(big_ink_alpha)))
        # 大行高格子硬边收细：截掉弱半透明边缘再拉高对比，使笔画变细但仍实黑不发虚
        self.big_edge_cut = max(0.0, min(0.45, float(big_edge_cut)))
        self.big_edge_gain = max(1.0, min(3.0, float(big_edge_gain)))
        # 全局字号缩放（0.4-1.3）：直接缩小/放大 em 基准，不受格宽自动收缩抵消
        self.global_scale = max(0.4, min(1.3, float(global_scale)))
        # 格内浮动：每个单元格的内容整体随机左右/上下偏移（0-100，0=完全居中）
        self.cell_jitter = float(cell_jitter)
        # seed 非 None 时输出可完全复现（相同参数 + 相同 seed -> 逐像素一致）
        self.seed = seed
        self.rng = np.random.default_rng(seed) if seed is not None else np.random.default_rng()

    def clone(self, seed=None, **overrides):
        """复制一份参数（可选替换 seed / 覆盖个别参数），供按单元格派生独立随机流与大格增强。"""
        kw = dict(vec_intensity=self.vec_intensity, vec_scale=self.vec_scale,
                  vec_angle=self.vec_angle, vec_baseline=self.vec_baseline,
                  vec_spacing=self.vec_spacing, seed=seed, cell_jitter=self.cell_jitter,
                  vec_bold=self.vec_bold, ink_height_ratio=self.ink_height_ratio,
                  thin_factor=self.thin_factor, base_thin=self.base_thin,
                  thin_mix=self.thin_mix, big_ink_lighten=self.big_ink_lighten,
                  big_ink_alpha=self.big_ink_alpha,
                  big_edge_cut=self.big_edge_cut, big_edge_gain=self.big_edge_gain,
                  global_scale=self.global_scale)
        kw.update(overrides)
        return RenderParams(**kw)

    def for_merged_cell(self):
        """合并大格增强：在全局值上叠加 MERGED_CELL_BOOSTS（按 VEC_RANGES 夹紧）。

        只增强原本大于 0 的项：某随机项设 0 时保持关闭（0 -> 0），不会被大格加成重新打开。
        默认值下得到 vec_angle=4 / vec_baseline=2.5 / cell_jitter=45，其余参数不变。
        """
        over = {}
        for key, boost in MERGED_CELL_BOOSTS.items():
            cur = float(getattr(self, key, 0.0))
            if cur <= 0.0:
                continue
            lo, hi = VEC_RANGES[key]
            over[key] = max(lo, min(hi, cur + float(boost)))
        if not over:
            return self
        return self.clone(seed=self.seed, **over)

    @classmethod
    def from_settings(cls, settings, seed=None):
        extra = dict(settings or {})
        s = dict(DEFAULT_VEC_SETTINGS)
        for k in list(s.keys()):
            if k not in extra or extra[k] is None:
                continue
            try:
                v = float(extra[k])
            except Exception:
                continue
            lo, hi = VEC_RANGES.get(k, (None, None))
            if lo is not None:
                v = max(lo, min(hi, v))
            s[k] = v
        cj = extra.get('cell_jitter', DEFAULT_CELL_JITTER)
        try:
            cj = max(0.0, min(100.0, float(cj)))
        except Exception:
            cj = DEFAULT_CELL_JITTER
        return cls(seed=seed, cell_jitter=cj, **s)


def derive_seed(base_seed, *parts):
    """由基础 seed 与若干整数/字符串派生稳定的子 seed（跨进程、跨平台一致）。"""
    payload = repr((base_seed,) + tuple(parts)).encode('utf-8')
    return int.from_bytes(hashlib.sha256(payload).digest()[:16], 'big')


PX_PER_PT = 4.0  # 渲染分辨率：288 dpi（4 像素/磅）


def select_primary_fonts(active_fonts):
    """返回参与矢量重绘的字体池（去空、去重，保留传入顺序）。

    多款字体可以真实混用（逐字随机挑字体做「一字一相」）；为避免不同字体字高/粗细差异
    导致同格字忽大忽粗，渲染前用 compute_font_norms() 把各字体的数字视觉字高与垂直中心
    归一化到同一基准。
    """
    out = []
    seen = set()
    for f in (active_fonts or []):
        if f is None:
            continue
        key = getattr(f, 'filename', None) or id(f)
        if key in seen:
            continue
        seen.add(key)
        out.append(f)
    return out


def compute_font_norms(fonts):
    """多字体混用时的视觉归一化表：{filename: (k, shift_units)}。

    对每款字体统计 0-9 的墨迹高度中位数与垂直中心中位数（em 比例）；
    取所选字体中最矮的一款为基准（保证混用不会把整体放大），
    其它字体按 k=基准高/自身高 缩放轮廓（x、y 同比例，粗细随之等比变细/变粗），
    并把数字垂直中心对齐到基准中心。单字体时返回空表（恒等变换，不改变既有手感）。
    """
    fonts = [f for f in (fonts or []) if f is not None]
    if len(fonts) <= 1:
        return {}
    stats = {}
    for f in fonts:
        hs, cs = [], []
        for ch in '0123456789':
            try:
                if not f.has_char(ch):
                    continue
                outlines = f.outline(ch)
            except Exception:
                continue
            if not outlines:
                continue
            p = np.vstack(outlines)
            ymin = float(p[:, 1].min())
            ymax = float(p[:, 1].max())
            if ymax - ymin <= 0:
                continue
            hs.append(ymax - ymin)
            cs.append((ymin + ymax) / 2.0)
        if hs:
            key = getattr(f, 'filename', None) or str(id(f))
            up = float(f.upem)
            stats[key] = (float(np.median(hs)) / up, float(np.median(cs)) / up, up)
    if len(stats) <= 1:
        return {}
    ref_key = min(stats, key=lambda k: stats[k][0])
    ref_h, ref_c, _ = stats[ref_key]
    norms = {}
    for f in fonts:
        key = getattr(f, 'filename', None) or str(id(f))
        if key not in stats:
            continue
        h, c, up = stats[key]
        k = ref_h / h
        if abs(k - 1.0) < 1e-6 and abs(c - ref_c) < 1e-6:
            norms[key] = (1.0, 0.0)
        else:
            norms[key] = (k, (ref_c - k * c) * up)
    return norms


def compute_char_norms(fonts):
    """逐字符视觉归一化表：{filename: {ch: (k, shift_units)}}。

    多字体混用时，单靠「按 0-9 中位数」的整字体归一化仍会让某些字体的 0 明显偏小
    （如部分字体的 0 只有其它数字的 55% 高）。这里对 0-9 . - / 逐字符统计各字体
    墨迹高度与垂直中心，以该字符跨字体的中位数为基准做等比缩放 + 中心对齐，
    让同一字符（尤其连续两个 0）大小接近一致，同时保留逐字随机微扰的自然手写感。
    """
    fonts = [f for f in (fonts or []) if f is not None]
    if len(fonts) <= 1:
        return {}
    keys = {getattr(f, 'filename', None) or str(id(f)): f for f in fonts}
    norms = {k: {} for k in keys}
    for ch in '0123456789.-/':
        d = {}
        for key, f in keys.items():
            try:
                if not f.has_char(ch):
                    continue
                outlines = f.outline(ch)
            except Exception:
                continue
            if not outlines:
                continue
            p = np.vstack(outlines)
            ymin = float(p[:, 1].min())
            ymax = float(p[:, 1].max())
            if ymax - ymin <= 0:
                continue
            up = float(f.upem)
            d[key] = ((ymax - ymin) / up, (ymin + ymax) / 2.0 / up, up)
        if len(d) < 2:
            continue
        ref_h = float(np.median([v[0] for v in d.values()]))
        ref_c = float(np.median([v[1] for v in d.values()]))
        for key, (h, c, up) in d.items():
            k = max(0.65, min(1.55, ref_h / h))
            norms[key][ch] = (k, (ref_c - k * c) * up)
    return norms


def _wrap_text(text, font_lib, active_fonts, fallback, em_px, avail_px, params, wrap,
               font_norms=None, char_norms=None):
    """把一段文字按单元格宽度折行（仅在 wrap=True 或超宽时按字符贪心折行）。
    返回行列表，每行是 [(ch, kind, rec, advance_px), ...]；kind: 'hw' / 'fb'"""
    # 先构造 token 流并测宽
    tokens = []
    for ch in text:
        if ch == '\t':
            ch = '    '
        if ch.isspace():
            # 规范值列如「7 15」「90 100」：空格留出清晰间隙，避免两组数字粘连
            adv = 0.52 * em_px
            tokens.append((ch, 'sp', None, adv, 1.0))
            continue
        cands = [f for f in active_fonts if f.has_char(ch)]
        if cands:
            rec = cands[int(params.rng.integers(0, len(cands)))]
            # 视觉缩放 %：同时作用于字形大小与步进宽度，保证字距比例不变
            sc = params.vec_scale / 100.0 * float(params.rng.normal(1.0, 0.015))
            sc = max(0.5, min(2.6, sc))
            # 多字体混用时按逐字符归一化系数缩放步进（与字形保持同一比例）
            k_n = 1.0
            key = getattr(rec, 'filename', None) or str(id(rec))
            if char_norms:
                k_n = char_norms.get(key, {}).get(ch, (1.0, 0.0))[0]
            elif font_norms:
                k_n = font_norms.get(key, (1.0, 0.0))[0]
            adv = rec.advance(ch) * k_n / rec.upem * em_px * sc
            # 间距随机（疏密）
            sp = params.vec_spacing
            if sp != 0:
                adv += (sp * 0.004 + float(params.rng.uniform(-0.5, 0.5)) * abs(sp) * 0.004) * em_px
            tokens.append((ch, 'hw', rec, max(adv, em_px * 0.06), sc))
        elif fallback is not None and fallback.has_char(ch):
            adv = fallback.advance(ch) / fallback.upem * em_px
            tokens.append((ch, 'fb', fallback, max(adv, 0.0), 1.0))
        else:
            # 兜底字体里也没有：跳过显示，保留一点空隙
            tokens.append((ch, 'none', None, em_px * 0.5, 1.0))
    lines = []
    cur = []
    cur_w = 0.0
    for tok in tokens:
        w = tok[3]
        if wrap and cur and cur_w + w > avail_px and not tok[0].isspace():
            lines.append(cur)
            cur = []
            cur_w = 0.0
        cur.append(tok)
        cur_w += w
    if cur or not lines:
        lines.append(cur)
    return lines


def render_cell_image(text, font_lib, active_fonts, params, cell_w_pt, cell_h_pt,
                      font_name='宋体', font_size_pt=11.0, font_rgb=(0, 0, 0),
                      h_align='general', v_align='bottom', wrap=False,
                      is_numeric=False, indent_pt=0.0, dpi_scale=PX_PER_PT, cell_jitter=None,
                      ink_height_ratio=1.0):
    """把单元格文字渲染为透明背景 RGBA 图像（PIL.Image）。

    字体库中有字形的字符（如数字）用矢量重绘（随机字体 + 扭曲 + 旋转/缩放），
    其余字符用单元格原字体绘制（保持原样，不丢失汉字）。
    返回 (PIL.Image, 已转换的字符数, 总字符数)
    """
    rng = params.rng
    dpi_scale = float(dpi_scale)
    # 只使用一款主字体：即使外部传进来多款字体，也不逐字随机混用（避免同格字忽大忽粗）
    active_fonts = select_primary_fonts(active_fonts)
    # 手写内容始终单行：忽略单元格的“自动换行”，超宽时整行等比缩小，不折成多行
    wrap = False
    # 图像尺寸（像素），按单元格大小；像素数封顶，避免合并大单元格爆内存
    W = max(2, int(math.ceil(cell_w_pt * dpi_scale)))
    H = max(2, int(math.ceil(cell_h_pt * dpi_scale)))
    max_px = 1400
    if W > max_px or H > max_px:
        k = max(W, H) / float(max_px)
        W = max(2, int(W / k))
        H = max(2, int(H / k))
        dpi_scale = dpi_scale / k

    # 字高随行高自适应：大行高单元格（如 24/27pt 的样品信息行）里的字相应放大，
    # 贴合本人手写在大格子里写得更大的习惯；基准行高 18.95pt（筛分数据行）
    # 大行高格子统一字号（不再随 24pt/27pt 行高继续放大），与下方大格保持一样大
    if cell_h_pt >= 26.0:
        row_factor = 1.10
    elif cell_h_pt >= 22.0:
        row_factor = 1.24
    else:
        row_factor = max(0.90, min(1.70, 1.0 + max(0.0, cell_h_pt / 18.95 - 1.0) * 0.90))
    em_px = font_size_pt * dpi_scale * row_factor * float(getattr(params, 'global_scale', 1.0))
    pad_lr = max(1.5 * dpi_scale, 2.0)   # 单元格默认左右内边距约 2 像素@96dpi
    pad_tb = max(0.5 * dpi_scale, 1.0)
    avail_w = max(em_px * 0.8, W - 2 * pad_lr - indent_pt * dpi_scale)
    avail_h = max(em_px * 0.8, H - 2 * pad_tb)

    fallback = font_lib.resolve_system_font(font_name)
    # 采用整字体统一归一化（第一版设置）：同一字体内所有字符等比缩放，笔画粗细一致；
    # 逐字符归一化会让矮字符被单独放大、笔画变粗，造成粗细不一致，故不再启用。
    font_norms = compute_font_norms(active_fonts) if len(active_fonts) > 1 else {}
    char_norms = {}

    raw_text = (text or '').replace('\r\n', '\n').replace('\r', '\n')
    paragraphs = raw_text.split('\n')

    # 1) 折行（每段再按宽度切分）
    all_tokens = []  # (tokens, para_index)
    for pi, para in enumerate(paragraphs):
        lines = _wrap_text(para, font_lib, active_fonts, fallback, em_px, avail_w, params, wrap,
                           font_norms, char_norms)
        for ln in lines:
            all_tokens.append((ln, pi))

    n_lines = len(all_tokens)
    # 手写字形按「视觉缩放 %」放大后，行高与行框也必须按同一倍数计算，
    # 否则放大后的笔迹会顶出单元格上下边界（只按原始字号算行高时必然出界）。
    max_sc = 1.0
    for tokens, _pi in all_tokens:
        for t in tokens:
            if t[1] == 'hw' and t[4] > max_sc:
                max_sc = float(t[4])
    em_g = em_px * max_sc
    # 行高：Excel 默认约 1.32 倍字号，行距紧凑一点更像手写
    line_h = em_g * 1.30

    # 2) 估算整体尺寸：先只按宽度缩（保证折行/宽度不超），高度与真实墨迹包围盒的
    #    适配放到第 5.4 步按实际轮廓统一做，避免行框估算过保守把字缩得过小或把字裁掉。
    def measure(tokens):
        return sum(t[3] for t in tokens)
    max_line_w = max([measure(t) for t, _ in all_tokens] or [0.0])
    total_h = n_lines * line_h
    shrink = 1.0
    if max_line_w > avail_w and max_line_w > 0:
        shrink = min(shrink, avail_w / max_line_w)
    shrink = max(0.25, min(shrink, 1.0))

    em = em_px * shrink
    em_g_eff = em_g * shrink
    line_h_eff = line_h * shrink
    total_h_eff = total_h * shrink

    # 3) 水平起点（每行按对齐方式）
    ha = (h_align or 'general').lower()
    if ha == 'general':
        ha = 'right' if is_numeric else 'left'

    # 4) 垂直起点
    va = (v_align or 'bottom').lower()
    if va == 'top':
        block_top = pad_tb
    elif va == 'center':
        block_top = (H - total_h_eff) / 2.0
    else:  # bottom / general
        block_top = H - pad_tb - total_h_eff
    block_top = max(0.0, block_top)

    # 4.5) 每行基准水平起点（未加浮动前）
    line_ws = []
    line_xs = []
    for li, (tokens, _pi) in enumerate(all_tokens):
        line_w = measure(tokens) * shrink
        line_ws.append(line_w)
        if ha == 'center':
            lx = (W - line_w) / 2.0
        elif ha == 'right':
            lx = W - pad_lr - indent_pt * dpi_scale * shrink - line_w
        else:
            lx = pad_lr + indent_pt * dpi_scale * shrink
        line_xs.append(lx)

    jit = params.cell_jitter if cell_jitter is None else float(cell_jitter)
    dx_cell = 0.0
    dy_cell = 0.0

    # 5) 生成各字形轮廓（像素坐标）
    glyph_contours = []  # 每条轮廓 (N,2)
    converted = 0
    total_chars = 0

    for li, (tokens, _pi) in enumerate(all_tokens):
        line_w = line_ws[li]
        x = line_xs[li] + dx_cell
        line_top = block_top + dy_cell + li * line_h_eff
        # 基线：行框内 em 盒居中，再按 ascender 比例定基线（按放大后的字形行框计算）
        base_y = line_top + (line_h_eff - em_g_eff) / 2.0 + em_g_eff * 0.86

        for (ch, kind, rec, adv, tok_sc) in tokens:
            adv_s = adv * shrink
            if kind == 'sp':
                x += adv_s
                continue
            total_chars += 1
            if kind == 'none' or rec is None:
                x += adv_s
                continue
            contours_units = rec.outline(ch)
            if not contours_units:
                x += adv_s
                continue
            # 多字体混用：按字符级归一化系数缩放/对齐，确保同一字符（尤其 0）大小一致
            if kind == 'hw' and (char_norms or font_norms):
                key = getattr(rec, 'filename', None) or str(id(rec))
                if char_norms:
                    nk, nshift = char_norms.get(key, {}).get(ch, (1.0, 0.0))
                else:
                    nk, nshift = font_norms.get(key, (1.0, 0.0))
                if nk != 1.0 or nshift != 0.0:
                    contours_units = [
                        np.stack([c[:, 0] * nk, c[:, 1] * nk + nshift], axis=1)
                        for c in contours_units
                    ]
            # 字形缩放 = 基础字号 * 视觉缩放%（hw 字体）；兜底字体不缩放
            scale_units_to_px = em / float(rec.upem) * (tok_sc if kind == 'hw' else 1.0)

            if kind == 'hw':
                converted += 1
                # (a) 变形：薄板样条扭曲
                cs = distort_contours(contours_units, float(rec.upem), params.vec_intensity, rng)
                # (b) 旋转变换：绕字形包围盒中心随机旋转 ±角度
                angle = float(rng.uniform(-params.vec_angle, params.vec_angle)) if params.vec_angle > 0 else 0.0
                allp = np.vstack(cs)
                minx, miny = allp.min(0)
                maxx, maxy = allp.max(0)
                cx, cy = (minx + maxx) / 2.0, (miny + maxy) / 2.0
                if angle != 0.0:
                    rad = math.radians(angle)
                    ca, sa = math.cos(rad), math.sin(rad)
                    rot = []
                    for c in cs:
                        dx = c[:, 0] - cx
                        dy = c[:, 1] - cy
                        rx = dx * ca - dy * sa + cx
                        ry = dx * sa + dy * ca + cy
                        rot.append(np.stack([rx, ry], axis=1))
                    cs = rot
                # (c) 自然差异：轻微字宽/字高随机 + 微倾斜（各向异性缩放，粗细比例基本不变）
                if params.vec_intensity > 0:
                    k = max(0.2, params.vec_intensity / 10.0)
                    wx = float(rng.normal(1.0, 0.040 * k))
                    wy = float(rng.normal(1.0, 0.030 * k))
                    sh = float(rng.normal(0.0, 0.025 * k))
                    cs = [np.stack([(c[:, 0] - cx) * wx + cx + (c[:, 1] - cy) * sh,
                                    (c[:, 1] - cy) * wy + cy], axis=1) for c in cs]
                # (d) 位置：基线抖动
                dy_pt = 0.0
                if params.vec_baseline > 0:
                    g = float(rng.normal(0.0, params.vec_baseline * 0.45))
                    dy_pt = max(-params.vec_baseline, min(params.vec_baseline, g))
                base_y_glyph = base_y + dy_pt * dpi_scale * shrink
                # 字体坐标 -> 像素坐标（y 翻转）
                for c in cs:
                    px = x + c[:, 0] * scale_units_to_px
                    py = base_y_glyph - c[:, 1] * scale_units_to_px
                    glyph_contours.append(np.stack([px, py], axis=1))
                x += adv_s
            else:
                # 兜底字体：原样绘制（不扭曲、不旋转）
                for c in contours_units:
                    px = x + c[:, 0] * scale_units_to_px
                    py = base_y - c[:, 1] * scale_units_to_px
                    glyph_contours.append(np.stack([px, py], axis=1))
                x += adv_s

    # 5.4) 墨迹自适应：按真实墨迹包围盒统一适配（含扭曲、旋转、基线抖动、字宽随机、字形过冲等），
    #      超格就整体等比缩小，再按对齐方式摆进格内并留出安全边距，保证任何窄列/矮行都不出格、不被裁切。
    if glyph_contours:
        allp = np.vstack(glyph_contours)
        minx, miny = float(allp[:, 0].min()), float(allp[:, 1].min())
        maxx, maxy = float(allp[:, 0].max()), float(allp[:, 1].max())
        m_x = max(2.2 * dpi_scale, 4.0)    # 约 2.2pt 安全边距，避免笔迹贴到单元格竖线
        m_y = max(1.6 * dpi_scale, 3.0)    # 约 1.6pt 安全边距，避免笔迹顶到单元格横线
        ink_w = max(maxx - minx, 1e-6)
        ink_h = max(maxy - miny, 1e-6)
        s = 1.0
        if ink_w > W - 2 * m_x:
            s = min(s, (W - 2 * m_x) / ink_w)
        # 目标字高：默认按安全边距填满；ink_height_ratio<1 时限制为格高的一定比例，
        # 模拟本人手写「字偏小、上下留白多」且笔画更细的效果
        if ink_height_ratio < 1.0:
            target_h = H * max(0.3, min(1.0, float(ink_height_ratio)))
            # 矮字适度放大以贴近本人手写的均匀字高，但上限 1.25 倍以免笔画变粗
            s = min(s, min(1.25, target_h / ink_h))
        elif ink_h > H - 2 * m_y:
            s = min(s, (H - 2 * m_y) / ink_h)
        if abs(s - 1.0) > 0.01:
            cx, cy = (minx + maxx) / 2.0, (miny + maxy) / 2.0
            glyph_contours = [
                np.stack([(c[:, 0] - cx) * s + cx, (c[:, 1] - cy) * s + cy], axis=1)
                for c in glyph_contours
            ]
            allp = np.vstack(glyph_contours)
            minx, miny = float(allp[:, 0].min()), float(allp[:, 1].min())
            maxx, maxy = float(allp[:, 0].max()), float(allp[:, 1].max())
            ink_w = max(maxx - minx, 1e-6)
            ink_h = max(maxy - miny, 1e-6)
        # 按对齐方式摆放（左/中/右、上/中/下），并保证落在安全边距内
        if ha == 'left':
            tx = m_x
        elif ha == 'right':
            tx = W - m_x - ink_w
        else:
            tx = (W - ink_w) / 2.0
        if va == 'top':
            ty = m_y
        elif va == 'bottom':
            ty = H - m_y - ink_h
        else:
            ty = (H - ink_h) / 2.0
        tx = min(max(tx, m_x), max(m_x, W - m_x - ink_w))
        ty = min(max(ty, m_y), max(m_y, H - m_y - ink_h))
        dx = tx - minx
        dy = ty - miny
        if abs(dx) > 0.01 or abs(dy) > 0.01:
            off = np.array([dx, dy], dtype=np.float64)
            glyph_contours = [c + off for c in glyph_contours]

    # 5.5) 格内浮动：整个单元格内容相对格子随机左右、上下偏移，模拟手写时每格不会都对齐正中。
    #      按真实墨迹包围盒和格内留白取偏移范围，保证笔迹不会被裁掉，也不破坏同格内各字的相对排布。
    if jit > 0 and glyph_contours:
        allp = np.vstack(glyph_contours)
        minx, miny = float(allp[:, 0].min()), float(allp[:, 1].min())
        maxx, maxy = float(allp[:, 0].max()), float(allp[:, 1].max())
        m_x = max(2.2 * dpi_scale, 4.0)
        m_y = max(1.6 * dpi_scale, 3.0)
        want_x = (jit / 100.0) * 0.30 * W
        want_y = (jit / 100.0) * 0.36 * H
        lo_x = max(-want_x, m_x - minx)
        hi_x = min(want_x, W - m_x - maxx)
        if hi_x - lo_x > 0.5:
            dx_cell = float(rng.uniform(lo_x, hi_x))
        lo_y = max(-want_y, m_y - miny)
        hi_y = min(want_y, H - m_y - maxy)
        if hi_y - lo_y > 0.5:
            dy_cell = float(rng.uniform(lo_y, hi_y))
        if dx_cell != 0.0 or dy_cell != 0.0:
            off = np.array([dx_cell, dy_cell], dtype=np.float64)
            glyph_contours = [c + off for c in glyph_contours]

    # 6) 栅格化 -> alpha（vec_bold：在超采样缓冲上把笔画两侧各加宽 bold_px 像素）
    bold_px = max(0.0, float(getattr(params, 'vec_bold', 0.0))) / 100.0 * 0.5 * dpi_scale
    # 大行高单元格里字形被等比放大，笔画会随之变粗；按放大比例等量腐蚀，
    # 让大字仍保持本人细笔手写的笔感
    thin_px = (getattr(params, 'base_thin', 0.0)
               + max(0.0, row_factor - 1.0) * getattr(params, 'thin_factor', 0.0))
    thin_mix = max(0.0, min(1.0, float(getattr(params, 'thin_mix', 1.0))))
    alpha = rasterize_contours(glyph_contours, W, H, ss=4, dilate_px=bold_px)
    if thin_px > 0 and thin_mix > 0:
        alpha_thin = rasterize_contours(glyph_contours, W, H, ss=4, dilate_px=bold_px - thin_px)
        alpha = alpha * (1.0 - thin_mix) + alpha_thin * thin_mix
    # 7) 合成 RGBA
    # 大行高格子的字按本人淡黑笔迹调淡（小格保持纯黑不变）
    ink_rgb = font_rgb
    if row_factor > 1.01:
        lighten = float(getattr(params, 'big_ink_lighten', 0.0))
        if lighten > 0:
            ink_rgb = tuple(int(round(c + (255 - c) * lighten)) for c in font_rgb)
    rgba = np.zeros((H, W, 4), dtype=np.uint8)
    rgba[..., 0] = int(ink_rgb[0])
    rgba[..., 1] = int(ink_rgb[1])
    rgba[..., 2] = int(ink_rgb[2])
    # 大行高格子：纯黑实边收细（截掉弱半透明边缘再拉高对比），可选调图片透明度
    if row_factor > 1.01:
        cut = float(getattr(params, 'big_edge_cut', 0.0))
        if cut > 0:
            gain = float(getattr(params, 'big_edge_gain', 1.0))
            alpha = np.clip((alpha - cut) / (1.0 - cut) * gain, 0.0, 1.0)
        alpha = alpha * float(getattr(params, 'big_ink_alpha', 1.0))
    rgba[..., 3] = np.clip(alpha * 255.0 + 0.5, 0, 255).astype(np.uint8)
    img = Image.fromarray(rgba, mode='RGBA')
    return img, converted, total_chars


def has_convertible_chars(text, active_fonts):
    """文字里是否有字体池可转换的字符（空格不算；与 render_cell_image 用同一字体池）"""
    if not text:
        return False
    pool = select_primary_fonts(active_fonts)
    for ch in text:
        if ch.isspace():
            continue
        for f in pool:
            if f.has_char(ch):
                return True
    return False


def save_png_temp(img):
    """保存为临时 PNG，返回路径"""
    p = os.path.join(tempfile.gettempdir(), 'hwe_%s.png' % uuid.uuid4().hex)
    img.save(p, format='PNG', optimize=True)
    return p
