#!/usr/bin/env bash
# Build only. No terminal launch, service reload, or trading permission changes.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $(id -un) == twosides-demo && -n ${DISPLAY:-} && -n ${WINEPREFIX:-} ]]
wine=/opt/wine-devel/bin/wine
drive="$WINEPREFIX/drive_c"
editor="$drive/Prop/MetaEditor64.exe"
[[ -x $wine && -f $editor ]]
umask 077
work=$(mktemp -d "$drive/ea-build.XXXXXXXX")
cp ea/*.mq5 ea/*.mqh "$work/"
for ea in PropEA PersonalEA; do
    winpath="C:\\${work##*/}\\$ea.mq5"
    timeout 120 "$wine" "$editor" /portable "/compile:$winpath" /log || {
        [[ -s "$work/$ea.ex5" ]] || { echo "Compiler failure. Inspect $work/$ea.log"; exit 1; }
    }
    [[ -s "$work/$ea.ex5" && -s "$work/$ea.log" ]]
    python3 - "$work/$ea.log" <<'PY'
import re,sys
from pathlib import Path
data=Path(sys.argv[1]).read_bytes()
text=data.decode("utf-16-le" if b"\0" in data else "utf-8",errors="replace")
if not re.search(r"\b0 errors?,\s*0 warnings?\b",text,re.I):
    raise SystemExit("Review compiler messages in "+sys.argv[1])
PY
done
echo "Compiled in $work. No deployment."
