import sqlite3
from pathlib import Path

# bump this when the tables or the clip model change, old indexes get rebuilt on the next sync
VERSION = 6

# put around the matching words in a preview, whoever shows it swaps them for something nicer
MARK = ("\x02", "\x03")

SCHEMA = """
CREATE TABLE IF NOT EXISTS files (
    id INTEGER PRIMARY KEY,
    path TEXT UNIQUE NOT NULL,
    mtime INTEGER NOT NULL,
    size INTEGER NOT NULL,
    hash TEXT NOT NULL,
    unread INTEGER NOT NULL  -- 1 if it needs ocr or speech and that wasn't installed
);
-- page is a number, or words for files without pages. line is added to the end of those
CREATE VIRTUAL TABLE IF NOT EXISTS chunks USING fts5(
    text, file_id UNINDEXED, page UNINDEXED, line UNINDEXED, second UNINDEXED
);
CREATE TABLE IF NOT EXISTS vectors (
    file_id INTEGER NOT NULL,
    second REAL,
    vector BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS vectors_file ON vectors (file_id);
CREATE TABLE IF NOT EXISTS passages (
    chunk_id INTEGER NOT NULL,
    start INTEGER NOT NULL,
    vector BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS passages_chunk ON passages (chunk_id);
CREATE TABLE IF NOT EXISTS questions (
    chunk_id INTEGER NOT NULL,
    number INTEGER NOT NULL,
    text TEXT NOT NULL,
    vector BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS questions_chunk ON questions (chunk_id);
"""


def first_chunk(file_id):
    # fts5 tables can't have an index on file_id, so finding a file's chunks means reading
    # all of them. with a range of rowids per file there's nothing to look for
    return file_id << 32


class Store:
    def __init__(self, path):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        if self.db.execute("PRAGMA user_version").fetchone()[0] != VERSION:
            for table in ("files", "chunks", "vectors", "passages", "questions"):
                self.db.execute(f"DROP TABLE IF EXISTS {table}")
            self.db.execute(f"PRAGMA user_version = {VERSION}")
        self.db.executescript(SCHEMA)
        # every word in the index. it's only a view on the search table, nothing gets stored
        self.db.execute("CREATE VIRTUAL TABLE temp.words USING fts5vocab(main, chunks, row)")

    def close(self):
        self.db.close()

    def files(self):
        return {r["path"]: r for r in self.db.execute("SELECT * FROM files")}

    def is_empty(self):
        return self.db.execute("SELECT 1 FROM files LIMIT 1").fetchone() is None

    def id_of(self, path):
        row = self.db.execute("SELECT id FROM files WHERE path = ?", (path,)).fetchone()
        return row and row["id"]

    def path_of(self, file_id):
        row = self.db.execute("SELECT path FROM files WHERE id = ?", (file_id,)).fetchone()
        return row and row["path"]

    def touch(self, path, mtime, size):
        with self.db:
            self.db.execute(
                "UPDATE files SET mtime = ?, size = ? WHERE path = ?", (mtime, size, path)
            )

    def save(self, path, mtime, size, digest, chunks=(), vectors=(), speech=(), unread=False):
        # one transaction, so a crash can't leave half a file in the index
        with self.db:
            self._delete(path)
            cur = self.db.execute(
                "INSERT INTO files (path, mtime, size, hash, unread) VALUES (?, ?, ?, ?, ?)",
                (path, mtime, size, digest, unread),
            )
            # the name is searchable too, it has no page or line
            rows = [(None, None, None, Path(path).stem)]
            rows += [(page, line, None, text) for page, line, text in chunks]
            rows += [(None, None, second, text) for second, text in speech]
            self.db.executemany(
                "INSERT INTO chunks (rowid, text, file_id, page, line, second) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                [
                    (first_chunk(cur.lastrowid) + n, text, cur.lastrowid, page, line, second)
                    for n, (page, line, second, text) in enumerate(rows)
                ],
            )
            self.db.executemany(
                "INSERT INTO vectors VALUES (?, ?, ?)",
                [(cur.lastrowid, second, vector) for second, vector in vectors],
            )

    def remove(self, path):
        with self.db:
            self._delete(path)

    def _delete(self, path):
        file_id = self.id_of(path)
        if file_id is None:
            return
        chunks = (first_chunk(file_id), first_chunk(file_id + 1))
        self.db.execute("DELETE FROM chunks WHERE rowid >= ? AND rowid < ?", chunks)
        self.db.execute("DELETE FROM passages WHERE chunk_id >= ? AND chunk_id < ?", chunks)
        self.db.execute("DELETE FROM questions WHERE chunk_id >= ? AND chunk_id < ?", chunks)
        self.db.execute("DELETE FROM vectors WHERE file_id = ?", (file_id,))
        self.db.execute("DELETE FROM files WHERE id = ?", (file_id,))

    def has_vectors(self):
        return self.db.execute("SELECT 1 FROM vectors LIMIT 1").fetchone() is not None

    def vectors(self):
        return self.db.execute(
            "SELECT files.path, second, vector FROM vectors JOIN files ON files.id = file_id"
        ).fetchall()

    def without_meaning(self):
        """Files that have text but no passages: their path and the (id, text) of each chunk."""
        files = self.db.execute(
            "SELECT id, path FROM files WHERE NOT EXISTS (SELECT 1 FROM passages "
            "WHERE chunk_id >= id << 32 AND chunk_id < (id + 1) << 32)"
        ).fetchall()
        for file_id, path in files:
            chunks = self._text_of(file_id)
            if chunks:
                yield Path(path), chunks

    def _text_of(self, file_id, limit=-1):
        # the first one is just the name
        return self.db.execute(
            "SELECT rowid, text FROM chunks WHERE rowid > ? AND rowid < ? ORDER BY rowid LIMIT ?",
            (first_chunk(file_id), first_chunk(file_id + 1), limit),
        ).fetchall()

    def about(self, path):
        """The id and hash of a file, and how many letters are in it."""
        file_id, digest = self.db.execute(
            "SELECT id, hash FROM files WHERE path = ?", (path,)
        ).fetchone()
        chunks = (first_chunk(file_id), first_chunk(file_id + 1))
        length = self.db.execute(
            "SELECT total(length(text)) FROM chunks WHERE rowid > ? AND rowid < ?", chunks
        ).fetchone()[0]
        return file_id, digest, length

    def text(self, file_id):
        return "\n".join(text for _, text in self._text_of(file_id))

    def save_meaning(self, passages):
        with self.db:
            self.db.executemany("INSERT INTO passages VALUES (?, ?, ?)", passages)

    def has_meaning(self):
        return self.db.execute("SELECT 1 FROM passages LIMIT 1").fetchone() is not None

    def meaning(self):
        return self.db.execute("SELECT chunk_id, start, vector FROM passages").fetchall()

    def without_questions(self, first_page):
        """Files that aren't split into questions, if one of the first pages matches."""
        files = self.db.execute(
            "SELECT id, path FROM files WHERE NOT EXISTS (SELECT 1 FROM questions "
            "WHERE chunk_id >= id << 32 AND chunk_id < (id + 1) << 32)"
        ).fetchall()
        for file_id, path in files:
            if any(first_page.search(text) for _, text in self._text_of(file_id, 3)):
                yield Path(path), self._text_of(file_id)

    def save_questions(self, questions):
        with self.db:
            self.db.executemany("INSERT INTO questions VALUES (?, ?, ?, ?)", questions)

    def has_questions(self):
        return self.db.execute("SELECT 1 FROM questions LIMIT 1").fetchone() is not None

    def questions(self):
        return self.db.execute(
            "SELECT number, questions.text, vector, path, page, line FROM questions "
            "JOIN chunks ON chunks.rowid = chunk_id JOIN files ON files.id = chunk_id >> 32"
        ).fetchall()

    def chunk(self, chunk_id):
        return self.db.execute("SELECT * FROM chunks WHERE rowid = ?", (chunk_id,)).fetchone()

    def has_word(self, word):
        return self.db.execute(
            "SELECT 1 FROM chunks WHERE chunks MATCH ? LIMIT 1", (f'"{word}"',)
        ).fetchone() is not None

    def words(self, letter, shortest, longest):
        """Words that start with a letter, and how many chunks they're in."""
        return self.db.execute(
            "SELECT term, doc FROM temp.words "
            "WHERE term >= ? AND term < ? AND length(term) BETWEEN ? AND ?",
            (letter, chr(ord(letter) + 1), shortest, longest),
        )

    def search(self, query, limit=10, per_file=3):
        """Best files first, each with its best few matches."""
        # quote each word, otherwise things like c++ or a stray " are fts5 syntax errors
        words = " ".join('"' + w.replace('"', '""') + '"' for w in query.split())
        if not words:
            return []

        files = {}
        rows = self.db.execute(
            """
            SELECT chunks.rowid AS id, files.path, chunks.page, chunks.line, chunks.second
            FROM chunks JOIN files ON files.id = chunks.file_id
            WHERE chunks MATCH ? ORDER BY bm25(chunks)
            """,
            (words,),
        )
        # rows come best first, so a file ranks by its best match
        for row in rows:
            file = files.setdefault(row["path"], {"path": row["path"], "total": 0, "hits": []})
            file["total"] += 1
            if len(file["hits"]) < per_file:
                file["hits"].append(dict(row))

        results = list(files.values())[:limit]
        for file in results:
            for hit in file["hits"]:
                hit["preview"] = self._preview(words, hit["id"])
                if hit["line"]:
                    hit["line"] += self._lines_down(words, hit["id"], hit["preview"])
        return results

    def _preview(self, words, chunk_id):
        # separate query because making previews for every match is slow
        return self.db.execute(
            "SELECT snippet(chunks, 0, ?, ?, '...', 16) FROM chunks "
            "WHERE chunks MATCH ? AND rowid = ?",
            (*MARK, words, chunk_id),
        ).fetchone()[0]

    def _lines_down(self, words, chunk_id, preview):
        """How far into the chunk the first marked word of the preview is."""
        text = self.db.execute(
            "SELECT highlight(chunks, 0, ?, ?) FROM chunks WHERE chunks MATCH ? AND rowid = ?",
            (*MARK, words, chunk_id),
        ).fetchone()[0]
        marked = preview[preview.index(MARK[0]) : preview.rindex(MARK[1])]
        return text[: text.index(marked)].count("\n")
