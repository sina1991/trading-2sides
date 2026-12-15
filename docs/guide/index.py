"""Generate a navigable source and test index without importing project code."""
import argparse
import ast
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = Path(__file__).with_name("INDEX.md")


def symbols(text, suffix):
    if suffix == ".py":
        tree = ast.parse(text)
        for obj in tree.body:
            if isinstance(obj, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                yield obj.name, obj.lineno
                if isinstance(obj, ast.ClassDef):
                    for fn in obj.body:
                        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            yield obj.name + "." + fn.name, fn.lineno
            elif isinstance(obj, ast.Assign):
                for name in obj.targets:
                    if isinstance(name, ast.Name) and name.id.isupper():
                        yield name.id, name.lineno
    elif suffix in {".html", ".sh", ".mq5", ".cjs"}:
        for i, line in enumerate(text.splitlines(), 1):
            for name in re.findall(r"(?:(?:function|void|int|string|bool)\s+|^)([a-zA-Z_]\w*)\s*\([^()]*\)\s*\{", line):
                if name not in ("if", "for", "while", "switch", "catch"):
                    yield name, i


def render():
    files = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode().split("\0")
    lines = ["# ۷. نمایهٔ مسیرها و نمادها", "", "[فهرست](README.md) · تولید با python3 docs/guide/index.py",
             "", "شماره‌ها خط تعریف در نسخهٔ نمایه هستند. برای کاهش مصرف، نام تابع یا تست را با grep بیابید. فایل‌های خود دفترچه در فهرست اصلی‌اند."]
    for group in ("root", "lab", "scripts", "demo", "tests", ".github", "docs"):
        lines += ["", "## " + group]
        for name in files:
            if not name or name.startswith("docs/guide/"):
                continue
            if (name.split("/")[0] if "/" in name else "root") != group:
                continue
            p = ROOT / name
            lines += ["", f"### [{name}](../../{name})", ""]
            entries = list(symbols(p.read_text(encoding="utf-8"), p.suffix))
            lines.extend(f"- [`{item}`](../../{name}#L{n}) · {n}" for item, n in entries)
            if not entries:
                lines.pop()
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    data = render()
    if args.check:
        if not OUTPUT.exists() or OUTPUT.read_text(encoding="utf-8") != data:
            raise SystemExit("Index stale. Run python3 docs/guide/index.py")
    else:
        OUTPUT.write_text(data, encoding="utf-8")
