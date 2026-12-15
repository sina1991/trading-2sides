"""Measure a no-order loop through both EAs. Run as the desktop user."""
import argparse
from pathlib import Path
import secrets
import statistics
import time


def ping(root, phase, count):
    if not root.is_dir() or root.is_symlink() or root.stat().st_mode & 0o077:
        raise SystemExit("Private TwoSides15 folder required")
    times = []
    for _ in range(count):
        token = secrets.token_hex(12)
        temp = root / token
        temp.write_text(token, encoding="ascii")
        start = time.monotonic_ns()
        temp.replace(root / f"p{phase}-ping")
        while time.monotonic_ns() - start < 2_000_000_000:
            try:
                if (root / f"p{phase}-pong").read_text(encoding="ascii").strip() == token:
                    times.append((time.monotonic_ns() - start) / 1e6)
                    break
            except OSError:
                pass
            time.sleep(.002)
        else:
            raise SystemExit("No round trip. Check both EA instances and Common Files path.")
    print(f"n={len(times)} median={statistics.median(times):.1f} ms max={max(times):.1f} ms (IPC only)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("phase", type=int, choices=(1, 2, 3))
    args = parser.parse_args()
    ping(args.directory, args.phase, 20)
