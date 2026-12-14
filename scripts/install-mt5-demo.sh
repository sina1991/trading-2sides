#!/usr/bin/env bash
set -euo pipefail
umask 022
cd "$(dirname "$0")/.."
[[ $EUID == 0 && $(uname -m) == x86_64 ]] || { echo "Requires root on Ubuntu amd64"; exit 1; }
. /etc/os-release
[[ $ID == ubuntu ]] || exit 1
name=twosides-demo
home=/var/lib/twosides-demo
app=/opt/twosides-demo
unit=/etc/systemd/system/twosides-demo.service
if [[ ! -f $app/.managed ]] && { id "$name" >/dev/null 2>&1 || [[ -e $home || -e $unit || -e $app ]]; }; then
 echo "Existing unmanaged deployment"; exit 1
fi
if ! systemctl is-active --quiet "$name" && ss -H -lnt '( sport = :5905 or sport = :8791 )' | grep -q .; then
 echo "Port 5905 or 8791 occupied"; exit 1
fi
dpkg --add-architecture i386
apt-get update
apt-get install -y --no-install-recommends wine wine64 wine32:i386 fonts-wine xfonts-base fonts-dejavu-core xvfb xauth x11vnc openbox xterm python3 curl ca-certificates cabextract
install -d -m755 "$app"
touch "$app/.managed"
id "$name" >/dev/null 2>&1 || useradd -r -m -d "$home" -s /usr/sbin/nologin "$name"
install -d -m700 -o "$name" -g "$name" "$home"
install -m644 demo/*.sh demo/*.mq5 demo/*.py "$app/"
if [[ ! -s $home/vnc.pass ]]; then
 echo "Choose a unique VNC password (first 8 characters count). Never use a broker password."
 runuser -u "$name" -- x11vnc -storepasswd "$home/vnc.pass"
fi
[[ -s $home/vnc.pass ]] || exit 1
chmod 600 "$home/vnc.pass"
if [[ ! -s $app/setup.exe ]]; then
 curl -fLSs --proto '=https' --proto-redir '=https' https://download.mql5.com/cdn/web/metaquotes.software.corp/mt5/mt5setup.exe -o "$app/setup.tmp"
 [[ $(head -c2 "$app/setup.tmp") == MZ ]]
 mv "$app/setup.tmp" "$app/setup.exe"
fi
cat >"$unit" <<'UNIT'
[Unit]
Description=Two Sides MT5 demo desktop
After=network.target

[Service]
User=twosides-demo
WorkingDirectory=/var/lib/twosides-demo
Environment=HOME=/var/lib/twosides-demo
UMask=0077
ExecStart=/usr/bin/xvfb-run -a -s "-screen 0 1440x900x24 -nolisten tcp" /bin/bash /opt/twosides-demo/desktop.sh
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
chmod 644 "$app/setup.exe" "$unit"
systemd-analyze verify "$unit"
systemctl daemon-reload
systemctl enable --now "$name"
for n in {1..30}; do
 if ss -H -lnt 'sport = :5905' | grep -q '127.0.0.1:5905' && curl -fsS http://127.0.0.1:8791/health 2>/dev/null; then
 echo "Desktop ready. Re-running install does not restart terminals."; exit 0
 fi
 sleep 1
done
journalctl -u "$name" -n 25 --no-pager
exit 1
