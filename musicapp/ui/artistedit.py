"""Editing what the player shows about an artist: their picture (a file of your own, or one of their album
covers), the name as it's shown, and a text about them. “Look up online…” asks a plugin (Artist info) for
those; nothing is saved until Save."""

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageDraw, ImageOps, ImageTk

from ..core.artistinfo import focus
from . import fonts
from .playlistfiles import _Dialog

PICTURE = 140                   # pixels
COVER = 54
MOST_COVERS = 5
WIDTH = 580
PICTURES = [("Pictures", "*.jpg *.jpeg *.png *.webp *.bmp *.gif"), ("All files", "*.*")]


class ArtistEditor(_Dialog):
    """Returns {"name", "about", "about_from", "picture", "cover"} for ArtistInfo.save, or None (Cancel).
    info: what's known now (ArtistInfo.get); albums: their album keys with a cover, the biggest first;
    lookup: (what it's called, lookup(name, parent, use)) of a plugin, or None."""

    def __init__(self, app, key, name, info, albums, lookup=None):
        super().__init__(app, "Artist info")
        self.key, self.albums, self.lookup = key, albums[:MOST_COVERS], lookup
        self.standard = albums[0] if albums else None      # shown without a picture of their own
        if info.get("picture"):
            self.picture = ("file", info["picture"])        # the one they have: kept
        elif info.get("cover") in albums:
            self.picture = ("cover", info["cover"])
        else:
            self.picture = None
        self.about_from = info.get("about_from", "")
        self._about_was = info.get("about", "")
        self._photos = {}
        c = self.colors
        self.heading(f"Artist info: {name}")

        top = ttk.Frame(self.page)
        top.pack(fill="x", pady=(14, 0))
        left = ttk.Frame(top)
        left.pack(side="left", anchor="n")
        self.canvas = tk.Canvas(left, width=PICTURE, height=PICTURE, bg=c["BG"], highlightthickness=0)
        self.canvas.pack()
        ttk.Button(left, text="Choose a picture…", command=self.choose_file).pack(fill="x", pady=(10, 0))
        self.remove_btn = ttk.Button(left, text="Remove", command=self.remove)
        self.remove_btn.pack(fill="x", pady=(6, 0))

        right = ttk.Frame(top, padding=(22, 0, 0, 0))
        right.pack(side="left", fill="x", expand=True, anchor="n")
        if self.albums:
            ttk.Label(right, text="Or use one of their covers", style="Muted.TLabel", font=fonts.SMALL).pack(
                anchor="w", pady=(0, 6))
            self.covers = tk.Canvas(right, height=COVER + 6, width=len(self.albums) * (COVER + 10),
                                    bg=c["BG"], highlightthickness=0)
            self.covers.pack(anchor="w")
            self.covers.bind("<Button-1>", self._on_cover_click)
            self.covers.configure(cursor="hand2")
        ttk.Label(right, text="Name as it's shown", style="Muted.TLabel", font=fonts.SMALL).pack(
            anchor="w", pady=(14, 4))
        self.name_var = tk.StringVar(self.win, info.get("name") or name)
        self.tag_name = name
        entry = tk.Entry(right, textvariable=self.name_var, width=40, bg=c["BG"], fg=c["FG"], insertbackground=c["FG"],
                         relief="flat", font=fonts.LIST, highlightthickness=1, highlightbackground=c["TRACK_BG"],
                         highlightcolor=c["ACCENT"])
        entry.pack(anchor="w", fill="x", ipady=4)
        ttk.Label(right, text="Only in the player: the songs keep the name in their tags.", style="Muted.TLabel",
                  font=fonts.TINY).pack(anchor="w", pady=(4, 0))

        ttk.Label(self.page, text="About", style="Muted.TLabel", font=fonts.SMALL).pack(anchor="w", pady=(16, 4))
        box = tk.Frame(self.page, bg=c["BG"], highlightthickness=1, highlightbackground=c["TRACK_BG"],
                       highlightcolor=c["ACCENT"])
        box.pack(fill="x")
        self.text = tk.Text(box, height=6, width=60, wrap="word", bg=c["BG"], fg=c["FG"], insertbackground=c["FG"],
                            relief="flat", font=fonts.LIST, padx=8, pady=6, undo=True)
        bar = ttk.Scrollbar(box, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        self.text.insert("1.0", info.get("about", ""))
        self.text.edit_reset()

        row = ttk.Frame(self.win, padding=(22, 14, 22, 16))
        row.pack(fill="x")
        self.lookup_btn = ttk.Button(row, text="Look up online…", command=self.look_up,
                                     state="normal" if lookup else "disabled")
        self.lookup_btn.pack(side="left")
        ttk.Label(row, text=f"with the {lookup[0]} plugin" if lookup else
                  "Turn on the Artist info plugin in Settings › Plugins", style="Muted.TLabel",
                  font=fonts.TINY).pack(side="left", padx=(8, 0))
        ttk.Button(row, text="Cancel", command=self.close).pack(side="right")
        ttk.Button(row, text="Save", style="Accent.TButton", command=self.done).pack(side="right", padx=(0, 8))
        self.win.bind("<Control-Return>", lambda e: self.done())
        self._show_picture()

    # ------------------------------------------------------------ the picture
    def _picture_image(self, size):
        """What the picture is now, as a square PIL picture (or None: the ♪)."""
        try:
            if self.picture is None:
                return self.app.covers.album_image(self.standard, size) if self.standard else None
            kind, value = self.picture
            if kind == "new":
                return ImageOps.fit(value, (size, size), Image.LANCZOS, centering=focus(value))
            if kind == "file":
                with Image.open(value) as image:
                    return ImageOps.fit(image.convert("RGB"), (size, size), Image.LANCZOS)
            return self.app.covers.album_image(value, size)
        except Exception:
            return None

    def _round(self, image):
        mask = Image.new("L", (PICTURE * 4, PICTURE * 4), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, PICTURE * 4 - 1, PICTURE * 4 - 1), fill=255)
        back = Image.new("RGB", (PICTURE, PICTURE), self.colors["BG"])
        back.paste(image, (0, 0), mask.resize((PICTURE, PICTURE), Image.LANCZOS))
        return back

    def _show_picture(self):
        image = self._picture_image(PICTURE) or self.app.covers.picture_without(PICTURE)
        self._photos["picture"] = ImageTk.PhotoImage(self._round(image.convert("RGB")))
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw", image=self._photos["picture"])
        self.remove_btn.state(["!disabled" if self.picture is not None else "disabled"])
        if self.albums:
            self._show_covers()

    def _show_covers(self):
        c = self.covers
        c.delete("all")
        chosen = self.picture[1] if self.picture and self.picture[0] == "cover" else None
        for i, album in enumerate(self.albums):
            x = 3 + i * (COVER + 10)
            if album not in self._photos:
                image = self.app.covers.album_image(album, COVER)
                self._photos[album] = ImageTk.PhotoImage(image) if image is not None else None
            if self._photos[album] is not None:
                c.create_image(x, 3, anchor="nw", image=self._photos[album])
            if album == chosen:
                c.create_rectangle(x - 2, 1, x + COVER + 1, COVER + 4, outline=self.colors["ACCENT"], width=2)

    def _on_cover_click(self, event):
        i = (event.x - 3) // (COVER + 10)
        if 0 <= i < len(self.albums):
            album = self.albums[i]
            same = self.picture == ("cover", album)
            self.picture = None if same else ("cover", album)
            self._show_picture()

    def choose_file(self):
        path = filedialog.askopenfilename(parent=self.win, title="Choose a picture", filetypes=PICTURES)
        if path:
            self.use_picture_file(path)

    def use_picture_file(self, path):
        try:
            with Image.open(path) as image:
                image = ImageOps.exif_transpose(image)
                image.load()
                picture = image.convert("RGB")
        except Exception:
            messagebox.showwarning("Artist info", "That file isn't a picture the player can read.", parent=self.win)
            return
        if min(picture.size) < 32:
            messagebox.showwarning("Artist info", "That picture is too small.", parent=self.win)
            return
        self.picture = ("new", picture)
        self._show_picture()

    def remove(self):
        self.picture = None
        self._show_picture()

    # ------------------------------------------------------------ online
    def look_up(self):
        """Ask the plugin. Its window is over this one; what it finds comes back through use()."""
        if not self.lookup:
            return
        self.win.grab_release()
        window = self.app.plugins.guard_lookup(self.lookup, self.name_var.get().strip() or self.tag_name,
                                               self.win, self.use)
        if window is not None:
            try:
                self.win.wait_window(window)
            except tk.TclError:
                pass
        if self.win.winfo_exists():
            try:
                self.win.grab_set()
            except tk.TclError:
                pass
            self.win.focus_force()

    def use(self, picture=None, about=None, about_from=""):
        """From the plugin: a PIL picture and/or a text to put in (not saved yet)."""
        if not self.win.winfo_exists():
            return
        if picture is not None:
            self.picture = ("new", picture.convert("RGB"))
            self._show_picture()
        if about:
            self.text.delete("1.0", "end")
            self.text.insert("1.0", about.strip())
            self._about_was, self.about_from = about.strip(), about_from

    # ------------------------------------------------------------ done
    def done(self):
        about = self.text.get("1.0", "end").strip()
        name = self.name_var.get().strip()
        kind, value = self.picture if self.picture else (None, None)
        self.result = {"name": "" if name == self.tag_name else name, "about": about,
                       "about_from": self.about_from if about and about == self._about_was else "",
                       "picture": value if kind in ("new", "file") else None,
                       "cover": value if kind == "cover" else None}
        self.close()
