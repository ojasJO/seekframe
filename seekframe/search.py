from .images import MARGIN, search_images
from .typos import fix

# measured on a small set of photos: things that were there scored 0.22 and up,
# things that weren't stayed under 0.20
LOWEST = 0.22

# the usual constant for reciprocal rank fusion, stops first place from counting for too much
K = 60

# a picture this close is usually right. below it, every 0.01 costs one place, otherwise
# a vague match ends up above files that have the exact words. picked by trying about 100
# searches: more than one place started to hide good photos
GOOD = 0.30

# places lost by text that was only found by fixing the spelling. the word may have been right
# and just not in any file, then a good picture should come first
GUESS = 3


def search(store, query, clip=None, limit=10):
    """One ranked list over everything. Without clip it's just the text part.

    Also returns the fixed query if there was a typo in it, otherwise None.
    """
    # look further than limit, a file that's 12th in both lists can still end up on top
    depth = max(limit, 50)
    text, fixed = store.search(query, depth), None
    if not text:
        fixed, text = fix(store, query, depth) or (None, [])
    # clip gets what was typed, it knows words that aren't in any file
    looks = visual(store, query, clip, depth) if clip else []
    return fuse(text, looks, GUESS if fixed else 0)[:limit], fixed


def visual(store, query, clip, depth):
    files = search_images(store, clip, query, depth)
    if not files:
        return []
    cutoff = max(LOWEST, files[0]["hits"][0][0] - MARGIN)
    return [f for f in files if f["hits"][0][0] >= cutoff]


def fuse(text, looks, text_penalty=0):
    """Merges by position, because bm25 and clip scores aren't on the same scale.

    Weak pictures count as if they were a few places further down.
    """
    files = {}
    for kind, results in (("text", text), ("looks", looks)):
        for rank, result in enumerate(results, start=1):
            file = files.setdefault(result["path"], {"path": result["path"], "score": 0})
            if kind == "text":
                rank += text_penalty
            else:
                rank += max(0, GOOD - result["hits"][0][0]) * 100
            file["score"] += 1 / (K + rank)
            file[kind] = result
    # sort is stable, so on a tie the exact words win over the picture
    return sorted(files.values(), key=lambda f: -f["score"])
