"""Guarded demo terminal preparation. Never submits orders."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import threading

# Desktop focus is shared by the six terminals.
_desktop_lock = threading.Lock()

WORKER = r'''
import hashlib, json, ntpath, sys
import MetaTrader5 as mt

def inspect(mt, path, pin, mode="read"):
    try:
        if not mt.initialize(path, portable=True, timeout=8000):
            return {"error": "INIT", "code": int(mt.last_error()[0])}
        return configure(mt, path, pin, mode)
    finally:
        mt.shutdown()


def permissions(mt, path, pin):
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


def focus(path, login):
    import ctypes as ct
    from ctypes import wintypes as w
    import time
    u, k = ct.windll.user32, ct.windll.kernel32
    callback = ct.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    u.EnumWindows.argtypes = [callback, w.LPARAM]
    u.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ct.c_int]
    u.GetWindowThreadProcessId.argtypes = [w.HWND, ct.POINTER(w.DWORD)]
    u.GetForegroundWindow.restype = w.HWND
    for func in (u.IsWindowVisible, u.IsWindowEnabled, u.SetForegroundWindow, u.IsIconic):
        func.argtypes = [w.HWND]
    u.ShowWindow.argtypes = [w.HWND, ct.c_int]
    k.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
    k.OpenProcess.restype = w.HANDLE
    k.CloseHandle.argtypes = [w.HANDLE]
    k.QueryFullProcessImageNameW.argtypes = [w.HANDLE,w.DWORD,w.LPWSTR,ct.POINTER(w.DWORD)]

    def matches(hwnd):
        if not u.IsWindowVisible(hwnd) or not u.IsWindowEnabled(hwnd):
            return False
        buf = ct.create_unicode_buffer(2048)
        u.GetWindowTextW(hwnd, buf, len(buf))
        if not buf.value.startswith(str(login)+" - MetaQuotes-Demo"):
            return False
        pid = w.DWORD()
        u.GetWindowThreadProcessId(hwnd, ct.byref(pid))
        handle = k.OpenProcess(0x1000, False, pid.value)
        if not handle:
            return False
        try:
            size = w.DWORD(len(buf))
            return (k.QueryFullProcessImageNameW(handle, 0, buf, ct.byref(size))
                    and ntpath.normcase(buf.value) == ntpath.normcase(path))
        finally:
            k.CloseHandle(handle)

    found = []
    @callback
    def collect(hwnd, unused):
        if matches(hwnd):
            found.append(hwnd)
        return True
    u.EnumWindows(collect, 0)
    if len(found) != 1:
        return None
    hwnd = found[0]
    if u.IsIconic(hwnd):
        u.ShowWindow(hwnd, 9)
    if u.GetForegroundWindow() != hwnd:
        u.SetForegroundWindow(hwnd)
    for _ in range(20):
        if u.GetForegroundWindow() == hwnd:
            break
        time.sleep(.1)

    def toggle():
        if not matches(hwnd):
            return "WINDOW_CHANGED"
        if u.GetForegroundWindow() != hwnd:
            return "WINE_FOREGROUND_MISMATCH"
        if any(u.GetAsyncKeyState(v) & 0x8000 for v in (16,17,18,69,91,92)):
            return "MODIFIER_OR_E_HELD"
        u.keybd_event(17, 29, 0, 0)
        try:
            u.keybd_event(69, 18, 0, 0)
            u.keybd_event(69, 18, 2, 0)
        finally:
            u.keybd_event(17, 29, 2, 0)
        return True
    return toggle


def configure(mt, path, pin, mode):
    import time
    def read():
        result = permissions(mt,path,pin)
        if "error" in result or mode == "read":
            return result
        if (result["python_api_disabled"] or not result["account_trade_allowed"]
                or not result["account_expert_allowed"]):
            return {"error":"OTHER_PERMISSION_BLOCKED"}
        if mt.positions_get() != () or mt.orders_get() != ():
            return {"error":"EXPECTED_FLAT_ACCOUNTS"}
        return result

    result = read()
    if mode != "enable" or "error" in result or result["terminal_trade_allowed"]:
        return result
    toggle = focus(path, mt.account_info().login)
    if not toggle:
        return {"error":"MAIN_WINDOW_NOT_UNIQUE_OR_BLOCKED"}
    result = read()
    if "error" in result or result["terminal_trade_allowed"]:
        return result
    outcome = toggle()
    if outcome is not True:
        return {"error":outcome or "FOCUS_NOT_CONFIRMED"}
    for _ in range(25):
        time.sleep(.2)
        result = read()
        if "error" in result or result["terminal_trade_allowed"]:
            return result
    return {"error":"TOGGLE_NOT_CONFIRMED"}

if __name__ == "__main__":
    print(json.dumps(inspect(mt, *json.loads(sys.stdin.buffer.readline(2048)))), flush=True)
'''

def xfocus(pin, run=subprocess.run, terminal=None):
    """Ask Openbox to activate a single pinned MT5 window. Never send keys via X."""
    import hashlib
    import re
    import time

    def x(*args):
        p = run(["/usr/bin/xdotool", *args], stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, timeout=4, check=False)
        return p.stdout.decode("utf8", "replace").strip() if p.returncode == 0 else ""

    def pinned(window):
        title = x("getwindowname", window)
        match = re.match(r"^([0-9]+) - MetaQuotes-Demo(?:[: ]|$)", title)
        if not match or hashlib.sha256(match[1].encode()).hexdigest() != pin:
            return False
        if terminal is not None:
            pid = x("getwindowpid", window)
            if not pid.isdecimal():
                return False
            try:
                proc = Path("/proc") / pid
                command = (proc / "cmdline").read_bytes().split(b"\0", 1)[0].strip(b'"').decode()
                return proc.stat().st_uid == os.getuid() and command.casefold() == terminal.casefold()
            except (OSError, UnicodeError):
                return False
        return True

    ids = x("search", "--onlyvisible", "--class", r"^terminal64\.exe$").splitlines()
    matches = [w for w in ids if w.isdecimal() and pinned(w)]
    if len(matches) != 1:
        return "X11_WINDOW_NOT_UNIQUE_OR_MISSING"
    target = matches[0]
    x("windowraise", target)
    x("windowactivate", target)
    for _ in range(20):
        if x("getactivewindow") == target and pinned(target):
            return None
        time.sleep(.1)
    return "OPENBOX_FOCUS_FAILED"



def prepare_terminal(i, role, credentials):
    """Enable Algo Trading only for the selected, flat, registered demo session."""
    # Host-side checks import WORKER and xfocus without lab dependencies.
    from .broker import run_snapshot
    from .engine import require
    from .probe import terminal_count

    require(i in (1, 2, 3) and role in ("prop", "personal"))
    require(credentials["server"] == "MetaQuotes-Demo")
    terminal = os.environ[f"MT5_{i}_{role.upper()}"]
    paths = [os.environ.get(f"MT5_{phase}_{r.upper()}", "").casefold()
             for phase in (1, 2, 3) for r in ("prop", "personal")]
    require(bool(terminal) and paths.count(terminal.casefold()) == 1)
    pin = hashlib.sha256(credentials["login"].encode()).hexdigest()
    if i == 1:
        require(pin == os.environ["DEMO_" + role.upper() + "_SHA"])
    cmd = json.loads(os.environ["MT5_READER_CMD"])
    require(cmd[-1] == "reader.py")
    def read(mode):
        require(terminal_count(i, role) == 1)
        return run_snapshot(cmd[:-1] + ["-c", WORKER], [terminal, pin, mode], timeout=26)
    with _desktop_lock:
        result = read("preflight")
        if "error" in result:
            return result
        if not result.get("terminal_trade_allowed"):
            if not Path("/usr/bin/xdotool").is_file():
                return dict(error="INSTALL_XDOTOOL")
            error = xfocus(pin, terminal=terminal)
            if error:
                return dict(error=error)
            result = read("enable")
        expected = dict(terminal_trade_allowed=True, python_api_disabled=False,
                        account_trade_allowed=True, account_expert_allowed=True)
        if result != expected:
            return dict(error=result.get("error", "PERMISSION_NOT_CONFIRMED"))
        return dict(state="ready")
