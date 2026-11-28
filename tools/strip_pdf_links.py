#!/usr/bin/env python3
"""Make a copy of a PDF without active content (link annotations, OpenAction, JavaScript).

Some ATS uploads reject LaTeX/hyperref PDFs with "does not allow files with active contents"
(SAP SuccessFactors, 2026-10-05). The text layer is untouched; only the clickable links go.

  python3 tools/strip_pdf_links.py documents/cv/upload/ai/Resume.pdf
  -> documents/cv/upload/ai/Resume_nolinks.pdf      (--out to choose another path)
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject


def strip(src: Path, dst: Path) -> None:
    reader = PdfReader(str(src))
    writer = PdfWriter()
    for page in reader.pages:
        for key in ("/Annots", "/AA"):
            if key in page:
                del page[NameObject(key)]
        writer.add_page(page)
    root = writer._root_object
    for key in ("/OpenAction", "/AA", "/Names", "/AcroForm"):
        if key in root:
            del root[NameObject(key)]
    writer.add_metadata({k: v for k, v in (reader.metadata or {}).items() if k in ("/Title", "/Author")})
    with dst.open("wb") as f:
        writer.write(f)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdf", type=Path)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    dst = a.out or a.pdf.with_name(a.pdf.stem + "_nolinks.pdf")
    strip(a.pdf, dst)
    before = "\n".join(p.extract_text() or "" for p in PdfReader(str(a.pdf)).pages)
    after = "\n".join(p.extract_text() or "" for p in PdfReader(str(dst)).pages)
    if before != after:
        print("warning: extracted text differs from the original", file=sys.stderr)
    print(dst)
    return 0


if __name__ == "__main__":
    sys.exit(main())
