import io
import posixpath
import re
import zipfile
from datetime import datetime, timedelta
from xml.etree import ElementTree

# these files are zips full of xml, so there's no need for a library per kind.
# a tiny zip can unpack to gigabytes, so look at the sizes first
MOST_XML = 200_000_000
CHUNK_LINES = 20


def read_office(suffix, data):
    """Returns a list of (place, line, text). The place is words, like "slide 4"."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        size = sum(i.file_size for i in z.infolist() if i.filename.endswith((".xml", ".rels")))
        if size > MOST_XML:
            raise ValueError("too big")
        return {".docx": read_word, ".pptx": read_slides, ".xlsx": read_sheets}[suffix](z)


def name_of(node):
    return node.tag.rpartition("}")[2]


def links(z, part):
    """What the ids in one of the xml files point to."""
    folder, file = posixpath.split(part)
    try:
        root = ElementTree.fromstring(z.read(f"{folder}/_rels/{file}.rels"))
    except KeyError:
        return {}
    return {
        r.get("Id"): posixpath.normpath(posixpath.join("/", folder, r.get("Target", ""))).lstrip("/")
        for r in root
    }


def link_id(node):
    return next((v for k, v in node.items() if k.endswith("}id")), None)


def paragraphs(z, part):
    """The (style, text) of each paragraph that isn't empty."""
    found = []

    def walk(node, current):
        for child in node:
            name = name_of(child)
            # the same text box again for old versions, and things like the slide number
            if name in ("Fallback", "fld"):
                continue
            if name == "p":
                found.append(["", ""])
                walk(child, found[-1])
                continue
            if name == "t":
                current[1] += child.text or ""
            elif name in ("tab", "br", "cr"):
                current[1] += " "
            elif name == "pStyle":
                current[0] = next(iter(child.attrib.values()), "")
            walk(child, current)

    walk(ElementTree.fromstring(z.read(part)), ["", ""])
    found = [(style, " ".join(text.split())) for style, text in found]
    return [(style, text) for style, text in found if text]


def read_word(z):
    # word only works out the pages when it shows the file, so go by the headings
    headings = set()
    if "word/styles.xml" in z.namelist():
        for style in ElementTree.fromstring(z.read("word/styles.xml")).findall("{*}style"):
            name = style.find("{*}name")
            if name is not None and re.match("heading|title", next(iter(name.attrib.values())).lower()):
                headings.update(v for k, v in style.items() if k.endswith("}styleId"))

    chunks = []
    place, lines = "paragraph", []
    for style, text in paragraphs(z, "word/document.xml"):
        if style in headings:
            chunks += group(place, enumerate(lines, start=1))
            place, lines = f'under "{text[:60]}", paragraph', []
        lines.append(text)
    return chunks + group(place, enumerate(lines, start=1))


def read_slides(z):
    part = "ppt/presentation.xml"
    # the numbers in the file names aren't always the order they're shown in
    targets = links(z, part)
    slides = ElementTree.fromstring(z.read(part)).findall("{*}sldIdLst/{*}sldId")
    chunks = []
    for number, slide in enumerate(slides, start=1):
        slide = targets[link_id(slide)]
        notes = [t for t in links(z, slide).values() if "/notesSlide" in t]
        for place, file in [(f"slide {number}", slide), *((f"slide {number} notes", n) for n in notes)]:
            text = "\n".join(text for _, text in paragraphs(z, file))
            if text:
                chunks.append((place, None, text))
    return chunks


def read_sheets(z):
    part = "xl/workbook.xml"
    targets = links(z, part)
    book = ElementTree.fromstring(z.read(part))
    old_mac = book.find("{*}workbookPr[@date1904='1']") is not None
    start = datetime(1904, 1, 1) if old_mac else datetime(1899, 12, 30)
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        for item in ElementTree.fromstring(z.read("xl/sharedStrings.xml")):
            shared.append("".join(t.text or "" for t in item.findall("{*}t") + item.findall("{*}r/{*}t")))
    dates = date_styles(z)

    def value(cell):
        kind = cell.get("t")
        if kind == "inlineStr":
            return "".join(t.text or "" for t in cell.findall(".//{*}t"))
        text = cell.findtext("{*}v") or ""
        if not text or kind in ("str", "e", "d"):
            return text
        if kind == "s":
            return shared[int(text)]
        if kind == "b":
            return "TRUE" if text == "1" else "FALSE"
        number = float(text)
        # a date is just a number of days, only the style says that it's a date
        if cell.get("s") in dates and 0 <= number < 2_950_000:
            date = start + timedelta(days=number)
            return date.strftime("%H:%M" if number < 1 else "%Y-%m-%d %H:%M" if number % 1 else "%Y-%m-%d")
        return str(int(number)) if number.is_integer() else f"{number:.10g}"

    chunks = []
    for sheet in book.findall("{*}sheets/{*}sheet"):
        rows = []
        number = 0
        with z.open(targets[link_id(sheet)]) as f:
            for _, node in ElementTree.iterparse(f):
                if name_of(node) == "row":
                    number = int(node.get("r", number + 1))
                    cells = [" ".join(value(c).split()) for c in node.findall("{*}c")]
                    rows.append((number, " | ".join(c for c in cells if c)))
                    node.clear()
        chunks += group(f"sheet {sheet.get('name')}, row", rows)
    return chunks


def date_styles(z):
    if "xl/styles.xml" not in z.namelist():
        return set()
    root = ElementTree.fromstring(z.read("xl/styles.xml"))
    dates = {*range(14, 23), 45, 46, 47}  # the ones every excel has
    for style in root.findall("{*}numFmts/{*}numFmt"):
        # without colours like [Red] and words in quotes
        code = re.sub(r'\[[^\]]*\]|"[^"]*"|\\.', "", style.get("formatCode", ""))
        if re.search("[ymdhs]", code.lower()):
            dates.add(int(style.get("numFmtId")))
    used = root.findall("{*}cellXfs/{*}xf")
    return {str(i) for i, xf in enumerate(used) if int(xf.get("numFmtId", 0)) in dates}


def group(place, lines):
    """Chunks of 20 lines, where counting down in a chunk gives the right number."""
    chunks = []
    last = 0
    for number, text in lines:
        if not text:
            continue
        if chunks and last < number < chunks[-1][1] + CHUNK_LINES:
            chunks[-1][2] += "\n" * (number - last) + text
        else:
            chunks.append([place, number, text])
        last = number
    return [tuple(c) for c in chunks]
