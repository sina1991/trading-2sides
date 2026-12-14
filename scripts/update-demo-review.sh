#!/usr/bin/env bash
# Existing demo installation only. Keep the panel idle throughout.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $EUID == 0 ]]
exec 8>/run/lock/twosides-headless.lock
flock -n 8
app=/opt/twosides-lab
base=5f2fc9d3b8b3465446181cad254cc354bf55af67
files=(lab/app.py lab/manual.py lab/mt5_worker.py lab/templates/manual.html)
pid=$(systemctl show -p MainPID --value twosides-lab)
[[ -f $app/.managed ]]
grep -azFxq TWOSIDES_DEMO_TEST=1 "/proc/$pid/environ"
grep -azFxq TWOSIDES_MONITOR=1 "/proc/$pid/environ"
tmp=$(mktemp -d /root/twosides-review.XXXXXXXX)
echo "Backup: $tmp"
mkdir -p "$tmp"/{base,current}/lab/templates
for f in "${files[@]}"; do
    [[ -f $app/$f && ! -L $app/$f ]]
    git show "$base:$f" > "$tmp/base/$f"
    cp -a "$app/$f" "$tmp/current/$f"
done
case ${1:-update} in
    update) from=$tmp/base; to=$PWD ;;
    rollback) from=$PWD; to=$tmp/base ;;
    *) exit 2 ;;
esac
current=true
for f in "${files[@]}"; do cmp -s "$to/$f" "$app/$f" || current=false; done
if [[ $current == true ]]; then echo "Already installed. No restart."; exit 0; fi
# 748bf61 and 8b91269 installed the same four files. Accept only a complete match.
if [[ $to == "$PWD" ]] && ! cmp -s "$from/lab/manual.py" "$app/lab/manual.py"; then
    from=$tmp/previous
    mkdir -p "$from/lab/templates"
    for f in "${files[@]}"; do
        git show "8b91269b62c62162ed4495a30b4362639cf96078:$f" > "$from/$f"
    done
fi
for f in "${files[@]}"; do cmp "$from/$f" "$app/$f"; done
if [[ $to == "$PWD" ]]; then
    "$app/venv/bin/python" -B -m unittest discover -s tests -p 'test_*.py'
fi
"$app/venv/bin/python" -I -B scripts/check-permissions.py --positions | python3 -I -c '
import ast,sys
lines=sys.stdin.readlines()
if len(lines)!=2: sys.exit("Incomplete inspection")
for role,line in zip(("PROP","PERSONAL"),lines):
    name,raw=line.split(" ",1)
    row=ast.literal_eval(raw)
    if "error" in row:
        print(role, row["error"], "terminal_count", row.get("terminal_count","unknown"))
        sys.exit("Inspection failed. No update.")
    if name!=role or row.get("open_count")!=0 or row.get("pending_count")!=0 or row.get("positions")!=[]:
        sys.exit("Accounts not confirmed empty")
    print(role,"empty")
'
copy_files() {
    local f
    for f in "${files[@]}"; do install -m644 "$1/$f" "$app/$f" || return 1; done
}
restore() {
    trap - ERR
    systemctl stop twosides-lab
    copy_files "$tmp/current"
    systemctl start twosides-lab
    exit 1
}
systemctl stop twosides-lab
trap restore ERR
copy_files "$to"
systemctl start twosides-lab
for n in {1..20}; do
    if systemctl is-active --quiet twosides-lab &&
       [[ $(curl -s -m 2 -o /dev/null -w '%{http_code}' http://127.0.0.1:8792/demo) == 401 ]]; then
        echo "Demo panel responding. Verify review in dashboard."
        exit 0
    fi
    sleep 1
done
restore
