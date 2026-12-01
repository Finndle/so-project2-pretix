#!/usr/bin/env python3
"""Remove machine-style spaces between CJK and Latin/digits in the report."""

from __future__ import annotations

import re
from pathlib import Path

PATH = Path("report/report-draft.md")
CJK = r"\u4e00-\u9fff"


def normalize_line(line: str) -> str:
    line = re.sub(rf"(?<=[{CJK}])\s+(?=[A-Za-z0-9])", "", line)
    line = re.sub(rf"(?<=[A-Za-z0-9])\s+(?=[{CJK}])", "", line)
    line = re.sub(r"\s*→\s*", "→", line)
    return line


def main() -> None:
    lines = PATH.read_text(encoding="utf-8").splitlines()
    out = []
    in_code = False
    for line in lines:
        if line.strip().startswith("```"):
            in_code = not in_code
            out.append(line)
            continue
        out.append(line if in_code else normalize_line(line))
    PATH.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(PATH)


if __name__ == "__main__":
    main()
