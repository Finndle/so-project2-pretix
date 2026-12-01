#!/usr/bin/env python3
"""Verify the submission zip has required files and no obvious secrets."""

from __future__ import annotations

import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ZIPS = sorted((ROOT / "dist").glob("so-project2-submission-*.zip"), key=lambda p: p.stat().st_mtime)
if not ZIPS:
    print("no submission zip found")
    raise SystemExit(1)
ZIP = ZIPS[-1]

REQUIRED = [
    "report/report.pdf",
    "report/report.docx",
    "scripts/reproduce.ps1",
    "results/data-manifest.json",
    "docs/submission-email.md",
]
FORBIDDEN = [
    re.compile(r"(^|/)\.env$"),
    re.compile(r"(^|/)\.git/"),
    re.compile(r"tf2x8halmc94"),
]


def main() -> int:
    if not ZIP.exists():
        print(f"missing {ZIP}")
        return 1
    with zipfile.ZipFile(ZIP) as z:
        names = z.namelist()
        bad = [n for n in names if any(p.search(n) for p in FORBIDDEN)]
        missing = [n for n in REQUIRED if n not in names]
        print(f"entries: {len(names)}")
        print(f"size: {ZIP.stat().st_size / 1e6:.2f} MB")
        print(f"required: {'ok' if not missing else 'MISSING ' + str(missing)}")
        print(f"forbidden: {'none' if not bad else bad}")
        return 0 if not missing and not bad else 1


if __name__ == "__main__":
    raise SystemExit(main())
