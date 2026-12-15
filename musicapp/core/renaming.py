"""New file names from song info: "{track} - {title}" -> "01 - Gusty Garden Galaxy.mp3".

Only the name changes: the folder and the file type stay. A name that can't be made (no title, a name
another file has) leaves the file as it is, and Steam's soundtrack files are never touched.
"""

import os
import re

from .filenames import is_steam

# {word} -> the song info it stands for
WORDS = {"track": "tracknumber", "disc": "discnumber", "title": "title", "artist": "artist", "album": "album",
         "album artist": "albumartist", "albumartist": "albumartist", "year": "year"}
EXAMPLES = ("{track} - {title}", "{artist} - {title}", "{disc}-{track} {title}", "{track}. {title}",
            "{album} - {track} - {title}")
DEFAULT = EXAMPLES[0]
DIGITS = (1, 2, 3)
LONGEST = 255           # characters in a file name (Windows)

# What happens to each file
NEW, SAME, NO_TITLE, EMPTY, TAKEN, STEAM, TOO_LONG = "new", "same", "no title", "empty", "taken", "steam", "too long"

_WORD = re.compile(r"\{([^{}]*)\}")
_SEPARATORS = re.compile(r"^[\s\-–—_.,·]*$")
_LEFT_OUT = re.compile(r'[?*"<>|\x00-\x1f]')
_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


def unknown_words(pattern):
    """The {words} in it that aren't song info."""
    return [w for w in _WORD.findall(pattern) if w.strip().lower() not in WORDS]


def _number(value):
    match = re.match(r"\s*(\d+)", str(value or ""))
    return int(match.group(1)) if match else None


def _value(field, meta, digits):
    raw = meta.get(field)
    if field == "tracknumber":
        n = _number(raw)
        return "" if n is None else str(n).zfill(digits)
    if field == "discnumber":
        n = _number(raw)
        return "" if n is None else str(n)
    if field == "year":
        match = re.search(r"\d{4}", str(raw or ""))
        return match.group(0) if match else ""
    return str(raw or "").strip()


def clean(text):
    """What Windows doesn't allow in a name: "/", "\\" and ":" become "-", the rest is left out."""
    text = re.sub(r"\s*:\s*", " - ", text)                   # "Zelda: Ocarina" -> "Zelda - Ocarina"
    text = re.sub(r"\s*[/\\]\s*", "-", text)
    text = _LEFT_OUT.sub("", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def make_name(pattern, meta, digits=2):
    """The new name without its file type, or (None, why) when it can't be made: (name, None)."""
    pieces = _WORD.split(pattern)          # text, word, text, word, ..., text
    texts, words = pieces[0::2], pieces[1::2]
    fields = [WORDS.get(w.strip().lower()) for w in words]
    if None in fields:
        return None, EMPTY
    values = [clean(_value(field, meta, digits)) for field in fields]
    if any(field == "title" and not value for field, value in zip(fields, values)):
        return None, NO_TITLE
    # Song info that's missing is left out, with the dash or space before it (or after it, at the start).
    texts = [_LEFT_OUT.sub("", re.sub(r"[/\\:]", "-", t)) for t in texts]     # (spaces in it stay)
    for i, value in enumerate(values):
        if value:
            continue
        before, after = texts[i], texts[i + 1]
        if i > 0 and _SEPARATORS.match(before):
            texts[i] = ""
        elif _SEPARATORS.match(after):
            texts[i + 1] = ""
    name = texts[0] + "".join(v + t for v, t in zip(values, texts[1:]))
    name = re.sub(r"\s+", " ", name).strip(" .-_")
    if not name:
        return None, EMPTY
    if name.split(".")[0].lower() in _RESERVED:
        name = "_" + name
    return name, None


def plan(paths, metas, pattern, digits=2, exists=os.path.exists):
    """What happens to each song: [(path, new path or None, what: NEW, SAME, NO_TITLE, ...)].
    Two songs never get the same name, and a name another file has already is left alone."""
    out, claimed, renamed_away, rows = [], {}, set(), []
    for path in paths:
        if is_steam(path):
            rows.append((path, None, STEAM))
            continue
        name, why = make_name(pattern, metas.get(path) or {}, digits)
        if name is None:
            rows.append((path, None, why))
            continue
        folder, ext = os.path.split(path)[0], os.path.splitext(path)[1]
        if len(name) + len(ext) > LONGEST:
            rows.append((path, None, TOO_LONG))
            continue
        new = os.path.join(folder, name + ext)
        if new == path:
            rows.append((path, None, SAME))
        else:
            rows.append((path, new, NEW))
            renamed_away.add(os.path.normcase(path))
    for path, new, what in rows:
        if what == NEW:
            key = os.path.normcase(new)
            same_file = key == os.path.normcase(path)       # only capitals change
            free = same_file or not exists(new) or key in renamed_away
            if key in claimed or not free:
                what, new = TAKEN, None
            else:
                claimed[key] = path
        out.append((path, new, what))
    # A file that's renamed away frees its name, but only if it really goes: if it stays, so does the one after it.
    while True:
        staying = {os.path.normcase(p) for p, n, w in out if w != NEW}
        blocked = [i for i, (p, n, w) in enumerate(out)
                   if w == NEW and os.path.normcase(n) in staying and os.path.normcase(n) != os.path.normcase(p)]
        if not blocked:
            return out
        for i in blocked:
            out[i] = (out[i][0], None, TAKEN)


def order(moves):
    """The renames in an order that works when a file takes the name another one leaves: [(old, new)].
    Names that go round in a circle go through a temporary name first."""
    moves = dict(moves)
    steps = []
    olds = {os.path.normcase(o): o for o in moves}
    while moves:
        progress = False
        for old, new in list(moves.items()):
            target = os.path.normcase(new)
            if target in olds and olds[target] in moves and target != os.path.normcase(old):
                continue            # its new name is still taken by a file that moves later
            steps.append((old, new))
            del moves[old]
            olds.pop(os.path.normcase(old), None)
            progress = True
        if not progress:            # a circle: A -> B and B -> A
            old, new = next(iter(moves.items()))
            temp = old + ".renaming"
            steps.append((old, temp))
            del moves[old]
            olds.pop(os.path.normcase(old), None)
            moves[temp] = new
            olds[os.path.normcase(temp)] = temp
    return steps
