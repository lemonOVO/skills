#!/usr/bin/env python3
"""APK 侦察：dex 清单 / 加固特征 / 广告 SDK 命中 / Ad 组件。

用法: python apk_recon.py app.apk [--strings]
"""
import sys, re, zipfile
from collections import Counter

PACKERS = {
    'libjiagu': '360 加固', 'libjiagu64': '360 加固', 'libshella': 'Bangcle',
    'libDexHelper': 'DexHelper/腾讯乐固', 'libprotectClass': '顶像',
    'libmobisec': '阿里聚安全', 'libciyuansec': '自由盾 ciyuansec',
    'libnesec': '网易易盾', 'libtup': '腾讯',
}
AD_SDKS = {
    'com/bytedance/sdk/openadsdk': '穿山甲 Pangle', 'com/qq/e/': '优量汇 GDT',
    'com/kwad/': '快手', 'com/baidu/mobads': '百度', 'com/mintegral': 'Mintegral',
    'com/sigmob': 'Sigmob', 'com/vungle': 'Vungle', 'com/applovin': 'AppLovin',
    'com/unity3d/ads': 'Unity Ads', 'com/bytedance/msdk': '穿山甲 Mediation',
}

def main(path):
    z = zipfile.ZipFile(path)
    names = z.namelist()
    dexes = [n for n in names if re.fullmatch(r'classes\d*\.dex', n)]
    dexes.sort(key=lambda n: (len(n), n))

    print('== 基本信息 ==')
    print('包体 %.1f MB, 条目 %d' % (sum(i.file_size for i in z.infolist()) / 1048576, len(names)))
    print('== dex ==')
    for n in dexes:
        print('  %-14s %8d' % (n, z.getinfo(n).file_size))
    if len(dexes) == 1 and z.getinfo(dexes[0]).file_size < 30000:
        print('  ! 单 dex 且极小 -> 高度可疑加固')

    print('== 加固特征 ==')
    hit = 0
    for n in names:
        for k, v in PACKERS.items():
            if k in n:
                print('  %-24s %s' % (n, v)); hit += 1
    assets = [n for n in names if n.startswith('assets/') and (n.endswith('.data') or '.czl' in n)]
    for n in assets[:10]:
        print('  %-40s %8d  <- 疑似加密载荷' % (n, z.getinfo(n).file_size))
    if not hit and not assets:
        print('  (无明显加固特征)')

    print('== 广告 SDK 命中（按 dex 字符串统计） ==')
    for n in dexes:
        d = z.read(n)
        row = []
        for sig, label in AD_SDKS.items():
            c = d.count(sig.encode())
            if c: row.append('%s=%d' % (label, c))
        if row: print('  %-14s %s' % (n, '  '.join(row)))

    print('== 含 Ad 的组件（manifest 快照） ==')
    try:
        mf = z.read('AndroidManifest.xml').decode('utf-16le', 'ignore')
        acts = sorted(set(re.findall(r'[A-Za-z0-9_.]*Ad[A-Za-z0-9_.]*', mf)))
        for a in acts[:20]:
            if len(a) > 8: print('  ' + a)
    except Exception as e:
        print('  解析 manifest 失败:', e)

    if '--strings' in sys.argv:
        print('== 高频广告/会员字样（辅助定位文案） ==')
        d = b''.join(z.read(n) for n in dexes)
        for kw in ['会员', 'VIP', '广告', '解锁', '开通']:
            print('  %s: %d' % (kw, d.count(kw.encode('utf8')) + d.count(kw.encode('utf-16le'))))

if __name__ == '__main__':
    if len(sys.argv) < 2:
        print(__doc__); sys.exit(1)
    main(sys.argv[1])
