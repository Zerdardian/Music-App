"""Finding songs that are in the library more than once.

Two songs count as copies when their title and (main) artist match, ignoring
case, punctuation and labels like "(Remastered 2011)" or "(feat. X)", and
their lengths are within a second or two of each other (less for short songs). A live version or
a radio edit usually differs in length, so it isn't mistaken for a copy.

Files in the same folder only count as copies when their file names match too
(apart from " (1)", " - Copy" and the like): different files with the same
tags in one folder are usually different tracks that were tagged alike.
"""

import os
import re
from collections import defaultdict

from mutagen import File as MutagenFile

from .artists import split_names

def length_tolerance(seconds):
    """How far apart two copies' lengths may be: 2% of the song, between 0.6 and
    2 seconds (so two different 7-second jingles aren't taken for copies)."""
    return max(0.6, min(2.0, seconds * 0.02))

# Bracketed bits that don't make it a different recording.
_NOISE = re.compile(r"[\(\[][^\)\]]*\b(remaster(ed)?|explicit|album version|feat\.?|ft\.|featuring)\b[^\)\]]*[\)\]]",
                    re.IGNORECASE)
_NOT_WORD = re.compile(r"[^\w]+", re.UNICODE)
# What Windows and people add to a copied file's name.
_COPY_MARK = re.compile(r"(\s*-\s*(copy|kopie)|\s*\(\d+\))$", re.IGNORECASE)

LOSSLESS = {".flac", ".wav"}


def _normalise(text):
    return " ".join(_NOT_WORD.sub(" ", _NOISE.sub(" ", text or "").casefold()).split())


def song_key(meta):
    """(title, main artist) in comparable form; None if there's no title to go by."""
    title = _normalise(meta.get("title", ""))
    if not title:
        return None
    names = split_names(meta.get("artist") or meta.get("albumartist") or "")
    return title, _normalise(names[0]) if names else ""


def find_groups(meta, order, not_duplicates=()):
    """Groups of copies, each a list of paths (in library order), biggest first.

    meta: path -> tags; order: the library's paths in display order.
    not_duplicates: sets of paths the user said aren't copies; such a group is
    left out (unless another copy has turned up since)."""
    position = {p: i for i, p in enumerate(order)}
    by_song = defaultdict(list)
    for path in order:
        m = meta.get(path)
        if m and m.get("length"):
            key = song_key(m)
            if key is not None:
                by_song[key].append(path)
    ignored = {frozenset(g) for g in not_duplicates}
    groups = []
    for paths in by_song.values():
        if len(paths) < 2:
            continue
        paths.sort(key=lambda p: meta[p]["length"])
        cluster = [paths[0]]
        for path in paths[1:]:
            previous = meta[cluster[-1]]["length"]
            if meta[path]["length"] - previous <= length_tolerance(previous):
                cluster.append(path)
            else:
                groups.append(cluster)
                cluster = [path]
        groups.append(cluster)
    groups = [part for g in groups for part in _split_same_folder(g)]
    groups = [sorted(g, key=position.get) for g in groups if len(g) > 1 and frozenset(g) not in ignored]
    groups.sort(key=lambda g: (-len(g), _normalise(meta[g[0]]["title"])))
    return groups


def _file_name(path):
    name = os.path.splitext(os.path.basename(path))[0]
    while True:
        shorter = _COPY_MARK.sub("", name)
        if shorter == name or not shorter:
            return _normalise(name)
        name = shorter


def _split_same_folder(group):
    """Split a group where two files sit in one folder under different names:
    those are linked only to copies elsewhere, not to each other."""
    parent = list(range(len(group)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    folders = [os.path.normcase(os.path.dirname(p)) for p in group]
    names = [_file_name(p) for p in group]
    pairs = [(i, j) for i in range(len(group)) for j in range(i + 1, len(group))]
    # Two different tracks in one folder (an album with the same title twice):
    # then a copy elsewhere must have the same file name too, to say which of
    # the two it's a copy of (e.g. "1-42 Intro" in the MP3 and FLAC folders).
    by_name_only = any(folders[i] == folders[j] and names[i] != names[j] for i, j in pairs)
    for i, j in pairs:
        if names[i] == names[j] or (folders[i] != folders[j] and not by_name_only):
            parent[root(i)] = root(j)
    parts = defaultdict(list)
    for i, path in enumerate(group):
        parts[root(i)].append(path)
    return [p for p in parts.values() if len(p) > 1]


def file_info(path):
    """Format and quality of a file, for choosing which copy to keep."""
    info = {"size": 0, "format": os.path.splitext(path)[1].lstrip(".").upper(),
            "bitrate": 0, "sample_rate": 0, "bits": 0, "lossless": os.path.splitext(path)[1].lower() in LOSSLESS,
            "exists": os.path.exists(path)}
    try:
        info["size"] = os.path.getsize(path)
        audio = MutagenFile(path)
        if audio is not None and audio.info is not None:
            info["bitrate"] = int(getattr(audio.info, "bitrate", 0) or 0)
            info["sample_rate"] = int(getattr(audio.info, "sample_rate", 0) or 0)
            info["bits"] = int(getattr(audio.info, "bits_per_sample", 0) or 0)
    except Exception:
        pass
    return info


def quality_text(info):
    if info is None:
        return "…"
    if not info["exists"]:
        return "File missing"
    rate = f"{info['sample_rate'] / 1000:g} kHz" if info["sample_rate"] else ""
    if info["lossless"]:
        bits = f"{info['bits']}-bit" if info["bits"] else ""
        return " ".join(x for x in (info["format"], "/".join(x for x in (bits, rate) if x)) if x)
    kbps = f"{round(info['bitrate'] / 1000)} kbps" if info["bitrate"] else ""
    return " ".join(x for x in (info["format"], kbps) if x)


def suggest_keep(paths, infos, plays, playlist_count):
    """The copy to keep: the best quality (lossless first, then bitrate); if
    equal, one whose name doesn't look like a copy ("Song (1)"), then the one
    played most, then the one in most playlists, then the first."""
    def score(i_path):
        i, path = i_path
        info = infos.get(path) or {}
        if not info.get("exists", True):
            return (-1,)
        quality = (info.get("sample_rate", 0) * max(info.get("bits", 0), 16) if info.get("lossless")
                   else info.get("bitrate", 0))
        original_name = _file_name(path) == _normalise(os.path.splitext(os.path.basename(path))[0])
        return (1, bool(info.get("lossless")), quality, original_name, plays(path), playlist_count(path), -i)
    return max(enumerate(paths), key=score)[1]
