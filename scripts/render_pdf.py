"""Render an HTML document to an A4 PDF with headless Edge or Chrome, then check it.

    python scripts/render_pdf.py docs/approach/approach.html docs/APM_Part3_Approach.pdf --pages 2 --png-dir <folder>

Fails unless the PDF has exactly --pages pages. With --png-dir, each page is also rasterised (PyMuPDF, 110 dpi)
for a visual check, and the text of each page is printed so a reader can confirm nothing was clipped.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

BROWSERS = (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("html", type=Path)
    p.add_argument("pdf", type=Path)
    p.add_argument("--pages", type=int, default=2)
    p.add_argument("--png-dir", type=Path)
    a = p.parse_args()
    browser = next((b for b in BROWSERS if Path(b).exists()), None) or shutil.which("msedge") or shutil.which("chrome")
    if not browser:
        raise SystemExit("No Edge or Chrome found.")
    with tempfile.TemporaryDirectory() as profile:
        subprocess.run([browser, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={profile}",
                        "--no-pdf-header-footer", f"--print-to-pdf={a.pdf.resolve()}", a.html.resolve().as_uri()],
                       check=True, timeout=120, capture_output=True)
    import fitz
    doc = fitz.open(a.pdf)
    print(f"{a.pdf.as_posix()}: {doc.page_count} page(s), {doc[0].rect.width:.0f} x {doc[0].rect.height:.0f} pt")
    for i, page in enumerate(doc):
        text = page.get_text()
        print(f"--- page {i+1}: {len(text.split())} words; last line: {text.strip().splitlines()[-1] if text.strip() else '(empty)'}")
        if a.png_dir:
            a.png_dir.mkdir(parents=True, exist_ok=True)
            page.get_pixmap(dpi=110).save(a.png_dir/f"page{i+1}.png")
    if doc.page_count != a.pages:
        raise SystemExit(f"Expected exactly {a.pages} pages, got {doc.page_count}.")


if __name__ == "__main__":
    sys.exit(main())
