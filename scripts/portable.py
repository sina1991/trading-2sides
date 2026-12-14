"""Provision only new portable installations. Never clone an operator profile."""
from pathlib import Path
import shutil
import tempfile


def validate(exe):
    if exe.is_symlink() or not exe.is_file():
        raise ValueError(f"Missing regular file: {exe}")
    with exe.open("rb") as f:
        header = f.read(64)
        if len(header) == 64 and header.startswith(b"MZ"):
            f.seek(int.from_bytes(header[60:64], "little"))
            if f.read(6) == b"PE\0\0\x64\x86":
                # A partially downloaded terminal can already contain the PE signature.
                coff = f.read(18)
                count = int.from_bytes(coff[:2], "little")
                if len(coff) != 18 or not 1 <= count <= 96:
                    raise ValueError("Invalid PE section count")
                f.seek(int.from_bytes(coff[14:16], "little"), 1)
                size = exe.stat().st_size
                ends = []
                for _ in range(count):
                    section = f.read(40)
                    if len(section) != 40:
                        raise ValueError("Truncated section table")
                    length = int.from_bytes(section[16:20], "little")
                    offset = int.from_bytes(section[20:24], "little")
                    if length:
                        ends.append(offset + length)
                if ends and f.tell() < max(ends) <= size:
                    return
    raise ValueError(f"Invalid x64 executable: {exe}")


def provision(base):
    found = list((base / "Program Files").glob("*/terminal64.exe"))
    if len(found) != 1:
        raise ValueError("Expected one installed MT5 in Program Files")
    validate(found[0])
    source = found[0].parent
    for name in ("Prop", "Personal"):
        dest = base / name
        if dest.is_symlink():
            raise ValueError("Unexpected symlink")
        if not dest.exists():
            with tempfile.TemporaryDirectory(dir=base) as tmp:
                stage = Path(tmp) / name
                stage.mkdir()
                for path in source.iterdir():
                    if path.is_file() and not path.is_symlink() and path.suffix.lower() in (
                        ".exe", ".dll", ".dat", ".chm"
                    ):
                        shutil.copy2(path, stage)
                validate(stage / "terminal64.exe")
                stage.rename(dest)
        validate(dest / "terminal64.exe")
    if (base / "Prop/terminal64.exe").samefile(base / "Personal/terminal64.exe"):
        raise ValueError("Portable files must be separate")


if __name__ == "__main__":
    provision(Path.home() / ".wine/drive_c")
