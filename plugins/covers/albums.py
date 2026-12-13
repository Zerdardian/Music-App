"""Which albums have no cover, and what to search for."""

import os
import re

# Names that say nothing about the album
GENERAL = {"", "soundtrack", "original soundtrack", "ost", "various artists", "various", "unknown artist", "unknown",
           "nintendo", "va", "music", "mp3", "flac"}
# A folder that's a part of something: its parent has the name
PART = re.compile(r"(?i)^(cd|dis[ck]|wave|chapter|vol(ume)?|part|season|side|mp3|flac|ost|original soundtrack|"
                  r"complete soundtrack|music)[ ._-]*\d*$")
NOISE = re.compile(r"(?i)game ?rip|mp3|flac|windows|macos|android|\bios\b|\bwii\b|\b3?ds\b|switch|\bps\d|xbox|surround|"
                   r"^\s*(19|20)\d\d\s*$|\d{3} ?k(bps)?|lossless")


def from_steam(path):
    return "steamapps" in path.lower()


def group(albums, music_folders=()):
    """What api.albums() gave, as a list of albums without a cover: {"name" (to remember it by), "title",
    "artist", "songs", "folder" (None: they're in more than one), "search"}, and how many songs were left out
    because they're from Steam: those files belong to Steam."""
    found, steam = {}, 0
    loose = {os.path.normcase(os.path.normpath(f)) for f in music_folders}
    for album in albums:
        if album["cover"]:
            continue
        songs = [p for p in album["songs"] if not from_steam(p)]
        steam += len(album["songs"]) - len(songs)
        if not songs:
            continue
        folders = {os.path.dirname(p) for p in songs}
        folder = folders.pop() if len(folders) == 1 else None
        # One album with many artists is many albums to the player, and songs without an album are all on
        # their own: together when they're in the same folder.
        # (Not when they're right in a music folder: those have nothing to do with each other.)
        own = not album["album"] and folder is not None and os.path.normcase(folder) in loose
        title = os.path.splitext(os.path.basename(songs[0]))[0] if own else album["album"]
        name = songs[0].casefold() if own else f"{folder or album['artist']}|{album['album']}".casefold()
        entry = found.setdefault(name, {"name": name, "title": title, "tagged": bool(album["album"]), "artists": [], "songs": [],
                                        "folder": folder})
        entry["songs"] += songs
        if album["artist"] and album["artist"] not in entry["artists"]:
            entry["artists"].append(album["artist"])
    for entry in found.values():
        artists = entry.pop("artists")
        entry["artist"] = artists[0] if len(artists) == 1 else "Several artists" if artists else ""
        if not entry["title"]:
            entry["title"] = folder_name(entry["folder"])
        entry["search"] = search_text(entry["title"], entry["artist"] if len(artists) == 1 else "")
        entry["shorter"] = search_text(entry["title"])      # when that finds little
    return sorted(found.values(), key=lambda e: (-len(e["songs"]), e["title"].casefold())), steam


def folder_name(folder):
    name = os.path.basename(folder)
    while PART.match(name) and os.path.dirname(folder) != folder:
        folder = os.path.dirname(folder)
        name = f"{os.path.basename(folder)} {name}"
        if not PART.match(os.path.basename(folder)):
            break
    return name


def search_text(title, artist=""):
    """Without what a search can't use, such as "(gamerip) (2016)" or "Disc 1"."""
    text = re.sub(r"[(\[{]([^()\[\]{}]*)[)\]}]", lambda m: " " if NOISE.search(m.group(1)) else f" {m.group(1)} ", title)
    text = re.sub(r"(?i)^\s*-?\s*dis[ck] ?\d+\s*-?|\b(cd|dis[ck]) ?\d+\b|^\s*(mp3|flac)\s*-", " ", text)
    text = re.sub(r"(?i)\bgame ?rip\b|\bdefault music\b|\bOST\b", " ", text)
    text = " ".join(re.sub(r"[_|~]+|\s-\s|\s-$", " ", text).split())
    first = re.split(r"[,;/&]| feat\.? ", artist)[0].strip()
    if first.casefold() not in GENERAL and first.casefold() not in text.casefold():
        text = f"{text} {first}"
    return text or title
