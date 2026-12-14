"""Only run in a service with the lab screen. No database or credentials."""
import os
import subprocess
from pathlib import Path
import re

home = Path.home()
for path in Path("/proc").glob("[0-9]*"):
    try:
        if path.stat().st_uid != os.getuid() or (path/"comm").read_text().strip() != "openbox":
            continue
        env = dict(row.split(b"=", 1) for row in (path/"environ").read_bytes().split(b"\0") if b"=" in row)
        os.environ.update({k:os.fsdecode(env[k.encode()]) for k in ("DISPLAY","XAUTHORITY")})
        break
    except (OSError, KeyError):
        continue
else:
    raise SystemExit("No Openbox display")
os.environ.update(WINEPREFIX=str(home/".wine"), WINEDEBUG="-all", WINEDLLOVERRIDES="mscoree,mshtml=")
for mode in ("pipe", "memfd"):
    with os.fdopen(os.memfd_create("test"), "w+b") as f:
        try:
            result = subprocess.run(
                ["/usr/bin/wine", r"C:\Python311\python.exe", "-c",
                 "import sys,MetaTrader5 as mt; print(mt.__version__); assert sys.stdin.buffer.readline().strip()==b'ok'"],
                cwd=home, input=b"ok\n", stderr=subprocess.PIPE,
                stdout=f if mode=="memfd" else subprocess.PIPE, timeout=30)
        except subprocess.TimeoutExpired:
            print(mode, "timeout")
            continue
        print(mode, "exit", result.returncode)
        for line in result.stderr.decode("utf8", "replace").splitlines():
            if line.startswith(("Fatal Python error:", "OSError:", "ModuleNotFoundError:", "PermissionError:", "ImportError:", "ValueError:", "RuntimeError:")):
                print(re.sub(r"[^a-zA-Z0-9 .:_/-]", "?", line)[:200])
