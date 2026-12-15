#!/usr/bin/env bash
# Isolated test desktop. Does not change the Lab service or auto-arm a chain.
set -euo pipefail
[[ $(id -un) == twosides-demo && -n ${DISPLAY:-} && -n ${WINEPREFIX:-} ]]
[[ $# == 1 && $1 =~ ^[123]$ ]]
prefix="Phase$1"
if [[ $1 == 1 ]]; then prefix=""; fi
for role in Prop Personal; do
    dir="$WINEPREFIX/drive_c/$prefix$role"
    [[ -s "$dir/TwoSides15.ini" && -s "$dir/MQL5/Experts/TwoSides15/${role}EA.ex5" ]]
done
for role in Prop Personal; do
    slot="$prefix$role"
    /opt/wine-devel/bin/wine "C:\\$slot\\terminal64.exe" /portable "/config:C:\\$slot\\TwoSides15.ini" &
done
wait
