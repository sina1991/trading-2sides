#!/usr/bin/env bash
# Upgrade only the existing private lab. Do not restart the simulator or MT5.
set -euo pipefail
[[ ! -e /etc/systemd/system/twosides-lab.service.d/59-demo-test.conf ]] || { echo "Demo test installed. Inspect both terminals first."; exit 1; }
cd "$(dirname "$0")/.."
[[ $EUID == 0 ]] || { echo "Run using sudo"; exit 1; }
exec 9>/run/lock/30na-login-install.lock
flock 9
app=/opt/twosides-lab
conf=/etc/twosides-lab
unit=/etc/systemd/system/twosides-lab.service
[[ -f $app/.managed && -s $conf/vault && -s $conf/operator && -x $app/venv/bin/python ]] || {
 echo "Existing lab and original keys required"; exit 1; }
systemctl is-active --quiet twosides-demo
nginx -t
getent group www-data >/dev/null
"$app/venv/bin/python" -m unittest discover -s tests -p test_lab.py
"$app/venv/bin/python" -m unittest discover -s tests -p test_gateway_lab.py
domain=$(python3 -I -B scripts/register_login.py --domain)
case "${1:-}" in
  --select-operator)
    read -r -p "Your own verified SSO email or Keycloak UUID: " identity
    [[ -n "$identity" ]] || exit 1 ;;
  --reset-operator) identity=DEFAULT ;;
  "") identity= ;;
  *) exit 2 ;;
esac
LAB_SELECTION="$identity" python3 -I - <<'PY'
from pathlib import Path
import os,re
os.umask(0o077)
data=dict(line.split('=',1) for line in Path('/etc/30na-login/local/installation').read_text().splitlines() if '=' in line)
if not re.fullmatch(r'[a-zA-Z0-9._+%-]+@[a-zA-Z0-9.-]+',data.get('operator','')):
    raise SystemExit('Missing or invalid shared login operator')
path=Path('/etc/twosides-lab/sso-email')
choice=os.environ['LAB_SELECTION'].strip()
if choice=='DEFAULT':
    choice=data['operator']
elif not choice:
    choice=path.read_text().strip() if path.exists() else data['operator']
if re.fullmatch(r'(?:uuid:)?[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}',choice):
    choice='uuid:'+choice.split(':')[-1].lower()
elif not re.fullmatch(r'[a-zA-Z0-9._+%-]+@[a-zA-Z0-9.-]+',choice):
    raise SystemExit('Invalid operator')
from tempfile import NamedTemporaryFile
with NamedTemporaryFile('w',dir=path.parent,delete=False) as out:
    out.write(choice+'\n')
os.replace(out.name,path)
PY
install -d -m755 "$unit.d"
printf '%s\n' 'd /run/twosides-lab 2710 twosides-demo www-data -' >/etc/tmpfiles.d/twosides-lab.conf
systemd-tmpfiles --create /etc/tmpfiles.d/twosides-lab.conf
cat >"$unit.d/40-sso.conf" <<UNIT
[Unit]
After=systemd-tmpfiles-setup.service
[Service]
Environment=LAB_SHARED_LOGIN=1
Environment=LAB_LOGIN_DOMAIN=$domain
LoadCredential=sso-email:/etc/twosides-lab/sso-email
ReadWritePaths=/run/twosides-lab
UNIT
systemd-analyze verify "$unit"
install -m644 lab/*.py "$app/lab/"
install -m644 scripts/lab-launch.py "$app/"
install -m644 lab/templates/denied.html lab/templates/index.html "$app/lab/templates/"
systemctl daemon-reload
systemctl restart twosides-lab
sock=/run/twosides-lab/gateway.sock
for i in {1..35}; do
 if [[ -S $sock ]] && [[ $(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8792/ || true) == 401 ]]; then break; fi
 sleep 1
done
if ! systemctl is-active --quiet twosides-lab || [[ ! -S $sock ]]; then
 journalctl -u twosides-lab -n 15 --no-pager
 exit 1
fi
# Exercise the exact socket as the proxy user, without printing account data.
python3 -I - <<'PY'
import os,pwd,socket,http.client
from pathlib import Path
email=Path('/etc/twosides-lab/sso-email').read_text().strip()
user=pwd.getpwnam('www-data')
os.setgroups([])
os.setgid(user.pw_gid)
os.setuid(user.pw_uid)
for suffix,identity,expected in [('',None,403),('',email,200),('phase/1',email,200)]:
    conn=http.client.HTTPConnection('127.0.0.1',8792)
    conn.sock=socket.socket(socket.AF_UNIX)
    conn.sock.settimeout(8)
    conn.sock.connect('/run/twosides-lab/gateway.sock')
    headers={}
    if identity:
        headers={'X-Lab-Subject':identity[5:]} if identity.startswith('uuid:') else {'X-Lab-Email':identity}
    conn.request('GET','/trading-2sides-lab/'+suffix,headers=headers)
    r=conn.getresponse()
    r.read()
    conn.close()
    if r.status!=expected:raise SystemExit('Unexpected gateway status: '+str(r.status))
print('Lab access checks passed')
PY
python3 -I -B scripts/register_login.py --lab
