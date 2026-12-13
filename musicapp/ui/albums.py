"""A scrollable grid of covers: used for the Albums view and (round) for Artists.

Everything is drawn on one Canvas, so even thousands of items stay cheap.
Covers are only loaded for the items on screen (plus the row below), on a
background thread, and kept in a small cache, so memory stays bounded.

Each item is a dict: key (passed to the callbacks), title, and either a
"subtitle" or artist + year; "cover" is the album key whose picture to show
(defaults to key; None = no picture).
"""

import tkinter as tk
from collections import OrderedDict
from tkinter import font as tkfont
from tkinter import ttk
from concurrent.futures import ThreadPoolExecutor

from PIL import Image, ImageDraw

from .fonts import LIST, LIST_BOLD, SMALL, short

COVER = 150            # cover size in pixels
CELL_W = COVER + 28    # cell width including spacing (the height depends on the font)
PAD = 16
CACHE_SIZE = 300       # covers kept in memory (~27 MB)


class AlbumGrid(tk.Frame):
    def __init__(self, master, covers, colors, on_open, on_play, on_menu, round=False):
        bg, fg, muted, accent = colors
        super().__init__(master, bg=bg)
        self.covers = covers
        self.on_open, self.on_play, self.on_menu = on_open, on_play, on_menu
        self._fg, self._muted, self._accent, self._bg = fg, muted, accent, bg
        self._on_accent = "#000000"      # the ▶ on the accent-coloured play button
        self.round = round               # circles instead of squares (artists)

        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, yscrollincrement=24)
        self.scroll = ttk.Scrollbar(self, orient="vertical", command=self._yview)
        self.canvas.configure(yscrollcommand=self.scroll.set)
        self.scroll.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)

        self.albums = []                 # list of dicts: key, title, artist, year, count
        self._cols = 1
        self._cell_h = COVER + 62
        self._image_items = {}           # album index -> canvas image item
        self._photos = OrderedDict()     # album key -> PhotoImage (LRU cache)
        self._no_cover = set()           # album keys known to have no cover
        self._pending = {}               # album key -> Future
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="album-covers")
        self._placeholder = self._make_placeholder()
        self._hover = None
        self._polling = False
        self._layout_job = None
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

    @staticmethod
    def _cover_key(item):
        return item.get("cover", item["key"])

    def _make_placeholder(self):
        from PIL import ImageTk
        image = self.covers._placeholder(COVER)
        return ImageTk.PhotoImage(self._shape(image) if self.round else image)

    def _shape(self, image):
        """Cut a cover into a circle on the grid's background colour."""
        mask = Image.new("L", (COVER * 4, COVER * 4), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, COVER * 4 - 1, COVER * 4 - 1), fill=255)
        mask = mask.resize((COVER, COVER), Image.LANCZOS)  # drawn big, then shrunk: smooth edge
        background = Image.new("RGB", (COVER, COVER), self._bg)
        background.paste(image.convert("RGB"), (0, 0), mask)
        return background

    def _load_cover(self, key):
        """Runs on a worker thread."""
        image = self.covers.album_image(key, COVER)
        if image is not None and self.round:
            image = self._shape(image)
        return image

    def recolor(self, bg_changed, accent_only=False):
        """The theme changed (the colour attributes are already updated)."""
        if accent_only:                  # only the play button over the covers uses the accent
            c = self.canvas
            for item in c.find_withtag("hover"):
                c.itemconfigure(item, fill=self._accent if c.type(item) == "oval" else self._on_accent)
            return
        self.configure(bg=self._bg)
        self.canvas.configure(bg=self._bg)
        self._placeholder = self._make_placeholder()
        if bg_changed and self.round:
            self._photos.clear()         # round pictures are cut out on the old background
        if self.winfo_ismapped():
            self._layout()

    def forget_cover(self, key):
        self._photos.pop(key, None)
        self._no_cover.discard(key)

    def scroll_to_top(self):
        self.canvas.yview_moveto(0)
        self._load_visible()

    # ------------------------------------------------------------ layout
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
        width = max(c.winfo_width(), CELL_W + PAD)
        title_font, sub_font = (tkfont.nametofont(name, self) for name in (LIST_BOLD, SMALL))
        title_h = title_font.metrics("linespace")
        self._cell_h = COVER + 8 + title_h + 2 + sub_font.metrics("linespace") + 20
        self._cols = max(1, (width - PAD) // CELL_W)
        if not self.albums:
            c.create_text(width // 2, 80, text=self.empty_text, fill=self._muted,
                          font=LIST)
            c.configure(scrollregion=(0, 0, width, 160))
            return
        for i, album in enumerate(self.albums):
            x, y = self._cell_xy(i)
            photo = self._photos.get(self._cover_key(album), self._placeholder)
            self._image_items[i] = c.create_image(x, y, image=photo, anchor="nw")
            c.create_text(x, y + COVER + 8, anchor="nw", text=short(album["title"], title_font, COVER + 10),
                          fill=self._fg, font=LIST_BOLD)
            sub = album.get("subtitle")
            if sub is None:
                sub = album["artist"] + (f" · {album['year']}" if album["year"] else "")
            c.create_text(x, y + COVER + 10 + title_h, anchor="nw",
                          text=short(sub, sub_font, COVER + 10), fill=self._muted, font=SMALL)
        rows = (len(self.albums) + self._cols - 1) // self._cols
        c.configure(scrollregion=(0, 0, width, PAD + rows * self._cell_h))
        # Hover overlay: a green play button, moved onto whichever cover the mouse is over.
        r = 22
        c.create_oval(0, 0, 2 * r, 2 * r, fill=self._accent, outline="", tags=("hover",), state="hidden")
        c.create_text(r + 2, r, text="▶", fill=self._on_accent, font=("Segoe UI", 14, "bold"),
                      tags=("hover",), state="hidden")
        self._load_visible()

    def _cell_xy(self, i):
        row, col = divmod(i, self._cols)
        return PAD + col * CELL_W, PAD + row * self._cell_h

    def _index_at(self, x, y):
        cx, cy = self.canvas.canvasx(x), self.canvas.canvasy(y)
        col, row = int((cx - PAD) // CELL_W), int((cy - PAD) // self._cell_h)
        if cx < PAD or cy < PAD or col >= self._cols:
            return None, False
        i = row * self._cols + col
        if i >= len(self.albums):
            return None, False
        x0, y0 = self._cell_xy(i)
        if not (x0 <= cx <= x0 + COVER and y0 <= cy <= y0 + self._cell_h - 16):
            return None, False  # in the gap between albums
        # Is the pointer on the play button (bottom-right corner of the cover)?
        on_play = (x0 + COVER - 56 <= cx <= x0 + COVER - 8 and y0 + COVER - 56 <= cy <= y0 + COVER - 8)
        return i, on_play

    # ------------------------------------------------------------ covers
    def _visible_range(self):
        top = self.canvas.canvasy(0)
        bottom = top + self.canvas.winfo_height()
        first_row = max(0, int((top - PAD) // self._cell_h))
        last_row = int((bottom - PAD) // self._cell_h) + 1   # plus one row of look-ahead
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
            if key in self._photos:
                self._photos.move_to_end(key)
                self.canvas.itemconfigure(self._image_items[i], image=self._photos[key])
            elif key not in self._no_cover and key not in self._pending:
                self._pending[key] = self._pool.submit(self._load_cover, key)
        if self._pending and not self._polling:
            self._polling = True
            self.after(40, self._poll)

    def _poll(self):
        from PIL import ImageTk
        done = [k for k, f in self._pending.items() if f.done()]
        for key in done:
            future = self._pending.pop(key)
            image = None if future.cancelled() else future.result()
            if image is None:
                self._no_cover.add(key)
                continue
            self._photos[key] = ImageTk.PhotoImage(image)
            while len(self._photos) > CACHE_SIZE:
                self._photos.popitem(last=False)
        if done:
            start, end = self._visible_range()
            for i in range(start, end):
                key = self._cover_key(self.albums[i])
                if key in self._photos and i in self._image_items:
                    self.canvas.itemconfigure(self._image_items[i], image=self._photos[key])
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

    def _set_hover(self, i):
        if i == self._hover:
            return
        self._hover = i
        c = self.canvas
        if i is None:
            c.itemconfigure("hover", state="hidden")
            c.configure(cursor="")
            return
        x0, y0 = self._cell_xy(i)
        coords = c.coords("hover")
        if coords:
            ox, oy = c.coords(c.find_withtag("hover")[0])[:2]
            c.move("hover", x0 + COVER - 52 - ox, y0 + COVER - 52 - oy)
        c.itemconfigure("hover", state="normal")
        c.tag_raise("hover")
        c.configure(cursor="hand2")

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
