"""粗数业务 LOC（py + 前端，不含 vendor / Docker / README）。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP = {"node_modules", "__pycache__", ".venv", ".git", ".pytest_cache"}
EXTS = {".py", ".html", ".css", ".js"}
BAN = ("vue.global",)


def lines_in(p: Path) -> int:
    try:
        return sum(1 for _ in p.open(encoding="utf-8", errors="ignore"))
    except OSError:
        return 0


def main() -> int:
    total = 0
    by_ext: dict[str, int] = {}
    files = 0
    for p in ROOT.rglob("*"):
        if not p.is_file():
            continue
        if any(s in p.parts for s in SKIP):
            continue
        if p.suffix not in EXTS:
            continue
        if any(b in p.name for b in BAN):
            continue
        n = lines_in(p)
        total += n
        by_ext[p.suffix] = by_ext.get(p.suffix, 0) + n
        files += 1
        print(f"{n:5d}  {p.relative_to(ROOT)}")
    print("---")
    print(f"files {files} total {total} by_ext {by_ext}")
    ok = total >= 3000
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())