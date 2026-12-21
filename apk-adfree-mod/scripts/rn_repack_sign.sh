#!/usr/bin/env bash
# rn_repack_sign.sh — 只替换 assets 里的 JS bundle，重打包 + 对齐 + 签名
#
# 用法:
#   bash scripts/rn_repack_sign.sh base.apk patched_bundle.js out.apk [workdir]
#
# 为什么要这么做（别用 apktool b）:
#   RN 包的业务全在 bundle 里，dex/资源/so 一个字节都不用动。
#   用 python zipfile 原样拷贝每个条目（保留 compress_type / date_time / external_attr），
#   只换 bundle、删掉旧签名文件，几秒完成。
set -euo pipefail
BASE="$1"; BUNDLE="$2"; OUT="$3"; WORK="${4:-work}"
ENTRY="${ENTRY:-assets/index.android.bundle}"

command -v python >/dev/null || { echo "需要 python"; exit 1; }
[ -f "$BASE" ] || { echo "no such apk: $BASE"; exit 1; }
[ -f "$BUNDLE" ] || { echo "no such bundle: $BUNDLE"; exit 1; }
mkdir -p "$WORK"
ABS_BASE=$(cd "$(dirname "$BASE")" && pwd)/$(basename "$BASE")
ABS_BUNDLE=$(cd "$(dirname "$BUNDLE")" && pwd)/$(basename "$BUNDLE")
ABS_OUT=$(cd "$(dirname "$OUT")" 2>/dev/null && pwd || echo "$(pwd)")/$(basename "$OUT")
ABS_WORK=$(cd "$WORK" && pwd)

python - "$ABS_BASE" "$ABS_BUNDLE" "$ABS_WORK/unsigned.apk" "$ENTRY" <<'PY'
import sys, zipfile, os
base, bundle, dst, entry = sys.argv[1:5]
new = open(bundle, 'rb').read()
zin = zipfile.ZipFile(base)
out = zipfile.ZipFile(dst, 'w')
hit = 0
for it in zin.infolist():
    n = it.filename
    if n.upper().startswith('META-INF/') and n.upper().endswith(('.SF', '.RSA', '.DSA', '.MF', '.EC')):
        continue                      # 旧签名块必须去掉，否则 apksigner 报错/装不上
    data = zin.read(n)
    if n == entry:
        data = new; hit += 1
    zi = zipfile.ZipInfo(n, date_time=it.date_time)
    zi.compress_type = it.compress_type
    zi.external_attr = it.external_attr
    zi.create_system = it.create_system
    out.writestr(zi, data)
out.close()
if hit != 1:
    raise SystemExit('bundle entry not found exactly once: %s (hits=%d)' % (entry, hit))
print('repacked: %s  bundle=%.2fMB' % (dst, len(new)/1024/1024))
PY

# 定位 build-tools / JDK
BT="${BT:-}"
if [ -z "$BT" ]; then
  for c in "$LOCALAPPDATA/Android/Sdk/build-tools" "$HOME/Android/Sdk/build-tools" \
           "${ANDROID_HOME:-/nonexistent}/build-tools" "${ANDROID_SDK_ROOT:-/nonexistent}/build-tools"; do
    [ -d "$c" ] && BT=$(ls -d "$c"/* 2>/dev/null | sort -V | tail -1) && break
  done
fi
[ -n "$BT" ] || { echo "找不到 build-tools（zipalign/apksigner），设 BT= 环境变量"; exit 1; }

# Windows 上只有 zipalign.exe / apksigner.bat，Git Bash 里直接调名字会失败
pick() { # pick <name>  -> 回显可执行的路径
  for c in "$BT/$1" "$BT/$1.exe" "$BT/$1.bat"; do
    [ -f "$c" ] && { echo "$c"; return 0; }
  done
  return 1
}
ZIPALIGN=$(pick zipalign) || { echo "no zipalign in $BT"; exit 1; }
APKSIGNER=$(pick apksigner) || { echo "no apksigner in $BT"; exit 1; }
run_apksigner() { # .bat 走 cmd，其余直调
  case "$APKSIGNER" in
    *.bat) cmd //c "$APKSIGNER" "$@" ;;
    *)     "$APKSIGNER" "$@" ;;
  esac
}

KS="$ABS_WORK/ms.keystore"
if [ ! -f "$KS" ]; then
  KEYTOOL=$(pick keytool 2>/dev/null) || KEYTOOL="keytool"
  [ -x "${JAVA_HOME:-/nonexistent}/bin/keytool.exe" ] && KEYTOOL="$JAVA_HOME/bin/keytool.exe"
  "$KEYTOOL" -genkeypair -v -keystore "$KS" \
    -storepass 123456 -keypass 123456 -alias ms -keyalg RSA -keysize 2048 -validity 10000 \
    -dname "CN=Mod, OU=Dev, O=Mod, L=NA, ST=NA, C=CN" >/dev/null 2>&1 \
    || echo "keystore 生成失败：把 JAVA_HOME 指到 JDK，或手放一个 work/ms.keystore"
fi

"$ZIPALIGN" -p -f 4 "$ABS_WORK/unsigned.apk" "$ABS_WORK/aligned.apk"
run_apksigner sign --ks "$KS" --ks-pass pass:123456 --key-pass pass:123456 --ks-key-alias ms \
  --v1-signing-enabled true --v2-signing-enabled true \
  --out "$ABS_OUT" "$ABS_WORK/aligned.apk"
run_apksigner verify --print-certs "$ABS_OUT" | head -4
echo "signed: $ABS_OUT  ($(du -h "$ABS_OUT" | cut -f1))"
echo "提示: 换签名后必须先卸载原版；国产 ROM 装不上时用 scripts/autoinstall.sh"
