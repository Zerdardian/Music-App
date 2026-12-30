"""Album covers: finds one cover per album and turns it into Tk images.

A cover is looked up once per album. If the first track of an album has no
picture, the next track of the same album is tried, and so on, so one tagged
track is enough to give the whole album a cover.

The small list thumbnails are also kept in a file between runs (see
load_thumb_cache), so a start-up doesn't have to decode thousands of pictures
again: it only checks that each album's picture file hasn't changed.
"""

import base64
import io
import json
import os
import queue
import threading

from PIL import Image, ImageDraw, ImageFont, ImageTk

from .player import find_folder_cover, read_embedded_cover

THUMB_SIZE = 24         # in the list of songs, with the standard row height
LARGE_SIZE = 96
THUMB_CACHE_VERSION = 1


def _key_text(key):
    """An album key as text, for the thumbnail cache file."""
    return "\x1f".join(str(part) for part in key)


def album_key(path, meta):
    """Tracks with the same album (and album artist) share a key."""
    album = meta.get("album", "").strip().casefold()
    if not album:
        return ("file", path)  # no album tag: this track stands alone
    artist = (meta.get("albumartist") or meta.get("artist") or "").strip().casefold()
    return ("album", artist, album)


class CoverStore:
    """Thread use: find_thumb() runs on the loader thread; everything that
    creates or returns Tk images runs on the GUI thread."""

    def __init__(self, placeholder_bg="#3a3e49", placeholder_fg="#8a8f9c"):
        self._lock = threading.Lock()
        self._gen = 0              # bumped by clear(), so in-flight finds are dropped
        self._source = {}         # album key -> ("embedded", song) | ("image", file)
        self._thumbs = {}          # album key -> PhotoImage (kept so Tk doesn't drop it)
        self._folder_cache = {}    # folder -> cover image path or None
        self._large = (None, None) # (key, PhotoImage) for the now-playing cover
        self._large_picture = None # the picture itself, to make that in another size
        self._colors = (placeholder_bg, placeholder_fg)
        self._thumb_cache = {}     # album key text -> {"source", "mtime", "size", "rgb"}
        self._thumb_cache_path = None
        self._cache_write_lock = threading.Lock()
        self.thumb_size = THUMB_SIZE
        self._thumb_round = 0      # how often that changed, so a worker that's too late can tell
        self._sharper = queue.Queue()   # covers read again for another size: (round, key, picture)
        self.placeholder_thumb = ImageTk.PhotoImage(self._placeholder(THUMB_SIZE))
        self.large_size = LARGE_SIZE
        self.placeholder_large = ImageTk.PhotoImage(self._placeholder(LARGE_SIZE))

    @property
    def placeholder_colors(self):
        return self._colors

    def recolor(self, placeholder_bg, placeholder_fg):
        """A new theme: redraw the ♪ placeholders (in place, so every use updates)."""
        self._colors = (placeholder_bg, placeholder_fg)
        self.placeholder_thumb.paste(self._placeholder(self.thumb_size))
        self.placeholder_large.paste(self._placeholder(self.large_size))

    # ------------------------------------------------- loader thread
    def find_thumb(self, key, path, art_hint=None):
        """Find a cover for this track's album if the album has none yet.

        art_hint is what the cache knows about the song: True/False if it has
        an embedded picture, None if unknown. Returns (thumbnail PIL image or
        None, art flag to cache or None).
        """
        with self._lock:
            if key in self._source:
                return None, None
            gen = self._gen

        thumb, source = self._cached_thumb(key)
        if thumb is not None:
            with self._lock:
                if key in self._source or gen != self._gen:
                    return None, None
                self._source[key] = source
            return thumb, None

        data, art = None, None
        if art_hint is not False:
            data = read_embedded_cover(path)
            art = data is not None
        source = ("embedded", path) if data else None
        if source is None:
            image_file = self._folder_cover(path)
            if image_file:
                source = ("image", image_file)
        if source is None:
            return None, art

        image = self._open(source, data, max_side=self.thumb_size * 4)
        if image is None:
            return None, art
        thumb = _square(image, self.thumb_size)
        with self._lock:
            if key in self._source or gen != self._gen:  # beaten to it, or cleared
                return None, art
            self._source[key] = source
        self._remember_thumb(key, source, thumb)
        return thumb, art

    # ------------------------------------------------- thumbnail cache
    def load_thumb_cache(self, path):
        """Read thumbnails saved by an earlier run (call once, before loading songs)."""
        self._thumb_cache_path = path
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            if data.get("version") == THUMB_CACHE_VERSION and data.get("size") == self.thumb_size:
                with self._lock:
                    self._thumb_cache = data.get("albums", {})
        except (OSError, ValueError, AttributeError):
            pass

    def _cached_thumb(self, key):
        """(thumbnail, source) from the cache if the picture's file is unchanged, else (None, None)."""
        text = _key_text(key)
        with self._lock:
            entry = self._thumb_cache.get(text)
        if entry is None:
            return None, None
        try:
            st = os.stat(entry["source"][1])
            if st.st_mtime != entry["mtime"] or st.st_size != entry["size"]:
                raise ValueError("changed")
            thumb = self._unpack(entry, self.thumb_size)
        except (OSError, ValueError, KeyError, TypeError):
            with self._lock:
                self._thumb_cache.pop(text, None)  # picture changed or gone: look again
            return None, None
        return thumb, tuple(entry["source"])

    @staticmethod
    def _unpack(entry, size):
        return Image.frombytes("RGB", (size, size), base64.b64decode(entry["rgb"]))

    def _remember_thumb(self, key, source, thumb):
        try:
            st = os.stat(source[1])
        except OSError:
            return
        entry = {"source": list(source), "mtime": st.st_mtime, "size": st.st_size,
                 "rgb": base64.b64encode(thumb.tobytes()).decode("ascii")}
        with self._lock:
            self._thumb_cache[_key_text(key)] = entry

    def save_thumb_cache(self, keep_keys, background=True):
        """Write the thumbnails of the albums still in the library
        (keep_keys=None keeps them all, e.g. when closing before loading finished)."""
        if not self._thumb_cache_path:
            return
        keep = None if keep_keys is None else {_key_text(k) for k in keep_keys}
        with self._lock:
            albums = {k: v for k, v in self._thumb_cache.items() if keep is None or k in keep}
        if background:
            threading.Thread(target=self._write_thumb_cache, args=(albums,), daemon=True).start()
        else:
            self._write_thumb_cache(albums)

    def _write_thumb_cache(self, albums):
        with self._cache_write_lock:
            path = self._thumb_cache_path
            tmp = path + ".tmp"
            try:
                text = json.dumps({"version": THUMB_CACHE_VERSION, "size": self.thumb_size,
                                   "albums": albums})
                with open(tmp, "w", encoding="utf-8") as f:
                    f.write(text)
                os.replace(tmp, path)
            except OSError:
                pass

    def _folder_cover(self, path):
        folder = os.path.dirname(path)
        with self._lock:
            if folder in self._folder_cache:
                return self._folder_cache[folder]
        found = find_folder_cover(path)
        with self._lock:
            self._folder_cache[folder] = found
        return found

    def folder_cover_of(self, path):
        """The cover image file next to a song (cover.jpg, folder.png, ...), or None."""
        return self._folder_cover(path)

    def forget_folder(self, folder):
        """A cover image was put in this folder, or taken out."""
        with self._lock:
            self._folder_cache.pop(folder, None)

    def reload(self, key, paths):
        """Look for an album's cover again (after its songs' pictures or tags changed).
        GUI thread; reads a few files. True if the album has a cover now."""
        self.forget(key)
        for path in paths:
            thumb, _ = self.find_thumb(key, path, None)
            if thumb is not None:
                self.add_thumb(key, thumb)
                return True
        return False

    def album_image(self, key, size):
        """A square cover of `size` pixels as a PIL image, or None if the album
        has no cover. Safe to call from a worker thread (reads from disk)."""
        with self._lock:
            source = self._source.get(key)
        if source is None:
            return None
        image = self._open(source)
        return _square(image, size) if image is not None else None

    def picture_without(self, size):
        """The ♪ for an album without a cover, as a PIL image."""
        return self._placeholder(size)

    def make_placeholder(self, size):
        """A ♪ placeholder Tk image of the given size (GUI thread)."""
        return ImageTk.PhotoImage(self._placeholder(size))

    # ------------------------------------------------- GUI thread
    def add_thumb(self, key, pil_image):
        """Turn a loader-made thumbnail into a Tk image. True if it's new."""
        if key in self._thumbs:
            return False
        if pil_image.width != self.thumb_size:      # (made just before the size changed)
            pil_image = pil_image.resize((self.thumb_size, self.thumb_size), Image.LANCZOS)
        self._thumbs[key] = ImageTk.PhotoImage(pil_image)
        return True

    def set_thumb_size(self, size):
        """For another row height. Returns False if it already is this size; otherwise every thumb() is a
        new picture. They're stretched at first: call sharpen() until it returns False."""
        if size == self.thumb_size:
            return False
        with self._lock:
            old, self.thumb_size = self.thumb_size, size
            cache, self._thumb_cache = self._thumb_cache, {}
            self._thumb_round += 1
            number, sources = self._thumb_round, dict(self._source)
        self.placeholder_thumb = ImageTk.PhotoImage(self._placeholder(size))
        for key in self._thumbs:
            try:
                picture = self._unpack(cache[_key_text(key)], old).resize((size, size), Image.LANCZOS)
            except (KeyError, ValueError, TypeError):
                picture = self._placeholder(size)
            self._thumbs[key] = ImageTk.PhotoImage(picture)
        wanted = [(key, sources[key]) for key in self._thumbs if key in sources]
        threading.Thread(target=self._read_thumbs, args=(number, size, wanted), daemon=True).start()
        return True

    def _read_thumbs(self, number, size, wanted):
        for key, source in wanted:
            if number != self._thumb_round:
                return                  # changed again
            image = self._open(source, max_side=size * 4)
            if image is not None:
                thumb = _square(image, size)
                with self._lock:
                    current = number == self._thumb_round and self._source.get(key) == source
                if current:
                    self._remember_thumb(key, source, thumb)
                    self._sharper.put((number, key, thumb))
        self._sharper.put((number, None, None))

    def sharpen(self):
        """Put in what was read since set_thumb_size(). Returns False once that's everything."""
        for _ in range(200):
            try:
                number, key, picture = self._sharper.get_nowait()
            except queue.Empty:
                return True
            if number != self._thumb_round:
                continue
            if key is None:
                return False
            if key in self._thumbs:
                self._thumbs[key].paste(picture)        # in place: wherever it's shown
        return True

    def thumb(self, key):
        return self._thumbs.get(key, self.placeholder_thumb)

    def has_cover(self, key):
        return key in self._thumbs

    def set_large_size(self, size):
        """For another layout. Returns False if it already is this size."""
        if size == self.large_size:
            return False
        self.large_size = size
        self.placeholder_large = ImageTk.PhotoImage(self._placeholder(size))
        if self._large[0] is not None:
            picture = self._large_picture
            self._large = (self._large[0], ImageTk.PhotoImage(picture.resize((size, size), Image.LANCZOS)) if picture
                           else self.placeholder_large)
        return True

    def large(self, key):
        """Big cover for the now-playing area (re-read from disk, then cached)."""
        if self._large[0] == key:
            return self._large[1]
        with self._lock:
            source = self._source.get(key)
        image = self._open(source) if source else None
        photo = ImageTk.PhotoImage(_square(image, self.large_size)) if image else self.placeholder_large
        self._large_picture = _square(image, 320) if image else None
        self._large = (key, photo)
        return photo

    def adopt(self, key, old):
        """An album got another key: it keeps its cover."""
        with self._lock:
            source, entry = self._source.get(old), self._thumb_cache.get(_key_text(old))
            if source is None or old not in self._thumbs:
                return False
            self._source[key] = source
            if entry is not None:
                self._thumb_cache[_key_text(key)] = entry
        self._thumbs[key] = self._thumbs[old]
        if self._large[0] == old:
            self._large = (key, self._large[1])
        return True

    def source(self, key):
        """Where an album's cover comes from: ("embedded", song), ("image", file) or None."""
        with self._lock:
            return self._source.get(key)

    def files_moved(self, moved):
        """Files that moved ({old: new}, songs and cover images: Tidy up folders): covers keep coming from them."""
        with self._lock:
            for key, source in list(self._source.items()):
                if source and source[1] in moved:
                    self._source[key] = (source[0], moved[source[1]])
            for entry in self._thumb_cache.values():
                src = entry.get("source")
                if isinstance(src, list) and len(src) > 1 and src[1] in moved:
                    entry["source"] = [src[0], moved[src[1]]]
            self._folder_cache.clear()

    def forget(self, key):
        with self._lock:
            self._source.pop(key, None)
            self._thumb_cache.pop(_key_text(key), None)
        self._thumbs.pop(key, None)
        if self._large[0] == key:
            self._large = (None, None)

    def clear(self):
        with self._lock:
            self._gen += 1
            self._source.clear()
            self._folder_cache.clear()
            self._thumb_cache.clear()
        self._thumbs.clear()
        self._large = (None, None)

    @staticmethod
    def _open(source, data=None, max_side=None):
        """The picture as an RGB image. With max_side, a JPEG may be decoded at a
        reduced size (at least max_side pixels), which is many times faster."""
        kind, path = source
        try:
            if kind == "embedded":
                data = data or read_embedded_cover(path)
                if not data:
                    return None
                image = Image.open(io.BytesIO(data))
            else:
                image = Image.open(path)
            if max_side:
                image.draft("RGB", (max_side, max_side))
            image.load()
            return image.convert("RGB")
        except Exception:
            return None  # corrupt or unsupported picture

    def _placeholder(self, size):
        bg, fg = self._colors
        image = Image.new("RGB", (size, size), bg)
        draw = ImageDraw.Draw(image)
        try:
            font = ImageFont.truetype("seguisym.ttf", int(size * 0.6))
        except OSError:
            font = ImageFont.load_default()
        draw.text((size / 2, size / 2), "♪", fill=fg, font=font, anchor="mm")
        return image


def _square(image, size):
    """Centre-crop to a square and scale down."""
    w, h = image.size
    side = min(w, h)
    left, top = (w - side) // 2, (h - side) // 2
    # reducing_gap: shrink in a fast first step, then finish with LANCZOS (same look, much faster).
    return image.crop((left, top, left + side, top + side)).resize(
        (size, size), Image.LANCZOS, reducing_gap=3.0)
