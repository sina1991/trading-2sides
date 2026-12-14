#!/usr/bin/env bash
# Fresh dedicated VPS only. No account login, execution permission or order.
set -euo pipefail
[[ ! -e /etc/systemd/system/twosides-lab.service.d/59-demo-test.conf ]] || { echo "Demo test installed. Inspect both terminals first."; exit 1; }
umask 022
cd "$(dirname "$0")/.."
[[ $EUID == 0 && $(uname -m) == x86_64 ]] || exit 1
. /etc/os-release
[[ $ID == ubuntu && $VERSION_ID == 24.04 ]] || exit 1
exec 8>/run/lock/twosides-headless.lock
flock -n 8 || exit 1
domain=$(python3 -I -B scripts/register_login.py --domain)
[[ -f /etc/30na-login/local/ready ]] || { echo "Install shared Login first"; exit 1; }
nginx -t
app=/opt/twosides-demo
home=/var/lib/twosides-demo
name=twosides-demo
unit=/etc/systemd/system/twosides-demo.service
drop=/etc/systemd/system/twosides-lab.service.d
if [[ -e "$drop/60-direct.conf" || -e "$home/.local/state/twosides-lab/direct.sqlite" && ! -f "$app/.prepared" ]]; then
    echo "Existing Direct database or service. Refusing to replace it."
    exit 1
fi
if [[ ! -f $app/.headless ]]; then
    if id "$name" >/dev/null 2>&1 || [[ -e $home || -e $unit || -e $app || -e /opt/twosides-lab || -e /etc/twosides-lab || -e $drop ]]; then
        echo "Existing setup. Refusing to overwrite."
        exit 1
    fi
    install -d -m755 "$app"
    touch "$app/.headless"
fi
if [[ -f $app/.probe-ready ]]; then
    systemctl is-active --quiet twosides-demo
    systemctl is-active --quiet twosides-lab
    echo 'Already commissioned. No changes or restarts.'
    exit 0
fi
if [[ ! -f $app/.prepared ]]; then
    dpkg --add-architecture i386
    apt-get update
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        wine wine64 wine32:i386 fonts-wine fonts-dejavu-core xvfb xauth openbox \
        python3-venv python3-pip curl ca-certificates unzip cabextract
    id "$name" >/dev/null 2>&1 || useradd -r -m -d "$home" -s /usr/sbin/nologin "$name"
    [[ $(id -u "$name") != 0 && $(getent passwd "$name" | cut -d: -f6) == "$home" ]] || exit 1
    [[ -d $home && ! -L $home && $(stat -c %U "$home") == "$name" ]] || exit 1
    chmod 700 "$home"
    install -m644 scripts/prepare-win.sh scripts/portable.py "$app/"
    if [[ -s "$home/.wine/drive_c/Program Files/MetaTrader 5/terminal64.exe" && -s "$home/.wine/drive_c/Python311/python.exe" ]]; then
        echo "Resuming existing Wine installation without downloading installers"
    else
        curl -fsSL --retry 2 --max-time 180 --proto '=https' --proto-redir '=https' \
            https://www.python.org/ftp/python/3.11.9/python-3.11.9-embed-amd64.zip -o "$app/python.zip"
        echo "009d6bf7e3b2ddca3d784fa09f90fe54336d5b60f0e0f305c37f400bf83cfd3b  $app/python.zip" | sha256sum -c -
        install -d -m755 "$app/wheels"
        python3 -m pip download --only-binary=:all: --platform win_amd64 --python-version 3.11 \
            --implementation cp --abi cp311 --require-hashes -d "$app/wheels" -r scripts/windows-requirements.txt
        curl -fsSL --retry 2 --max-time 180 --proto '=https' --proto-redir '=https' \
            https://download.mql5.com/cdn/web/metaquotes.software.corp/mt5/mt5setup.exe -o "$app/setup.exe"
        [[ $(head -c2 "$app/setup.exe") == MZ ]] || exit 1
        chmod 644 "$app/setup.exe" "$app/python.zip" "$app"/wheels/*.whl
        sha256sum "$app/setup.exe"
    fi
    echo "Running isolated setup as $name"
    systemd-run --quiet --wait --collect --pipe --unit=twosides-win-setup \
        --uid="$name" --setenv=HOME="$home" -p PrivateTmp=yes -p NoNewPrivileges=yes \
        -p ProtectSystem=strict -p ProtectHome=yes -p ReadWritePaths="$home" -p RuntimeMaxSec=1000 \
        /usr/bin/xvfb-run -a -s '-screen 0 1440x900x24 -nolisten tcp' /bin/bash "$app/prepare-win.sh"
    touch "$app/.prepared"
fi
cat >"$unit" <<'UNIT'
[Unit]
Description=Two Sides private X display (no VNC)
After=network.target
[Service]
User=twosides-demo
WorkingDirectory=/var/lib/twosides-demo
Environment=HOME=/var/lib/twosides-demo
UMask=0077
ExecStart=/usr/bin/xvfb-run -a -s "-screen 0 1440x900x24 -nolisten tcp" /usr/bin/openbox --sm-disable
NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=strict
ProtectHome=yes
ReadWritePaths=/var/lib/twosides-demo
Restart=on-failure
RestartSec=10
[Install]
WantedBy=multi-user.target
UNIT
install -d -m755 "$drop"
cat > "$drop/50-headless.conf" <<'UNIT'
[Service]
Environment=TWOSIDES_HEADLESS=1
Environment=TWOSIDES_SIGNAL=immediate
Environment=TWOSIDES_ENTRY=probe
Environment=WINEDLLOVERRIDES=mscoree,mshtml=
UNIT
systemd-analyze verify "$unit"
systemctl daemon-reload
systemctl enable --now twosides-demo
bash scripts/install-phase-lab.sh
/opt/twosides-lab/venv/bin/python -B -m unittest discover -s tests -p test_headless.py
bash scripts/install-lab-login.sh
pid=$(systemctl show -p MainPID --value twosides-lab)
grep -azFxq 'lab.probe' "/proc/$pid/cmdline"
touch "$app/.probe-ready"
echo "Connection tests only. https://$domain/trading-2sides-lab/phase/1"
