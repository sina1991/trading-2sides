#!/usr/bin/env bash
# Return to Manual only when all phase chains and broker accounts are idle.
set -euo pipefail
[[ $EUID == 0 ]]
cd "$(dirname "$0")/.."
dir=/etc/systemd/system/twosides-lab.service.d
[[ -f $dir/60-direct.conf ]]
grep -qx 'Environment=TWOSIDES_ENTRY=chain' "$dir/60-direct.conf"
# All phases must have finished or remain in setup. No active or review state.
python3 - <<'PY'
import base64,http.client,re
from pathlib import Path
token=Path("/etc/twosides-lab/operator").read_bytes().strip()
c=http.client.HTTPConnection("127.0.0.1",8792,timeout=5)
try:
    c.request("GET","/",headers={"Authorization":"Basic "+base64.b64encode(b"operator:"+token).decode()})
    r=c.getresponse(); page=r.read(262144).decode()
    if r.status!=200: raise SystemExit("Local dashboard unavailable")
    for marker in ("منتظر سیگنال","جفت باز","توقف تا روز بعد","توقف برای بررسی"):
        if marker in page: raise SystemExit("A phase is active or needs review. No switch.")
finally: c.close()
PY
exec 8>/run/lock/twosides-headless.lock
flock -n 8
destination=/root/twosides-disabled-chain-$(date +%s).conf
systemctl stop twosides-lab
mv "$dir/60-direct.conf" "$destination"
systemctl daemon-reload
systemctl start twosides-lab
echo "Manual mode restored. No database changes. Configuration backup: $destination"
