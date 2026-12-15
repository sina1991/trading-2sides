#!/usr/bin/env bash
# Explicit update after completed demo trials. Keep all users out of forms.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $EUID == 0 ]]
exec 8>/run/lock/twosides-headless.lock
flock -n 8
app=/opt/twosides-lab
rollback_dir=
if [[ $# != 0 ]]; then
    [[ $# == 2 && $1 == --rollback && $2 =~ ^/root/twosides-phases[.][a-zA-Z0-9]+$ ]]
    rollback_dir=$2
    [[ -f $rollback_dir/lab/version.py && -f $rollback_dir/lab-launch.py ]]
fi
[[ -f $app/.managed ]]
pid=$(systemctl show -p MainPID --value twosides-lab)
grep -azFxq TWOSIDES_DEMO_TEST=1 "/proc/$pid/environ"
"$app/venv/bin/python" -B -m unittest discover -s tests -p 'test_*.py'
python3 - <<'PY'
import base64,http.client,re
from pathlib import Path
token=Path("/etc/twosides-lab/operator").read_bytes().strip()
c=http.client.HTTPConnection("127.0.0.1",8792,timeout=150)
try:
    c.request("GET","/demo",headers={"Authorization":"Basic "+base64.b64encode(b"operator:"+token).decode()})
    r=c.getresponse()
    page=r.read(262144).decode()
    chain_panel = False
    if r.status == 404:
        c.close()
        c=http.client.HTTPConnection("127.0.0.1",8792,timeout=150)
        c.request("GET","/",headers={"Authorization":"Basic "+base64.b64encode(b"operator:"+token).decode()})
        r=c.getresponse()
        page=r.read(262144).decode()
        chain_panel = "MT5 · زنجیرهٔ سه فاز دمو" in page
    if r.status!=200: raise SystemExit("Local dashboard unavailable")
    if any(marker in page for marker in ("منتظر سیگنال","جفت باز","توقف تا روز بعد")):
        raise SystemExit("A phase is active. Stop and inspect before updating.")
    trials=re.findall(r"<bdi>[^<]+ · (?:BUY|SELL) · ([a-z]+) · ",page)
    if not chain_panel and (not trials or trials[0] not in ("closed","reconciled","blocked")):
        raise SystemExit("Finish and verify the current manual trial before update")
    if chain_panel:
        # Bootstrap the installed chain via its own read-only test endpoint.
        from urllib.parse import urlencode
        origin="http://127.0.0.1:8792"
        headers={"Authorization":"Basic "+base64.b64encode(b"operator:"+token).decode(),
                 "Origin":origin,"Content-Type":"application/x-www-form-urlencoded"}
        session=http.client.HTTPConnection("127.0.0.1",8792,timeout=140)
        session.request("GET","/phase/1",headers=headers)
        response=session.getresponse()
        phase=response.read().decode()
        if response.status!=200: raise SystemExit("Cannot verify phase one")
        if any(label in phase for label in ("توقف برای بررسی", "آماده‌سازی", "پاس شد", "پایان فاز", "اتمام موجودی شخصی")):
            csrf=re.search(r'name=csrf value="([^"]+)"',phase)
            # Older completed phases render no forms. The local operator
            # session uses the same CSRF token across all phase pages.
            for path in ("/", "/phase/2", "/phase/3"):
                if csrf:
                    break
                session.request("GET",path,headers=headers)
                fallback=session.getresponse()
                body=fallback.read().decode()
                if fallback.status==200:
                    csrf=re.search(r'name=csrf value="([^"]+)"',body)
            if not csrf: raise SystemExit("Missing form token on local operator pages")
            for role in ("prop","personal"):
                print("Restoring phase 1 session",role,flush=True)
                session.request("POST","/phase/1",urlencode(dict(action="test",role=role,
                                csrf=csrf[1])),headers)
                response=session.getresponse()
                response.read()
                if response.status!=303: raise SystemExit("Session check rejected")
        session.close()
finally:
    c.close()
PY
"$app/venv/bin/python" -I -B scripts/check-permissions.py --positions | python3 -I -c '
import ast,sys
rows=sys.stdin.readlines()
if len(rows)!=2: sys.exit("Incomplete inspection")
for role,line in zip(("PROP","PERSONAL"),rows):
    name,raw=line.split(" ",1)
    result=ast.literal_eval(raw)
    if name!=role or result.get("open_count")!=0 or result.get("pending_count")!=0:
        sys.exit("Accounts not confirmed empty")
'
if grep -azFxq lab.chain "/proc/$pid/cmdline"; then
    "$app/venv/bin/python" -I - <<'PYGUARD'
import runpy,time
read = runpy.run_path("scripts/rebind-demo.py")["read_states"]
for i,s in read().items():
    if s["status"] not in ("setup","review","ended","passed","exhausted"):
        raise SystemExit(f"Phase {i} is active")
    if s.get("trial",{}).get("state") in ("requested","sending","paired","closing","review"):
        raise SystemExit("Unresolved manual trial")
    if i != 1 and s["status"] == "review":
        row = s.get("inspection",{})
        if not (row.get("empty") is True and 0 <= time.time()-row["checked"] <= 90):
            raise SystemExit(f"Inspect phase {i} in the dashboard first")
PYGUARD
fi
backup=$(mktemp -d /root/twosides-phases.XXXXXXXX)
cp -a "$app/lab" "$app/lab-launch.py" "$backup/"
echo "Backup: $backup"
restore() {
    trap - ERR
    systemctl stop twosides-lab
    cp -a "$backup/lab/." "$app/lab/"
    cp -a "$backup/lab-launch.py" "$app/lab-launch.py"
    systemctl start twosides-lab
    exit 1
}
trap restore ERR
systemctl stop twosides-lab
if [[ -n $rollback_dir ]]; then
    cp -a "$rollback_dir/lab/." "$app/lab/"
    cp -a "$rollback_dir/lab-launch.py" "$app/"
else
    install -m644 lab/*.py "$app/lab/"
    install -m644 lab/templates/*.html "$app/lab/templates/"
    install -m644 scripts/lab-launch.py "$app/"
fi
systemctl start twosides-lab
for attempt in {1..30}; do
    status=$(curl -s -m2 -o /dev/null -w '%{http_code}' http://127.0.0.1:8792/ || true)
    if [[ $status == 401 ]]; then
        trap - ERR
        echo "Updated. Verify version and balances in Overview."
        exit 0
    fi
    sleep 1
done
restore
