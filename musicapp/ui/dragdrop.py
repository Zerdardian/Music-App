"""Drag songs from the song table:
- onto the sidebar: a playlist (add them), Up next (queue them) or "＋ New" / empty space
  (new playlist);
- up or down inside a playlist or Up next, to change the order (a line shows where they go)."""

import tkinter as tk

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
        self._pointer = (0, 0)    # last mouse position (screen coordinates)
        self._scroll_job = None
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
        self._set_target(None)
        self._line.place_forget()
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
            name = app._playlist_at(y)
            if name is None:
                return ("new", None, None, None)  # empty space under the playlists
            return ("playlist", name, widget, list(app.playlists).index(name))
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
        if widget in (app.new_pl_btn, app.nav_hint):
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

    # ------------------------------------------------------------ the label
    def _make_ghost(self):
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
        n = len(self._songs)
        what = app.meta[self._songs[0]]["title"] if n == 1 else f"{n} songs"
        if len(what) > 40:
            what = what[:39] + "…"
        tk.Label(box, text=f"♪  {what}", bg=self.panel, fg=self.fg,
                 font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=10, pady=(6, 0))
        self._action = tk.Label(box, text="", bg=self.panel, fg=self.muted, font=("Segoe UI", 9))
        self._action.pack(anchor="w", padx=10, pady=(0, 6))
