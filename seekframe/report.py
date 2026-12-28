import re
from collections import defaultdict
from pathlib import Path

from .meaning import QUESTION
from .papers import SAME, SHORTEST, SIMILAR, paper_files, year_of

# "choose the correct option" and "match column i with column ii" made questions look alike that
# weren't about the same thing. so before comparing them, take out every 4 words in a row that
# are in at least this many different questions
WORDS = 4
SHARE = 0.01
FEWEST = 5

# "answer any four of these questions" has a few unrelated ones in it, and the others are
# instructions that got split as a question
SKIP = re.compile(
    r"\bany\W+(?:\w+\W+){1,6}?(?:questions|tasks)|answer type questions|question paper", re.IGNORECASE
)

# for saying that another file is about it. at 0.70, a quarter of the science questions had
# something "close" in books about logic puzzles. at 0.75 it was 1 out of 106
NOTED = 0.75


def folders(store):
    """Folders with papers from more than one year."""
    years = defaultdict(set)
    for path in {row["path"] for row in store.questions()}:
        if year_of(path):
            years[Path(path).parent].add(year_of(path))
    return sorted(folder for folder, found in years.items() if len(found) > 1)


def pick(options, name):
    """The folder with this name, or this whole path. None if it isn't clear which."""
    name = name.strip().lower()
    found = [f for f in options if name in (f.name.lower(), str(f).lower())]
    return found[0] if len(found) == 1 else None


def group_same(matrix):
    """The number of the first question that's the same, for each question."""
    import numpy as np

    first = np.full(len(matrix), -1)
    for i in range(len(matrix)):
        if first[i] < 0:
            first[(first < 0) & (matrix @ matrix[i] >= SAME)] = i
            first[i] = i
    return first


def without_format(texts, first):
    """Leaves out the phrases that lots of different questions have."""
    words = [list(re.finditer("[a-z]+", text.lower())) for text in texts]
    phrases = [
        [" ".join(w[0] for w in found[i : i + WORDS]) for i in range(len(found) - WORDS + 1)]
        for found in words
    ]
    used = defaultdict(set)
    for same, found in zip(first, phrases, strict=True):
        for phrase in found:
            used[phrase].add(same)
    most = max(FEWEST, SHARE * len(set(first)))

    kept = []
    for text, found, phrase in zip(texts, words, phrases, strict=True):
        drop = {i + n for i, p in enumerate(phrase) if len(used[p]) >= most for n in range(WORDS)}
        # from the back, so the positions stay right
        for i in sorted(drop, reverse=True):
            text = text[: found[i].start()] + text[found[i].end() :]
        kept.append(" ".join(text.split()))
    return kept


def repeats(store, model, folder):
    """Kinds of questions that came up in more than one year, the most years first."""
    import numpy as np

    rows = [r for r in store.questions() if year_of(r["path"])]
    rows = [r for r in rows if Path(r["path"]).is_relative_to(folder)]
    rows = [r for r in rows if not SKIP.search(r["text"][:80])]
    if not rows:
        return []
    first = group_same(as_matrix(r["vector"] for r in rows))
    texts = without_format([r["text"] for r in rows], first)
    # from here on it's only about the different ones
    different = [i for i in sorted(set(first)) if len(texts[i]) >= SHORTEST]
    if not different:
        return []
    vectors = model.embed([texts[i] for i in different])
    likeness = vectors @ vectors.T

    years = sorted({year_of(r["path"]) for r in rows}, reverse=True)
    papers = {i: defaultdict(list) for i in different}
    for row, i in zip(rows, first, strict=True):
        if i in papers:
            papers[i][year_of(row["path"])].append(row)
    asked = np.array([[y in papers[i] for y in years] for i in different], dtype=np.float32)

    # take the question with something like it in the most years, then the same with the rest.
    # sets of one exam share questions, so papers aren't counted
    close = (likeness >= SIMILAR).astype(np.float32)
    np.fill_diagonal(close, 1)
    kinds = []
    while True:
        count = (close @ asked > 0).sum(axis=1)
        best = np.lexsort((close.sum(axis=1), count))[-1]
        if count[best] < 2:
            break
        members = np.flatnonzero(close[best])
        close[members] = close[:, members] = 0
        members = members[np.argsort(-likeness[best][members])]
        examples = []
        for year in years:
            row = next((papers[different[m]][year][0] for m in members if year in papers[different[m]]), None)
            if row:
                place = {k: row[k] for k in ("text", "path", "number", "page", "line")}
                examples.append({"year": year, **place})
        kinds.append({"questions": len(members), "examples": examples, "text": rows[different[best]]["text"]})
    add_files(store, model, kinds)
    return kinds


def add_files(store, model, kinds):
    """The closest place in the other files, or None if nothing is close."""
    import numpy as np

    exams = {store.id_of(path) for path in paper_files(store)}
    rows = [r for r in store.meaning() if r["chunk_id"] >> 32 not in exams]
    for kind in kinds:
        kind["file"] = None
    if not rows or not kinds:
        return
    scores = model.embed([QUESTION + kind["text"] for kind in kinds]) @ as_matrix(r["vector"] for r in rows).T
    for kind, i, score in zip(kinds, np.argmax(scores, axis=1), scores.max(axis=1), strict=True):
        if score >= NOTED:
            chunk = store.chunk(rows[i]["chunk_id"])
            kind["file"] = {k: chunk[k] for k in ("page", "line", "second")}
            kind["file"]["path"] = store.path_of(chunk["file_id"])


def as_matrix(vectors):
    import numpy as np

    vectors = list(vectors)
    matrix = np.frombuffer(b"".join(vectors), dtype=np.float16)
    return matrix.reshape(len(vectors), -1).astype(np.float32)
