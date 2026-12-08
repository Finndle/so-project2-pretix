#!/usr/bin/env python3
"""Basic consistency checks for the report Markdown."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPORT = ROOT / "report/report-draft.md"


def main() -> int:
    text = REPORT.read_text(encoding="utf-8")
    errors: list[str] = []
    warnings: list[str] = []

    images = re.findall(r"!\[([^\]]*)\]\(([^)]+)\)", text)
    for caption, rel in images:
        if not (REPORT.parent / rel).exists():
            errors.append(f"missing image: {rel} ({caption})")

    table_numbers = [int(n) for n in re.findall(r"^表\s*(\d+)\s+", text, re.M)]
    if table_numbers != list(range(1, len(table_numbers) + 1)):
        errors.append(f"table numbers not sequential: {table_numbers}")

    figure_numbers = [int(n) for n in re.findall(r"!\[图\s*(\d+)", text)]
    if figure_numbers != list(range(1, len(figure_numbers) + 1)):
        errors.append(f"figure numbers not sequential: {figure_numbers}")

    if "<待填写>" in text:
        warnings.append("cover still has <待填写> placeholders")

    refs = re.findall(r"^\[\d+\] ", text[text.find("## 参考文献"):], re.M)
    print(f"tables: {table_numbers}")
    print(f"figures: {figure_numbers}")
    print(f"references: {len(refs)}")
    print(f"images: {len(images)}")
    for w in warnings:
        print(f"WARN: {w}")
    for e in errors:
        print(f"ERROR: {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
