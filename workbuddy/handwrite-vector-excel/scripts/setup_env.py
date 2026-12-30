# -*- coding: utf-8 -*-
"""
setup_env.py — 把 skill 内置的个人手写体安装到字体目录，并写入 HandyWrite / Excel 工具配置。

做的事：
  1. 写 %APPDATA%\\TPS_Pro_v10\\handywrite_excel.json：最终标定默认参数 + 字体列表；
     --fonts all（默认）写入字体目录内 C9~C16 八款本人手写体（最终标定用它混用；
     若目录里一款 C 字体都没有，则退回写入全部可用字体）；--fonts myhand 只写内置个人手写体
     （同时把 assets/fonts/MyHand-Regular-v2.ttf 复制到字体目录）。
  2. 若存在 default.tps（HandyWrite Pro 原版配置），同步 vec_* 参数与字体列表（先备份一次）。
可选：--move-old-fonts 仅在 --fonts myhand 时生效：把字体目录里非 MyHand 的字体移到
      同级 _old_fonts_disabled 备份目录；默认 all 模式下不会移动任何字体（混用需要它们）。
"""
import os
import re
import sys
import json
import shutil
import argparse

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import hw_core as hc

# 默认渲染参数直接取引擎里的 v4 最终标定值（字形沿用 v3：vec_scale=150、vec_bold=0、global_scale=0.78、jitter=35；
# v4 输出强制纯黑、合并大格自动增强，均为引擎行为，不新增配置键）
DEFAULTS = dict(hc.DEFAULT_VEC_SETTINGS)
DEFAULTS['cell_jitter'] = hc.DEFAULT_CELL_JITTER
FONT_NAME = 'MyHand-Regular-v2.ttf'
MYHAND_DISPLAY = '我的手写体 Regular'


def _move_old_fonts(font_dir, backup):
    """把字体目录顶层的非 MyHand 字体移到备份目录（仅 --fonts myhand 时调用）。"""
    os.makedirs(backup, exist_ok=True)
    for fn in sorted(os.listdir(font_dir)):
        low = fn.lower()
        if low.endswith(('.ttf', '.otf', '.ttc')) and not fn.startswith('MyHand'):
            try:
                shutil.move(os.path.join(font_dir, fn), os.path.join(backup, fn))
                print('移出旧字体:', fn)
            except Exception as e:
                print('移动失败:', fn, e)


def _select_fonts(font_dir, mode):
    """返回 [(filename, display_name)]，顺序稳定。"""
    if mode == 'myhand':
        return [(FONT_NAME, MYHAND_DISPLAY)]
    lib = hc.FontLibrary()
    lib.scan([font_dir])

    def _nat(s):
        # 自然排序：C9, C10, ..., C16
        return [int(t) if t.isdigit() else t.lower() for t in re.split(r'(\d+)', s)]

    all_names = sorted(lib.discovered.keys(), key=_nat)
    # 默认只写 C9~C16 本人手写体（最终标定字体库，不含 MyHand）
    picked = sorted(set(fn for fn in all_names if fn in hc.DEFAULT_FONT_FILES), key=_nat)
    if not picked:
        picked = [fn for fn in all_names if not fn.startswith('MyHand')] or all_names
    out = []
    for fn in picked:
        if fn == FONT_NAME:
            out.append((fn, MYHAND_DISPLAY))
            continue
        rec = lib.get_rec(fn)
        out.append((fn, rec.display_name if rec is not None else os.path.splitext(fn)[0]))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--fonts', choices=('all', 'myhand'), default='all',
                    help='写入配置的字体集合：all=C9~C16 本人手写体库（默认，最终标定）；'
                         'myhand=仅个人手写体（会从 assets/fonts 安装 MyHand-Regular-v2.ttf）')
    ap.add_argument('--move-old-fonts', action='store_true',
                    help='仅与 --fonts myhand 连用：把字体目录内非 MyHand 字体移到同级 _old_fonts_disabled 备份')
    args = ap.parse_args()

    dirs = hc.load_config_ini_font_dirs() or [r'D:/front/new']
    font_dir = dirs[0]
    os.makedirs(font_dir, exist_ok=True)

    if args.fonts == 'myhand':
        src = os.path.join(os.path.dirname(HERE), 'assets', 'fonts', FONT_NAME)
        if not os.path.exists(src):
            print('找不到内置字体:', src)
            return 2
        dst = os.path.join(font_dir, FONT_NAME)
        try:
            shutil.copyfile(src, dst)
        except Exception as e:
            print('写入字体失败（可能有程序正占用，请先关闭 HandyWriteExcel.exe / HandyWrite Pro）：', e)
            return 2
        print('字体已安装:', dst)

    if args.move_old_fonts:
        if args.fonts == 'myhand':
            backup = os.path.join(os.path.dirname(os.path.normpath(font_dir)), '_old_fonts_disabled')
            _move_old_fonts(font_dir, backup)
        else:
            print('提示: 当前 --fonts all（C9~C16 本人手写体库），不移动任何字体；'
                  '如只要个人手写体请加 --fonts myhand --move-old-fonts')

    fonts = _select_fonts(font_dir, args.fonts)
    font_names = [fn for fn, _d in fonts]
    print('写入字体 %d 款:' % len(font_names), ', '.join(font_names))

    cfg_dir = hc.app_data_dir()
    os.makedirs(cfg_dir, exist_ok=True)
    our = {'settings': dict(DEFAULTS), 'fonts': font_names, 'settings_v': hc.SETTINGS_VERSION}
    with open(hc.our_config_path(), 'w', encoding='utf-8') as f:
        json.dump(our, f, ensure_ascii=False, indent=1)
    print('工具配置已写入:', hc.our_config_path())

    tps_path = hc.hw_default_tps()
    if os.path.exists(tps_path):
        try:
            with open(tps_path, 'r', encoding='utf-8-sig') as f:
                d = json.load(f)
            bak = tps_path + '.bak_before_skill'
            if not os.path.exists(bak):
                shutil.copyfile(tps_path, bak)
            d.setdefault('settings', {}).update({k: DEFAULTS[k] for k in
                                                 ('vec_intensity', 'vec_scale', 'vec_angle', 'vec_baseline',
                                                  'vec_spacing', 'vec_bold', 'global_scale')})
            d['fonts'] = [{'name': fn, 'display_name': disp, 'url': None} for fn, disp in fonts]
            with open(tps_path, 'w', encoding='utf-8') as f:
                json.dump(d, f, ensure_ascii=False, indent=1)
            print('已同步原版配置:', tps_path, '（备份 .bak_before_skill）')
        except Exception as e:
            print('同步 default.tps 失败（不影响使用）:', e)
    return 0


if __name__ == '__main__':
    sys.exit(main())
