#!/usr/bin/env bash
# 把单个 smali 目录汇编成 dex（秒级），复用 apktool.jar 内置的 smali。
# 用法: bash assemble_dex.sh <smali_dir> <out.dex>
set -eu
DIR="$1"; OUT="$2"
[ -f "$DIR/../apktool.yml" ] 2>/dev/null || true

: "${APKTOOL_JAR:?先 source scripts/toolchain.sh 或设置 APKTOOL_JAR}"
: "${JAVA_BIN:?先 source scripts/toolchain.sh}"

mkdir -p "$(dirname "$OUT")"
"$JAVA_BIN" -Xmx4g -cp "$APKTOOL_JAR" \
  com.android.tools.smali.smali.Main assemble "$DIR" -o "$OUT"

SIZE=$(wc -c < "$OUT")
echo "assembled $OUT ($SIZE bytes)"
python3 - "$OUT" <<'PY'
import sys
d = open(sys.argv[1], 'rb').read(8)
assert d[:4] == b'dex\n', '不是有效 dex: ' + d.hex()
print('magic ok:', d[:8])
PY
