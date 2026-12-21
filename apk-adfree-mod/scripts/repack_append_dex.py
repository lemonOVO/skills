#!/usr/bin/env python3
"""原 APK + 补丁 dex 附加封装（保留壳/资源/manifest 原样）。

用法:
  python repack_append_dex.py app.apk out.apk d1.dex d2.dex ...
规则:
  - 第 1 个 dex 作为 classes2.dex，第 2 个 classes3.dex ...
  - 原 APK 里的 classes*.dex 保留（通常是壳的 loader），不覆盖
  - 清掉旧签名文件 (META-INF/*.SF|RSA|DSA|EC|MAN)，避免重签冲突
  - dex 顺序必须与原始 App 一致，否则同名类命中的是原 dex -> 补丁失效
"""
import sys, os, re, zipfile

def main():
    if len(sys.argv) < 4:
        print(__doc__); sys.exit(1)
    src, dst, dexes = sys.argv[1], sys.argv[2], sys.argv[3:]
    for p in dexes:
        d = open(p, 'rb').read(4)
        assert d == b'dex\n', '非法 dex: %s' % p

    zin = zipfile.ZipFile(src)
    have = {n for n in zin.namelist() if re.fullmatch(r'classes\d*\.dex', n)}
    zout = zipfile.ZipFile(dst, 'w', zipfile.ZIP_DEFLATED)
    skipped = 0
    for it in zin.infolist():
        n = it.filename
        if n.startswith('META-INF/') and n.split('.')[-1] in ('SF', 'RSA', 'DSA', 'EC', 'MAN'):
            skipped += 1
            continue
        zout.writestr(it, zin.read(n))
    for k, p in enumerate(dexes):
        name = 'classes%d.dex' % (k + 2)
        zout.writestr(name, open(p, 'rb').read())
        print('  %-14s <- %s (%d bytes)' % (name, os.path.basename(p), os.path.getsize(p)))
    zout.close()
    print('built %s  %.1f MB  (dropped %d signature entries, kept %d original dex)'
          % (dst, os.path.getsize(dst) / 1048576, skipped, len(have)))

if __name__ == '__main__':
    main()
