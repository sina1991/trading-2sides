#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $EUID == 0 ]] || { echo "Run with sudo"; exit 1; }
for cmd in python3 systemctl install; do command -v "$cmd" >/dev/null; done
port=${PORT:-8790}
[[ $port =~ ^[1-9][0-9]{3,4}$ ]] && ((port>=1024 && port<=65535)) || { echo "Invalid PORT"; exit 1; }
dir=/opt/trading-2sides
unit=/etc/systemd/system/trading-2sides.service
if [[ -f $unit ]] && ! grep -qx '# trading-2sides managed unit' "$unit"; then echo "Unmanaged unit"; exit 1; fi
if [[ -d $dir && ! -f $dir/.managed ]]; then echo "Unmanaged directory"; exit 1; fi
if ! systemctl is-active --quiet trading-2sides || ! grep -q " --port $port$" "$unit"; then
python3 - "$port" <<'PY'
import socket,sys
with socket.socket() as s:
    s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
    s.bind(('127.0.0.1',int(sys.argv[1])))
PY
fi
install -d -m 755 "$dir"
touch "$dir/.managed"
install -m 644 server.py TwoSides.html "$dir/"
cat > "$unit" <<UNIT
# trading-2sides managed unit
[Unit]
Description=Two Sides simulator
After=network.target

[Service]
DynamicUser=yes
ExecStart=/usr/bin/python3 -I -B $dir/server.py --port $port
Restart=on-failure
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
NoNewPrivileges=yes

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable trading-2sides
systemctl restart trading-2sides
python3 - "$port" <<'PY'
import sys,time,urllib.request,pathlib
url='http://127.0.0.1:'+sys.argv[1]
for _ in range(20):
    try:
        if urllib.request.urlopen(url+'/',timeout=2).read()==pathlib.Path('TwoSides.html').read_bytes():
            print(url,urllib.request.urlopen(url+'/health',timeout=2).read().decode())
            break
    except OSError:
        pass
    time.sleep(.25)
else:
    sys.exit('Check journalctl -u trading-2sides -n 50')
PY
