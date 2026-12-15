#!/usr/bin/env bash
# Explicit deployment for an existing SSO lab. No automatic account import or start.
set -euo pipefail
[[ ! -e /etc/systemd/system/twosides-lab.service.d/59-demo-test.conf ]] || { echo "Demo test installed. Inspect both terminals first."; exit 1; }
cd "$(dirname "$0")/.."
[[ $EUID == 0 ]] || { echo "Run using sudo"; exit 1; }
app=/opt/twosides-lab
dir=/etc/systemd/system/twosides-lab.service.d
[[ -f $app/.managed && -s $dir/40-sso.conf && -s /etc/twosides-lab/sso-email ]] || {
    echo "Existing lab SSO required"; exit 1; }
if [[ -f $dir/60-direct.conf ]]; then
    echo "Already configured. Do not restart during trading."; exit 1
fi
"$app/venv/bin/python" -m unittest discover -s tests -p 'test_*.py'
base=/var/lib/twosides-demo/.wine/drive_c
for name in Prop/terminal64.exe Personal/terminal64.exe Python311/python.exe; do
    [[ -s $base/$name ]] || { echo "Missing $name in desktop Wine prefix"; exit 1; }
done
if grep -qx 'Environment=TWOSIDES_SIGNAL=immediate' "$dir/50-headless.conf" 2>/dev/null; then
    "$app/venv/bin/python" -B -m lab.immediate
else
for key in HPR_TEST_PORT HPR_TEST_USER; do
    grep -Eq "^$key=.+" /etc/twosides-lab/hpr.env || { echo "Missing $key"; exit 1; }
done
fi
# Ensure the new executable exists before selecting it.
install -m644 lab/*.py "$app/lab/"
install -m644 scripts/lab-launch.py "$app/"
install -m644 lab/templates/*.html "$app/lab/templates/"
printf '%s\n' '[Service]' 'Environment=TWOSIDES_ENTRY=direct' > "$dir/60-direct.conf"
bash scripts/install-lab-login.sh
systemctl is-active --quiet twosides-lab
pid=$(systemctl show -p MainPID --value twosides-lab)
grep -azFxq 'lab.direct' "/proc/$pid/cmdline" || { echo "Direct runtime not confirmed"; exit 1; }
echo "Direct panel running. No phase started by installer."
