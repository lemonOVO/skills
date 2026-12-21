#!/usr/bin/env bash
# autoinstall.sh — 一边 adb install，一边自动点掉「继续安装 / 立即安装」系统确认框
#
# 为什么需要：
#   小米/POCO、OPPO、vivo 等 ROM 装第三方 APK 会弹确认框，`adb install` 会直接失败，
#   而且错误信息经常是空的（"failed to install ... : "，没有原因），很容易误判成包坏了。
#
# 用法:
#   bash scripts/autoinstall.sh out.apk            # 保留数据覆盖安装（-r -t）
#   bash scripts/autoinstall.sh out.apk --fresh [package]   # 先 pm clear 再装（推荐首次验证改包）
set -u
APK="${1:?usage: autoinstall.sh <apk> [--fresh]}"
FRESH="${2:-}"
ADB="${ADB:-adb}"
export MSYS_NO_PATHCONV=1

# Git Bash 的 /c/... 路径 adb 不认，统一转成 C:/...（cygpath -m）
towin() { if command -v cygpath >/dev/null 2>&1; then cygpath -m "$1"; else echo "$1"; fi; }

[ -f "$APK" ] || { echo "no such apk: $APK"; exit 1; }
ABS=$(towin "$(cd "$(dirname "$APK")" && pwd)/$(basename "$APK")")
LOG=$(dirname "$ABS")/inst.log

"$ADB" install -r -t "$ABS" > "$LOG" 2>&1 &
IPID=$!

TAP_WORDS="继续安装 立即安装 安裝 安装 确定安装 更新 仍然安装"
TMPD=$(mktemp -d); TMPW=$(towin "$TMPD")
for i in $(seq 1 40); do
  kill -0 $IPID 2>/dev/null || break
  "$ADB" shell uiautomator dump /sdcard/_autoinst.xml >/dev/null 2>&1
  "$ADB" pull /sdcard/_autoinst.xml "$TMPW/ui.xml" >/dev/null 2>&1
  XY=$(python - "$TMPD/ui.xml" "$TAP_WORDS" <<'PY'
import re, sys, os
p, words = sys.argv[1], sys.argv[2].split()
if not os.path.exists(p): raise SystemExit(print(''))
s = open(p, encoding='utf8', errors='replace').read()
for m in re.finditer(r'<node[^>]*>', s):
    t = m.group(0)
    tx = re.search(r'text="([^"]*)"', t); b = re.search(r'bounds="([^"]*)"', t)
    if not tx or not b: continue
    if tx.group(1).strip() in words:
        n = list(map(int, re.findall(r'-?\d+', b.group(1))))
        if len(n) == 4:
            print((n[0]+n[2])//2, (n[1]+n[3])//2); break
PY
)
  if [ -n "${XY:-}" ]; then
    echo "tap: $XY"
    "$ADB" shell input tap $XY
    sleep 2
  fi
done
wait $IPID 2>/dev/null
rm -f "$TMPD"/ui.xml 2>/dev/null; rmdir "$TMPD" 2>/dev/null || true
echo '--- install result:'; tail -3 "$LOG"

PKG="${PKG:-${3:-}}"
if [ -z "$PKG" ] && command -v aapt2 >/dev/null 2>&1; then
  PKG=$(aapt2 dump badging "$ABS" 2>/dev/null | sed -n "s/^package: name='\([^']*\)'.*/\1/p")
fi
if [ "$FRESH" = "--fresh" ] && [ -n "$PKG" ]; then
  echo "--- pm clear (fresh 验证)：$PKG"
  "$ADB" shell pm clear "$PKG"
fi
echo '提示: 若界面/坐标异常，先 `adb shell wm size` 确认分辨率，再手动 tap 一次校准'
