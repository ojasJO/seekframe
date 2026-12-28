import json
import re
from html.parser import HTMLParser

import pypdfium2 as pdfium

from .office import CHUNK_LINES, read_office

TEXT = {".txt", ".md", ".rst", ".py", ".js", ".ts", ".c", ".cpp", ".h", ".java", ".json", ".csv"}
WEB = {".html", ".htm"}
OFFICE = {".docx", ".pptx", ".xlsx"}
SUPPORTED = TEXT | WEB | OFFICE | {".pdf", ".ipynb"}

# for turning scanned pages into pictures. 1 is 72 dpi, going from 1.5 to 2 didn't find
# more words, see bench/ocr.py
SCALE = 1.5
LONGEST = 3000


class Unreadable(Exception):
    pass


def extract(suffix, data):
    """Returns a list of (page, line, text), and the pages that need ocr.

    The page is a number for pdfs, words like "slide 4" for some others, or None.
    """
    if suffix == ".pdf":
        return read_pdf(data)
    text = "" if suffix in OFFICE else data.decode("utf-8", errors="replace")
    try:
        if suffix in OFFICE:
            return read_office(suffix, data), []
        if suffix == ".ipynb":
            return read_notebook(text), []
        if suffix in WEB:
            return split(page_text(text)), []
    except Exception as e:
        # broken, or it has a password
        raise Unreadable(e) from e
    return split(text), []


def split(text, place=None):
    # splitlines also splits on things editors don't count as a new line
    lines = re.split(r"\r\n|\r|\n", text)
    chunks = []
    for i in range(0, len(lines), CHUNK_LINES):
        chunk = "\n".join(lines[i : i + CHUNK_LINES])
        if chunk.strip():
            chunks.append((place, i + 1, chunk))
    return chunks


def read_notebook(text):
    chunks = []
    for number, cell in enumerate(json.loads(text)["cells"], start=1):
        # it's a list of lines, or all of them in one
        source = "".join(cell["source"]).encode("utf-8", "replace").decode("utf-8")
        chunks += split(source, f"cell {number}, line")
    return chunks


# these can be in the middle of a word
INLINE = {"a", "b", "code", "em", "font", "i", "mark", "s", "small", "strong", "sub", "sup", "u"}


class PageText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.text = []
        self.line = 1
        self.skip = False

    def handle_starttag(self, tag, attrs):
        self.skip = tag in ("script", "style")
        if tag not in INLINE:
            self.text.append(" ")

    def handle_endtag(self, tag):
        self.skip = False
        if tag not in INLINE:
            self.text.append(" ")

    def handle_data(self, data):
        if not self.skip:
            # keeps the text on the line it's on in the file
            line = self.getpos()[0]
            self.text += ["\n" * (line - self.line), data]
            self.line = line + data.count("\n")


def page_text(html):
    parser = PageText()
    parser.feed(html.replace("\r\n", "\n"))
    parser.close()
    return "".join(parser.text)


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
