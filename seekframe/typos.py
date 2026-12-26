import re
from itertools import product


def fix(store, query, limit=10):
    """Swaps words that aren't in any file for the closest ones that are.

    Returns the fixed query and what it finds, or None if that doesn't help either.
    """
    # every second part is a word, the rest is what's between them
    parts = re.split(r"([^\W_]+)", query)
    choices = [[part] for part in parts]
    unknown = [i for i in range(1, len(parts), 2) if not store.has_word(parts[i])]
    # more than a few and it's probably not a typo
    if not 0 < len(unknown) <= 3:
        return None
    for i in unknown:
        choices[i] = close_words(store, parts[i])

    # the closest word isn't always the right one, so try others if they don't occur together
    options = product(*(enumerate(c) for c in choices))
    for option in sorted(options, key=lambda o: sum(place for place, _ in o)):
        fixed = "".join(word for _, word in option)
        found = store.search(fixed, limit)
        if found:
            return fixed, found
    return None


def close_words(store, word, n=3):
    word = word.lower()
    # almost any short word is one letter away from another one
    allowed = 0 if len(word) < 4 else 1 if len(word) < 8 else 2
    if not allowed or not word.isalpha():
        return []
    close = []
    # people rarely get the first letter wrong, and it's a lot less to go through
    for other, count in store.words(word[0], len(word) - allowed, len(word) + allowed):
        if other.isalpha():
            d = distance(word, other)
            if d <= allowed:
                close.append((d, -count, other))
    return [other for _, _, other in sorted(close)[:n]]


def distance(a, b):
    """How many letters to add, drop, change or swap with the next one."""
    before, row = [], list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        older, before, row = before, row, [i]
        for j in range(1, len(b) + 1):
            best = min(before[j] + 1, row[-1] + 1, before[j - 1] + (a[i - 1] != b[j - 1]))
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                best = min(best, older[j - 2] + 1)
            row.append(best)
    return row[-1]
