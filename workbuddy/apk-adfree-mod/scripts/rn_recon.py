#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
rn_recon.py — 判断 APK 是不是 RN/Expo 包、bundle 是否可直接改

用法:
    python scripts/rn_recon.py app.apk

输出:
    - assets 里与 JS 相关的文件、体积、类型（Metro JS / Hermes 字节码）
    - 混淆特征（javascript-obfuscator 的 _0x 调用密度、字符串表数组）
    - 抓得到的接口常量 / 域名 / 广告关键词命中
    - 下一步建议（改 JS  /  先反混淆  /  这包是 Hermes 得换工具）
"""
import sys, os, re, zipfile, json

HERMES_MAGIC = b'\xc6\x1f\xbc\x03'
JS_HINTS = (b'__BUNDLE_START_TIME__', b'__d(function(', b'__DEV__')

AD_KW = [b'adv_type', b'float_ad', b'splash_top', b'pop1_list', b'ad_data',
         b'/advertise', b'ad_template', b'getAdData', b'ad_free']
API_RE = re.compile(rb'"(API_[A-Z0-9_]{3,})"')
HOST_RE = re.compile(rb'https?://[a-zA-Z0-9\-\.]{4,60}')


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    apk = sys.argv[1]
    if not zipfile.is_zipfile(apk):
        print('not a zip/apk:', apk)
        return 1

    z = zipfile.ZipFile(apk)
    names = z.namelist()

    js_like = [n for n in names
               if n.startswith('assets/') and n.lower().endswith(('.bundle', '.js', '.jsbundle'))]
    if not js_like:
        print('[!] assets 里没有 JS bundle —— 不是 RN/Expo 包，走 smali 流程')
        return 2

    for n in js_like:
        data = z.read(n)
        print('=' * 60)
        print('bundle:', n, 'size=%.2fMB' % (len(data) / 1024 / 1024))
        if data[:4] == HERMES_MAGIC:
            print('  类型: Hermes 字节码 —— 本 skill 的 JS 流程不适用')
            print('  下一步: hbctool / hermes-dec 反汇编后再改，或直接改 dex 里的宿主逻辑')
            continue
        if any(h in data[:4096] for h in JS_HINTS) or b'__d(function(' in data:
            print('  类型: Metro 打包的明文 JS（可直接改）')
        else:
            print('  类型: 疑似明文 JS / 未知头，先 head 看前 200 字节')

        obf = len(re.findall(rb'_0x[0-9a-f]{4,8}\(0x', data))
        mods = len(re.findall(rb'__d\(function\(', data))
        arrays = len(re.findall(rb'function _0x[0-9a-f]+\(\)\{var _0x[0-9a-f]+=\[', data))
        print('  模块数 __d(: %d' % mods)
        print('  混淆调用 _0x(0x: %d' % obf)
        print('  字符串表数组: %d' % arrays)
        if obf > 500 and arrays:
            print('  → javascript-obfuscator：先跑 scripts/rn_deob_bundle.js，否则改不动')

        hits = {k.decode(): data.count(k) for k in AD_KW if data.count(k)}
        if hits:
            print('  广告关键词:', json.dumps(hits, ensure_ascii=False))
        apis = sorted({m.decode() for m in API_RE.findall(data)})
        if apis:
            print('  API 常量(%d):' % len(apis), ', '.join(apis[:16]))
        hosts = sorted({m.decode() for m in HOST_RE.findall(data)})
        hosts = [h for h in hosts if not any(x in h for x in
                 ('w3.org', 'github.com', 'reactnative.dev', 'mozilla.org', 'npmjs'))]
        if hosts:
            print('  域名(%d):' % len(hosts), ', '.join(hosts[:12]))

    # RN 宿主线索
    print('=' * 60)
    if any(n.startswith('lib/') and 'hermes' in n for n in names):
        print('已有 libhermes.so → Hermes 引擎')
    if any(n.startswith('assets/') and n.endswith('.png') for n in names):
        pass
    print('下一步:')
    print('  1) python scripts/rn_recon.py 已确认是明文 Metro JS')
    print('  2) node scripts/rn_deob_bundle.js <bundle> out/     # 有混淆才需要')
    print('  3) node scripts/rn_patch_bundle.js --help            # 打补丁')
    print('  4) bash scripts/rn_repack_sign.sh base.apk bundle_patched.js out.apk')
    print('  5) bash scripts/autoinstall.sh out.apk               # 会点掉「继续安装」')
    print('详细方法论: references/react-native.md')
    return 0


if __name__ == '__main__':
    sys.exit(main())
