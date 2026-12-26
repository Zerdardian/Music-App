"""The Better versions window (see core/better.py): songs that sound poorer than they could, and where a better one is.

A better one comes from your own library first (another format or folder), then from YouTube Music through the YouTube
plugin, only when that's really better (with no YouTube plugin, that part is left out). Nothing better: links to look
for it in a shop (search links only; the player never downloads from those places).

Use this one: the better one takes the poor one's place everywhere (playlists in the same spot, Favourites, plays,
moods and Twitch likes). The old file goes to the Recycle Bin only when that's ticked. This one is fine: never asked
again for that song. Not now: asked again next time. Opened from the library's menu (next to Find duplicates), the
library check-up, or right-click a song › Find a better version…
"""

import logging
import os
import time
import tkinter as tk
import webbrowser
from tkinter import ttk

from ..core import better as B
from . import fonts
from .modal import wait_over

FILTERS = {"better": "with a better one", "all": "all that could sound better", "nothing": "with nothing better found"}
PAGE = 60               # rows shown at once ("Show more" for the next ones)
POOR = "#f0a050"        # what's poor about a song
YOUTUBE = "youtube"
log = logging.getLogger(__name__)


class BetterWindow:
    def __init__(self, app, path=None):
        self.app = app
        c = self.colors = app._palette
        self.first = path               # a song to show at the top (right-click › Find a better version…)
        self.later = set()              # "Not now": left out until the window opens again
        self.items = []                 # what poor_songs() found, with "where" filled in
        self.shown = PAGE
        self._version = None            # of the store, when the list was made
        self._job = None
        self._asking = None             # (path, a YouTube lookup that runs)
        self._downloads = {}            # path -> what the YouTube plugin says ("Downloading…", or why it failed)
        self._closed = False
        win = self.win = tk.Toplevel(app.root, bg=c["BG"])
        win.withdraw()
        win.title("Better versions")
        win.geometry("1060x640")
        win.minsize(860, 420)
        win.transient(app.root)
        win.bind("<Escape>", lambda e: self.close())
        win.protocol("WM_DELETE_WINDOW", self.close)

        head = ttk.Frame(win, padding=(22, 16, 22, 6))
        head.pack(fill="x")
        ttk.Label(head, text="Better versions", font=("Segoe UI Semibold", 15)).pack(side="left")
        self.summary = ttk.Label(head, text="", style="Muted.TLabel")
        self.summary.pack(side="left", padx=12, pady=(6, 0))
        self.filter = tk.StringVar(win, FILTERS["better"])
        box = ttk.Combobox(head, textvariable=self.filter, values=list(FILTERS.values()), state="readonly", width=28)
        box.pack(side="right")
        box.bind("<<ComboboxSelected>>", lambda e: self._changed_filter())
        ttk.Label(head, text="Show:").pack(side="right", padx=(0, 6))

        foot = ttk.Frame(win, padding=(22, 6, 22, 14))
        foot.pack(side="bottom", fill="x")
        ttk.Button(foot, text="Close", command=self.close).pack(side="right")
        self.again_btn = ttk.Button(foot, text="Look again", command=self._again)
        self.again_btn.pack(side="right", padx=8)
        self.status = ttk.Label(foot, text="", style="Muted.TLabel")
        self.status.pack(side="left")

        body = tk.Frame(win, bg=c["BG"])
        body.pack(fill="both", expand=True, padx=(22, 10))
        self.canvas = tk.Canvas(body, bg=c["BG"], highlightthickness=0, bd=0)
        scroll = ttk.Scrollbar(body, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.list = tk.Frame(self.canvas, bg=c["BG"])
        self._inside = self.canvas.create_window(0, 0, window=self.list, anchor="nw")
        self.list.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._inside, width=e.width))
        win.bind("<MouseWheel>", lambda e: self.canvas.yview_scroll(int(-e.delta / 120) * 3, "units"))

        win.update_idletasks()
        root = app.root
        win.geometry(f"+{max(0, root.winfo_rootx() + (root.winfo_width() - 1060) // 2)}"
                     f"+{max(0, root.winfo_rooty() + max(0, root.winfo_height() - 640) // 4)}")
        win.deiconify()
        win.focus_set()
        self._tick()

    # ------------------------------------------------------------ the list
    def _youtube(self, name):
        """What the YouTube plugin shares (None when it isn't installed or isn't on)."""
        info = self.app.plugins.plugins.get(YOUTUBE)
        if info is None or not info.running:
            return None
        return info.api._shared.get(name)

    def _where(self, item):
        """("library", path) | ("youtube", song) | ("looking", None) | ("nothing", None)"""
        if item["better"]:
            return "library", item["better"]
        path = item["path"]
        if self._youtube("find_better") is None:
            return "nothing", None
        if not self.app.better.youtube_known(path):
            return "looking", None
        song = self.app.better.youtube[path].get("song")
        d = self.app.better.details(path) or {}
        if B.youtube_is_better(item["found"], d, self.app.meta[path].get("length") or 0, song):
            return YOUTUBE, song
        return "nothing", None

    def _collect(self):
        app = self.app
        self.items = B.poor_songs(app.meta, app.library, app.better)
        for item in self.items:
            item["where"] = self._where(item)
        if self.first is not None:
            self.items.sort(key=lambda item: item["path"] != self.first)
        self._version = (app.better.version, len(app.library), self._youtube("find_better") is not None)

    def _visible(self):
        kind = next(k for k, v in FILTERS.items() if v == self.filter.get())
        out = []
        for item in self.items:
            if item["path"] in self.later:
                continue
            where = item["where"][0]
            if item["path"] == self.first or kind == "all" or (kind == "better") == (where in ("library", YOUTUBE)) \
                    and where != "looking":
                out.append(item)
        return out

    def _draw(self):
        for child in self.list.winfo_children():
            child.destroy()
        c = self.colors
        items = self._visible()
        first = self.first is not None and self.first in self.app.meta and self.first not in {i["path"] for i in items}
        if first:                       # the song asked for, while it's looked at, or if it's fine
            self._first_row()
        if not items and not first:
            tk.Label(self.list, text=self._empty_text(), bg=c["BG"], fg=c["MUTED"], font=fonts.LIST,
                     justify="left").pack(anchor="w", pady=20)
        for item in items[:self.shown]:
            self._row(item)
        if len(items) > self.shown:
            ttk.Button(self.list, text=f"Show more ({len(items) - self.shown:,})",
                       command=self._more).pack(anchor="w", pady=10)
        poor = len(self.items)
        with_one = sum(1 for i in self.items if i["where"][0] in ("library", YOUTUBE))
        self.summary.configure(text=f"· {poor:,} song{'s' * (poor != 1)} could sound better · {with_one:,} "
                                    f"{'has' if with_one == 1 else 'have'} a better one")

    def _empty_text(self):
        looked, todo = self.app.better_progress()
        if looked < todo:
            return "Still looking at your songs…"
        return {"better": "No song has a better version.", "nothing": "None of these.",
                "all": "Every song sounds as good as it can."}[next(k for k, v in FILTERS.items() if v == self.filter.get())]

    def _first_row(self):
        c, path = self.colors, self.first
        row = self._frame()
        self._names(row, path)
        d = self.app.better.details(path)
        text = ("Looking at this song…" if d is None else
                "This one is fine: nothing poor found." if not B.problems(d) else "You said this one is fine.")
        tk.Label(row, text=text, bg=c["PANEL"], fg=c["MUTED"], font=fonts.SMALL).grid(row=0, column=2, rowspan=2,
                                                                                      sticky="w", padx=8)

    def _frame(self):
        c = self.colors
        row = tk.Frame(self.list, bg=c["PANEL"], padx=12, pady=9)
        row.pack(fill="x", pady=(0, 6))
        row.columnconfigure(1, minsize=250)
        row.columnconfigure(2, minsize=190)
        row.columnconfigure(3, weight=1)
        tk.Label(row, text="♫", bg=c["PANEL"], fg=c["ACCENT"], font=("Segoe UI Symbol", 14)).grid(
            row=0, column=0, rowspan=2, padx=(0, 10))
        return row

    def _names(self, row, path):
        c, m = self.colors, self.app.meta.get(path, {})
        about = " · ".join(x for x in (m.get("artist"), m.get("album")) if x)
        tk.Label(row, text=fonts.short(m.get("title", ""), fonts.tkfont.nametofont(fonts.LIST_BOLD), 240), bg=c["PANEL"],
                 fg=c["FG"], font=fonts.LIST_BOLD, anchor="w").grid(row=0, column=1, sticky="w")
        tk.Label(row, text=fonts.short(about, fonts.tkfont.nametofont(fonts.SMALL), 240), bg=c["PANEL"],
                 fg=c["MUTED"], font=fonts.SMALL, anchor="w").grid(row=1, column=1, sticky="w")

    def _row(self, item):
        c, app, path = self.colors, self.app, item["path"]
        row = self._frame()
        self._names(row, path)
        tk.Label(row, text=item["text"].replace(", sounds", ",\nsounds"), bg=c["PANEL"], fg=POOR, font=fonts.SMALL,
                 justify="left", anchor="w").grid(row=0, column=2, rowspan=2, sticky="w", padx=8)
        where, what = item["where"]
        place = tk.Frame(row, bg=c["PANEL"])
        place.grid(row=0, column=3, rowspan=2, sticky="w", padx=8)
        buttons = tk.Frame(row, bg=c["PANEL"])
        buttons.grid(row=0, column=4, rowspan=2, sticky="e")
        if where == "library":
            d = app.better.details(what)
            folder = os.path.dirname(what)
            self._line(place, "In your library", f": {B.quality_words(d)}, {self._short_folder(folder)}")
            ttk.Button(buttons, text="Use this one", style="Accent.TButton",
                       command=lambda: self.use(path, what)).pack(side="left")
            ttk.Button(buttons, text="Not now", command=lambda: self._not_now(path)).pack(side="left", padx=(6, 0))
        elif where == YOUTUBE:
            said = self._downloads.get(path)
            kind = "whole" if "cut" in item["found"] else "stereo" if "mono" in item["found"] else (what.get("album") or "the song")
            self._line(place, "On YouTube Music", f": {kind}, {B.clock(what.get('length'))}")
            if said:
                tk.Label(place, text=said, bg=c["PANEL"], fg=c["MUTED"], font=fonts.SMALL).pack(anchor="w")
            button = ttk.Button(buttons, text="Download it", style="Accent.TButton",
                                command=lambda: self.download(path, what))
            button.pack(side="left")
            if said and said.startswith("Downloading"):
                button.state(["disabled"])
            ttk.Button(buttons, text="Not now", command=lambda: self._not_now(path)).pack(side="left", padx=(6, 0))
        elif where == "looking":
            tk.Label(place, text="Looking on YouTube Music…", bg=c["PANEL"], fg=c["MUTED"],
                     font=fonts.SMALL).pack(anchor="w")
            ttk.Button(buttons, text="Not now", command=lambda: self._not_now(path)).pack(side="left")
        else:
            tk.Label(place, text="Nothing better found.", bg=c["PANEL"], fg=c["MUTED"], font=fonts.SMALL).pack(anchor="w")
            links = tk.Frame(place, bg=c["PANEL"])
            links.pack(anchor="w")
            tk.Label(links, text="Buy it: ", bg=c["PANEL"], fg=c["MUTED"], font=fonts.SMALL).pack(side="left")
            for i, (name, link) in enumerate(B.buy_links(app.meta[path])):
                if i:
                    tk.Label(links, text=" · ", bg=c["PANEL"], fg=c["MUTED"], font=fonts.SMALL).pack(side="left")
                label = tk.Label(links, text=name, bg=c["PANEL"], fg=c["ACCENT"], font=fonts.SMALL, cursor="hand2")
                label.pack(side="left")
                label.bind("<Button-1>", lambda e, url=link: self.open_link(url))
            tk.Label(links, text=" ↗", bg=c["PANEL"], fg=c["MUTED"], font=fonts.SMALL).pack(side="left")
            ttk.Button(buttons, text="This one is fine", command=lambda: self.fine(path)).pack(side="left")

    def _line(self, parent, bold, rest):
        c = self.colors
        line = tk.Frame(parent, bg=c["PANEL"])
        line.pack(anchor="w")
        tk.Label(line, text=bold, bg=c["PANEL"], fg=c["FG"], font=fonts.LIST_BOLD, padx=0, bd=0).pack(side="left")
        tk.Label(line, text=fonts.short(rest, fonts.tkfont.nametofont(fonts.LIST), 300), bg=c["PANEL"], fg=c["FG"],
                 font=fonts.LIST, padx=0, bd=0).pack(side="left")

    @staticmethod
    def _short_folder(folder):
        parts = folder.replace("/", "\\").split("\\")
        return "\\".join(parts[:3]) + ("\\…" if len(parts) > 3 else "")

    def open_link(self, url):
        webbrowser.open(url)

    # ------------------------------------------------------------ keeping it up to date
    def _tick(self):
        """Every second: new measurements, YouTube lookups, and how far the looking is."""
        self._job = None
        if self._closed:
            return
        app = self.app
        version = (app.better.version, len(app.library), self._youtube("find_better") is not None)
        if version != self._version:
            top = self.canvas.yview()[0]
            self._collect()
            self._draw()
            self.win.update_idletasks()
            self.canvas.yview_moveto(top)
        self._ask_youtube()
        looked, todo = app.better_progress()
        when = app.better.looked
        if looked < todo and app.better.on:
            text = f"The Steam soundtracks are left out. Looking: {looked:,} of {todo:,} songs…"
        else:
            day = "today" if time.strftime("%x", time.localtime(when)) == time.strftime("%x") else \
                time.strftime("%d %b", time.localtime(when))
            text = f"The Steam soundtracks are left out. Looked at: {looked:,} songs" + \
                   (f" · last time {day} {time.strftime('%H:%M', time.localtime(when))}" if when else "")
        self.status.configure(text=text)
        self._job = self.win.after(1000, self._tick)

    def _ask_youtube(self):
        """One song at a time: is it on YouTube Music?"""
        find = self._youtube("find_better")
        if find is None or self._asking is not None:
            return
        app = self.app
        item = next((i for i in self.items if i["where"][0] == "looking" and i["path"] not in self.later), None)
        if item is None:
            return
        path, m = item["path"], app.meta[item["path"]]

        def tell(song, error=None):
            self._asking = None
            if error is not None:           # (no answer from YouTube: ask again another time)
                log.warning("better versions: YouTube Music: %s", error)
                self.later.add(path)
                return
            app.better.set_youtube(path, song)
            item["where"] = self._where(item)
            if not self._closed:
                self.win.after(10, self._ask_youtube)         # the next one right away
        self._asking = path
        find({"path": path, "title": m.get("title", ""), "artist": m.get("artist") or m.get("albumartist") or "",
              "album": m.get("album", ""), "length": item["whole"] or m.get("length") or 0}, tell)

    def _changed_filter(self):
        self.shown = PAGE
        self._draw()
        self.canvas.yview_moveto(0)

    def _more(self):
        self.shown += PAGE
        self._draw()

    def _redraw(self):
        self._version = None
        self._tick_now()

    def _tick_now(self):
        if self._job is not None:
            self.win.after_cancel(self._job)
        self._tick()

    # ------------------------------------------------------------ buttons
    def _not_now(self, path):
        self.later.add(path)
        self._redraw()

    def fine(self, path):
        self.app.better.set_fine(path)
        self._redraw()

    def _again(self):
        self.later.clear()
        self.app.look_for_better_again()
        self._redraw()

    def download(self, path, song):
        get = self._youtube("get_better")
        if get is None:
            return

        def tell(what, value):
            if self._closed:
                return
            if what == "found":
                self._downloads[path] = "Downloading…"
            elif what == "ready":
                self._downloads.pop(path, None)
                if os.path.normcase(os.path.normpath(value)) == os.path.normcase(os.path.normpath(path)):
                    self._downloads[path] = "That's this very file."
                else:
                    self.use(path, value, downloaded=True)
            else:
                self._downloads[path] = f"Couldn't download it: {value}" if value else "The download was stopped."
            self._redraw()
        self._downloads[path] = "Downloading…"
        get(song, tell)
        self._redraw()

    def use(self, old, new, downloaded=False):
        UseThisOne(self, old, new, downloaded)

    # ------------------------------------------------------------ window
    def lift(self, path=None):
        if path is not None:
            self.first = path
            self.later.discard(path)
            self._version = None
        self.win.deiconify()
        self.win.lift()
        self.win.focus_set()
        self._tick_now()

    def close(self):
        self._closed = True
        if self._job is not None:
            self.win.after_cancel(self._job)
        self.app.better.save(force=True)
        self.app.better_window = None
        self.win.destroy()


class UseThisOne:
    """Use the better one? It takes the poor one's place everywhere. The old file goes to the Recycle Bin only if ticked."""

    def __init__(self, window, old, new, downloaded=False):
        self.window, self.app, self.old, self.new = window, window.app, old, new
        app, c = self.app, window.colors
        d = app.better.details(new)
        kind = "MP3 from YouTube Music" if downloaded else B.quality_words(d) or os.path.splitext(new)[1].lstrip(".").upper()
        old_kind = os.path.splitext(old)[1].lstrip(".").upper()
        win = self.win = tk.Toplevel(window.win, bg=c["BG"])
        win.withdraw()
        win.title("Use this one")
        win.resizable(False, False)
        win.transient(window.win)
        win.bind("<Escape>", lambda e: win.destroy())
        page = ttk.Frame(win, padding=(22, 18, 22, 16))
        page.pack(fill="both", expand=True)
        title = app.meta.get(old, {}).get("title", os.path.basename(old))
        ttk.Label(page, text=f"{title}: use the {kind}?", font=("Segoe UI Semibold", 12)).pack(anchor="w")
        ttk.Label(page, text="The better one takes its place everywhere:").pack(anchor="w", pady=(8, 2))
        lists = app.playlist_count(old)
        first = []
        if lists:
            first.append(f"in {lists} playlist{'s' * (lists != 1)} (same spot)")
        if old in app.favourites:
            first.append("Favourites ♥")
        if first:
            ttk.Label(page, text="• " + " · ".join(first)).pack(anchor="w")
        plays = (app.history.songs.get(old) or [0])[0]
        ttk.Label(page, text=f"• its plays ({plays:,}), moods and Twitch likes").pack(anchor="w")
        self.recycle = tk.BooleanVar(win, False)
        ttk.Checkbutton(page, text=f"Put the old {old_kind} in the Recycle Bin", variable=self.recycle,
                        command=self._ticked).pack(anchor="w", pady=(12, 0))
        self.note = ttk.Label(page, text="", style="Muted.TLabel", font=fonts.SMALL)
        self.note.pack(anchor="w", padx=(22, 0))
        self._ticked()
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(16, 0))
        self.go = ttk.Button(row, text=f"Use the {kind.split()[0] if downloaded else kind.split()[-1]}",
                             style="Accent.TButton", command=self.done)
        self.go.pack(side="right")
        ttk.Button(row, text="Cancel", command=win.destroy).pack(side="right", padx=8)
        win.update_idletasks()
        parent = window.win
        win.geometry(f"+{parent.winfo_rootx() + (parent.winfo_width() - win.winfo_reqwidth()) // 2}"
                     f"+{parent.winfo_rooty() + max(0, parent.winfo_height() - win.winfo_reqheight()) // 3}")
        win.deiconify()
        wait_over(win, parent)
        win.focus_set()

    def _ticked(self):
        self.note.configure(text="On: you can get it back from the Recycle Bin." if self.recycle.get()
                            else "Off: it stays where it is, only hidden in the player.")

    def done(self):
        ok = self.app.use_better(self.old, self.new, self.recycle.get())
        self.win.destroy()
        if ok:
            self.app._flash("The better version is used now")
        else:
            self.app._flash("That didn't work: the old file is in use, or the better one isn't in the library")
        self.window._redraw()
