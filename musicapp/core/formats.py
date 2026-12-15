"""The same song in two formats, such as a soundtrack that comes as both MP3 and FLAC.

Only the best one is shown: FLAC, then WAV, then the rest. Two files count as the same song when
they belong to the same album folder, have the same name (apart from track numbers and words like
"FLAC"), and are equally long; or the same track number and exactly the same length. Folders belong together when they only differ in such words:
"Album/MP3" and "Album/FLAC", or "Album" and "Album (FLAC)". Everything in one of Steam's soundtrack
folders belongs together.

The hidden copy stays where it is on the disk. What the better one misses (a title, an artist, the
cover) is borrowed from it.
"""

import os
import re
from collections import defaultdict

from .duplicates import length_tolerance
from .jsonfile import load_json, write_json

RANK = {".flac": 0, ".wav": 1}          # without loss of quality, best first
# Words in folder and file names that only say which format it is.
_FORMAT = re.compile(r"(?<![^\W_])(flacs?|mp3s?|wavs?|waves?|hq|lossless|lossy|high quality|hi-?res|320 ?kbps|320|"
                     r"16 ?bit|24 ?bit|44\.1 ?khz|48 ?khz|96 ?khz)(?![^\W_])", re.IGNORECASE)
_NOT_WORD = re.compile(r"[\W_]+")
_NUMBER = re.compile(r"^(?:(?:disc|disk|cd) ?\d+ )?(?:\d{1,3} )+(?=\S)")
_STEAM = re.compile(r"^(.*[\\/]steamapps[\\/]music[\\/][^\\/]+)", re.IGNORECASE)


def _plain(text):
    return " ".join(_NOT_WORD.sub(" ", _FORMAT.sub(" ", text).casefold()).split())


def folder_key(folder):
    """The same for folders that only differ in words such as "FLAC"."""
    drive, rest = os.path.splitdrive(folder)
    return (drive.casefold(),) + tuple(filter(None, map(_plain, re.split(r"[\\/]", rest))))


def name_key(path):
    name = _plain(os.path.splitext(os.path.basename(path))[0])
    return _NUMBER.sub("", name)


def _no_title(path, meta):
    """(Without a title in the file, the player shows the file's name.)"""
    return meta["title"] == os.path.splitext(os.path.basename(path))[0]


def find_pairs(meta, paths):
    """{the copy to hide: the better one}, for these songs (meta: path -> details)."""
    folders, sets = {}, defaultdict(lambda: ([], []))
    for path in paths:
        m = meta.get(path)
        if not m or not m.get("length"):
            continue
        folder = os.path.dirname(path)
        if folder not in folders:
            steam = _STEAM.match(folder)
            exact = folder_key(folder)
            folders[folder] = (("steam", steam[1].casefold()) if steam else exact, exact)
        rank = RANK.get(os.path.splitext(path)[1].lower(), 9)
        sets[folders[folder][0]][rank == 9].append((path, rank, m["length"], folders[folder][1]))
    pairs = {}
    for best, others in sets.values():
        if not best:
            continue
        named = defaultdict(list)
        for song in best:
            named[name_key(song[0])].append(song)

        def better(song):
            path, rank, length, folder = song
            near = [b for b in named.get(name_key(path), ()) if b[1] < rank and
                    abs(b[2] - length) <= length_tolerance(length)]
            # With more than one (the same name on two discs): the one in the matching folder.
            return min(near, key=lambda b: (b[3] != folder, b[1], abs(b[2] - length)))[0] if near else None
        rest = []
        for song in others + best:
            found = better(song)
            if found is not None:
                pairs[song[0]] = found
            elif song[1] == 9 and meta[song[0]].get("tracknumber"):
                rest.append(song)
        # Names that differ a little ("Freeplay", "Free Play"): look at what's left over.
        taken = set(pairs.values())
        free = defaultdict(list)
        for song in best if rest else ():
            if song[0] not in taken and song[0] not in pairs:
                free[meta[song[0]].get("tracknumber")].append(song)
        for path, rank, length, folder in rest:
            near = [b for b in free[meta[path]["tracknumber"]] if abs(b[2] - length) < 0.25]
            if len(near) == 1:
                pairs[path] = near[0][0]
                free[meta[path]["tracknumber"]].remove(near[0])
    # A WAV that's hidden itself (for a FLAC) can't be the better one.
    return {hide: pairs.get(keep, keep) for hide, keep in pairs.items()}


class Doubles:
    """The copies that are hidden now, kept in data/library/hidden.json."""

    VERSION = 1         # raise it when find_pairs changes: every song is looked at again then

    def __init__(self, path):
        self.path = path
        data = load_json(path, {})
        songs = data.get("songs")
        # hidden copy -> {"best": the one that's shown, "lends": details the best one doesn't have}
        self.songs = songs if isinstance(songs, dict) else {}
        self.checked = data.get("checked") == self.VERSION      # was the whole library looked at?
        self._copies = {}                                       # best -> its hidden copies
        self._index()

    def _index(self):
        copies = defaultdict(list)
        for path, entry in self.songs.items():
            copies[entry["best"]].append(path)
        self._copies = dict(copies)      # (replaced in one go: the loader's thread reads it)

    def __contains__(self, path):
        return path in self.songs

    def __len__(self):
        return len(self.songs)

    def best(self, path):
        """The song that's shown for this one (itself, if it isn't hidden)."""
        entry = self.songs.get(path)
        return entry["best"] if entry else path

    def copy_of(self, best):
        """A hidden copy of this song, or None."""
        return next(iter(self._copies.get(best, ())), None)

    def hide(self, pairs, meta):
        """pairs: {the copy to hide: the better one}."""
        for entry in self.songs.values():           # (a better one that's hidden itself now)
            entry["best"] = pairs.get(entry["best"], entry["best"])
        for path, best in pairs.items():
            self.songs[path] = {"best": best, "lends": self._lends(path, meta[path], best, meta[best])}
        self._index()
        self.save()

    def release(self, paths):
        for path in paths:
            self.songs.pop(path, None)
        self._index()
        self.save()

    def replace(self, keep_for):
        """Songs that were merged (duplicates): the kept one is shown now."""
        if any(entry["best"] in keep_for for entry in self.songs.values()):
            for entry in self.songs.values():
                entry["best"] = keep_for.get(entry["best"], entry["best"])
            self._index()
            self.save()

    def move(self, moved):
        """Files that got another name: {old path: new path}."""
        if any(path in moved or entry["best"] in moved for path, entry in self.songs.items()):
            self.songs = {moved.get(path, path): dict(entry, best=moved.get(entry["best"], entry["best"]))
                          for path, entry in self.songs.items()}
            self._index()
            self.save()

    def save(self):
        write_json(self.path, {"version": 1, "checked": self.VERSION if self.checked else 0, "songs": self.songs})

    # ---------------------------------------------------------------- borrowing details
    @staticmethod
    def _lends(path, meta, best, best_meta):
        lends = {}
        if _no_title(best, best_meta) and not _no_title(path, meta):
            lends["title"] = meta["title"]
        for field in ("artist", "album", "tracknumber", "discnumber", "year", "genre"):
            if not best_meta.get(field) and meta.get(field):
                lends[field] = meta[field]
        # (Only together with the artist: otherwise one song could leave its album.)
        if "artist" in lends and not best_meta.get("albumartist") and meta.get("albumartist"):
            lends["albumartist"] = meta["albumartist"]
        return lends

    def fill(self, path, meta):
        """This song's details, with what's missing borrowed from its hidden copies."""
        lends = {}
        for copy in self._copies.get(path, ()):
            entry = self.songs.get(copy)
            lends = {**(entry["lends"] if entry else {}), **lends}
        lends = {field: value for field, value in lends.items()
                 if (_no_title(path, meta) if field == "title" else not meta.get(field))}
        return {**meta, **lends} if lends else meta
