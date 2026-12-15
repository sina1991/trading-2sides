"""Stage the compiled EAs for one offline, disposable Wine demo phase."""
import argparse
from pathlib import Path
import os
import shutil


def stage(prefix, build, phase, demo=False):
    if not prefix.is_absolute() or phase not in (1, 2, 3):
        raise ValueError("Invalid prefix or phase")
    drive = (prefix / "drive_c").resolve(strict=True)
    jobs = []
    for role in ("Prop", "Personal"):
        slot = role if phase == 1 else f"Phase{phase}{role}"
        terminal = drive / slot
        artifact = build / f"{role}EA.ex5"
        if (terminal.resolve().parent != drive or terminal.is_symlink()
                or not (terminal / "terminal64.exe").is_file()
                or not artifact.is_file() or artifact.stat().st_size == 0):
            raise ValueError("Both portable terminals and compiled EAs are required")
        jobs.append((terminal, artifact))
    for terminal, artifact in jobs:
        dest = terminal / "MQL5/Experts/TwoSides15"
        preset = terminal / "MQL5/Presets"
        dest.mkdir(mode=0o700, parents=True, exist_ok=True)
        preset.mkdir(mode=0o700, parents=True, exist_ok=True)
        shutil.copyfile(artifact, dest / artifact.name)
        (preset / "TwoSides15.set").write_text(
            "EnableDemo=" + ("true" if demo else "false") + "\r\n", encoding="ascii")
        (terminal / "TwoSides15.ini").write_text(
            f"[StartUp]\r\nExpert=TwoSides15\\{artifact.stem}\r\n"
            "ExpertParameters=TwoSides15.set\r\nSymbol=XAUUSD\r\nPeriod=M1\r\n"
            "ShutdownTerminal=0\r\n", encoding="ascii")
        print(terminal.name, "demo" if demo else "relay only")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("phase", type=int, choices=(1, 2, 3))
    parser.add_argument("--enable-demo", action="store_true")
    args = parser.parse_args()
    if os.getuid() == 0:
        raise SystemExit("Run as desktop user only")
    os.umask(0o077)
    stage(Path(os.environ["WINEPREFIX"]), args.build, args.phase, args.enable_demo)
