#!/bin/bash
# Все проверки параллельно. PY и PY38 - пути к Python 3.13 и 3.8 с установленными зависимостями
cd "$(dirname "$0")/.."; export PYTHONUTF8=1; OUT=${OUT:-$(mktemp -d)}; bad=0; rm -f "$OUT/bad"
run() { local n=$1 p=$2; shift 2; timeout 170 "$p" "$@" > "$OUT/$n.txt" 2>&1; local c=$?; [ $c = 0 ] || echo "$n" >> "$OUT/bad"
        echo "$n: код $c $(grep -aE 'ИТОГ|FAIL|Error' "$OUT/$n.txt" | head -4 | tr '\n' ' ')"; }
for t in agent transfer web_service gui tailscale_setup; do run $t "$PY" tests/test_$t.py & done
run win7 "$PY38" tests/test_win7_py38.py &
run tailscale38 "$PY38" tests/test_tailscale_setup.py win7 &
run lang "$PY" tests/test_lang.py &
(run auth "$PY" tests/test_auth.py; run auth38 "$PY38" tests/test_auth.py) &
wait; ! grep -qE "." "$OUT/bad" 2>/dev/null || bad=1
echo "Журналы: $OUT"; exit $bad
