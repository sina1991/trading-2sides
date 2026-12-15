"""Enable Algo Trading in a verified demo terminal on the dashboard display."""

import os
import re
import shutil
import signal
import subprocess
import time

from .broker import run_snapshot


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
    raise RuntimeError(f"Could not focus the selected MT5 window {window}; "
                     f"focused={focused or 'none'}, active={active or 'none'}; no key sent")


SOURCE = """
import json, sys
import MetaTrader5 as mt

terminal, credentials = json.loads(sys.stdin.readline())
result = {}
try:
    if mt.initialize(terminal, login=int(credentials["login"]),
                     server=credentials["server"], password=credentials["password"],
                     timeout=8000, portable=True):
        account = mt.account_info()
        info = mt.terminal_info()
        if info and info.connected and account:
            result = dict(login=str(account.login), server=account.server,
                          demo=account.trade_mode == mt.ACCOUNT_TRADE_MODE_DEMO,
                          enabled=info.trade_allowed, api_disabled=info.tradeapi_disabled,
                          account_allowed=account.trade_allowed and account.trade_expert)
finally:
    mt.shutdown()
print(json.dumps(result), flush=True)
"""


def enable_demo(command, credentials):
    login, server = credentials["login"], credentials["server"]

    def enabled():
        result = run_snapshot(command, [credentials["terminal"], credentials], timeout=16, source=SOURCE)
        if (result.get("login"), result.get("server")) != (login, server):
            raise RuntimeError("TERMINAL_IDENTITY_UNVERIFIED")
        if not result["demo"]:
            raise RuntimeError("DEMO_ACCOUNT_REQUIRED")
        if result["api_disabled"]:
            raise RuntimeError("EXTERNAL_PYTHON_API_DISABLED")
        if not result["account_allowed"]:
            raise RuntimeError("ACCOUNT_TRADING_DISABLED")
        return result["enabled"]

    if enabled():
        return
    if not os.environ.get("DISPLAY") or shutil.which("xdotool") is None:
        raise RuntimeError("X11_TOOLS_UNAVAILABLE")

    def x11(*args):
        return subprocess.run(["xdotool", *args], capture_output=True, text=True, timeout=6)

    windows = x11("search", "--onlyvisible", "--name", rf"^{login}([^0-9]|$)")
    matches = [
        window for window in windows.stdout.split()
        if server.casefold() in x11("getwindowname", window).stdout.casefold()
    ]
    if len(matches) != 1:
        raise RuntimeError("No unique visible MT5 window matched the account number and server; no key sent")
    window = matches[0]

    def window_manager_ready():
        root_info = subprocess.run(["xprop", "-root", "_NET_SUPPORTING_WM_CHECK"],
                                   capture_output=True, text=True, timeout=5)
        return bool(re.search(r"window id # (?!0x0(?:\s|$))0x[0-9a-f]+", root_info.stdout))

    if shutil.which("xprop") is None:
        raise RuntimeError("Install x11-utils on the VPS first")

    manager = None
    try:
        if not window_manager_ready():
            if shutil.which("openbox") is None:
                raise RuntimeError("Install openbox on the VPS first")
            manager = subprocess.Popen(["openbox", "--sm-disable"],
                                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL, start_new_session=True)
            deadline = time.monotonic() + 4
            while not window_manager_ready():
                if manager.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError("Openbox did not start on the private X display")
                time.sleep(0.15)
        focus_terminal(x11, window)
        if x11("getwindowfocus").stdout.strip() != window:
            raise RuntimeError("TERMINAL_FOCUS_CHANGED")
        if x11("key", "--clearmodifiers", "ctrl+e").returncode:
            raise RuntimeError("TERMINAL_SHORTCUT_FAILED")
        time.sleep(1)
        if not enabled():
            raise RuntimeError("TERMINAL_TRADING_DISABLED")
    finally:
        if manager is not None and manager.poll() is None:
            try:
                os.killpg(manager.pid, signal.SIGTERM)
                manager.wait(timeout=5)
            except (ProcessLookupError, subprocess.TimeoutExpired):
                pass

