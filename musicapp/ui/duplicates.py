"""The Duplicates window: songs that are in the library more than once.

Left: the groups of copies, each with a tick for "clean this one up".
Right: the copies of the selected group, with which one to keep (the best
quality is suggested). At the bottom: what happens to the other copies.
"""

import os
import queue
import threading
import tkinter as tk
from tkinter import messagebox, ttk

from ..core.duplicates import file_info, find_groups, quality_text, suggest_keep

CHECKED, UNCHECKED = "☑", "☐"


def _size_text(size):
    if size >= 1024 ** 3:
        return f"{size / 1024 ** 3:.1f} GB"
    if size >= 1024 ** 2:
        return f"{size / 1024 ** 2:.1f} MB"
    return f"{max(1, size // 1024)} KB"


def _time_text(seconds):
    seconds = int(round(seconds))
    return f"{seconds // 60}:{seconds % 60:02d}"


class DuplicatesWindow:
    def __init__(self, app, colors):
        self.app = app
        bg, panel, fg, muted, track_bg, accent = colors
        win = self.win = tk.Toplevel(app.root, bg=bg)
        win.title("Duplicates")
        win.geometry("1220x680")
        win.minsize(1000, 520)
        win.bind("<Escape>", lambda e: self.close())
        win.protocol("WM_DELETE_WINDOW", self.close)

        style = ttk.Style()
        style.layout("Dup.Treeview", style.layout("Treeview"))
        style.configure("Dup.Treeview", rowheight=28)
        style.configure("TRadiobutton", background=bg, foreground=fg)
        style.map("TRadiobutton", background=[("active", bg)])

        head = ttk.Frame(win, padding=(22, 14, 22, 4))
        head.pack(fill="x")
        ttk.Label(head, text="Duplicates", style="View.TLabel").pack(side="left")
        self.summary = ttk.Label(head, text="Looking for songs that are in your library more than once…",
                                 style="Muted.TLabel")
        self.summary.pack(side="left", padx=12, pady=(8, 0))

        # Bottom: what to do with the copies that aren't kept.
        bottom = ttk.Frame(win, padding=(22, 8, 22, 18))
        bottom.pack(side="bottom", fill="x")
        self.recycle = tk.BooleanVar(value=True)
        ttk.Radiobutton(bottom, text="Move the other copies to the Recycle Bin (you can restore them from there)",
                        variable=self.recycle, value=True).pack(anchor="w")
        ttk.Radiobutton(bottom, text="Only remove them from the library (the files stay where they are)",
                        variable=self.recycle, value=False).pack(anchor="w", pady=(2, 0))
        row = ttk.Frame(bottom)
        row.pack(fill="x", pady=(10, 0))
        self.plan_label = ttk.Label(row, text="")
        self.plan_label.pack(side="left")
        ttk.Button(row, text="Close", command=self.close).pack(side="right")
        self.clean_btn = ttk.Button(row, text="Clean up…", style="Accent.TButton", command=self.clean_up)
        self.clean_btn.pack(side="right", padx=8)

        body = ttk.Frame(win, padding=(22, 6, 22, 0))
        body.pack(fill="both", expand=True)

        # Left: the groups.
        left = tk.Frame(body, bg=panel)
        left.pack(side="left", fill="y")
        self.groups_tree = ttk.Treeview(left, columns=("clean", "song", "copies"), show="headings",
                                        selectmode="browse", style="Dup.Treeview")
        for col, text, width, anchor in (("clean", "Clean up", 66, "center"), ("song", "Song", 220, "w"),
                                         ("copies", "Copies", 134, "w")):
            self.groups_tree.heading(col, text=text, anchor=anchor)
            self.groups_tree.column(col, width=width, stretch=col == "song", anchor=anchor)
        scroll = ttk.Scrollbar(left, orient="vertical", command=self.groups_tree.yview)
        self.groups_tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.groups_tree.pack(side="left", fill="y", padx=(6, 0), pady=6)
        self.groups_tree.bind("<<TreeviewSelect>>", lambda e: self._show_group())
        self.groups_tree.bind("<Button-1>", self._on_group_click)
        self.groups_tree.bind("<space>", lambda e: self._toggle_group(self._selected_group()))

        # Right: the copies of the chosen group.
        right = ttk.Frame(body, padding=(16, 0, 0, 0))
        right.pack(side="left", fill="both", expand=True)
        self.group_title = ttk.Label(right, text="", font=("Segoe UI", 12, "bold"))
        self.group_title.pack(anchor="w")
        self.group_hint = ttk.Label(right, text="", style="Muted.TLabel")
        self.group_hint.pack(anchor="w", pady=(0, 6))
        frame = tk.Frame(right, bg=panel)
        frame.pack(fill="both", expand=True)
        # Small starting widths: Album and Folder stretch to fill the space there is.
        cols = (("keep", "Keep", 64, "center"), ("album", "Album", 120, "w"), ("quality", "Quality", 128, "w"),
                ("length", "Length", 56, "e"), ("size", "Size", 70, "e"), ("plays", "Plays", 48, "e"),
                ("location", "Folder", 140, "w"))
        self.copies_tree = ttk.Treeview(frame, columns=[c[0] for c in cols], show="headings",
                                        selectmode="browse", style="Dup.Treeview")
        for col, text, width, anchor in cols:
            self.copies_tree.heading(col, text=text, anchor=anchor)
            self.copies_tree.column(col, width=width, minwidth=40, anchor=anchor,
                                    stretch=col in ("album", "location"))
        self.copies_tree.tag_configure("keep", foreground=accent)
        self.copies_tree.tag_configure("drop", foreground=muted)
        self.copies_tree.pack(fill="both", expand=True, padx=6, pady=6)
        self.copies_tree.bind("<Button-1>", self._on_copy_click)
        self.copies_tree.bind("<space>", lambda e: self._toggle_keep(self.copies_tree.focus()))
        self.copies_tree.bind("<Double-Button-1>", self._on_copy_double)
        self.copies_tree.bind("<<TreeviewSelect>>", lambda e: self._show_path())
        self.copies_tree.bind("<Button-3>", self._on_copy_right_click)

        self.path_label = ttk.Label(right, text="", style="Muted.TLabel")
        self.path_label.pack(anchor="w", pady=(6, 0))
        row = ttk.Frame(right)
        row.pack(fill="x", pady=(6, 0))
        ttk.Label(row, text="Click Keep to choose. Double-click a copy to listen to it.",
                  style="Muted.TLabel").pack(side="left")
        self.not_dupes_btn = ttk.Button(row, text="These aren't duplicates", command=self.not_duplicates)
        self.not_dupes_btn.pack(side="right")

        # Data
        self.groups = []          # lists of paths
        self.keep = []            # per group: the paths to keep
        self.chosen = []          # per group: True once the user picked by hand
        self.include = []         # per group: clean it up?
        self.infos = {}           # path -> file info (filled in by a background thread)
        self._info_queue = queue.Queue()
        self._stop = threading.Event()
        self._job = None
        self.find()
        win.focus_set()

    # ------------------------------------------------------------ finding
    def find(self):
        """(Re)build the list of groups from the library as it is now."""
        app = self.app
        self.groups = find_groups(app.meta, app.library, app.not_duplicates)
        self.keep = [None] * len(self.groups)
        self.chosen = [False] * len(self.groups)
        # Copies on one album (e.g. an MP3 and a FLAC version) are ticked to be
        # cleaned up. A song that's also on a compilation is left to you:
        # removing it would leave a gap in that album.
        self.include = [self._same_album(g) for g in self.groups]
        for i in range(len(self.groups)):
            self._suggest(i)
        self.groups_tree.delete(*self.groups_tree.get_children())
        for i, group in enumerate(self.groups):
            self.groups_tree.insert("", "end", iid=str(i), values=self._group_values(i))
        missing = [p for g in self.groups for p in g if p not in self.infos]
        if missing:
            threading.Thread(target=self._read_infos, args=(missing,), daemon=True).start()
            self._job = self.win.after(150, self._take_infos)
        if self.groups:
            self.groups_tree.selection_set("0")
            self.groups_tree.focus("0")
        self._show_group()
        self._update_summary()

    def _same_album(self, group):
        albums = {self.app.track_album.get(p) for p in group}
        return len(albums) == 1

    def _read_infos(self, paths):
        for path in paths:
            if self._stop.is_set():
                return
            self._info_queue.put((path, file_info(path)))

    def _take_infos(self):
        """Quality/size info arriving from the background thread."""
        self._job = None
        got = False
        while True:
            try:
                path, info = self._info_queue.get_nowait()
            except queue.Empty:
                break
            self.infos[path] = info
            got = True
        if got:
            for i in range(len(self.groups)):
                self._suggest(i)
            self._show_group(keep_selection=True)
            self._update_summary()
        if any(p not in self.infos for g in self.groups for p in g):
            self._job = self.win.after(250, self._take_infos)

    def _suggest(self, i):
        if self.chosen[i]:
            return
        app = self.app
        self.keep[i] = {suggest_keep(self.groups[i], self.infos, app.history.plays, app.playlist_count)}

    # ------------------------------------------------------------ showing
    def _group_values(self, i):
        group = self.groups[i]
        m = self.app.meta[group[0]]
        song = f"{m['title']} — {m['artist']}" if m["artist"] else m["title"]
        where = "same album" if self._same_album(group) else "different albums"
        return (CHECKED if self.include[i] else UNCHECKED, song, f"{len(group)} × {where}")

    def _selected_group(self):
        sel = self.groups_tree.selection()
        return int(sel[0]) if sel else None

    def _show_group(self, keep_selection=False):
        i = self._selected_group()
        focus = self.copies_tree.focus() if keep_selection else None
        self.copies_tree.delete(*self.copies_tree.get_children())
        if i is None:
            self.group_title.configure(text="No duplicates found" if not self.groups else "")
            self.group_hint.configure(text="Every song in your library is there once." if not self.groups else "")
            self.not_dupes_btn.state(["disabled"])
            return
        self.not_dupes_btn.state(["!disabled"])
        group, app = self.groups[i], self.app
        m = app.meta[group[0]]
        self.group_title.configure(text=f"{m['title']} — {m['artist']}" if m["artist"] else m["title"])
        self.group_hint.configure(text=("Cleaned up when you press Clean up." if self.include[i] else
                                        "Not ticked: left as it is. Tick it on the left to clean it up."))
        for path in group:
            meta, info = app.meta[path], self.infos.get(path)
            kept = path in self.keep[i]
            folder = self._folder_text(path)
            self.copies_tree.insert("", "end", iid=path, tags=("keep" if kept else "drop",), values=(
                "✓ Keep" if kept else "", meta["album"] or "—", quality_text(info), _time_text(meta["length"]),
                _size_text(info["size"]) if info and info["size"] else "…", app.history.plays(path) or "",
                folder))
        if focus and self.copies_tree.exists(focus):
            self.copies_tree.focus(focus)
            self.copies_tree.selection_set(focus)

    @staticmethod
    def _folder_text(path):
        """The last two folders of the path: where copies usually differ."""
        parts = os.path.normpath(os.path.dirname(path)).split(os.sep)
        return ("…" + os.sep if len(parts) > 2 else "") + os.sep.join(parts[-2:])

    def _show_path(self):
        sel = self.copies_tree.selection()
        self.path_label.configure(text=sel[0] if sel else "")

    def _plan(self):
        """[(keep, [drops])] for the ticked groups."""
        plan = []
        for i, group in enumerate(self.groups):
            if self.include[i]:
                keep = self.keep[i]
                drops = [p for p in group if p not in keep]
                if drops:
                    plan.append((sorted(keep, key=group.index)[0], drops))
        return plan

    def _update_summary(self):
        groups = len(self.groups)
        extra = sum(len(g) - 1 for g in self.groups)
        if not groups:
            self.summary.configure(text="No songs are in your library more than once.")
        else:
            checking = sum(1 for g in self.groups for p in g if p not in self.infos)
            text = f"{groups:,} songs have more than one copy ({extra:,} extra copies)"
            if checking:
                text += f" · checking files, {checking:,} to go…"
            self.summary.configure(text=text)
        plan = self._plan()
        drops = [p for _keep, d in plan for p in d]
        size = sum((self.infos.get(p) or {}).get("size", 0) for p in drops)
        if drops:
            text = f"Clean up {len(drops):,} cop{'ies' if len(drops) != 1 else 'y'} in {len(plan):,} ticked group{'s' if len(plan) != 1 else ''}"
            text += f" ({_size_text(size)})" if size else ""
        else:
            text = "Tick groups on the left to clean them up."
        self.plan_label.configure(text=text)
        self.clean_btn.state(["!disabled"] if drops else ["disabled"])

    # ------------------------------------------------------------ choosing
    def _on_group_click(self, event):
        if self.groups_tree.identify_region(event.x, event.y) == "cell" and \
                self.groups_tree.identify_column(event.x) == "#1":
            row = self.groups_tree.identify_row(event.y)
            if row:
                self._toggle_group(int(row))

    def _toggle_group(self, i):
        if i is None:
            return
        self.include[i] = not self.include[i]
        self.groups_tree.item(str(i), values=self._group_values(i))
        self._show_group(keep_selection=True)
        self._update_summary()

    def _on_copy_click(self, event):
        if self.copies_tree.identify_region(event.x, event.y) == "cell" and \
                self.copies_tree.identify_column(event.x) == "#1":
            row = self.copies_tree.identify_row(event.y)
            if row:
                self._toggle_keep(row)

    def _toggle_keep(self, path):
        i = self._selected_group()
        if i is None or not path:
            return
        keep = self.keep[i]
        if path in keep:
            if len(keep) == 1:
                messagebox.showinfo("Duplicates", "Keep at least one copy. To keep none, remove the song "
                                    "from your library instead.", parent=self.win)
                return
            keep.discard(path)
        else:
            keep.add(path)
        self.chosen[i] = True
        if not self.include[i] and len(keep) < len(self.groups[i]):
            self.include[i] = True       # picking copies means you want this one cleaned up
            self.groups_tree.item(str(i), values=self._group_values(i))
        self._show_group(keep_selection=True)
        self._update_summary()

    def _on_copy_double(self, event):
        row = self.copies_tree.identify_row(event.y)
        if row and self.copies_tree.identify_column(event.x) != "#1":
            self.app.play_path(row, self.app.queue_src)

    def _on_copy_right_click(self, event):
        row = self.copies_tree.identify_row(event.y)
        if not row:
            return
        self.copies_tree.selection_set(row)
        self.copies_tree.focus(row)
        menu = tk.Menu(self.win, tearoff=False)
        menu.add_command(label="Play", command=lambda: self.app.play_path(row, self.app.queue_src))
        menu.add_command(label="Keep only this copy", command=lambda: self._keep_only(row))
        menu.add_command(label="Show in Explorer", command=lambda: self._show_in_explorer(row))
        menu.tk_popup(event.x_root, event.y_root)

    def _keep_only(self, path):
        i = self._selected_group()
        if i is None:
            return
        self.keep[i] = {path}
        self.chosen[i] = True
        self.include[i] = True
        self.groups_tree.item(str(i), values=self._group_values(i))
        self._show_group(keep_selection=True)
        self._update_summary()

    @staticmethod
    def _show_in_explorer(path):
        import subprocess
        subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])

    def not_duplicates(self):
        i = self._selected_group()
        if i is None:
            return
        self.app.mark_not_duplicates(self.groups[i])
        self._remove_groups({i})

    def _remove_groups(self, indexes):
        """Take groups out of the list (keeping the others' choices)."""
        selected = self._selected_group()
        keep = [j for j in range(len(self.groups)) if j not in indexes]
        self.groups = [self.groups[j] for j in keep]
        self.keep = [self.keep[j] for j in keep]
        self.chosen = [self.chosen[j] for j in keep]
        self.include = [self.include[j] for j in keep]
        self.groups_tree.delete(*self.groups_tree.get_children())
        for i in range(len(self.groups)):
            self.groups_tree.insert("", "end", iid=str(i), values=self._group_values(i))
        if self.groups:
            nxt = min(sum(1 for j in keep if j < (selected or 0)), len(self.groups) - 1)
            self.groups_tree.selection_set(str(nxt))
            self.groups_tree.focus(str(nxt))
            self.groups_tree.see(str(nxt))
        self._show_group()
        self._update_summary()

    # ------------------------------------------------------------ cleaning up
    def clean_up(self):
        plan = self._plan()
        drops = [p for _keep, d in plan for p in d]
        if not drops:
            return
        size = sum((self.infos.get(p) or {}).get("size", 0) for p in drops)
        if self.recycle.get():
            what = (f"Move {len(drops):,} file{'s' if len(drops) != 1 else ''} ({_size_text(size)}) to the "
                    "Recycle Bin?\n\nYou can restore them from there.")
        else:
            what = (f"Remove {len(drops):,} cop{'ies' if len(drops) != 1 else 'y'} from your library?\n\n"
                    "The files stay where they are, but won't be added again when your folders are scanned.")
        what += ("\n\nPlaylists, Up next and play counts move over to the copies you keep.")
        if not messagebox.askyesno("Clean up duplicates", what, parent=self.win):
            return
        removed, failed = self.app.merge_duplicates(plan, self.recycle.get())
        done = {i for i, group in enumerate(self.groups)
                if self.include[i] and not any(p in failed for p in group)}
        self._remove_groups(done)
        if failed:
            names = "\n".join(os.path.basename(p) for p in failed[:8]) + ("\n…" if len(failed) > 8 else "")
            messagebox.showwarning("Clean up duplicates",
                                   f"Cleaned up {removed:,}, but {len(failed):,} couldn't be moved to the "
                                   f"Recycle Bin (in use, or no permission):\n\n{names}", parent=self.win)
        else:
            self.app._flash(f"Cleaned up {removed:,} duplicate{'s' if removed != 1 else ''}")

    # ------------------------------------------------------------ window
    def lift(self):
        self.win.deiconify()
        self.win.lift()
        self.win.focus_set()

    def close(self):
        self._stop.set()
        if self._job is not None:
            self.win.after_cancel(self._job)
        self.win.destroy()
        self.app.duplicates_window = None
