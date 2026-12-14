"""Read MT5 permissions in the running lab's private Wine namespace."""
import json
import os
from pathlib import Path
import pwd
import subprocess
import sys

WORKER = r'''
import hashlib, json, ntpath, sys
import MetaTrader5 as mt

def inspect(mt, path, pin):
    try:
        if not mt.initialize(path, portable=True, timeout=8000):
            return {"error": "INIT", "code": int(mt.last_error()[0])}
        t, a = mt.terminal_info(), mt.account_info()
        if not t or not a or not t.connected:
            return {"error": "OFFLINE"}
        if ntpath.normcase(ntpath.normpath(t.path)) != ntpath.normcase(ntpath.dirname(path)):
            return {"error": "WRONG_TERMINAL"}
        if (a.server != "MetaQuotes-Demo" or a.trade_mode != mt.ACCOUNT_TRADE_MODE_DEMO
                or a.currency != "USD" or hashlib.sha256(str(a.login).encode()).hexdigest() != pin):
            return {"error": "DEMO_IDENTITY_MISMATCH"}
        return dict(terminal_trade_allowed=bool(t.trade_allowed),
                    python_api_disabled=bool(t.tradeapi_disabled),
                    account_trade_allowed=bool(a.trade_allowed),
                    account_expert_allowed=bool(a.trade_expert))
    finally:
        mt.shutdown()

if __name__ == "__main__":
    print(json.dumps(inspect(mt, *json.loads(sys.stdin.buffer.readline(2048)))), flush=True)
'''


def check():
    sys.path.insert(0, "/opt/twosides-lab")
    from lab.broker import run_snapshot
    from lab.probe import terminal_count
    if os.getuid() != pwd.getpwnam("twosides-demo").pw_uid:
        raise SystemExit("Unexpected service user")
    for role in ("PROP", "PERSONAL"):
        print("===", role, "===", flush=True)
        if terminal_count(1, role.lower()) != 1:
            print("EXPECTED_ONE_RUNNING_TERMINAL")
            continue
        path = os.environ["MT5_1_" + role]
        pin = os.environ["DEMO_" + role + "_SHA"]
        cmd = ["/opt/wine-devel/bin/wine", r"C:\Python311\python.exe", "-c", WORKER]
        try:
            result = run_snapshot(cmd, [path, pin], timeout=18)
            for key, value in result.items():
                print(key, value)
        except Exception as exc:
            print("READ_FAILED", type(exc).__name__, getattr(exc, "returncode", ""))


def main():
    if os.geteuid() != 0:
        raise SystemExit("Run as root on the VPS")
    pid = subprocess.check_output(["systemctl", "show", "-p", "MainPID", "--value",
                                   "twosides-lab"], text=True).strip()
    proc = Path("/proc") / pid
    if not pid.isdecimal() or pid == "0" or b"lab.probe" not in (proc/"cmdline").read_bytes().split(b"\0"):
        raise SystemExit("Expected running lab.probe")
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
    user = pwd.getpwnam("twosides-demo")
    code = Path(__file__).read_text()
    os.chdir(env["HOME"])
    os.execve("/usr/bin/nsenter", ["nsenter", "-t", pid, "-m", "--", "/usr/bin/setpriv",
              "--reuid", str(user.pw_uid), "--regid", str(user.pw_gid), "--clear-groups",
              "--no-new-privs", "/opt/twosides-lab/venv/bin/python", "-I", "-B", "-c",
              code, "child"], env)


if __name__ == "__main__":
    check() if sys.argv[1:] == ["child"] else main()
