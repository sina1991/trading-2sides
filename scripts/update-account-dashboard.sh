#!/usr/bin/env bash
# Update only the independent accounts service after its initial setup.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
[[ $EUID == 0 ]]
app=/opt/twosides-next
state=/var/lib/twosides-next/.local/state/twosides-next
config=/etc/twosides-next
service=twosides-next.service
exec 8>/run/lock/twosides-next-update.lock
flock -n 8
[[ -f $app/.managed-account-dashboard && -f $state/accounts.sqlite && -d $config ]]
old=$(cat "$app/lab/ACCOUNT_DASHBOARD_VERSION")
new=$(cat lab/ACCOUNT_DASHBOARD_VERSION)
if ! [[ $old =~ ^[0-9]+\.[0-9]+\.[0-9]+$ && $new =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    echo "Invalid version" >&2
    exit 1
fi
python3 - "$old" "$new" <<'PY'
import sys
old, new = (tuple(map(int, v.split("."))) for v in sys.argv[1:])
if new <= old:
    raise SystemExit("The account dashboard version must increase before updating.")
PY
"$app/venv/bin/python" -B -m unittest discover -s tests -p test_account_dashboard.py
backup=$(mktemp -d "/root/twosides-next-${old}.XXXXXXXX")
rollback() {
    trap - ERR
    cp -a "$backup/lab/." "$app/lab/"
    systemctl start "$service"
    echo "Code restored from $backup" >&2
    exit 1
}
cp -a "$app/lab" "$backup/"
cp -a "$config" "$backup/config"
systemctl stop "$service"
trap rollback ERR
python3 - "$state/accounts.sqlite" "$backup/accounts.sqlite" <<'PY'
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
with closing(sqlite3.connect(Path(sys.argv[1]).as_uri() + "?mode=ro", uri=True)) as src:
    with closing(sqlite3.connect(sys.argv[2])) as dst:
        src.backup(dst)
        if dst.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise SystemExit("Database backup failed verification")
PY
if [[ -f $state/phase-one.sqlite ]]; then
    cp -a "$state/phase-one.sqlite" "$backup/"
fi
echo "Backup of $old: $backup"
install -m 644 lab/account_dashboard.py lab/account_permissions.py lab/account_phase.py lab/mt5_worker.py lab/{broker,engine,feeds,immediate,phase_policy}.py lab/ACCOUNT_DASHBOARD_VERSION "$app/lab/"
install -m 644 lab/templates/account_dashboard.{html,js} lab/templates/account_phase.html "$app/lab/templates/"
systemctl start "$service"
for ((attempt=0;attempt<15;attempt++)); do
    if [[ $(curl -s -m2 -o /dev/null -w '%{http_code}'         http://127.0.0.1:8793/trading-2sides-next/ || true) == 401 ]]; then
        trap - ERR
        echo "Account dashboard updated: $old -> $new"
        exit 0
    fi
    sleep 1
done
rollback
