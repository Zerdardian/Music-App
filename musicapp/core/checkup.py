"""The library check-up: what's missing or odd in the info of the songs. It only looks, and changes nothing.

Kept in data/library/checkup.json: the album names the user said aren't the same album, and if the Steam
soundtracks are left out.
"""

import re
from collections import Counter, defaultdict

from .albumgroups import VARIOUS
from .filenames import is_steam
from .jsonfile import load_json, write_json

# What's looked for: what it is -> (title, what it means). The ones in SONGS can be shown as a list of songs.
CHECKS = {
    "broken": ("Songs that can't be played", "Empty or damaged files"),
    "twins": ("Albums spelled two ways", "The same name, written a little differently"),
    "artist": ("Songs without an artist", "Can be filled in from the file name"),
    "album": ("Songs without an album", "Many loose songs have none: that's fine"),
    "track": ("Songs without a track number", "The album is then sorted by title"),
    "year": ("Songs without a year", "Used to sort albums, and by smart playlists"),
    "cover": ("Albums without a cover", ""),
    "doubles": ("Songs you have twice", "Opens the list of duplicates"),
    "better": ("Songs that could sound better", "Opens Better versions: a better one in your library or elsewhere"),
    "silence_end": ("Long silence at the end", "Often a hidden track after it"),
    "silence_start": ("Long silence at the start", "Before the music starts"),
    "folders": ("Folders to tidy up", "New downloads or copies outside their game's folder"),
}
SONGS = ("broken", "artist", "album", "track", "year", "cover")
_NOT_WORD = re.compile(r"[\W_]+")


def squeezed(title):
    """An album name without spaces, punctuation and capitals: "Brain Rot" and "Brainrot" are both "brainrot"."""
    return _NOT_WORD.sub("", title.casefold())


def songs_with(kind, meta, library, track_album, broken=(), has_cover=None, without_steam=False):
    """The songs one of the checks is about, in the order of the library."""
    test = {"broken": lambda p, m: not m["length"] or p in broken,
            "artist": lambda p, m: not m["artist"],
            "album": lambda p, m: not m["album"],
            "track": lambda p, m: not m["tracknumber"],
            "year": lambda p, m: not m["year"],
            "cover": lambda p, m: track_album[p][0] == "album" and not has_cover(track_album[p])}[kind]
    return [p for p in library if p in meta and test(p, meta[p]) and not (without_steam and is_steam(p))]


def spelled_twice(meta, album_rows, not_same=()):
    """Albums whose names only differ in spaces, punctuation and the like. Returns (groups, left): each group is
    a list of spellings {"name", "artist" (to show), "by" (what to fill in as album artist), "key" (for the cover),
    "songs", "fixed" (all of them are Steam's)}, the one with the most songs first; left: how many aren't in it
    because all of their files are Steam's, which are never changed."""
    found = defaultdict(lambda: defaultdict(list))
    for key in album_rows:
        if key[0] == "album":
            short = squeezed(key[2])
            if short:
                found[short][key[2]].append(key)
    groups, left = [], 0
    for spellings in found.values():
        if len(spellings) < 2 or any(set(spellings) <= said for said in not_same):
            continue
        group = []
        for keys in spellings.values():
            songs = {key: [p for p in album_rows[key] if p in meta] for key in keys}
            paths = sorted(p for rows in songs.values() for p in rows)
            if not paths:
                continue
            largest = max(keys, key=lambda k: (len(songs[k]), k))
            by = Counter(meta[p]["albumartist"] or meta[p]["artist"] for p in songs[largest]).most_common(1)[0][0]
            if largest[1].startswith(VARIOUS.casefold()):
                by = VARIOUS
            group.append({"name": Counter(meta[p]["album"].strip() for p in paths).most_common(1)[0][0],
                          "artist": by if len(keys) == 1 else f"{by} and others" if by else "Several artists",
                          "by": by, "key": largest, "songs": paths, "fixed": all(map(is_steam, paths))})
        if len(group) < 2:
            continue
        if all(s["fixed"] for s in group):
            left += 1
        else:
            groups.append(sorted(group, key=lambda s: (-len(s["songs"]), s["name"])))
    return sorted(groups, key=lambda g: g[0]["name"].casefold()), left


def one_name(group, chosen, track_album):
    """What to write to make one album of a group: {path: {field: value}}. The name of the chosen spelling goes in
    the songs of the others, and its album artist where that's another one (otherwise it's still two albums to the
    player). Never in Steam's files."""
    keep = group[chosen]
    changes = {}
    for spelling in group:
        if spelling is keep:
            continue
        for path in spelling["songs"]:
            if not is_steam(path):
                changes[path] = {"album": keep["name"]}
                if track_album[path][1] != keep["key"][1]:
                    changes[path]["albumartist"] = keep["by"]
    return changes


class Choices:
    """What the user said in the check-up."""

    def __init__(self, path):
        self.path = path
        saved = load_json(path, {})
        saved = saved if isinstance(saved, dict) else {}
        self.without_steam = saved.get("without_steam") is True
        groups = saved.get("not_same")
        self.not_same = [{n for n in g if isinstance(n, str)} for g in groups if isinstance(g, list)] \
            if isinstance(groups, list) else []

    def save(self):
        return write_json(self.path, {"version": 1, "without_steam": self.without_steam,
                                      "not_same": [sorted(g) for g in self.not_same]})

    def differ(self, group):
        """These aren't one album: not asked again."""
        self.not_same.append({s["key"][2] for s in group})
        self.save()
