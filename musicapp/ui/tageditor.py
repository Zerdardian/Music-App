"""The "Edit song info" window: change tags and the cover of one or more songs."""

import io
import os
import tkinter as tk
from tkinter import filedialog, ttk

from PIL import Image, ImageTk

from ..core.filenames import from_folders, guess, is_steam
from ..core.tags import FIELDS, TagError, prepare_cover
from . import fonts
from .playlistfiles import _Dialog

LABELS = {"title": "Title", "artist": "Artist", "album": "Album", "albumartist": "Album artist",
          "tracknumber": "Track", "discnumber": "Disc", "year": "Year", "genre": "Genre"}
NUMBERS = ("tracknumber", "discnumber", "year")   # short fields that only take digits
COVER = 132
NAMED = ("title", "album", "tracknumber", "discnumber", "year", "albumartist")   # in the order they're named


def _text(meta, field):
    value = meta.get(field, "")
    if field in ("tracknumber", "discnumber"):
        return str(value) if value else ""
    return str(value or "")


def _short(path):
    folder = os.path.basename(os.path.dirname(path))
    return f"…\\{folder}\\{os.path.basename(path)}" if folder else path


class TagEditor:
    def __init__(self, app, paths, colors):
        self.app = app
        self.paths = list(paths)
        self.bg, self.panel, self.fg, self.muted, self.accent, self.track_bg = colors
        self.cover = None          # None = keep, "remove", or (bytes, mime)
        self._photo = None
        self.per_song = {}         # filled in from file names: path -> {field: value}
        self._filling = False      # (setting fields from the names: that's not typing)
        self._undo = None
        self.hints, self.boxes, self.marks = {}, {}, {}

        win = self.win = tk.Toplevel(app.root, bg=self.bg)
        many = len(self.paths) > 1
        self.many = many
        win.title(f"Edit info of {len(self.paths)} songs" if many else "Edit song info")
        win.transient(app.root)
        win.resizable(True, False)
        win.minsize(560, 0)
        win.bind("<Escape>", lambda e: self.win.destroy())
        win.bind("<Return>", lambda e: self.save())

        body = ttk.Frame(win, padding=(20, 18, 20, 6))
        body.pack(fill="both", expand=True)

        # ---- cover column
        left = ttk.Frame(body)
        left.grid(row=0, column=0, sticky="n", padx=(0, 18))
        self.cover_label = tk.Label(left, bg=self.panel, width=COVER, height=COVER, bd=0)
        self.cover_label.pack()
        self.cover_note = ttk.Label(left, text="", style="Muted.TLabel", wraplength=COVER,
                                    justify="center")
        self.cover_note.pack(pady=(4, 6))
        ttk.Button(left, text="Change cover…", command=self.pick_cover).pack(fill="x")
        ttk.Button(left, text="Remove cover", command=self.remove_cover).pack(fill="x", pady=(6, 0))

        # ---- fields
        form = ttk.Frame(body)
        form.grid(row=0, column=1, sticky="nsew")
        body.columnconfigure(1, weight=1)
        form.columnconfigure(1, weight=1)
        metas = [app.meta[p] for p in self.paths]
        self.vars, self.dirty, self.entries = {}, set(), {}
        row = 0
        for field in FIELDS:
            values = {_text(m, field) for m in metas}
            mixed = len(values) > 1
            var = tk.StringVar(value="" if mixed else values.pop())
            self.vars[field] = var
            ttk.Label(form, text=LABELS[field], style="Muted.TLabel").grid(
                row=row, column=0, sticky="w", pady=3, padx=(0, 12))
            box = tk.Frame(form, bg=self.panel, highlightthickness=1,
                           highlightbackground=self.track_bg, highlightcolor=self.accent)
            entry = tk.Entry(box, textvariable=var, bg=self.panel, fg=self.fg, relief="flat",
                             insertbackground=self.fg, font=("Segoe UI", 10),
                             width=8 if field in NUMBERS else 40)
            entry.pack(fill="x", padx=6, ipady=4)
            box.grid(row=row, column=1, sticky="w" if field in NUMBERS else "ew", pady=3)
            self.entries[field], self.boxes[field] = entry, box
            self.marks[field] = ttk.Label(form, text="", foreground=self.accent, background=self.bg,
                                          font=fonts.SMALL)
            self.marks[field].grid(row=row, column=2, sticky="w", padx=(8, 0))
            if mixed:
                self._placeholder(field, "Keep different values" if field not in NUMBERS else "Keep")
            var.trace_add("write", lambda *a, f=field: self._typed(f))
            row += 1
        self.error = ttk.Label(form, text="", foreground="#ff6b6b", background=self.bg)
        self.error.grid(row=row, column=0, columnspan=3, sticky="w", pady=(6, 0))

        # ---- what was filled in from the file names (only then)
        self.fill_area = ttk.Frame(win, padding=(20, 4, 20, 0))
        strip = tk.Frame(self.fill_area, bg=self.panel)
        strip.pack(fill="x")
        self.fill_text = tk.Label(strip, text="", bg=self.panel, fg=self.fg, font=("Segoe UI", 9),
                                  anchor="w", justify="left", wraplength=460)
        self.fill_text.pack(side="left", padx=12, pady=8)
        self.undo_label = tk.Label(strip, text="Undo", bg=self.panel, fg=self.accent, font=("Segoe UI", 9),
                                   cursor="hand2")
        self.undo_label.pack(side="right", padx=12)
        self.undo_label.bind("<Button-1>", lambda e: self.undo())
        self.brackets_var = tk.BooleanVar(win, False)
        self.brackets_check = ttk.Checkbutton(self.fill_area, text="", variable=self.brackets_var,
                                              command=self._brackets_changed)

        # ---- bottom
        bottom = ttk.Frame(win, padding=(20, 8, 20, 18))
        bottom.pack(fill="x", side="bottom")
        self.named = [p for p in self.paths if not is_steam(p)]
        self.bottom = bottom
        self.fill_button = ttk.Button(bottom, text="Fill in from the file names" if many else
                                      "Fill in from the file name", command=self.fill)
        self.fill_button.pack(side="left")
        if not self.named:
            self.fill_button.state(["disabled"])
        where = (_short(self.paths[0]) if not many else f"{len(self.paths)} files") if self.named else \
            "Steam's soundtrack files are left as they are"
        self.where_text = where
        self.where = ttk.Label(bottom, text=where, style="Muted.TLabel", wraplength=260, font=fonts.SMALL)
        self.where.pack(side="left", padx=(10, 0))
        self.save_button = ttk.Button(bottom, text="Save", style="Accent.TButton", command=self.save)
        self.save_button.pack(side="right")
        self.cancel_button = ttk.Button(bottom, text="Cancel", command=win.destroy)
        self.cancel_button.pack(side="right", padx=8)
        self.saving = False

        self._show_cover()
        win.update_idletasks()
        # Centre over the main window.
        x = app.root.winfo_rootx() + (app.root.winfo_width() - win.winfo_width()) // 2
        y = app.root.winfo_rooty() + (app.root.winfo_height() - win.winfo_height()) // 3
        win.geometry(f"+{max(0, x)}+{max(0, y)}")
        self.entries["title"].focus_set()
        self.entries["title"].select_range(0, "end")
        win.grab_set()

    def _placeholder(self, field, text):
        """Grey hint shown while a field is empty (mixed values, or different ones from the file names)."""
        entry, var = self.entries[field], self.vars[field]
        if field in self.hints:
            self.hints[field][1] = text
            self.hints[field][0].configure(text=text)
            self._show_hint(field)
            return
        hint = tk.Label(entry.master, text=text, bg=self.panel, fg=self.muted,
                        font=("Segoe UI", 10, "italic"), cursor="xterm")
        hint.bind("<Button-1>", lambda e: entry.focus_set())
        self.hints[field] = [hint, text]
        var.trace_add("write", lambda *a: self._show_hint(field))
        self._show_hint(field)

    def _show_hint(self, field):
        if field not in self.hints:
            return
        hint = self.hints[field][0]
        if self.vars[field].get():
            hint.place_forget()
        else:
            hint.place(in_=self.entries[field], x=1, rely=0.5, anchor="w")

    def _typed(self, field):
        """A field was changed by hand: that wins over what the file names said."""
        if self._filling:
            return
        self.dirty.add(field)
        if any(field in values for values in self.per_song.values()):
            for values in self.per_song.values():
                values.pop(field, None)
            self._mark(field, False)

    def _set(self, field, value):
        self._filling = True
        try:
            self.vars[field].set(value)
        finally:
            self._filling = False

    def _mark(self, field, on):
        self.boxes[field].configure(highlightbackground=self.accent if on else self.track_bg)
        self.marks[field].configure(text=("from the file names" if self.many else "from the file name") if on else "")

    # ------------------------------------------------------------ from the file names
    def fill(self):
        if not self.named:
            return
        if self.many:
            found = FillNames(self.app, self.named, len(self.paths) - len(self.named)).ask()
            try:
                self.win.grab_set()
            except tk.TclError:
                pass
            if not found:
                return
        else:
            path = self.named[0]
            found = {path: guess(path, brackets=self.brackets_var.get())}
            found[path].pop("albumartist", None)    # (the folder above isn't always the artist: only when asked)
            if not found[path]:
                self.error.configure(text="There's nothing to fill in from this file name.")
                return
        self._apply(found)

    def _apply(self, found):
        if self._undo is None:
            self._undo = ({f: v.get() for f, v in self.vars.items()}, set(self.dirty),
                          {f: h[1] for f, h in self.hints.items()})
        self.undo(keep=True)
        self.per_song = {p: dict(v) for p, v in found.items()}
        fields = [f for f in NAMED if any(f in v for v in found.values())]
        for field in fields:
            values = {v.get(field) for v in found.values()}
            self.dirty.discard(field)
            if len(values) == 1 and None not in values:
                self._set(field, values.pop())
            else:
                self._set(field, "")
                self._placeholder(field, "Per song" if field in NUMBERS else "Different for each song, from the file names")
            self._mark(field, True)
        named = ", ".join(LABELS[f].lower() for f in fields)
        if self.many:
            text = f"Filled in from the file names of {len(found):,} songs: {named}. Nothing is saved until you press Save."
        else:
            text = f"Filled in from the file name: {named}. Nothing is saved until you press Save."
        self.fill_text.configure(text=text)
        self.fill_area.pack(fill="x")
        self._show_brackets()
        self.error.configure(text="")

    def _show_brackets(self):
        if self.many or not self.per_song:
            self.brackets_check.pack_forget()
            return
        folders = from_folders(self.named[0])
        if "album" in self.per_song[self.named[0]] and folders.get("album_brackets", "") != folders.get("album"):
            self.brackets_check.configure(text=f"Keep what's in brackets in the album: “{folders['album_brackets']}”")
            self.brackets_check.pack(anchor="w", pady=(6, 0))
        else:
            self.brackets_check.pack_forget()

    def _brackets_changed(self):
        path = self.named[0] if self.named else None
        if path in self.per_song and "album" in self.per_song[path]:
            folders = from_folders(path)
            album = folders["album_brackets"] if self.brackets_var.get() else folders["album"]
            self.per_song[path]["album"] = album
            self._set("album", album)

    def undo(self, keep=False):
        """Put back what was there before the file names were used (keep: only clear the marks)."""
        if self._undo is None:
            return
        values, dirty, hints = self._undo
        for field in NAMED:
            self._mark(field, False)
            self._set(field, values[field])
            if field in self.hints:
                if field in hints:
                    self._placeholder(field, hints[field])
                else:
                    self.hints[field][0].place_forget()
                    self.hints.pop(field)
        self.dirty = set(dirty)
        self.per_song = {}
        if not keep:
            self._undo = None
            self.fill_area.pack_forget()

    # ------------------------------------------------------------ cover
    def _show_cover(self):
        app = self.app
        image, note = None, ""
        if self.cover == "remove":
            note = "The picture will be removed from the file" + ("s" if len(self.paths) > 1 else "")
            if any(app.covers.folder_cover_of(p) for p in self.paths):
                note += " (a cover image in the folder is still used)"
        elif self.cover is not None:
            image = Image.open(io.BytesIO(self.cover[0]))
            note = "New cover (saved into the file" + ("s)" if len(self.paths) > 1 else ")")
        else:
            keys = {app.track_album[p] for p in self.paths}
            if len(keys) == 1:
                image = app.covers.album_image(keys.pop(), COVER)
                note = "" if image else "No cover"
            else:
                note = "Songs from different albums"
        if image is not None:
            image = image.convert("RGB")
            w, h = image.size
            side = min(w, h)
            image = image.crop(((w - side) // 2, (h - side) // 2, (w + side) // 2, (h + side) // 2))
            self._photo = ImageTk.PhotoImage(image.resize((COVER, COVER), Image.LANCZOS))
        else:
            self._photo = self.app.covers.make_placeholder(COVER)
        self.cover_label.configure(image=self._photo, width=COVER, height=COVER)
        self.cover_note.configure(text=note)

    def pick_cover(self):
        path = filedialog.askopenfilename(
            parent=self.win, title="Choose a cover picture",
            filetypes=[("Pictures", "*.jpg *.jpeg *.png *.webp *.bmp *.gif"), ("All files", "*.*")])
        if not path:
            return
        try:
            self.cover = prepare_cover(path)
        except TagError as exc:
            self.error.configure(text=str(exc))
            return
        self.error.configure(text="")
        self._show_cover()

    def remove_cover(self):
        self.cover = "remove"
        self._show_cover()

    # ------------------------------------------------------------ save
    def save(self):
        changes = {f: self.vars[f].get().strip() for f in FIELDS if f in self.dirty}
        for field in NUMBERS:
            value = changes.get(field, "")
            if value and not value.isdigit():
                self.error.configure(text=f"{LABELS[field]} must be a number (or empty).")
                self.entries[field].focus_set()
                return
            if field in changes and value:
                changes[field] = str(int(value))  # "07" -> "7"
        per_song = {p: {f: v for f, v in values.items() if f not in changes}
                    for p, values in self.per_song.items()}
        per_song = {p: v for p, v in per_song.items() if v}
        if not changes and self.cover is None and not per_song:
            self.win.destroy()
            return
        if self.saving:
            return
        if len(self.paths) == 1:
            self.win.configure(cursor="watch")
            self.win.update()
            failed = self.app.apply_tag_changes(self.paths, changes, self.cover, per_song=per_song)
            self.win.configure(cursor="")
            self._saved(failed)
            return
        # More songs: a few at a time, with how far it is.
        self.saving = True
        self._busy(True)
        self.app.apply_tag_changes(self.paths, changes, self.cover, per_song=per_song,
                                   progress=self._progress, done=self._saved)

    def _busy(self, on):
        for button in (self.save_button, self.cancel_button, self.fill_button):
            button.state(["disabled"] if on else ["!disabled"])
        if not self.named:
            self.fill_button.state(["disabled"])
        if on:
            style = ttk.Style(self.win)
            style.configure("Saving.Horizontal.TProgressbar", troughcolor=self.panel, background=self.accent,
                            bordercolor=self.panel, lightcolor=self.accent, darkcolor=self.accent, thickness=6)
            self.bar = ttk.Progressbar(self.bottom, style="Saving.Horizontal.TProgressbar", length=160,
                                       maximum=len(self.paths), mode="determinate")
            self.fill_button.pack_forget()      # (the bar takes its place, so the window keeps its size)
            self.where.pack_configure(padx=(0, 0))
            self.bar.pack(side="left", padx=(12, 0), after=self.where)
            self.where.configure(text=f"Saving 0 of {len(self.paths):,}…")
            self.win.configure(cursor="watch")
            self.win.protocol("WM_DELETE_WINDOW", lambda: None)     # (not halfway)
            self.win.unbind("<Escape>")
        else:
            self.bar.destroy()
            self.fill_button.pack(side="left", before=self.where)
            self.where.pack_configure(padx=(10, 0))
            self.where.configure(text=self.where_text)
            self.win.configure(cursor="")
            self.win.protocol("WM_DELETE_WINDOW", self.win.destroy)
            self.win.bind("<Escape>", lambda e: self.win.destroy())

    def _progress(self, count):
        if self.win.winfo_exists():
            self.bar.configure(value=count)
            self.where.configure(text=f"Saving {count:,} of {len(self.paths):,}…")

    def _saved(self, failed):
        if not self.win.winfo_exists():
            return
        if self.saving:
            self.saving = False
            self._busy(False)
        if failed:
            lines = [f"• {os.path.basename(p)}: {msg}" for p, msg in failed[:6]]
            if len(failed) > 6:
                lines.append(f"…and {len(failed) - 6} more")
            self.error.configure(text="Couldn't change:\n" + "\n".join(lines))
            return
        self.win.destroy()


class FillNames(_Dialog):
    """Many songs: what their file names and folders say, to choose from before it's filled in.
    Returns {path: {field: value}}, or None."""

    def __init__(self, app, paths, steam=0):
        super().__init__(app, "Fill in from the file names")
        self.paths = paths
        self.names = {p: guess(p) for p in paths}
        self.folders = {p: from_folders(p) for p in paths}
        folders = {os.path.dirname(p) for p in paths}
        one = len({self.folders[p].get("album_brackets") for p in paths}) == 1
        name = os.path.basename(next(iter(folders))) if len(folders) == 1 else ""
        self.heading(f"{len(paths):,} songs · {name}" if name else f"{len(paths):,} songs from {len(folders):,} folders")

        self.section("The same for all of them (from the folder)" if one else "From each song's folder")
        self.ticks = {}
        row = ttk.Frame(self.page)
        row.pack(fill="x")
        self.album_check = self._tick(row, "album", True)
        self._tick(row, "year", True)
        row = ttk.Frame(self.page)
        row.pack(fill="x", pady=(4, 0))
        self._tick(row, "albumartist", False, "the folder above it")
        self.brackets = tk.BooleanVar(self.win, False)
        if any(f.get("album") != f.get("album_brackets") for f in self.folders.values()):
            ttk.Checkbutton(row, text="Keep what's in brackets in the album", variable=self.brackets,
                            command=self._labels).pack(side="left", anchor="n", padx=(0, 22))

        self.section("For each song (from its file name)")
        row = ttk.Frame(self.page)
        row.pack(fill="x")
        for field in ("tracknumber", "title", "discnumber"):
            self._tick(row, field, True)

        frame = tk.Frame(self.page, bg=self.colors["PANEL"])
        frame.pack(fill="x", pady=(10, 0))
        discs = any("discnumber" in v for v in self.names.values())
        columns = ("file", "track", "title") + (("disc",) if discs else ())
        tree = self.tree = ttk.Treeview(frame, columns=columns, show="headings", height=min(6, len(paths)),
                                        selectmode="none")
        for col, text, width in (("file", "File", 230), ("track", "Track", 54), ("title", "Title", 200),
                                 ("disc", "Disc", 44)):
            if col in columns:
                tree.heading(col, text=text, anchor="w")
                tree.column(col, width=width, anchor="w", stretch=col != "track")
        for p in paths:
            v = self.names[p]
            tree.insert("", "end", values=(os.path.basename(p), v.get("tracknumber", ""), v.get("title", ""))
                        + ((v.get("discnumber", ""),) if discs else ()))
        if len(paths) > 6:
            bar = ttk.Scrollbar(frame, orient="vertical", style="Side.Vertical.TScrollbar", command=tree.yview)
            tree.configure(yscrollcommand=bar.set)
            bar.pack(side="right", fill="y")
        tree.pack(side="left", fill="x", expand=True)
        if steam:
            ttk.Label(self.page, text=f"{steam:,} of Steam's soundtrack files {'is' if steam == 1 else 'are'} "
                                      "left out, as everywhere in the player.", style="Muted.TLabel",
                      font=fonts.SMALL).pack(anchor="w", pady=(8, 0))
        self._labels()
        self.buttons("Use these")

    def _tick(self, row, field, on, sub=None):
        found = [v[field] for v in self.names.values() if v.get(field)]
        var = tk.BooleanVar(self.win, on and bool(found))
        cell = ttk.Frame(row)
        cell.pack(side="left", anchor="n", padx=(0, 22))
        check = ttk.Checkbutton(cell, text=LABELS[field], variable=var)
        check.pack(anchor="w")
        if not found:
            check.state(["disabled"])
            sub = "none found"
        if sub:
            ttk.Label(cell, text=sub, style="Muted.TLabel", font=fonts.SMALL).pack(anchor="w", padx=(24, 0))
        self.ticks[field] = (var, check, bool(found))
        return check

    def _album(self, p):
        f = self.folders[p]
        return f.get("album_brackets") if self.brackets.get() else f.get("album")

    def _labels(self):
        """The ticks of what comes from the folder say what it is, when it's the same for all."""
        for field in ("album", "year", "albumartist"):
            var, check, found = self.ticks[field]
            values = {(self._album(p) if field == "album" else self.names[p].get(field)) for p in self.paths}
            values.discard(None)
            if len(values) == 1:
                check.configure(text=f"{LABELS[field]}: {values.pop()}")
            elif values:
                check.configure(text=f"{LABELS[field]}: {len(values):,} different")

    def done(self):
        out = {}
        for p in self.paths:
            values = {}
            for field, (var, _check, found) in self.ticks.items():
                if not var.get():
                    continue
                value = self._album(p) if field == "album" else self.names[p].get(field)
                if value:
                    values[field] = value
            if values:
                out[p] = values
        self.result = out
        self.close()
