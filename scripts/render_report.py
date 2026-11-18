#!/usr/bin/env python3
"""Render report/report-draft.md to HTML and PDF using Edge/Chrome headless."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parent.parent
REPORT_DIR = ROOT / "report"
MD = REPORT_DIR / "report-draft.md"
HTML = REPORT_DIR / "report-draft.html"
PDF = REPORT_DIR / "report-draft.pdf"

CSS = """
@page { size: A4; margin: 17mm 15mm 18mm 15mm; }
body {
  font-family: "Microsoft YaHei", "Noto Sans CJK SC", "SimSun", sans-serif;
  font-size: 10.2pt;
  line-height: 1.62;
  color: #1b1b1b;
}
h1 { font-size: 19pt; margin: 0 0 4pt 0; line-height: 1.25; }
h2 { font-size: 14pt; margin: 20pt 0 6pt 0; border-bottom: 1px solid #cccccc; padding-bottom: 3pt; }
h3 { font-size: 11.5pt; margin: 14pt 0 4pt 0; }
h2, h3 { page-break-after: avoid; }
p { margin: 5pt 0; text-align: justify; }
ul, ol { margin: 4pt 0 6pt 1.4em; padding: 0; }
li { margin: 2pt 0; }
table { border-collapse: collapse; width: 100%; margin: 7pt 0 10pt 0; font-size: 8.6pt; page-break-inside: avoid; }
th, td { border: 1px solid #bbbbbb; padding: 3.5pt 4pt; vertical-align: top; }
th { background: #eef2f7; font-weight: 600; }
code { font-family: Consolas, "Courier New", monospace; font-size: 8.8pt; background: #f3f3f3; padding: 0 2pt; }
pre { background: #f5f5f5; border: 1px solid #dddddd; padding: 7pt; overflow: auto; page-break-inside: avoid; }
pre code { background: transparent; }
img { max-width: 100%; height: auto; display: block; margin: 6pt auto 10pt auto; page-break-inside: avoid; }
blockquote { border-left: 3px solid #9bb4d1; margin: 6pt 0; padding: 3pt 10pt; color: #444; background: #f7f9fc; }
a { color: #1f5f9e; text-decoration: none; }
hr { border: 0; border-top: 1px solid #dddddd; margin: 12pt 0; }
"""


def find_browser() -> Path:
    candidates = [
        Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe",
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Microsoft/Edge/Application/msedge.exe",
        Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Google/Chrome/Application/chrome.exe",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    found = shutil.which("msedge") or shutil.which("chrome")
    if found:
        return Path(found)
    raise SystemExit("No Edge/Chrome executable found.")


def main() -> int:
    text = MD.read_text(encoding="utf-8")
    body = markdown.markdown(
        text,
        extensions=["tables", "fenced_code", "sane_lists", "toc"],
        output_format="html5",
    )
    html = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>Pretix 热门开票场景的端到端性能优化</title>
<style>{CSS}</style>
</head>
<body>
{body}
</body>
</html>
"""
    HTML.write_text(html, encoding="utf-8")

    browser = find_browser()
    profile = Path(tempfile.mkdtemp(prefix="report-render-"))
    uri = HTML.resolve().as_uri()
    cmd = [
        str(browser),
        "--headless",
        "--disable-gpu",
        "--no-pdf-header-footer",
        "--virtual-time-budget=8000",
        f"--user-data-dir={profile}",
        f"--print-to-pdf={PDF}",
        uri,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if result.returncode != 0 or not PDF.exists():
        print(result.stdout[-2000:])
        print(result.stderr[-2000:])
        raise SystemExit(f"PDF rendering failed (exit {result.returncode})")
    print(f"html: {HTML}")
    print(f"pdf:  {PDF} ({PDF.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
