import hashlib
import os
from collections import Counter
from pathlib import Path

TEXT = {".txt", ".md", ".rst", ".py", ".js", ".ts", ".c", ".cpp", ".h", ".java", ".json", ".csv"}
SKIP = {".git", ".venv", "venv", "node_modules", "__pycache__"}
CHUNK_LINES = 20


def find_files(root):
    for folder, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP]
        for name in names:
            path = Path(folder, name)
            if path.suffix.lower() in TEXT:
                yield path


def split(text):
    lines = text.splitlines()
    for i in range(0, len(lines), CHUNK_LINES):
        chunk = "\n".join(lines[i : i + CHUNK_LINES])
        if chunk.strip():
            yield i + 1, chunk


def sync(store, root):
    root = Path(root).resolve()
    # without this a typo or an unplugged drive looks like "everything was deleted"
    if not root.is_dir():
        raise NotADirectoryError(root)

    known = store.files()
    count = Counter()

    for path in find_files(root):
        key = str(path)
        old = known.get(key)
        try:
            stat = path.stat()
            if old and (old["mtime"], old["size"]) == (stat.st_mtime_ns, stat.st_size):
                count["unchanged"] += 1
                continue
            data = path.read_bytes()
        except OSError:
            # locked or gone, the next sync will try again
            count["failed"] += 1
            continue

        digest = hashlib.sha256(data).hexdigest()
        if old and old["hash"] == digest:
            store.touch(key, stat.st_mtime_ns, stat.st_size)
            count["unchanged"] += 1
            continue

        text = data.decode("utf-8", errors="replace")
        store.save(key, stat.st_mtime_ns, stat.st_size, digest, split(text))
        count["updated" if old else "added"] += 1

    for key in known:
        if Path(key).is_relative_to(root) and not os.path.exists(key):
            store.remove(key)
            count["removed"] += 1

    return count
