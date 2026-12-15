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
from subprocess import TimeoutExpired
import time
from threading import Event, Lock

from cryptography.fernet import Fernet
from flask import Flask, abort, g, jsonify, redirect, render_template, request, Response, url_for
from werkzeug.serving import make_server

from .account_permissions import enable_demo
from .account_phase import AccountPhase, ENTRY_STRATEGIES, PHASES
from .persistent_mt5 import TerminalWorker
from .phase_policy import form_defaults, trading_session
from .broker import ProbeFailure, probe_error

PREFIX = "/trading-2sides-v040"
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

            if "assignment_version" not in {row[1] for row in db.execute("PRAGMA table_info(accounts)")}:
                db.execute("ALTER TABLE accounts ADD COLUMN assignment_version INTEGER NOT NULL DEFAULT 0")
            db.execute("""
                CREATE TABLE IF NOT EXISTS terminal_assignments (
                    account_id INTEGER PRIMARY KEY,
                    terminal TEXT NOT NULL COLLATE NOCASE UNIQUE
                )
            """)
            if self.terminals is not None:
                for account_id, terminal in db.execute("SELECT account_id, terminal FROM terminal_assignments").fetchall():
                    if terminal.casefold() not in self.terminals.paths:
                        db.execute("DELETE FROM terminal_assignments WHERE account_id=?", (account_id,))
                db.execute("""
                    UPDATE accounts SET quote=NULL WHERE id NOT IN
                    (SELECT account_id FROM terminal_assignments)
                """)

    def remove(self, account_id, login, server):
        with closing(sqlite3.connect(self.path)) as db, db:
            deleted = db.execute(
                "DELETE FROM accounts WHERE id=? AND login=? AND server=?",
                (account_id, login, server),
            ).rowcount
            if deleted:
                db.execute("DELETE FROM terminal_assignments WHERE account_id=?", (account_id,))
            return bool(deleted)

    def terminal_options(self):
        with closing(sqlite3.connect(self.path)) as db:
            owners = {terminal.casefold(): account_id for account_id, terminal in
                      db.execute("SELECT account_id, terminal FROM terminal_assignments")}
        return [dict(path=path, owner_id=owners.get(key)) for key, path in
                (self.terminals.paths.items() if self.terminals is not None else ())]

    def set_terminal(self, account_id, login, server, terminal):
        path = self.terminals.paths.get(terminal.casefold()) if terminal and self.terminals else None
        if terminal and path is None:
            raise ValueError("Unknown terminal")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM accounts WHERE id=? AND login=? AND server=?",
                          (account_id, login, server)).fetchone() is None:
                return False
            if path and db.execute(
                "SELECT 1 FROM terminal_assignments WHERE terminal=? AND account_id<>?", (path, account_id),
            ).fetchone():
                raise ValueError("Terminal already assigned")
            if path:
                db.execute("""
                    INSERT INTO terminal_assignments VALUES (?, ?)
                    ON CONFLICT(account_id) DO UPDATE SET terminal=excluded.terminal
                """, (account_id, path))
            else:
                db.execute("DELETE FROM terminal_assignments WHERE account_id=?", (account_id,))
            db.execute("UPDATE accounts SET quote=NULL, assignment_version=assignment_version+1 WHERE id=?",
                       (account_id,))
            return True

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

    def enable_demo_trading(self, account_id):
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("""
                SELECT a.login, a.server, a.credential, t.terminal
                FROM accounts AS a JOIN terminal_assignments AS t ON a.id=t.account_id
                WHERE a.id=?
            """, (account_id,)).fetchone()
        if row is None:
            raise RuntimeError("ACCOUNT_TERMINAL_NOT_CONFIGURED")
        login, server, credential, terminal = row
        with self.terminals.locks[terminal.casefold()]:
            self.terminals.workers[terminal.casefold()].close()
            enable_demo(self.terminals.command, dict(
                login=login, server=server, terminal=terminal,
                password=self.vault.decrypt(credential).decode(),
            ))

    def phase_accounts(self, ids):
        eligible = {entry["id"] for entry in self.public(eligible_only=True)}
        if not set(ids) <= eligible:
            raise ValueError("Selected accounts must have recent verified balances")
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("""
                SELECT a.id, a.login, a.server, a.credential, t.terminal
                FROM accounts AS a JOIN terminal_assignments AS t ON a.id=t.account_id
                WHERE a.id IN (?, ?)
            """, ids).fetchall()
        choices = {i: dict(id=i, login=login, server=server, terminal=terminal,
                           password=self.vault.decrypt(credential).decode())
                   for i, login, server, credential, terminal in rows}
        if len(choices) != 2:
            raise ValueError("Two assigned terminals are required")
        return {"prop": choices[ids[0]], "personal": choices[ids[1]]}

    def account_id(self, login, server):
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT id FROM accounts WHERE login=? AND server=?",
                             (login.strip(), server.strip())).fetchone()
        return row[0] if row else None

    def poll(self, excluded=()):
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("""
                SELECT a.id, a.login, a.server, a.credential, a.quote, t.terminal, a.assignment_version
                FROM accounts AS a LEFT JOIN terminal_assignments AS t ON a.id=t.account_id
                ORDER BY a.id
            """).fetchall()
        due = []
        for row in rows:
            quote = json.loads(row[4]) if row[4] else {}
            if row[0] not in excluded and not 0 <= self.clock() - quote.get("checked", -POLL_SECONDS) < POLL_SECONDS:
                due.append(row)
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(self._poll_one, due))

    def _poll_one(self, row):
        account_id, login, server, credential, _, terminal, assignment_version = row
        with closing(sqlite3.connect(self.path)) as db:
            if db.execute("SELECT 1 FROM accounts WHERE id=? AND credential=? AND assignment_version=?",
                          (account_id, credential, assignment_version)).fetchone() is None:
                return
        try:
            credentials = dict(login=login, server=server,
                               password=self.vault.decrypt(credential).decode())
            if self.terminals is not None:
                credentials["terminal"] = terminal
            q = self.read_snapshot(credentials)
            if q.get("connected") is not True:
                diagnostic = q.get("failure", "INVALID_RESPONSE")
                if diagnostic == "INIT" and type(q.get("code")) is int:
                    diagnostic = f"INIT ({q['code']})"
                quote = dict(state="offline", diagnostic=diagnostic)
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
            # Discard a result if credentials or the terminal changed during the probe.
            db.execute("UPDATE accounts SET quote=? WHERE id=? AND credential=? AND assignment_version=?",
                       (json.dumps(quote, allow_nan=False), account_id, credential, assignment_version))


class SnapshotReader:
    def __init__(self, slots, command, prefix=None):
        self.paths = {}
        for entry in slots:
            path = PureWindowsPath(entry["terminal"])
            key = str(path).casefold()
            if (not path.is_absolute() or ".." in path.parts or path.name.lower() != "terminal64.exe"
                    or key in self.paths):
                raise ValueError("Invalid or duplicate terminal")
            self.paths[key] = str(path)
        if prefix:
            root = Path(prefix).resolve() / "drive_c"
            for exe in sorted(root.glob("Accounts/*/terminal64.exe")):
                if exe.is_file() and exe.resolve().is_relative_to(root / "Accounts") and exe.resolve() == exe:
                    path = str(PureWindowsPath("C:/", *exe.relative_to(root).parts))
                    self.paths.setdefault(path.casefold(), path)
        self.command = command
        self.locks = {key: Lock() for key in self.paths}
        self.workers = {key: TerminalWorker(command) for key in self.paths}

    def __call__(self, credentials):
        terminal = credentials.get("terminal")
        if terminal is None:
            return {"failure": "ACCOUNT_TERMINAL_NOT_CONFIGURED"}
        return self._call(credentials, "probe", {})

    def close(self):
        for key, worker in self.workers.items():
            with self.locks[key]:
                worker.close()

    def _call(self, credentials, operation, payload):
        key = credentials["terminal"].casefold()
        identity = {field: credentials[field] for field in ("login", "server", "password")}
        identity["diagnostics"] = True
        started = time.monotonic_ns()
        with self.locks[key]:
            dispatched = time.monotonic_ns()
            result = self.workers[key].call([credentials["terminal"], identity, operation, payload])
        result["transport_ms"] = round((time.monotonic_ns() - dispatched) / 1e6, 3)
        result["queue_ms"] = round((dispatched - started) / 1e6, 3)
        return result

    def trade(self, phase, role, credentials, operation, payload):
        result = self._call(credentials, operation, payload)
        if "failure" in result:
            failure = result["failure"]
            if failure == "INIT" and type(result.get("code")) is int:
                failure = f"INIT ({result['code']})"
            raise ProbeFailure(f"{role}: {failure}")
        return result


def create(accounts, token, origin, phase=None):
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = 8192
    app.jinja_env.globals["dashboard_version"] = VERSION
    csrf = secrets.token_urlsafe(32)
    mutations = Lock()
    app.jinja_env.globals["phase_available"] = phase is not None

    @app.before_request
    def guard():
        auth = request.authorization
        if not auth or auth.type != "basic" or auth.username != "operator" or not secrets.compare_digest(
            (auth.password or "").encode(), token.encode()
        ):
            return Response(status=401, headers={"WWW-Authenticate": 'Basic realm="Two Sides Trades 0.4.0"'})
        if request.method == "POST":
            if request.headers.get("Origin") != origin or request.mimetype != "application/x-www-form-urlencoded":
                abort(403)
            if not secrets.compare_digest(request.form.get("csrf", "").encode(), csrf.encode()):
                abort(403)

            mutations.acquire()
            g.mutations_locked = True

    @app.teardown_request
    def unlock(_error):
        if g.pop("mutations_locked", False):
            mutations.release()

    def verify_unreserved(account_id):
        if phase is not None and account_id in phase.reserved():
            abort(409, "Account reserved by an active phase")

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
                login, server = request.form["login"], request.form["broker"]
                verify_unreserved(accounts.account_id(login, server))
                accounts.register(login, request.form["password"], server)
            except (ValueError, KeyError):
                return render_template("account_dashboard.html", csrf=csrf, invalid=True), 400
            return redirect(url_for("dashboard"), 303)
        return render_template("account_dashboard.html", csrf=csrf)

    @app.post(PREFIX + "/accounts/<int:account_id>/remove")
    def remove_account(account_id):
        verify_unreserved(account_id)
        if not accounts.remove(account_id, request.form["login"], request.form["broker"]):
            abort(404)
        return redirect(url_for("dashboard"), 303)

    @app.get(PREFIX + "/accounts.json")
    def snapshots():
        return jsonify(accounts.public())

    @app.get(PREFIX + "/terminals.json")
    def terminals():
        return jsonify(accounts.terminal_options())

    @app.post(PREFIX + "/accounts/<int:account_id>/terminal")
    def set_terminal(account_id):
        verify_unreserved(account_id)
        try:
            changed = accounts.set_terminal(
                account_id, request.form["login"], request.form["broker"], request.form["terminal"],
            )
        except ValueError:
            return render_template("account_dashboard.html", csrf=csrf, terminal_conflict=True), 409
        if not changed:
            abort(404)
        return redirect(url_for("dashboard"), 303)

    @app.post(PREFIX + "/accounts/<int:account_id>/enable-demo")
    def enable_demo_account(account_id):
        if phase is None:
            abort(404)
        if phase.phase_in_progress() is not None:
            return jsonify(error="PHASE_SETUP_REQUIRED"), 409
        try:
            accounts.enable_demo_trading(account_id)
        except RuntimeError as exc:
            return jsonify(error=str(exc)), 409
        except (ProbeFailure, OSError, TimeoutExpired):
            return jsonify(error="TERMINAL_PERMISSION_CHECK_FAILED"), 503
        return jsonify(enabled=True)

    @app.get(PREFIX + "/eligible.json")
    def eligible():
        return jsonify(accounts.public(eligible_only=True))

    @app.route(PREFIX + "/phase/<int:i>", methods=["GET", "POST"])
    def phase_page(i):
        if phase is None or i not in PHASES:
            abort(404)
        defaults = form_defaults(i)
        values = request.form if request.method == "POST" else {}
        def page(error=None, quotes=None):
            return render_template("account_phase.html", csrf=csrf, state=phase.public(i), phase_number=i,
                                   active_phase=phase.phase_in_progress(),
                                   choices=accounts.public(eligible_only=True), reports=phase.reports(i), error=error,
                                   defaults=defaults, values=values, quotes=quotes or {}, strategies=ENTRY_STRATEGIES,
                                   session=trading_session(phase.clock()))
        if request.method == "POST":
            try:
                action = request.form["action"]
                if action in ("preview", "start", "direct"):
                    if action in ("start", "direct") and request.form.get("confirm") != "yes":
                        abort(400)
                    settings = {role: {key: request.form[f"{role}_{key}"]
                                       for key in ("symbol", "volume", "deviation")}
                                for role in ("prop", "personal")}
                    for role in settings:
                        settings[role]["tick_offset_minutes"] = request.form.get(
                            f"{role}_tick_offset_minutes", defaults["tick_offset_minutes"],
                        )
                    ids = tuple(int(request.form[f"{role}_account"]) for role in ("prop", "personal"))
                    manual = None
                    if action == "direct" or (action == "preview" and all(
                        request.form.get(key) for key in ("direct_side", "direct_tp", "direct_sl")
                    )):
                        if not all(request.form.get(key) for key in ("direct_side", "direct_tp", "direct_sl")):
                            raise ValueError("جهت، TP و SL ورود مستقیم را وارد کنید")
                        manual = dict(side=request.form["direct_side"], stop=float(request.form["direct_sl"]),
                                      take=float(request.form["direct_tp"]), unit=request.form.get("direct_unit", "price"))
                    if manual is not None and manual["unit"] not in ("cash", "price"):
                        abort(400)
                    if action == "preview":
                        return page(quotes=phase.preview(ids, settings, request.form["stop_distance"], manual, i=i))
                    phase.start_selected(ids, settings, request.form["stop_distance"], request.form["target_percent"],
                                         manual=manual, strategy=request.form.get("entry_strategy", "immediate"), i=i)
                elif action == "stop":
                    phase.stop(i)
                elif action == "inspect":
                    phase.inspect(i)
                elif action == "inspect_preflight":
                    offsets = phase.tick_offsets({
                        role: {"tick_offset_minutes": request.form.get(f"{role}_tick_offset_minutes", "0")}
                        for role in ("prop", "personal")
                    })
                    phase.inspect_preflight(offsets, i=i)
                elif action == "archive" and request.form.get("acknowledge") == "yes":
                    phase.archive(i)
                else:
                    abort(400)
            except ValueError as exc:
                message = str(exc)
                return page(message if message and any("\u0600" <= char <= "\u06ff" for char in message)
                            else probe_error(exc)), 409
            except KeyError:
                return page("ورودی‌های فرم کامل نیست."), 400
            except Exception as exc:
                return page(probe_error(exc)), 503
            return redirect(url_for("phase_page", i=i), 303)
        return page()

    @app.get(PREFIX + "/phase/<int:i>/reports/<int:run_id>")
    def phase_report(i, run_id):
        if phase is None or i not in PHASES:
            abort(404)
        report = phase.report(run_id, i=i)
        if report is None:
            abort(404)
        return jsonify(report)

    @app.get(PREFIX + "/dashboard.js")
    def dashboard_script():
        path = Path(__file__).with_name("templates") / "account_dashboard.js"
        return Response(path.read_text(encoding="utf-8"), mimetype="application/javascript")

    return app


def main():
    os.umask(0o077)
    home = Path.home() / ".local/state/twosides-v040"
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (home / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        key = Path(os.environ["ACCOUNT_DASHBOARD_VAULT"]).read_bytes().strip()
        token = Path(os.environ["ACCOUNT_DASHBOARD_OPERATOR"]).read_text().strip()
        if len(token) < 24 or token.encode() == key:
            raise SystemExit("Separate operator secret required")
        command = json.loads(os.environ["ACCOUNT_DASHBOARD_MT5_COMMAND"])
        slots = json.loads(Path(os.environ["ACCOUNT_DASHBOARD_TERMINALS"]).read_text())
        reader = SnapshotReader(slots, command, os.environ.get("WINEPREFIX"))
        accounts = Accounts(home / "accounts.sqlite", key, reader, terminals=reader)
        phase = AccountPhase(home / "phase-one.sqlite", key, accounts)
        app = create(accounts, token, os.environ["ACCOUNT_DASHBOARD_ORIGIN"], phase)
        from threading import Thread
        stop = Event()

        def watch():
            while not stop.is_set():
                active = phase.phase_in_progress()
                accounts.poll(phase.reserved() if active and phase.load(active)["status"] == "paired" else ())
                stop.wait(1)

        def execute_phase():
            while not stop.is_set():
                for i in PHASES:
                    phase.step(i)
                stop.wait(0.1 if any(phase.load(i)["status"] == "paired" for i in PHASES) else 0.5)

        server = make_server("127.0.0.1", 8794, app, threaded=True)
        worker = Thread(target=watch, daemon=True)
        worker.start()
        execution = Thread(target=execute_phase, daemon=True)
        execution.start()
        try:
            server.serve_forever()
        finally:
            stop.set()
            server.server_close()
            execution.join()
            worker.join()
            reader.close()


if __name__ == "__main__":
    main()
