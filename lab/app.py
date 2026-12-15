import re
import os
import secrets
import threading
from pathlib import Path
from flask import Flask, render_template, request, abort, redirect, Response, url_for
from .engine import Lab, ROLES

PREFIX = "/trading-2sides-lab"
ORIGIN = "https://" + os.environ.get("LAB_LOGIN_DOMAIN", "x.30na.top")


def read_secret(path, home, name, directory=None):
    p = Path(path).resolve(strict=True)
    if not p.is_file() or home in p.parents:
        raise SystemExit("Invalid credential location")
    # systemd can grant this service read access using an ACL, reflected
    # in the group mode mask. Only allow that for these two managed files.
    managed = (
        directory == "/run/credentials/twosides-lab.service"
        and p == Path(directory) / name
        and name in ("vault", "operator")
    )
    if p.stat().st_mode & (0o037 if managed else 0o077):
        raise SystemExit("Credential permissions are too broad")
    return p.read_bytes().strip()


def create(lab, token, operator=None):
    prefix = PREFIX if operator else ""
    app = Flask(__name__, static_folder=None)
    from datetime import datetime, timezone

    app.jinja_env.filters["utc"] = lambda t: datetime.fromtimestamp(
        t, timezone.utc
    ).strftime("%Y-%m-%d %H:%M:%S UTC")
    app.config["MAX_CONTENT_LENGTH"] = 8192
    direct = getattr(lab, "direct", False) is True
    app.jinja_env.globals["direct"] = direct
    probe = getattr(lab, "probe", False) is True
    app.jinja_env.globals["probe"] = probe
    monitor = probe and getattr(lab, "monitor", False) is True
    app.jinja_env.globals["monitor"] = monitor
    manual = monitor and getattr(lab, "manual", False) is True
    app.jinja_env.globals["manual"] = manual
    app.jinja_env.globals["chain"] = getattr(lab, "chain", False) is True
    from .version import VERSION
    app.jinja_env.globals["lab_version"] = VERSION
    csrf = secrets.token_urlsafe(32)

    @app.before_request
    def guard():
        if request.host != "127.0.0.1:8792" or request.query_string:
            abort(400)
        if operator:
            email = request.headers.get("X-Lab-Email", "").strip().lower()
            subject = request.headers.get("X-Lab-Subject", "").strip()
            # Only an explicitly pinned Keycloak UUID can override the default email.
            uuid = (
                subject
                if re.fullmatch(
                    r"[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}", subject
                )
                else ""
            )
            if operator.startswith("uuid:"):
                allowed = bool(uuid and operator[5:] == uuid.lower())
            else:
                allowed = bool(email and email == operator.lower())
            shared = os.environ.get("LAB_ALL_SSO_DOMAIN", "").lower()
            if shared and re.fullmatch(r"[a-z0-9.-]+", shared):
                allowed = allowed or bool(re.fullmatch(
                    r"[a-z0-9._+%-]+@" + re.escape(shared), email.lower()
                ))
            if not allowed:
                if not email and not subject:
                    reason = "SSO_HEADERS_MISSING"
                elif operator.startswith("uuid:"):
                    reason = "SSO_SUBJECT_MISMATCH"
                elif not email:
                    reason = "SSO_EMAIL_MISSING"
                else:
                    reason = "SSO_EMAIL_MISMATCH"
                # Never echo an address, authorization header, or untrusted HTML.
                return render_template("denied.html", reason=reason, uuid=uuid), 403
        auth = request.authorization
        if not operator and (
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
        if request.method == "POST":
            expected = ORIGIN if operator else "http://127.0.0.1:8792"
            if request.headers.get("Origin") != expected:
                return "FORM_ORIGIN — صفحهٔ فاز را از پنل اصلی دوباره باز کنید.", 403
            if request.mimetype != "application/x-www-form-urlencoded":
                return "FORM_TYPE — نوع درخواست معتبر نیست.", 403
            if request.form.get("csrf") != csrf:
                return "FORM_CSRF — صفحه را تازه‌سازی و فرم را دوباره تکمیل کنید.", 403

    @app.after_request
    def protect(resp):
        resp.headers.update(
            {
                "Cache-Control": "no-store",
                "Referrer-Policy": "same-origin",
                "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'",
            }
        )
        return resp

    @app.get(prefix + "/")
    def overview():
        return render_template(
            "dashboard.html" if getattr(lab, "clean_dashboard", False) is True else "index.html",
            phases={i: lab.public(i) for i in (1, 2, 3)}, csrf=csrf
        )

    @app.get(prefix + "/demo")
    def demo():
        if not manual:
            abort(404)
        return render_template("index.html", phases={1: lab.public(1)}, current=1,
                               csrf=csrf, trial_form=True)

    @app.route(prefix + "/phase/<int:i>", methods=["GET", "POST"])
    def phase(i):
        if i not in (1, 2, 3):
            abort(404)
        if request.method == "POST":
            f = request.form
            try:
                action = f["action"]
                if manual and action in ("demo_open", "demo_close", "demo_inspect", "demo_release"):
                    if i != 1 or f.get("confirm") != "demo":
                        abort(400)
                    if action == "demo_open":
                        lab.submit(f["side"], f["ticket"], float(f["sl"]), float(f["tp"]),
                                   {r: int(f["dev_" + r]) for r in ROLES})
                    elif action in ("demo_inspect", "demo_release"):
                        lab.reconcile(f["id"], release=action == "demo_release")
                    else:
                        lab.close_pair(f["id"])
                    return redirect(request.path, 303)
                if getattr(lab, "chain", False) is True and action in ("chain_start_fresh", "chain_reset"):
                    if f.get("confirm") != "demo":
                        abort(400)
                    if action == "chain_reset":
                        lab.reset_phase(i)
                    else:
                        lab.start_fresh_after_review(i)
                    return redirect(request.path, 303)
                if getattr(lab, "chain", False) is True and action == "chain_resume":
                    if f.get("confirm") != "demo":
                        abort(400)
                    lab.resume_reconciled(i)
                    return redirect(request.path,303)
                if getattr(lab, "chain", False) is True and action == "margin_check":
                    lab.check_margin(i)
                    return redirect(request.path,303)
                if getattr(lab, "chain", False) is True and action in ("chain_inspect","chain_release"):
                    if f.get("confirm") != "demo":
                        abort(400)
                    lab.reconcile(i,release=action=="chain_release")
                    return redirect(request.path,303)
                if monitor and action in ("monitor_on", "monitor_off"):
                    lab.toggle(i, action == "monitor_on", f["ticket"])
                    return redirect(request.path, 303)
                if probe and action not in ("register", "test"):
                    abort(403)
                if action == "chain_select" and getattr(lab, "chain", False):
                    lab.select_account(i, f["role"], f["login"])
                    return redirect(request.path, 303)
                if action == "chain_test_account" and getattr(lab, "chain", False):
                    lab.test_account_connection(i, f["role"])
                    return redirect(url_for("overview"), 303)
                if action == "register":
                    lab.register(i, f["role"], f["login"], f["server"], f["password"])
                    if getattr(lab, "chain", False):
                        return redirect(url_for("overview"), 303)
                elif action == "test":
                    if probe:
                        lab.queue(i, f["role"], f["ticket"], session=f.get("mode") == "session")
                    else:
                        lab.test(i, f["role"])
                elif action == "start":
                    if direct and f.get("execute") != "broker":
                        abort(400)
                    if getattr(lab, "chain", False) is True:
                        lab.start_auto(i)
                        return redirect(request.path, 303)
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
                elif not direct and action == "settle" and f["confirmed"] == "yes":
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
            "dashboard.html" if getattr(lab, "clean_dashboard", False) is True else "index.html",
            phases={i: lab.public(i)}, current=i, csrf=csrf,
            registered_accounts=lab.registered_accounts() if getattr(lab, "chain", False) is True else ()
        )

    return app


def run(lab, token, operator=None):
    from werkzeug.serving import WSGIRequestHandler, make_server

    class Quiet(WSGIRequestHandler):
        def log(self, *args, **kwargs):
            pass

    server = make_server(
        "127.0.0.1", 8792, create(lab, token), threaded=True, request_handler=Quiet
    )

    if operator:
        path = "/run/twosides-lab/gateway.sock"
        gateway = make_server(
            "unix://" + path,
            0,
            create(lab, token, operator),
            threaded=True,
            request_handler=Quiet,
        )
        os.chmod(path, 0o660)
        threading.Thread(target=gateway.serve_forever, daemon=True).start()

    def watch(i):
        while True:
            lab.step(i)
            threading.Event().wait(1 if getattr(lab, "direct", False) else 5)

    for i in (1, 2, 3):
        threading.Thread(target=watch, args=(i,), daemon=True).start()
    server.serve_forever()


def main(runtime=Lab, filename="state.sqlite"):
    import fcntl

    os.umask(0o077)
    home = Path.home() / ".local/state/twosides-lab"
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = (home / "lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)

    directory = os.getenv("CREDENTIALS_DIRECTORY")
    token = read_secret(
        os.environ["LAB_OPERATOR_FILE"], home, "operator", directory
    ).decode("ascii")
    key = read_secret(os.environ["LAB_KEY_FILE"], home, "vault", directory)
    if len(token) < 24 or token.encode() == key:
        raise SystemExit("Separate operator secret required")
    operator = None
    if os.getenv("LAB_SHARED_LOGIN") == "1":
        operator = (Path(directory) / "sso-email").read_text().strip()
        if not operator or ("@" not in operator and not operator.startswith("uuid:")):
            raise SystemExit("Missing SSO operator")
    run(runtime(home / filename, key), token, operator)


if __name__ == "__main__":
    main()
