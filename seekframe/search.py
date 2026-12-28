from .copies import group
from .images import MARGIN, search_images
from .meaning import add_previews, search_meaning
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

# the same for text that's about the right thing but doesn't have the words. more than this
# hides answers to questions behind vague pictures, less hides photos
MEANT = 2

# how many files to look at. further than what's shown, a file that's 12th in both lists can
# still end up on top
DEPTH = 50


def search(store, query, clip=None, limit=10, meaning=None):
    """One ranked list over everything. Without clip it's just the text part.

    Also returns the fixed query if there was a typo in it, otherwise None.
    """
    depth = max(limit, DEPTH)
    while True:
        files, fixed, all_of_them = ranked(store, query, clip, depth, meaning)
        files = group(store, files, limit)
        if len(files) == limit or all_of_them:
            break
        # copies took up the places, so look further
        depth *= 4

    for file in files:
        if "text" in file and "means" in file:
            shown = {h["id"] for h in file["text"]["hits"]}
            file["means"]["hits"] = [h for h in file["means"]["hits"] if h["id"] not in shown]
    if meaning:
        add_previews(store, meaning, query, [f["means"] for f in files if "means" in f])
    return files, fixed


def ranked(store, query, clip, depth, meaning):
    text, fixed = store.search(query, depth), None
    if not text:
        fixed, text = fix(store, query, depth) or (None, [])
    # clip gets what was typed, it knows words that aren't in any file
    looks = visual(store, query, clip, depth) if clip else []
    means = search_meaning(store, meaning, query, depth) if meaning else []
    files = fuse(text, looks, GUESS if fixed else 0, means)
    return files, fixed, max(len(text), len(looks), len(means)) < depth


def only_pictures(store, clip, query, limit):
    found = search_images(store, clip, query, max(limit, DEPTH))
    return group(store, [{"path": f["path"], "looks": f} for f in found], limit)


def visual(store, query, clip, depth):
    files = search_images(store, clip, query, depth)
    if not files:
        return []
    cutoff = max(LOWEST, files[0]["hits"][0][0] - MARGIN)
    return [f for f in files if f["hits"][0][0] >= cutoff]


def fuse(text, looks, text_penalty=0, means=()):
    """Merges by position, because bm25 and clip scores aren't on the same scale.

    Weak pictures count as if they were a few places further down.
    """
    files = {}
    for kind, results in (("text", text), ("looks", looks), ("means", means)):
        for rank, result in enumerate(results, start=1):
            file = files.setdefault(result["path"], {"path": result["path"], "points": {}})
            if kind == "text":
                rank += text_penalty
            elif kind == "means":
                rank += MEANT
            else:
                rank += max(0, GOOD - result["hits"][0][0]) * 100
            file["points"][kind] = 1 / (K + rank)
            file[kind] = result
    for file in files.values():
        points = file.pop("points")
        # not added to the rest, it's the same text again. otherwise a book that mentions a
        # dog ends up above photos of dogs
        both = points.get("text", 0) + points.get("looks", 0)
        file["score"] = max(both, points.get("means", 0))
    # sort is stable, so on a tie the exact words win over the picture
    return sorted(files.values(), key=lambda f: -f["score"])
