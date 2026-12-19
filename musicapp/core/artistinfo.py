"""What the user tells about an artist: a picture, the name as it's shown, and a text about them.

Kept in the player's data, never in the music files: data/library/artists.json, with the pictures as
square JPEGs in data/library/artist_pictures/ (both in backups). An artist is found by their key,
("artist", name in lower case), as in core/artists.py.

    {"koji kondo": {"name": "Koji Kondo", "about": "...", "about_from": "Last.fm",
                    "picture": "3f2a….jpg", "cover": ["album", "koji kondo", "game 1"]}}

picture: an own picture (file name in artist_pictures); cover: one of their album covers (an album key)
instead. Without either, the cover of the album they have the most songs on is shown, as before.
"""

import os
import uuid

from PIL import Image, ImageOps

from .jsonfile import load_json, write_json

PICTURE_SIZE = 600          # pixels, of a saved picture (square)
ABOUT_LONGEST = 20_000      # letters of the text
NAME_LONGEST = 200
TEXTS = ("name", "about", "about_from")


def _name(key):
    return key[1]


def _album_key(value):
    """An album key from the file (lists in JSON), or None."""
    if isinstance(value, list) and value and all(isinstance(v, str) for v in value):
        return tuple(value)
    return None


def square(image, size=PICTURE_SIZE):
    """A picture cut to a square, at most `size` pixels, as RGB. From the middle; from higher up in a tall one,
    where a face usually is."""
    image = ImageOps.exif_transpose(image).convert("RGB")
    side = min(image.size, default=0)
    if not side:
        raise ValueError("an empty picture")
    image = ImageOps.fit(image, (side, side), Image.LANCZOS, centering=focus(image))
    return image.resize((size, size), Image.LANCZOS) if side > size else image


def focus(image):
    """Where to cut a picture to a square (see ImageOps.fit)."""
    return (0.5, 0.3) if image.height > image.width * 1.1 else (0.5, 0.5)


class ArtistInfo:
    def __init__(self, library_dir):
        self.path = os.path.join(library_dir, "artists.json")
        self.pictures = os.path.join(library_dir, "artist_pictures")
        self.data = {}
        saved = load_json(self.path, {})
        for name, entry in (saved.items() if isinstance(saved, dict) else ()):
            if isinstance(name, str) and isinstance(entry, dict):
                clean = {k: entry[k].strip() for k in TEXTS if isinstance(entry.get(k), str) and entry[k].strip()}
                picture = entry.get("picture")
                if isinstance(picture, str) and os.path.basename(picture) == picture and picture.endswith(".jpg") \
                        and os.path.isfile(os.path.join(self.pictures, picture)):
                    clean["picture"] = picture
                elif _album_key(entry.get("cover")):
                    clean["cover"] = _album_key(entry["cover"])
                if clean:
                    self.data[name] = clean

    def get(self, key):
        """What's known about this artist: a dict with some of name, about, about_from, picture (a full path),
        cover (an album key). Empty when nothing is."""
        entry = dict(self.data.get(_name(key), {}))
        if "picture" in entry:
            entry["picture"] = os.path.join(self.pictures, entry["picture"])
        return entry

    def name(self, key):
        return self.data.get(_name(key), {}).get("name")

    def follow(self, now, albums):
        """The same as Series.follow(), for the covers that were chosen."""
        for entry in self.data.values():
            cover = entry.get("cover")
            if cover is not None and cover not in albums and now(cover) in albums:
                entry["cover"] = now(cover)

    def keys(self):
        return [("artist", name) for name in self.data]

    def save(self, key, name="", about="", about_from="", picture=None, cover=None):
        """Everything about an artist at once (what the edit window shows). picture: a PIL picture (a new one),
        a path (the one they have now: kept), or None; cover: an album key (when there's no picture).
        Empty texts are left out. True if it could be written."""
        old = self.data.get(_name(key), {})
        entry = {}
        for field, text, longest in (("name", name, NAME_LONGEST), ("about", about, ABOUT_LONGEST),
                                     ("about_from", about_from, 100)):
            text = (text or "").strip()[:longest]
            if text:
                entry[field] = text
        if "about" not in entry:
            entry.pop("about_from", None)
        if isinstance(picture, Image.Image):
            os.makedirs(self.pictures, exist_ok=True)
            file = uuid.uuid4().hex + ".jpg"      # a new name each time: nothing shows an old one by mistake
            square(picture).save(os.path.join(self.pictures, file), "JPEG", quality=90)
            entry["picture"] = file
        elif isinstance(picture, str) and old.get("picture") \
                and os.path.normcase(picture) == os.path.normcase(os.path.join(self.pictures, old["picture"])):
            entry["picture"] = old["picture"]
        elif cover is not None:
            entry["cover"] = tuple(cover)
        if old.get("picture") and old["picture"] != entry.get("picture"):
            try:
                os.remove(os.path.join(self.pictures, old["picture"]))
            except OSError:
                pass
        if entry:
            self.data[_name(key)] = entry
        else:
            self.data.pop(_name(key), None)
        return self._write()

    def _write(self):
        return write_json(self.path, {name: {k: list(v) if k == "cover" else v for k, v in entry.items()}
                                      for name, entry in self.data.items()})
