#!/usr/bin/env bash
# zipalign + apksigner 签名 + adb 安装（可选卸载旧包）
# 用法: bash sign_install.sh in.apk [package] [--no-install]
set -eu

APK="$1"; PKG="${2:-}"; NOINST="${3:-}"
: "${ZIPALIGN:?先 source scripts/toolchain.sh}"
: "${JAVA_BIN:?先 source scripts/toolchain.sh}"
: "${APKSIGNER_JAR:?先 source scripts/toolchain.sh}"

KS="work/ms.keystore"
mkdir -p work
if [ ! -f "$KS" ]; then
  "$JAVA_HOME/bin/keytool" -genkeypair -keystore "$KS" -alias ms -keyalg RSA -keysize 2048 \
    -validity 10000 -storepass 123456 -keypass 123456 \
    -dname "CN=Mod, OU=Mod, O=Mod, L=CN, ST=CN, C=CN" >/dev/null 2>&1
  echo "生成 keystore: $KS (123456/123456)"
fi

ALIGNED="work/$(basename "${APK%.apk}")_aligned.apk"
SIGNED="work/$(basename "${APK%.apk}")_signed.apk"
"$ZIPALIGN" -p -f 4 "$APK" "$ALIGNED"
"$JAVA_BIN" -jar "$APKSIGNER_JAR" sign --ks "$KS" --ks-pass pass:123456 --key-pass pass:123456 \
  --out "$SIGNED" "$ALIGNED"
"$JAVA_BIN" -jar "$APKSIGNER_JAR" verify --print-certs "$SIGNED" | head -4
echo "signed -> $SIGNED  ($(wc -c < "$SIGNED") bytes)"

[ "$NOINST" = "--no-install" ] && exit 0
: "${ADB:?先 source scripts/toolchain.sh 或设置 ADB}"

if [ -n "$PKG" ]; then
  "$ADB" uninstall "$PKG" 2>/dev/null | tail -1 || true
fi
# 路径必须以 / 开头的 Android 路径透传，避免 Git Bash 把 /data 转成本地盘符
MSYS_NO_PATHCONV=1 "$ADB" install -r -g -t "$SIGNED"
