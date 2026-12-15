"""Use the active demo desktop without copying its entire environment."""

import json
import os
from pathlib import Path
import sys
import time

home = Path.home()


def display():
    desktop = "openbox" if os.getenv("TWOSIDES_HEADLESS") == "1" else "x11vnc"
    for process in Path("/proc").glob("[0-9]*"):
        try:
            if (
                process.stat().st_uid != os.getuid()
                or (process / "comm").read_text().strip() != desktop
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
        raise SystemExit("Missing virtual display session")
    os.environ.update(desktop)
    wine11 = os.getenv("TWOSIDES_WINE11") == "1"
    wine = "/opt/wine-devel/bin/wine" if wine11 else "/usr/bin/wine"
    if wine11:
        os.environ["PATH"] = "/opt/wine-devel/bin:" + os.environ["PATH"]
    keys = Path(os.environ["CREDENTIALS_DIRECTORY"])
    os.environ.update(
        LAB_KEY_FILE=str(keys / "vault"),
        LAB_OPERATOR_FILE=str(keys / "operator"),
        WINEPREFIX=str(home / (".wine11" if wine11 else ".wine")),
        WINEDEBUG="-all",
        MT5_READER_CMD=json.dumps(
            [wine, r"C:\Python311\python.exe", "reader.py"]
        ),
    )
    for role in ("Prop", "Personal"):
        os.environ["MT5_1_" + role.upper()] = f"C:\\{role}\\terminal64.exe"
    # Phase one keeps its established paths. Additional slots never alias it.
    for phase in (2, 3):
        for role in ("Prop", "Personal"):
            os.environ.setdefault(f"MT5_{phase}_{role.upper()}",
                                  f"C:\\Phase{phase}{role}\\terminal64.exe")
    entry = {"probe": "lab.probe", "direct": "lab.direct", "chain": "lab.chain", "paper": "lab.app"}
    if os.getenv("TWOSIDES_ENTRY") == "chain":
        os.environ["TWOSIDES_CHAIN_LEDGER"] = "dashboard.sqlite"
    os.execv(
        sys.executable,
        [
            sys.executable,
            "-B",
            "-m",
            entry[os.getenv("TWOSIDES_ENTRY", "paper")],
        ],
    )


if __name__ == "__main__":
    main()
