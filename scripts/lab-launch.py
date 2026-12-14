"""Use the active demo desktop without copying its entire environment."""

import json
import os
from pathlib import Path
import sys
import time

home = Path.home()


def display():
    for process in Path("/proc").glob("[0-9]*"):
        try:
            if (
                process.stat().st_uid != os.getuid()
                or (process / "comm").read_text().strip() != "x11vnc"
            ):
                continue
            env = dict(
                item.split(b"=", 1)
                for item in (process / "environ").read_bytes().split(b"\0")
                if b"=" in item
            )
            if env.get(b"HOME") == os.fsencode(home):
                return {
                    k: os.fsdecode(env[k.encode()]) for k in ("DISPLAY", "XAUTHORITY")
                }
        except (OSError, KeyError):
            continue
    return {}


def main():
    for _ in range(20):
        desktop = display()
        if desktop:
            break
        time.sleep(1)
    if not desktop:
        raise SystemExit("Missing x11vnc session")
    os.environ.update(desktop)
    keys = Path(os.environ["CREDENTIALS_DIRECTORY"])
    os.environ.update(
        LAB_KEY_FILE=str(keys / "vault"),
        LAB_OPERATOR_FILE=str(keys / "operator"),
        WINEPREFIX=str(home / ".wine"),
        WINEDEBUG="-all",
        MT5_READER_CMD=json.dumps(
            ["/usr/bin/wine", r"C:\Python311\python.exe", "reader.py"]
        ),
    )
    for role in ("Prop", "Personal"):
        os.environ["MT5_1_" + role.upper()] = f"C:\\{role}\\terminal64.exe"
    os.execv(
        sys.executable,
        [
            sys.executable,
            "-B",
            "-m",
            "lab.direct" if os.environ.get("TWOSIDES_ENTRY") == "direct" else "lab.app",
        ],
    )


if __name__ == "__main__":
    main()
