import os
import secrets
import threading
from pathlib import Path
from flask import Flask, render_template, request, abort, redirect, Response
from .engine import Lab, ROLES


def create(lab, token):
    app = Flask(__name__, static_folder=None)
    from datetime import datetime, timezone

    app.jinja_env.filters["utc"] = lambda t: datetime.fromtimestamp(
        t, timezone.utc
    ).strftime("%Y-%m-%d %H:%M:%S UTC")
    app.config["MAX_CONTENT_LENGTH"] = 8192
    csrf = secrets.token_urlsafe(32)

    @app.before_request
    def guard():
        if request.host != "127.0.0.1:8792" or request.query_string:
            abort(400)
        auth = request.authorization
        if (
            not auth
            or auth.type != "basic"
            or auth.username != "operator"
            or not secrets.compare_digest(
                (auth.password or "").encode(), token.encode()
            )
        ):
            return Response(
                status=401, headers={"WWW-Authenticate": 'Basic realm="Paper lab"'}
            )
        if request.method == "POST" and (
            request.headers.get("Origin") != "http://127.0.0.1:8792"
            or request.mimetype != "application/x-www-form-urlencoded"
            or request.form.get("csrf") != csrf
        ):
            abort(403)

    @app.after_request
    def protect(resp):
        resp.headers.update(
            {
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'",
            }
        )
        return resp

    @app.get("/")
    def overview():
        return render_template(
            "index.html", phases={i: lab.public(i) for i in (1, 2, 3)}
        )

    @app.route("/phase/<int:i>", methods=["GET", "POST"])
    def phase(i):
        if i not in (1, 2, 3):
            abort(404)
        if request.method == "POST":
            f = request.form
            try:
                action = f["action"]
                if action == "register":
                    lab.register(i, f["role"], f["login"], f["server"], f["password"])
                elif action == "test":
                    lab.test(i, f["role"])
                elif action == "start":
                    settings = {
                        r: {
                            k[len(r) + 1 :]: v
                            for k, v in f.items()
                            if k.startswith(r + "_")
                        }
                        for r in ROLES
                    }
                    lab.start(i, settings, f["day"])
                elif action == "stop":
                    lab.stop(i)
                elif action == "next":
                    lab.next_day(i, f["day"])
                elif action == "settle" and f["confirmed"] == "yes":
                    lab.settle(i, f["outcome"], float(f["net"]), f["id"])
                else:
                    abort(400)
            except (ValueError, KeyError, OverflowError):
                return (
                    "ورودی یا وضعیت اتصال معتبر نیست. به صفحه فاز برگردید و دوباره بررسی کنید.",
                    400,
                )
            return redirect(request.path, 303)
        return render_template(
            "index.html", phases={i: lab.public(i)}, current=i, csrf=csrf
        )

    return app


def run(lab, token):
    from werkzeug.serving import WSGIRequestHandler, make_server

    class Quiet(WSGIRequestHandler):
        def log(self, *args, **kwargs):
            pass

    server = make_server(
        "127.0.0.1", 8792, create(lab, token), threaded=True, request_handler=Quiet
    )

    def watch(i):
        while True:
            lab.step(i)
            threading.Event().wait(5)

    for i in (1, 2, 3):
        threading.Thread(target=watch, args=(i,), daemon=True).start()
    server.serve_forever()


if __name__ == "__main__":
    import fcntl

    os.umask(0o077)
    home = Path.home() / ".local/state/twosides-lab"
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = (home / "lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def secret(name):
        p = Path(os.environ[name]).resolve()
        if not p.is_file() or p.stat().st_mode & 0o077 or home in p.parents:
            raise SystemExit("Private key file required outside state directory")
        return p.read_bytes().strip()

    token = secret("LAB_OPERATOR_FILE").decode("ascii")
    key = secret("LAB_KEY_FILE")
    if len(token) < 24 or token.encode() == key:
        raise SystemExit("Separate operator secret required")
    run(Lab(home / "state.sqlite", key), token)
