"""On top of an artist's songs: their picture, name, numbers, a few lines about them, Play / Shuffle /
Edit info…, and their albums as a row of covers. In a lower window there's no row of albums, and in a low one
(such as Compact) also a smaller picture and one line of text."""

import queue
import threading
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from PIL import Image, ImageDraw, ImageOps, ImageTk

from . import fonts
from .fonts import short

PICTURE, SMALL_PICTURE = 150, 84        # pixels
ALBUM = 92                              # pixels, of a cover in the row
ALBUM_GAP = 12
# By the height of the song area's column: below SMALL a small picture, one line and no albums; below FULL no albums.
SMALL, FULL = 460, 700
TEXT_LINES, SMALL_TEXT_LINES = 2, 1


def fit_lines(text, font, width, lines):
    """As much of the text as fits on this many lines of this width, and whether that's all of it."""
    words, out, line = text.split(), [], ""
    for i, word in enumerate(words):
        test = f"{line} {word}".strip()
        if font.measure(test) <= width or not line:
            line = test
            continue
        out.append(line)
        if len(out) == lines:
            last = out[-1]
            while last and font.measure(last + " … More") > width:
                last = last.rsplit(" ", 1)[0] if " " in last else last[:-1]
            out[-1] = last + " …"
            return "\n".join(out), False
        line = word
    out.append(line)
    if len(out) > lines:
        return fit_lines(text, font, width - 1, lines)
    return "\n".join(out), True


def load_picture(app, source, size):
    """On a worker thread: ("file", path) or ("album", album key), as a square PIL picture, or None."""
    kind, value = source
    try:
        if kind == "file":
            with Image.open(value) as image:
                return ImageOps.fit(ImageOps.exif_transpose(image).convert("RGB"), (size, size), Image.LANCZOS)
        return app.covers.album_image(value, size)
    except Exception:
        return None


class ArtistHead:
    def __init__(self, parent, app, on_play, on_shuffle, on_edit, on_album):
        self.app = app
        self.on_album = on_album
        self.frame = ttk.Frame(parent, padding=(16, 10, 16, 0))
        self.key = None
        self.small, self.full = False, True
        self.expanded = False
        self.about = ""
        self._albums = []               # [(album key, title)] in the row
        self._photos = {}               # what's on screen (kept, or Tk forgets them)
        self._results = queue.Queue()
        self._asked = 0                 # which show() the pictures that come back are for
        self._polling = False

        c = app._palette
        top = ttk.Frame(self.frame)
        top.pack(fill="x")
        self.picture = tk.Canvas(top, width=PICTURE, height=PICTURE, bg=c["BG"], highlightthickness=0)
        self.picture.pack(side="left", anchor="n", padx=(0, 22))
        right = self.right = ttk.Frame(top)
        right.pack(side="left", fill="both", expand=True)
        self.kind = ttk.Label(right, text="ARTIST", style="Muted.TLabel", font=fonts.SIDE_HEAD)
        self.kind.pack(anchor="w")
        self.name = ttk.Label(right, font=fonts.VIEW)
        self.name.pack(anchor="w", pady=(0, 2))
        self.numbers = ttk.Label(right, style="Muted.TLabel", font=fonts.SMALL)
        self.numbers.pack(anchor="w")
        text = ttk.Frame(right)
        text.pack(anchor="w", fill="x", pady=(8, 0))
        self.text = ttk.Label(text, justify="left", font=fonts.LIST)
        self.text.pack(side="left", anchor="nw")
        self.more = tk.Label(text, text="More", fg=c["ACCENT"], bg=c["BG"], font=fonts.LIST, cursor="hand2")
        self.more.bind("<Button-1>", lambda e: self._toggle_more())
        buttons = ttk.Frame(right)
        buttons.pack(anchor="w", pady=(10, 0))
        ttk.Button(buttons, text="▶  Play", style="Accent.TButton", command=lambda: on_play(self.key)).pack(side="left")
        ttk.Button(buttons, text="Shuffle", style="Main.TButton", command=lambda: on_shuffle(self.key)).pack(
            side="left", padx=8)
        ttk.Button(buttons, text="Edit info…", style="Main.TButton", command=lambda: on_edit(self.key)).pack(side="left")

        self.albums_head = ttk.Label(self.frame, text="ALBUMS", style="Muted.TLabel", font=fonts.SIDE_HEAD)
        self.row = tk.Canvas(self.frame, height=ALBUM + 24, bg=c["BG"], highlightthickness=0)
        self.row.bind("<Button-1>", self._on_row_click)
        self.row.bind("<Motion>", self._on_row_motion)
        self.row.bind("<Configure>", lambda e: self._draw_row())
        self.right.bind("<Configure>", lambda e: self._show_text())

    # ------------------------------------------------------------ what's shown
    def show(self, key, name, numbers, about, albums, source):
        """Show this artist (also again, after their info changed). albums: [(album key, title)], in the order of
        the songs; source: their picture, ("file", path) or ("album", album key), or None."""
        app = self.app
        if key != self.key:
            self.expanded = False
        self.key, self._shown = key, (key, name, numbers, about, albums, source)
        self._albums = list(albums)
        self.name.configure(text=name)
        self.numbers.configure(text=numbers)
        self.about = about
        self.small, self.full = self._sizes()
        self._layout()
        self._show_text()
        # The pictures, on a thread of their own
        self._asked += 1
        asked = self._asked
        size = SMALL_PICTURE if self.small else PICTURE
        self._draw_picture(None)
        covers = [a for a, _ in self._albums[:12]] if self.full else []
        self._draw_row()

        def work():
            if source is not None:
                self._results.put((asked, "artist", load_picture(app, source, size)))
            for album in covers:
                if asked != self._asked:
                    return
                self._results.put((asked, album, app.covers.album_image(album, ALBUM)))
            self._results.put((asked, "done", None))
        threading.Thread(target=work, daemon=True, name="artist-head").start()
        if not self._polling:
            self._polling = True
            self.frame.after(40, self._poll)

    def resized(self):
        """The window got higher or lower: maybe the other size."""
        if self.key is not None and self._sizes() != (self.small, self.full):
            self.show(*self._shown)

    def _sizes(self):
        height = self.frame.master.winfo_height()
        return height < SMALL, height >= FULL

    def recolor(self):
        c = self.app._palette
        self.more.configure(fg=c["ACCENT"], bg=c["BG"])
        if self.key is not None and self.frame.winfo_ismapped():
            self.show(*self._shown)

    def _layout(self):
        size = SMALL_PICTURE if self.small else PICTURE
        self.picture.configure(width=size, height=size)
        if not self.full or not self._albums:
            self.albums_head.pack_forget()
            self.row.pack_forget()
        else:
            self.albums_head.pack(anchor="w", pady=(12, 6))
            self.row.pack(fill="x")

    def _show_text(self):
        font = tkfont.nametofont(fonts.LIST, self.frame)
        width = max(200, min(self.right.winfo_width(), 720) - 10)
        if not self.about:
            self.text.configure(text="")
            self.more.pack_forget()
            return
        if self.expanded:
            self.text.configure(text=self.about, wraplength=width)
            self.more.configure(text="Less")
            self.more.pack(side="left", anchor="sw", padx=(6, 0))
            return
        text, whole = fit_lines(self.about, font, width - font.measure(" More") - 8,
                                SMALL_TEXT_LINES if self.small else TEXT_LINES)
        self.text.configure(text=text, wraplength=0)
        if whole:
            self.more.pack_forget()
        else:
            self.more.configure(text="More")
            self.more.pack(side="left", anchor="sw", padx=(4, 0))

    def _toggle_more(self):
        self.expanded = not self.expanded
        self._show_text()

    # ------------------------------------------------------------ pictures
    def _round(self, image, size):
        big = Image.new("L", (size * 4, size * 4), 0)
        ImageDraw.Draw(big).ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
        back = Image.new("RGB", (size, size), self.app._palette["BG"])
        back.paste(image.resize((size, size), Image.LANCZOS), (0, 0), big.resize((size, size), Image.LANCZOS))
        return back

    def _draw_picture(self, image):
        size = SMALL_PICTURE if self.small else PICTURE
        if image is None:
            image = self.app.covers.picture_without(size)
        self._photos["artist"] = ImageTk.PhotoImage(self._round(image, size))
        self.picture.delete("all")
        self.picture.create_image(0, 0, anchor="nw", image=self._photos["artist"])

    def _draw_row(self):
        c, colors = self.row, self.app._palette
        c.delete("all")
        width = c.winfo_width()
        fits = max(1, (width + ALBUM_GAP) // (ALBUM + ALBUM_GAP))
        shown = self._albums if len(self._albums) <= fits else self._albums[:fits - 1]
        title_font = tkfont.nametofont(fonts.SMALL, self.frame)
        for i, (album, title) in enumerate(shown):
            x = i * (ALBUM + ALBUM_GAP)
            photo = self._photos.get(album)
            if photo is None:
                c.create_rectangle(x, 0, x + ALBUM - 1, ALBUM - 1, fill=colors["TRACK_BG"], outline="")
            else:
                c.create_image(x, 0, anchor="nw", image=photo)
            c.create_text(x, ALBUM + 4, anchor="nw", text=short(title, title_font, ALBUM), fill=colors["FG"],
                          font=fonts.SMALL)
        if len(shown) < len(self._albums):
            x = len(shown) * (ALBUM + ALBUM_GAP)
            c.create_text(x + 4, ALBUM // 2, anchor="w", fill=colors["MUTED"], font=fonts.SMALL,
                          text=f"and {len(self._albums) - len(shown)} more")
        self._shown_albums = len(shown)

    def _poll(self):
        changed = done = False
        while True:
            try:
                asked, what, image = self._results.get_nowait()
            except queue.Empty:
                break
            if asked != self._asked:
                continue
            if what == "done":
                done = True
            elif what == "artist":
                self._draw_picture(image)
            elif image is not None:
                self._photos[what] = ImageTk.PhotoImage(image.resize((ALBUM, ALBUM), Image.LANCZOS))
                changed = True
        if changed:
            self._draw_row()
        if done:
            self._polling = False
        else:
            self.frame.after(60, self._poll)

    # ------------------------------------------------------------ the row of albums
    def _album_at(self, x, y):
        i = x // (ALBUM + ALBUM_GAP)
        if 0 <= i < getattr(self, "_shown_albums", 0) and x % (ALBUM + ALBUM_GAP) < ALBUM and y < ALBUM + 20:
            return self._albums[i][0]
        return None

    def _on_row_motion(self, event):
        self.row.configure(cursor="hand2" if self._album_at(event.x, event.y) else "")

    def _on_row_click(self, event):
        album = self._album_at(event.x, event.y)
        if album is not None:
            self.on_album(album)
