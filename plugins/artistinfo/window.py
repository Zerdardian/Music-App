"""What the user sees: the choice of what was found (in a window over “Artist info”, and in the tool), the
tool “Artists without info”, and the settings page with the Last.fm key."""

import queue
import tkinter as tk
import webbrowser
from tkinter import ttk

from PIL import Image, ImageOps, ImageTk
try:
    from musicapp.ui.modal import wait_over
except ImportError:             # (an older player)
    def wait_over(win, owner=None):
        win.grab_set()

from . import finder

PICTURE = 88                    # pixels, of a picture to choose from
CELL = PICTURE + 16
WRAP = 560
SHOWN = 700                     # letters of the text shown here (all of it is used)
KEY_PAGE = "https://www.last.fm/api/account/create"


def plural(n, word="song"):
    return f"{n:,} {word}" + ("" if n == 1 else "s")


class Found:
    """What was found for one artist, to pick from: pictures, the text, and searching again under another name."""

    def __init__(self, plugin, parent, name, wrap=WRAP):
        self.plugin, self.api = plugin, plugin.api
        self.colors = c = self.api.colors()
        self.frame = ttk.Frame(parent)
        self.search = None
        self.pictures = []              # what was found, in the order it came
        self.chosen = None              # index in pictures
        self.about = ""
        self._photos = []
        self._problems = []
        self._job = None

        self.title = ttk.Label(self.frame, font=("Segoe UI Semibold", 13), wraplength=wrap)
        self.title.pack(anchor="w")
        ttk.Label(self.frame, text="Pick what you want; nothing is saved until you press Use.", style="Muted.TLabel",
                  wraplength=wrap).pack(anchor="w", pady=(2, 10))
        self._head("PICTURE")
        self.row = tk.Canvas(self.frame, height=PICTURE + 40, bg=c["BG"], highlightthickness=0, width=wrap)
        self.row.pack(anchor="w", fill="x")
        self.row.bind("<Button-1>", self._on_click)
        self._head("ABOUT")
        self.about_var = tk.BooleanVar(self.frame, True)
        about = ttk.Frame(self.frame)
        about.pack(anchor="w", fill="x")
        self.about_tick = ttk.Checkbutton(about, variable=self.about_var, takefocus=0)
        self.about_label = ttk.Label(about, wraplength=wrap - 30, justify="left")
        self.no_key = ttk.Frame(about)
        ttk.Label(self.no_key, text="For a text about them too, fill in a Last.fm key of your own in Settings › "
                  "Plugins › Artist info.", style="Muted.TLabel", wraplength=wrap - 140, justify="left").pack(
            side="left")
        ttk.Button(self.no_key, text="Open settings", takefocus=0, command=self.api.open_settings).pack(
            side="left", padx=(10, 0))
        self._head("NOT THIS ARTIST?")
        again = ttk.Frame(self.frame)
        again.pack(anchor="w", fill="x")
        self.name_var = tk.StringVar(self.frame, name)
        entry = tk.Entry(again, textvariable=self.name_var, width=36, bg=c["BG"], fg=c["FG"], insertbackground=c["FG"],
                         relief="flat", font=("Segoe UI", 10), highlightthickness=1, highlightbackground=c["TRACK_BG"],
                         highlightcolor=c["ACCENT"])
        entry.pack(side="left", ipady=3)
        entry.bind("<Return>", lambda e: self.start())
        ttk.Button(again, text="Search again", takefocus=0, command=self.start).pack(side="left", padx=(8, 0))
        self.state = ttk.Label(self.frame, style="Muted.TLabel", wraplength=wrap, justify="left")
        self.state.pack(anchor="w", pady=(10, 0))
        self.frame.bind("<Configure>", self._fit)
        self.start(name)

    def _fit(self, event):
        """The texts as wide as there's room for (the Tools panel can be narrower than a window)."""
        width = max(240, event.width - 10)
        for label, less in ((self.title, 0), (self.about_label, 30), (self.state, 0)):
            label.configure(wraplength=width - less)

    def _head(self, text):
        ttk.Label(self.frame, text=text, style="Muted.TLabel", font=("Segoe UI", 8, "bold")).pack(
            anchor="w", pady=(14, 6))

    # ------------------------------------------------------------ searching
    def start(self, name=None):
        name = (name or self.name_var.get()).strip()
        if not name:
            return
        self.stop()
        self.title.configure(text=f"Look up “{name}” online")
        self.pictures, self.chosen, self.about, self._problems = [], None, "", []
        self.search = finder.Search(name, self.plugin.settings.get("last_fm_key", ""))
        self.state.configure(text="Looking…")
        self._draw_pictures()
        self._show_about()
        self._job = self.frame.after(100, self._poll)

    def stop(self):
        if self.search is not None:
            self.search.stop()
        if self._job is not None:
            self.frame.after_cancel(self._job)
            self._job = None

    def _poll(self):
        self._job = None
        search, changed, done = self.search, False, False
        while True:
            try:
                kind, what = search.results.get_nowait()
            except queue.Empty:
                break
            if kind == "picture":
                self.pictures.append(what)
                if self.chosen is None:
                    self.chosen = 0
                changed = True
            elif kind == "about":
                self.about = what
                self._show_about()
            elif kind == "problem":
                self._problems.append(what)
            elif kind == "done":
                done = True
        if changed:
            self._draw_pictures()
        if done:
            found = []
            if not self.pictures:
                found.append("No pictures found.")
            if search.key and not self.about and not any(p.startswith("Last.fm") for p in self._problems):
                found.append("Last.fm has no text about them.")
            self.state.configure(text=" ".join(found + [f"Couldn't ask {p}" for p in self._problems]))
            self._show_about()
            self._draw_pictures()
        else:
            self._job = self.frame.after(100, self._poll)

    # ------------------------------------------------------------ what's shown
    def _draw_pictures(self):
        c = self.row
        c.delete("all")
        self._photos = []
        muted, fg, accent = self.colors["MUTED"], self.colors["FG"], self.colors["ACCENT"]
        for i, found in enumerate(self.pictures):
            x = 3 + i * CELL
            picture = found["picture"]
            photo = ImageTk.PhotoImage(ImageOps.fit(picture, (PICTURE, PICTURE), Image.LANCZOS,
                                                    centering=(0.5, 0.3) if picture.height > picture.width * 1.1
                                                    else (0.5, 0.5)),
                                       master=self.frame)
            self._photos.append(photo)
            c.create_image(x, 3, anchor="nw", image=photo)
            if i == self.chosen:
                c.create_rectangle(x - 2, 1, x + PICTURE + 1, PICTURE + 4, outline=accent, width=2)
            c.create_text(x + PICTURE // 2, PICTURE + 10, anchor="n", text=found["from"], fill=muted,
                          font=("Segoe UI", 8))
            name = found["name"] if len(found["name"]) <= 16 else found["name"][:15] + "…"
            c.create_text(x + PICTURE // 2, PICTURE + 24, anchor="n", text=name, fill=fg, font=("Segoe UI", 8))
        if not self.pictures:
            c.create_text(4, PICTURE // 2, anchor="w", fill=muted, font=("Segoe UI", 9),
                          text="Looking…" if self._looking() else "Nothing found")
        c.configure(width=max(CELL * len(self.pictures), 200))

    def _looking(self):
        return self.state.cget("text") == "Looking…"

    def _on_click(self, event):
        i = (event.x - 3) // CELL
        if 0 <= i < len(self.pictures):
            self.chosen = None if self.chosen == i else i
            self._draw_pictures()

    def _show_about(self):
        for widget in (self.about_tick, self.about_label, self.no_key):
            widget.pack_forget()
        if not self.plugin.settings.get("last_fm_key", "").strip():
            self.no_key.pack(anchor="w", fill="x")
        elif self.about:
            self.about_tick.pack(side="left", anchor="n", pady=(2, 0))
            text = self.about if len(self.about) <= SHOWN else self.about[:SHOWN].rsplit(" ", 1)[0] + " …"
            self.about_label.configure(text=f"{text}  — Last.fm", style="TLabel")
            self.about_label.pack(side="left", anchor="w", fill="x")
        else:
            self.about_label.configure(text="Looking…" if self._looking() else "No text found.",
                                       style="Muted.TLabel")
            self.about_label.pack(side="left", anchor="w")

    def picked(self):
        """(the chosen picture or None, the text or None)"""
        picture = self.pictures[self.chosen]["picture"] if self.chosen is not None else None
        about = self.about if self.about and self.about_var.get() else None
        return picture, about


class LookupWindow:
    """“Look up online…” in the player's Artist info window."""

    def __init__(self, plugin, name, parent, use):
        self.use = use
        api = plugin.api
        win = self.win = api.open_window("Look up artist info", "660x620")
        win.transient(parent)
        page = ttk.Frame(win, padding=(22, 18, 22, 8))
        page.pack(fill="both", expand=True)
        self.found = Found(plugin, page, name)
        self.found.frame.pack(fill="both", expand=True)
        row = ttk.Frame(win, padding=(22, 10, 22, 16))
        row.pack(fill="x", side="bottom")
        ttk.Button(row, text="Cancel", command=self.close).pack(side="right")
        ttk.Button(row, text="Use", style="Accent.TButton", command=self.done).pack(side="right", padx=(0, 8))
        win.bind("<Escape>", lambda e: self.close())
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.geometry("")                # as large as what's in it
        win.minsize(660, 0)
        win.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width() - win.winfo_reqwidth()) // 2
        y = parent.winfo_rooty() + 20
        win.geometry(f"+{max(0, x)}+{max(0, y)}")
        win.lift()
        win.focus_force()
        try:
            wait_over(win, parent)
        except tk.TclError:
            pass

    def done(self):
        picture, about = self.found.picked()
        if picture is not None or about:
            self.use(picture=picture, about=about, about_from="Last.fm" if about else "")
        self.close()

    def close(self):
        self.found.stop()
        if self.win.winfo_exists():
            self.win.destroy()


class ArtistsTool:
    """The tool “Artists without info”: the artists without a picture or text at the left, the choice of what
    was found for one at the right. Use saves it right away."""

    def __init__(self, plugin, host):
        self.plugin, self.api, self.host = plugin, plugin.api, host
        self.found = None
        self.artists = []
        win = host.frame
        left = ttk.Frame(win, style="Side.TFrame", width=250)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        ttk.Label(left, text="ARTISTS WITHOUT INFO", style="SideHead.TLabel", padding=(16, 18, 0, 6)).pack(anchor="w")
        self.note = ttk.Label(left, style="Status.TLabel", wraplength=215, justify="left", padding=(16, 6, 12, 12))
        self.note.pack(side="bottom", fill="x")
        table = ttk.Frame(left, style="Side.TFrame", padding=(8, 0, 0, 0))
        table.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(table, columns=("songs",), selectmode="browse", show="tree")
        self.tree.column("#0", width=170, stretch=True)
        self.tree.column("songs", width=56, stretch=False, anchor="e")
        bar = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        self.right = ttk.Frame(win, padding=(18, 0, 0, 0))
        self.right.pack(side="left", fill="both", expand=True)
        last = ttk.Frame(self.right)
        last.pack(side="bottom", fill="x", pady=(8, 0))
        self.use_btn = ttk.Button(last, text="Use", style="Accent.TButton", takefocus=False, command=self.use,
                                  state="disabled")
        self.use_btn.pack(side="right")
        self.empty = ttk.Label(self.right, style="Muted.TLabel", wraplength=420, justify="left",
                               text="Choose an artist at the left to look for a picture of them, and a text about them.")
        self.empty.pack(anchor="w")
        self.refresh()

    def refresh(self):
        """The list again (the library or the info changed)."""
        chosen = self.tree.selection()
        self.artists = sorted((a for a in self.api.artist_list() if not (a["picture"] and a["about"])),
                              key=lambda a: (-a["songs"], a["name"].casefold()))
        self.tree.delete(*self.tree.get_children())
        for artist in self.artists:
            missing = "no picture" if not artist["picture"] and artist["about"] else \
                "no text" if artist["picture"] else ""
            self.tree.insert("", "end", iid=artist["key"], text=artist["name"] + (f"  ({missing})" if missing else ""),
                             values=(f"{artist['songs']:,}",))
        if chosen and self.tree.exists(chosen[0]):
            self.tree.selection_set(chosen[0])
        everyone = len(self.api.artist_list())
        self.note.configure(text=f"{plural(len(self.artists), 'artist')} of {everyone:,} without a picture or text."
                            if self.artists else "Every artist has a picture and a text.")

    def _on_select(self, event=None):
        chosen = self.tree.selection()
        if not chosen:
            return
        artist = next(a for a in self.artists if a["key"] == chosen[0])
        if self.found is not None:
            self.found.stop()
            self.found.frame.destroy()
        self.empty.pack_forget()
        self.found = Found(self.plugin, self.right, artist["name"], wrap=520)
        self.found.frame.pack(fill="both", expand=True)
        self.use_btn.state(["!disabled"])

    def use(self):
        chosen = self.tree.selection()
        if not chosen or self.found is None:
            return
        picture, about = self.found.picked()
        if picture is None and not about:
            self.api.flash("Pick a picture or the text first")
            return
        key = chosen[0]
        if self.api.set_artist_info(key, picture=picture, about=about, about_from="Last.fm" if about else ""):
            self.api.flash("Saved")
            following = self.tree.next(key)
            self.refresh()
            if self.tree.exists(key):
                self.tree.selection_set(key)          # (still without a picture or text)
            elif following and self.tree.exists(following):
                self.tree.selection_set(following)
                self.tree.see(following)
            else:
                self.found.stop()
                self.found.frame.destroy()
                self.found = None
                self.use_btn.state(["disabled"])
                self.empty.pack(anchor="w")
        else:
            self.api.flash("Couldn't save the artist info")

    def shown(self):
        self.refresh()

    def hidden(self):
        pass

    def closed(self):
        if self.found is not None:
            self.found.stop()


class SettingsPage:
    def __init__(self, plugin, host):
        self.plugin = plugin
        page = host.frames[0]
        ttk.Label(page, text="Looks up pictures of artists at Deezer and Wikipedia, and a text about them at "
                  "Last.fm. Use it from “Edit artist info…” (right-click an artist), or go through many artists "
                  "in the tool “Artists without info” (⚒ next to Settings). Only the artist's name is sent.",
                  wraplength=WRAP, justify="left").pack(anchor="w")
        ttk.Label(page, text="LAST.FM", style="Muted.TLabel", font=("Segoe UI", 8, "bold")).pack(
            anchor="w", pady=(18, 6))
        ttk.Label(page, text="For the text you need a Last.fm API key of your own. It's free: sign in at Last.fm, "
                  "make an “API account” (any name will do), and copy its API key here. Without one, only "
                  "pictures are looked for.", style="Muted.TLabel", wraplength=WRAP, justify="left").pack(anchor="w")
        row = ttk.Frame(page)
        row.pack(anchor="w", fill="x", pady=(10, 0))
        ttk.Label(row, text="API key").pack(side="left", padx=(0, 8))
        self.key = tk.StringVar(page, plugin.settings.get("last_fm_key", ""))
        c = plugin.api.colors()
        entry = tk.Entry(row, textvariable=self.key, width=40, bg=c["BG"], fg=c["FG"], insertbackground=c["FG"],
                         relief="flat", font=("Segoe UI", 10), highlightthickness=1, highlightbackground=c["TRACK_BG"],
                         highlightcolor=c["ACCENT"])
        entry.pack(side="left", ipady=3)
        self.key.trace_add("write", lambda *a: plugin.change(last_fm_key=self.key.get().strip()))
        ttk.Button(row, text="Make a key…", takefocus=0, command=lambda: webbrowser.open(KEY_PAGE)).pack(
            side="left", padx=(10, 0))
