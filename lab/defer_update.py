"""Embedded Windows helper. Never click an arbitrary window or install an update."""
import ctypes as ct
from ctypes import wintypes as w
import json
import sys


def defer(path):
    u, k = ct.windll.user32, ct.windll.kernel32
    callback = ct.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    u.EnumWindows.argtypes = [callback, w.LPARAM]
    u.EnumChildWindows.argtypes = [w.HWND, callback, w.LPARAM]
    u.GetWindowTextW.argtypes = u.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, ct.c_int]
    u.GetWindowThreadProcessId.argtypes = [w.HWND, ct.POINTER(w.DWORD)]
    u.SendMessageTimeoutW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM, w.UINT,
                                      w.UINT, ct.POINTER(ct.c_size_t)]
    u.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
    k.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
    k.OpenProcess.restype = w.HANDLE
    k.CloseHandle.argtypes = [w.HANDLE]
    k.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ct.POINTER(w.DWORD)]
    sent = []

    def belongs(hwnd):
        pid = w.DWORD()
        u.GetWindowThreadProcessId(hwnd, ct.byref(pid))
        handle = k.OpenProcess(0x1000, False, pid.value)
        if not handle:
            return False
        try:
            buf, size = ct.create_unicode_buffer(2048), w.DWORD(2048)
            return (k.QueryFullProcessImageNameW(handle, 0, buf, ct.byref(size))
                    and buf.value.lower() == path.lower())
        finally:
            k.CloseHandle(handle)

    @callback
    def child(hwnd, _):
        buf = ct.create_unicode_buffer(256)
        u.GetClassNameW(hwnd, buf, 256)
        if buf.value.lower() == "button" and belongs(hwnd):
            result = ct.c_size_t()
            if u.SendMessageTimeoutW(hwnd, 13, 256, ct.addressof(buf), 2, 1000, ct.byref(result)):
                if buf.value.replace("&", "").strip() == "Later":
                    sent.append(bool(u.PostMessageW(hwnd, 0xF5, 0, 0)))
                    return False
        return True

    @callback
    def window(hwnd, _):
        title = ct.create_unicode_buffer(256)
        u.GetWindowTextW(hwnd, title, 256)
        if title.value == "Welcome to LiveUpdate" and belongs(hwnd):
            u.EnumChildWindows(hwnd, child, 0)
        return not sent

    u.EnumWindows(window, 0)
    return any(sent)


if __name__ == "__main__":
    print(json.dumps(defer(json.loads(sys.stdin.buffer.readline(2048)))), flush=True)
