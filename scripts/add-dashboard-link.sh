#!/usr/bin/env bash
# Add the local account dashboard to the existing protected Projects page.
set -euo pipefail
state=/var/lib/30na-login
page="$state/web/projects.html"
exec 9>/run/lock/30na-login-install.lock
flock 9
[[ -f "$page" && ! -L "$page" ]] || { echo "Projects page not found: $page" >&2; exit 1; }
stage=$(mktemp "$state/web/.projects.XXXXXXXX")
trap 'rm -f -- "$stage"' EXIT
cp -p "$page" "$stage"
python3 - "$stage" <<'PY'
from html.parser import HTMLParser
from pathlib import Path
import re
import sys

class Links(HTMLParser):
    found = False

    def handle_starttag(self, tag, attrs):
        if tag == 'a' and dict(attrs).get('href', '').rstrip('/') in (
            '/trading-2sides-next', 'https://trade.30na.top/trading-2sides-next'
        ):
            self.found = True

page = Path(sys.argv[1])
html = page.read_text()
links = Links()
links.feed(html)
if not links.found:
    link = '<a href="/trading-2sides-next/">Two Sides Trades · مدیریت حساب‌ها و فازها</a>'
    insert = re.search(r'<ul\b[^>]*>', html, re.I)
    if insert:
        pos = insert.end()
        item = '<li>' + link + '</li>'
    else:
        heading = re.search(r'</h1\s*>', html, re.I)
        if not heading:
            raise SystemExit('Unknown Projects template')
        pos = heading.end()
        item = '<p>' + link + '</p>'
    page.write_text(html[:pos] + item + html[pos:])
PY
if cmp -s "$page" "$stage"; then
    echo "Dashboard link already present"
else
    backup=$(mktemp "$state/projects.before-twosides.XXXXXXXX")
    install -m 600 "$page" "$backup"
    mv -T "$stage" "$page"
    echo "Dashboard link added. Backup: $backup"
fi
cat /opt/twosides-next/lab/ACCOUNT_DASHBOARD_VERSION
