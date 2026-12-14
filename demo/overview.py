"""Private, read-only overview of two local MT5 demo snapshots."""
import html
import math
import time
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = Path.home()/'.wine/drive_c'


def snapshot(path):
    try:
        with path.open(encoding='utf8') as f:
            if not 0 <= time.time()-path.stat().st_mtime < 10:
                return None
            mode,login,server,currency,b,e,n,symbol = f.read(2048).strip().split('\t')
        if (mode!='DEMO' or not login.isdecimal() or int(login)<=0 or not server
                or not n.isdecimal() or not all(math.isfinite(float(x)) for x in (b,e))):
            return None
        return (server,login), [server,'••'+login[-4:],symbol,currency,b,e,n]
    except (OSError,ValueError):
        return None


def page(base):
    rows = [snapshot(base/name/'MQL5/Files/twosides.tsv') for name in ('Prop','Personal')]
    status = 'در انتظار اتصال هر دو دمو'
    if all(rows):
        status = 'دو دموی متصل' if rows[0][0]!=rows[1][0] else 'هشدار · حساب تکراری'
    cards = ''
    for name,row in zip(('دموی پراپ','دموی شخصی'),rows):
        cards += '<article><h2>'+name+'</h2>'
        if row:
            for label,value in zip(('سرور','حساب','نماد','ارز','بالانس','اکوییتی','پوزیشن باز'),row[1]):
                cards += '<p>'+label+'<bdi dir=ltr>'+html.escape(value)+'</bdi></p>'
        else:
            cards += 'قطع ارتباط یا داده نامعتبر'
        cards += '</article>'
    return ("""<!doctype html><html dir=rtl lang=fa><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1"><meta http-equiv=refresh content=3>
<title>Overview · MT5</title><style>body{background:#0b1725;color:#e3edf8;max-width:900px;margin:6% auto;padding:16px;font:16px/1.8 Tahoma}
main{display:flex;flex-wrap:wrap;gap:14px}article{flex:1 1 270px;background:#172b3f;padding:22px;border-radius:20px}
p{display:flex;justify-content:space-between;border-bottom:1px solid #30475b}h2,bdi{color:#69e3cb}</style>
<h1>فاز اول · Overview</h1><h3>"""+status+'</h3><main>'+cards+'</main>فقط پایش دمو · به‌روزرسانی هر ۳ ثانیه').encode()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.headers.get('Host','').split(':')[0] not in ('127.0.0.1','localhost'):
            return self.send_error(403)
        if self.path not in ('/','/health'):
            return self.send_error(404)
        data = page(BASE) if self.path=='/' else b'overview ok\n'
        self.send_response(200)
        self.send_header('Content-Type','text/html; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Security-Policy',"default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'")
        self.send_header('Content-Length',str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == '__main__':
    ThreadingHTTPServer(('127.0.0.1',8791),Handler).serve_forever()
