#!/usr/bin/env bash
# Manual.demo_call reads the worker from disk for each isolated request.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $EUID == 0 ]]
exec 8>/run/lock/twosides-headless.lock
flock -n 8
app=/opt/twosides-lab
dst=$app/lab/mt5_worker.py
pid=$(systemctl show -p MainPID --value twosides-lab)
grep -azFxq lab.probe "/proc/$pid/cmdline"
grep -azFxq TWOSIDES_DEMO_TEST=1 "/proc/$pid/environ"
[[ -f $app/.managed && -f $dst && ! -L $dst ]]
case $(sha256sum "$dst" | cut -d' ' -f1) in
    91282c5b515aa93739439c8db66231153f64684fb48c9434e44105fb6cda2eb4|3864ef1e1da80b4cac6a61b75c4fd5e7caf24fe2b401f2617265b02917de6ff8) ;;
    *) cmp -s lab/mt5_worker.py "$dst" || { echo "Unknown installed worker. Stopped."; exit 1; };;
esac
"$app/venv/bin/python" -B -m unittest discover -s tests -p 'test_*.py'
"$app/venv/bin/python" -I -B scripts/check-permissions.py --check-buy
if cmp -s lab/mt5_worker.py "$dst"; then echo "Worker already current"; exit 0; fi
backup=$(mktemp -d /root/twosides-quote.XXXXXXXX)
cp -a "$dst" "$backup/"
echo "Backup: $backup"
tmp=$(mktemp "$app/lab/.worker.XXXXXXXX")
trap 'rm -f "$tmp"' EXIT
install -m644 lab/mt5_worker.py "$tmp"
mv -fT "$tmp" "$dst"
cmp lab/mt5_worker.py "$dst"
echo "Demo worker updated. No service restart or order requested."
