"""Register the local simulator with the existing 30na-login v1 gateway."""
from contextlib import closing
from pathlib import Path
import os
import re
import sqlite3
import subprocess
import tempfile
import time

SITE = Path('/etc/nginx/sites-available/30na-login-local')
STATE = Path('/var/lib/30na-login')
DOMAIN = 'x.30na.top'
SLUG = 'trading-2sides'
TITLE = 'Two Sides Trades'
URL = f'https://{DOMAIN}/{SLUG}/'
ROUTE = '''    # trading-2sides simulator
    location = /trading-2sides { return 308 /trading-2sides/; }
    location = /trading-2sides/ {
        auth_request /oauth2/auth;
        error_page 401 =302 /login/;
        proxy_set_header Host 127.0.0.1;
        proxy_set_header Authorization "";
        proxy_set_header Cookie "";
        proxy_pass http://127.0.0.1:8790/;
        add_header Cache-Control "no-store" always;
    }
    location ^~ /trading-2sides/ { return 404; }
'''


OLD_LAB_ROUTE = '''    # private Two Sides Lab
    location = /trading-2sides-lab { return 308 /trading-2sides-lab/; }
    location ^~ /trading-2sides-lab/ {
        auth_request /oauth2/auth;
        error_page 401 =302 /login/;
        auth_request_set $lab_email $upstream_http_x_auth_request_email;
        proxy_pass_request_headers off;
        proxy_set_header Host 127.0.0.1:8792;
        proxy_set_header X-Lab-Email $lab_email;
        proxy_set_header Origin $http_origin;
        proxy_set_header Content-Type $content_type;
        client_max_body_size 8k;
        proxy_pass http://unix:/run/twosides-lab/gateway.sock;
        add_header Cache-Control "no-store" always;
    }
'''

LAB_ROUTE = OLD_LAB_ROUTE.replace(
    '        proxy_pass_request_headers off;',
    '        auth_request_set $lab_subject $upstream_http_x_auth_request_user;\n'
    '        proxy_pass_request_headers off;'
).replace('        proxy_set_header Origin', '        proxy_set_header X-Lab-Subject $lab_subject;\n        proxy_set_header Origin')

def prepare(config, page):
    if ROUTE == LAB_ROUTE and config.count(OLD_LAB_ROUTE)==1 and LAB_ROUTE not in config:
        config = config.replace(OLD_LAB_ROUTE, LAB_ROUTE)
    anchors = list(re.finditer(r'(?m)^[ \t]*location = /projects/ \{', config))
    if len(anchors) != 1 or f'server_name {DOMAIN};' not in config:
        raise ValueError('Unexpected gateway')
    pos = anchors[0].start()
    if ROUTE not in config:
        if re.search(r"/"+re.escape(SLUG)+r"(?=[/\s{])", config):
            raise ValueError('Conflicting simulator route')
        config = config[:pos] + ROUTE + config[pos:]
    if f'href="{URL}"' not in page and f'href="/{SLUG}/"' not in page:
        if page.lower().count('</ul>') != 1:
            raise ValueError('Unexpected projects page')
        pos = page.lower().index('</ul>')
        page = page[:pos] + f'<li><a href="{URL}">{TITLE}</a></li>' + page[pos:]
    return config, page


def write(path, content):
    meta = path.stat()
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
    try:
        tmp.write_text(content, encoding='utf8')
        os.chown(tmp, meta.st_uid, meta.st_gid)
        tmp.chmod(meta.st_mode & 0o777)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def check(url, expected):
    code = subprocess.check_output(['curl','--noproxy','*','--max-time','6','-sS',
        '--resolve',DOMAIN+':443:127.0.0.1','-o','/dev/null','-w','%{http_code}',url], text=True)
    if code != expected:
        raise RuntimeError(f'{url} returned {code}, expected {expected}')


def reload_site():
    subprocess.run(['nginx','-t'], check=True)
    subprocess.run(['systemctl','reload','nginx'], check=True)


def register(site, state, lab=False):
    if lab:
        global SLUG, TITLE, URL, ROUTE
        SLUG='trading-2sides-lab'
        TITLE='Two Sides MT5 Lab'
        URL=f'https://{DOMAIN}/{SLUG}/'
        ROUTE=LAB_ROUTE
    page = state / 'web/projects.html'
    db = state / 'projects.sqlite3'
    old, html = site.read_text(), page.read_text()
    new, portal = prepare(old, html)
    if lab:
        check('http://127.0.0.1:8792/', '401')
    else:
        check('http://127.0.0.1:8790/', '200')
        check('http://127.0.0.1:8790/health', '200')
    check(f'https://{DOMAIN}/projects/', '302')
    subprocess.run(['nginx','-t'], check=True)
    changed = linked = False
    try:
        with closing(sqlite3.connect(db.as_uri()+'?mode=rw',uri=True)) as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            if conn.execute('PRAGMA user_version').fetchone()[0] != 1:
                raise ValueError('Unknown registry schema')
            row = conn.execute('SELECT title,url FROM projects WHERE project_id=?',(SLUG,)).fetchone()
            if row is None:
                conn.execute('INSERT INTO projects(project_id,title,url) VALUES(?,?,?)',(SLUG,TITLE,URL))
            elif row != (TITLE,URL):
                raise ValueError('Conflicting registry entry')
            if old != new:
                write(site,new)
                changed = True
                reload_site()
            for attempt in range(12):
                try:
                    check(URL[:-1],'308')
                    check(URL,'302')
                    if lab:
                        check(URL+'phase/1','302')
                    else:
                        check(URL+'health','404')
                    break
                except RuntimeError:
                    if attempt == 11:
                        raise
                    time.sleep(.4)
            if html != portal:
                write(page,portal)
                linked = True
    except BaseException:
        if linked:
            write(page,html)
        if changed:
            write(site,old)
            reload_site()
        raise
    print('Registered', TITLE, URL)


def login_domain(path):
    domains = [line[7:] for line in path.read_text().splitlines() if line.startswith("domain=")]
    label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    if len(domains) != 1 or len(domains[0]) > 253 or not re.fullmatch(
        rf"(?:{label}\.)+{label}", domains[0]
    ):
        raise ValueError("Invalid shared login domain")
    return domains[0]


if __name__ == "__main__":
    if Path('/etc/nginx/sites-enabled/30na-login-local').resolve() != SITE:
        raise SystemExit('Existing 30na-login site required')
    import sys
    DOMAIN = login_domain(Path("/etc/30na-login/local/installation"))
    URL = f"https://{DOMAIN}/{SLUG}/"
    if sys.argv[1:] == ["--domain"]:
        print(DOMAIN)
        sys.exit(0)
    register(SITE, STATE, sys.argv[1:]==['--lab'])
