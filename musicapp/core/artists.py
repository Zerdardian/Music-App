"""Which artists a song belongs to, for the Artists view.

A song is listed under its artist and, if different, its album artist. So a
song by Moby on a "Various Artists" compilation shows up under both.
Several names in one tag are split up: "A, B feat. C / D" lists the song under
A, B, C and D. ("&" and "and" are left alone, so duos and bands stay whole.)
Names in the list of names that are never split (Settings › Library) stay as they
are: AC/DC, Earth, Wind & Fire. Names are compared without regard to upper/lower case.
"""

import re
from collections import Counter

UNKNOWN = ("artist", "")

_FEAT = r"(?:feat\.?|ft\.|featuring)"
# "(feat. X)" / "[ft. X]" -> ", X"
_BRACKETED = re.compile(r"\s*[(\[]\s*" + _FEAT + r"\s+([^)\]]*)[)\]]", re.IGNORECASE)
# commas, slashes, and "feat." / "ft." / "featuring" between names
_SEPARATOR = re.compile(r"\s*,\s*|\s*/\s*|\s+" + _FEAT + r"\s+", re.IGNORECASE)

# Names that are never split, until the user changes the list.
WHOLE = ("AC/DC", "K/DA", "HUNTR/X", "Earth, Wind & Fire", "Tyler, The Creator", "Crosby, Stills, Nash & Young",
         "Emerson, Lake & Palmer", "Blood, Sweat & Tears", "Peter, Paul and Mary")
_whole = None           # a pattern that finds those names in a tag, or None
_KEPT = re.compile("\x00(\\d+)\x00")
# What's in brackets stays with the name before it: "ACE (TOMOri Kudo / CHiCO)"
_IN_BRACKETS = re.compile(r"\([^()]*\)|\[[^\[\]]*\]")


def set_whole(names):
    """The names that are never split (see Settings › Library)."""
    global _whole
    names = sorted({" ".join(n.split()) for n in names if n and n.strip()}, key=len, reverse=True)
    _whole = re.compile(r"(?<!\w)(?:" + "|".join(r"\s*".join(map(re.escape, n.split())) for n in names) + r")(?!\w)",
                        re.IGNORECASE) if names else None


def splits(text):
    """Is this tag split into more names?"""
    return len(split_names(text)) > 1


set_whole(WHOLE)


# Bits after a comma that belong to the name before it: "Sammy Davis, Jr."
_SUFFIXES = {"jr", "jr.", "sr", "sr.", "inc", "inc.", "ltd", "ltd.", "co.", "llc"}
# The last item of a list: "A, B, and C" / "A, B & C"
_LIST_END = re.compile(r"^(?:and|&)\s+", re.IGNORECASE)


def split_names(text):
    """The separate artist names in one tag value."""
    text = _BRACKETED.sub(r", \1", text or "")
    kept = []

    def keep(found):
        kept.append(found.group(0))
        return f"\x00{len(kept) - 1}\x00"
    if _whole is not None and text:
        text = _whole.sub(keep, text)
    text = _IN_BRACKETS.sub(keep, text)
    names = []
    for part in _SEPARATOR.split(text):
        part = _LIST_END.sub("", part.strip())
        if kept:
            part = _KEPT.sub(lambda m: kept[int(m.group(1))], part)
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
