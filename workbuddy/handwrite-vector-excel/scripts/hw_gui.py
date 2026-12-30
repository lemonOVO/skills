# -*- coding: utf-8 -*-
"""
hw_gui.py — HandyWrite Pro · Excel 矢量重绘（独立窗口）

界面风格与 HandyWrite Pro v10.0「模式二：矢量图片重绘」保持一致：
读取同一套字体库与参数（%APPDATA%\\TPS_Pro_v10），滑块名称/范围/默认值相同，
只是把注入目标换成了 Excel / WPS 表格（ET）里选中的单元格。
"""

import os
import re
import sys
import queue
import threading
import traceback

import tkinter as tk
from tkinter import ttk, messagebox

import hw_core as hc
import hw_excel as hx


# 深色主题配色（贴近 HandyWrite 的 DARK_STYLE）
C_BG = '#232528'
C_PANEL = '#2b2e33'
C_FG = '#e6e6e6'
C_DIM = '#9aa0a6'
C_BLUE = '#1f76c9'
C_BLUE_HI = '#2b8be3'
C_ORANGE = '#e8a33d'
C_GREEN = '#5fd068'
C_RED = '#ff6b6b'
C_ENTRY = '#1b1d20'

SLIDER_DEFS = [
    # (key, label, min, max, is_int)
    ('vec_intensity', '笔迹扭曲强度', 0, 100, True),
    ('vec_scale', '视觉缩放 %', 80, 220, True),
    ('vec_bold', '笔迹粗细 (加粗)', 0, 100, True),
    ('vec_angle', '旋转倾斜角度', 0, 30, True),
    ('vec_baseline', '基线抖动 (上下)', 0, 4, True),
    ('vec_spacing', '间距随机 (疏密)', -6,15, True),
    ('cell_jitter', '格内浮动 (左右/上下)', 0, 100, True),
]

# 以百分比显示的浮点参数滑块：配置里存 0.78 这样的小数，界面显示 78%
PERCENT_SLIDERS = [
    # (key, label, min%, max%, 默认%)
    ('global_scale', '字号缩放 %', 40, 130, 78),
]


class FontManagerDialog(tk.Toplevel):
    def __init__(self, master, app_state):
        tk.Toplevel.__init__(self, master)
        self.title('管理字体库')
        self.configure(bg=C_BG)
        self.transient(master)
        self.grab_set()
        self.resizable(True, True)
        self.state_obj = app_state
        self.selected = set(app_state.selected_fonts)

        tk.Label(self, text='字体目录（与 HandyWrite Pro 共用，自动扫描）：', bg=C_BG, fg=C_FG,
                 font=('Microsoft YaHei UI', 9), anchor='w').pack(fill='x', padx=12, pady=(12, 2))
        self.dir_label = tk.Label(self, text='\n'.join(app_state.font_dirs) or '（无）', bg=C_PANEL, fg=C_DIM,
                                  font=('Microsoft YaHei UI', 8), justify='left', anchor='w', padx=8, pady=4)
        self.dir_label.pack(fill='x', padx=12)

        tk.Label(self, text='可用字体（点击勾选/取消）：', bg=C_BG, fg=C_FG,
                 font=('Microsoft YaHei UI', 9), anchor='w').pack(fill='x', padx=12, pady=(10, 2))

        self.search_var = tk.StringVar()
        ent = tk.Entry(self, textvariable=self.search_var, bg=C_ENTRY, fg=C_FG, insertbackground=C_FG,
                       relief='flat', font=('Microsoft YaHei UI', 9))
        ent.pack(fill='x', padx=12, ipady=3)
        self.search_var.trace_add('write', lambda *a: self.refresh())

        frame = tk.Frame(self, bg=C_BG)
        frame.pack(fill='both', expand=True, padx=12, pady=6)
        self.tree = ttk.Treeview(frame, columns=('mark', 'name'), show='', height=14, selectmode='browse')
        self.tree.column('mark', width=34, anchor='center', stretch=False)
        self.tree.column('name', anchor='w', stretch=True)
        sb = tk.Scrollbar(frame, orient='vertical', command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side='left', fill='both', expand=True)
        sb.pack(side='right', fill='y')
        self.tree.bind('<Button-1>', self._on_click)
        self.tree.tag_configure('on', foreground='#7fd4ff')
        self.tree.tag_configure('off', foreground=C_DIM)

        btns = tk.Frame(self, bg=C_BG)
        btns.pack(fill='x', padx=12, pady=(2, 8))
        for text, cmd in (('全选', lambda: self._set_all(True)), ('全不选', lambda: self._set_all(False)),
                          ('OK', self._ok), ('Cancel', self.destroy)):
            tk.Button(btns, text=text, command=cmd, bg=C_BLUE, fg='white', activebackground=C_BLUE_HI,
                      activeforeground='white', relief='flat', width=9, cursor='hand2').pack(side='left', padx=3)

        self.refresh()
        self.geometry('+%d+%d' % (master.winfo_rootx() + 30, master.winfo_rooty() + 30))
        self.minsize(400, 420)

    def refresh(self):
        kw = self.search_var.get().strip().lower()
        self.tree.delete(*self.tree.get_children())
        for fn, disp in self.state_obj.font_items:
            label = '%s  [%s]' % (disp, fn) if disp != fn else disp
            if kw and kw not in label.lower():
                continue
            on = fn in self.selected
            self.tree.insert('', 'end', iid=fn, values=('☑' if on else '☐', label), tags=('on' if on else 'off',))

    def _on_click(self, event):
        iid = self.tree.identify_row(event.y)
        if not iid:
            return
        if iid in self.selected:
            self.selected.discard(iid)
        else:
            self.selected.add(iid)
        self.refresh()

    def _set_all(self, flag):
        for fn, _d in self.state_obj.font_items:
            if flag:
                self.selected.add(fn)
            else:
                self.selected.discard(fn)
        self.refresh()

    def _ok(self):
        if not self.selected:
            messagebox.showwarning('提示', '请至少勾选一款字体。', parent=self)
            return
        # 保持字体库原有顺序；勾选几款就混用几款（引擎会做字高/粗细归一化）
        order = [fn for fn, _d in self.state_obj.font_items if fn in self.selected]
        self.state_obj.selected_fonts = order
        self.state_obj.save_config()
        self.state_obj.master_refresh_fonts()
        self.destroy()


class AppState(object):
    def __init__(self):
        self.font_lib = hc.FontLibrary()
        self.font_dirs = []
        self.font_items = []       # [(filename, display)]
        self.selected_fonts = []
        self.settings = dict(hc.DEFAULT_VEC_SETTINGS)
        self.settings['cell_jitter'] = hc.DEFAULT_CELL_JITTER
        self.load()

    def load(self):
        our = hc.load_our_config()
        tps_settings, tps_fonts = hc.load_default_tps()
        dirs = hc.load_config_ini_font_dirs()
        if not dirs:
            # 配置里没有目录时，尝试 HandyWrite 常见位置
            for cand in (r'D:\front\new',):
                if os.path.isdir(cand):
                    dirs = [cand]
        self.font_dirs = dirs
        self.font_lib.scan(dirs)
        self.font_items = self.font_lib.available_display()
        # 参数：以本程序的标定默认值为准（v4 沿用 v3 对照本人手写原稿的标定：
        #   vec_scale=150、vec_bold=0、global_scale=0.78，thin_factor/base_thin=0，big_* 中性；
        #   v4 新增：笔迹一律纯黑 + 合并大格自动增强上下波动/倾斜，均为引擎行为，不占滑块）。
        # default.tps 是同源 HandyWrite Pro 的配置，其 vec_* 属于另一套旧标定，不再拿来覆盖本程序默认值。
        s = dict(hc.DEFAULT_VEC_SETTINGS)
        s['cell_jitter'] = hc.DEFAULT_CELL_JITTER
        # 只有同版或更新版（settings_v >= SETTINGS_VERSION）保存的配置才沿用其中的渲染参数；
        # 旧配置（v1 的 140/无加粗、v2 的 160/加粗22）属旧标定，忽略（字体勾选保留）。
        our_ver = 0
        if isinstance(our, dict):
            try:
                our_ver = int(our.get('settings_v', 1))
            except Exception:
                our_ver = 1
        if our and our_ver >= hc.SETTINGS_VERSION and isinstance(our.get('settings'), dict):
            for k in list(hc.DEFAULT_VEC_SETTINGS.keys()) + ['cell_jitter']:
                if k not in our['settings']:
                    continue
                try:
                    v = float(our['settings'][k])
                    lo, hi = hc.VEC_RANGES[k]
                    v = max(lo, min(hi, v))
                    s[k] = int(round(v)) if k in hc.INT_SETTING_KEYS else v
                except Exception:
                    pass
        self.settings = s
        # 已选字体
        names = []
        if our and isinstance(our.get('fonts'), list):
            names = [str(n) for n in our['fonts']]
        if not names:
            names = [str(f.get('name', '')) for f in tps_fonts if f.get('name')]
        discovered = set(self.font_lib.discovered.keys())
        sel = [n for n in names if n in discovered]
        if not sel:
            # 配置里没写/都失效时：默认用 C9~C16 本人手写体库（最终标定），没有才退回其它可用字体
            sel = hc.pick_default_fonts([fn for fn, _d in self.font_items])
        # 去重保序
        seen = set()
        self.selected_fonts = [x for x in sel if not (x in seen or seen.add(x))]

    def _primary_font_names(self):
        """当前勾选的字体（保持顺序，全部参与混用；多字体渲染时由引擎做视觉归一化）。"""
        discovered = list(self.font_lib.discovered.keys())

        def _nat(name):
            return [int(t) if t.isdigit() else t.lower() for t in re.split(r'(\d+)', name)]
        # 自然排序（C9 在 C10 前），保存到配置的字体顺序稳定
        order = sorted((fn for fn in discovered if fn in self.selected_fonts), key=_nat)
        if not order:
            order = [fn for fn in self.selected_fonts if self.font_lib.get_rec(fn) is not None]
        return order

    def save_config(self):
        fonts = self._primary_font_names()
        if fonts:
            self.selected_fonts = list(fonts)
        cfg = {'settings': dict(self.settings), 'fonts': fonts, 'settings_v': hc.SETTINGS_VERSION}
        hc.save_our_config(cfg)

    def active_font_recs(self):
        recs = []
        for fn in self._primary_font_names():
            r = self.font_lib.get_rec(fn)
            if r is not None:
                recs.append(r)
        if not recs:
            # 最终标定用 C9~C16 本人手写体库；没有时才退回全部可用字体
            for fn in hc.pick_default_fonts([fn for fn, _d in self.font_items]):
                r = self.font_lib.get_rec(fn)
                if r is not None:
                    recs.append(r)
            if recs:
                return recs
            recs = list(self.font_lib.recs.values()) if hasattr(self.font_lib, 'recs') else []
        return recs


class MainWindow(tk.Tk):
    def __init__(self):
        tk.Tk.__init__(self)
        self.title('HandyWrite Pro · Excel 矢量重绘 v10.0')
        self.configure(bg=C_BG)
        self.resizable(False, False)
        self.state = AppState()
        self.master_refresh_fonts = self.refresh_font_list
        self._queue = queue.Queue()
        self._working = False
        self.slider_vars = {}
        self.slider_labels = {}
        self._build_ui()
        self.refresh_font_list()
        self._apply_settings_to_ui()
        self._center()
        self.after(80, self._poll_queue)

    # ---------------- UI ----------------
    def _build_ui(self):
        pad = 14
        # 标题
        head = tk.Frame(self, bg=C_BG)
        head.pack(fill='x', padx=pad, pady=(12, 4))
        tk.Label(head, text='🚀 注入模式：', bg=C_BG, fg=C_FG, font=('Microsoft YaHei UI', 10, 'bold')).pack(side='left')
        tk.Label(head, text='模式二 · 矢量图片重绘（Excel / WPS 表格版）', bg=C_BG, fg='#58b4ff',
                 font=('Microsoft YaHei UI', 10, 'bold')).pack(side='left')

        desc = ('对表格中选中的单元格：把字体库里有的字符（如 0-9 数字、标点）逐字做'
                '随机字体 + 笔画扭曲 + 旋转/缩放，重绘成手写笔迹图片；汉字等其余字符保持原字体绘制。'
                '\n结果整格变为图片（不可编辑），边框/底色/行高列宽不变。'
                '\n输出一律纯黑（标红等字体颜色只用于标记目标格）；合并大格自动增强随机上下波动与倾斜。')
        tk.Label(self, text=desc, bg=C_BG, fg=C_DIM, font=('Microsoft YaHei UI', 8), justify='left',
                 wraplength=392, anchor='w').pack(fill='x', padx=pad, pady=(0, 6))

        # 参数滑块区
        box = tk.Frame(self, bg=C_PANEL)
        box.pack(fill='x', padx=pad, pady=4)
        inner = tk.Frame(box, bg=C_PANEL)
        inner.pack(fill='x', padx=10, pady=8)
        style = ttk.Style(self)
        try:
            style.theme_use('clam')
        except Exception:
            pass
        style.configure('HW.Horizontal.TScale', troughcolor='#16181b', background='#58b4ff',
                        bordercolor='#16181b', lightcolor='#58b4ff', darkcolor='#2b8be3', gripcount=0)
        style.map('HW.Horizontal.TScale', background=[('active', '#7cc4ff')])
        for key, label, lo, hi, is_int in SLIDER_DEFS:
            row = tk.Frame(inner, bg=C_PANEL)
            row.pack(fill='x', pady=(3, 0))
            tk.Label(row, text=label, bg=C_PANEL, fg=C_FG, font=('Microsoft YaHei UI', 9), anchor='w').pack(side='left')
            vlab = tk.Label(row, text='', bg=C_PANEL, fg='#58b4ff', font=('Microsoft YaHei UI', 9, 'bold'), anchor='e')
            vlab.pack(side='right')
            self.slider_labels[key] = vlab
            var = tk.IntVar(value=int(self.state.settings.get(key, 0)))
            self.state.settings.setdefault(key, int(self.state.settings.get(key, 0)))
            self.slider_vars[key] = var
            sc = ttk.Scale(inner, from_=lo, to=hi, orient='horizontal', variable=var,
                           style='HW.Horizontal.TScale',
                           command=lambda v, k=key: self._on_slide(k, v))
            sc.pack(fill='x', pady=(0, 2))
            setattr(self, 'scale_' + key, sc)
        # 百分比滑块（字号缩放：配置里存小数，界面显示整数百分比）
        for key, label, lo, hi, default_pct in PERCENT_SLIDERS:
            row = tk.Frame(inner, bg=C_PANEL)
            row.pack(fill='x', pady=(3, 0))
            tk.Label(row, text=label, bg=C_PANEL, fg=C_FG, font=('Microsoft YaHei UI', 9), anchor='w').pack(side='left')
            vlab = tk.Label(row, text='', bg=C_PANEL, fg='#58b4ff', font=('Microsoft YaHei UI', 9, 'bold'), anchor='e')
            vlab.pack(side='right')
            self.slider_labels[key] = vlab
            pct = int(round(float(self.state.settings.get(key, default_pct / 100.0)) * 100))
            self.state.settings.setdefault(key, pct / 100.0)
            var = tk.IntVar(value=pct)
            self.slider_vars[key] = var
            sc = ttk.Scale(inner, from_=lo, to=hi, orient='horizontal', variable=var,
                           style='HW.Horizontal.TScale',
                           command=lambda v, k=key: self._on_slide(k, v))
            sc.pack(fill='x', pady=(0, 2))
            setattr(self, 'scale_' + key, sc)

        # 字体列表
        fbox = tk.Frame(self, bg=C_BG)
        fbox.pack(fill='x', padx=pad, pady=(8, 2))
        tk.Label(fbox, text='当前已加载字体：', bg=C_BG, fg=C_FG, font=('Microsoft YaHei UI', 9), anchor='w').pack(fill='x')
        lframe = tk.Frame(fbox, bg=C_BG)
        lframe.pack(fill='x', pady=3)
        self.font_list = tk.Listbox(lframe, height=5, bg=C_ENTRY, fg='#d8dde3', activestyle='none',
                                    selectbackground=C_ENTRY, selectforeground='#d8dde3', highlightthickness=0,
                                    relief='flat', font=('Microsoft YaHei UI', 9))
        lsb = tk.Scrollbar(lframe, orient='vertical', command=self.font_list.yview)
        self.font_list.configure(yscrollcommand=lsb.set)
        self.font_list.pack(side='left', fill='both', expand=True)
        lsb.pack(side='right', fill='y')
        self.font_status = tk.Label(fbox, text='', bg=C_BG, fg=C_ORANGE, font=('Microsoft YaHei UI', 9))
        self.font_status.pack(pady=(4, 0))

        # 按钮
        self.btn_manage = tk.Button(self, text='✒️ 管理字体库', command=self.open_font_manager, bg='#2f7ed8', fg='white',
                                    activebackground=C_BLUE_HI, activeforeground='white', relief='flat',
                                    font=('Microsoft YaHei UI', 10), cursor='hand2', height=1)
        self.btn_manage.pack(fill='x', padx=pad, pady=(8, 4), ipady=4)

        self.btn_run = tk.Button(self, text='⚡️ 开始注入 ⚡️', command=self.start_inject, bg=C_BLUE, fg='white',
                                 activebackground=C_BLUE_HI, activeforeground='white', relief='flat',
                                 font=('Microsoft YaHei UI', 11, 'bold'), cursor='hand2')
        self.btn_run.pack(fill='x', padx=pad, pady=(2, 6), ipady=8)

        self.status = tk.Label(self, text='就绪：请在 Excel / WPS 表格中选中要处理的单元格，然后点击「开始注入」',
                               bg=C_BG, fg=C_DIM, font=('Microsoft YaHei UI', 8), wraplength=392, justify='left')
        self.status.pack(fill='x', padx=pad, pady=(0, 10))

    def _center(self):
        self.update_idletasks()
        w = 420
        h = self.winfo_reqheight()
        try:
            sw = self.winfo_screenwidth()
            sh = self.winfo_screenheight()
            x = (sw - w) // 2
            y = max(20, (sh - h) // 2)
        except Exception:
            x, y = 100, 100
        self.geometry('%dx%d+%d+%d' % (w, h, x, y))
        self.minsize(w, h)

    # ---------------- data <-> ui ----------------
    def _on_slide(self, key, val):
        iv = int(round(float(val)))
        self.slider_vars[key].set(iv)
        if key in [p[0] for p in PERCENT_SLIDERS]:
            self.slider_labels[key].config(text='%d%%' % iv)
            self.state.settings[key] = round(iv / 100.0, 2)
        else:
            self.slider_labels[key].config(text=str(iv))
            self.state.settings[key] = iv

    def _apply_settings_to_ui(self):
        for key, _l, _lo, _hi, _i in SLIDER_DEFS:
            iv = int(round(float(self.state.settings.get(key, 0))))
            self.slider_vars[key].set(iv)
            self.slider_labels[key].config(text=str(iv))
        for key, _l, _lo, _hi, _d in PERCENT_SLIDERS:
            iv = int(round(float(self.state.settings.get(key, 1.0)) * 100))
            self.slider_vars[key].set(iv)
            self.slider_labels[key].config(text='%d%%' % iv)

    def refresh_font_list(self):
        self.font_list.delete(0, 'end')
        recs = self.state.active_font_recs()
        for r in recs:
            self.font_list.insert('end', '  ' + r.display_name)
        n_all = len(self.state.font_items)
        self.font_status.config(text='字体库就绪：共 %d 款字体（已勾选 %d 款，可选 %d 款）' % (len(recs), len(recs), n_all))

    def open_font_manager(self):
        if not self.state.font_items:
            messagebox.showwarning('提示', '没有扫描到任何字体。\n请先在 HandyWrite Pro 的「管理字体库」里添加字体目录。')
            return
        FontManagerDialog(self, self.state)

    # ---------------- inject ----------------
    def _set_busy(self, busy):
        self._working = busy
        try:
            self.btn_run.config(state='disabled' if busy else 'normal')
            self.btn_manage.config(state='disabled' if busy else 'normal')
        except Exception:
            pass

    def start_inject(self):
        if self._working:
            return
        recs = self.state.active_font_recs()
        if not recs:
            messagebox.showwarning('提示', '没有已加载的字体！\n请先点击「管理字体库」勾选至少一款字体。')
            return
        params = hc.RenderParams.from_settings(self.state.settings)
        self.state.save_config()
        self._set_busy(True)
        self.status.config(text='正在连接 Excel / WPS 表格…', fg=C_DIM)
        t = threading.Thread(target=self._worker, args=(recs, params), daemon=True)
        t.start()

    def _worker(self, recs, params):
        try:
            app, pid = hx.connect_spreadsheet()
            self._queue.put(('status', '已连接 %s，正在读取选区…' % (app.Name or pid)))
            stats = hx.process_selection(app, self.state.font_lib, recs, params,
                                         progress_cb=lambda d, t, m: self._queue.put(('progress', (d, t, m))))
            self._queue.put(('done', stats))
        except hx.SpreadsheetError as e:
            self._queue.put(('error', str(e)))
        except Exception as e:
            self._queue.put(('error', '发生错误：%s\n\n%s' % (e, traceback.format_exc(limit=4))))

    def _poll_queue(self):
        try:
            while True:
                kind, payload = self._queue.get_nowait()
                if kind == 'status':
                    self.status.config(text=payload, fg=C_DIM)
                elif kind == 'progress':
                    d, t, m = payload
                    self.status.config(text=m, fg=C_DIM)
                elif kind == 'done':
                    self._on_done(payload)
                elif kind == 'error':
                    self._set_busy(False)
                    self.status.config(text='❌ ' + str(payload).split('\n')[0], fg=C_RED)
                    messagebox.showerror('错误', payload)
        except queue.Empty:
            pass
        self.after(80, self._poll_queue)

    def _on_done(self, stats):
        self._set_busy(False)
        cells = stats.get('cells', 0)
        chars = stats.get('chars', 0)
        errs = stats.get('errors', [])
        if cells == 0 and not errs:
            scanned = stats.get('scanned', 0)
            sk_empty = stats.get('skipped_empty', 0)
            sk_nochar = stats.get('skipped_nochar', 0)
            sk_image = stats.get('skipped_image', 0)
            lines = ['没有需要处理的单元格。', '', '选区里共扫描 %d 个单元格：' % scanned]
            if sk_image:
                lines.append('  · %d 个已经是本程序生成的手写图片（旧版本生成，未保存原文字，无法重新绘制）' % sk_image)
            if sk_empty:
                lines.append('  · %d 个是空单元格' % sk_empty)
            if sk_nochar:
                lines.append('  · %d 个单元格里没有字体库能重绘的字符（例如汉字、全角符号「～」）' % sk_nochar)
            lines.append('')
            if sk_image:
                lines.append('注意：这些格子的数字看起来还在，其实已经变成图片，原文字被清空了。')
                lines.append('如需重新生成：请先按 Ctrl+Z 撤销上一次转换，或关闭工作簿时选择「不保存」再重新打开，')
                lines.append('然后用本程序对新版本重新处理一次即可（新版本支持对已生成图片直接重新绘制）。')
            else:
                lines.append('提示：当前字体库里只有字体包含的字符（如数字）才能被矢量重绘。')
            msg = '\n'.join(lines)
            self.status.config(text='⚠️ 没有可处理的单元格', fg=C_ORANGE)
            messagebox.showinfo('结果', msg)
            return
        msg = '✅ 矢量重绘完成！已将 %d 个单元格（%d 个字）转换为手写图片。' % (cells, chars)
        if stats.get('replaced'):
            msg += '\n（其中 %d 个单元格为重新生成：已自动替换旧的手写图片）' % stats['replaced']
        if stats.get('skipped_nochar'):
            msg += '\n（另有 %d 个单元格不含可重绘字符，保持原样）' % stats['skipped_nochar']
        if errs:
            msg += '\n\n有 %d 个单元格出错：\n' % len(errs) + '\n'.join(errs[:5])
        self.status.config(text='✅ 矢量重绘完成！已将 %d 个单元格（%d 个字）转换为手写图片。' % (cells, chars), fg=C_GREEN)
        messagebox.showinfo('结果', msg)


def main():
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass
    app = MainWindow()
    # 窗口图标（若打包了 icon）
    try:
        base = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
        ico = os.path.join(base, 'app.ico')
        if os.path.exists(ico):
            app.iconbitmap(ico)
    except Exception:
        pass
    app.mainloop()


if __name__ == '__main__':
    main()
