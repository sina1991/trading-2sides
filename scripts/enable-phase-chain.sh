#!/usr/bin/env bash
# Switch the existing Wine 11 demo panel to three independent phase chains.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $EUID == 0 ]]
app=/opt/twosides-lab
dir=/etc/systemd/system/twosides-lab.service.d
[[ -s $dir/59-demo-test.conf && ! -e $dir/60-direct.conf ]]
pid=$(systemctl show -p MainPID --value twosides-lab)
grep -azFxq 'WINEPREFIX=/var/lib/twosides-demo/.wine11' "/proc/$pid/environ"
# Prove current input availability before touching the running service.
"$app/venv/bin/python" -B -m lab.immediate
bash scripts/update-lab-phases.sh
exec 8>/run/lock/twosides-headless.lock
flock -n 8
backup=$(mktemp -d /root/twosides-chain.XXXXXXXX)
cp -a "$app/lab" "$app/lab-launch.py" "$backup/"
echo "Backup: $backup"
restore() {
    trap - ERR
    systemctl stop twosides-lab
    rm -f "$dir/60-direct.conf"
    cp -a "$backup/lab/." "$app/lab/"
    cp -a "$backup/lab-launch.py" "$app/lab-launch.py"
    systemctl daemon-reload
    systemctl start twosides-lab
    exit 1
}
trap restore ERR
systemctl stop twosides-lab
(umask 077; printf '%s\n' '[Service]' 'Environment=TWOSIDES_ENTRY=chain' 'Environment=TWOSIDES_SIGNAL=immediate' > "$dir/60-direct.conf")
systemctl daemon-reload
systemctl start twosides-lab
for attempt in {1..30}; do
    pid=$(systemctl show -p MainPID --value twosides-lab)
    if grep -azFxq lab.chain "/proc/$pid/cmdline" 2>/dev/null &&
       [[ $(curl -s -m2 -o /dev/null -w '%{http_code}' http://127.0.0.1:8792/ || true) == 401 ]]; then
        trap - ERR
        echo "Demo chain runtime ready. No phase started. Test both accounts and explicitly start phase 1."
        exit 0
    fi
    sleep 1
done
restore
