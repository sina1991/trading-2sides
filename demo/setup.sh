#!/usr/bin/env bash
set -eu
trap 'echo "Setup failed. Check Wine and terminal64.exe. Press Enter."; read -r' ERR
app=/opt/twosides-demo
base="$WINEPREFIX/drive_c"
find_mt5(){ find "$base/Program Files" -iname terminal64.exe -print -quit 2>/dev/null || true; }
if [[ -z $(find_mt5) ]]; then
 echo "Press Enter to install MT5 in the default folder. Do NOT log in yet."
 read -r
 wine "$app/setup.exe"
 echo "Finish installation, close MT5 and MetaEditor, then press Enter."
 read -r
fi
exe=$(find_mt5)
[[ -n $exe ]]
for role in Prop Personal; do
 dest="$base/$role"
 if [[ ! -e $dest ]]; then
  mkdir "$dest"
  cp -r "$(dirname "$exe")/." "$dest/"
  find "$dest" -mindepth 1 -maxdepth 1 \( -iname config -o -iname bases \) -exec rm -rf -- {} +
 fi
 mkdir -p "$dest/MQL5/Experts" "$dest/MQL5/Files"
 cp "$app/TwoSides.mq5" "$dest/MQL5/Experts/"
 echo "Press Enter to open $role. Sign into DEMO only, compile TwoSides.mq5 with F7 and attach it to the gold chart."
 read -r
 (cd "$dest"; wine terminal64.exe /portable) &
done
wait
