#!/usr/bin/env bash
# Existing headless connection tests only. Never migrate active trading.
set -euo pipefail
[[ ! -e /etc/systemd/system/twosides-lab.service.d/59-demo-test.conf ]] || { echo "Demo test installed. Inspect both terminals first."; exit 1; }
cd "$(dirname "$0")/.."
. /etc/os-release
[[ $EUID == 0 && $ID == ubuntu && $VERSION_ID == 24.04 && $(uname -m) == x86_64 ]]
exec 8>/run/lock/twosides-headless.lock
flock -n 8
home=/var/lib/twosides-demo
app=/opt/twosides-lab
dir=/etc/systemd/system/twosides-lab.service.d
drop=$dir/59-wine11.conf
[[ -f /opt/twosides-demo/.probe-ready && ! -e $dir/60-direct.conf ]]
pid=$(systemctl show -p MainPID --value twosides-lab)
grep -azFxq lab.probe "/proc/$pid/cmdline" || { echo 'Requires active lab.probe'; exit 1; }
if [[ ${1:-} == --rollback ]]; then
    [[ -f $drop ]] || exit 1
    rm "$drop"
    systemctl daemon-reload
    systemctl restart twosides-lab
    echo "Original prefix selected"
    exit 0
fi
[[ $# == 0 && ! -e $drop && ! -e $home/.wine11 ]] || { echo 'Existing migration. No overwrite.'; exit 1; }
[[ -s $home/.wine/drive_c/Prop/terminal64.exe && -s $home/.wine/drive_c/Python311/python.exe ]]
umask 022
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
apt-get install -y --no-remove --no-install-recommends gpg curl ca-certificates
curl --proto '=https' -fsSL --retry 2 https://dl.winehq.org/wine-builds/winehq.key -o "$tmp/key"
fp=$(gpg --batch --show-keys --with-colons "$tmp/key" | awk -F: '$1=="fpr" && !n++ {print $10}')
[[ $fp == D43F640145369C51D786DDEA76F1A20FF987672F ]] || { echo 'Unexpected WineHQ key'; exit 1; }
gpg --batch --dearmor -o "$tmp/key.gpg" "$tmp/key"
install -m644 "$tmp/key.gpg" /etc/apt/keyrings/twosides-winehq.gpg
echo 'deb [arch=amd64,i386 signed-by=/etc/apt/keyrings/twosides-winehq.gpg] https://dl.winehq.org/wine-builds/ubuntu noble main' > /etc/apt/sources.list.d/twosides-winehq.list
apt-get update
v=11.23~noble-1
packages=("wine-devel=$v" "wine-devel-amd64=$v" "wine-devel-i386:i386=$v")
apt-get -s --no-remove --no-install-recommends install "${packages[@]}"
DEBIAN_FRONTEND=noninteractive apt-get install -y --no-remove --no-install-recommends "${packages[@]}"
/opt/wine-devel/bin/wine --version | grep -F 'wine-11.23'
[[ $(df -Pk "$home" | awk 'NR==2 {print $4}') -gt $(( $(du -sk "$home/.wine" | cut -f1) + 2097152 )) ]]
install -m644 scripts/lab-launch.py "$app/lab-launch.py"
recover() {
    rm -f "$drop"
    systemctl daemon-reload
    systemctl start twosides-lab
    echo 'Original Wine settings restored. Check service status.'
}
trap recover ERR
systemctl stop twosides-lab
runuser -u twosides-demo -- cp -aT "$home/.wine" "$home/.wine11"
systemd-run --quiet --wait --collect --pipe --unit=twosides-win11-check \
    --uid=twosides-demo --setenv=HOME="$home" --setenv=WINEPREFIX="$home/.wine11" \
    --setenv=WINEDLLOVERRIDES='mscoree,mshtml=' --setenv=WINEDEBUG=-all \
    -p PrivateTmp=yes -p ProtectSystem=strict -p ProtectHome=yes -p NoNewPrivileges=yes \
    -p ReadWritePaths="$home/.wine11" -p RuntimeMaxSec=240 \
    /usr/bin/xvfb-run -a /bin/bash -ec '
        cd "$HOME/.wine11"
        export PATH=/opt/wine-devel/bin:$PATH
        /opt/wine-devel/bin/wine wineboot -u
        /opt/wine-devel/bin/wine winecfg -v win11
        /opt/wine-devel/bin/wine "C:\Python311\python.exe" -c "import MetaTrader5 as mt; print(mt.__version__)"
    '
printf '%s\n' '[Service]' 'Environment=TWOSIDES_WINE11=1' >"$drop"
systemctl daemon-reload
systemctl start twosides-lab
for n in {1..35}; do
    pid=$(systemctl show -p MainPID --value twosides-lab)
    if grep -azFxq lab.probe "/proc/$pid/cmdline" 2>/dev/null &&
       grep -azFxq "WINEPREFIX=$home/.wine11" "/proc/$pid/environ" &&
       [[ $(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8792/ || true) == 401 ]]; then
        trap - ERR
        echo 'Wine 11.23 probe ready. Broker connection not tested.'
        exit 0
    fi
    sleep 1
done
systemctl stop twosides-lab
trap - ERR
recover
exit 1
