"""The bar above the player while a song opened from outside the library plays (Explorer's "Open with"), and the window
that moves or copies it into the library (core/opened.py).

The bar says where the file is and that it stays there; when the library may have the song already it says so, with
Play the one you have, Replace the one you have… and Remove this file….
"""

import os
import subprocess
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import fonts
from .modal import wait_over
from ..core.duplicates import file_info, quality_text
from ..core.filenames import is_steam

WARN = "#e0b040"


def _kind(path):
    """"FLAC" or "MP3 320 kbps", for telling two files of a song apart."""
    try:
        text = quality_text(file_info(path))
    except Exception:
        text = ""
    return text or os.path.splitext(path)[1].lstrip(".").upper()


class OpenedBar:
    def __init__(self, app, root, below):
        self.app, self.root, self.below = app, root, below
        self.path = None            # the song it's about now
        self.same = {}              # path -> what the library may have of it (looked up once)
        self.frame = None

    def refresh(self):
        """The song changed (or something about it): show the bar for an opened song, else hide it."""
        path = self.app.player.current
        if path not in self.app.outside:
            path = None
        if path == self.path and (path is None or self.frame is not None):
            self.place()
            return
        self.path = path
        if self.frame is not None:
            self.frame.destroy()
            self.frame = None
        if path is not None:
            self._build(path)

    def forget(self, path):
        self.same.pop(path, None)

    def _build(self, path):
        app, c = self.app, self.app._palette
        if path not in self.same:
            self.same[path] = app.same_in_library(path)
        same = self.same[path]
        bg, line = c["PANEL"], c["ACCENT"]
        frame = self.frame = tk.Frame(self.root, bg=bg, highlightthickness=1, highlightbackground=line)
        inner = tk.Frame(frame, bg=bg, padx=14, pady=8)
        inner.pack(fill="x")
        wrapping = []           # (label, room taken next to it): the text wraps when the window is narrow
        top = tk.Frame(inner, bg=bg)
        top.pack(fill="x")
        tk.Label(top, text="📂", bg=bg, fg=c["FG"], font=("Segoe UI Emoji", 14)).pack(side="left", anchor="n", padx=(0, 10))
        words = tk.Frame(top, bg=bg)
        words.pack(side="left", fill="x", expand=True)
        label = tk.Label(words, text="Opened from outside your library", bg=bg, fg=c["FG"], font=("Segoe UI Semibold", 10),
                         anchor="w", justify="left")
        label.pack(anchor="w", fill="x")
        wrapping.append((label, 44))
        folder = os.path.dirname(path)
        label = tk.Label(words, text=f"{os.path.basename(path)} · {folder} · not added, it stays where it is", bg=bg,
                         fg=c["MUTED"], font=fonts.SMALL, anchor="w", justify="left")
        label.pack(anchor="w", fill="x")
        wrapping.append((label, 44))
        buttons = Flow(inner, bg)
        buttons.pack(fill="x", pady=(8, 0))
        buttons.add(ttk.Button(buttons, text="Move into library…", style="Accent.TButton", command=lambda: self.bring_in(path)))
        buttons.add(ttk.Button(buttons, text="Copy into library", command=lambda: self.bring_in(path, copy=True)))
        buttons.add(ttk.Button(buttons, text="Show in Explorer", command=lambda: show_in_explorer(path)))
        if same is not None:
            kind, theirs = same
            m = app.meta.get(theirs, {})
            name = " · ".join(x for x in (m.get("title"), m.get("artist")) if x) or os.path.basename(theirs)
            text = (f"You have this very file already: {name}, in {os.path.dirname(theirs)}" if kind == "file" else
                    f"You may have this already: {name} ({_kind(theirs)}, in {os.path.dirname(theirs)}). "
                    f"This one is {_kind(path)}.")
            label = tk.Label(inner, text=text, bg=bg, fg=WARN, font=fonts.SMALL, anchor="w", justify="left")
            label.pack(anchor="w", fill="x", pady=(8, 0))
            wrapping.append((label, 0))
            row = Flow(inner, bg)
            row.pack(fill="x", pady=(6, 0))
            row.add(ttk.Button(row, text="Play the one you have", command=lambda: self._play_theirs(theirs)))
            if kind == "song" and not is_steam(theirs):
                row.add(ttk.Button(row, text="Replace the one you have…", command=lambda: self.bring_in(path, replace=theirs)))
            row.add(ttk.Button(row, text="Remove this file…", command=lambda: self.remove(path)))

        def wrap(event):
            for widget, taken in wrapping:
                widget.configure(wraplength=max(80, event.width - 28 - taken))
        inner.bind("<Configure>", wrap, add="+")
        self.place()

    def place(self):
        """Across the whole window, between the songs and the player, whatever the layout: above the player at the
        bottom, under it at the top; with the player in a column of its own (or under the sidebar), along the
        bottom of the window. Again after the layout changed."""
        if self.frame is None:
            return
        arranger = getattr(self.app, "arranger", None)
        where = arranger.layout.get("player", "bottom") if arranger is not None else "bottom"
        parts = arranger.parts if arranger is not None else {}
        player, body = parts.get("player", self.below), parts.get("body")
        self.frame.pack_forget()
        if where in ("bottom", "top") and player is not None and player.winfo_manager() == "pack" \
                and str(player.pack_info().get("in")) == str(self.root):
            self.frame.pack(in_=self.root, side=where, fill="x", after=player)
        elif body is not None and body.winfo_manager() == "pack":
            self.frame.pack(in_=self.root, side="bottom", fill="x", before=body)
        else:
            self.frame.pack(in_=self.root, side="bottom", fill="x")

    def _play_theirs(self, theirs):
        self.app.play_path(theirs, self.app.queue_src, queued=True)

    def bring_in(self, path, copy=False, replace=None, asking=False):
        if not self.app.own_music_folders():
            messagebox.showinfo("Into your library", "Add a music folder of your own first, in Settings › Library. "
                                "(Steam's soundtrack folders belong to Steam.)", parent=self.root)
            return
        BringIn(self, path, copy=copy, replace=replace, asking=asking)

    def remove(self, path):
        same = self.same.get(path)
        name = os.path.basename(path)
        if not messagebox.askyesno("Remove this file", f"Put “{name}” in the Recycle Bin?\n\n{os.path.dirname(path)}"
                                   + ("\n\nThe one you have plays instead." if same else ""), parent=self.root):
            return
        position = self.app.player.position if self.app.player.current == path else None
        if not self.app.remove_opened(path):
            messagebox.showerror("Remove this file", "It couldn't be put in the Recycle Bin: it may be in use.",
                                 parent=self.root)
            return
        self.forget(path)
        self.app._flash(f"“{name}” is in the Recycle Bin")
        if same and position is not None:
            self._play_theirs(same[1])


class Flow(tk.Frame):
    """Buttons side by side; the ones that don't fit any more go on the next line (a narrow window, a large font)."""

    def __init__(self, parent, bg, gap=8, line_gap=6):
        super().__init__(parent, bg=bg, height=1)
        self.gap, self.line_gap, self.items = gap, line_gap, []
        self.bind("<Configure>", lambda e: self._fit())

    def add(self, widget):
        self.items.append(widget)
        self._fit()
        return widget

    def _fit(self):
        width = self.winfo_width()
        if width <= 1:
            width = 10_000              # (not shown yet: one line)
        x = y = line = 0
        for widget in self.items:
            w, h = widget.winfo_reqwidth(), widget.winfo_reqheight()
            if x and x + w > width:
                x, y, line = 0, y + line + self.line_gap, 0
            widget.place(x=x, y=y)
            x += w + self.gap
            line = max(line, h)
        height = max(1, y + line)
        if int(self.cget("height")) != height:
            self.configure(height=height)


def show_in_explorer(path):
    subprocess.Popen(f'explorer /select,"{path}"')


class BringIn:
    """Move (or copy) an opened song into the library: which music folder, which folder in it; and when the library may
    have it already, keep both or replace the one there."""

    def __init__(self, bar, path, copy=False, replace=None, asking=False):
        self.bar, self.app, self.path = bar, bar.app, path
        app, root = self.app, bar.root
        same = bar.same.get(path)
        if same is None and path not in bar.same:
            same = bar.same[path] = app.same_in_library(path)
        self.theirs = same[1] if same and same[0] == "song" and not is_steam(same[1]) else None
        meta = app.meta.get(path, {})
        from ..core.opened import folder_choices
        self.choices = folder_choices(meta)
        win = self.win = tk.Toplevel(root, bg=app._palette["BG"])
        win.withdraw()
        win.title("Play it only, or into your library?" if asking else "Into your library")
        win.resizable(False, False)
        win.transient(root)
        win.bind("<Escape>", lambda e: win.destroy())
        page = ttk.Frame(win, padding=(22, 18, 22, 16))
        page.pack(fill="both", expand=True)
        if asking:
            ttk.Label(page, text="Opened from outside your library: play it only, or move it in?",
                      font=("Segoe UI Semibold", 11)).pack(anchor="w", pady=(0, 10))
        grid = ttk.Frame(page)
        grid.pack(fill="x")
        ttk.Label(grid, text="File", style="Muted.TLabel").grid(row=0, column=0, sticky="w", pady=3)
        ttk.Label(grid, text=f"{os.path.basename(path)}   ·   {os.path.dirname(path)}").grid(row=0, column=1, sticky="w", padx=(14, 0))
        ttk.Label(grid, text="Into", style="Muted.TLabel").grid(row=1, column=0, sticky="w", pady=3)
        folders = app.own_music_folders()
        self.into = ttk.Combobox(grid, state="readonly", values=folders, width=56)
        self.into.set(folders[0])
        self.into.grid(row=1, column=1, sticky="w", padx=(14, 0))
        self.into.bind("<<ComboboxSelected>>", lambda e: self._show())
        ttk.Label(grid, text="Folder in it", style="Muted.TLabel").grid(row=2, column=0, sticky="w", pady=3)
        inside = ttk.Frame(grid)
        inside.grid(row=2, column=1, sticky="w", padx=(14, 0))
        self.inside = ttk.Combobox(inside, values=[c or "(right in it)" for c in self.choices], width=44)
        self.inside.set(self.choices[0] or "(right in it)")
        self.inside.pack(side="left")
        self.inside.bind("<<ComboboxSelected>>", lambda e: self._show())
        self.inside.bind("<KeyRelease>", lambda e: self._show())
        ttk.Button(inside, text="Choose…", command=self._choose).pack(side="left", padx=(8, 0))
        ttk.Label(grid, text="Becomes", style="Muted.TLabel").grid(row=3, column=0, sticky="w", pady=3)
        self.becomes = ttk.Label(grid, text="", wraplength=520)
        self.becomes.grid(row=3, column=1, sticky="w", padx=(14, 0))
        self.how = tk.StringVar(win, "replace" if replace else "both")
        self.recycle = tk.BooleanVar(win, True)
        if self.theirs is not None:
            m = app.meta.get(self.theirs, {})
            box = ttk.Frame(page)
            box.pack(fill="x", pady=(12, 0))
            ttk.Label(box, text=f"You may have this already: {m.get('title') or os.path.basename(self.theirs)} "
                                f"({_kind(self.theirs)}, in {os.path.dirname(self.theirs)}). This one is {_kind(path)}.",
                      foreground=WARN, wraplength=600).pack(anchor="w")
            ttk.Radiobutton(box, text="Keep both", value="both", variable=self.how, command=self._show).pack(anchor="w", pady=(6, 0))
            ttk.Radiobutton(box, text="Replace the one you have: it goes into that one's folder, and its playlists, "
                                      "Up next, Favourites and plays go over to this one", value="replace",
                            variable=self.how, command=self._show).pack(anchor="w")
            self.recycle_box = ttk.Checkbutton(box, text="Put the old file in the Recycle Bin", variable=self.recycle)
            self.recycle_box.pack(anchor="w", padx=(22, 0), pady=(2, 0))
        ttk.Label(page, text="It keeps playing. A file with the same name there gets “(2)”. Steam soundtrack folders "
                             "aren't in the list.", style="Muted.TLabel", font=fonts.SMALL).pack(anchor="w", pady=(10, 0))
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(14, 0))
        self.main = ttk.Button(row, text="Copy" if copy else "Move", style="Accent.TButton",
                               command=lambda: self.done(copy))
        self.main.pack(side="left")
        self.other = ttk.Button(row, text="Move instead" if copy else "Copy instead", command=lambda: self.done(not copy))
        self.other.pack(side="left", padx=(8, 0))
        ttk.Button(row, text="Only play it" if asking else "Cancel", command=win.destroy).pack(side="left", padx=(8, 0))
        self._show()
        win.update_idletasks()
        win.geometry(f"+{root.winfo_rootx() + max(0, (root.winfo_width() - win.winfo_reqwidth()) // 2)}"
                     f"+{root.winfo_rooty() + max(0, (root.winfo_height() - win.winfo_reqheight()) // 3)}")
        win.deiconify()
        wait_over(win, root)
        win.focus_set()

    def _inside(self):
        text = self.inside.get().strip()
        return "" if text == "(right in it)" else text.strip("\\/ ")

    def target(self):
        if self.theirs is not None and self.how.get() == "replace":
            return os.path.join(os.path.dirname(self.theirs), os.path.basename(self.path))
        return os.path.join(self.into.get(), self._inside(), os.path.basename(self.path))

    def _show(self):
        replacing = self.theirs is not None and self.how.get() == "replace"
        if replacing:       # (it goes into the folder of the one it replaces)
            self.into.state(["disabled"])
            self.inside.state(["disabled"])
        else:
            self.into.state(["!disabled", "readonly"])
            self.inside.state(["!disabled"])
        if self.theirs is not None:
            self.recycle_box.state(["!disabled" if replacing else "disabled"])
        self.becomes.configure(text=self.target())

    def _choose(self):
        base = self.into.get()
        folder = filedialog.askdirectory(title="A folder in your music folder", initialdir=os.path.join(base, self._inside())
                                         if os.path.isdir(os.path.join(base, self._inside())) else base, parent=self.win)
        if not folder:
            return
        folder = os.path.normpath(folder)
        for root_folder in self.app.own_music_folders():
            if os.path.normcase(folder + os.sep).startswith(os.path.normcase(os.path.normpath(root_folder) + os.sep)) \
                    or os.path.normcase(folder) == os.path.normcase(os.path.normpath(root_folder)):
                self.into.set(root_folder)
                rest = os.path.relpath(folder, root_folder)
                self.inside.set("(right in it)" if rest == "." else rest)
                self._show()
                return
        messagebox.showinfo("Into your library", "Pick a folder inside one of your music folders.", parent=self.win)

    def done(self, copy):
        replace = self.theirs if self.theirs is not None and self.how.get() == "replace" else None
        try:
            new = self.app.bring_in(self.path, self.target(), copy=copy, replace=replace,
                                    recycle=bool(replace) and self.recycle.get())
        except OSError as exc:
            messagebox.showerror("Into your library", f"That didn't work:\n\n{exc.strerror or exc}", parent=self.win)
            return
        self.win.destroy()
        self.bar.forget(self.path)
        self.bar.refresh()
        if not replace:
            self.app._flash(f"{'Copied' if copy else 'Moved'} into your library: {os.path.basename(new)}", 6000)
