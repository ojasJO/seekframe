import re
from pathlib import Path

from .images import open_image
from .meaning import add_previews, search_meaning

PAPER = re.compile(r"\bmax(imum|\.)?\s*marks|time\s*allowed", re.IGNORECASE)

# "12." can also come after other text, some pdfs glue lines together. without the dot it has
# to start the line and have a word after it
NUMBER = re.compile(
    r"(?:^|(?<=\s))(\d{1,2})[ \t]*[.)]\s*(?=[A-Z(\[\"'‘“])"
    r"|^[ \t]*(?:Q\.?[ \t]*)?(\d{1,2})(?:[ \t]*[.)](?!\d)|[ \t]+(?=[A-Z][a-z]))",
    re.MULTILINE,
)
FOOTER = re.compile(
    r"^.*(?:P\.\s?T\.\s?O|\bPTO\b|\bpage\s*\d+\s*of\b|\|\s*P\s?a\s?g\s?e).*$",
    re.MULTILINE | re.IGNORECASE,
)
CODE = re.compile(r"^\W*\d+/[\d/]+\W*$", re.MULTILINE)  # like 31/1/1, on every page
# what comes after the last question of a section
HEADING = re.compile(
    r"^\W*(?:section\W*[A-F]\b|(?:for\s+)?(?:Q\.|questions?)\s*(?:numbers?|nos?\b)?\W*\d).*",
    re.MULTILINE | re.IGNORECASE | re.DOTALL,
)

# board papers are in two languages and the model only knows english. ocr turns hindi into
# random letters, so look for words that every english page has
COMMON = {
    "the", "of", "and", "to", "in", "is", "are", "which", "what", "if", "for", "by", "from",
    "with", "on", "that", "this", "following", "find", "write", "your", "an", "be", "as",
    "has", "have", "at", "was", "it", "or",
}

FEWEST = 5  # numbered questions, for it to count as a paper
SHORTEST = 15  # letters, less is a question that's only a picture
LONGEST = 1200  # the model doesn't read further than this

# from comparing pairs in 240 board papers. from 0.95 it's the same question, maybe with other
# numbers. from 0.85 most are the same kind of question
SAME = 0.95
SIMILAR = 0.85
# a few words are never that close to a whole question, so go by the best one. questions about
# things that aren't in any paper mostly stayed under 0.72
MARGIN = 0.10
LOWEST = 0.72
# for other files on the topic. what came up below this had nothing to do with the question
COVERED = 0.70
CLOSE = 0.08


def is_english(text):
    words = re.findall(r"[a-z]+", text.lower())
    return sum(w in COMMON for w in words) > max(1, 0.09 * len(words))


def clean(text):
    return CODE.sub("", FOOTER.sub("", text))


def find_numbers(pages, anywhere=False):
    """The (number, page, start, end) of each question number.

    There are other numbers too, in lists and instructions. The questions are the longest run
    that counts up, with room for a few that couldn't be read.
    """
    runs = {}
    gaps = range(1, 2 if anywhere else 6)
    for n, text in enumerate(pages):
        for match in NUMBER.finditer(text):
            if HEADING.match(text[match.end() :][:80]):
                continue  # the instructions, "3. Section A has questions 1 to 20"
            number = int(match[1] or match[2])
            before = max((runs.get(number - d, []) for d in gaps), key=len)
            if before or anywhere or 1 <= number <= 3:
                run = [*before, (number, n, match.start(), match.end())]
                # the later one if they're the same, instructions come first
                if len(run) >= len(runs.get(number, [])):
                    runs[number] = run
    return max(runs.values(), key=len, default=[])


def cut_out(pages, run):
    """The text of each question, up to where the next one starts."""
    ends = [(n, start) for _, n, start, _ in run[1:]] + [(len(pages) - 1, None)]
    for (_, n, _, start), (last, end) in zip(run, ends, strict=True):
        if n == last:
            text = pages[n][start:end]
        else:
            text = "\n".join([pages[n][start:], *pages[n + 1 : last], pages[last][:end]])
        yield " ".join(HEADING.sub("", text).split())[:LONGEST]


def split_questions(pages):
    """Takes (id, text) of each page, gives (id, number, text) of each question."""
    pages = [(page, clean(text)) for page, text in pages if is_english(text)]
    texts = [text for _, text in pages]
    run = find_numbers(texts)
    if len(run) < FEWEST:
        return []
    return [
        (pages[n][0], number, text)
        for (number, n, _, _), text in zip(run, cut_out(texts, run), strict=True)
        if len(text) >= SHORTEST
    ]


def questions_in(text):
    """The questions in a photo, longest first. The others are often cut off at the edges."""
    text = clean(text)
    run = find_numbers([text], anywhere=True)
    # text and then a 1 is a question with a list in it
    if run and run[0][0] == 1 and len(text[: run[0][2]].strip()) >= SHORTEST:
        run = []
    found = [q for q in cut_out([text], run) if len(q) >= SHORTEST] if run else []
    whole = " ".join(text.split())[:LONGEST]
    return sorted(found, key=len, reverse=True) or ([whole] if whole else [])


def read_photo(reader, data):
    """Takes the bytes of a picture, returns the questions in it."""
    image = open_image(data, 1500)
    text, sideways = reader.look(image)
    if sideways:
        image = image.rotate(90, expand=True)
        text = reader.read(image)
    if real_words(text) < 5:
        # upside down text comes out as random letters
        text = max(text, reader.read(image.rotate(180)), key=long_words)
    return questions_in(text)


def real_words(text):
    # random letters do make words like "an" and "it"
    return sum(len(w) > 2 and w in COMMON for w in re.findall(r"[a-z]+", text.lower()))


def long_words(text):
    return len(re.findall(r"[A-Za-z]{5,}", text))


def add_questions(store, load_model, progress=None):
    """For papers that aren't split into questions yet."""
    model = None
    for n, (path, pages) in enumerate(store.without_questions(PAPER), start=1):
        questions = split_questions(pages)
        if not questions:
            continue
        if progress:
            progress(n, path)
        model = model or load_model()
        vectors = model.embed([text for _, _, text in questions])
        store.save_questions(
            (*question, vector.astype("float16").tobytes())
            for question, vector in zip(questions, vectors, strict=True)
        )


def year_of(path):
    match = re.search(r"(?<!\d)20\d\d(?!\d)", Path(path).stem)
    return match and int(match[0])


def asked(store, model, query, limit=20):
    """Questions like this one, closest first, each with every paper it was in."""
    import numpy as np

    rows = store.questions()
    if not rows or not query.strip():
        return []
    matrix = np.frombuffer(b"".join(r["vector"] for r in rows), dtype=np.float16)
    matrix = matrix.reshape(len(rows), -1).astype(np.float32)
    scores = matrix @ model.embed([" ".join(query.split())[:LONGEST]])[0]

    lowest = min(SIMILAR, max(LOWEST, scores.max() - MARGIN))
    free = scores >= lowest
    groups = []
    for i in np.argsort(-scores):
        if len(groups) == limit or scores[i] < lowest:
            break
        if not free[i]:
            continue
        same = np.flatnonzero(free & (matrix @ matrix[i] >= SAME))
        free[same] = free[i] = False
        papers = [
            {
                "path": rows[j]["path"], "number": rows[j]["number"], "page": rows[j]["page"],
                "line": rows[j]["line"], "year": year_of(rows[j]["path"]),
            }
            for j in {int(i), *map(int, same)}
        ]
        papers.sort(key=lambda p: (-(p["year"] or 0), p["path"], p["number"]))
        groups.append({"text": rows[i]["text"], "score": float(scores[i]), "papers": papers})
    return groups


def paper_files(store):
    """Also the ones that couldn't be split, or they'd look like your notes."""
    split = {row["path"] for row in store.questions()}
    return split | {str(path) for path, _ in store.without_questions(PAPER)}


def covered(store, model, query, limit=4):
    """Other files that are about it, like notes and books."""
    exams = paper_files(store)
    # the papers themselves are usually closest, so don't stop early
    files = search_meaning(store, model, query, limit=len(exams) + 50, per_file=3)
    files = [f for f in files if f["path"] not in exams][:limit]
    files = [f for f in files if f["hits"][0]["score"] >= COVERED]
    files = [f for f in files if f["hits"][0]["score"] >= files[0]["hits"][0]["score"] - CLOSE]
    add_previews(store, model, query, files)
    return files
