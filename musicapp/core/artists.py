"""Which artists a song belongs to, for the Artists view.

A song is listed under its artist and, if different, its album artist. So a
song by Moby on a "Various Artists" compilation shows up under both.
Several names in one tag are split up: "A, B feat. C" lists the song under
A, B and C. ("&" and "and" are left alone, so duos and bands stay whole.)
Names are compared without regard to upper/lower case.
"""

import re
from collections import Counter

UNKNOWN = ("artist", "")

_FEAT = r"(?:feat\.?|ft\.|featuring)"
# "(feat. X)" / "[ft. X]" -> ", X"
_BRACKETED = re.compile(r"\s*[(\[]\s*" + _FEAT + r"\s+([^)\]]*)[)\]]", re.IGNORECASE)
# commas, and "feat." / "ft." / "featuring" between names
_SEPARATOR = re.compile(r"\s*,\s*|\s+" + _FEAT + r"\s+", re.IGNORECASE)


# Bits after a comma that belong to the name before it: "Sammy Davis, Jr."
_SUFFIXES = {"jr", "jr.", "sr", "sr.", "inc", "inc.", "ltd", "ltd.", "co.", "llc"}
# The last item of a list: "A, B, and C" / "A, B & C"
_LIST_END = re.compile(r"^(?:and|&)\s+", re.IGNORECASE)


def split_names(text):
    """The separate artist names in one tag value."""
    text = _BRACKETED.sub(r", \1", text or "")
    names = []
    for part in _SEPARATOR.split(text):
        part = _LIST_END.sub("", part.strip())
        if not part:
            continue
        if names and part.casefold() in _SUFFIXES:
            names[-1] += ", " + part
        else:
            names.append(part)
    return names


def _names(meta):
    for field in ("artist", "albumartist"):
        yield from split_names(meta.get(field, ""))


def artist_keys(meta):
    """The artist keys ("artist", name in lower case) of a song."""
    return {("artist", n.casefold()) for n in _names(meta)} or {UNKNOWN}


def is_artist(view):
    return isinstance(view, tuple) and len(view) == 2 and view[0] == "artist"


def display_name(key, metas):
    """How to write an artist's name: the spelling most of their songs use."""
    if key == UNKNOWN:
        return "Unknown artist"
    spellings = Counter()
    for m in metas:
        for name in _names(m):
            if name.casefold() == key[1]:
                spellings[name] += 1
    return spellings.most_common(1)[0][0] if spellings else key[1]
