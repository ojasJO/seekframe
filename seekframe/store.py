import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS files (
    id INTEGER PRIMARY KEY,
    path TEXT UNIQUE NOT NULL,
    mtime INTEGER NOT NULL,
    size INTEGER NOT NULL,
    hash TEXT NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks USING fts5(
    text, file_id UNINDEXED, line UNINDEXED
);
"""


class Store:
    def __init__(self, path):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def close(self):
        self.db.close()

    def files(self):
        return {r["path"]: r for r in self.db.execute("SELECT * FROM files")}

    def touch(self, path, mtime, size):
        with self.db:
            self.db.execute(
                "UPDATE files SET mtime = ?, size = ? WHERE path = ?", (mtime, size, path)
            )

    def save(self, path, mtime, size, digest, chunks):
        # one transaction, so a crash can't leave half a file in the index
        with self.db:
            self._delete(path)
            cur = self.db.execute(
                "INSERT INTO files (path, mtime, size, hash) VALUES (?, ?, ?, ?)",
                (path, mtime, size, digest),
            )
            self.db.executemany(
                "INSERT INTO chunks (text, file_id, line) VALUES (?, ?, ?)",
                [(text, cur.lastrowid, line) for line, text in chunks],
            )

    def remove(self, path):
        with self.db:
            self._delete(path)

    def _delete(self, path):
        self.db.execute(
            "DELETE FROM chunks WHERE file_id = (SELECT id FROM files WHERE path = ?)", (path,)
        )
        self.db.execute("DELETE FROM files WHERE path = ?", (path,))

    def search(self, query, limit=10):
        # quote each word, otherwise things like c++ or a stray " are fts5 syntax errors
        words = ['"' + w.replace('"', '""') + '"' for w in query.split()]
        if not words:
            return []
        return self.db.execute(
            """
            SELECT files.path, chunks.line,
                   snippet(chunks, 0, '[', ']', '...', 16) AS preview
            FROM chunks JOIN files ON files.id = chunks.file_id
            WHERE chunks MATCH ? ORDER BY bm25(chunks) LIMIT ?
            """,
            (" ".join(words), limit),
        ).fetchall()
