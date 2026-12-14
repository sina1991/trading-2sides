#!/usr/bin/env bash
# Runs only as the dedicated non-root user inside a disposable X display.
set -euo pipefail
umask 077
[[ $EUID != 0 && -n ${DISPLAY:-} && $HOME == /var/lib/twosides-demo ]] || exit 1
export WINEPREFIX="$HOME/.wine" WINEDEBUG=-all WINEDLLOVERRIDES='mscoree,mshtml='
base="$WINEPREFIX/drive_c"
cd "$HOME"
trap 'wineserver -k || true' EXIT
echo '[1/4] Initializing 64-bit Wine'
timeout -k 10 120 wineboot -u
echo '[2/4] Windows Python and MT5 module'
if [[ ! -e "$base/Python311" ]]; then
    work=$(mktemp -d "$HOME/py.XXXXXXXX")
    unzip -q /opt/twosides-demo/python.zip -d "$work"
    for wheel in /opt/twosides-demo/wheels/*.whl; do
        unzip -qn "$wheel" -d "$work"
    done
    mv -T "$work" "$base/Python311"
fi
timeout -k 10 90 wine 'C:\Python311\python.exe' -c 'import MetaTrader5 as mt,numpy; print(mt.__version__,numpy.__version__)'
shopt -s nullglob
existing=("$base/Program Files"/*/terminal64.exe)
if (( ${#existing[@]} )); then
    echo '[3/4] Found existing MT5. Skipping /auto and checking files.'
else
    echo '[3/4] Installing MT5 via /auto'
    rc=0
    timeout -k 15 600 wine /opt/twosides-demo/setup.exe /auto || rc=$?
    echo "MT5 installer exit code: $rc"
    wineserver -k || true
    if ! timeout 30 wineserver -w; then
        echo 'Wine did not confirm shutdown. Retry after setup exits.'
        exit 1
    fi
fi
echo '[4/4] Verifying independent portable folders'
python3 -I /opt/twosides-demo/portable.py
touch "$HOME/.mt5-prepared"
