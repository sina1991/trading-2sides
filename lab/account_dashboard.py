"""Independent account registry and read-only MT5 dashboard."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import fcntl
import json
import math
import os
from pathlib import Path, PureWindowsPath
import re
import secrets
import sqlite3
import time
from threading import Event

from cryptography.fernet import Fernet
from flask import Flask, abort, jsonify, redirect, render_template, request, Response, url_for
from werkzeug.serving import make_server

from .broker import probe_error, run_snapshot

PREFIX = "/trading-2sides-next"
VERSION = Path(__file__).with_name("ACCOUNT_DASHBOARD_VERSION").read_text().strip()
POLL_SECONDS = 10
FRESH_SECONDS = 30


class Accounts:
    def __init__(self, path, key, read_snapshot, clock=time.time):
        self.path = path
        self.vault = Fernet(key)
        self.read_snapshot = read_snapshot
        self.clock = clock
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS accounts (
                    id INTEGER PRIMARY KEY,
                    login TEXT NOT NULL,
                    server TEXT NOT NULL COLLATE NOCASE,
                    credential BLOB NOT NULL,
                    quote TEXT,
                    UNIQUE(login, server)
                )
            """)

    def register(self, login, password, server):
        login, server = login.strip(), server.strip()
        if (not re.fullmatch(r"[1-9][0-9]{0,18}", login) or int(login) >= 2**63
                or not server or len(server) > 128 or not server.isprintable()
                or not 1 <= len(password) <= 512):
            raise ValueError("Invalid account")
        credential = self.vault.encrypt(password.encode())
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""
                INSERT INTO accounts(login, server, credential) VALUES (?, ?, ?)
                ON CONFLICT(login, server) DO UPDATE SET
                    server=excluded.server, credential=excluded.credential, quote=NULL
            """, (login, server, credential))

    def public(self, eligible_only=False):
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("SELECT id, login, server, quote FROM accounts ORDER BY id").fetchall()
        result = []
        for account_id, login, server, raw in rows:
            quote = json.loads(raw) if raw else {"state": "pending"}
            if quote["state"] == "connected" and not 0 <= self.clock() - quote["checked"] < FRESH_SECONDS:
                quote = {"state": "stale", "checked": quote["checked"]}
            if not eligible_only or quote["state"] == "connected":
                result.append(dict(id=account_id, login=login, broker=server, **quote))
        return result

    def poll(self):
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("SELECT id, login, server, credential, quote FROM accounts").fetchall()
        due = []
        for row in rows:
            quote = json.loads(row[4]) if row[4] else {}
            if not 0 <= self.clock() - quote.get("checked", -POLL_SECONDS) < POLL_SECONDS:
                due.append(row)
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(self._poll_one, due))

    def _poll_one(self, row):
        account_id, login, server, credential, _ = row
        try:
            q = self.read_snapshot(dict(login=login, server=server,
                                        password=self.vault.decrypt(credential).decode()))
            if q.get("connected") is not True:
                quote = dict(state="offline", diagnostic=q.get("failure", "INVALID_RESPONSE"))
            elif str(q.get("login")) != login or q.get("server") != server:
                quote = dict(state="offline", diagnostic="IDENTITY_MISMATCH")
            else:
                balances = {key: float(q[key]) for key in ("balance", "equity")}
                if not q.get("currency") or not all(math.isfinite(x) for x in balances.values()):
                    raise ValueError("Invalid balance")
                quote = dict(state="connected", currency=q["currency"], **balances)
        except Exception as exc:
            quote = dict(state="offline", diagnostic=probe_error(exc))
        quote["checked"] = self.clock()
        with closing(sqlite3.connect(self.path)) as db, db:
            # An in-flight result cannot overwrite a newly registered password.
            db.execute("UPDATE accounts SET quote=? WHERE id=? AND credential=?",
                       (json.dumps(quote, allow_nan=False), account_id, credential))


class SnapshotReader:
    def __init__(self, slots, command):
        self.slots = {}
        used = set()
        for entry in slots:
            terminal = entry["terminal"]
            path = PureWindowsPath(terminal)
            identity = (entry["broker"].casefold(), str(entry["login"]))
            if (not path.is_absolute() or ".." in path.parts or path.name.lower() != "terminal64.exe"
                    or str(path).casefold() in used or identity in self.slots):
                raise ValueError("Each account needs a dedicated terminal")
            self.slots[identity] = terminal
            used.add(str(path).casefold())
        self.command = command
        self.source = Path(__file__).with_name("snapshot.py").read_text(encoding="utf-8")

    def __call__(self, credentials):
        terminal = self.slots.get((credentials["server"].casefold(), credentials["login"]))
        if terminal is None:
            return {"failure": "ACCOUNT_TERMINAL_NOT_CONFIGURED"}
        return run_snapshot(self.command + ["-c", self.source], [terminal, credentials])


def create(accounts, token, origin):
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = 8192
    app.jinja_env.globals["dashboard_version"] = VERSION
    csrf = secrets.token_urlsafe(32)

    @app.before_request
    def guard():
        auth = request.authorization
        if not auth or auth.type != "basic" or auth.username != "operator" or not secrets.compare_digest(
            (auth.password or "").encode(), token.encode()
        ):
            return Response(status=401, headers={"WWW-Authenticate": 'Basic realm="Two Sides Accounts"'})
        if request.method == "POST":
            if request.headers.get("Origin") != origin or request.mimetype != "application/x-www-form-urlencoded":
                abort(403)
            if not secrets.compare_digest(request.form.get("csrf", "").encode(), csrf.encode()):
                abort(403)

    @app.after_request
    def headers(response):
        response.headers.update({
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'none'; script-src 'self'; connect-src 'self'; "
                                       "style-src 'unsafe-inline'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'",
        })
        return response

    @app.route(PREFIX + "/", methods=["GET", "POST"])
    def dashboard():
        if request.method == "POST":
            try:
                accounts.register(request.form["login"], request.form["password"], request.form["broker"])
            except (ValueError, KeyError):
                return render_template("account_dashboard.html", csrf=csrf, invalid=True), 400
            return redirect(url_for("dashboard"), 303)
        return render_template("account_dashboard.html", csrf=csrf)

    @app.get(PREFIX + "/accounts.json")
    def snapshots():
        return jsonify(accounts.public())

    @app.get(PREFIX + "/eligible.json")
    def eligible():
        return jsonify(accounts.public(eligible_only=True))

    @app.get(PREFIX + "/dashboard.js")
    def dashboard_script():
        path = Path(__file__).with_name("templates") / "account_dashboard.js"
        return Response(path.read_text(encoding="utf-8"), mimetype="application/javascript")

    return app


def main():
    os.umask(0o077)
    home = Path.home() / ".local/state/twosides-next"
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (home / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        key = Path(os.environ["ACCOUNT_DASHBOARD_VAULT"]).read_bytes().strip()
        token = Path(os.environ["ACCOUNT_DASHBOARD_OPERATOR"]).read_text().strip()
        if len(token) < 24 or token.encode() == key:
            raise SystemExit("Separate operator secret required")
        command = json.loads(os.environ["ACCOUNT_DASHBOARD_MT5_COMMAND"])
        slots = json.loads(Path(os.environ["ACCOUNT_DASHBOARD_TERMINALS"]).read_text())
        reader = SnapshotReader(slots, command)
        accounts = Accounts(home / "accounts.sqlite", key, reader)
        app = create(accounts, token, os.environ["ACCOUNT_DASHBOARD_ORIGIN"])
        from threading import Thread
        stop = Event()

        def watch():
            while not stop.is_set():
                accounts.poll()
                stop.wait(1)

        server = make_server("127.0.0.1", 8793, app, threaded=True)
        worker = Thread(target=watch, daemon=True)
        worker.start()
        try:
            server.serve_forever()
        finally:
            stop.set()
            server.server_close()


if __name__ == "__main__":
    main()
