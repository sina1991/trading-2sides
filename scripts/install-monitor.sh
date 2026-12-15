#!/usr/bin/env bash
# Add monitoring only to an existing connection-test installation.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $EUID == 0 ]] || exit 1
exec 8>/run/lock/twosides-headless.lock
flock -n 8
app=/opt/twosides-lab
dir=/etc/systemd/system/twosides-lab.service.d
drop=$dir/58-monitor.conf
demo=$dir/59-demo-test.conf
[[ ! -e $demo ]] || { echo "Demo test already installed. Inspect both accounts."; exit 1; }
[[ $# == 0 || ( $# == 1 && $1 == --demo-test ) ]] || exit 1
pid=$(systemctl show -p MainPID --value twosides-lab)
[[ -f $app/.managed && -s $dir/40-sso.conf && ! -e $dir/60-direct.conf ]]
grep -azFxq lab.probe "/proc/$pid/cmdline" || { echo "Active lab.probe required"; exit 1; }
grep -azFxq 'WINEPREFIX=/var/lib/twosides-demo/.wine11' "/proc/$pid/environ"
systemctl is-active --quiet twosides-demo
for unit in twosides-demo twosides-lab; do
    systemctl is-enabled --quiet "$unit" || { echo "$unit is not enabled at boot"; exit 1; }
done
for role in Prop Personal; do
    [[ -s /var/lib/twosides-demo/.wine11/drive_c/$role/terminal64.exe ]] || exit 1
done
"$app/venv/bin/python" -B -m unittest discover -s tests -p 'test_*.py'
if [[ $# == 1 ]]; then
    grep -azFxq TWOSIDES_MONITOR=1 "/proc/$pid/environ"
    python3 -I scripts/check-monitor.py
    pins=$(python3 -I - <<'PYTHON'
import hashlib, getpass, re, sys
with open("/dev/tty","w") as tty:
    for role, suffix in (("PROP","9288"), ("PERSONAL","5315")):
        login = getpass.getpass(f"{role} full demo login ending {suffix} (not password): ", stream=tty)
        if not re.fullmatch(r"[1-9][0-9]{4,18}", login) or not login.endswith(suffix):
            sys.exit("Unexpected login")
        print(f"Environment=DEMO_{role}_SHA=" + hashlib.sha256(login.encode()).hexdigest())
PYTHON
)
    echo "All authorized panel users can submit demo pairs. No automatic entries."
fi
backup=$(mktemp -d /root/twosides-monitor.XXXXXXXX)
cp -a "$app/lab" "$backup/"
if [[ -f $drop ]]; then cp -a "$drop" "$backup/"; fi
echo "Code backup: $backup"
rollback() {
    trap - ERR
    systemctl stop twosides-lab || true
    rm -f "$demo"
    cp -a "$backup/lab/." "$app/lab/"
    if [[ -f $backup/58-monitor.conf ]]; then
        cp -a "$backup/58-monitor.conf" "$drop"
    else
        rm -f "$drop"
    fi
    systemctl daemon-reload
    systemctl start twosides-lab
    echo "Previous runtime restored. Inspect service status."
    exit 1
}
trap rollback ERR
systemctl stop twosides-lab
install -m644 lab/*.py "$app/lab/"
install -m644 lab/templates/*.html "$app/lab/templates/"
printf '%s\n' '[Service]' 'Environment=TWOSIDES_MONITOR=1' >"$drop"
if [[ $# == 1 ]]; then
    (umask 077; printf '%s\n' '[Service]' 'Environment=TWOSIDES_DEMO_TEST=1' "$pins" >"$demo")
fi
systemctl daemon-reload
systemctl start twosides-lab
for n in {1..35}; do
    pid=$(systemctl show -p MainPID --value twosides-lab)
    if grep -azFxq lab.probe "/proc/$pid/cmdline" 2>/dev/null &&
       grep -azFxq TWOSIDES_MONITOR=1 "/proc/$pid/environ" &&
       [[ -S /run/twosides-lab/gateway.sock ]] &&
       [[ $(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8792/ || true) == 401 ]]; then
        if [[ $# == 1 ]]; then
            grep -azFxq TWOSIDES_DEMO_TEST=1 "/proc/$pid/environ" || rollback
            echo "Manual demo test installed. No order requested."
        else
            echo 'Monitor installed. Check phase 1. Orders disabled.'
        fi
        trap - ERR
        exit 0
    fi
    sleep 1
done
rollback
