import re

import pypdfium2 as pdfium

TEXT = {".txt", ".md", ".rst", ".py", ".js", ".ts", ".c", ".cpp", ".h", ".java", ".json", ".csv"}
SUPPORTED = TEXT | {".pdf"}
CHUNK_LINES = 20

# for turning scanned pages into pictures. 1 is 72 dpi, going from 1.5 to 2 didn't find
# more words, see bench/ocr.py
SCALE = 1.5
LONGEST = 3000


class Unreadable(Exception):
    pass


def extract(suffix, data):
    """Returns a list of (page, line, text), and the pages that need ocr.

    Only pdfs have pages.
    """
    if suffix == ".pdf":
        return read_pdf(data)
    return split(data.decode("utf-8", errors="replace")), []


def split(text):
    # splitlines also splits on things editors don't count as a new line
    lines = re.split(r"\r\n|\r|\n", text)
    chunks = []
    for i in range(0, len(lines), CHUNK_LINES):
        chunk = "\n".join(lines[i : i + CHUNK_LINES])
        if chunk.strip():
            chunks.append((None, i + 1, chunk))
    return chunks


def read_pdf(data):
    # tried pypdf first, it took over 30s on a 324 page book. this takes a few
    try:
        with pdfium.PdfDocument(data) as pdf:
            pages = [page.get_textpage().get_text_range() for page in pdf]
    except Exception as e:
        # one weird pdf shouldn't stop the whole sync
        raise Unreadable(e) from e

    chunks = []
    blank = []
    for number, text in enumerate(pages, start=1):
        # pdfium's mark for a word hyphenated across two lines
        text = text.replace("\ufffe", "")
        # some fonts give back half characters that sqlite won't store
        text = text.encode("utf-8", "replace").decode("utf-8")
        if text.strip():
            chunks.append((number, None, text))
        else:
            blank.append(number)
    return chunks, blank


def read_scans(data, numbers, reader):
    chunks = []
    with pdfium.PdfDocument(data) as pdf:
        for number in numbers:
            try:
                page = pdf[number - 1]
                # posters can be huge
                scale = min(SCALE, LONGEST / max(page.get_size()))
                text = reader.read(page.render(scale=scale).to_pil())
            except pdfium.PdfiumError:
                continue
            if text.strip():
                chunks.append((number, None, text))
    return chunks
