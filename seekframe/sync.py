import hashlib
import os
from collections import Counter
from pathlib import Path

from . import images
from .extract import SUPPORTED, Unreadable, extract

SKIP = {".git", ".venv", "venv", "node_modules", "__pycache__"}


def find_files(root):
    for folder, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP]
        for name in names:
            path = Path(folder, name)
            if path.suffix.lower() in SUPPORTED | images.IMAGES:
                yield path


def sync(store, root, load_clip=None):
    root = Path(root).resolve()
    # without this a typo or an unplugged drive looks like "everything was deleted"
    if not root.is_dir():
        raise NotADirectoryError(root)

    if load_clip is None and images.available():
        load_clip = images.Clip
    clip = None
    waiting = []  # images go through the gpu in batches

    known = store.files()
    count = Counter()

    def save_images():
        vectors = clip.embed_images([prepared for _, prepared in waiting])
        for (file, _), vector in zip(waiting, vectors, strict=True):
            store.save(*file, vector=vector.tobytes())
            count["updated" if file[0] in known else "added"] += 1
        waiting.clear()

    for path in find_files(root):
        key = str(path)
        suffix = path.suffix.lower()
        old = known.get(key)
        if suffix in images.IMAGES and load_clip is None:
            count["images skipped"] += 1
            continue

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

        file = (key, stat.st_mtime_ns, stat.st_size, digest)
        try:
            if suffix in images.IMAGES:
                clip = clip or load_clip()
                waiting.append((file, clip.prepare(data)))
                if len(waiting) == images.BATCH:
                    save_images()
                continue
            chunks = extract(suffix, data)
        except Unreadable:
            # whatever we had for it is out of date now
            store.remove(key)
            count["unreadable"] += 1
            continue

        store.save(*file, chunks)
        if suffix == ".pdf" and not chunks:
            # most likely a scan, needs ocr
            count["without text"] += 1
        count["updated" if old else "added"] += 1

    if waiting:
        save_images()

    for key in known:
        if Path(key).is_relative_to(root) and not os.path.exists(key):
            store.remove(key)
            count["removed"] += 1

    return count
