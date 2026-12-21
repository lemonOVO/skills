#!/usr/bin/env bash
# 真机冒烟：启动 -> 存活 -> 崩溃 -> 广告 SDK 调用计数 -> 截图
# 用法: bash smoke.sh <package> [wait_seconds]
set -u
PKG="${1:?package name required}"
WAIT="${2:-14}"
: "${ADB:?先 source scripts/toolchain.sh 或设置 ADB}"

OUT="work/shots"; mkdir -p "$OUT"
say(){ echo "[$(date +%H:%M:%S)] $*"; }

DEV=$("$ADB" devices | awk 'NR>1 && $2=="device"{print $1; exit}')
[ -z "$DEV" ] && { say "没有设备。检查 USB 调试 / 无线调试。"; exit 2; }
say "device: $DEV  model=$("$ADB" shell getprop ro.product.model | tr -d '\r')  android=$("$ADB" shell getprop ro.build.version.release | tr -d '\r')"

# 保持亮屏，避免锁屏把安装/启动拦掉
MSYS_NO_PATHCONV=1 "$ADB" shell svc power stayon true >/dev/null 2>&1
MSYS_NO_PATHCONV=1 "$ADB" shell input keyevent KEYCODE_WAKEUP >/dev/null 2>&1
MSYS_NO_PATHCONV=1 "$ADB" shell wm dismiss-keyguard >/dev/null 2>&1

"$ADB" logcat -c
MSYS_NO_PATHCONV=1 "$ADB" shell monkey -p "$PKG" -c android.intent.category.LAUNCHER 1 >/dev/null 2>&1
sleep "$WAIT"

PID=$(MSYS_NO_PATHCONV=1 "$ADB" shell pidof "$PKG" | tr -d '\r')
TOP=$(MSYS_NO_PATHCONV=1 "$ADB" shell dumpsys activity activities 2>/dev/null | grep -a topResumedActivity | head -1)
FATAL=$("$ADB" logcat -d -v brief 2>/dev/null | grep -acE "FATAL EXCEPTION")
ADLOAD=$("$ADB" logcat -d 2>/dev/null | grep -acE "TTAdSdk|GDTAdSdk|loadSplashAd|loadRewardVideoAd|loadUnifiedInterstitialAD|loadFeedAd|loadFullScreenVideoAd")

say "pid      = ${PID:-(进程不存在 -> 闪退)}"
say "resumed  = ${TOP:-?}"
say "FATAL    = $FATAL"
say "adLoad   = $ADLOAD"

MSYS_NO_PATHCONV=1 "$ADB" shell screencap -p /sdcard/smoke.png >/dev/null 2>&1
MSYS_NO_PATHCONV=1 "$ADB" pull /sdcard/smoke.png "$OUT/smoke.png" >/dev/null 2>&1
say "截图 -> $OUT/smoke.png"

if [ -z "$PID" ] || [ "$FATAL" -gt 0 ]; then
  echo "---- 崩溃栈 ----"
  "$ADB" logcat -d -v time 2>/dev/null | grep -aE "FATAL EXCEPTION|VerifyError|Rejecting class|Caused by" | head -20
  say "结果: FAIL"; exit 1
fi
say "结果: PASS（pid 存活 / 无崩溃 / 广告加载调用 $ADLOAD 次）"
