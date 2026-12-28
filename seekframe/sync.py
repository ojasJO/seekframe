import hashlib
import os
from collections import Counter
from functools import cache
from pathlib import Path

from . import images, meaning, ocr, papers, speech, video
from .extract import SUPPORTED, TEXT, Unreadable, extract, read_scans, split

SOUND = video.VIDEOS | speech.SOUNDS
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
            # office keeps a ~$ file next to one that's open
            if path.suffix.lower() in SUPPORTED | images.IMAGES | SOUND and name[:2] != "~$":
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


def sync(
    store,
    root,
    load_clip=None,
    load_reader=None,
    load_listener=None,
    load_meaning=None,
    progress=None,
):
    root = Path(root).resolve()
    # without this a typo or an unplugged drive looks like "everything was deleted"
    if not root.is_dir():
        raise NotADirectoryError(root)

    if load_clip is None and images.available():
        load_clip = images.Clip
    if load_reader is None and ocr.available():
        load_reader = ocr.Reader
    if load_listener is None and speech.available():
        load_listener = speech.Listener
    if load_meaning is None and meaning.available():
        load_meaning = meaning.Meaning
    clip = None
    reader = None
    listener = None
    waiting = []  # images go through the gpu in batches

    known = store.files()
    found = set()
    count = Counter()

    def save_images():
        vectors = clip.embed_images([prepared for _, prepared, _ in waiting])
        for (file, _, chunks), vector in zip(waiting, vectors, strict=True):
            store.save(*file, chunks, [(None, vector.tobytes())], unread=load_reader is None)
            count["updated" if file[0] in known else "added"] += 1
        waiting.clear()

    for path in find_files(root):
        key = str(path)
        found.add(key)
        if progress:
            progress(len(found), path)
        suffix = path.suffix.lower()
        old = known.get(key)
        # ocr or speech was installed after this one was synced
        again = old and old["unread"] and (load_listener if suffix in SOUND else load_reader)
        if suffix in images.IMAGES and load_clip is None:
            count["images skipped"] += 1
            continue
        if suffix in video.VIDEOS and (load_clip is None or not video.available()):
            count["videos skipped"] += 1
            continue

        try:
            stat = path.stat()
            same = old and (old["mtime"], old["size"]) == (stat.st_mtime_ns, stat.st_size)
            if same and not again:
                count["unchanged"] += 1
                continue
            if suffix in SOUND:
                # can be bigger than memory, so hash it in pieces and let the libraries read it
                with open(path, "rb") as f:
                    digest = hashlib.file_digest(f, "sha256").hexdigest()
            else:
                data = path.read_bytes()
                digest = hashlib.sha256(data).hexdigest()
        except OSError:
            # locked or gone, the next sync will try again
            count["failed"] += 1
            continue

        if old and old["hash"] == digest and not again:
            store.touch(key, stat.st_mtime_ns, stat.st_size)
            count["unchanged"] += 1
            continue

        file = (key, stat.st_mtime_ns, stat.st_size, digest)
        try:
            if suffix in images.IMAGES:
                clip = clip or load_clip()
                prepared = clip.prepare(data)
                chunks = []
                if load_reader:
                    reader = reader or load_reader()
                    chunks = split(reader.read(images.open_image(data, 1500)))
                waiting.append((file, prepared, chunks))
                if len(waiting) == images.BATCH:
                    save_images()
                continue
            if suffix in SOUND:
                vectors = []
                if suffix in video.VIDEOS:
                    clip = clip or load_clip()
                    vectors = embed_video(clip, path)
                said = []
                if load_listener:
                    listener = listener or load_listener()
                    said = listener.listen(path)
                store.save(*file, vectors=vectors, speech=said, unread=load_listener is None)
                count["updated" if old else "added"] += 1
                continue
            chunks, blank = extract(suffix, data)
            if blank and load_reader:
                reader = reader or load_reader()
                chunks += read_scans(data, blank, reader)
        except Unreadable:
            # whatever we had for it is out of date now
            store.remove(key)
            count["unreadable"] += 1
            continue

        store.save(*file, chunks, unread=bool(blank) and load_reader is None)
        if suffix not in TEXT and not chunks:
            count["without text"] += 1
        count["updated" if old else "added"] += 1

    if waiting:
        save_images()

    for key in known:
        if key not in found and Path(key).is_relative_to(root):
            store.remove(key)
            count["removed"] += 1

    # works from the text in the index, so the files don't have to be read again for it
    if load_meaning:
        load_meaning = cache(load_meaning)  # both use the same model
        meaning.add_meaning(store, load_meaning, progress)
        papers.add_questions(store, load_meaning, progress)
    return count
