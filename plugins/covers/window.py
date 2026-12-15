"""The tool in the player's Tools panel: the albums without a cover at the left, and the pictures found for one
at the right."""

import os
import queue
import tkinter as tk
from tkinter import filedialog, ttk

from PIL import Image, ImageGrab, ImageOps, ImageTk

from musicapp.ui.sidebar import ScrollingSide

from . import albums, finder

PICTURE = 140                   # pixels, of a cover to choose from
CELL = PICTURE + 18
PICTURES = [("Pictures", "*.jpg *.jpeg *.png *.webp *.bmp *.gif"), ("All files", "*.*")]


def plural(n, word="song"):
    return f"{n:,} {word}" + ("" if n == 1 else "s")


class CoversWindow:
    def __init__(self, plugin, host):
        self.plugin, self.api, self.host = plugin, plugin.api, host
        self.albums, self.steam = [], 0
        self.album = None               # the one that's chosen
        self.search = None
        self.covers = []                # found for it, the best first
        self.chosen = None
        self.saving = False
        self.undo = None                # (text, what to call)
        self._cells = {}                # id of a cover -> its frame
        self._problems = []
        self._show_hidden = False
        self._job = None

        colors = self.colors = self.api.colors()
        win = self.win = host.frame

        left = ttk.Frame(win, style="Side.TFrame", width=250)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        ttk.Label(left, text="ALBUMS WITHOUT A COVER", style="SideHead.TLabel", padding=(16, 18, 0, 6)).pack(anchor="w")
        self.note = ttk.Label(left, style="Status.TLabel", wraplength=215, justify="left", padding=(16, 6, 12, 12))
        self.note.pack(side="bottom", fill="x")
        self.hidden_btn = ttk.Button(left, style="Side.TButton", takefocus=False, command=self._toggle_hidden)
        table = ttk.Frame(left, style="Side.TFrame", padding=(8, 0, 0, 0))
        self.table = table
        table.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(table, columns=("songs",), selectmode="browse", show="tree")
        self.tree.column("#0", width=170, stretch=True)
        self.tree.column("songs", width=56, stretch=False, anchor="e")
        bar = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        right = ttk.Frame(win, padding=(18, 0, 0, 0))
        right.pack(side="left", fill="both", expand=True)
        self.title = ttk.Label(right, text="Missing covers", style="View.TLabel")
        self.title.pack(anchor="w")
        self.details = ttk.Label(right, style="Muted.TLabel", wraplength=400, justify="left",
                                 text="Choose an album at the left to look for its cover. Its name is then searched for "
                                 "at MusicBrainz, Deezer and Apple Music.")
        self.details.pack(anchor="w", pady=(2, 10))

        # (two rows: the Tools panel is narrower than a window)
        last = ttk.Frame(right)
        last.pack(side="bottom", fill="x", pady=(8, 0))
        self.use_btn = ttk.Button(last, text="Use this cover", style="Accent.TButton", takefocus=False,
                                  command=self.use)
        self.use_btn.pack(side="right")
        bottom = ttk.Frame(right)
        bottom.pack(side="bottom", fill="x", pady=(12, 0))
        self.file_btn = ttk.Button(bottom, text="Choose a file…", takefocus=False, command=self.choose_file)
        self.file_btn.pack(side="left")
        self.paste_btn = ttk.Button(bottom, text="Paste a picture", takefocus=False, command=self.paste)
        self.paste_btn.pack(side="left", padx=6)
        self.hide_btn = ttk.Button(bottom, text="No cover needed", takefocus=False, command=self._hide_album)
        self.hide_btn.pack(side="left")
        where = ttk.Frame(right)
        where.pack(side="bottom", fill="x", pady=(10, 0))
        self.where = tk.StringVar(win, "songs")
        ttk.Label(where, text="Save it in", style="Muted.TLabel").pack(anchor="w", pady=(0, 2))
        self.in_songs = ttk.Radiobutton(where, text="the songs themselves", value="songs", variable=self.where,
                                        takefocus=False)
        self.in_songs.pack(anchor="w")
        self.in_folder = ttk.Radiobutton(where, text="their folder, as cover.jpg", value="folder", variable=self.where,
                                         takefocus=False)
        self.in_folder.pack(anchor="w")
        line = ttk.Frame(right)
        line.pack(side="bottom", fill="x", pady=(10, 0))
        self.status = ttk.Label(line, text="", style="Muted.TLabel", wraplength=380, justify="left")
        self.status.pack(side="left")
        self.undo_btn = ttk.Button(line, takefocus=False, command=self._undo)

        self.top = top = ttk.Frame(right)
        top.pack(fill="x", pady=(0, 10))
        self.find_btn = ttk.Button(top, text="Search", takefocus=False, command=self.find)
        self.find_btn.pack(side="right", padx=(8, 0))
        box = tk.Frame(top, bg=colors["PANEL"])
        box.pack(side="left", fill="both", expand=True)
        self.entry = tk.Entry(box, bg=colors["PANEL"], fg=colors["FG"], insertbackground=colors["FG"],
                              selectbackground=colors["TRACK_BG"], selectforeground=colors["FG"], relief="flat",
                              font=("Segoe UI", 11))
        self.entry.pack(fill="both", expand=True, padx=10, pady=6)
        self.entry.bind("<Return>", lambda e: self.find())
        self.grid = ScrollingSide(right, colors["BG"], style="TFrame")
        self.grid.pack(fill="both", expand=True)
        self.grid.canvas.bind("<Configure>", lambda e: self._place_cells(), add="+")
        right.bind("<Configure>", self._resized, add="+")
        for widget in (self.tree, self.grid.canvas):
            widget.bind("<Control-v>", lambda e: self.paste())

        self.refresh()
        self._buttons()
        self._poll()

    # ------------------------------------------------------------ the list
    def refresh(self, select=None):
        """Look again which albums have no cover. select: the place in the list to go to."""
        if self.api.loading:
            self.note.configure(text="The player is still reading your music…")
            self.api.after(700, lambda: self.win is not None and self.refresh(select))
            return
        everything, self.steam = albums.group(self.api.albums(), self.api.music_folders())
        not_needed = set(self.plugin.settings["not_needed"])
        hidden = [a for a in everything if a["name"] in not_needed]
        self.albums = hidden if self._show_hidden else [a for a in everything if a["name"] not in not_needed]
        self.tree.delete(*self.tree.get_children())
        for number, album in enumerate(self.albums):
            title = album["title"]
            self.tree.insert("", "end", iid=str(number), text=title if len(title) <= 34 else title[:33].rstrip() + "…", values=(f"{len(album['songs']):,}",))
        songs = sum(len(a["songs"]) for a in self.albums)
        text = f"{plural(len(self.albums), 'album')}, {plural(songs)}." if self.albums else "Every album has a cover."
        if self.steam:
            text += f" {plural(self.steam)} from Steam {'is' if self.steam == 1 else 'are'} left alone."
        self.note.configure(text=text)
        if hidden or self._show_hidden:
            self.hidden_btn.configure(text="Back to the list" if self._show_hidden else
                                      f"No cover needed ({len(hidden)})")
            self.hidden_btn.pack(side="bottom", anchor="w", padx=8, before=self.table)
        else:
            self.hidden_btn.pack_forget()
        if select is not None and self.albums:
            row = str(min(select, len(self.albums) - 1))
            self.tree.selection_set(row)
            self.tree.see(row)
        else:
            self._choose(None)

    def _toggle_hidden(self):
        self._show_hidden = not self._show_hidden
        self.refresh()

    def go_to(self, path):
        """Choose the album this song is in, also when it's one that needs no cover."""
        if self.saving:
            return
        for hidden in (False, True):
            self._show_hidden = hidden
            self.refresh()
            place = next((n for n, album in enumerate(self.albums) if path in album["songs"]), None)
            if place is not None:
                self.tree.selection_set(str(place))
                self.tree.see(str(place))
                return
        self._show_hidden = False
        self.refresh()

    def _hide_album(self):
        if self.album is not None and not self.saving:
            place = self.albums.index(self.album)
            self.plugin.set_not_needed(self.album["name"], not self._show_hidden)
            self.refresh(place if not self._show_hidden else None)

    def _on_select(self, event=None):
        chosen = self.tree.selection()
        if not self.saving:
            self._choose(self.albums[int(chosen[0])] if chosen else None)

    def _choose(self, album):
        if album is self.album and album is not None:
            return
        self.album = album
        if self._fresh:                 # the one after an album that was just done
            self._fresh = False
        else:
            self._keep = ""
            self._say("")
        self._clear()
        self.entry.delete(0, "end")
        if album is None:
            self.title.configure(text="Missing covers")
            self._buttons()
            return
        title = album["title"]
        self.title.configure(text=title if len(title) <= 34 else title[:33].rstrip() + "…")
        parts = [album["artist"], plural(len(album["songs"])), album["folder"] or "in several folders"]
        if not album["tagged"]:
            parts.insert(0, "Songs without an album" if len(album["songs"]) > 1 else "A song without an album")
        self.details.configure(text="  ·  ".join(p for p in parts if p))
        self.entry.insert(0, album["search"])
        alone = sum(1 for a in albums.group(self.api.albums(), self.api.music_folders())[0] if a["folder"] == album["folder"]) == 1
        self.in_folder.state(["!disabled" if album["folder"] and alone else "disabled"])
        if not (album["folder"] and alone):     # (it would be the cover of other albums too)
            self.where.set("songs")
        self._buttons()
        # Not at once: with the arrow keys you go past many.
        if self._job is not None:
            self.win.after_cancel(self._job)
        self._job = self.win.after(350, self.find)

    # ------------------------------------------------------------ searching
    def _clear(self):
        if self._job is not None:
            self.win.after_cancel(self._job)
            self._job = None
        if self.search is not None:
            self.search.stop()
            self.search = None
        for cell in self._cells.values():
            cell.destroy()
        self._cells.clear()
        self.covers, self.chosen, self._problems = [], None, []
        self.grid.canvas.yview_moveto(0)

    def find(self):
        text = " ".join(self.entry.get().split())
        if self.album is None or self.saving or not text:
            return
        self._clear()
        self._say("Searching…")
        own = text != self.album["search"]
        self.search = finder.Search(text, "" if own else self.album["shorter"])
        self._buttons()

    def _poll(self):
        if self.win is None:
            return
        while self.search is not None:
            try:
                kind, what = self.search.results.get_nowait()
            except queue.Empty:
                break
            if kind == "cover":
                self._add(what)
            elif kind == "problem":
                self._problems.append(what.split(":")[0])
                self.api.log(what)
            else:
                self.search = None
                text = f"{plural(len(self.covers), 'cover')} found." if self.covers else \
                    "Nothing found. Try other words, or choose a picture yourself."
                if self._problems:
                    text += f" No answer from {' and '.join(sorted(self._problems))}."
                self._say(text)
        self.api.after(80, self._poll)

    def _add(self, cover):
        self.covers.append(cover)
        self.covers.sort(key=lambda c: -c["score"])         # (the same score: first come, first)
        colors = self.api.colors()
        cell = tk.Frame(self.grid.page, bg=colors["BG"], cursor="hand2", highlightthickness=2,
                        highlightbackground=colors["BG"])
        cell.photo = ImageTk.PhotoImage(ImageOps.fit(cover["picture"], (PICTURE, PICTURE), Image.LANCZOS),
                                        master=self.win)
        tk.Label(cell, image=cell.photo, bg=colors["BG"], bd=0).pack(padx=4, pady=(4, 2))
        for text, color in ((cover["title"], "FG"), (cover["artist"] or cover["from"], "MUTED"),
                            (cover["from"] if cover["artist"] else "", "MUTED")):
            tk.Label(cell, text=text if len(text) <= 22 else text[:21].rstrip() + "…", bg=colors["BG"],
                     fg=colors[color], font=("Segoe UI", 9), anchor="w", bd=0, pady=0).pack(fill="x", padx=4)
        for widget in (cell, *cell.winfo_children()):
            widget.bind("<Button-1>", lambda e: self.choose(cover))
            widget.bind("<Double-Button-1>", lambda e: self.use())
        self._cells[id(cover)] = cell
        self._place_cells()
        self.grid.bind_wheel()

    def _place_cells(self):
        columns = max(1, (self.grid.canvas.winfo_width() - 4) // CELL)
        for number, cover in enumerate(self.covers):
            self._cells[id(cover)].grid(row=number // columns, column=number % columns, sticky="nw", pady=(0, 8))

    def choose(self, cover):
        if self.saving:
            return
        self.chosen = cover
        colors = self.api.colors()
        for number, cell in self._cells.items():
            on = cover is not None and number == id(cover)
            cell.configure(highlightbackground=colors["ACCENT" if on else "BG"])
        self._buttons()

    # ------------------------------------------------------------ using one
    def choose_file(self):
        path = filedialog.askopenfilename(parent=self.win, title="Choose a cover", filetypes=PICTURES)
        if path and self.album is not None:
            try:
                with Image.open(path) as image:
                    self._own(ImageOps.exif_transpose(image).convert("RGB"), os.path.basename(path))
            except Exception as exc:        # not a picture, or damaged
                self._say(f"That picture can't be used: {exc}")

    def paste(self):
        """A picture that was copied, for example in a browser."""
        if self.album is None or self.saving:
            return
        try:
            image = ImageGrab.grabclipboard()
            if isinstance(image, list):     # files copied in Explorer
                image = Image.open(image[0])
            image = image and image.convert("RGB")
        except Exception:
            image = None
        if image is None:
            self._say("There's no picture on the clipboard. Right-click one in your browser and copy it first.")
        else:
            self._own(image, "Copied picture")

    def _own(self, image, name):
        cover = {"title": name, "artist": f"{image.width} × {image.height}", "from": "Yours", "picture": image,
                 "large": None, "score": 2}
        self._add(cover)
        self.choose(cover)
        self.grid.canvas.yview_moveto(0)

    def use(self):
        cover, album = self.chosen, self.album
        if cover is None or album is None or self.saving:
            return
        self.saving = True
        self._buttons()
        if cover["large"] is None:
            self._save(cover["picture"], None)
            return
        self._say("Getting the large picture…")
        self.api.run_in_background(lambda: finder.load_large(cover), self._save)

    def _save(self, picture, error):
        album = self.album
        if self.win is None:
            return
        if error is not None:
            self.saving = False
            self._buttons()
            self._say("The large picture couldn't be loaded. Try again, or choose another one.")
            return
        if self.where.get() == "folder":
            self._save_in_folder(picture, album)
            return
        total, title = len(album["songs"]), album["title"]
        self._say(f"Saving in {plural(total)}…")

        def progress(so_far):
            if self.win is not None:
                self._say(f"Saving… {so_far:,} of {plural(total)}")

        def done(changed, failed):
            for path, problem in failed:
                self.api.log(f"no cover in {path}: {problem}")
            text = f"“{title}” has a cover now."
            if failed:
                text = f"“{title}”: {plural(len(failed))} couldn't be changed ({failed[0][1]})."
            self._saved(text, (title, lambda: self._take_out(title, changed)) if changed else None)
        self.api.save_cover(album["songs"], picture, progress, done)

    def _take_out(self, title, paths):
        self.api.save_cover(paths, None, None, lambda changed, failed: self._saved(
            f"The cover is out of “{title}” again.", None))

    def _save_in_folder(self, picture, album):
        path, title = os.path.join(album["folder"], "cover.jpg"), album["title"]
        try:
            picture = picture.copy()
            picture.thumbnail((1200, 1200), Image.LANCZOS)
            with open(path, "xb") as file:          # (never over one that's there)
                picture.save(file, "JPEG", quality=90)
            stat = os.stat(path)
        except OSError as exc:
            self._saved(f"The cover couldn't be saved: {exc.strerror or exc}", None)
            return

        def undo():
            try:
                now = os.stat(path)
                if (now.st_size, now.st_mtime) == (stat.st_size, stat.st_mtime):
                    os.remove(path)                 # (only the one that was just made)
            except OSError as exc:
                self.api.log(f"can't remove {path}: {exc}")
            self.api.folder_cover_changed(album["folder"])
            self._saved(f"The cover is out of “{title}” again.", None)
        self.api.folder_cover_changed(album["folder"])
        self._saved(f"“{title}” has a cover now.", (title, undo))

    def _saved(self, text, undo):
        if self.win is None:
            return
        self.saving, self.undo = False, undo
        place = self.albums.index(self.album) if self.album in self.albums else None
        self.album = None
        self.refresh(place if undo is not None else None)
        if undo is not None:
            title = undo[0]
            self.undo_btn.configure(text=f"Undo “{title if len(title) <= 24 else title[:23].rstrip() + '…'}”")
            self.undo_btn.pack(side="right", padx=(12, 0))
        else:
            self.undo_btn.pack_forget()
        # The next album is searched for right away: keep telling this too.
        self._keep, self._fresh = text, bool(self.tree.selection())
        self._say("")

    def _undo(self):
        if self.undo is not None and not self.saving:
            self.saving, undo = True, self.undo[1]
            self._buttons()
            undo()

    # ------------------------------------------------------------ small things
    _keep, _fresh = "", False

    def _say(self, text):
        self.status.configure(text="  ".join(t for t in (self._keep, text) if t))

    def _buttons(self):
        ready = self.album is not None and not self.saving
        for button, on in ((self.use_btn, ready and self.chosen is not None), (self.file_btn, ready),
                           (self.paste_btn, ready), (self.hide_btn, ready), (self.find_btn, ready),
                           (self.undo_btn, not self.saving)):
            button.state(["!disabled" if on else "disabled"])
        self.hide_btn.configure(text="Does need a cover" if self._show_hidden else "No cover needed")
        self.tree.configure(selectmode="none" if self.saving else "browse")

    def _resized(self, event):
        """The panel is made wider or smaller: the texts wrap at its width."""
        if event.widget is not None and event.width > 100:
            self.details.configure(wraplength=event.width - 30)
            self.status.configure(wraplength=max(200, event.width - 200))

    # ------------------------------------------------------------ in the Tools panel
    def shown(self):
        if not self.saving and self.album is None:
            self.refresh()

    def lift(self):
        self.host.show()

    def closed(self):
        """Taken away: the plugin is turned off."""
        self.close()

    def close(self):
        if self.win is None:
            return
        if self.search is not None:
            self.search.stop()
        win, self.win, self.plugin.window = self.win, None, None
        win.destroy()
