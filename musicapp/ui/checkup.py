"""The library check-up (see core/checkup.py): a window with what was found, and the questions about albums that
are spelled two ways."""

import time
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from PIL import ImageTk

from ..core.better import poor_songs
from ..core.checkup import CHECKS, one_name, songs_with, spelled_twice
from ..core.duplicates import find_groups
from . import fonts
from .playlistfiles import _count, _Dialog

ICONS = {"broken": "!", "twins": "≈", "artist": "♪", "album": "♪", "track": "#", "year": "○", "cover": "▣",
         "doubles": "⧉", "better": "↑", "silence_end": "✂", "silence_start": "✂", "folders": "▤"}
WIDTH = 560
COVER = 56


def _fit(text, font, width, widget):
    return fonts.short(text, tkfont.nametofont(font, widget), width)


class CheckupWindow:
    def __init__(self, app):
        self.app = app
        c = self.colors = app._palette
        self._job = None
        self.twins = []
        self.counts = {}
        win = self.win = tk.Toplevel(app.root, bg=c["BG"])
        win.withdraw()
        win.title("Library check-up")
        win.resizable(False, False)
        win.transient(app.root)
        win.bind("<Escape>", lambda e: self.close())
        win.protocol("WM_DELETE_WINDOW", self.close)
        page = ttk.Frame(win, padding=(22, 18, 22, 18))
        page.pack(fill="both", expand=True)

        head = ttk.Frame(page)
        head.pack(fill="x", pady=(0, 8))
        self.again = ttk.Button(head, text="Check again", command=self.check)
        self.again.pack(side="right", anchor="n")
        ttk.Label(head, text="Library check-up", font=("Segoe UI Semibold", 13)).pack(anchor="w")
        self.summary = ttk.Label(head, text="", style="Muted.TLabel", font=fonts.SMALL)
        self.summary.pack(anchor="w", pady=(2, 0))

        self.rows = {}
        for kind, (title, sub) in CHECKS.items():
            row = ttk.Frame(page, padding=(0, 8, 0, 8))
            row.pack(fill="x")
            row.columnconfigure(1, weight=1, minsize=WIDTH - 230)
            ttk.Label(row, text=ICONS[kind], style="Accent.TLabel", font=("Segoe UI Symbol", 12), width=3).grid(
                row=0, column=0, rowspan=2)
            ttk.Label(row, text=title, font=fonts.LIST_BOLD).grid(row=0, column=1, sticky="w")
            note = ttk.Label(row, text=sub, style="Muted.TLabel", font=fonts.SMALL)
            note.grid(row=1, column=1, sticky="w")
            count = ttk.Label(row, text="", font=fonts.LIST)
            count.grid(row=0, column=2, rowspan=2, sticky="e", padx=(8, 12))
            button = ttk.Button(row, text="Show", width=11, command=lambda k=kind: self.open(k))
            button.grid(row=0, column=3, rowspan=2)
            tk.Frame(page, bg=c["TRACK_BG"], height=1).pack(fill="x")
            self.rows[kind] = (note, count, button)
        self.steam = tk.BooleanVar(win, app.checkup.without_steam)
        ttk.Checkbutton(page, text="Leave out the Steam soundtracks", variable=self.steam,
                        command=self._steam_changed).pack(anchor="w", pady=(14, 0))
        self._clear("Looking…")
        win.update_idletasks()
        root = app.root
        win.geometry(f"+{max(0, root.winfo_rootx() + (root.winfo_width() - win.winfo_reqwidth()) // 2)}"
                     f"+{max(0, root.winfo_rooty() + max(0, root.winfo_height() - win.winfo_reqheight()) // 4)}")
        win.deiconify()
        win.focus_set()
        self.check()

    # ------------------------------------------------------------ looking
    def _clear(self, text):
        self.summary.configure(text=text)
        for _note, count, button in self.rows.values():
            count.configure(text="")
            button.state(["disabled"])

    def check(self):
        """Look again (once every song is loaded)."""
        if self._job is not None:
            self.win.after_cancel(self._job)
            self._job = None
        app = self.app
        if app.scanning:
            self._clear("Songs are still loading…")
            self._job = self.win.after(500, self.check)
            return
        for kind in CHECKS:
            if kind not in ("twins", "doubles", "better", "silence_end", "silence_start", "folders"):
                self.counts[kind] = len(self._cover_albums()) if kind == "cover" else len(app.songs_to_check(kind))
        self.twins, left = spelled_twice(app.meta, app.album_rows, app.checkup.not_same)
        self.counts["twins"] = len(self.twins)
        self.counts["doubles"] = len(find_groups(app.meta, app.library, app.not_duplicates))
        self.counts["better"] = len(poor_songs(app.meta, app.library, app.better))
        for kind in ("end", "start"):           # (measured with the loops: see Settings › Playback › Endless loop)
            self.counts["silence_" + kind] = len(app.silent_songs(kind))
        self.counts["folders"] = app.tidy_pending()     # (what Tidy up folders would move now)
        tool = self._covers_tool()
        notes = {"cover": "Opens Missing covers" if tool else "The Missing covers plugin can look for them"}
        if not app.better.on:
            notes["better"] = "Not looked at yet: Open to start looking"
        if self.twins:
            notes["twins"] = " and ".join(f"“{s['name']}”" for s in self.twins[0][:2])
        elif left:
            notes["twins"] = f"{left:,} in the Steam soundtracks: those are left as they are"
        for kind, (note, count, button) in self.rows.items():
            n = self.counts[kind]
            note.configure(text=_fit(notes.get(kind, CHECKS[kind][1]), fonts.SMALL, WIDTH - 230, note))
            count.configure(text=f"{n:,}" if n else "None", style="TLabel" if n else "Muted.TLabel")
            button.configure(text="Look at them" if kind == "twins" else "Trim them…" if kind.startswith("silence") else
                             "Open" if kind in ("doubles", "better", "folders") or (kind == "cover" and tool) else "Show")
            button.state(["!disabled" if n or kind == "better" else "disabled"])
        self.summary.configure(text=f"{_count(len(app.library))} checked · today {time.strftime('%H:%M')}")

    def _cover_albums(self):
        """(Missing covers always leaves Steam's albums out.)"""
        return {self.app.track_album[p] for p in self.app.songs_to_check("cover", steam=not self._covers_tool())}

    def _covers_tool(self):
        return self.app.tools.host("covers") is not None

    def _steam_changed(self):
        self.app.checkup.without_steam = self.steam.get()
        self.app.checkup.save()
        self.check()

    # ------------------------------------------------------------ opening what was found
    def open(self, kind):
        app = self.app
        if kind == "twins":
            self._ask_twins()
        elif kind == "doubles":
            self.close()
            app.open_duplicates()
        elif kind == "better":
            self.close()
            app.open_better()
        elif kind == "folders":
            self.close()
            app.open_tidy()
        elif kind.startswith("silence"):
            self.close()
            app.trim_silent(kind[len("silence_"):])
        elif kind == "cover" and self._covers_tool():
            self.close()
            app.tools.show("covers")
        else:
            self.close()
            app.show_view(("check", kind))

    def _ask_twins(self):
        for i, group in enumerate(self.twins):
            answer = OneAlbum(self.app, self.win, group, i + 1, len(self.twins)).ask()
            if answer is None:
                break
            if answer == "differ":
                self.app.checkup.differ(group)
                continue
            changes = one_name(group, answer, self.app.track_album)
            failed = self.app.apply_tag_changes(list(changes), {}, None, per_song=changes)
            if failed:
                self.app._flash(f"Couldn't change {_count(len(failed), 'file')}: {failed[0][1]}")
        if self.win.winfo_exists():
            self.check()
            self.win.focus_set()

    # ------------------------------------------------------------ window
    def lift(self):
        self.win.deiconify()
        self.win.lift()
        self.win.focus_set()
        self.check()

    def close(self):
        if self._job is not None:
            self.win.after_cancel(self._job)
        self.app.checkup_window = None
        self.win.destroy()


class OneAlbum(_Dialog):
    """Is this one album? Returns which spelling to use (its place in the group), "differ", or None."""

    def __init__(self, app, parent, group, number, total):
        super().__init__(app, "Albums spelled two ways")
        self.win.transient(parent)
        self.group = group
        self._photos = []
        self.heading("Is this one album?", f"{number} of {total}" if total > 1 else None)
        # Steam's files can't be changed, so if there are any it's their name.
        steam = next((i for i, s in enumerate(group) if s["fixed"]), None)
        self.choice = tk.IntVar(self.win, steam or 0)
        for i, spelling in enumerate(group):
            row = ttk.Frame(self.page)
            row.pack(fill="x", pady=(14 if i == 0 else 10, 0))
            image = app.covers.album_image(spelling["key"], COVER) or app.covers.picture_without(COVER)
            self._photos.append(ImageTk.PhotoImage(image.resize((COVER, COVER)), master=self.win))
            tk.Label(row, image=self._photos[-1], bg=self.colors["BG"], bd=0).pack(side="left", padx=(0, 12))
            side = ttk.Frame(row)
            side.pack(side="left", fill="x", expand=True)
            ttk.Radiobutton(side, text=_fit(spelling["name"], fonts.LIST, 400, side),
                            variable=self.choice, value=i,
                            state="normal" if steam is None or i == steam else "disabled").pack(anchor="w")
            sub = " · ".join(x for x in (spelling["artist"], _count(len(spelling["songs"])),
                                          "from Steam" if spelling["fixed"] else "") if x)
            ttk.Label(side, text=_fit(sub, fonts.SMALL, 400, side), style="Muted.TLabel",
                      font=fonts.SMALL).pack(anchor="w", padx=(24, 0))
        ttk.Label(self.page, text="The name you pick is written in the songs of the other one.", style="Muted.TLabel",
                  font=fonts.SMALL).pack(anchor="w", pady=(14, 0))
        row = ttk.Frame(self.win, padding=(22, 12, 22, 16))
        row.pack(fill="x")
        ttk.Button(row, text="Cancel", command=self.close).pack(side="left")
        ttk.Button(row, text="Use this name", style="Accent.TButton", command=self.done).pack(side="right")
        ttk.Button(row, text="Not the same", command=self._differ).pack(side="right", padx=8)
        self.win.bind("<Return>", lambda e: self.done())

    def done(self):
        self.result = self.choice.get()
        self.close()

    def _differ(self):
        self.result = "differ"
        self.close()
