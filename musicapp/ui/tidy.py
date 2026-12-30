"""Tidy up folders (core/tidy.py, board 235): every move first, ticked; nothing moves before Tidy up is pressed.
Then a Done page with Undo, which also works after the player was closed (the log is in data/library/tidy.json)."""

import os
import subprocess
import time
import tkinter as tk
from tkinter import filedialog, messagebox
from tkinter import ttk

from ..core import tidy
from . import fonts

GOLD = "#e0b354"
WIDTH = 700
FILTERS = (("all", "All"), ("look", "Look at"), ("series", "Series"), ("names", "Names"), ("empty", "Empty"))
SHOWN = 400                     # rows at most (the rest: "… and N more")


def _path(path, root):
    rel = os.path.relpath(path, os.path.dirname(root)) if path else ""
    return "  ›  ".join(rel.split(os.sep)[1:]) or os.path.basename(path)


class TidyWindow:
    def __init__(self, app):
        self.app = app
        c = self.colors = app._palette
        self.moves = []
        self._rows = {}
        self._vars = {}             # id(move) -> its tick
        self._shown = []            # the moves the filter and the search show now
        self._search_job = None
        self.series_names = {}
        self.filter = "all"
        self._job = None
        folders = app.own_music_folders()
        win = self.win = tk.Toplevel(app.root, bg=c["BG"])
        win.withdraw()
        win.title("Tidy up folders")
        win.transient(app.root)
        win.minsize(WIDTH, 520)
        win.bind("<Escape>", lambda e: self.close())
        win.protocol("WM_DELETE_WINDOW", self.close)
        self.page = ttk.Frame(win, padding=(22, 18, 22, 14))
        self.page.pack(fill="both", expand=True)
        self.folder = tk.StringVar(win, folders[0] if folders else "")
        self.search = tk.StringVar(win)
        self.search.trace_add("write", lambda *a: self._search_later())
        self.remove_empty = tk.BooleanVar(win, True)
        self._build_choose(folders)
        win.update_idletasks()
        root = app.root
        win.geometry(f"{WIDTH + 44}x{min(820, max(560, root.winfo_height() - 40))}"
                     f"+{max(0, root.winfo_rootx() + (root.winfo_width() - WIDTH - 44) // 2)}"
                     f"+{max(0, root.winfo_rooty() + 20)}")
        win.deiconify()
        win.focus_set()
        self.look()

    # ------------------------------------------------------------ the page with the moves
    def _clear(self):
        """A new, empty page. (The old one goes in one go: one by one, hundreds of rows take a while.)"""
        old = self.page
        self.page = ttk.Frame(self.win, padding=(22, 18, 22, 14))
        old.pack_forget()
        self.page.pack(fill="both", expand=True)
        self.win.tk.call("destroy", old._w)
        self.win.unbind("<MouseWheel>")
        self._rows = {}

    def _build_choose(self, folders):
        c = self.colors
        self._clear()
        page = self.page
        ttk.Label(page, text="Tidy up folders", font=("Segoe UI Semibold", 13)).pack(anchor="w")
        ttk.Label(page, text="One folder per game or series, A–Z, with clean names. Song files and their tags "
                             "stay as they are; Steam's soundtrack folder is never tidied.", wraplength=WIDTH, style="Muted.TLabel", font=fonts.SMALL).pack(anchor="w", pady=(2, 10))
        form = ttk.Frame(page)
        form.pack(fill="x")
        form.columnconfigure(1, weight=1)

        def row(r, label):
            ttk.Label(form, text=label, style="Muted.TLabel").grid(row=r, column=0, sticky="nw", padx=(0, 14), pady=3)
            cell = ttk.Frame(form)
            cell.grid(row=r, column=1, sticky="we", pady=3)
            return cell

        cell = row(0, "Folder")
        if len(folders) > 1:
            box = ttk.Combobox(cell, textvariable=self.folder, values=folders, state="readonly", width=34)
            box.pack(side="left")
            box.bind("<<ComboboxSelected>>", lambda e: self.look())
        else:
            ttk.Label(cell, text=self.folder.get() or "No music folder of your own").pack(side="left")
        self.left_cell = row(1, "Left out")
        ttk.Label(row(2, "Games"), text="One folder per game or series, A–Z").pack(side="left")
        ttk.Label(row(3, "Names"), text="Without platforms, “gamerip”, years or “(MP3)”").pack(side="left")
        ttk.Checkbutton(page, text="Remove empty folders (to the Recycle Bin)", variable=self.remove_empty,
                        command=self._apply_filter).pack(anchor="w", pady=(6, 0))

        self.summary = tk.Label(page, text="Looking…", bg="#233049", fg=c["FG"], anchor="w", justify="left",
                                padx=10, pady=7, font=fonts.SMALL, highlightthickness=1, highlightbackground="#3d5488")
        self.summary.pack(fill="x", pady=(10, 8))
        find = tk.Frame(page, bg=c["PANEL"], highlightthickness=1, highlightbackground=c["TRACK_BG"])
        find.pack(fill="x", pady=(0, 6))
        tk.Label(find, text="🔍", bg=c["PANEL"], fg=c["MUTED"], font=fonts.SMALL).pack(side="left", padx=(8, 2))
        self.search_entry = tk.Entry(find, textvariable=self.search, bg=c["PANEL"], fg=c["FG"],
                                     insertbackground=c["FG"], relief="flat", font=fonts.SMALL)
        self.search_entry.pack(side="left", fill="x", expand=True, ipady=4, padx=(0, 8))
        self._hint_search = tk.Label(find, text="Find a game…", bg=c["PANEL"], fg=c["MUTED"], font=fonts.SMALL)
        self._hint_search.place(x=28, rely=0.5, anchor="w")
        self._hint_search.bind("<Button-1>", lambda e: self.search_entry.focus_set())
        bar = ttk.Frame(page)
        bar.pack(fill="x", pady=(0, 4))
        self.filter_buttons = {}
        for key, text in FILTERS:
            b = ttk.Button(bar, text=text, style="Eq.TButton", command=lambda k=key: self._set_filter(k))
            b.pack(side="left", padx=(0, 6))
            self.filter_buttons[key] = b
        for text, on in (("Untick all", False), ("Tick all", True)):
            link = tk.Label(bar, text=text, bg=c["BG"], fg=c["ACCENT"], font=fonts.SMALL, cursor="hand2")
            link.pack(side="right", padx=(6, 0))
            link.bind("<Button-1>", lambda e, on=on: self._set_all(on))
        tk.Label(bar, text="·", bg=c["BG"], fg=c["MUTED"], font=fonts.SMALL).pack(side="right", before=link)

        foot = ttk.Frame(page)
        foot.pack(side="bottom", fill="x", pady=(10, 0))
        self.go = ttk.Button(foot, text="Tidy up", style="Accent.TButton", command=self.start)
        self.go.pack(side="left")
        ttk.Button(foot, text="Cancel", command=self.close).pack(side="left", padx=8)
        log = self.app.tidy_log()
        if log:
            when = time.strftime("%d %b %H:%M", time.localtime(log.get("when", 0)))
            ttk.Button(foot, text=f"Undo the tidy-up of {when}", command=self.undo).pack(side="left")
        self.hint = ttk.Label(foot, text="Nothing moves before you press Tidy up", style="Muted.TLabel",
                              font=fonts.SMALL)
        self.hint.pack(side="right")

        body = tk.Frame(page, bg=c["BG"])
        body.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(body, bg=c["BG"], highlightthickness=0, bd=0)
        scroll = ttk.Scrollbar(body, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.list = tk.Frame(self.canvas, bg=c["BG"])
        self._inside = self.canvas.create_window(0, 0, window=self.list, anchor="nw")
        self.list.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._inside, width=e.width))
        self.win.bind("<MouseWheel>", lambda e: self.canvas.yview_scroll(int(-e.delta / 120) * 3, "units"))
        self._show_left_out()

    def _show_left_out(self):
        for w in self.left_cell.winfo_children():
            w.destroy()
        root = self.folder.get()
        for path in self.app.tidy_left_out(root):
            ttk.Label(self.left_cell, text=os.path.relpath(path, root) if _inside(path, root) else path).pack(
                side="left", padx=(0, 4))
            if path in self.app.tidy_choices.get("left_out", []):
                ttk.Button(self.left_cell, text="✕", style="Eq.TButton", width=2,
                           command=lambda p=path: self._leave_in(p)).pack(side="left", padx=(0, 10))
            else:
                ttk.Label(self.left_cell, text="(the YouTube plugin's downloads)  ", style="Muted.TLabel",
                          font=fonts.SMALL).pack(side="left")
        ttk.Button(self.left_cell, text="＋ Leave out a folder…", style="Eq.TButton", command=self._leave_out).pack(
            side="left")

    def _leave_out(self):
        root = self.folder.get()
        path = filedialog.askdirectory(parent=self.win, initialdir=root, title="Leave out a folder")
        if not path:
            return
        path = os.path.normpath(path)
        if not _inside(path, root) or os.path.normcase(path) == os.path.normcase(root):
            messagebox.showinfo("Tidy up folders", "Choose a folder inside the music folder.", parent=self.win)
            return
        left = self.app.tidy_choices.setdefault("left_out", [])
        if path not in left:
            left.append(path)
            self.app.save_tidy_choices()
        self._show_left_out()
        self.look()

    def _leave_in(self, path):
        left = self.app.tidy_choices.setdefault("left_out", [])
        if path in left:
            left.remove(path)
            self.app.save_tidy_choices()
        self._show_left_out()
        self.look()

    def look(self):
        """Work out the moves again (once every song is loaded)."""
        if self._job is not None:
            self.win.after_cancel(self._job)
            self._job = None
        app = self.app
        root = self.folder.get()
        if app.scanning:
            self.summary.configure(text="Songs are still loading…")
            self._job = self.win.after(500, self.look)
            return
        if not root or not os.path.isdir(root):
            self.summary.configure(text="There's no music folder of your own to tidy up.")
            self.go.state(["disabled"])
            return
        self.summary.configure(text="Looking…")
        self.win.update_idletasks()
        ticks = {(m.kind, m.src): m.on for m in self.moves}
        self.moves = app.tidy_plan(root, self.series_names)
        for m in self.moves:
            m.on = ticks.get((m.kind, m.src), m.on)
        if self._rows:
            self.win.tk.call("destroy", *[row._w for row in self._rows.values()])
            self._rows = {}
        self._vars = {}
        self._apply_filter()

    def _visible(self):
        empty = self.remove_empty.get()
        return [m for m in self.moves if empty or m.kind != tidy.EMPTY]

    def _set_filter(self, key):
        self.filter = key
        self._apply_filter()

    def _apply_filter(self):
        moves = self._visible()
        counts = {"all": len(moves), "look": sum(m.look for m in moves),
                  "series": sum(m.group == "series" for m in moves),
                  "names": sum(m.kind == tidy.MOVE and m.group != "series" for m in moves),
                  "empty": sum(m.kind == tidy.EMPTY for m in moves)}
        for key, text in FILTERS:
            b = self.filter_buttons[key]
            b.configure(text=f"{text} ({counts[key]})" if key != "all" else text,
                        style="EqOn.TButton" if key == self.filter else "Eq.TButton")
        pick = {"all": lambda m: True, "look": lambda m: m.look, "series": lambda m: m.group == "series",
                "names": lambda m: m.kind == tidy.MOVE and m.group != "series",
                "empty": lambda m: m.kind == tidy.EMPTY}[self.filter]
        wanted = tidy._fold(self.search.get()).split()
        root = os.path.dirname(self.folder.get())
        found = lambda m: all(w in tidy._fold(os.path.relpath(m.src, root) + " " + os.path.relpath(m.dst or m.src, root))
                              for w in wanted)
        self._shown = [m for m in moves if pick(m) and found(m)]
        self._fill(self._shown)
        self._summarise()

    def _search_later(self):
        if self._hint_search.winfo_exists():
            if self.search.get():
                self._hint_search.place_forget()
            else:
                self._hint_search.place(x=28, rely=0.5, anchor="w")
        if self._search_job is not None:
            self.win.after_cancel(self._search_job)
        self._search_job = self.win.after(150, self._searched)

    def _searched(self):
        self._search_job = None
        if self.moves:
            self._apply_filter()

    def _summarise(self):
        moves = [m for m in self._visible() if m.on]
        n = sum(m.kind == tidy.MOVE for m in moves)
        songs = sum(m.songs for m in moves)
        empty = sum(m.kind == tidy.EMPTY for m in moves)
        look = sum(m.look for m in moves)
        if not self.moves:
            text = "Everything is tidy already: nothing to move."
        else:
            text = (f"{n:,} folder{'s' if n != 1 else ''} move · {songs:,} songs, their covers come along"
                    + (f" · {empty} empty folder{'s' if empty != 1 else ''} go" if empty else "")
                    + (f" · {look} to look at" if look else ""))
            before = sum(m.unticked_before and not m.on for m in self._visible())
            if before:
                text += f" · {before} unticked last time"
        lists = tidy.smart_lists_in(self.app.smart, [m.src for m in moves if m.kind == tidy.MOVE])
        if lists:
            text += ("\nSmart playlist" + ("s " if len(lists) > 1 else " ") + ", ".join(f"“{x}”" for x in lists)
                     + " look for songs by folder: change " + ("their" if len(lists) > 1 else "its")
                     + " Folder rule after the tidy-up.")
        self.summary.configure(text=text)
        self.go.state(["!disabled" if moves else "disabled"])

    def _fill(self, moves):
        """Show these moves (their rows are made once per plan: switching filters only shows or hides them)."""
        for row in self.list.pack_slaves():
            row.pack_forget()
        self.canvas.yview_moveto(0)
        for m in moves[:SHOWN]:
            row = self._rows.get(id(m))
            if row is None:
                row = self._rows[id(m)] = self._row(m)
            row.pack(fill="x")
        if len(moves) > SHOWN:
            more = self._rows.get("more")
            if more is None:
                more = self._rows["more"] = ttk.Label(self.list, style="Muted.TLabel")
            more.configure(text=f"… and {len(moves) - SHOWN:,} more")
            more.pack(anchor="w", pady=6)

    def _row(self, m):
        c = self.colors
        root = self.folder.get()
        wrap = WIDTH - 60
        box = tk.Frame(self.list, bg=c["BG"])
        line = tk.Frame(box, bg=c["BG"])
        line.pack(fill="x")
        var = self._vars[id(m)] = tk.BooleanVar(self.win, m.on)
        ttk.Checkbutton(line, variable=var, command=lambda m=m, v=var: self._tick(m, v)).pack(
            side="left", anchor="n", pady=(6, 0))
        text = tk.Frame(line, bg=c["BG"])
        text.pack(side="left", fill="x", expand=True, pady=5)
        tk.Label(text, text=_path(m.src, root), bg=c["BG"], fg=c["MUTED"], font=fonts.SMALL, anchor="w",
                 justify="left", wraplength=wrap).pack(anchor="w")
        if m.kind == tidy.EMPTY:
            after = "to the Recycle Bin (empty)"
        elif os.path.normcase(m.dst) == os.path.normcase(m.src):
            after = "stays here"
        else:
            after = _path(m.dst, root)
        if m.renames:
            n = len(m.renames)
            after += f"   ·  {n} name{'s' if n > 1 else ''} inside cleaned"
        if m.own_name:
            after += "   (your name)"
        tk.Label(text, text="→ " + after, bg=c["BG"], fg=c["FG"], font=fonts.SMALL, anchor="w",
                 justify="left", wraplength=wrap).pack(anchor="w")
        note = tk.Frame(text, bg=c["BG"])
        note.pack(anchor="w")
        said = []
        if m.look:
            said.append("Look at: " + m.note[:1].lower() + m.note[1:])
        elif m.note:
            said.append(m.note)
        if m.unticked_before:
            said.append("Unticked last time: stays unticked")
        if said:
            tk.Label(note, text=" · ".join(said), bg=c["BG"], fg=GOLD, font=fonts.SMALL).pack(side="left",
                                                                                             padx=(0, 10))
        links = []
        if m.look and m.series:
            links.append(("Change name…", lambda m=m: self._rename_series(m)))
        if m.kind == tidy.MOVE:
            links.append(("Rename…", lambda m=m: self._rename(m)))
        for i, (label, do) in enumerate(links):
            link = tk.Label(note, text=label, bg=c["BG"], fg=c["ACCENT"], font=fonts.SMALL, cursor="hand2")
            link.pack(side="left", padx=(0, 10))
            link.bind("<Button-1>", lambda e, do=do: do())
        if m.renames:
            tip = "\n".join(f"{os.path.basename(k)}  →  {v}" for k, v in list(m.renames.items())[:12])
            if len(m.renames) > 12:
                tip += f"\n… and {len(m.renames) - 12} more"
            tk.Label(text, text=tip, bg=c["BG"], fg=c["MUTED"], font=fonts.SMALL, anchor="w", justify="left",
                     wraplength=wrap, padx=14).pack(anchor="w")
        tk.Frame(box, bg=c["TRACK_BG"], height=1).pack(fill="x")
        stack = [box]
        while stack:
            w = stack.pop()
            w.bind("<Button-3>", lambda e, m=m: self._menu(e, m), add="+")
            stack += w.winfo_children()
        return box

    def _menu(self, event, m):
        c = self.colors
        menu = tk.Menu(self.win, tearoff=0, bg=c["PANEL"], fg=c["FG"], activebackground=c["ACCENT"],
                       activeforeground=c["ON_ACCENT"], bd=0)
        menu.add_command(label="Show in Explorer", command=lambda: _explorer(m.src))
        if m.kind == tidy.MOVE:
            menu.add_command(label="Rename…", command=lambda: self._rename(m))
        menu.add_separator()
        menu.add_command(label="Untick" if m.on else "Tick", command=lambda: self._set(m, not m.on))
        menu.tk_popup(event.x_root, event.y_root)

    def _set(self, move, on, save=True):
        move.on = on
        var = self._vars.get(id(move))
        if var is not None:
            var.set(on)
        if save:
            self._remember([move])
            self._summarise()

    def _set_all(self, on):
        """Tick all · Untick all: the moves shown now (this filter, this search)."""
        for m in self._shown:
            self._set(m, on, save=False)
        self._remember(self._shown)
        self._summarise()

    def _remember(self, moves):
        """What the user unticked is unticked next time too."""
        unticked = self.app.tidy_choices["unticked"]
        for m in moves:
            if not m.on and m.src not in unticked:
                unticked.append(m.src)
            elif m.on and m.src in unticked:
                unticked.remove(m.src)
        self.app.save_tidy_choices()

    def _rename(self, move):
        """Rename…: the user's own name for where this folder goes (used every next time too)."""
        from ..app import ask_name
        name = ask_name(self.win, "Rename", "The folder's new name (empty: the suggested name again):",
                        os.path.basename(move.dst))
        if name is None:
            return
        name = name.strip().rstrip(". ")
        names = self.app.tidy_choices["names"]
        if not name:
            names.pop(move.src, None)
        elif any(ch in name for ch in '<>:"/\\|?*'):
            messagebox.showinfo("Rename", 'A folder name can\'t have any of these: < > : " / \\ | ? *',
                                parent=self.win)
            return
        else:
            names[move.src] = name
        self.app.save_tidy_choices()
        self.look()

    def _tick(self, move, var):
        move.on = var.get()
        self._remember([move])
        self._summarise()

    def _rename_series(self, move):
        from ..app import ask_name
        name = ask_name(self.win, "Series name", "The series folder's name:",
                        {**self.app.tidy_choices["series"], **self.series_names}.get(tidy._fold(move.series), move.series))
        if name and name.strip():
            self.series_names[tidy._fold(move.series)] = name.strip().rstrip(". ")
            self.app.tidy_choices["series"][tidy._fold(move.series)] = name.strip().rstrip(". ")
            self.app.save_tidy_choices()
            self.look()

    # ------------------------------------------------------------ doing it
    def start(self):
        moves = [m for m in self._visible() if m.on]
        if not moves:
            return
        self._busy("Moving…")
        self.app.tidy_up(self.folder.get(), moves, self._finished)

    def undo(self):
        log = self.app.tidy_log()
        if not log:
            return
        self._busy("Putting everything back…")
        self.app.undo_tidy(self._undone)

    def _busy(self, text):
        self._clear()
        ttk.Label(self.page, text="Tidy up folders", font=("Segoe UI Semibold", 13)).pack(anchor="w")
        self.progress_text = ttk.Label(self.page, text=text)
        self.progress_text.pack(anchor="w", pady=(12, 6))
        self.bar = ttk.Progressbar(self.page, mode="determinate", length=WIDTH - 40)
        self.bar.pack(anchor="w")
        self._follow()

    def _follow(self):
        job = self.app.tidy_job
        if job is not None and self.win.winfo_exists():
            self.bar.configure(maximum=max(1, job.total), value=job.done)
            self.progress_text.configure(text="Getting ready…" if not job.total else
                                         f"{'Moving' if job.kind == 'tidy' else 'Putting back'} "
                                         f"{job.done:,} of {job.total:,} files…")
            self.win.after(150, self._follow)

    def _done_page(self, title, lines, failed, undo):
        self._clear()
        page = self.page
        ttk.Label(page, text=title, font=("Segoe UI Semibold", 15)).pack(anchor="w")
        ttk.Label(page, text=lines[0], wraplength=WIDTH).pack(anchor="w", pady=(6, 0))
        for line in lines[1:]:
            ttk.Label(page, text=line, style="Muted.TLabel", wraplength=WIDTH).pack(anchor="w")
        if failed:
            ttk.Label(page, text=f"{len(failed):,} file{'s' if len(failed) > 1 else ''} couldn't move:",
                      foreground=GOLD).pack(anchor="w", pady=(10, 2))
            for path, why in failed[:8]:
                ttk.Label(page, text=f"{os.path.basename(path)}: {why}", style="Muted.TLabel", font=fonts.SMALL,
                          wraplength=WIDTH).pack(anchor="w")
        buttons = ttk.Frame(page)
        buttons.pack(anchor="w", pady=(14, 0))
        if undo:
            ttk.Button(buttons, text="Undo the tidy-up", command=self.undo).pack(side="left")
        ttk.Button(buttons, text="Show in Explorer", command=self._explorer).pack(side="left", padx=8)
        ttk.Button(buttons, text="Close", style="Accent.TButton", command=self.close).pack(side="left")
        self.win.minsize(WIDTH, 150)
        self.win.geometry(f"{WIDTH + 44}x{170 + (40 + 22 * min(len(failed), 8) if failed else 0)}")

    def _finished(self, result):
        if not self.win.winfo_exists():
            return
        folders, empties = result["folders"], result["recycled"]
        line = (f"{folders:,} folder{'s' if folders != 1 else ''} moved"
                + (f", {empties} empty one{'s' if empties != 1 else ''} to the Recycle Bin." if empties else "."))
        self._done_page("Done", [line, "Playlists, Favourites and stats followed along."], result["failed"],
                        bool(result["moved"]))

    def _undone(self, result):
        if not self.win.winfo_exists():
            return
        n = len(result["moved"])
        self._done_page("Put back", [f"{n:,} file{'s' if n != 1 else ''} back where they were.",
                                     "Playlists, Favourites and stats followed along."], result["failed"], False)

    def _explorer(self):
        """The games folder, where the games went (the music folder when there's none)."""
        root = self.folder.get()
        games = tidy.find_games_folder(root, self.app.tidy_left_out(root)) if os.path.isdir(root) else None
        _explorer(games or root)

    # ------------------------------------------------------------ the window
    def lift(self):
        self.win.deiconify()
        self.win.lift()
        self.win.focus_set()

    def close(self):
        if self.app.tidy_job is not None:
            return                          # (it's moving: the window stays until it's done)
        if self._job is not None:
            self.win.after_cancel(self._job)
        self.app.tidy_window = None
        self.win.destroy()


def _inside(path, root):
    path, root = os.path.normcase(os.path.normpath(path)), os.path.normcase(os.path.normpath(root))
    return path == root or path.startswith(root.rstrip("\\/") + os.sep)


def _explorer(folder):
    try:
        subprocess.Popen(["explorer", os.path.normpath(folder)])
    except OSError:
        pass
