"""Inspect MT5 permissions. Only --enable-demo-algo may change the terminal setting."""
import json
import os
from pathlib import Path
import pwd
import subprocess
import sys

# Use the same guarded preparation worker as the chain runtime.
if "WORKER" not in globals():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from lab.demo_permissions import WORKER, xfocus



POSITIONS = r"""
def positions(mt, path, pin, timeout=8000):
    import time
    try:
        if not mt.initialize(path, portable=True, timeout=timeout):
            return {"error":"INIT", "code":int(mt.last_error()[0])}
        flags = permissions(mt,path,pin)
        if "error" in flags:
            return flags
        live, pending = mt.positions_get(), mt.orders_get()
        if live is None or pending is None:
            return {"error":"TRADE_STATE_UNKNOWN"}
        result = dict(open_count=len(live), pending_count=len(pending),
                      positions=[dict(symbol=p.symbol, side="BUY" if p.type==0 else "SELL",
                                      volume=p.volume, price=p.price_open, sl=p.sl, tp=p.tp,
                                      pnl=p.profit, ours=p.magic==20301991) for p in live])
        try:
            now = int(time.time())
            deals = mt.history_deals_get(now-86400, now+14400)
            if deals is None:
                raise ValueError()
            ids = {d.position_id for d in deals if d.magic==20301991 and d.symbol=="XAUUSD"}
            result["recent_deals"] = [dict(entry=d.entry, side=d.type, volume=d.volume,
                price=d.price, profit=d.profit, reason=d.reason, time_msc=d.time_msc)
                for d in deals if d.position_id in ids and d.position_id][-8:]
        except Exception:
            result["history"] = "UNKNOWN"
        if "error" in permissions(mt,path,pin):
            return {"error":"SESSION_CHANGED"}
        return result
    finally:
        mt.shutdown()

if __name__ == "__main__":
    print(json.dumps(positions(mt,*json.loads(sys.stdin.buffer.readline(2048)))),flush=True)
"""


def positions_source():
    return (WORKER.split("def inspect(")[0]
            + WORKER[WORKER.index("def permissions("):WORKER.index("def focus(")]
            + POSITIONS)


DRY = r"""
def dry(mt, path, pin, role):
    report = {"stage": "INIT"}
    try:
        if not mt.initialize(path, portable=True, timeout=8000):
            report["last_error"] = int(mt.last_error()[0])
            return report
        flags = permissions(mt, path, pin)
        if "error" in flags:
            return flags
        if not (flags["terminal_trade_allowed"] and not flags["python_api_disabled"]
                and flags["account_trade_allowed"] and flags["account_expert_allowed"]):
            return dict(flags, stage="PERMISSIONS")
        p = dict(symbol="XAUUSD", volume=.01, role=role, deviation=30,
                 side="BUY" if role=="prop" else "SELL", id="0000000000000000-"+role)
        if role=="prop":
            p.update(sl=3.0, tp=7.0)
        prepare(mt,p,report=report,demo=True)
    except Exception as exc:
        report["exception"] = type(exc).__name__
        try:
            report["last_error"] = int(mt.last_error()[0])
        except Exception:
            pass
    finally:
        mt.shutdown()
    return report

if __name__ == "__main__":
    print(json.dumps(dry(mt,*json.loads(sys.stdin.buffer.readline(2048)))),flush=True)
"""


def dry_source(worker):
    # Reuse the exact request checks, excluding all execution and UI functions.
    source = (WORKER.split("def inspect(")[0] + WORKER[WORKER.index("def permissions("):WORKER.index("def focus(")]
              + worker[:worker.index("def position(")] + DRY)
    if "order_send" in source or "keybd_event" in source:
        raise ValueError("Unexpected action in diagnostic")
    return source




def require_review():
    import base64
    import http.client
    import re
    key = Path("/etc/twosides-lab/operator").read_bytes().strip()
    auth = "Basic " + base64.b64encode(b"operator:" + key).decode("ascii")
    conn = http.client.HTTPConnection("127.0.0.1", 8792, timeout=5)
    try:
        conn.request("GET", "/demo", headers={"Authorization": auth})
        response = conn.getresponse()
        page = response.read(262144).decode("utf-8")
        if response.status != 200 or not re.search(r"<bdi>[^<]+ · (BUY|SELL) · review · ", page):
            raise SystemExit("Review not verified. No terminal launch. Inspect /demo.")
    finally:
        conn.close()


def terminal_guard(count, mode):
    if count == 1 or (count == 0 and mode == "recover"):
        return None
    return dict(error="DUPLICATE_TERMINAL" if count > 1 else "TERMINAL_MISSING",
                terminal_count=count)


def recover_session(role, inspect, count, defer, sleep):
    # Bridge for the pre-upgrade Manual service, which cannot poll in review.
    # Only the existing Monitor helper may dismiss a verified LiveUpdate prompt.
    result = inspect()
    timeout = result.get("error") == "TimeoutExpired" or (
        result.get("error") == "INIT" and result.get("code") == -10005)
    if timeout and count(role) == 1:
        print(role, "initial timeout", result, flush=True)
        try:
            deferred = defer(role.lower())
        except Exception:
            deferred = False
        print(role, "LiveUpdate Later posted", deferred, flush=True)
        sleep(3)
        if count(role) == 1:
            return inspect()
    return result


def recover_roles(roles, count, call):
    counts = {role: count(role) for role in roles}
    print("Matching terminals:", counts, flush=True)
    if any(n > 1 for n in counts.values()):
        raise SystemExit("Duplicate terminal. No launch.")
    ok = True
    for role in roles:
        result = call(role, "recover")
        n = count(role)
        print(role, "terminal_count", n, result, flush=True)
        if n != 1 or result.get("open_count") != 0 or result.get("pending_count") != 0:
            ok = False
    if not ok:
        raise SystemExit("Both sessions not verified empty. Do not update.")
    print("Both demo sessions verified empty. Review remains locked.")


def check(enable):
    sys.path.insert(0, "/opt/twosides-lab")
    from lab.broker import run_snapshot
    from lab.probe import terminal_count
    if os.getuid() != pwd.getpwnam("twosides-demo").pw_uid:
        raise SystemExit("Unexpected service user")
    def call(role, mode):
        try:
            return query(role, mode)
        except Exception as exc:
            return {"error":type(exc).__name__}

    def query(role, mode):
        blocked = terminal_guard(terminal_count(1, role.lower()), mode)
        if blocked:
            return blocked
        path = os.environ["MT5_1_" + role]
        pin = os.environ["DEMO_" + role + "_SHA"]
        cmd = ["/opt/wine-devel/bin/wine", r"C:\Python311\python.exe", "-c", WORKER]
        if path != "C:\\" + role.capitalize() + "\\terminal64.exe":
            return {"error":"WRONG_PATH"}
        if mode in ("positions", "recover"):
            cmd[-1] = positions_source()
            recovering = mode == "recover"
            return run_snapshot(cmd, [path, pin, 40000 if recovering else 8000],
                                timeout=55 if recovering else 25)
        if mode == "dry":
            cmd[-1] = DRY_SOURCE
            return run_snapshot(cmd, [path, pin, role.lower()], timeout=26)
        if mode == "enable":
            now = run_snapshot(cmd, [path, pin, "preflight"], timeout=22)
            if "error" in now or now["terminal_trade_allowed"]:
                return now
            if not Path("/usr/bin/xdotool").is_file():
                return {"error":"INSTALL_XDOTOOL"}
            error = xfocus(pin)
            if error:
                return {"error":error}
        return run_snapshot(cmd, [path, pin, mode], timeout=26)

    roles = ("PROP", "PERSONAL")
    if sys.argv[2:] == ["--recover-review"]:
        import time
        from lab.monitor import later
        os.environ["MT5_READER_CMD"] = json.dumps(
            ["/opt/wine-devel/bin/wine", r"C:\Python311\python.exe", "reader.py"])
        def count(role):
            return terminal_count(1, role.lower())
        def recover(role, mode):
            return recover_session(role, lambda: call(role, mode), count, later, time.sleep)
        return recover_roles(roles, count, recover)
    if sys.argv[2:] == ["--positions"]:
        for role in roles:
            print(role, call(role, "positions"), flush=True)
        return
    if sys.argv[2:] == ["--check-buy"]:
        ready = True
        for role in roles:
            result = call(role, "dry")
            print(role, result, flush=True)
            ready &= result.get("stage") == "READY" and result.get("retcode") == 0
        if not ready:
            raise SystemExit("Preflight blocked. No orders sent.")
        print("PASS: both order checks ready. No orders sent.")
        return
    if enable:
        for mode in ("preflight", "enable"):
            for role in roles:
                result = call(role, mode)
                print(role, mode, result, flush=True)
                if "error" in result or (mode == "enable" and not result.get("terminal_trade_allowed")):
                    raise SystemExit("Stopped. Inspect both sessions with the read-only command.")
    ok = True
    for role in roles:
        print("===", role, "===", flush=True)
        result = call(role, "read")
        for key, value in result.items():
            print(key, value)
        ok &= result == dict(terminal_trade_allowed=True, python_api_disabled=False,
                            account_trade_allowed=True, account_expert_allowed=True)
    if enable and not ok:
        raise SystemExit("Final verification failed")
    if ok:
        print("PASS: both demo terminal permissions verified")


def main():
    if sys.argv[1:] not in ([], ["--enable-demo-algo"], ["--check-buy"], ["--positions"], ["--recover-review"]):
        raise SystemExit("Use no arguments or --enable-demo-algo")
    import fcntl
    lock = open("/run/lock/twosides-permissions.lock", "a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    os.set_inheritable(lock.fileno(), True)
    if os.geteuid() != 0:
        raise SystemExit("Run as root on the VPS")
    pid = subprocess.check_output(["systemctl", "show", "-p", "MainPID", "--value",
                                   "twosides-lab"], text=True).strip()
    proc = Path("/proc") / pid
    if not pid.isdecimal() or pid == "0" or not {b"lab.probe", b"lab.chain"}.intersection((proc/"cmdline").read_bytes().split(b"\0")):
        raise SystemExit("Expected running lab.probe or lab.chain")
    if sys.argv[1:] == ["--recover-review"]:
        require_review()
    names = {"DISPLAY", "XAUTHORITY", "WINEPREFIX", "MT5_1_PROP", "MT5_1_PERSONAL",
             "DEMO_PROP_SHA", "DEMO_PERSONAL_SHA"}
    env = {}
    for row in (proc/"environ").read_bytes().split(b"\0"):
        key, _, value = row.partition(b"=")
        if os.fsdecode(key) in names:
            env[os.fsdecode(key)] = os.fsdecode(value)
    if env.keys() != names or env["WINEPREFIX"] != "/var/lib/twosides-demo/.wine11":
        raise SystemExit("Expected Wine 11 demo test installation and both account pins")
    env.update(HOME="/var/lib/twosides-demo", PATH="/opt/wine-devel/bin:/usr/bin:/bin",
               WINEDEBUG="-all", LANG="C.UTF-8")
    if sys.argv[1:] == ["--recover-review"]:
        env["WINEDLLOVERRIDES"] = "mscoree,mshtml="
    user = pwd.getpwnam("twosides-demo")
    import inspect
    code = ("import subprocess\nfrom pathlib import Path\nWORKER = " + repr(WORKER) + "\n"
            + inspect.getsource(xfocus) + "\n" + Path(__file__).read_text())
    if sys.argv[1:] == ["--check-buy"]:
        worker = (Path(__file__).resolve().parents[1]/"lab/mt5_worker.py").read_text()
        code = "DRY_SOURCE = " + repr(dry_source(worker)) + "\n" + code
    os.chdir(env["HOME"])
    os.execve("/usr/bin/nsenter", ["nsenter", "-t", pid, "-m", "--", "/usr/bin/setpriv",
              "--reuid", str(user.pw_uid), "--regid", str(user.pw_gid), "--clear-groups",
              "--no-new-privs", "/opt/twosides-lab/venv/bin/python", "-I", "-B", "-c",
              code, "child", *sys.argv[1:]], env)


if __name__ == "__main__":
    check(sys.argv[2:] == ["--enable-demo-algo"]) if sys.argv[1:2] == ["child"] else main()
