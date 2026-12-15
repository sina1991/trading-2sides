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
    def __init__(self, path, key, read_snapshot, clock=time.time, terminals=None):
        self.path = path
        self.vault = Fernet(key)
        self.read_snapshot = read_snapshot
        self.clock = clock
        self.terminals = terminals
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

        with closing(sqlite3.connect(path)) as db, db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS terminal_assignments (
                    account_id INTEGER PRIMARY KEY,
                    terminal TEXT NOT NULL COLLATE NOCASE UNIQUE
                )
            """)

            db.execute("CREATE TABLE IF NOT EXISTS released_terminals (terminal TEXT PRIMARY KEY COLLATE NOCASE)")

    def remove(self, account_id, login, server):
        with closing(sqlite3.connect(self.path)) as db, db:
            deleted = db.execute(
                "DELETE FROM accounts WHERE id=? AND login=? AND server=?",
                (account_id, login, server),
            ).rowcount
            if deleted:
                assignment = db.execute(
                    "SELECT terminal FROM terminal_assignments WHERE account_id=?", (account_id,),
                ).fetchone()
                path = assignment[0] if assignment else None
                if path is None and self.terminals is not None:
                    path = self.terminals.slots.get((server.casefold(), login))
                if path is not None:
                    db.execute("INSERT OR IGNORE INTO released_terminals VALUES (?)",
                               (str(PureWindowsPath(path)),))
                db.execute("DELETE FROM terminal_assignments WHERE account_id=?", (account_id,))
            return bool(deleted)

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
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute("SELECT id, login, server, credential, quote FROM accounts ORDER BY id").fetchall()
            assignments = self.terminals.assign(db, rows) if self.terminals else {}
            quotes = dict(db.execute("SELECT id, quote FROM accounts"))
        due = []
        for row in rows:
            raw = quotes[row[0]]
            quote = json.loads(raw) if raw else {}
            if not 0 <= self.clock() - quote.get("checked", -POLL_SECONDS) < POLL_SECONDS:
                due.append((*row, assignments.get(row[0])))
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(self._poll_one, due))

    def _poll_one(self, row):
        account_id, login, server, credential, _, terminal = row
        with closing(sqlite3.connect(self.path)) as db:
            if db.execute("SELECT 1 FROM accounts WHERE id=? AND credential=?",
                          (account_id, credential)).fetchone() is None:
                return
        try:
            credentials = dict(login=login, server=server,
                               password=self.vault.decrypt(credential).decode())
            if self.terminals is not None:
                credentials["terminal"] = terminal
            q = self.read_snapshot(credentials)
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
        self.paths = {str(PureWindowsPath(path)).casefold(): path for path in self.slots.values()}
        self.command = command
        self.source = Path(__file__).with_name("snapshot.py").read_text(encoding="utf-8")

    def assign(self, db, rows):
        assignments = {}
        free = self.paths.copy()
        for account_id, path in db.execute("SELECT account_id, terminal FROM terminal_assignments").fetchall():
            key = path.casefold()
            if key in free:
                assignments[account_id] = free.pop(key)
            else:
                db.execute("DELETE FROM terminal_assignments WHERE account_id=?", (account_id,))
                db.execute("UPDATE accounts SET quote=NULL WHERE id=?", (account_id,))
        waiting = []
        for account_id, login, server, *_ in rows:
            if account_id in assignments:
                continue
            preferred = self.slots.get((server.casefold(), login))
            key = str(PureWindowsPath(preferred)).casefold() if preferred else None
            if key in free:
                assignments[account_id] = free.pop(key)
            else:
                waiting.append(account_id)
        released = {path.casefold() for (path,) in db.execute("SELECT terminal FROM released_terminals")}
        for account_id, path in zip(waiting, (path for key, path in free.items() if key in released)):
            assignments[account_id] = path
        for account_id, path in assignments.items():
            inserted = db.execute(
                "INSERT OR IGNORE INTO terminal_assignments(account_id, terminal) VALUES (?, ?)",
                (account_id, str(PureWindowsPath(path))),
            ).rowcount
            if inserted:
                db.execute("UPDATE accounts SET quote=NULL WHERE id=?", (account_id,))
        return assignments

    def __call__(self, credentials):
        identity = (credentials["server"].casefold(), credentials["login"])
        terminal = credentials.get("terminal", self.slots.get(identity))
        if terminal is None:
            return {"failure": "ACCOUNT_TERMINAL_NOT_CONFIGURED"}
        return run_snapshot(self.command + ["-c", self.source], [terminal, {key: credentials[key] for key in ("login", "server", "password")}])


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
            "Referrer-Policy": "same-origin",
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

    @app.post(PREFIX + "/accounts/<int:account_id>/remove")
    def remove_account(account_id):
        if not accounts.remove(account_id, request.form["login"], request.form["broker"]):
            abort(404)
        return redirect(url_for("dashboard"), 303)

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
        accounts = Accounts(home / "accounts.sqlite", key, reader, terminals=reader)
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
