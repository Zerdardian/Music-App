"""Drag songs from the song table:
- onto the sidebar: a playlist (add them), Up next (queue them) or "＋ New" / empty space
  (new playlist);
- up or down inside a playlist or Up next, to change the order (a line shows where they go).

Files and folders dragged from Explorer (FilesFromOutside) use the same label and places. Anywhere
else in the window, they're added to the playlist that's open, or to All music. Playlist files
(.m3u, .m3u8) are imported as a playlist, or added to the playlist in the sidebar they're dropped on."""

import os
import queue
import threading
import tkinter as tk

from ..core.playlistfile import EXTENSIONS as LIST_EXTENSIONS
from .modal import asking

DRAG_DISTANCE = 6   # pixels the mouse must move before a click becomes a drag
EDGE = 18           # pixels from the table's top/bottom edge where dragging scrolls it
SCROLL_MS = 60
SHIFT, CONTROL = 0x0001, 0x0004


class SongDrag:
    def __init__(self, app, colors):
        self.app = app
        self.bg, self.panel, self.fg, self.muted, self.accent, self.hover = colors
        self.on_accent = "#000000"
        self._start = None        # (x_root, y_root) of the button press
        self._pending = None      # row to select on release (press landed on a selected row)
        self._songs = None        # songs being dragged (None while not dragging)
        self._ghost = None        # little window that follows the mouse
        self._target = None       # (kind, name, listbox, index) under the mouse
        self.lists = None         # playlist files dragged from outside: (first file name, how many)
        self._pointer = (0, 0)    # last mouse position (screen coordinates)
        self._scroll_job = None
        self._side_job = None     # the same, for the sidebar
        tree = app.tree
        self._line = tk.Frame(tree, bg=self.accent, height=2)  # where reordered songs will land
        tree.bind("<ButtonPress-1>", self._press)
        tree.bind("<B1-Motion>", self._motion)
        tree.bind("<ButtonRelease-1>", self._release)
        tree.bind("<Escape>", lambda e: self.cancel())

    @property
    def dragging(self):
        return self._songs is not None

    # ------------------------------------------------------------ mouse
    def _press(self, event):
        tree = self.app.tree
        self._start = None
        self._pending = None
        if tree.identify_region(event.x, event.y) not in ("cell", "tree"):
            return None  # column headers: sorting and resizing work as usual
        row = tree.identify_row(event.y)
        if not row:
            return None
        self._start = (event.x_root, event.y_root)
        if row in tree.selection() and not event.state & (SHIFT | CONTROL):
            # Pressing on a selected song may start dragging the whole selection,
            # so only narrow the selection down to it if the mouse is let go.
            self._pending = row
            tree.focus(row)
            tree.focus_set()
            return "break"
        return None  # normal click: Tk selects the row

    def _motion(self, event):
        if self._start is None:
            return None
        if not self.dragging:
            dx, dy = event.x_root - self._start[0], event.y_root - self._start[1]
            if dx * dx + dy * dy < DRAG_DISTANCE * DRAG_DISTANCE:
                return None
            songs = self.app._selected_paths()
            if not songs:
                return None
            self._songs = songs
            self._pending = None
            self._make_ghost()
        self._update(event.x_root, event.y_root)
        return "break"

    def _release(self, event):
        if self.dragging:
            target = self._target
            songs = self._songs
            self.cancel()
            if target is not None:
                self._drop(target, songs)
            return "break"
        if self._pending is not None:  # a plain click on a selected row
            self.app.tree.selection_set(self._pending)
            self._pending = None
        self._start = None
        return None

    @property
    def active(self):
        """True while songs are being dragged."""
        return self._ghost is not None

    def cancel(self):
        self.lists = None
        self.app.drop_sign.hide()
        self._set_target(None)
        self._line.place_forget()
        if self._side_job is not None:
            self.app.root.after_cancel(self._side_job)
            self._side_job = None
        if self._scroll_job is not None:
            self.app.root.after_cancel(self._scroll_job)
            self._scroll_job = None
        if self._ghost is not None:
            self._ghost.destroy()
            self._ghost = None
        self._songs = None
        self._start = None
        self._pending = None

    # ------------------------------------------------------------ targets
    def _target_at(self, x_root, y_root):
        app = self.app
        widget = app.root.winfo_containing(x_root, y_root)
        if widget is app.nav_pl:
            y = y_root - widget.winfo_rooty()
            index, row = app._pl_row_at(y)
            if row is None:
                return ("new", None, None, None)  # empty space under the playlists
            if row[0] != "list":
                return None                       # (a folder or a smart playlist takes no songs)
            return ("playlist", row[1], widget, index)
        if widget is app.nav_lib:
            y = y_root - widget.winfo_rooty()
            i = widget.nearest(y)
            bbox = widget.bbox(i)
            if bbox and bbox[1] <= y <= bbox[1] + bbox[3]:
                if i == app.QUEUE_NAV_INDEX:
                    return ("queue", None, widget, i)
                if i == app.FAVOURITES_NAV_INDEX:
                    return ("favourite", None, widget, i)
            return None
        if hasattr(widget, "next_block"):
            return ("queue", None, None, None)
        below = widget is app.side_scroll.page and y_root > app.nav_pl.winfo_rooty()    # under all the lists
        if below or widget in (app.new_pl_btn, app.nav_hint):
            return ("new", None, None, None)
        if widget in (app.tree, self._line) and app.reorder_blocked() is None:
            return ("reorder", self._insert_point(y_root - app.tree.winfo_rooty()), None, None)
        return None

    def _insert_point(self, y):
        """The song the dragged songs go in front of (None = the end), for a mouse
        at height y in the table. Also places the line that shows it."""
        tree = self.app.tree
        row = tree.identify_row(y)
        if row:
            top, height = tree.bbox(row)[1], tree.bbox(row)[3]
            before = row if y < top + height / 2 else (tree.next(row) or None)
        elif y < self._header_height():
            before = self._first_visible()  # over the column headers: the top of what's shown
        else:
            before = None  # below the last song
        self._place_line(before)
        return before

    def _first_visible(self):
        tree = self.app.tree
        for y in range(0, tree.winfo_height(), 4):
            row = tree.identify_row(y)
            if row:
                return row
        return None

    def _place_line(self, before):
        tree = self.app.tree
        if before is not None:
            box = tree.bbox(before)
            y = box[1] - 1 if box else None
        else:
            children = tree.get_children()
            box = tree.bbox(children[-1]) if children else None
            y = box[1] + box[3] - 1 if box else None
        if y is None:
            self._line.place_forget()
        else:
            self._line.place(x=0, y=max(0, y), relwidth=1)
            self._line.lift()

    def _set_target(self, target):
        old = self._target
        if target is None or target[0] != "reorder":
            self._line.place_forget()
        if old == target:
            return
        if old is not None and old[2] is not None:
            try:
                old[2].itemconfigure(old[3], background="", foreground="")
            except tk.TclError:
                pass  # the list changed meanwhile
        if target is not None and target[2] is not None:
            target[2].itemconfigure(target[3], background=self.accent, foreground=self.on_accent)
        self._target = target

    def _update(self, x_root, y_root):
        self._pointer = (x_root, y_root)
        target = self._target_at(x_root, y_root)
        self._set_target(target)
        self._autoscroll()
        self._scroll_side()
        kind = target[0] if target else None
        blocked = self.app.reorder_blocked()
        over_table = self.app.root.winfo_containing(x_root, y_root) in (self.app.tree, self._line)
        if kind == "reorder":
            action, color = "Move here", self.accent
        elif over_table and blocked not in (None, "other"):
            action, color = blocked, self.muted
        elif kind == "playlist":
            action, color = f"Add to “{target[1]}”", self.accent
            if target[1] == self.app.view:
                action, color = "Already in this playlist", self.muted
        elif kind == "queue":
            action, color = "Add to Up next", self.accent
        elif kind == "favourite":
            action, color = "Add to Favourites", self.accent
        elif kind == "new":
            action, color = "New playlist with " + ("this song" if len(self._songs) == 1
                                                     else "these songs"), self.accent
        elif self.app.root.winfo_containing(x_root, y_root) is self.app.nav_smart and \
                self.app._smart_at(y_root - self.app.nav_smart.winfo_rooty()) is not None:
            action, color = "Smart playlists fill themselves", self.muted
        else:
            action, color = "Drop on a playlist, Favourites or Up next", self.muted
        self._action.configure(text=action, fg=color)
        # Keep the label beside the pointer (not under it, or it would hide the target).
        self._ghost.geometry(f"+{x_root + 16}+{y_root + 14}")

    def _autoscroll(self):
        """Scroll the table while a reorder drag is held near its top or bottom edge."""
        tree = self.app.tree
        step = 0
        if self._target is not None and self._target[0] == "reorder":
            y = self._pointer[1] - tree.winfo_rooty()
            header = self._header_height()
            if y < header + EDGE:
                step = -1
            elif y > tree.winfo_height() - EDGE:
                step = 1
        if step and self._scroll_job is None:
            def scroll():
                self._scroll_job = None
                if not self.dragging:
                    return
                tree.yview_scroll(step, "units")
                self._update(*self._pointer)  # moves the line and schedules the next step
            self._scroll_job = self.app.root.after(SCROLL_MS, scroll)
        elif not step and self._scroll_job is not None:
            self.app.root.after_cancel(self._scroll_job)
            self._scroll_job = None

    def _scroll_side(self):
        """Scroll the sidebar while something is held near its top or bottom edge."""
        side = self.app.side_scroll

        def scroll():
            self._side_job = None
            if self.active and side.scroll(side.edge(*self._pointer) * 12):
                if self.dragging:
                    self._update(*self._pointer)        # another playlist is under the mouse now
                else:
                    self.files_over(None, *self._pointer)
        if self._side_job is None and side.edge(*self._pointer):
            self._side_job = self.app.root.after(SCROLL_MS // 2, scroll)

    def _header_height(self):
        """Height of the column headers: the top of the first row on screen."""
        first = self._first_visible()
        box = self.app.tree.bbox(first) if first else None
        return box[1] if box else 24

    def _drop(self, target, songs):
        kind, name = target[0], target[1]
        if kind == "reorder":
            self.app.move_songs(songs, name)
        elif kind == "playlist":
            if name != self.app.view:
                self.app.add_to_playlist(name, songs)
        elif kind == "queue":
            self.app.add_to_queue(songs)
        elif kind == "favourite":
            self.app.add_favourites(songs)
        elif kind == "new":
            self.app.new_playlist(songs)

    # ------------------------------------------------------------ files from outside the player
    def files_over(self, what, x_root, y_root, tool=None):
        """Files are dragged over the window: show where they'd go. `what` describes them. tool: the host of the
        tool they're over, if that takes files."""
        if self._ghost is None:
            self._make_ghost(what)
        self._pointer = (x_root, y_root)
        if tool is not None:
            self.app.drop_sign.hide()
            self._set_target(None)
            self._action.configure(fg=self.accent, text=f"Add to {tool.name}")
            self._ghost.geometry(f"+{x_root + 16}+{y_root + 14}")
            self._ghost.lift()
            return
        self._scroll_side()
        target = self._target_at(x_root, y_root)
        if self.lists:
            # Playlist files: on a playlist in the sidebar, their songs go there; elsewhere they're imported.
            if target is not None and target[0] == "playlist":
                self.app.drop_sign.hide()
                action = f"Add its songs to “{target[1]}”" if self.lists[1] == 1 else \
                    f"Add their songs to “{target[1]}”"
            else:
                target = ("import", None, None, None)
                self.app.drop_sign.show(self.lists[0])
                action = "Import as a playlist" if self.lists[1] == 1 else "Import each as a playlist"
            self._set_target(target)
            self._action.configure(fg=self.accent, text=action)
            self._ghost.geometry(f"+{x_root + 16}+{y_root + 14}")
            self._ghost.lift()
            return
        if target is None or target[0] == "reorder":
            view = self.app.view
            kind = {("queue",): "queue", ("favourites",): "favourite"}.get(view) if isinstance(view, tuple) else \
                "playlist" if view in self.app.playlists else None
            target = (kind or "library", view if kind == "playlist" else None, None, None)
        self._set_target(target)
        self._action.configure(fg=self.accent, text={
            "playlist": f"Add to “{target[1]}”", "queue": "Add to Up next", "favourite": "Add to Favourites",
            "new": "New playlist", "library": "Add to All music"}[target[0]])
        self._ghost.geometry(f"+{x_root + 16}+{y_root + 14}")

    def files_gone(self):
        """They left the window, or were dropped. Returns the place they were over: (kind, playlist)."""
        target = self._target
        self.cancel()
        return target and target[:2]

    # ------------------------------------------------------------ the label
    def _make_ghost(self, what=None):
        app = self.app
        ghost = self._ghost = tk.Toplevel(app.root, bg=self.hover)
        ghost.overrideredirect(True)
        ghost.attributes("-topmost", True)
        try:
            ghost.attributes("-alpha", 0.94)
        except tk.TclError:
            pass
        box = tk.Frame(ghost, bg=self.panel)
        box.pack(padx=1, pady=1)
        if what is None:
            n = len(self._songs)
            what = app.meta[self._songs[0]]["title"] if n == 1 else f"{n} songs"
        if len(what) > 40:
            what = what[:39] + "…"
        tk.Label(box, text=f"♪  {what}", bg=self.panel, fg=self.fg,
                 font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=10, pady=(6, 0))
        self._action = tk.Label(box, text="", bg=self.panel, fg=self.muted, font=("Segoe UI", 9))
        self._action.pack(anchor="w", padx=10, pady=(0, 6))


class FilesFromOutside:
    """Looks at what Windows tells about files dragged onto the window (see control/filedrop.py)."""

    def __init__(self, app, drop):
        self.app = app
        self.drop = drop
        self._what = None              # what's dragged over the window now
        self._found = queue.Queue()    # (kind, playlist, songs): folders that were looked through
        self._look()

    def _look(self):
        try:
            self._handle_events()
        finally:
            if not self.app._closed:
                self.app.root.after(30 if self._what else 100, self._look)

    def _handle_events(self):
        app, over = self.app, None
        while not self.drop.events.empty():
            event = self.drop.events.get()
            if event[0] == "enter":
                self._what = self._describe(event[1])
                lists = [p for p in event[1] if os.path.splitext(p)[1].lower() in LIST_EXTENSIONS]
                if app.drag.active and not app.drag.dragging:
                    app.drag.files_gone()
                # (only when all of them are playlist files: dropped among music, they're imported as well)
                app.drag.lists = (os.path.basename(lists[0]), len(lists)) if len(lists) == len(event[1]) else None
            elif event[0] == "over":
                over = event[1:]       # (only the last one matters)
            else:
                tool = app.tools.takes_files(*event[2:]) if event[0] == "drop" else None
                if tool is not None and self._what and not asking(app.root):
                    app.drag.files_gone()
                    tool.call("drop_files", event[1])
                elif event[0] == "drop" and self._what and not asking(app.root):
                    app.drag.files_over(self._what, *event[2:])
                    target = app.drag._target
                    on_side = bool(target and target[2] is app.nav_pl)     # on a playlist in the sidebar
                    self._dropped(event[1], *app.drag.files_gone(), on_side=on_side)
                elif app.drag.active and not app.drag.dragging:
                    app.drag.files_gone()
                self._what = over = None
        if over and self._what and not asking(app.root):    # (not while a dialog is open)
            app.drag.files_over(self._what, *over, app.tools.takes_files(*over))
        while not self._found.empty():
            app.take_files(*self._found.get())

    @staticmethod
    def _describe(paths):
        return os.path.basename(paths[0]) or paths[0] if len(paths) == 1 else f"{len(paths):,} items"

    def _dropped(self, paths, kind, name, on_side=False):
        app = self.app
        lists = [p for p in paths if os.path.splitext(p)[1].lower() in LIST_EXTENSIONS and os.path.isfile(p)]
        if lists:
            paths = [p for p in paths if p not in lists]
            into = name if kind == "playlist" and on_side else None
            # After this drop is done with (the check waits for an answer).
            app.root.after(10, lambda: app.import_playlist_files(lists, into))
            if not paths or kind == "import":
                return
        folders = [p for p in paths if os.path.isdir(p)]
        if kind == "library":
            app.add_dropped(folders, [p for p in paths if p not in folders])
            return
        if kind == "new":
            # Asked for first, so the name doesn't have to wait for a large folder.
            kind, name = "playlist", app.new_playlist(
                suggested=os.path.basename(folders[0]) if len(paths) == len(folders) == 1 else None)
            if name is None:
                return

        def look_through():
            self._found.put((kind, name, app.songs_in(paths)))
        threading.Thread(target=look_through, daemon=True, name="dropped-files").start()
