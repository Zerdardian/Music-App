"""The windows for playlist files: the check before importing one, the choices before saving,
and the sign shown while a playlist file is dragged over the player."""

import tkinter as tk
from tkinter import ttk

from . import fonts

WRAP = 500
KEEP, REPLACE, ADD = "keep", "replace", "add"


def _count(n, word="song"):
    return f"{n:,} {word}{'' if n == 1 else 's'}"


class _Dialog:
    """A small dark window over the player that waits for an answer."""

    def __init__(self, app, title):
        self.app = app
        self.colors = app._palette
        self.result = None
        root = app.root
        win = self.win = tk.Toplevel(root, bg=self.colors["BG"])
        win.withdraw()
        win.title(title)
        win.resizable(False, False)
        win.transient(root)
        self.page = ttk.Frame(win, padding=(22, 18, 22, 8))
        self.page.pack(fill="both", expand=True)
        win.bind("<Escape>", lambda e: self.close())
        win.protocol("WM_DELETE_WINDOW", self.close)

    def heading(self, text, sub=None):
        ttk.Label(self.page, text=text, font=("Segoe UI Semibold", 13), wraplength=WRAP).pack(anchor="w")
        if sub:
            ttk.Label(self.page, text=sub, style="Muted.TLabel", wraplength=WRAP, justify="left").pack(
                anchor="w", pady=(2, 0))

    def section(self, text):
        ttk.Label(self.page, text=text.upper(), style="Muted.TLabel", font=fonts.SIDE_HEAD,
                  wraplength=WRAP).pack(anchor="w", pady=(16, 6))

    def choice(self, kind, text, var, value=None, sub=None):
        """A radio button (value given) or a tick, with a muted line under it."""
        if kind == "radio":
            button = ttk.Radiobutton(self.page, text=text, variable=var, value=value)
        else:
            button = ttk.Checkbutton(self.page, text=text, variable=var)
        button.pack(anchor="w", pady=(2, 0))
        if sub:
            ttk.Label(self.page, text=sub, style="Muted.TLabel", font=fonts.SMALL, wraplength=WRAP - 24,
                      justify="left").pack(anchor="w", padx=(24, 0), pady=(0, 4))
        return button

    def buttons(self, main, enabled=True, cancel="Cancel"):
        row = ttk.Frame(self.win, padding=(22, 12, 22, 16))
        row.pack(fill="x")
        ttk.Button(row, text=cancel, command=self.close).pack(side="right")
        self.main_button = ttk.Button(row, text=main, style="Accent.TButton", command=self.done,
                                      state="normal" if enabled else "disabled")
        self.main_button.pack(side="right", padx=(0, 8))
        if enabled:
            self.win.bind("<Return>", lambda e: self.done())

    def ask(self):
        """Shows the window and waits. Returns self.result (None when cancelled)."""
        root, win = self.app.root, self.win
        win.update_idletasks()
        x = root.winfo_rootx() + (root.winfo_width() - win.winfo_reqwidth()) // 2
        y = root.winfo_rooty() + max(0, root.winfo_height() - win.winfo_reqheight()) // 4
        win.geometry(f"+{max(0, x)}+{max(0, y)}")
        win.deiconify()
        win.lift()
        win.focus_force()
        try:
            win.grab_set()
        except tk.TclError:
            pass
        root.wait_window(win)
        return self.result

    def done(self):
        self.close()

    def close(self):
        if self.win.winfo_exists():
            self.win.destroy()


class ImportCheck(_Dialog):
    """What was found of a playlist file's songs. into: the playlist they're added to (dropped on it);
    otherwise it becomes a playlist. Returns KEEP, REPLACE or ADD (KEEP also when the name is free)."""

    def __init__(self, app, imported, into=None):
        super().__init__(app, "Add a playlist file" if into else "Import playlist file")
        self.imported = imported
        found = len(imported.songs)
        self.heading(imported.name if not into else f"“{imported.name}” into “{into}”")
        ttk.Label(self.page, text=self.summary(imported), wraplength=WRAP, justify="left").pack(
            anchor="w", pady=(8, 0))
        if imported.missing:
            self.section(f"Not found ({len(imported.missing):,})")
            self._missing_list(imported.missing)
            one = len(imported.missing) == 1
            ttk.Label(self.page, text=("It’s left out. Import the file again once the song is back." if one else
                                       "They’re left out. Import the file again once the songs are back."),
                      style="Muted.TLabel", font=fonts.SMALL, wraplength=WRAP).pack(anchor="w", pady=(6, 0))
        self.how = tk.StringVar(self.win, KEEP)
        if into is None and imported.name in app.playlists:
            self.section(f"There’s a playlist called “{imported.name}” already")
            self.choice("radio", f"Keep both: this one is “{app.unique_playlist_name(imported.name)}”",
                        self.how, KEEP)
            self.choice("radio", "Replace it", self.how, REPLACE)
            self.choice("radio", "Add the songs that aren't in it yet", self.how, ADD)
        verb = "Add" if into else "Import"
        self.buttons(f"{verb} {_count(found)}", enabled=found > 0)

    @staticmethod
    def summary(imported):
        n, place, moved, disk = len(imported.entries), imported.place, imported.moved, imported.disk
        if not n:
            return "There are no songs in this file."
        text = f"{_count(n)} in the file."
        inside = place + moved
        if inside and inside == place == n:
            text += " All of them are in your library."
        elif inside:
            parts = []
            if place:
                parts.append(f"{place:,} at the place the file says")
            if moved:
                parts.append(f"{moved:,} found by their title, artist or file name (they had moved)")
            text += f" {inside:,} {'is' if inside == 1 else 'are'} in your library: " + ", ".join(parts) + "."
        if disk:
            text += (f" {disk:,} {'isn’t' if disk == 1 else 'aren’t'} in your library yet: "
                     f"{'it’s' if disk == 1 else 'they’re'} added to it.")
        if not inside and not disk:
            text += " None of them were found."
        return text

    def _missing_list(self, missing):
        c = self.colors
        frame = tk.Frame(self.page, bg=c["PANEL"])
        frame.pack(fill="x")
        rows = min(len(missing) * 2, 8)
        text = tk.Text(frame, height=rows, width=60, bg=c["PANEL"], fg=c["FG"], relief="flat", wrap="none",
                       font=("Segoe UI", 10), padx=10, pady=6, highlightthickness=0, cursor="arrow")
        text.tag_configure("where", foreground=c["MUTED"], font=("Segoe UI", 9))
        for i, entry in enumerate(missing):
            if i:
                text.insert("end", "\n")
            text.insert("end", entry.shown + "\n")
            text.insert("end", entry.location or entry.line, "where")
        text.configure(state="disabled")
        if len(missing) * 2 > rows:
            bar = ttk.Scrollbar(frame, orient="vertical", style="Side.Vertical.TScrollbar", command=text.yview)
            text.configure(yscrollcommand=bar.set)
            bar.pack(side="right", fill="y")
        text.pack(side="left", fill="both", expand=True)
        self.missing_text = text

    def done(self):
        self.result = self.how.get()
        self.close()


class SaveChoice(_Dialog):
    """Full or relative paths, and #EXTINF or not. Returns (relative, info)."""

    def __init__(self, app, heading, sub, button, relative=False, info=True):
        super().__init__(app, "Save as playlist file")
        self.heading(heading, sub)
        self.relative = tk.BooleanVar(self.win, relative)
        self.info = tk.BooleanVar(self.win, info)
        self.section("Paths in the file")
        self.choice("radio", "Full paths", self.relative, False,
                    "D:\\Music\\Kirby\\Gourmet Race.mp3 · works wherever the file is")
        self.choice("radio", "From the file's own folder", self.relative, True,
                    "..\\Music\\Kirby\\Gourmet Race.mp3 · keeps working when you copy music and file together")
        self.section("Also in the file")
        self.choice("tick", "Title, artist and length of each song", self.info,
                    sub="Other players show these before they read the songs")
        ttk.Label(self.page, text="Saved as .m3u8, which most players read. Your choices are kept for next time.",
                  style="Muted.TLabel", font=fonts.SMALL, wraplength=WRAP).pack(anchor="w", pady=(14, 0))
        self.buttons(button)

    def done(self):
        self.result = (self.relative.get(), self.info.get())
        self.close()


class DropSign:
    """Over the song list while a playlist file is dragged over the player."""

    def __init__(self, app):
        self.app = app
        self.canvas = None
        self.shown = None

    def show(self, name):
        app = self.app
        main = app.arranger.parts["main"]
        area = app._grid_shown or app.table_frame       # the songs, below the title of the view
        if not main.winfo_ismapped():
            self.hide()
            return
        if not area.winfo_ismapped():
            area = main
        if self.canvas is None or not self.canvas.winfo_exists():
            self.canvas = tk.Canvas(app.root, highlightthickness=0, bd=0)
            self.shown = None
        c = app._palette
        x = area.winfo_rootx() - app.root.winfo_rootx()
        y = area.winfo_rooty() - app.root.winfo_rooty()
        w, h = max(80, area.winfo_width()), max(80, area.winfo_height())
        if self.shown != (name, w, h, c["ACCENT"], c["BG"]):
            self._draw(name, w, h, c)
            self.shown = (name, w, h, c["ACCENT"], c["BG"])
        self.canvas.place(x=x, y=y, width=w, height=h)
        tk.Misc.lift(self.canvas)     # (a Canvas's own lift() raises drawings inside it)

    def _draw(self, name, w, h, c):
        canvas, accent = self.canvas, c["ACCENT"]
        canvas.delete("all")
        canvas.configure(bg=c["BG"])
        canvas.create_rectangle(2, 2, w - 3, h - 3, outline=accent, width=2, dash=(8, 6))
        mx, my = w // 2, h // 2 - 36
        # A list with an arrow down: the same picture as in the drawing.
        for dy, length in ((-14, 22), (-4, 22), (6, 14)):
            canvas.create_line(mx - 20, my + dy, mx - 20 + length, my + dy, fill=accent, width=2, capstyle="round")
        canvas.create_line(mx + 12, my - 2, mx + 12, my + 18, fill=accent, width=2, capstyle="round")
        canvas.create_line(mx + 5, my + 11, mx + 12, my + 18, mx + 19, my + 11, fill=accent, width=2,
                           capstyle="round", joinstyle="round")
        if len(name) > 60:
            name = name[:59] + "…"
        canvas.create_text(mx, my + 46, text=f"Drop to import “{name}”", fill=c["FG"],
                           font=("Segoe UI Semibold", 15), width=w - 40, justify="center")
        canvas.create_text(mx, my + 78, text="It becomes a playlist. Drop it on a playlist in the sidebar "
                                             "to add its songs there.", fill=c["MUTED"],
                           font=("Segoe UI", 10), width=w - 40, justify="center")

    def hide(self):
        if self.canvas is not None and self.canvas.winfo_exists():
            self.canvas.place_forget()

    @property
    def over(self):
        return bool(self.canvas is not None and self.canvas.winfo_exists() and self.canvas.winfo_ismapped())
