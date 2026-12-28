import re
from itertools import islice

from .images import IMAGES
from .speech import SOUNDS
from .video import VIDEOS

# how much of the wording has to be the same. sets of one exam share up to 0.87 of it, and those
# have different questions
ALIKE = 0.9

# comparing whole books takes too long, so above this many letters it has to be the same file
LONG = 1_000_000

# with fewer phrases than this it's easy to look the same by accident
SHORT = 20


def group(store, files, limit):
    """The best files, without the ones nearly the same as a better one. Those are its copies."""
    kept, seen = [], []
    for file in files:
        this = File(store, file["path"])
        first = next((n for n, other in enumerate(seen) if this.same(other)), None)
        if first is not None:
            kept[first]["copies"].append(file["path"])
        elif len(kept) < limit:
            kept.append({**file, "copies": []})
            seen.append(this)
    return kept


class File:
    def __init__(self, store, path):
        self.store = store
        self.id, self.hash, self.length = store.about(path)
        # two photos can have the same words in them and still be different photos
        self.only_words = not path.lower().endswith(tuple(IMAGES | VIDEOS | SOUNDS))
        self._phrases = None

    def phrases(self):
        if self._phrases is None:
            words = re.findall(r"\w+", self.store.text(self.id).lower())
            self._phrases = set(zip(words, words[1:], words[2:], strict=False))
        return self._phrases

    def same(self, other):
        if self.hash == other.hash:
            return True
        short, long = sorted((self.length, other.length))
        # most files are ruled out by their length, without reading them
        if not (self.only_words and other.only_words) or long > LONG or short < 0.8 * long:
            return False
        a, b = self.phrases(), other.phrases()
        # a few of them are enough to see that most files aren't alike
        some = list(islice(a, 200))
        if sum(phrase in b for phrase in some) < 0.75 * len(some):
            return False
        both = len(a & b)
        return both >= SHORT and both >= ALIKE * (len(a) + len(b) - both)
