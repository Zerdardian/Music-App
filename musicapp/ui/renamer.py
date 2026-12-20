"""Right-click › Rename files…: new file names from the song info, with a preview before anything happens."""

import os
import tkinter as tk
from tkinter import ttk

from ..core import renaming
from . import fonts
from .fields import FieldMenu
from .playlistfiles import _Dialog

RED, YELLOW = "#e5484d", "#e0a100"
ADD = (("Track", "{track}"), ("Disc", "{disc}"), ("Title", "{title}"), ("Artist", "{artist}"), ("Album", "{album}"),
       ("Album artist", "{album artist}"), ("Year", "{year}"))
WORDS = [("track", "the track number"), ("disc", "the disc number"), ("title", "the title"), ("artist", "the artist"),
         ("album", "the album"), ("album artist", "the artist of the album"), ("year", "the year")]
SAYS = {renaming.SAME: ("Already called this", "same"),
        renaming.NO_TITLE: ("No title: stays as it is", "warn"),
        renaming.EMPTY: ("No song info for this name: stays as it is", "warn"),
        renaming.TOO_LONG: ("Name too long: stays as it is", "warn"),
        renaming.TAKEN: ("Another file has this name: stays", "bad"),
        renaming.STEAM: ("Steam soundtrack: left out", "same")}
LEFT_OUT = '?*"<>|'
ROWS = 8


class RenameFiles(_Dialog):
    """Returns (pattern, digits, {old path: new path}), or None when cancelled."""

    def __init__(self, app, paths, choice):
        super().__init__(app, "Rename files")
        self.paths = list(paths)
        self.metas = {p: app.meta.get(p, {}) for p in self.paths}
        self.plan = []
        self._job = None
        c = self.colors
        n = len(self.paths)
        albums = {(m.get("album") or "").strip() for m in self.metas.values()}
        folders = {os.path.dirname(p) for p in self.paths}
        where = albums.pop() if len(albums) == 1 and "" not in albums else \
            os.path.basename(next(iter(folders))) if len(folders) == 1 else ""
        self.heading(f"{n:,} {'song' if n == 1 else 'songs'}" + (f" · {where}" if where else ""))

        # ---- the new name
        grid = self.grid = ttk.Frame(self.page)
        grid.pack(fill="x", pady=(14, 0))
        grid.columnconfigure(1, weight=1)
        ttk.Label(grid, text="New name", style="Muted.TLabel").grid(row=0, column=0, sticky="w", padx=(0, 12))
        box = tk.Frame(grid, bg=c["BG"], highlightthickness=1, highlightbackground=c["TRACK_BG"],
                       highlightcolor=c["ACCENT"])
        box.grid(row=0, column=1, sticky="ew")
        self.pattern = tk.StringVar(self.win, choice.get("pattern") or renaming.DEFAULT)
        self.entry = tk.Entry(box, textvariable=self.pattern, bg=c["BG"], fg=c["FG"], relief="flat",
                              insertbackground=c["FG"], font=("Consolas", 11), width=36)
        self.entry.pack(fill="x", padx=8, ipady=5)
        FieldMenu(self.entry, WORDS, c)
        types = {os.path.splitext(p)[1].lower() for p in self.paths}
        ttk.Label(grid, text=types.pop() if len(types) == 1 else "", style="Muted.TLabel").grid(
            row=0, column=2, sticky="w", padx=(6, 8))
        menu = tk.Menu(self.win, tearoff=False)
        for pattern in renaming.EXAMPLES:
            menu.add_command(label=pattern, command=lambda p=pattern: self._use(p))
        examples = ttk.Button(grid, text="Examples ▾", width=len("Examples ▾") + 1,
                              command=lambda: menu.tk_popup(examples.winfo_rootx(),
                                                            examples.winfo_rooty() + examples.winfo_height()))
        examples.grid(row=0, column=3, sticky="w")

        add = ttk.Frame(grid)
        add.grid(row=1, column=1, columnspan=3, sticky="w", pady=(8, 0))
        ttk.Label(add, text="Add:", style="Muted.TLabel", font=fonts.SMALL).pack(side="left", padx=(0, 6))
        for label, word in ADD:
            ttk.Button(add, text=label, command=lambda w=word: self._add(w), width=len(label) + 2,
                       padding=(4, 1)).pack(
                side="left", padx=(0, 4))

        ttk.Label(grid, text="Track as", style="Muted.TLabel").grid(row=2, column=0, sticky="w", pady=(12, 0))
        digits = ttk.Frame(grid)
        digits.grid(row=2, column=1, columnspan=3, sticky="w", pady=(12, 0))
        self.digits = tk.IntVar(self.win, choice.get("digits", 2))
        for d in renaming.DIGITS:
            ttk.Radiobutton(digits, text="1".zfill(d), variable=self.digits, value=d,
                            command=self._later).pack(side="left", padx=(0, 18))
        self.error = ttk.Label(self.page, text="", foreground=RED, font=fonts.SMALL)

        # ---- preview
        self.section("Preview")
        frame = tk.Frame(self.page, bg=c["PANEL"])
        frame.pack(fill="x")
        tree = self.tree = ttk.Treeview(frame, columns=("now", "to", "new"), show="headings",
                                        height=min(ROWS, n), selectmode="none")
        for col, text, width, stretch in (("now", "Now", 250, True), ("to", "", 26, False),
                                          ("new", "Becomes", 330, True)):
            tree.heading(col, text=text, anchor="w")
            tree.column(col, width=width, anchor="w", stretch=stretch)
        tree.tag_configure("same", foreground=c["MUTED"])
        tree.tag_configure("warn", foreground=YELLOW)
        tree.tag_configure("bad", foreground=RED)
        if n > ROWS:
            bar = ttk.Scrollbar(frame, orient="vertical", style="Side.Vertical.TScrollbar", command=tree.yview)
            tree.configure(yscrollcommand=bar.set)
            bar.pack(side="right", fill="y")
        tree.pack(side="left", fill="x", expand=True)
        self.summary = ttk.Label(self.page, text="", style="Muted.TLabel", font=fonts.SMALL, wraplength=600,
                                 justify="left")
        self.summary.pack(anchor="w", pady=(8, 0))

        self.buttons("Rename files")
        self.win.bind("<Return>", lambda e: self.done())
        self.pattern.trace_add("write", lambda *a: self._later())
        self._show()
        self.entry.icursor("end")
        self.entry.focus_set()

    # ---------------------------------------------------------------- the name
    def _use(self, pattern):
        self.pattern.set(pattern)
        self.entry.icursor("end")
        self.entry.focus_set()

    def _add(self, word):
        """A word goes where the cursor is, with a space before it when it's needed."""
        at = self.entry.index("insert")
        text = self.pattern.get()
        gap = " " if at and not text[:at].endswith((" ", "-", "(", "[", "_", ".")) else ""
        self.entry.insert(at, gap + word)
        self.entry.focus_set()

    def _later(self):
        """Many songs: the preview waits until typing stops for a moment."""
        if self._job is not None:
            self.win.after_cancel(self._job)
        self._job = self.win.after(120 if len(self.paths) > 300 else 1, self._show)

    # ---------------------------------------------------------------- the preview
    def _show(self):
        self._job = None
        pattern, digits = self.pattern.get(), self.digits.get()
        unknown = renaming.unknown_words(pattern)
        tree = self.tree
        tree.delete(*tree.get_children())
        if unknown:
            self.error.configure(text=f"“{{{unknown[0]}}}” isn't song info: use track, disc, title, artist, album, "
                                      "album artist or year.")
            self.error.pack(anchor="w", pady=(8, 0), after=self.grid)
            self.plan = []
            self.summary.configure(text="")
            self._button(0)
            return
        self.error.pack_forget()
        self.plan = renaming.plan(self.paths, self.metas, pattern, digits)
        words = {renaming.WORDS[w.strip().lower()] for w in renaming._WORD.findall(pattern)}
        for path, new, what in self.plan:
            if what == renaming.NEW:
                gone = sorted({ch for f in words for ch in str(self.metas[path].get(f) or "") if ch in LEFT_OUT})
                note = f"   (the {' '.join('“' + ch + '”' for ch in gone)} left out)" if gone else ""
                tree.insert("", "end", values=(os.path.basename(path), "→", os.path.basename(new) + note))
            else:
                text, tag = SAYS[what]
                tree.insert("", "end", values=(os.path.basename(path), "", text), tags=(tag,))
        counts = {}
        for _p, _n, what in self.plan:
            counts[what] = counts.get(what, 0) + 1
        new = counts.get(renaming.NEW, 0)
        if new == len(self.plan):
            text = (f"{'This file gets' if new == 1 else f'{new:,} files get'} a new name. "
                    f"{'It stays' if new == 1 else 'They stay'} in the same folder, and keep{'s' if new == 1 else ''} "
                    "the file type. Playlists, Favourites, play counts and the rest move along.")
        else:
            stay = sum(counts.get(w, 0) for w in (renaming.NO_TITLE, renaming.EMPTY, renaming.TOO_LONG,
                                                   renaming.TAKEN))
            parts = [f"{new:,} {'file gets' if new == 1 else 'files get'} a new name"]
            if counts.get(renaming.SAME):
                parts.append(f"{counts[renaming.SAME]:,} already {'has' if counts[renaming.SAME] == 1 else 'have'} it")
            if stay:
                parts.append(f"{stay:,} {'stays' if stay == 1 else 'stay'} as {'it is' if stay == 1 else 'they are'}")
            if counts.get(renaming.STEAM):
                parts.append(f"{counts[renaming.STEAM]:,} left out")
            text = " · ".join(parts)
        self.summary.configure(text=text)
        self._button(new)

    def _button(self, new):
        self.main_button.configure(text=f"Rename {new:,} file{'' if new == 1 else 's'}" if new else "Rename files",
                                   state="normal" if new else "disabled")

    def done(self):
        if self._job is not None:
            self.win.after_cancel(self._job)
            self._show()
        moves = {p: n for p, n, what in self.plan if what == renaming.NEW}
        if not moves:
            return
        self.result = (self.pattern.get().strip(), self.digits.get(), moves)
        self.close()
