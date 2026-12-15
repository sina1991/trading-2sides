#!/usr/bin/env bash
# Open a password-protected view of the account service's existing X display.
set -euo pipefail

[[ $EUID == 0 ]] || { echo "Run as root" >&2; exit 1; }
command -v x11vnc >/dev/null || { echo "Install x11vnc first" >&2; exit 1; }
service=twosides-next.service
service_user=$(systemctl show -p User --value "$service")
pid=$(systemctl show -p MainPID --value "$service")
[[ $service_user == twosides-next && $pid -gt 0 ]] || { echo "Account service is not running" >&2; exit 1; }

selected=$(python3 - "$pid" <<'PY'
import os
from pathlib import Path
import sys

pending = [int(sys.argv[1])]
while pending:
    pid = pending.pop()
    root = Path("/proc") / str(pid)
    try:
        children = (root / "task" / str(pid) / "children").read_text().split()
        pending.extend(map(int, children))
        env = dict(os.fsdecode(item).split("=", 1) for item in
                   (root / "environ").read_bytes().split(b"\0") if b"=" in item)
        args = (root / "cmdline").read_bytes().split(b"\0")
    except (FileNotFoundError, ProcessLookupError):
        continue
    if b"lab.account_dashboard" in args and env.get("DISPLAY") and env.get("XAUTHORITY"):
        print(env["DISPLAY"])
        print(env["XAUTHORITY"])
        break
else:
    raise SystemExit("Cannot find the account dashboard X display and authority")
PY
)
mapfile -t xenv <<< "$selected"
[[ ${#xenv[@]} == 2 ]]
if command -v xprop >/dev/null && command -v openbox >/dev/null; then
    if ! runuser -u "$service_user" -- env XAUTHORITY="${xenv[1]}" \
        xprop -display "${xenv[0]}" -root _NET_SUPPORTING_WM_CHECK | grep -q 'window id'; then
        runuser -u "$service_user" -- env DISPLAY="${xenv[0]}" XAUTHORITY="${xenv[1]}" \
            openbox --sm-disable </dev/null >/dev/null 2>&1 &
    fi
fi
temp=$(mktemp -d)
trap 'rm -f -- "$temp/passwd"; rmdir -- "$temp"' EXIT
chown "$service_user:$(id -gn "$service_user")" "$temp"

runuser -u "$service_user" -- x11vnc -storepasswd "$temp/passwd"
runuser -u "$service_user" -- x11vnc -localhost -display "${xenv[0]}" \
    -auth "${xenv[1]}" -rfbport 5905 -rfbauth "$temp/passwd" -once
