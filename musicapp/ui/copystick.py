"""The window "Copy to a USB stick or phone" (see core/copystick.py): which lists, to which stick, how, and the copying."""

import os
import tkinter as tk
from tkinter import filedialog, ttk

from ..core import copystick as cs
from . import fonts

COLUMN = 300
EVERY = 3000            # ms between looks for sticks


def _inside(path, folder):
    try:
        return os.path.commonpath([os.path.normcase(path), os.path.normcase(folder)]) == os.path.normcase(folder)
    except ValueError:
        return False


class CopyWindow:
    def __init__(self, app, lists, ticked=(), by_hand=()):
        """lists: [(key, name, view)]; ticked: keys ticked at the start; by_hand: songs chosen by hand."""
        self.app, self.lists, self.by_hand = app, lists, list(by_hand)
        c = self.c = app._palette
        self.job, self.folder, self._look, self._poll = None, None, None, None
        self._songs = {}                                     # key -> its songs (asked once)
        self.state = None                                    # (done, total, text) from the job
        win = self.win = tk.Toplevel(app.root, bg=c["BG"])
        win.withdraw()
        win.title("Copy to a USB stick or phone")
        win.resizable(False, False)
        win.transient(app.root)
        win.bind("<Escape>", lambda e: self.close())
        win.protocol("WM_DELETE_WINDOW", self.close)
        page = ttk.Frame(win, padding=(24, 16, 24, 16))
        page.pack(fill="both", expand=True)
        ttk.Label(page, text="Copy to a USB stick or phone", font=("Segoe UI Semibold", 14)).pack(anchor="w")
        ttk.Label(page, text="It remembers what you chose for each stick, so next time it's one click.",
                  style="Muted.TLabel", font=fonts.SMALL).pack(anchor="w", pady=(0, 12))
        cols = ttk.Frame(page)
        cols.pack(fill="both")
        what, to, how = (ttk.Frame(cols, width=COLUMN) for _ in range(3))
        for i, col in enumerate((what, to, how)):
            col.grid(row=0, column=i, sticky="n", padx=(0 if i == 0 else 24, 0))
        self._what(what, set(ticked))
        self._to(to)
        self._how(how)

        self.bar = ttk.Frame(page)
        self.bar.pack(fill="x", pady=(14, 0))
        self.cancel = ttk.Button(self.bar, text="Cancel", command=self.close)
        self.cancel.pack(side="right")
        self.go = ttk.Button(self.bar, text="Copy", style="Accent.TButton", command=self.start)
        self.go.pack(side="right", padx=(0, 8))
        self.why = ttk.Label(self.bar, text="", style="Muted.TLabel", font=fonts.SMALL)
        self.why.pack(side="left")

        self._find_drives()
        self.count()
        win.update_idletasks()
        root = app.root
        win.geometry(f"+{max(0, root.winfo_rootx() + (root.winfo_width() - win.winfo_reqwidth()) // 2)}"
                     f"+{max(0, root.winfo_rooty() + max(0, root.winfo_height() - win.winfo_reqheight()) // 4)}")
        win.deiconify()
        win.focus_set()

    # ------------------------------------------------------------ the columns
    def _head(self, parent, text, top=0):
        ttk.Label(parent, text=text, style="Muted.TLabel", font=fonts.SIDE_HEAD).pack(anchor="w", pady=(top, 6))

    def _note(self, parent, text, top=6):
        ttk.Label(parent, text=text, style="Muted.TLabel", font=fonts.SMALL, wraplength=COLUMN,
                  justify="left").pack(anchor="w", pady=(top, 0))

    def _row(self, parent, text, var, values, width=24):
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=2)
        ttk.Label(row, text=text, width=11).pack(side="left")
        box = ttk.Combobox(row, textvariable=var, values=values, state="readonly", width=width)
        box.pack(side="left")
        box.bind("<<ComboboxSelected>>", lambda e: self.count())
        return box

    def _what(self, col, ticked):
        c = self.c
        self._head(col, "WHAT")
        holder = tk.Frame(col, bg=c["BG"])
        holder.pack(fill="x")
        canvas = tk.Canvas(holder, bg=c["BG"], highlightthickness=0, width=COLUMN, height=260)
        inner = ttk.Frame(canvas)
        canvas.create_window(0, 0, window=inner, anchor="nw")
        canvas.pack(side="left")
        self.ticks = {}
        for key, name, view in self.lists:
            var = tk.BooleanVar(self.win, key in ticked)
            self.ticks[key] = var
            box = ttk.Checkbutton(inner, text=name, variable=var, command=self.count)
            box.pack(anchor="w", pady=1)
            box.view = view
        inner.update_idletasks()
        high = inner.winfo_reqheight()
        canvas.configure(height=min(260, max(40, high)), scrollregion=(0, 0, COLUMN, high))
        if high > 260:
            bar = ttk.Scrollbar(holder, orient="vertical", command=canvas.yview)
            bar.pack(side="left", fill="y")
            canvas.configure(yscrollcommand=bar.set)
            for part in (canvas, inner, *inner.winfo_children()):
                part.bind("<MouseWheel>", lambda e: canvas.yview_scroll(-1 if e.delta > 0 else 1, "units"))
        self.hand = tk.BooleanVar(self.win, bool(self.by_hand))
        if self.by_hand:
            ttk.Checkbutton(col, text=f"Also the songs I chose by hand ({len(self.by_hand)})", variable=self.hand,
                            command=self.count).pack(anchor="w", pady=(6, 0))
        self._note(col, "Also from a playlist's right-click menu, from songs (right-click › Copy to a USB stick or phone…) "
                        "and from All music.", 10)
        self.total = ttk.Label(col, text="", font=fonts.LIST_BOLD)
        self.total.pack(anchor="w", pady=(10, 0))
        self._note(col, "The same song in two lists counts once.", 0)

    def _to(self, col):
        c = self.c
        self._head(col, "TO")
        self.drive_box = tk.Frame(col, bg=c["BG"], highlightthickness=1, highlightbackground=c["TRACK_BG"])
        self.drive_box.pack(fill="x")
        self.drive_rows, self.found = [], []
        self._note(col, "Sticks and SD cards show up by themselves. A phone that shows a drive letter works too. Most Android "
                        "phones on USB don't (Windows shows them only in Explorer): pick a folder and copy that with your "
                        "phone's own app.", 8)
        self._head(col, "ON IT", 14)
        self.folders = tk.StringVar(self.win, cs.FOLDERS["artist"])
        self._row(col, "Folders", self.folders, list(cs.FOLDERS.values()))
        self.m3u = tk.StringVar(self.win, "As .m3u files")
        self._row(col, "Playlists", self.m3u, ["As .m3u files", "No playlist files"])

    def _how(self, col):
        self._head(col, "FORMAT")
        self.format = tk.StringVar(self.win, cs.FORMATS["fit"])
        self._row(col, "Songs", self.format, list(cs.FORMATS.values()), 28)
        self._note(col, "Leaves MP3, AAC and M4A as they are and makes MP3 of the rest (FLAC, OPUS…), for car radios and "
                        "older players. Or: all as they are, or everything as MP3." +
                   ("" if cs.has_ffmpeg() else " Making MP3 needs ffmpeg, a free program: without it, songs are copied as "
                                               "they are."), 2)
        self.quality = tk.StringVar(self.win, "320 kbps")
        self._row(col, "MP3 quality", self.quality, [f"{q} kbps" for q in cs.QUALITIES]).master.pack_configure(pady=(6, 2))
        self._head(col, "KEEP IT IN STEP", 12)
        self.only_new = tk.BooleanVar(self.win, True)
        ttk.Checkbutton(col, text="Next time: only copy what's new or changed", variable=self.only_new).pack(anchor="w")
        self.remove = tk.BooleanVar(self.win, False)
        ttk.Checkbutton(col, text="Remove what's no longer in these lists", variable=self.remove).pack(anchor="w", pady=(2, 0))
        self._note(col, "Only removes songs it put there itself, never your own files on the stick. Your songs and Steam "
                        "soundtracks are only read, never changed.", 2)
        self.progress = tk.Frame(col, bg=self.c["PANEL"], padx=12, pady=10)
        self.p_head = tk.Label(self.progress, text="", bg=self.c["PANEL"], fg=self.c["FG"], font=fonts.LIST_BOLD, anchor="w")
        self.p_head.pack(fill="x")
        self.p_bar = tk.Canvas(self.progress, height=6, width=COLUMN - 24, bg=self.c["TRACK_BG"], highlightthickness=0)
        self.p_bar.pack(fill="x", pady=(7, 0))
        self.p_text = tk.Label(self.progress, text="", bg=self.c["PANEL"], fg=self.c["MUTED"], font=fonts.SMALL, anchor="w",
                               justify="left", wraplength=COLUMN - 24)
        self.p_text.pack(fill="x", pady=(6, 0))
        row = self.p_buttons = tk.Frame(self.progress, bg=self.c["PANEL"])
        row.pack(fill="x", pady=(8, 0))
        ttk.Button(row, text="Stop", command=self.stop).pack(side="left")
        ttk.Button(row, text="Hide (goes on)", command=self.hide).pack(side="left", padx=(8, 0))

    # ------------------------------------------------------------ sticks
    def _find_drives(self):
        found = cs.drives()
        if [f[0] for f in found] != [f[0] for f in self.found] or not self.drive_rows:
            self.found = found
            self._draw_drives()
        self._look = self.win.after(EVERY, self._find_drives)

    def _draw_drives(self):
        c = self.c
        for row in self.drive_rows:
            row.destroy()
        self.drive_rows = []
        roots = [f[0] for f in self.found]
        if self.folder and _is_drive(self.folder) and self.folder not in roots:
            self.folder = None                                   # pulled out
        for root, label, free, total in self.found:
            name = label or ("SD card or stick")
            self._drive_row(f"▣  {root[:2]}  {name} · {cs.gb(free)} free of {cs.gb(total)}", root)
        if not self.found:
            self._drive_row("No stick found yet: put one in", None, muted=True)
        if self.folder and not _is_drive(self.folder):
            shown = self.folder if len(self.folder) <= 40 else "…" + self.folder[-39:]
            self._drive_row(f"▸  {shown}", self.folder)
        self._drive_row("▸  Another folder…", "", muted=True)
        if self.folder is None and self.found and len(self.found) == 1:
            self.choose(self.found[0][0])
        self._light()

    def _drive_row(self, text, folder, muted=False):
        c = self.c
        row = tk.Label(self.drive_box, text=text, bg=c["BG"], fg=c["MUTED"] if muted else c["FG"], anchor="w",
                       font=fonts.SMALL, padx=10, pady=6, cursor="hand2" if folder is not None else "")
        row.pack(fill="x")
        row.folder = folder
        if folder is not None:
            row.bind("<ButtonRelease-1>", lambda e: self.choose(folder))
        self.drive_rows.append(row)

    def _light(self):
        c = self.c
        for row in self.drive_rows:
            on = row.folder and self.folder and os.path.normcase(row.folder) == os.path.normcase(self.folder)
            row.configure(bg=c["TRACK_BG"] if on else c["BG"],
                          fg=c["ACCENT"] if on else (c["MUTED"] if not row.folder else c["FG"]))

    def choose(self, folder):
        if folder == "":
            folder = filedialog.askdirectory(parent=self.win, title="Copy to which folder?")
            if not folder:
                return
            folder = os.path.normpath(folder)
        self.folder = folder
        saved = cs.read_mark(folder).get("choices")
        if isinstance(saved, dict):
            self._apply(saved)
        self._draw_drives() if not any(r.folder == folder for r in self.drive_rows) else self._light()
        self.count()

    def _apply(self, saved):
        lists = saved.get("lists")
        if isinstance(lists, list):
            for key, var in self.ticks.items():
                var.set(key in lists)
        for var, names, key in ((self.folders, cs.FOLDERS, "folders"), (self.format, cs.FORMATS, "format")):
            if saved.get(key) in names:
                var.set(names[saved[key]])
        self.m3u.set("As .m3u files" if saved.get("playlists", "m3u") == "m3u" else "No playlist files")
        if saved.get("quality") in cs.QUALITIES:
            self.quality.set(f"{saved['quality']} kbps")
        self.only_new.set(saved.get("only_new", True) is not False)
        self.remove.set(saved.get("remove") is True)

    # ------------------------------------------------------------ what it comes to
    def choices(self):
        back = lambda names, var: next((k for k, v in names.items() if v == var.get()), next(iter(names)))
        how = back(cs.FORMATS, self.format)
        return {"lists": [k for k, v in self.ticks.items() if v.get()], "folders": back(cs.FOLDERS, self.folders),
                "playlists": "m3u" if self.m3u.get().startswith("As") else "none",
                "format": how if cs.has_ffmpeg() else "keep", "quality": int(self.quality.get().split()[0]),
                "only_new": self.only_new.get(), "remove": self.remove.get()}

    def chosen(self):
        """[(name, songs)] of the ticked lists (only songs that are there)."""
        out = []
        for key, name, view in self.lists:
            if self.ticks[key].get():
                if key not in self._songs:
                    self._songs[key] = [p for p in self.app._list_songs(view) if p in self.app.meta]
                out.append((name, self._songs[key]))
        if self.by_hand and self.hand.get():
            out.append(("Chosen by hand", [p for p in self.by_hand if p in self.app.meta]))
        return out

    def count(self):
        if self.job is not None:
            return
        c, lists = self.choices(), self.chosen()
        songs = {p for _, s in lists for p in s}
        size = sum(cs.size_of(p, c["format"], c["quality"], self.app.meta) for p in songs)
        self.total.configure(text=f"{len(songs):,} song{'' if len(songs) == 1 else 's'} · {cs.gb(size) if songs else '0 MB'}")
        why = ""
        if not songs:
            why = "Tick a list first."
        elif not self.folder:
            why = "Choose a stick or a folder."
        elif self._ours(self.folder):
            why = "That folder has songs of your library in it: choose another one."
        else:
            try:
                had = cs.read_mark(self.folder).get("files") or {}
                there = sum(os.path.getsize(os.path.join(self.folder, r)) for r in had if os.path.exists(os.path.join(self.folder, r)))
                free = cs.shutil.disk_usage(self.folder).free + (there if c["only_new"] else 0)
                if size > free:
                    why = f"Doesn't fit: {cs.gb(size)} for {cs.gb(free)} free."
            except OSError:
                why = "Can't reach that folder."
        self.why.configure(text=why)
        self.go.configure(text=f"Copy {len(songs):,} song{'' if len(songs) == 1 else 's'}" if songs else "Copy",
                          state="disabled" if why else "normal")

    def _ours(self, folder):
        """A folder of the library itself (copying there would add every song twice)."""
        if any(_inside(folder, f) or _inside(f, folder) for f in getattr(self.app, "folders", ())):
            return True
        return any(_inside(p, folder) for p in list(self.app.meta)[:20000]) and not cs.read_mark(folder)

    # ------------------------------------------------------------ copying
    def start(self):
        self.count()
        if str(self.go.cget("state")) == "disabled":
            return
        c = self.choices()
        self.go.configure(state="disabled")
        self.cancel.configure(text="Close")
        self.progress.pack(fill="x", pady=(12, 0))
        self.p_buttons.pack(fill="x", pady=(8, 0))
        self.state, self.ended = (0, 1, ""), None
        meta = {p: dict(self.app.meta[p]) for _, s in self.chosen() for p in s}
        self.job = cs.Job(self.folder, self.chosen(), meta, c, self._progress, self._finished)
        self.job.start()
        self._tick()

    def _progress(self, done, total, text):           # (from the job's thread)
        self.state = (done, total, text)

    def _finished(self, result):                     # (from the job's thread)
        self.ended = result

    def _tick(self):
        if not self.win.winfo_exists():
            return
        done, total, text = self.state
        r = self.job.result
        self.p_head.configure(text=f"Copying {min(done + 1, total):,} of {total:,}" if total else "Looking…")
        self.p_bar.delete("all")
        self.p_bar.update_idletasks()
        width = self.p_bar.winfo_width()
        self.p_bar.create_rectangle(0, 0, int(width * done / max(1, total)), 6, fill=self.c["ACCENT"], width=0)
        parts = [text] if text else []
        if r["skipped"]:
            parts.append(f"{r['skipped']:,} already there (skipped)")
        if r["made"]:
            parts.append(f"{r['made']:,} made into MP3")
        self.p_text.configure(text=" · ".join(parts))
        if self.ended is not None:
            return self._done(self.ended)
        self._poll = self.win.after(200, self._tick)

    def _done(self, r):
        where = self.folder[:2] if _is_drive(self.folder) else os.path.basename(self.folder.rstrip("\\/")) or self.folder
        bits = [f"{r['copied'] + r['made']:,} copied"]
        if r["skipped"]:
            bits.append(f"{r['skipped']:,} were there already")
        if r["removed"]:
            bits.append(f"{r['removed']:,} removed")
        if r["failed"]:
            bits.append(f"{len(r['failed']):,} couldn't be copied")
        text = ("Stopped: " if r["stopped"] else "Done: ") + ", ".join(bits)
        self.p_head.configure(text=text)
        self.p_text.configure(text="\n".join(f"{os.path.basename(s) or 'The stick'}: {why}" for s, why in r["failed"][:4]))
        self.p_bar.delete("all")
        self.p_bar.create_rectangle(0, 0, self.p_bar.winfo_width(), 6, fill=self.c["ACCENT"], width=0)
        self.job = None
        self.p_buttons.pack_forget()
        self.count()
        self.app._flash(f"{text} ({where})", 8000)
        if self.win.state() == "withdrawn":
            self.close()

    def stop(self):
        if self.job is not None:
            self.job.stop()

    def hide(self):
        self.win.withdraw()

    def lift(self, ticked=()):
        for key in ticked:
            if key in self.ticks:
                self.ticks[key].set(True)
        self.win.deiconify()
        self.win.lift()
        self.win.focus_set()
        self.count()

    def close(self):
        if self.job is not None:
            self.hide()                      # it goes on; the player says when it's done
            return
        for job in (self._look, self._poll):
            if job:
                self.win.after_cancel(job)
        if self.win.winfo_exists():
            self.win.destroy()
        self.app.copy_window = None


def _is_drive(folder):
    return bool(folder) and len(folder) <= 3 and folder[1:2] == ":"
