"""On top of the albums of a game series: a picture of four of their covers, the name, the numbers, and Play / Shuffle /
Edit series…. And the window to change a series or make one."""

import queue
import threading
import tkinter as tk
from tkinter import ttk

from PIL import ImageTk

from ..core.series import split_words
from . import fonts
from .playlistfiles import _Dialog

PICTURE, SMALL_PICTURE = 112, 72        # pixels; the small one in a low window
LOW = 460


class SeriesHead:
    def __init__(self, parent, app, on_play, on_shuffle, on_edit):
        self.app = app
        self.frame = ttk.Frame(parent, padding=(16, 10, 16, 0))
        self.key = None
        self._asked = 0                 # which show() the picture that comes back is for
        self._results = queue.Queue()
        self._polling = False
        self._photo = None
        self._shown = None              # (key, picture, size)
        self.picture = tk.Canvas(self.frame, width=PICTURE, height=PICTURE, bg=app._palette["BG"], highlightthickness=0)
        self.picture.pack(side="left", anchor="n", padx=(0, 20))
        right = ttk.Frame(self.frame)
        right.pack(side="left", fill="both", expand=True)
        self.name = ttk.Label(right, font=fonts.VIEW)
        self.name.pack(anchor="w")
        self.numbers = ttk.Label(right, style="Muted.TLabel", font=fonts.SMALL)
        self.numbers.pack(anchor="w", pady=(2, 0))
        buttons = ttk.Frame(right)
        buttons.pack(anchor="w", pady=(10, 0))
        ttk.Button(buttons, text="▶  Play", style="Accent.TButton", command=lambda: on_play(self.key)).pack(side="left")
        ttk.Button(buttons, text="Shuffle", style="Main.TButton", command=lambda: on_shuffle(self.key)).pack(
            side="left", padx=8)
        ttk.Button(buttons, text="Edit series…", style="Main.TButton", command=lambda: on_edit(self.key)).pack(side="left")

    def _size(self):
        return SMALL_PICTURE if self.frame.master.winfo_height() < LOW else PICTURE

    def show(self, key, name, numbers, picture):
        """picture: what AlbumGrid calls a cover key: an album key, ("four", and four of them), or None."""
        self.key = key
        self.name.configure(text=name)
        self.numbers.configure(text=numbers)
        size = self._size()
        if (key, picture, size) == self._shown:
            return
        self._shown = key, picture, size
        self._asked += 1
        asked = self._asked
        self._draw(self.app.covers.picture_without(size))
        if picture is None:
            return
        threading.Thread(target=lambda: self._results.put((asked, self.app.series_grid._picture(picture, size))),
                         daemon=True, name="series-head").start()
        if not self._polling:
            self._polling = True
            self.frame.after(40, self._poll)

    def resized(self):
        """The window got higher or lower: maybe the other size."""
        if self._shown is not None and self._shown[2] != self._size():
            key, picture, _ = self._shown
            self.show(key, self.name.cget("text"), self.numbers.cget("text"), picture)

    def again(self):
        """The covers or the colours changed: make the picture again the next time."""
        self._shown = None

    def _draw(self, image):
        self.picture.configure(width=image.width, height=image.height)
        self._photo = ImageTk.PhotoImage(image)
        self.picture.delete("all")
        self.picture.create_image(0, 0, anchor="nw", image=self._photo)

    def _poll(self):
        while True:
            try:
                asked, image = self._results.get_nowait()
            except queue.Empty:
                break
            if asked == self._asked:
                self._polling = False
                if image is not None:
                    self._draw(image)
        if self._polling:
            self.frame.after(40, self._poll)


class SeriesEditor(_Dialog):
    """Returns {"name", "words"}, "hide", "delete", or None (Cancel). albums: the album keys to count in; sid: the
    series, or None for a new one; album: the title of the album a new one is made for."""

    def __init__(self, app, series, albums, sid=None, album=None):
        super().__init__(app, "Edit series" if sid else "New series")
        self.series, self.albums, self.sid, self.extra = series, albums, sid, album
        spec = series.all[sid] if sid else {"name": "", "words": []}
        self._job = None
        self.heading("Edit series" if sid else "New series", f"For “{album}”" if album else None)
        self.name_var = tk.StringVar(self.win, spec["name"])
        self.words_var = tk.StringVar(self.win, ", ".join(spec["words"]))
        self.section("Name")
        name_entry = self._entry(self.name_var)
        self.section("Albums with these words belong to it")
        self._entry(self.words_var)
        self.note = ttk.Label(self.page, text="", style="Muted.TLabel", font=fonts.SMALL)
        self.note.pack(anchor="w", pady=(6, 0))

        row = ttk.Frame(self.win, padding=(22, 14, 22, 16))
        row.pack(fill="x")
        if sid:
            own = series.own(sid)
            ttk.Button(row, text="Delete this series" if own else "Hide this series",
                       command=lambda: self._answer("delete" if own else "hide")).pack(side="left")
        self.save_btn = ttk.Button(row, text="Save", style="Accent.TButton", command=self.done)
        self.save_btn.pack(side="right")
        ttk.Button(row, text="Cancel", command=self.close).pack(side="right", padx=8)
        self.win.bind("<Return>", lambda e: self.done())
        for var in (self.name_var, self.words_var):
            var.trace_add("write", lambda *a: self._soon())
        self._check()
        name_entry.focus_set()
        name_entry.icursor("end")

    def _entry(self, var):
        c = self.colors
        entry = tk.Entry(self.page, textvariable=var, width=58, bg=c["BG"], fg=c["FG"], insertbackground=c["FG"],
                         relief="flat", font=fonts.LIST, highlightthickness=1, highlightbackground=c["TRACK_BG"],
                         highlightcolor=c["ACCENT"])
        entry.pack(fill="x", ipady=5)
        return entry

    def _soon(self):
        if self._job is not None:
            self.win.after_cancel(self._job)
        self._job = self.win.after(150, self._check)

    def _check(self):
        self._job = None
        name = " ".join(self.name_var.get().split())
        taken = bool(name) and self.series.named(name, but=self.sid) is not None
        n = self.series.count_with(self.albums, self.sid, split_words(self.words_var.get())) + bool(self.extra)
        self.note.configure(text="There's already a series with this name." if taken else
                            f"More than one: put a comma in between. {n:,} album{'' if n == 1 else 's'} now.")
        self.save_btn.state(["!disabled" if name and not taken else "disabled"])

    def _answer(self, result):
        self.result = result
        self.close()

    def done(self):
        self._check()
        if self.save_btn.instate(["!disabled"]):
            self._answer({"name": " ".join(self.name_var.get().split()), "words": split_words(self.words_var.get())})

    def close(self):
        if self._job is not None:
            self.win.after_cancel(self._job)
            self._job = None
        super().close()
