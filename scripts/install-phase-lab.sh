#!/usr/bin/env bash
set -euo pipefail
[[ ! -e /etc/systemd/system/twosides-lab.service.d/59-demo-test.conf ]] || { echo "Demo test installed. Inspect both terminals first."; exit 1; }
cd "$(dirname "$0")/.."
app=/opt/twosides-lab
conf=/etc/twosides-lab
home=/var/lib/twosides-demo
unit=/etc/systemd/system/twosides-lab.service
[[ $EUID == 0 ]] || { echo "Run using sudo"; exit 1; }
systemctl is-active --quiet twosides-demo || { echo "Demo desktop is inactive"; exit 1; }
[[ $(systemctl show -p User --value twosides-demo) == twosides-demo ]] || exit 1
if [[ ! -f $app/.managed && ( -e $app || -e $unit || -e $conf ) ]]; then
 echo "Existing unmanaged deployment"; exit 1
fi
if systemctl is-active --quiet twosides-lab; then
 echo "Already active. No restart or changes."; exit 0
fi
if [[ -n $(ss -H -lnt 'sport = :8792') ]]; then echo "Port 8792 busy"; exit 1; fi
if [[ ! -s $conf/vault && ( -e $home/.local/state/twosides-lab/state.sqlite || -e $home/.local/state/twosides-lab/direct.sqlite ) ]]; then
 echo "Restore the existing vault key first"; exit 1
fi
umask 022
if ! dpkg-query -W -f='${Status}' python3-venv 2>/dev/null | grep -q 'install ok installed'; then
 apt-get update
 apt-get install -y --no-install-recommends python3-venv
fi
install -d -m755 "$app" "$app/lab" "$app/lab/templates"
touch "$app/.managed"
install -d -m700 "$conf"
python3 -m venv "$app/venv"
py="$app/venv/bin/python"
"$py" -m pip install --disable-pip-version-check --no-cache-dir --only-binary=:all: -r lab/requirements.txt
"$py" -m unittest discover -s tests -p test_lab.py
install -m644 lab/*.py "$app/lab/"
install -m644 lab/templates/denied.html lab/templates/index.html "$app/lab/templates/"
install -m644 scripts/lab-launch.py "$app/"
"$py" - <<'PY'
from cryptography.fernet import Fernet
import os,secrets,pathlib
os.umask(0o077)
for name,data in [('vault',Fernet.generate_key()),('operator',secrets.token_urlsafe(32).encode())]:
    p=pathlib.Path('/etc/twosides-lab')/name
    if not p.exists():
        with p.open('xb') as f: f.write(data+b'\n')
    if not p.stat().st_size: raise SystemExit('Empty credentials file')
PY
install -m644 scripts/twosides-lab.service "$unit"
systemd-analyze verify "$unit"
systemctl daemon-reload
systemctl enable --now twosides-lab
"$py" - <<'PY'
import base64,http.client,time,pathlib
auth='Basic '+base64.b64encode(b'operator:'+pathlib.Path('/etc/twosides-lab/operator').read_bytes().strip()).decode()
for _ in range(35):
    try:
        for path,status,headers in [('/',401,{}),('/',200,{'Authorization':auth}),('/phase/1',200,{'Authorization':auth})]:
            conn=http.client.HTTPConnection('127.0.0.1',8792,timeout=3)
            conn.request('GET',path,headers=headers)
            res=conn.getresponse()
            res.read()
            conn.close()
            if res.status!=status:raise SystemExit('Unexpected response')
        print('Overview and phase 1 ready on loopback 8792')
        break
    except OSError: time.sleep(1)
else: raise SystemExit('Check systemctl status twosides-lab')
PY
for path in Prop/terminal64.exe Personal/terminal64.exe Python311/python.exe; do
 if [[ -f $home/.wine/drive_c/$path ]]; then echo "FOUND $path"; else echo "MISSING $path"; fi
done
[[ -s $conf/hpr.env || -f $unit.d/50-headless.conf ]] || echo "HPR not configured. Do not start a phase."
free -h
