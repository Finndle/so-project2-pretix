#!/usr/bin/env python3
"""Check that backticked results/docs paths referenced by Markdown exist."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = list((ROOT / "report").glob("*.md")) + list((ROOT / "docs").glob("*.md"))
PATTERN = re.compile(r"`((?:results|docs)/[^`]+)`")


def main() -> int:
    refs: set[str] = set()
    for path in FILES:
        refs.update(PATTERN.findall(path.read_text(encoding="utf-8")))

    missing = []
    for ref in sorted(refs):
        if ref.endswith("/") or "*" in ref or ("<" in ref and ">" in ref):
            continue
        if not (ROOT / ref).exists():
            missing.append(ref)

    print(f"referenced paths: {len(refs)}")
    if missing:
        print("missing:")
        for ref in missing:
            print(f"  {ref}")
        return 1
    print("all referenced paths exist")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
