"""A scrollable grid of covers: used for the Albums view and (round) for Artists. With the names below
them, or as a wall: only the covers, without any space in between.

Everything is drawn on one Canvas, so even thousands of items stay cheap.
Covers are only loaded for the items on screen (plus the row below), on a
background thread, and kept in a small cache, so memory stays bounded.

Each item is a dict: key (passed to the callbacks), title, and either a
"subtitle" or artist + year; "cover" is the album key whose picture to show
(defaults to key; None = no picture). "covers": up to four album keys, shown
together in one square when there are four: for game series, and in a wall with four covers (artists).
"""

import tkinter as tk
from collections import OrderedDict
from tkinter import font as tkfont
from tkinter import ttk
from concurrent.futures import ThreadPoolExecutor

from PIL import Image, ImageDraw, ImageOps, ImageTk

from .fonts import LIST, LIST_BOLD, SMALL, short

# Cover sizes in pixels: with the names below them, and about how large they get in a wall
SIZES = {"small": 110, "normal": 150, "large": 210}
WALL_SIZES = {"small": 102, "normal": 136, "large": 200}
PAD = 16
CACHE_SIZE = 300       # covers kept in memory (~27 MB, twice: the picture and how it's shown)


def _four(key):
    """Four covers in one square (album keys are tuples too, so it says so)."""
    return isinstance(key, tuple) and key[:1] == ("four",)


class AlbumGrid(tk.Frame):
    def __init__(self, master, covers, colors, on_open, on_play, on_menu, round=False):
        bg, fg, muted, accent = colors
        super().__init__(master, bg=bg)
        self.covers = covers
        self.on_open, self.on_play, self.on_menu = on_open, on_play, on_menu
        self._fg, self._muted, self._accent, self._bg = fg, muted, accent, bg
        self._on_accent = "#000000"      # the ▶ on the accent-coloured play button
        self.round = round               # circles instead of squares (artists), except in a wall

        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, yscrollincrement=24)
        self.scroll = ttk.Scrollbar(self, orient="vertical", command=self._yview)
        self.canvas.configure(yscrollcommand=self.scroll.set)
        self.scroll.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)

        self.albums = []                 # list of dicts: key, title, artist, year, count
        self._cols = 1
        self.wall, self.size, self.four = False, "normal", False      # see set_look()
        self.cover = SIZES[self.size]    # in a wall this depends on the width of the window
        self._cell_w = self._cell_h = self.cover    # including spacing and text
        self._pad = PAD
        self._play_r = 22                # the play button's
        self._mask = self._placeholder = None
        self._shade = None               # the darker cover under the mouse, in a wall
        self._pictures = OrderedDict()   # album key -> PIL picture, at least as large as it's shown (LRU cache)
        self._image_items = {}           # album index -> canvas image item
        self._photos = OrderedDict()     # album key -> PhotoImage (LRU cache)
        self._no_cover = set()           # album keys known to have no cover
        self._pending = {}               # album key -> Future
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="album-covers")
        self._hover = None
        self._polling = False
        self._layout_job = None
        self._shortened = {}             # (text, font) -> the text as it fits, see _short()
        self._short_for = None
        self.empty_text = "No albums yet"

        self.canvas.bind("<Configure>", lambda e: self._schedule_layout())
        self.canvas.bind("<Motion>", self._on_motion)
        self.canvas.bind("<Leave>", lambda e: self._set_hover(None))
        self.canvas.bind("<Button-1>", self._on_click)
        self.canvas.bind("<Button-3>", self._on_right_click)
        self.canvas.bind("<MouseWheel>", self._on_wheel)

    # ------------------------------------------------------------ public
    def set_albums(self, albums):
        """Show these albums (already sorted/filtered by the app)."""
        self.albums = albums
        self._no_cover.clear()           # new covers may have been found since
        self._layout()

    def set_look(self, wall, size, four=False):
        """wall: only the covers, right against each other. size: one of SIZES. four: items with
        four "covers" show those four in one square (but not in a circle)."""
        four = four and (wall or not self.round)
        if (wall, size, four) != (self.wall, self.size, self.four):
            self.wall, self.size, self.four = wall, size, four
            self._pictures.clear()       # those may be too small now
            self._photos.clear()
            self._no_cover.clear()       # (covers may have been found since)
            for future in self._pending.values():
                future.cancel()
            self._pending.clear()
            self.canvas.yview_moveto(0)
            self._layout()

    def _cover_key(self, item):
        """What picture to show: an album key, None, or ("four", and four album keys) (see set_look)."""
        if self.four and len(item.get("covers", ())) == 4:
            return ("four", *item["covers"])
        return item.get("cover", item["key"])

    def _picture(self, key, size):
        """Load a picture (on a worker thread): one album's cover, or four in one square. Of the four,
        one that can't be read leaves the others: then just the first that can."""
        if isinstance(key, tuple) and key[:1] == ("file",):     # a picture of their own (artists)
            try:
                with Image.open(key[1]) as image:
                    return ImageOps.fit(image.convert("RGB"), (size, size), Image.LANCZOS)
            except Exception:
                return None
        if not _four(key):
            return self.covers.album_image(key, size)
        half, albums = -(-size // 2), key[1:]
        quarters = [self.covers.album_image(album, half) for album in albums]
        if None in quarters:
            return next((self.covers.album_image(album, size) for album, q in zip(albums, quarters) if q), None)
        square = Image.new("RGB", (2 * half, 2 * half))
        for i, quarter in enumerate(quarters):
            square.paste(quarter.convert("RGB"), ((i % 2) * half, (i // 2) * half))
        return square

    @staticmethod
    def _subtitle(item):
        sub = item.get("subtitle")
        return item["artist"] + (f" · {item['year']}" if item["year"] else "") if sub is None else sub

    def _shape(self, image):
        """Cut a cover into a circle on the grid's background colour."""
        size = image.width
        if self._mask is None or self._mask.width != size:
            mask = Image.new("L", (size * 4, size * 4), 0)
            ImageDraw.Draw(mask).ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
            self._mask = mask.resize((size, size), Image.LANCZOS)  # drawn big, then shrunk: smooth edge
        background = Image.new("RGB", (size, size), self._bg)
        background.paste(image.convert("RGB"), (0, 0), self._mask)
        return background

    def _fit(self, picture):
        """A picture in the size the covers have now."""
        size = (self.cover, self.cover)
        return picture if picture.size == size else picture.resize(size, Image.LANCZOS)

    def _photo(self, key):
        """The cover as it's shown, or None if it isn't loaded (yet)."""
        if key in self._photos:
            self._photos.move_to_end(key)
        elif key in self._pictures:
            image = self._fit(self._pictures[key])
            self._photos[key] = ImageTk.PhotoImage(self._shape(image) if self.round and not self.wall else image)
        return self._photos.get(key)

    def recolor(self, bg_changed, accent_only=False):
        """The theme changed (the colour attributes are already updated)."""
        if accent_only:                  # only the play button over the covers uses the accent
            c = self.canvas
            for item in c.find_withtag("play"):
                c.itemconfigure(item, fill=self._accent if c.type(item) == "oval" else self._on_accent)
            return
        self.configure(bg=self._bg)
        self.canvas.configure(bg=self._bg)
        self._placeholder = None
        if bg_changed and self.round:
            self._photos.clear()         # round pictures are cut out on the old background
        if self.winfo_ismapped():
            self._layout()

    def forget_cover(self, key):
        for cache in (self._photos, self._pictures):
            for old in [k for k in cache if k == key or _four(k) and key in k]:
                del cache[old]
        self._no_cover = {k for k in self._no_cover if k != key and not (_four(k) and key in k)}

    def scroll_to_top(self):
        self.canvas.yview_moveto(0)
        self._load_visible()

    # ------------------------------------------------------------ layout
    def _short(self, text, font, room):
        """short(), remembered: measuring every name takes long, and while a library is loading the
        grid is drawn over and over."""
        key = text, font.name
        if key not in self._shortened:
            self._shortened[key] = short(text, font, room)
        return self._shortened[key]

    def _schedule_layout(self):
        if self._layout_job is not None:
            self.after_cancel(self._layout_job)
        self._layout_job = self.after(60, self._layout)

    def _layout(self):
        self._layout_job = None
        c = self.canvas
        c.delete("all")
        self._image_items.clear()
        self._hover = None
        title_font, sub_font = (tkfont.nametofont(name, self) for name in (LIST_BOLD, SMALL))
        title_h = title_font.metrics("linespace")
        if self.wall:
            # As many as fit at about this size, and then just large enough to fill the whole width.
            width = max(c.winfo_width(), WALL_SIZES[self.size])
            self._cols = max(1, round(width / WALL_SIZES[self.size]))
            cover = self._cell_w = self._cell_h = -(-width // self._cols)
            self._pad = 0
        else:
            cover = SIZES[self.size]
            self._cell_w, self._pad = cover + 28, PAD
            width = max(c.winfo_width(), self._cell_w + PAD)
            self._cell_h = cover + 8 + title_h + 2 + sub_font.metrics("linespace") + 20
            self._cols = max(1, (width - PAD) // self._cell_w)
        if cover != self.cover:
            self.cover = cover
            self._photos.clear()         # made again from the pictures
            self._placeholder = None
        look = self.wall, cover, *(f.actual(what) for f in (title_font, sub_font) for what in ("family", "size"))
        if look != self._short_for:
            self._shortened.clear()
            self._short_for = look
        if not self.albums:
            c.create_text(width // 2, 80, text=self.empty_text, fill=self._muted, font=LIST)
            c.configure(scrollregion=(0, 0, width, 160))
            return
        if self.wall:
            self._draw_wall(title_font)
        else:
            if self._placeholder is None:
                image = self.covers._placeholder(cover)
                self._placeholder = ImageTk.PhotoImage(self._shape(image) if self.round else image)
            for i, album in enumerate(self.albums):
                x, y = self._cell_xy(i)
                self._image_items[i] = c.create_image(x, y, image=self._placeholder, anchor="nw")
                c.create_text(x, y + cover + 8, anchor="nw", text=self._short(album["title"], title_font, cover + 10),
                              fill=self._fg, font=LIST_BOLD)
                c.create_text(x, y + cover + 10 + title_h, anchor="nw",
                              text=self._short(self._subtitle(album), sub_font, cover + 10), fill=self._muted, font=SMALL)
        rows = (len(self.albums) + self._cols - 1) // self._cols
        c.configure(scrollregion=(0, 0, width, self._pad + rows * self._cell_h))
        # Hover overlay: a play button, moved onto whichever cover the mouse is over. In a wall the cover gets
        # darker too, with the album's name on it.
        if self.wall:
            c.create_image(0, 0, anchor="nw", tags=("hover", "shade"), state="hidden")
            c.create_text(0, 0, anchor="nw", fill="#ffffff", font=LIST_BOLD, tags=("hover", "name"), state="hidden")
            c.create_text(0, 0, anchor="nw", fill="#d0d3dc", font=SMALL, tags=("hover", "artist"), state="hidden")
        r = self._play_r = max(14, min(22, cover * 22 // 150))
        c.create_oval(0, 0, 2 * r, 2 * r, fill=self._accent, outline="", tags=("hover", "play"), state="hidden")
        c.create_text(r + 2, r, text="▶", fill=self._on_accent, font=("Segoe UI", r * 14 // 22, "bold"),
                      tags=("hover", "play"), state="hidden")
        self._load_visible()

    def _draw_wall(self, title_font):
        """Under each cover is a square with the album's name: that's what's left where there's no cover."""
        c, cover = self.canvas, self.cover
        square, text = self.covers.placeholder_colors
        lines = max(1, (cover - 16) // title_font.metrics("linespace") - 1)
        for i, album in enumerate(self.albums):
            x, y = self._cell_xy(i)
            c.create_rectangle(x, y, x + cover - 1, y + cover - 1, fill=square, outline=self._bg)
            c.create_text(x + cover // 2, y + cover // 2, width=cover - 16, justify="center", fill=text, font=SMALL,
                          text=self._short(album["title"], title_font, min(3, lines) * (cover - 16) * 0.8))
            self._image_items[i] = c.create_image(x, y, anchor="nw")

    def _cell_xy(self, i):
        row, col = divmod(i, self._cols)
        return self._pad + col * self._cell_w, self._pad + row * self._cell_h

    def _index_at(self, x, y):
        cx, cy = self.canvas.canvasx(x), self.canvas.canvasy(y)
        pad, cover = self._pad, self.cover
        col, row = int((cx - pad) // self._cell_w), int((cy - pad) // self._cell_h)
        if cx < pad or cy < pad or col >= self._cols:
            return None, False
        i = row * self._cols + col
        if i >= len(self.albums):
            return None, False
        x0, y0 = self._cell_xy(i)
        if not self.wall and not (x0 <= cx <= x0 + cover and y0 <= cy <= y0 + self._cell_h - 16):
            return None, False  # in the gap between albums
        # Is the pointer on the play button (bottom-right corner of the cover)?
        left, top = self._play_xy(i)
        size = 2 * self._play_r
        return i, left - 4 <= cx <= left + size and top - 4 <= cy <= top + size

    def _play_xy(self, i):
        """The top left corner of the play button on this cover."""
        x0, y0 = self._cell_xy(i)
        right = x0 + self.cover
        if self.wall:                    # (the last ones can be cut off a few pixels by the edge)
            right = min(right, self.canvas.winfo_width())
        return right - 2 * self._play_r - 8, y0 + self.cover - 2 * self._play_r - 8

    # ------------------------------------------------------------ covers
    def _visible_range(self):
        top = self.canvas.canvasy(0)
        bottom = top + self.canvas.winfo_height()
        first_row = max(0, int((top - self._pad) // self._cell_h))
        last_row = int((bottom - self._pad) // self._cell_h) + 1   # plus one row of look-ahead
        return first_row * self._cols, min(len(self.albums), (last_row + 1) * self._cols)

    def _load_visible(self):
        start, end = self._visible_range()
        wanted = {self._cover_key(self.albums[i]) for i in range(start, end)}
        for key, future in list(self._pending.items()):   # scrolled past: don't bother
            if key not in wanted and future.cancel():
                del self._pending[key]
        for i in range(start, end):
            key = self._cover_key(self.albums[i])
            if key is None:
                continue  # nothing to show but the placeholder
            photo = self._photo(key)
            if photo is not None:
                self.canvas.itemconfigure(self._image_items[i], image=photo)
            elif key not in self._no_cover and key not in self._pending:
                size = round(WALL_SIZES[self.size] * 1.4) if self.wall else SIZES[self.size]
                self._pending[key] = self._pool.submit(self._picture, key, max(size, self.cover))
        if self._pending and not self._polling:
            self._polling = True
            self.after(40, self._poll)

    def _poll(self):
        done = [k for k, f in self._pending.items() if f.done()]
        for key in done:
            future = self._pending.pop(key)
            image = None if future.cancelled() else future.result()
            if image is None:
                self._no_cover.add(key)
                continue
            self._pictures[key] = image
            self._photos.pop(key, None)
        if done:
            start, end = self._visible_range()
            for i in range(start, end):
                key = self._cover_key(self.albums[i])
                if i in self._image_items and key in self._pictures:
                    self._pictures.move_to_end(key)
                    self.canvas.itemconfigure(self._image_items[i], image=self._photo(key))
            if self.wall and self._hover is not None and self._cover_key(self.albums[self._hover]) in done:
                self._shade_cover(self._hover)      # it was pointed at before it was loaded
            room = max(CACHE_SIZE, 2 * (end - start))       # (a large window full of small ones)
            for cache in (self._pictures, self._photos):
                while len(cache) > room:
                    cache.popitem(last=False)
        if self._pending:
            self.after(40, self._poll)
        else:
            self._polling = False

    # ------------------------------------------------------------ input
    def _yview(self, *args):
        self.canvas.yview(*args)
        self._load_visible()

    def _on_wheel(self, event):
        self.canvas.yview_scroll(int(-event.delta / 40), "units")
        self._load_visible()
        self._on_motion(event)           # another album is under the mouse now

    def _set_hover(self, i):
        if i == self._hover:
            return
        self._hover = i
        c = self.canvas
        if i is None:
            c.itemconfigure("hover", state="hidden")
            c.configure(cursor="")
            return
        if self.wall:
            self._shade_cover(i)
        button = c.find_withtag("play")
        if button:
            (left, top), (x, y) = c.coords(button[0])[:2], self._play_xy(i)
            c.move("play", x - left, y - top)
        c.itemconfigure("hover", state="normal")
        c.tag_raise("hover")
        c.configure(cursor="hand2")

    def _shade_cover(self, i):
        c, album = self.canvas, self.albums[i]
        x, y = self._cell_xy(i)
        picture = self._pictures.get(self._cover_key(album))
        dark = Image.new("RGB", (self.cover, self.cover), "#0c0d10")
        if picture is not None:
            dark = Image.blend(self._fit(picture), dark, 0.72)
        self._shade = ImageTk.PhotoImage(dark)
        c.itemconfigure("shade", image=self._shade)
        c.coords("shade", x, y)
        edge = max(6, self.cover // 14)
        title_font, sub_font = (tkfont.nametofont(name, self) for name in (LIST_BOLD, SMALL))
        room = min(self.cover, c.winfo_width() - x) - 2 * edge
        c.itemconfigure("name", text=short(album["title"], title_font, room))
        c.coords("name", x + edge, y + edge)
        c.itemconfigure("artist", text=short(self._subtitle(album), sub_font, room))
        c.coords("artist", x + edge, y + edge + title_font.metrics("linespace"))

    def _on_motion(self, event):
        i, _ = self._index_at(event.x, event.y)
        self._set_hover(i)

    def _on_click(self, event):
        i, on_play = self._index_at(event.x, event.y)
        if i is None:
            return
        key = self.albums[i]["key"]
        (self.on_play if on_play else self.on_open)(key)

    def _on_right_click(self, event):
        i, _ = self._index_at(event.x, event.y)
        if i is not None:
            self.on_menu(self.albums[i]["key"], event)

    def close(self):
        self._pool.shutdown(wait=False, cancel_futures=True)
