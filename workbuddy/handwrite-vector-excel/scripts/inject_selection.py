# -*- coding: utf-8 -*-
"""
inject_selection.py — 不打开 GUI，直接把当前 WPS 表格 / Excel 里「已框选的单元格」
用个人手写体重绘成手写图片（矢量重绘）。

使用前：打开表格、选中要处理的区域（数值格），保持选区不动，然后运行本脚本。

示例：
  python inject_selection.py               # 按当前配置执行
  python inject_selection.py --dry-run     # 只统计将要处理的单元格，不修改
  python inject_selection.py --scale 150 --bold 0 --intensity 6 --jitter 35
"""
import os
import sys
import json
import argparse

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import hw_core as hc
import hw_excel as hx

# 默认渲染参数取引擎的 v4 最终标定值（字形沿用 v3：vec_scale=150、vec_bold=0、global_scale=0.78 等），cell_jitter 默认 35；
# v4 起 hw_excel 强制纯黑输出并为合并大格自动叠加 MERGED_CELL_BOOSTS
DEFAULTS = dict(hc.DEFAULT_VEC_SETTINGS)
DEFAULTS['cell_jitter'] = hc.DEFAULT_CELL_JITTER


def _pick_active_fonts(lib, configured):
    """返回参与渲染的字体列表（配置里有几款就真实混用几款）。"""
    names = list(configured or [])
    recs = [lib.get_rec(n) for n in names]
    recs = [r for r in recs if r is not None]
    if recs:
        return recs          # 勾选几款就真实混用几款（引擎按字体做字高/中心归一化）
    # 没有可用配置时：默认用 C9~C16 本人手写体库（最终标定），没有才退回其它可用字体
    for fn in hc.pick_default_fonts(sorted(lib.discovered)):
        r = lib.get_rec(fn)
        if r is not None:
            recs.append(r)
    if not recs:
        recs = [lib.get_rec(fn) for fn in sorted(lib.discovered) if lib.get_rec(fn) is not None]
    return recs


def main():
    ap = argparse.ArgumentParser(description='把当前活动 Excel/WPS 表格选区转成个人手写体图片')
    ap.add_argument('--dry-run', action='store_true', help='只扫描选区并列出待处理单元格，不写入')
    ap.add_argument('--scale', type=int, help='视觉缩放 %% (80-220，默认取配置)')
    ap.add_argument('--intensity', type=int, help='笔迹扭曲强度 0-100')
    ap.add_argument('--angle', type=int, help='旋转倾斜角度 0-30')
    ap.add_argument('--baseline', type=int, help='基线抖动 0-4')
    ap.add_argument('--spacing', type=int, help='间距随机 -6..15')
    ap.add_argument('--jitter', type=int, help='格内浮动 0-100')
    ap.add_argument('--bold', type=int, help='笔迹加粗 0-100（0=原始轮廓粗细，最终版默认 0）')
    ap.add_argument('--max-cells', type=int, default=300, help='dry-run 最多打印多少格')
    args = ap.parse_args()

    cfg = hc.load_our_config() or {}
    settings = dict(DEFAULTS)
    # 只有同版或更新版配置（settings_v >= SETTINGS_VERSION）才沿用其中保存的渲染参数；
    # 旧版（v1 的 140/无加粗、v2 的 160/加粗22）属旧标定，忽略，改用 v4 最终标定默认值（字形沿用 v3）。
    try:
        cfg_ver = int(cfg.get('settings_v', 1))
    except Exception:
        cfg_ver = 1
    if cfg_ver >= hc.SETTINGS_VERSION:
        for k, v in (cfg.get('settings') or {}).items():
            if k in settings:
                settings[k] = v
    for key, val in (('vec_scale', args.scale), ('vec_intensity', args.intensity),
                     ('vec_angle', args.angle), ('vec_baseline', args.baseline),
                     ('vec_spacing', args.spacing), ('cell_jitter', args.jitter),
                     ('vec_bold', args.bold)):
        if val is not None:
            lo, hi = hc.VEC_RANGES[key]
            settings[key] = max(lo, min(hi, int(val)))

    dirs = hc.load_config_ini_font_dirs()
    if not dirs:
        for cand in (r'D:/front/new',):
            if os.path.isdir(cand):
                dirs = [cand]
    lib = hc.FontLibrary()
    lib.scan(dirs)
    if 'MyHand-Regular-v2.ttf' not in lib.discovered:
        bundled = os.path.join(os.path.dirname(HERE), 'assets', 'fonts')
        if os.path.isdir(bundled):
            lib.scan([bundled])
    active = _pick_active_fonts(lib, cfg.get('fonts'))
    info = {
        'font_dirs': dirs,
        'active_fonts': [getattr(r, 'filename', '?') for r in active],
        'settings': settings,
    }
    if not active:
        print(json.dumps({'ok': False, 'error': '没有可用字体，请先运行 scripts/setup_env.py 安装个人手写体', **info},
                         ensure_ascii=False, indent=1))
        return 2

    app, progid = hx.connect_spreadsheet()
    params = hc.RenderParams.from_settings(settings)
    try:
        hx.assert_foreground_target(app)
        if args.dry_run:
            ws, jobs, scanned, sk_empty, sk_nochar, sk_image, err = hx.collect_jobs(app, active_fonts=active)
            info.update({
                'ok': err is None, 'progid': progid,
                'sheet': getattr(ws, 'Name', '?'),
                'scanned': scanned, 'jobs': len(jobs),
                'skipped_empty': sk_empty, 'skipped_nochar': sk_nochar,
                'skipped_image': sk_image, 'replaced': sum(1 for j in jobs if getattr(j, 'replace_shape', None)),
                'cells': [{'addr': j.ref_addr.replace('$', ''), 'text': j.text,
                           'font': j.font, 'size': j.size} for j in jobs[:args.max_cells]],
            })
            if err:
                info['error'] = err
            print(json.dumps(info, ensure_ascii=False, indent=1))
            return 0 if err is None else 1

        stats = hx.process_selection(app, lib, active, params, progress_cb=None)
        info.update({'ok': not stats.get('errors'), 'progid': progid, 'stats': stats})
        print(json.dumps(info, ensure_ascii=False, indent=1))
        return 0 if not stats.get('errors') else 1
    except hx.SpreadsheetError as e:
        print(json.dumps({'ok': False, 'error': str(e), **info}, ensure_ascii=False, indent=1))
        return 2


if __name__ == '__main__':
    sys.exit(main())
