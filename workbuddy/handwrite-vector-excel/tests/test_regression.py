# -*- coding: utf-8 -*-
"""HandyWriteExcel 确定性回归测试（不依赖 WPS / Excel）。

覆盖交接报告第十章第 3 项并持续追加：
  * v4 标定：沿用 v3 默认参数（scale 150 / bold 0 / global_scale 0.78 / thin_factor 0 / big_* 中性 / jitter 35），
    输出笔迹一律纯黑（忽略单元格字体色），合并大格自动增强 vec_angle/vec_baseline/cell_jitter（1→4 / 1→2.5 / 35→45）
  * 与文档、SKILL.md、GUI 默认值一致；默认字体库 C9~C16
  * 固定 seed 可逐像素复现（报告风险表：「在 RenderParams 传入 seed」）
  * 多字体视觉归一化系数 k / 位移与报告实测一致（基准=最矮字体）
  * 窄列矮行 + WrapText 强制单行、笔迹不出格（安全边距 2.2pt / 1.6pt）
  * setup_env.py：--fonts all 写 C9~C16；仅 --fonts myhand 才写/移动个人手写体
  * 重复注入（HW_ 替代文字）、合并格图片名前缀匹配、多窗口防连错、加粗/腐蚀/字号缩放

运行：
  python -m unittest discover -s tests -v
"""
import os
import sys
import inspect
import json
import shutil
import tempfile
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for cand in (ROOT, os.path.join(ROOT, 'scripts')):
    if os.path.exists(os.path.join(cand, 'hw_core.py')) and cand not in sys.path:
        sys.path.insert(0, cand)

import hw_core as hc  # noqa: E402
import hw_excel as hx  # noqa: E402

# 报告 18:20 实测的归一化系数（容差由字体轮廓亚像素离散化决定）
REPORT_K = {
    'C9-Regular.ttf': 0.739, 'C10-Regular.ttf': 0.757, 'C11-Regular.ttf': 0.753,
    'C12-Regular.ttf': 0.690, 'C13-Regular.ttf': 0.772, 'C14-Regular.ttf': 0.724,
    'C15-Regular.ttf': 0.717, 'C16-Regular.ttf': 0.726,
}


def _find_font_dir():
    for d in (r'D:/front/new',):
        if os.path.isdir(d) and os.path.exists(os.path.join(d, 'MyHand-Regular-v2.ttf')):
            return d
    for cand in (os.path.join(ROOT, 'assets', 'fonts'),):
        if os.path.isdir(cand):
            return cand
    return None


FONT_DIR = _find_font_dir()


def _font_pool():
    assert FONT_DIR, '找不到手写字体目录'
    lib = hc.FontLibrary()
    lib.scan([FONT_DIR])
    recs = []
    for fn in ('C9-Regular.ttf', 'C10-Regular.ttf', 'C11-Regular.ttf', 'C12-Regular.ttf',
               'C13-Regular.ttf', 'C14-Regular.ttf', 'C15-Regular.ttf', 'C16-Regular.ttf',
               'MyHand-Regular-v2.ttf'):
        r = lib.get_rec(fn)
        if r is not None:
            recs.append(r)
    return lib, recs


class DefaultsTest(unittest.TestCase):
    def test_documented_defaults(self):
        # v4 标定（2026-12-24）：沿用 v3（2026-12-23 17:30 对照本人手写原稿）的默认参数，
        #   新增纯黑输出与合并大格增强；全局默认值：C9~C16 八款 + 原始轮廓粗细，vec_bold=0，
        #   global_scale=0.78，vec_scale=150；thin_factor/base_thin=0、big_* 中性。
        self.assertEqual(hc.DEFAULT_VEC_SETTINGS, {
            'vec_intensity': 6, 'vec_scale': 150, 'vec_angle': 1, 'vec_baseline': 1, 'vec_spacing': 0,
            'vec_bold': 0, 'global_scale': 0.78, 'ink_height_ratio': 1.0,
            'thin_factor': 0.0, 'base_thin': 0.0, 'thin_mix': 1.0,
            'big_ink_lighten': 0.0, 'big_ink_alpha': 1.0,
            'big_edge_cut': 0.0, 'big_edge_gain': 1.0,
        })
        self.assertEqual(hc.SETTINGS_VERSION, 4)
        self.assertEqual(hc.DEFAULT_FONT_FILES, (
            'C9-Regular.ttf', 'C10-Regular.ttf', 'C11-Regular.ttf', 'C12-Regular.ttf',
            'C13-Regular.ttf', 'C14-Regular.ttf', 'C15-Regular.ttf', 'C16-Regular.ttf'))
        self.assertEqual(hc.pick_default_fonts(['MyHand-Regular-v2.ttf', 'C10-Regular.ttf', 'C9-Regular.ttf']),
                         ['C9-Regular.ttf', 'C10-Regular.ttf'])
        self.assertEqual(hc.pick_default_fonts(['MyHand-Regular-v2.ttf', 'Other-Regular.ttf']),
                         ['Other-Regular.ttf'])
        self.assertEqual(hc.pick_default_fonts(['MyHand-Regular-v2.ttf']), ['MyHand-Regular-v2.ttf'])
        p = hc.RenderParams()
        self.assertEqual((p.vec_intensity, p.vec_scale, p.vec_angle, p.vec_baseline, p.vec_spacing,
                          p.cell_jitter, p.vec_bold, p.global_scale, p.thin_factor, p.base_thin,
                          p.thin_mix, p.ink_height_ratio),
                         (6.0, 150.0, 1.0, 1.0, 0.0, 35.0, 0.0, 0.78, 0.0, 0.0, 1.0, 1.0))
        p2 = hc.RenderParams.from_settings({})
        self.assertEqual((p2.vec_scale, p2.vec_intensity, p2.cell_jitter, p2.vec_bold, p2.global_scale),
                         (150.0, 6.0, 35.0, 0.0, 0.78))
        # 部分设置只覆盖给出的键，其余取文档默认值
        p3 = hc.RenderParams.from_settings({'vec_scale': 120})
        self.assertEqual((p3.vec_scale, p3.vec_intensity, p3.cell_jitter, p3.global_scale),
                         (120.0, 6.0, 35.0, 0.78))
        p4 = hc.RenderParams.from_settings({'vec_bold': 22})
        self.assertEqual((p4.vec_scale, p4.vec_bold, p4.global_scale), (150.0, 22.0, 0.78))
        # 新参数从配置读入并按 VEC_RANGES 夹紧
        p5 = hc.RenderParams.from_settings({'global_scale': 5.0, 'thin_factor': -3, 'big_edge_gain': 9,
                                            'cell_jitter': 999})
        self.assertEqual((p5.global_scale, p5.thin_factor, p5.big_edge_gain, p5.cell_jitter),
                         (1.3, 0.0, 3.0, 100.0))
        # 与本人手写最终配置完全一致的 settings 字典应还原出相同参数
        final_cfg = {
            'vec_intensity': 6, 'vec_scale': 150, 'vec_angle': 1, 'vec_baseline': 1, 'vec_spacing': 0,
            'vec_bold': 0, 'cell_jitter': 35, 'ink_height_ratio': 1.0, 'thin_factor': 0.0,
            'thin_mix': 1.0, 'big_ink_lighten': 0.0, 'big_ink_alpha': 1.0,
            'big_edge_cut': 0.0, 'big_edge_gain': 1.0, 'global_scale': 0.78,
        }
        p6 = hc.RenderParams.from_settings(final_cfg, seed=123)
        self.assertEqual((p6.vec_scale, p6.vec_bold, p6.global_scale, p6.thin_factor, p6.cell_jitter),
                         (150.0, 0.0, 0.78, 0.0, 35.0))
        # clone 也要带上新参数
        c = p.clone(seed=1)
        self.assertEqual((c.vec_bold, c.global_scale, c.thin_factor, c.big_edge_cut), (0.0, 0.78, 0.0, 0.0))
        # v4 合并大格增强：默认 1/1/35 -> 4/2.5/45，其余参数与 seed 保持不变
        q = p.for_merged_cell()
        self.assertEqual((q.vec_angle, q.vec_baseline, q.cell_jitter), (4.0,2.5,45.0))
        self.assertEqual((q.vec_intensity, q.vec_scale, q.vec_bold, q.global_scale), (6.0,150.0,0.0,0.78))
        # 0 值保持关闭，不被大格加成重新打开
        z = hc.RenderParams(vec_angle=0, vec_baseline=0, cell_jitter=0)
        self.assertIs(z.for_merged_cell(), z)
        self.assertEqual((z.for_merged_cell().vec_angle, z.for_merged_cell().vec_baseline,
                          z.for_merged_cell().cell_jitter), (0.0, 0.0, 0.0))
        # 自定义值按范围夹紧后叠加
        hi = hc.RenderParams(vec_angle=30, vec_baseline=4, cell_jitter=100)
        self.assertEqual((hi.for_merged_cell().vec_angle, hi.for_merged_cell().vec_baseline,
                          hi.for_merged_cell().cell_jitter), (30.0, 4.0, 100.0))


class BlackAndMergedCellTest(unittest.TestCase):
    """v4 注入行为：标红只作目标标记、结果纯黑；合并大格自动增强波动/倾斜。"""

    def test_excel_injection_forces_black_and_marks_merged(self):
        src = inspect.getsource(hx.collect_jobs)
        self.assertIn('j.rgb = (0, 0, 0)', src)
        self.assertNotIn('Font.Color', src)
        self.assertIn('j.merged = merged', src)
        proc = inspect.getsource(hx.process_selection)
        self.assertIn('for_merged_cell', proc)
        self.assertIn("cell_jitter=getattr(cell_params, 'cell_jitter'", proc)


class SeedDeterminismTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib, cls.recs = _font_pool()
        if not cls.recs:
            raise unittest.SkipTest('无可用字体')

    def _render(self, seed):
        p = hc.RenderParams(seed=seed)
        img, conv, total = hc.render_cell_image('340.1', self.lib, self.recs, p,
                                                cell_w_pt=37.5, cell_h_pt=19.5, font_size_pt=10.5)
        return np.array(img), conv, total

    def test_same_seed_identical(self):
        a, ca, ta = self._render(42)
        b, cb, tb = self._render(42)
        self.assertTrue(np.array_equal(a, b))
        self.assertEqual((ca, ta), (5, 5))

    def test_different_seed_differs(self):
        a, _, _ = self._render(42)
        c, _, _ = self._render(43)
        self.assertFalse(np.array_equal(a, c))

    def test_derive_seed_stable(self):
        self.assertEqual(hc.derive_seed(42, 2, 3), hc.derive_seed(42, 2, 3))
        self.assertNotEqual(hc.derive_seed(42, 2, 3), hc.derive_seed(42, 2, 4))
        # 克隆参数按单元格 seed 独立、可复现
        p = hc.RenderParams(seed=7)
        p1 = p.clone(seed=hc.derive_seed(p.seed, 2, 3))
        p2 = p.clone(seed=hc.derive_seed(p.seed, 2, 3))
        i1 = np.array(hc.render_cell_image('425.2', self.lib, self.recs, p1, 37.5, 19.5, font_size_pt=10.5)[0])
        i2 = np.array(hc.render_cell_image('425.2', self.lib, self.recs, p2, 37.5, 19.5, font_size_pt=10.5)[0])
        self.assertTrue(np.array_equal(i1, i2))


class FontNormTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib, cls.recs = _font_pool()

    def test_single_font_no_norm(self):
        self.assertEqual(hc.compute_font_norms(self.recs[:1]), {})

    def test_nine_font_norms_match_report(self):
        by_name = {r.filename: r for r in self.recs}
        if 'MyHand-Regular-v2.ttf' not in by_name:
            self.skipTest('缺少 MyHand-Regular-v2.ttf')
        norms = hc.compute_font_norms(self.recs)
        self.assertEqual(len(norms), len(self.recs))
        k_my, shift_my = norms['MyHand-Regular-v2.ttf']
        self.assertAlmostEqual(k_my, 1.0, places=6)
        self.assertAlmostEqual(shift_my, 0.0, places=6)
        checked = 0
        for fn, ref_k in REPORT_K.items():
            if fn not in norms:
                continue
            k, _shift = norms[fn]
            self.assertAlmostEqual(k, ref_k, delta=0.02, msg=fn)
            self.assertLess(k, 1.0)
            checked += 1
        if checked == 0:
            self.skipTest('本环境只有个人手写体，无 C9~C16')

    def test_mixed_ink_height_uniform(self):
        """混用后各字体数字的实际墨迹高度应接近同一基准（不再忽大忽粗）。"""
        if len(self.recs) < 2:
            self.skipTest('单字体无需归一化')
        norms = hc.compute_font_norms(self.recs)
        heights = []
        for r in self.recs:
            k, shift = norms.get(r.filename, (1.0, 0.0))
            hs = []
            for ch in '0123456789':
                cs = r.outline(ch)
                if not cs:
                    continue
                p = np.vstack(cs)
                p = np.stack([p[:, 0] * k, p[:, 1] * k + shift], axis=1)
                hs.append((p[:, 1].max() - p[:, 1].min()) / float(r.upem))
            if hs:
                heights.append(float(np.median(hs)))
        self.assertGreater(len(heights), 1)
        self.assertLess(max(heights) / min(heights), 1.06)


class BoundsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib, cls.recs = _font_pool()
        if not cls.recs:
            raise unittest.SkipTest('无可用字体')

    def _alpha(self, seed, text='340.1', w=37.5, h=19.5):
        p = hc.RenderParams(seed=seed)
        img, conv, total = hc.render_cell_image(text, self.lib, self.recs, p, w, h,
                                                font_size_pt=10.5, h_align='center', v_align='center',
                                                wrap=True, is_numeric=True)
        return np.array(img)[..., 3].astype(np.float32) / 255.0

    def test_no_ink_in_safe_margin_narrow_cells(self):
        """窄列 37.5pt × 矮行 19.5pt（开启自动换行）：墨迹全部落在安全边距内，不压线不裁字。"""
        for seed in range(20):
            a = self._alpha(seed)
            H, W = a.shape
            mx, my = max(2.2 * 4, 4.0), max(1.6 * 4, 3.0)  # 渲染分辨率 4px/pt 下的安全边距（最终 2.2pt / 1.6pt）
            self.assertEqual(a[:, :int(mx) - 1].max(), 0.0, 'seed=%d 左边距有墨迹' % seed)
            self.assertEqual(a[:, W - int(mx) + 1:].max(), 0.0, 'seed=%d 右边距有墨迹' % seed)
            self.assertEqual(a[:int(my) - 1, :].max(), 0.0, 'seed=%d 上边距有墨迹' % seed)
            self.assertEqual(a[H - int(my) + 1:, :].max(), 0.0, 'seed=%d 下边距有墨迹' % seed)
            ys, xs = np.where(a > 0.05)
            self.assertGreater(len(xs), 0)
            # 单行：墨迹高度不超过行高 88%（v2 字号放大后单行最高约 0.80；折成两行会超过 100%）
            self.assertLess((ys.max() - ys.min() + 1) / float(H), 0.88, 'seed=%d 疑似折行/过大' % seed)

    def test_no_overflow_various_sizes(self):
        cases = [(50.25, 18.0, '1234.5'), (37.5, 19.5, '79~58'), (60.0, 18.0, '0.075mm'), (30.0, 15.0, '100')]
        for (w, h, text) in cases:
            for seed in range(6):
                p = hc.RenderParams(seed=seed)
                img, _c, _t = hc.render_cell_image(text, self.lib, self.recs, p, w, h,
                                                   font_size_pt=10.5, wrap=True, is_numeric=True)
                a = np.array(img)[..., 3]
                H, W = a.shape
                self.assertEqual(a[0, :].max(), 0)
                self.assertEqual(a[-1, :].max(), 0)
                self.assertEqual(a[:, 0].max(), 0)
                self.assertEqual(a[:, -1].max(), 0)

    def test_cell_jitter_moves_content(self):
        """格内浮动应产生不同的落笔位置（不是每格都对齐正中）。"""
        xs = []
        for seed in range(12):
            a = self._alpha(seed, text='866.1', w=50.25, h=19.5)
            _ys, xx = np.where(a > 0.05)
            xs.append((xx.min() + xx.max()) / 2.0)
        self.assertGreater(max(xs) - min(xs), 2.0)


class CollectJobsSignatureTest(unittest.TestCase):
    def test_collect_jobs_accepts_fonts_arg(self):
        """--dry-run 能拿到字体池：collect_jobs 必须显式接受 active_fonts。"""
        import inspect
        sig = inspect.signature(hx.collect_jobs)
        self.assertIn('active_fonts', sig.parameters)
        self.assertEqual(sig.parameters['active_fonts'].default, None)


class SetupEnvTest(unittest.TestCase):
    """在临时 APPDATA + 临时字体目录里跑 setup_env.py，不触碰真实配置。"""

    def setUp(self):
        self.script = None
        for cand in (os.path.join(ROOT, 'scripts', 'setup_env.py'), os.path.join(ROOT, 'setup_env.py')):
            if os.path.exists(cand):
                self.script = cand
                break
        if not self.script:
            self.skipTest('无 setup_env.py')
        assets = os.path.join(os.path.dirname(os.path.dirname(self.script)), 'assets', 'fonts')
        if not os.path.exists(os.path.join(assets, 'MyHand-Regular-v2.ttf')):
            self.skipTest('无 assets/fonts 内置字体')
        if not FONT_DIR:
            self.skipTest('无字体目录')
        self.tmp = tempfile.mkdtemp(prefix='hw_setup_test_')
        self.appdata = os.path.join(self.tmp, 'appdata')
        self.font_dir = os.path.join(self.tmp, 'front', 'new')
        os.makedirs(os.path.join(self.appdata, 'TPS_Pro_v10'))
        os.makedirs(self.font_dir)
        # 造 3 款字体：内置手写体 + C9 + C10
        shutil.copyfile(os.path.join(assets, 'MyHand-Regular-v2.ttf'),
                        os.path.join(self.font_dir, 'MyHand-Regular-v2.ttf'))
        for fn in ('C9-Regular.ttf', 'C10-Regular.ttf'):
            src = os.path.join(FONT_DIR, fn)
            if os.path.exists(src):
                shutil.copyfile(src, os.path.join(self.font_dir, fn))
        cfg_dir = os.path.join(self.appdata, 'TPS_Pro_v10')
        with open(os.path.join(cfg_dir, 'config.ini'), 'w', encoding='utf-8') as f:
            f.write('[General]\nfont_dirs=%s\n' % self.font_dir.replace('\\', '/'))
        with open(os.path.join(cfg_dir, 'default.tps'), 'w', encoding='utf-8') as f:
            json.dump({'settings': {'vec_scale': 100}, 'fonts': [{'name': 'old.ttf'}]}, f)
        self.cfg_dir = cfg_dir

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _run(self, *args):
        import subprocess
        env = dict(os.environ)
        env['APPDATA'] = self.appdata
        r = subprocess.run([sys.executable, self.script] + list(args), env=env,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        out = r.stdout.decode('utf-8', 'replace')
        self.assertEqual(r.returncode, 0, out)
        with open(os.path.join(self.cfg_dir, 'handywrite_excel.json'), 'r', encoding='utf-8') as f:
            our = json.load(f)
        with open(os.path.join(self.cfg_dir, 'default.tps'), 'r', encoding='utf-8') as f:
            tps = json.load(f)
        return out, our, tps

    def test_default_all_fonts_and_no_move(self):
        out, our, tps = self._run('--move-old-fonts')
        # 默认 all 模式只写 C9~C16（最终标定字体库，不含 MyHand）
        self.assertEqual(our['fonts'], ['C9-Regular.ttf', 'C10-Regular.ttf'])
        self.assertEqual([f['name'] for f in tps['fonts']], our['fonts'])
        self.assertEqual(our['settings']['vec_scale'], 150)
        self.assertEqual(our['settings']['vec_bold'], 0)
        self.assertEqual(our['settings']['global_scale'], 0.78)
        self.assertEqual(our.get('settings_v'), 4)
        self.assertEqual(tps['settings']['vec_scale'], 150)
        self.assertEqual(tps['settings']['global_scale'], 0.78)
        # 默认 all 模式下 --move-old-fonts 不应把混用所需的 C 字体移走
        self.assertTrue(os.path.exists(os.path.join(self.font_dir, 'C9-Regular.ttf')))
        self.assertIn('不移动任何字体', out)

    def test_myhand_mode(self):
        out, our, tps = self._run('--fonts', 'myhand')
        self.assertEqual(our['fonts'], ['MyHand-Regular-v2.ttf'])
        self.assertEqual(len(tps['fonts']), 1)
        # 只用手写体模式下未加 --move-old-fonts 时也不移动文件
        self.assertTrue(os.path.exists(os.path.join(self.font_dir, 'C9-Regular.ttf')))

    def test_myhand_move_old_fonts(self):
        out, our, tps = self._run('--fonts', 'myhand', '--move-old-fonts')
        self.assertEqual(our['fonts'], ['MyHand-Regular-v2.ttf'])
        self.assertFalse(os.path.exists(os.path.join(self.font_dir, 'C9-Regular.ttf')))
        backup = os.path.join(os.path.dirname(self.font_dir), '_old_fonts_disabled')
        self.assertTrue(os.path.exists(os.path.join(backup, 'C9-Regular.ttf')))
        self.assertTrue(os.path.exists(os.path.join(backup, 'C10-Regular.ttf')))
        self.assertTrue(os.path.exists(os.path.join(self.font_dir, 'MyHand-Regular-v2.ttf')))


if __name__ == '__main__':
    unittest.main(verbosity=2)

class ReInjectShapeTextTest(unittest.TestCase):
    """重复注入：HW_ 图片的 AlternativeText 保存原文字，再次扫描可原样取回。"""

    def test_shape_text_roundtrip(self):
        for text, is_num in [('866.1', True), ('4.8%', True), ('12', False), ('中文 12.5', False)]:
            alt = hx.encode_shape_text(text, is_num)
            self.assertTrue(alt.startswith(hx.ALT_PREFIX))
            self.assertLessEqual(len(alt), 250)
            class _S(object):
                AlternativeText = alt
            self.assertEqual(hx.decode_shape_text(_S()), (text, is_num))

    def test_legacy_alt_returns_none(self):
        class _S(object):
            AlternativeText = 'hwe_50054f832be044b6925f0383d6b39a25'
        self.assertIsNone(hx.decode_shape_text(_S()))

    def test_broken_alt_returns_none(self):
        class _S(object):
            AlternativeText = hx.ALT_PREFIX + 'not-base64!!'
        self.assertIsNone(hx.decode_shape_text(_S()))

    def test_collect_jobs_returns_image_count(self):
        """collect_jobs 需要返回 skipped_image，供界面区分「空单元格」和「已是旧版图片」。"""
        src = inspect.getsource(hx.collect_jobs)
        self.assertIn('skipped_image', src)
        self.assertIn('replace_shape', src)

class MergedShapeLookupTest(unittest.TestCase):
    """合并单元格的图片名为 HW_<左上>_<右下>，重复注入必须按前缀找回旧图且用真实名字替换。"""

    def test_find_hw_shape_exact_and_merged(self):
        a, b, c = object(), object(), object()
        shapes = {'HW_B13': a, 'HW_B29_E29': b, 'HW_B291_E291': c}
        self.assertIs(hx.find_hw_shape(shapes, 'B13'), a)
        self.assertIs(hx.find_hw_shape(shapes, 'B29'), b)      # 合并格：HW_B29_ 前缀
        self.assertIsNone(hx.find_hw_shape(shapes, 'B2'))      # 不能误配 B29 / B291
        self.assertIsNone(hx.find_hw_shape(shapes, 'C29'))

    def test_replace_name_uses_real_shape_name(self):
        src = inspect.getsource(hx.collect_jobs)
        self.assertIn('replace_name = str(sh.Name)', src)

class MultiWindowGuardTest(unittest.TestCase):
    """多个 WPS 窗口时防连错：窗口标题去掉 WPS 后缀后应与 COM ActiveWorkbook 名称一致。"""

    def test_clean_window_title(self):
        self.assertEqual(hx._clean_window_title('CJL262400001 - 副本.xlsx - WPS Office'), 'CJL262400001 - 副本.xlsx')
        self.assertEqual(hx._clean_window_title('CJL262400001.xlsx - WPS 表格'), 'CJL262400001.xlsx')
        self.assertEqual(hx._clean_window_title('Book1 - Excel'), 'Book1')

    def test_assert_foreground_target_exists(self):
        self.assertTrue(callable(hx.assert_foreground_target))
        src = inspect.getsource(hx.assert_foreground_target)
        self.assertIn('连接到的不是当前表格窗口', src)


class BoldTest(unittest.TestCase):
    """vec_bold 加粗：同一 seed 下笔画变粗，轮廓范围不变（不改变版面定位）。"""

    @classmethod
    def setUpClass(cls):
        cls.lib, cls.recs = _font_pool()
        if not cls.recs:
            raise unittest.SkipTest('无可用字体')

    def _alpha(self, bold, seed=5):
        p = hc.RenderParams(seed=seed, vec_bold=bold)
        img, _c, _t = hc.render_cell_image('425.2', self.lib, self.recs, p, 38.25, 18.95,
                                           font_size_pt=10.0, h_align='center', v_align='center',
                                           is_numeric=True, dpi_scale=300 / 72.0)
        return np.array(img)[..., 3].astype(np.float32) / 255.0

    def test_bold_adds_ink_same_extent(self):
        a0 = self._alpha(0)
        a22 = self._alpha(22)
        i0 = a0 > 0.4
        i22 = a22 > 0.4
        self.assertGreater(int(i22.sum()), int(i0.sum()) * 1.15)
        ys0, xs0 = np.where(i0)
        ys1, xs1 = np.where(i22)
        # 加粗只是在轮廓两侧各扩一点（约 0.5px@288dpi，3-4px 边缘），不改变位置
        self.assertLessEqual(abs(int(ys1.min()) - int(ys0.min())), 3)
        self.assertLessEqual(abs(int(ys1.max()) - int(ys0.max())), 3)
        self.assertLessEqual(abs(int(xs1.min()) - int(xs0.min())), 3)
        self.assertLessEqual(abs(int(xs1.max()) - int(xs0.max())), 3)

    def test_bold_stays_inside_cell(self):
        for bold in (22, 100):
            for seed in range(8):
                a = self._alpha(bold, seed)
                self.assertEqual(float(a[0, :].max()), 0.0, 'bold=%d seed=%d 上边出格' % (bold, seed))
                self.assertEqual(float(a[-1, :].max()), 0.0, 'bold=%d seed=%d 下边出格' % (bold, seed))
                self.assertEqual(float(a[:, 0].max()), 0.0, 'bold=%d seed=%d 左边出格' % (bold, seed))
                self.assertEqual(float(a[:, -1].max()), 0.0, 'bold=%d seed=%d 右边出格' % (bold, seed))

    def test_rasterize_dilate_unit(self):
        sq = [np.array([[10.0, 10.0], [20.0, 10.0], [20.0, 20.0], [10.0, 20.0], [10.0, 10.0]])]
        a0 = hc.rasterize_contours(sq, 40, 40, ss=4, dilate_px=0)
        a1 = hc.rasterize_contours(sq, 40, 40, ss=4, dilate_px=1.0)
        self.assertAlmostEqual(float(a0.sum()), 100.0, delta=12.0)
        self.assertGreater(float(a1.sum()), float(a0.sum()) * 1.15)


class ConfigMigrationTest(unittest.TestCase):
    """旧版 handywrite_excel.json（v1/v2 旧标定）升级后应改用 v3 最终标定默认值，字体勾选保留。"""

    def test_gui_source_migrates_old_settings(self):
        # 该测试环境的 Python 可能没有 tkinter，直接读源码检查（不 import hw_gui）
        gui_path = os.path.join(ROOT, 'hw_gui.py')
        if not os.path.exists(gui_path):
            self.skipTest('无 hw_gui.py')
        with open(gui_path, 'r', encoding='utf-8') as f:
            gui_src = f.read()
        self.assertIn('settings_v', gui_src)
        self.assertIn('SETTINGS_VERSION', gui_src)
        self.assertIn("('vec_bold', '笔迹粗细 (加粗)', 0, 100, True)", gui_src)
        self.assertIn("('global_scale', '字号缩放 %', 40, 130, 78)", gui_src)
        self.assertIn("'settings_v': hc.SETTINGS_VERSION", gui_src)
        self.assertIn('pick_default_fonts', gui_src)


class FinalCalibrationTest(unittest.TestCase):
    """v3 最终标定的渲染行为：全局字号缩放、腐蚀（变细）与默认字体库。"""

    @classmethod
    def setUpClass(cls):
        cls.lib, cls.recs = _font_pool()
        if not cls.recs:
            raise unittest.SkipTest('无可用字体')

    def _render(self, text='340.1', w=38.25, h=18.95, **kw):
        p = hc.RenderParams(seed=11, **kw)
        img, _c, _t = hc.render_cell_image(text, self.lib, self.recs, p, w, h,
                                           font_size_pt=10.0, h_align='center', v_align='center',
                                           is_numeric=True)
        return np.array(img)[..., 3].astype(np.float32) / 255.0

    def _ink_h(self, a):
        ys = np.where(a > 0.4)[0]
        return int(ys.max() - ys.min() + 1)

    def test_global_scale_shrinks_ink(self):
        h_full = self._ink_h(self._render(global_scale=1.0))
        h_078 = self._ink_h(self._render(global_scale=0.78))
        self.assertLess(h_078, h_full)
        self.assertAlmostEqual(h_078 / float(h_full), 0.78, delta=0.08)

    def test_default_ink_height_close_to_handwriting(self):
        """最终默认（150/0/0.78）下小格字高约占格高 64%（对照本人手写约 64%）。"""
        a = self._render(global_scale=0.78, vec_scale=150, vec_bold=0)
        H = float(a.shape[0])
        self.assertGreater(self._ink_h(a) / H, 0.50)
        self.assertLess(self._ink_h(a) / H, 0.75)

    def test_erode_thins_strokes(self):
        sq = [np.array([[10.0, 10.0], [20.0, 10.0], [20.0, 20.0], [10.0, 20.0], [10.0, 10.0]])]
        a0 = hc.rasterize_contours(sq, 40, 40, ss=4, dilate_px=0)
        a1 = hc.rasterize_contours(sq, 40, 40, ss=4, dilate_px=-1.0)
        self.assertLess(float(a1.sum()), float(a0.sum()) * 0.85)
        self.assertGreater(float(a1.sum()), 0.0)

    def test_thin_mix_blends_continuously(self):
        sq = [np.array([[10.0, 10.0], [20.0, 10.0], [20.0, 20.0], [10.0, 20.0], [10.0, 10.0]])]
        a_full = hc.rasterize_contours(sq, 40, 40, ss=4, dilate_px=0)
        a_thin = hc.rasterize_contours(sq, 40, 40, ss=4, dilate_px=-0.5)
        self.assertLess(float(a_thin.sum()), float(a_full.sum()))

    def test_default_settings_stay_inside_cells(self):
        """最终默认参数：宽 38.25pt × 高 18.95pt 小格与大格（27pt 行）都不出格。"""
        for h_pt in (18.95, 24.0, 27.0):
            for seed in range(4):
                p = hc.RenderParams(seed=seed)
                img, _c, _t = hc.render_cell_image('6659.5', self.lib, self.recs, p, 38.25, h_pt,
                                                   font_size_pt=10.0, h_align='center', v_align='center',
                                                   is_numeric=True)
                a = np.array(img)[..., 3]
                self.assertEqual(int(a[0, :].max()), 0, 'h=%.1f seed=%d 上边出格' % (h_pt, seed))
                self.assertEqual(int(a[-1, :].max()), 0, 'h=%.1f seed=%d 下边出格' % (h_pt, seed))
                self.assertEqual(int(a[:, 0].max()), 0, 'h=%.1f seed=%d 左边出格' % (h_pt, seed))
                self.assertEqual(int(a[:, -1].max()), 0, 'h=%.1f seed=%d 右边出格' % (h_pt, seed))
                self.assertLess((np.where(a > 40)[0].max() - np.where(a > 40)[0].min() + 1) / float(a.shape[0]),
                                0.9, 'h=%.1f seed=%d 疑似折行' % (h_pt, seed))
