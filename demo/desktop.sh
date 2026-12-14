#!/usr/bin/env bash
set -eu
app=/opt/twosides-demo
export WINEPREFIX="$HOME/.wine" WINEDEBUG=-all
openbox &
x11vnc -display "$DISPLAY" -localhost -no6 -rfbport 5905 -rfbauth "$HOME/vnc.pass" -forever -noxdamage &
vnc=$!
python3 -I -B "$app/overview.py" &
web=$!
xterm -title "Two Sides - MT5 setup" -geometry 88x18 -e bash "$app/setup.sh" &
wait -n "$vnc" "$web" || true
exit 1
