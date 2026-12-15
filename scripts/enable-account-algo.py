"""Enable Algo Trading in one existing dashboard terminal, from the VPS."""

import csv
import io
import json
import os
from pathlib import Path
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import time
from contextlib import closing

from cryptography.fernet import Fernet

HOME = Path("/var/lib/twosides-next")
STATE = HOME / ".local/state/twosides-next"
USER = "twosides-next"
PROC = Path("/proc")


def dashboard_environment():
    pid = int(subprocess.check_output(
        ["systemctl", "show", "-p", "MainPID", "--value", "twosides-next.service"], text=True,
    ))
    if pid <= 0:
        raise SystemExit("twosides-next is not active")
    pending = [pid]
    while pending:
        pid = pending.pop()
        root = PROC / str(pid)
        try:
            pending.extend(map(int, (root / "task" / str(pid) / "children").read_text().split()))
            args = (root / "cmdline").read_bytes().split(b"\0")
            executable = Path(os.fsdecode(args[0])).name
            if re.fullmatch(r"python(?:3(?:\.\d+)?)?", executable) and b"-m" in args:
                module = args[args.index(b"-m") + 1]
            else:
                module = b""
            if module == b"lab.account_dashboard":
                return dict(os.fsdecode(value).split("=", 1) for value in
                            (root / "environ").read_bytes().split(b"\0") if b"=" in value)
        except (FileNotFoundError, ProcessLookupError):
            continue
    raise SystemExit("Dashboard process not found")


def check_phase(key):
    path = STATE / "phase-one.sqlite"
    if not path.exists():
        return
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        row = db.execute("SELECT payload FROM phases WHERE id=1").fetchone()
    if row and json.loads(Fernet(key).decrypt(row[0]))["status"] != "setup":
        raise SystemExit("Phase 1 must be in setup before changing the terminal setting")


def assigned_terminal(login):
    path = STATE / "accounts.sqlite"
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute("""
            SELECT a.server, t.terminal
            FROM accounts a JOIN terminal_assignments t ON a.id=t.account_id
            WHERE a.login=?
        """, (login,)).fetchall()
    if len(rows) != 1:
        raise SystemExit("Expected one registered account with an assigned terminal for that login")
    return rows[0]


def focus_terminal(x11, window):
    """Wait for X focus on the verified window, then try direct focus."""
    x11("windowraise", window)
    for action in ("windowactivate", "windowfocus"):
        x11(action, window)
        for _ in range(10):
            if x11("getwindowfocus").stdout.strip() == window:
                return
            time.sleep(0.1)
    focused = x11("getwindowfocus").stdout.strip()
    active = x11("getactivewindow").stdout.strip()
    raise SystemExit(f"Could not focus the selected MT5 window {window}; "
                     f"focused={focused or 'none'}, active={active or 'none'}; no key sent")


def find_algo_button(tsv):
    words = []
    for row in csv.DictReader(io.StringIO(tsv), delimiter="\t"):
        text = row["text"].strip().casefold()
        if text in ("algo", "trading") and int(row["top"]) < 130 and float(row["conf"]) >= 55:
            words.append((text, *(int(row[key]) for key in ("left", "top", "width", "height"))))
    matches = set()
    for word, x, y, width, height in words:
        if word != "algo":
            continue
        for other, tx, ty, tw, th in words:
            if other == "trading" and abs(y - ty) <= 8 and 0 <= tx - x - width <= 30:
                matches.add(((x + tx + tw) // 2, (y + height // 2 + ty + th // 2) // 2))
    if len(matches) != 1:
        raise SystemExit("Could not identify one Algo Trading toolbar button; no click sent")
    return matches.pop()


def toolbar_button(user_command, environment, window):
    for binary in ("import", "tesseract"):
        if shutil.which(binary) is None:
            raise SystemExit("Install imagemagick and tesseract-ocr on the VPS first")
    screenshot = subprocess.run(
        user_command + ["import", "-window", window, "png:-"], env=environment,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=8,
    )
    if screenshot.returncode != 0:
        raise SystemExit("Could not read the selected MT5 window; no click sent")
    recognized = subprocess.run(["tesseract", "stdin", "stdout", "--psm", "11", "tsv"],
                                input=screenshot.stdout, capture_output=True, timeout=8)
    if recognized.returncode != 0:
        raise SystemExit("Could not read the MT5 toolbar; no click sent")
    return find_algo_button(recognized.stdout.decode())


def main():
    toolbar = len(sys.argv) == 3 and sys.argv[1] == "--toolbar"
    if os.geteuid() != 0 or not (len(sys.argv) == 2 or toolbar):
        raise SystemExit("Usage: run as root with [--toolbar] ACCOUNT or --windows")
    login = sys.argv[-1]
    show_windows = login == "--windows"
    if not show_windows and not re.fullmatch(r"[1-9][0-9]{0,18}", login):
        raise SystemExit("Expected a registered account number or --windows")
    if shutil.which("xdotool") is None:
        raise SystemExit("Install xdotool on the VPS first")
    environment = dashboard_environment()
    for name in ("DISPLAY", "XAUTHORITY", "WINEPREFIX"):
        if not environment.get(name):
            raise SystemExit(f"Dashboard environment has no {name}")
    if not show_windows:
        check_phase(Path(environment["ACCOUNT_DASHBOARD_VAULT"]).read_bytes().strip())
        server, terminal = assigned_terminal(login)
        command = json.loads(environment["ACCOUNT_DASHBOARD_MT5_COMMAND"])
    inherited = {"HOME": str(HOME), "PATH": "/usr/sbin:/usr/bin:/sbin:/bin"}
    for name in ("DISPLAY", "XAUTHORITY", "WINEPREFIX", "WINEDEBUG", "WINEDLLOVERRIDES", "XDG_RUNTIME_DIR"):
        if name in environment:
            inherited[name] = environment[name]
    del environment
    user_command = ["runuser", "--preserve-environment", "-u", USER, "--"]

    def x11(*args):
        return subprocess.run(user_command + ["xdotool", *args], env=inherited,
                              capture_output=True, text=True, timeout=6)

    if show_windows:
        focused = x11("getwindowfocus").stdout.strip()
        print("Focused window:", x11("getwindowname", focused).stdout.strip() if focused else "(none)")
        print("Visible windows:")
        for window in x11("search", "--onlyvisible", "--name", ".").stdout.split():
            print(window, x11("getwindowname", window).stdout.strip())
        return

    # Reuse the dashboard's bounded Windows Python subprocess handling.
    sys.path.insert(0, "/opt/twosides-next")
    from lab.broker import run_snapshot
    os.environ.clear()
    os.environ.update(inherited)

    source = """
import json, sys
import MetaTrader5 as mt
terminal = json.loads(sys.stdin.readline())
try:
    if not mt.initialize(terminal, timeout=8000, portable=True):
        print(json.dumps({"failure": mt.last_error()[0]}), flush=True)
    else:
        account = mt.account_info()
        info = mt.terminal_info()
        result = {"login": str(account.login), "server": account.server,
                  "connected": info.connected, "allowed": info.trade_allowed,
                  "python_disabled": info.tradeapi_disabled}
        print(json.dumps(result), flush=True)
finally:
    mt.shutdown()
"""

    def permissions():
        result = run_snapshot(user_command + command + ["-c", source], terminal, timeout=16)
        if (result.get("login"), result.get("server"), result.get("connected")) != (login, server, True):
            raise SystemExit(f"Unable to verify the open terminal for that account (MT5 code {result.get('failure', 'unavailable')})")
        if result.get("python_disabled"):
            raise SystemExit("EXTERNAL_PYTHON_API_DISABLED")
        return result["allowed"]

    if permissions():
        print(f"{login}: Algo Trading already enabled")
        return
    windows = x11("search", "--onlyvisible", "--name", rf"^{login}([^0-9]|$)")
    matches = [
        window for window in windows.stdout.split()
        if server.casefold() in x11("getwindowname", window).stdout.casefold()
    ]
    if len(matches) != 1:
        raise SystemExit("No unique visible MT5 window matched the account number and server; no key sent")
    window = matches[0]

    def window_manager_ready():
        root_info = subprocess.run(user_command + ["xprop", "-root", "_NET_SUPPORTING_WM_CHECK"],
                                   env=inherited, capture_output=True, text=True, timeout=5)
        return bool(re.search(r"window id # (?!0x0(?:\s|$))0x[0-9a-f]+", root_info.stdout))

    if shutil.which("xprop") is None:
        raise SystemExit("Install x11-utils on the VPS first")

    manager = None
    try:
        if not window_manager_ready():
            if shutil.which("openbox") is None:
                raise SystemExit("Install openbox on the VPS first")
            manager = subprocess.Popen(user_command + ["openbox", "--sm-disable"], env=inherited,
                                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL, start_new_session=True)
            deadline = time.monotonic() + 4
            while not window_manager_ready():
                if manager.poll() is not None or time.monotonic() >= deadline:
                    raise SystemExit("Openbox did not start on the private X display")
                time.sleep(0.15)
        focus_terminal(x11, window)
        location = toolbar_button(user_command, inherited, window) if toolbar else None
        if x11("getwindowfocus").stdout.strip() != window:
            raise SystemExit("Keyboard focus changed; no action sent")
        if location is not None:
            x, y = location
            if x11("mousemove", "--window", window, str(x), str(y), "click", "1").returncode:
                raise SystemExit("Could not click the verified Algo Trading toolbar button")
        elif x11("key", "--clearmodifiers", "ctrl+e").returncode:
            raise SystemExit("Could not send Ctrl+E")
        time.sleep(1)
        if not permissions():
            raise SystemExit("Algo Trading remains disabled; no second action sent")
        print(f"{login}: Algo Trading enabled, verified from MT5")
    finally:
        if manager is not None and manager.poll() is None:
            try:
                os.killpg(manager.pid, signal.SIGTERM)
                manager.wait(timeout=5)
            except (ProcessLookupError, subprocess.TimeoutExpired):
                pass


if __name__ == "__main__":
    main()
