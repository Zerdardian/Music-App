"""Playlist files (.m3u and .m3u8): reading them, finding their songs in the library, and writing them.

Only the playlist file itself is ever written; the songs are only looked at."""

import os
import re
from urllib.parse import unquote, urlparse
from urllib.request import url2pathname

EXTENSIONS = (".m3u", ".m3u8")
_INFO = re.compile(r"#EXTINF\s*:\s*(-?[\d.]+)[^,]*,(.*)", re.IGNORECASE)
_BAD_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def is_playlist_file(path):
    return os.path.splitext(path)[1].lower() in EXTENSIONS and os.path.isfile(path)


def name_of(path):
    """The playlist name a file gets: its name without the extension."""
    return os.path.splitext(os.path.basename(path))[0].strip() or "Imported playlist"


def file_name(name):
    """A playlist name made safe to be a Windows file name (without the extension)."""
    name = _BAD_NAME.sub("_", name).strip().rstrip(". ")
    if not name or name.upper().split(".")[0] in _RESERVED:
        name = f"_{name}"
    return name[:150]


class Entry:
    """One song in a playlist file: where the file says it is, and what #EXTINF says about it."""

    def __init__(self, line, location, title="", artist="", length=0):
        self.line = line            # as written in the file
        self.location = location    # a full path, or None (a web address)
        self.title = title
        self.artist = artist
        self.length = length

    @property
    def shown(self):
        """How the song is named in the list of songs that weren't found."""
        if self.title:
            return f"{self.artist} – {self.title}" if self.artist else self.title
        return os.path.basename(self.location or self.line) or self.line


def _text(path):
    with open(path, "rb") as f:
        data = f.read()
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _location(line, folder):
    if line.lower().startswith("file:"):
        url = urlparse(line)
        path = url2pathname(unquote(url.path))
        if url.netloc and url.netloc.lower() != "localhost":
            path = f"\\\\{url.netloc}{path}"
        return os.path.normpath(path)
    if re.match(r"^[a-z][a-z0-9+.-]+://", line, re.IGNORECASE):
        return None                                 # a web address: not a file
    return os.path.normpath(os.path.join(folder, os.path.expandvars(line)))


def read(path):
    """The songs in a playlist file, in order."""
    folder = os.path.dirname(os.path.abspath(path))
    entries, info = [], None
    for raw in _text(path).splitlines():
        line = raw.strip().strip("﻿")
        if not line:
            continue
        if line.startswith("#"):
            match = _INFO.match(line)
            if match:
                info = match.groups()
            continue
        title = artist = ""
        length = 0
        if info:
            try:
                length = max(0, int(float(info[0])))
            except ValueError:
                pass
            text = info[1].strip()
            artist, dash, title = text.partition(" - ")
            if not dash:
                artist, title = "", text
            artist, title = artist.strip(), title.strip()
        entries.append(Entry(line, _location(line, folder), title, artist, length))
        info = None
    return entries


def _key(text):
    return " ".join(str(text or "").casefold().split())


class Finder:
    """Finds the songs of a playlist file in the library: at their place, or where they went."""

    def __init__(self, meta):
        self.meta = meta
        self.by_case = {}
        self.by_tail = {}
        self.by_file = {}
        self.by_song = {}
        self.by_title = {}
        for path, m in meta.items():
            case = os.path.normcase(path)
            self.by_case[case] = path
            parts = case.split(os.sep)
            self.by_tail.setdefault(os.sep.join(parts[-2:]), []).append(path)
            self.by_file.setdefault(parts[-1], []).append(path)
            title = _key(m.get("title"))
            if title:
                self.by_song.setdefault((_key(m.get("artist")), title), []).append(path)
                self.by_title.setdefault(title, []).append(path)

    @staticmethod
    def _one(paths):
        return paths[0] if paths and len(paths) == 1 else None

    def find(self, entry):
        """(path, how): how is "place", "moved" or "disk" (the file is there, but not in the library);
        (None, None) when it isn't found."""
        if entry.location:
            case = os.path.normcase(entry.location)
            if case in self.by_case:
                return self.by_case[case], "place"
            parts = case.split(os.sep)
            found = self._one(self.by_tail.get(os.sep.join(parts[-2:])))
            if found:
                return found, "moved"
        if entry.title:
            songs = self.by_song.get((_key(entry.artist), _key(entry.title)))
            if songs:
                return songs[0], "moved"            # (the same song in two formats: the best is picked later)
        if entry.location:
            found = self._one(self.by_file.get(os.path.normcase(os.path.basename(entry.location))))
            if found:
                return found, "moved"
        if entry.title and not entry.artist:
            found = self._one(self.by_title.get(_key(entry.title)))
            if found:
                return found, "moved"
        if entry.location and os.path.isfile(entry.location):
            return entry.location, "disk"
        return None, None


class Imported:
    """What a playlist file holds, and which of its songs were found."""

    def __init__(self, path, meta, playable):
        self.path = path
        self.name = name_of(path)
        self.entries = read(path)
        self.songs = []           # found, in order
        self.place = self.moved = self.disk = 0
        self.missing = []         # entries that weren't found
        finder = Finder(meta)
        for entry in self.entries:
            found, how = finder.find(entry)
            if found and how == "disk" and not playable(found):
                found = None
            if found is None:
                self.missing.append(entry)
                continue
            setattr(self, how, getattr(self, how) + 1)
            self.songs.append(found)
        self.songs = list(dict.fromkeys(self.songs))


def write(path, songs, meta, relative=False, info=True):
    """Save songs as a playlist file (.m3u8 is UTF-8; .m3u is written in the Windows code page)."""
    folder = os.path.dirname(os.path.abspath(path))
    lines = ["#EXTM3U"]
    for song in songs:
        m = meta.get(song) or {}
        if info:
            title = m.get("title") or os.path.splitext(os.path.basename(song))[0]
            artist = m.get("artist") or ""
            shown = f"{artist} - {title}" if artist else title
            lines.append(f"#EXTINF:{int(m.get('length') or 0) or -1},{' '.join(shown.split())}")
        where = song
        if relative:
            try:
                where = os.path.relpath(song, folder)
            except ValueError:
                pass                                # on another drive: only a full path works
        lines.append(where)
    utf8 = os.path.splitext(path)[1].lower() != ".m3u"
    with open(path, "w", encoding="utf-8" if utf8 else "cp1252", errors="replace", newline="\r\n") as f:
        f.write("\n".join(lines) + "\n")
