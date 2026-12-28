"""Songs opened from outside the library (Explorer's "Open with", see control/openwith.py): where one would go in a music
folder, and whether the library has it already. The window part is ui/opened.py.

"Already there" is said in two ways, as for the duplicates (duplicates.py): the very same file somewhere in the library,
or the same song (title and main artist, about as long). Remixes, live versions and covers have it in their title, so
they're other songs.
"""

import filecmp
import os

from .duplicates import length_tolerance, song_key
from .renaming import clean


def folder_choices(meta):
    """Folders inside a music folder, from the song's tags: "Artist\\Album", "Artist", and "" (right in it)."""
    # (Windows drops a dot or space at the end of a folder's name)
    artist = clean(meta.get("albumartist") or meta.get("artist") or "").rstrip(". ")
    album = clean(meta.get("album") or "").rstrip(". ")
    choices = []
    if artist and album:
        choices.append(os.path.join(artist, album))
    elif album:
        choices.append(album)
    if artist:
        choices.append(artist)
    choices.append("")
    return list(dict.fromkeys(choices))


def free_name(path, exists=os.path.exists):
    """path, or "name (2).ext", "name (3).ext"… when a file of that name is there already."""
    if not exists(path):
        return path
    stem, ext = os.path.splitext(path)
    n = 2
    while exists(f"{stem} ({n}){ext}"):
        n += 1
    return f"{stem} ({n}){ext}"


def same_file(a, b):
    """The very same file (byte for byte), wherever it is."""
    try:
        return os.path.getsize(a) == os.path.getsize(b) and filecmp.cmp(a, b, shallow=False)
    except OSError:
        return False


def find_same(path, meta, library, metas):
    """("file", path in the library) for the very same file, ("song", path) for the same song in another file, or None.
    The very same file is also found under another name or with other tags (only songs about as long are compared);
    of several of the same song, the one closest in length."""
    key = song_key(meta)
    length = meta.get("length") or 0
    try:
        size = os.path.getsize(path)
    except OSError:
        size = None
    near = []
    for other in library:
        m = metas.get(other)
        if other == path or not m:
            continue
        theirs = m.get("length") or 0
        close = bool(length and theirs) and abs(theirs - length) <= length_tolerance(length)
        if close and size is not None:
            try:
                if os.path.getsize(other) == size and same_file(path, other):
                    return "file", other
            except OSError:
                pass
        if key is not None and song_key(m) == key and (close or not (length and theirs)):
            near.append((abs(theirs - length), other))
    return ("song", min(near)[1]) if near else None
