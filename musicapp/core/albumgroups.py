"""Which songs are one album. Normally that's the same album name by the same (album) artist. But an album with a
different artist for every song, and no album artist in the files, would be many albums of one song each. So songs
in the same folder with the same album name are one album too, whoever made them.

Not when it's really two albums with the same name: in a folder with many different albums (a folder of loose
songs), or when two artists each have their own track 1, 2, 3… Only the player puts them together: nothing is
written in the files.
"""

import os
from collections import Counter, defaultdict
from functools import lru_cache

from .covers import album_key
from .filenames import disc_folder

VARIOUS = "Various artists"
MOST_ALBUMS = 5             # with more album names than this, a folder says nothing about what belongs together
OWN_TRACKS = 3              # two artists with this many of the same track numbers: maybe two albums


@lru_cache(maxsize=4096)
def _home(folder):
    """The folder of the whole album: "Cyberpunk 2077" for "Cyberpunk 2077\\CD2"."""
    parent = os.path.dirname(folder)
    return parent if disc_folder(os.path.basename(folder)) and os.path.basename(parent) else folder


def _two_albums(songs):
    """Are these two albums with the same name? songs: [(path, meta, artist)]."""
    tracks = defaultdict(set)
    for path, meta, artist in songs:
        if meta.get("tracknumber"):
            tracks[artist].add((os.path.dirname(path), meta.get("discnumber"), meta["tracknumber"]))
    many = [t for t in tracks.values() if len(t) >= OWN_TRACKS]
    return any(len(a & b) >= max(OWN_TRACKS, min(len(a), len(b)) / 2)
               for i, a in enumerate(many) for b in many[:i])


class AlbumGroups:
    """Thread use: key() may be used by any thread; learn() puts a finished answer in its place at once."""

    def __init__(self):
        self._artists = {}      # (folder of the album, its name) -> the artist in the album's key
        self._now = {}          # the key a song's own tags give -> the key of the album it's in

    def key(self, path, meta):
        """The key of the album a song is in (see covers.album_key)."""
        own = album_key(path, meta)
        if own[0] != "album" or not self._artists:
            return own
        artist = self._artists.get((_home(os.path.dirname(path)), own[2]))
        return own if artist is None else ("album", artist, own[2])

    def now(self, key):
        """The key of the album that used to have this key (when it was an album of its own)."""
        return self._now.get(key, key)

    def learn(self, songs):
        """Look at all the songs, [(path, meta)], for which belong together."""
        found, names = defaultdict(list), defaultdict(set)
        for path, meta in songs:
            own = album_key(path, meta)
            if own[0] == "album":
                folder = os.path.dirname(path)
                names[folder].add(own[2])
                found[_home(folder), own[2]].append((path, meta, own[1]))
        artists, now, taken = {}, {}, set()
        for place in sorted(found):
            rows = found[place]
            count = Counter(artist for _path, _meta, artist in rows)
            if len(count) < 2 or _two_albums(rows) \
                    or any(len(names[os.path.dirname(path)]) > MOST_ALBUMS for path, _meta, _artist in rows):
                continue
            title = place[1]
            artist, songs_of = count.most_common(1)[0]
            if songs_of * 2 <= len(rows) or not artist:
                artist = VARIOUS.casefold()
                if (artist, title) in taken:            # the same name in another folder: that's another album
                    artist = f"{artist} ({place[0].casefold()})"
                taken.add((artist, title))
            artists[place] = artist
            for old in count:
                now[("album", old, title)] = ("album", artist, title)
        self._artists, self._now = artists, now
