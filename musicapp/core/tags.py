"""Write song info (tags) and cover pictures into music files.

Supports the formats the app plays: MP3 and WAV (ID3 tags), FLAC, Ogg Vorbis
and Opus (Vorbis comments). Only the fields that are passed in are changed;
an empty value removes that field from the file.
"""

import base64
import io

from mutagen import File as MutagenFile
from mutagen.flac import FLAC, Picture
from mutagen.id3 import APIC, ID3, TALB, TCON, TDRC, TIT2, TPE1, TPE2, TPOS, TRCK
from PIL import Image

FIELDS = ("title", "artist", "album", "albumartist", "tracknumber", "discnumber", "year", "genre")

_ID3_FRAMES = {"title": TIT2, "artist": TPE1, "album": TALB, "albumartist": TPE2,
               "tracknumber": TRCK, "discnumber": TPOS, "year": TDRC, "genre": TCON}
_VORBIS_KEYS = {"title": "title", "artist": "artist", "album": "album",
                "albumartist": "albumartist", "tracknumber": "tracknumber",
                "discnumber": "discnumber", "year": "date", "genre": "genre"}

MAX_COVER = 1200  # pixels; bigger pictures are scaled down before they go into the file


class TagError(Exception):
    pass


def prepare_cover(image_path, most=MAX_COVER):
    """Read a picture (a file, or an open one) and return (JPEG bytes, "image/jpeg"), scaled to at most
    `most` pixels."""
    try:
        image = Image.open(image_path)
        image.load()
    except Exception as exc:
        raise TagError(f"Couldn't open the picture: {exc}") from exc
    if image.mode != "RGB":
        background = Image.new("RGB", image.size, (0, 0, 0))
        rgba = image.convert("RGBA")
        background.paste(rgba, mask=rgba.split()[3])  # transparent parts become black
        image = background
    image.thumbnail((most, most), Image.LANCZOS)
    out = io.BytesIO()
    image.save(out, "JPEG", quality=90)
    return out.getvalue(), "image/jpeg"


def _with_total(old, number):
    """Keep a "/12" total when changing a track or disc number: ('3/12', '4') -> '4/12'."""
    old = str(old or "")
    if number and "/" in old:
        return f"{number}/{old.split('/', 1)[1]}"
    return number


def write_tags(path, changes, cover=None):
    """Write changed fields into one file.

    changes: {field: text} for the fields in FIELDS that should change ("" = remove).
    cover:   None (leave as is), "remove", or (image bytes, mime type).
    Raises TagError with a readable message if the file can't be changed.
    """
    try:
        audio = MutagenFile(path)
    except Exception as exc:
        raise TagError(f"Couldn't read the file: {exc}") from exc
    if audio is None:
        raise TagError("This kind of file can't be edited")
    if audio.tags is None:
        audio.add_tags()
    tags = audio.tags

    if isinstance(tags, ID3):
        version = tags.version[1] if tags.version and tags.version[1] in (3, 4) else 4
        _write_id3(tags, changes, cover)
        save = lambda: audio.save(v2_version=version)  # keep the file's ID3 version
    elif hasattr(tags, "keys") and hasattr(tags, "__delitem__"):
        _write_vorbis(audio, changes, cover)
        save = audio.save
    else:
        raise TagError("This kind of file can't be edited")

    try:
        save()
    except Exception as exc:
        # mutagen wraps file errors in its own exception type; look inside for the cause.
        cause = exc
        while cause is not None and not isinstance(cause, PermissionError):
            cause = cause.__cause__ or cause.__context__
        if cause is not None or "Permission denied" in str(exc):
            raise TagError("The file is read-only or in use by another program") from exc
        raise TagError(f"Couldn't save: {exc}") from exc


def _write_id3(tags, changes, cover):
    for field, value in changes.items():
        frame = _ID3_FRAMES[field]
        name = frame.__name__
        if field in ("tracknumber", "discnumber"):
            old = tags.get(name)
            value = _with_total(old.text[0] if old and old.text else "", value)
        tags.delall(name)
        if field == "year":
            tags.delall("TYER")  # old-style year frame, so it can't contradict the new one
        if value:
            tags.add(frame(encoding=3, text=[value]))
    if cover == "remove":
        tags.delall("APIC")
    elif cover:
        data, mime = cover
        tags.delall("APIC")
        tags.add(APIC(encoding=3, mime=mime, type=3, desc="Cover", data=data))


def _picture(data, mime):
    picture = Picture()
    picture.type = 3  # front cover
    picture.mime = mime
    picture.data = data
    with Image.open(io.BytesIO(data)) as image:
        picture.width, picture.height = image.size
        picture.depth = 24
    return picture


def _write_vorbis(audio, changes, cover):
    tags = audio.tags
    for field, value in changes.items():
        key = _VORBIS_KEYS[field]
        if field in ("tracknumber", "discnumber"):
            old = tags.get(key)
            value = _with_total(old[0] if old else "", value)
        if key in tags:
            del tags[key]
        if value:
            tags[key] = [value]
    if cover is None:
        return
    if isinstance(audio, FLAC):
        audio.clear_pictures()
        if cover != "remove":
            audio.add_picture(_picture(*cover))
    else:  # Ogg Vorbis / Opus keep the picture as text inside the tags
        if "metadata_block_picture" in tags:
            del tags["metadata_block_picture"]
        if cover != "remove":
            block = base64.b64encode(_picture(*cover).write()).decode("ascii")
            tags["metadata_block_picture"] = [block]
