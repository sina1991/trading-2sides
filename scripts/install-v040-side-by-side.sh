#!/usr/bin/env bash
# Install the demo-only worker service alongside v0.3.0.
set -Eeuo pipefail

[[ "$EUID" == 0 ]] || { echo "Run as root" >&2; exit 1; }
[[ $# == 1 ]] || { echo "Usage: $0 /etc/nginx/sites-enabled/TRADE_VHOST" >&2; exit 1; }
vhost=$(realpath -e -- "$1")
[[ "$vhost" == /etc/nginx/* && -f "$vhost" ]]
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
app=/opt/twosides-v040
config=/etc/twosides-v040
state=/var/lib/twosides-v040
wine_user=twosides-v040
wine=/opt/wine-devel/bin/wine
old=/var/lib/twosides-next/.wine-accounts/drive_c
portal=/var/lib/30na-login/web/projects.html
exec 9>/run/lock/30na-login-install.lock
flock 9
[[ -x "$wine" && -f "$old/Python311/python.exe" && -f "$old/Accounts/Slot01/terminal64.exe" ]]
[[ -f "$portal" && ! -L "$portal" ]]
python3 - "$vhost" <<'PY'
from pathlib import Path
import re
import sys

source = Path(sys.argv[1]).read_text()
if not re.search(r"^\s*server_name\s+trade\.30na\.top\s*;", source, re.M):
    raise SystemExit("Expected the trade.30na.top TLS vhost")
pattern = r"^([ \t]*)location\s+(?:\^~\s+)?/trading-2sides-next/\s*\{"
if len(re.findall(pattern, source, re.M)) != 1:
    raise SystemExit("Expected one existing /trading-2sides-next/ location in this file")
PY

if ! id "$wine_user" >/dev/null 2>&1; then
    useradd --system --user-group --home-dir "$state" --shell /usr/sbin/nologin "$wine_user"
fi
install -d -o "$wine_user" -g "$wine_user" -m 750 "$state"
install -d -m 755 "$app"
install -d -o root -g "$wine_user" -m 750 "$config"
staged=$(mktemp -d "$app/.code.XXXXXXXX")
trap 'rm -rf -- "$staged"' EXIT
cp -a "$repo/lab" "$staged/"
if [[ -d "$app/lab" ]]; then
    diff -qr --exclude=__pycache__ "$app/lab" "$staged/lab" || {
        echo "Different code is already installed in $app" >&2; exit 1;
    }
else
    mv -T "$staged/lab" "$app/lab"
fi
[[ -x "$app/venv/bin/python" ]] || python3 -m venv "$app/venv"
"$app/venv/bin/python" -c 'import cryptography, flask' 2>/dev/null ||
    "$app/venv/bin/python" -m pip install 'Flask>=3,<4' 'cryptography>=41'
for name in vault operator terminals.json; do
    if [[ ! -e "$config/$name" ]]; then
        secret=$(mktemp "$config/.secret.XXXXXXXX")
        case "$name" in
            vault) "$app/venv/bin/python" -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())' > "$secret";;
            operator) "$app/venv/bin/python" -c 'import secrets; print(secrets.token_urlsafe(32))' > "$secret";;
            terminals.json) printf '[]\n' > "$secret";;
        esac
        chown "root:$wine_user" "$secret"
        chmod 640 "$secret"
        mv -T "$secret" "$config/$name"
    fi
done

prefix="$state/.wine"
if [[ ! -d "$prefix/drive_c/windows" ]]; then
    runuser -u "$wine_user" -- env HOME="$state" WINEPREFIX="$prefix" WINEDEBUG=-all \
        WINEDLLOVERRIDES='mscoree,mshtml=' xvfb-run -a timeout -k 10 120 "$wine" wineboot -u
fi
drive="$prefix/drive_c"
if [[ ! -d "$drive/Python311" ]]; then
    cp -a "$old/Python311" "$drive/"
    chown -R "$wine_user:$wine_user" "$drive/Python311"
fi
for name in Slot01 Slot02; do
    slot="$drive/Accounts/$name"
    install -d -o "$wine_user" -g "$wine_user" -m 750 "$slot"
    if [[ ! -s "$slot/terminal64.exe" ]]; then
        find "$old/Accounts/Slot01" -maxdepth 1 -type f \
            \( -iname '*.exe' -o -iname '*.dll' -o -iname '*.dat' -o -iname '*.chm' \) \
            -exec install -o "$wine_user" -g "$wine_user" -m 640 -t "$slot" -- {} +
    fi
    test -s "$slot/terminal64.exe"
done

unit=/etc/systemd/system/twosides-v040.service
if [[ ! -e "$unit" ]]; then
    cat > "$unit" <<'UNIT'
[Unit]
Description=Two Sides Trades 0.4.0 Demo
After=network-online.target

[Service]
Type=simple
User=twosides-v040
WorkingDirectory=/opt/twosides-v040
Environment=HOME=/var/lib/twosides-v040
Environment=WINEPREFIX=/var/lib/twosides-v040/.wine
Environment=WINEDEBUG=-all
Environment=ACCOUNT_DASHBOARD_VAULT=/etc/twosides-v040/vault
Environment=ACCOUNT_DASHBOARD_OPERATOR=/etc/twosides-v040/operator
Environment=ACCOUNT_DASHBOARD_TERMINALS=/etc/twosides-v040/terminals.json
Environment=ACCOUNT_DASHBOARD_ORIGIN=https://trade.30na.top
Environment='ACCOUNT_DASHBOARD_MT5_COMMAND=["/opt/wine-devel/bin/wine","C:/Python311/python.exe"]'
ExecStart=/usr/bin/xvfb-run -a /opt/twosides-v040/venv/bin/python -B -m lab.account_dashboard
Restart=on-failure

[Install]
WantedBy=multi-user.target
UNIT
    systemctl daemon-reload
fi
systemctl enable --now twosides-v040.service
ready=0
for _ in $(seq 1 15); do
    headers=$(curl -sS --max-time 2 -D - -o /dev/null http://127.0.0.1:8794/trading-2sides-v040/ 2>/dev/null || true)
    if [[ "$headers" == *'Basic realm="Two Sides Trades 0.4.0"'* ]]; then
        ready=1
        break
    fi
    sleep 1
done
[[ "$ready" == 1 ]] || { echo "New service did not pass its health check" >&2; exit 1; }

backup=$(mktemp "$config/nginx.before.XXXXXXXX")
cp -p "$vhost" "$backup"
if python3 - "$vhost" <<'PY'
from pathlib import Path
import os
import re
import shutil
import sys
import tempfile

path = Path(sys.argv[1])
source = path.read_text()
marker = "# Two Sides v0.4.0 demo"
if marker in source:
    raise SystemExit(10)
pattern = r"^([ \t]*)location\s+(?:\^~\s+)?/trading-2sides-next/\s*\{"
match = re.search(pattern, source, re.M)
prefix = match[1]
block = (
    marker + "\n"
    "location ^~ /trading-2sides-v040/ {\n"
    "    proxy_pass http://127.0.0.1:8794;\n"
    "    proxy_set_header Host $host;\n"
    "    proxy_set_header X-Forwarded-Proto $scheme;\n"
    "}\n\n"
)
with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as staged:
    staged.write(source[:match.start()] + "".join(prefix + line for line in block.splitlines(True)) +
                 source[match.start():])
shutil.copystat(path, staged.name)
os.replace(staged.name, path)
PY
then
    if ! nginx -t || ! systemctl reload nginx; then
        cp -p "$backup" "$vhost"
        nginx -t && systemctl reload nginx
        exit 1
    fi
else
    status=$?
    [[ "$status" == 10 ]] || exit "$status"
fi

headers=$(curl -sS --max-time 10 -D - -o /dev/null https://trade.30na.top/trading-2sides-v040/)
[[ "$headers" == *'Basic realm="Two Sides Trades 0.4.0"'* ]] || {
    echo "Public route has not passed verification. The dashboard link was not published." >&2; exit 1;
}
python3 - "$portal" <<'PY'
from pathlib import Path
import os
import re
import shutil
import sys
import tempfile

path = Path(sys.argv[1])
source = path.read_text()
if "href=\"/trading-2sides-v040/\"" not in source:
    listing = re.search(r"<ul\b[^>]*>", source, re.I)
    heading = re.search(r"</h1\s*>", source, re.I)
    anchor = listing or heading
    if anchor is None:
        raise SystemExit("Unsupported Projects page layout")
    link = '<a href="/trading-2sides-v040/">Two Sides Trades 0.4.0 · دمو</a>'
    wrapper = "li" if listing else "p"
    with tempfile.NamedTemporaryFile(dir=path.parent.parent, prefix="projects.before-v040.", delete=False) as backup:
        shutil.copyfile(path, backup.name)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as staged:
        staged.write(source[:anchor.end()] + f"<{wrapper}>{link}</{wrapper}>" + source[anchor.end():])
    shutil.copystat(path, staged.name)
    os.replace(staged.name, path)
PY
printf '%s\n' 'https://trade.30na.top/trading-2sides-v040/' 'Username: operator' \
    'Password file: /etc/twosides-v040/operator'
