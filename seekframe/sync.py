import hashlib
import os
from collections import Counter
from pathlib import Path

from .extract import SUPPORTED, Unreadable, extract

SKIP = {".git", ".venv", "venv", "node_modules", "__pycache__"}


def find_files(root):
    for folder, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP]
        for name in names:
            path = Path(folder, name)
            if path.suffix.lower() in SUPPORTED:
                yield path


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

        try:
            chunks = extract(path.suffix.lower(), data)
        except Unreadable:
            # whatever we had for it is out of date now
            store.remove(key)
            count["unreadable"] += 1
            continue

        store.save(key, stat.st_mtime_ns, stat.st_size, digest, chunks)
        if path.suffix.lower() == ".pdf" and not chunks:
            # most likely a scan, needs ocr
            count["without text"] += 1
        count["updated" if old else "added"] += 1

    for key in known:
        if Path(key).is_relative_to(root) and not os.path.exists(key):
            store.remove(key)
            count["removed"] += 1

    return count
