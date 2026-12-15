#!/usr/bin/env bash
# Provision reusable MT5 terminals for the independent dashboard.
set -euo pipefail

[[ $EUID == 0 ]]
service_user=twosides-next
service_home=/var/lib/twosides-next
prefix=$service_home/.wine-accounts
source_prefix=${1:-/var/lib/twosides-demo/.wine11/drive_c}
mt5_source="$source_prefix/Program Files/MetaTrader 5"
wine=/opt/wine-devel/bin/wine
group=$(id -gn "$service_user")

test -x "$wine"
test -s "$mt5_source/terminal64.exe"
test -s "$source_prefix/Python311/python.exe"
command -v xvfb-run >/dev/null

wine_as_service() {
    runuser -u "$service_user" -- env HOME="$service_home" WINEPREFIX="$prefix" \
        WINEDEBUG=-all WINEDLLOVERRIDES='mscoree,mshtml=' "$@"
}

if [[ ! -d "$prefix/drive_c/windows" ]]; then
    wine_as_service xvfb-run -a timeout -k 10 120 "$wine" wineboot -u
fi

if [[ ! -e "$prefix/drive_c/Python311" ]]; then
    py_stage=$(mktemp -d "$prefix/drive_c/.python311.XXXXXXXX")
    cp -a "$source_prefix/Python311/." "$py_stage/"
    chown -R "$service_user:$group" "$py_stage"
    mv -T "$py_stage" "$prefix/drive_c/Python311"
fi

for name in Slot01 Slot02; do
    dest="$prefix/drive_c/Accounts/$name"
    install -d -o "$service_user" -g "$group" -m 750 "$dest"
    if [[ ! -s "$dest/terminal64.exe" ]]; then
        find "$mt5_source" -maxdepth 1 -type f \
            \( -iname '*.exe' -o -iname '*.dll' -o -iname '*.dat' -o -iname '*.chm' \) \
            -exec install -o "$service_user" -g "$group" -m 640 -t "$dest" -- {} +
    fi
    test -s "$dest/terminal64.exe"
done

wine_as_service xvfb-run -a timeout -k 10 90 "$wine" \
    'C:\Python311\python.exe' -c \
    'import MetaTrader5 as mt5; print("MT5 Python module:", mt5.__version__)'

systemctl restart twosides-next.service
systemctl is-active twosides-next.service
