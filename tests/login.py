import sys, tempfile, sqlite3
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import register_login as login

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    site = root/'site'
    site.write_text('server_name x.30na.top;\n    location = /projects/ { }\n    location = /hpr/ { }')
    (root/'web').mkdir()
    page = root/'web/projects.html'
    page.write_text('<ul><li>HPR</li></ul>')
    original = site.read_bytes(), page.read_bytes()
    db = sqlite3.connect(root/'projects.sqlite3')
    db.executescript('PRAGMA user_version=1; CREATE TABLE projects(project_id TEXT PRIMARY KEY,title TEXT,url TEXT UNIQUE);')
    with patch.object(login.subprocess,'run'), patch.object(login,'check') as check:
        check.side_effect=[None,None,None,ValueError('bad route')]
        try:
            login.register(site,root)
        except ValueError as e:
            assert str(e)=='bad route'
        else:
            raise AssertionError('missing failure')
        assert original==(site.read_bytes(),page.read_bytes())
        assert not db.execute('SELECT * FROM projects').fetchall()
        check.side_effect=None
        for _ in range(2):
            login.register(site,root)
        assert site.read_text().count(login.ROUTE)==1 and '/hpr/' in site.read_text()
        assert 'auth_request /oauth2/auth;' in login.ROUTE
        assert page.read_text().count(login.URL)==1 and 'HPR' in page.read_text()
        assert db.execute('SELECT * FROM projects').fetchall()==[(login.SLUG,login.TITLE,login.URL)]
    db.close()

with tempfile.TemporaryDirectory() as tmp:
    config = Path(tmp)/'installation'
    for invalid in ['','trade.30na.top:8080','*','x\ndomain=y.example','a..b','a.example/path']:
        config.write_text('domain='+invalid)
        try:
            login.login_domain(config)
        except ValueError:
            continue
        raise AssertionError(invalid)
    config.write_text('domain=trade.30na.top\noperator=operator@example.org\n')
    login.DOMAIN = login.login_domain(config)
    login.URL = f'https://{login.DOMAIN}/{login.SLUG}/'
    conf, html = login.prepare('server_name trade.30na.top;\nlocation = /projects/ { }','<ul></ul>')
    assert 'https://trade.30na.top/trading-2sides/' in html and 'x.30na.top' not in conf+html
