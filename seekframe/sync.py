import hashlib
import os
from collections import Counter
from pathlib import Path

from . import images, video
from .extract import SUPPORTED, Unreadable, extract

SKIP = {".git", ".venv", "venv", "node_modules", "__pycache__"}


def find_files(root):
    for folder, dirs, names in os.walk(root):
        if any(d.endswith(".dist-info") for d in dirs):
            # installed python packages, not something you wrote
            dirs.clear()
            continue
        dirs[:] = [d for d in dirs if d not in SKIP]
        for name in names:
            path = Path(folder, name)
            if path.suffix.lower() in SUPPORTED | images.IMAGES | video.VIDEOS:
                yield path


def embed_video(clip, path):
    vectors = []
    seconds = []
    waiting = []

    def flush():
        vectors.extend(v.tobytes() for v in clip.embed_images(waiting))
        waiting.clear()

    for second, frame in video.frames(path):
        seconds.append(second)
        waiting.append(clip.prepare_frame(frame))
        if len(waiting) == images.BATCH:
            flush()
    if waiting:
        flush()
    if not vectors:
        raise Unreadable(path)
    return list(zip(seconds, vectors, strict=True))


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
    found = set()
    count = Counter()

    def save_images():
        vectors = clip.embed_images([prepared for _, prepared in waiting])
        for (file, _), vector in zip(waiting, vectors, strict=True):
            store.save(*file, vectors=[(None, vector.tobytes())])
            count["updated" if file[0] in known else "added"] += 1
        waiting.clear()

    for path in find_files(root):
        key = str(path)
        found.add(key)
        suffix = path.suffix.lower()
        old = known.get(key)
        if suffix in images.IMAGES and load_clip is None:
            count["images skipped"] += 1
            continue
        if suffix in video.VIDEOS and (load_clip is None or not video.available()):
            count["videos skipped"] += 1
            continue

        try:
            stat = path.stat()
            if old and (old["mtime"], old["size"]) == (stat.st_mtime_ns, stat.st_size):
                count["unchanged"] += 1
                continue
            if suffix in video.VIDEOS:
                # can be bigger than memory, so hash it in pieces and let opencv read it
                with open(path, "rb") as f:
                    digest = hashlib.file_digest(f, "sha256").hexdigest()
            else:
                data = path.read_bytes()
                digest = hashlib.sha256(data).hexdigest()
        except OSError:
            # locked or gone, the next sync will try again
            count["failed"] += 1
            continue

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
            if suffix in video.VIDEOS:
                clip = clip or load_clip()
                store.save(*file, vectors=embed_video(clip, path))
                count["updated" if old else "added"] += 1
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
        if key not in found and Path(key).is_relative_to(root):
            store.remove(key)
            count["removed"] += 1

    return count
