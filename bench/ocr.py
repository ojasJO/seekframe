"""Checks ocr against pdfs that already have text in them.

Each page is turned into a picture and read back, then compared with the real words:

    python bench/ocr.py path/to/pdfs
"""

import random
import re
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

import pypdfium2 as pdfium

from seekframe.extract import SCALE
from seekframe.ocr import Reader

PAGES = 60
scales = [float(s) for s in sys.argv[2:]] or [SCALE]


def words(text):
    return Counter(re.findall(r"[a-z]{3,}", text.lower().replace("\ufffe", "")))


files = sorted(Path(sys.argv[1]).rglob("*.pdf"))
random.Random(0).shuffle(files)

reader = Reader()
pages = []
for path in files:
    try:
        with pdfium.PdfDocument(path) as pdf:
            page = pdf[random.Random(0).randrange(len(pdf))]
            real = words(page.get_textpage().get_text_range())
            if real.total() >= 30:
                pages.append((real, [page.render(scale=s).to_pil() for s in scales]))
    except pdfium.PdfiumError:
        continue
    if len(pages) == PAGES:
        break

reader.read(pages[0][1][0])  # the first one is slow
for i, scale in enumerate(scales):
    found = total = 0
    times = []
    for real, pictures in pages:
        start = time.perf_counter()
        got = words(reader.read(pictures[i]))
        times.append(time.perf_counter() - start)
        found += (real & got).total()
        total += real.total()
    print(
        f"scale {scale}: {len(pages)} pages, {total} words, found {found / total:.1%}, "
        f"{statistics.mean(times):.2f}s per page"
    )
