#!/usr/bin/env bash
# 定位并导出改包工具链环境变量。用法: source scripts/toolchain.sh
# 可用环境变量覆盖: JAVA_HOME / ANDROID_SDK / APKTOOL_JAR

set -u

# Git Bash 里 USER 有时未导出（set -u 直接报 unbound variable）；且用户名 ≠ 用户目录名（如 hd）
# 用 $HOME 转 Windows 路径最可靠：/c/Users/hd -> C:/Users/hd
if [ -n "${HOME:-}" ]; then
  HOME_WIN="$(cygpath -m "$HOME" 2>/dev/null || printf '%s' "$HOME")"
else
  HOME_WIN="C:/Users/${USER:-${USERNAME:-$(whoami 2>/dev/null || echo user)}}"
fi

# ---- JDK ----
if [ -z "${JAVA_HOME:-}" ]; then
  for c in \
    "$HOME_WIN/dev/jdk-21.0.13.1+2" \
    "$HOME_WIN"/dev/jdk* \
    "/c/Program Files/Java"/* \
    "/c/Program Files/Android/Android Studio/jbr" \
    "/usr/lib/jvm"/* ; do
    [ -x "$c/bin/java" ] || [ -x "$c/bin/java.exe" ] && { JAVA_HOME="$c"; break; }
  done
fi
export JAVA_HOME="${JAVA_HOME:-}"
JAVA_BIN="$JAVA_HOME/bin/java"
[ -x "$JAVA_BIN" ] || JAVA_BIN="$JAVA_HOME/bin/java.exe"

# ---- Android SDK / build-tools ----
SDK="${ANDROID_SDK:-${ANDROID_HOME:-$HOME_WIN/Android/Sdk}}"
BT="$SDK/build-tools/$(ls "$SDK/build-tools" 2>/dev/null | sort -V | tail -1)"
export ANDROID_SDK="$SDK" BUILD_TOOLS="$BT"
ZIPALIGN="$BT/zipalign.exe"; [ -x "$ZIPALIGN" ] || ZIPALIGN="$BT/zipalign"
APKSIGNER_JAR="$BT/lib/apksigner.jar"
DEXDUMP="$BT/dexdump.exe"; [ -x "$DEXDUMP" ] || DEXDUMP="$BT/dexdump"
AAPT2="$BT/aapt2.exe";     [ -x "$AAPT2" ]    || AAPT2="$BT/aapt2"

# ---- apktool ----
APKTOOL_JAR="${APKTOOL_JAR:-}"
if [ -z "$APKTOOL_JAR" ]; then
  for c in ./tools/apktool.jar "$HOME/apktool.jar" ../tools/apktool.jar; do
    [ -f "$c" ] && { APKTOOL_JAR="$(cd "$(dirname "$c")" && pwd)/$(basename "$c")"; break; }
  done
fi

# ---- adb ----
ADB="${ADB:-}"
if [ -z "$ADB" ]; then
  for c in "$SDK/platform-tools/adb" "$SDK/platform-tools/adb.exe" ./tools/platform-tools/adb.exe; do
    [ -x "$c" ] && { ADB="$c"; break; }
  done
fi

export JAVA_BIN ZIPALIGN APKSIGNER_JAR DEXDUMP AAPT2 APKTOOL_JAR ADB

echo "JAVA_HOME   = ${JAVA_HOME:-(未找到)}"
echo "BUILD_TOOLS = ${BT:-(未找到)}"
echo "APKTOOL_JAR = ${APKTOOL_JAR:-(未找到，从 Maven 拉 apktool-cli)}"
echo "ADB         = ${ADB:-(未找到)}"
echo "DEXDUMP     = ${DEXDUMP:-(未找到)}"
