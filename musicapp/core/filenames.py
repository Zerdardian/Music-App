"""Song details from a file's name and its folders: "…\\Wii Party (Wii) (gamerip) (2010)\\001 - Theme Song.mp3"
is track 1, "Theme Song", of the album "Wii Party" from 2010. Only names are read: no file is opened."""

import os
import re

_NUMBER = re.compile(r"^\s*(?:(\d{1,2})\s*[-.]\s*(?=\d))?(\d{1,3})(?:\s*[-.)_]\s*|\s+)(\S.*)$")
_DISC_FOLDER = re.compile(r"^\s*(?:disc|disk|cd)\s*[-_.]?\s*0*(\d{1,2})\b", re.IGNORECASE)
_YEAR = re.compile(r"[(\[]\s*((?:19|20)\d\d)\s*[)\]]")
_BRACKETS = re.compile(r"\s*[(\[][^()\[\]]*[)\]]")


def is_steam(path):
    """Steam's soundtrack files belong to Steam: the player leaves them as they are."""
    return "steamapps" in path.lower()


def disc_folder(name):
    """Is this the name of a folder for one disc, like "CD1"? The disc's number, or None."""
    match = _DISC_FOLDER.match(name)
    return int(match.group(1)) if match else None


def _tidy(text):
    text = " ".join(text.split())
    return text.strip(" -_.")


def from_name(path):
    """{"track", "disc", "title"} from the file name; only what's there."""
    stem = os.path.splitext(os.path.basename(path))[0]
    if "_" in stem and " " not in stem:
        stem = stem.replace("_", " ")
    out = {}
    match = _NUMBER.match(stem)
    if match and _tidy(match.group(3)):
        disc, track, rest = match.groups()
        if disc:
            out["discnumber"] = str(int(disc))
        out["tracknumber"] = str(int(track))
        stem = rest
    title = _tidy(stem)
    if title:
        out["title"] = title
    return out


def from_folders(path):
    """{"album", "album_brackets", "year", "disc", "albumartist"} from the folders the file is in."""
    folder = os.path.dirname(os.path.abspath(path))
    name = os.path.basename(folder)
    out = {}
    disc = disc_folder(name)
    if disc is not None and os.path.basename(os.path.dirname(folder)):
        out["discnumber"] = str(disc)
        folder = os.path.dirname(folder)
        name = os.path.basename(folder)
    if not name:                                    # (a drive's root)
        return out
    year = _YEAR.search(name)
    if year:
        out["year"] = year.group(1)
    with_brackets = _tidy(_YEAR.sub("", name)) or _tidy(name)
    album = _tidy(_BRACKETS.sub("", name)) or with_brackets
    out["album"] = album
    out["album_brackets"] = with_brackets
    parent = os.path.dirname(folder)
    if os.path.basename(parent):
        out["albumartist"] = _tidy(os.path.basename(parent))
    return out


def guess(path, brackets=False):
    """Everything the names say, as tag fields: title, tracknumber, discnumber, album, year, albumartist."""
    folders = from_folders(path)
    out = {k: v for k, v in folders.items() if k != "album_brackets"}
    if brackets and "album_brackets" in folders:
        out["album"] = folders["album_brackets"]
    out.update(from_name(path))         # (a disc in the file name goes before a "Disc 2" folder)
    if "discnumber" in folders and "discnumber" in out and out["discnumber"] != folders["discnumber"]:
        out["discnumber"] = folders["discnumber"]
    return out
