"""The row under the play buttons: ⋯ with the buttons that aren't in the row, and Which buttons show…
(see Arranger.place_options in layout.py, which puts them in the row)."""

import tkinter as tk
from tkinter import ttk

from . import fonts
from .layout import OPTIONS, REPEAT_ONE

ICON_FONT = ("Segoe MDL2 Assets", 13)
MOST_TEXT = {"forever": "forever", "2": "2 times", "10m": "10 minutes"}


class MoreMenu:
    """What ⋯ opens: each button that isn't in the row, with its state. A click does what its button does;
    ▸ opens that button's own menu."""

    def __init__(self, app):
        self.app = app
        c = self.colors = app._palette
        root = app.root
        win = self.win = tk.Toplevel(root, bg=c["TRACK_BG"])
        win.withdraw()
        win.overrideredirect(True)
        box = self.box = tk.Frame(win, bg=c["PANEL"], padx=0, pady=4)
        box.pack(padx=1, pady=1)
        self.rows = {}
        for part in app.arranger.in_more:
            self._row(part)
        if app.arranger.in_more:
            tk.Frame(box, bg=c["TRACK_BG"], height=1).pack(fill="x", pady=4)
        self._row("choose")
        win.bind("<Escape>", lambda e: self.close())
        win.bind("<ButtonPress>", self._click, add="+")
        win.update_idletasks()
        more = app.more_btn
        x = more.winfo_rootx()
        y = more.winfo_rooty() - win.winfo_reqheight() - 4
        if y < root.winfo_rooty():
            y = more.winfo_rooty() + more.winfo_height() + 4
        x = max(root.winfo_rootx(), min(x, root.winfo_rootx() + root.winfo_width() - win.winfo_reqwidth() - 4))
        win.geometry(f"+{x}+{y}")
        win.deiconify()
        win.lift()
        try:
            win.grab_set()
            win.focus_set()
        except tk.TclError:
            pass

    # ------------------------------------------------------------ the rows
    def state(self, part):
        """(text, on, has its own menu) of a button."""
        app = self.app
        if part == "shuffle":
            on = app.shuffle.get()
            return ("on" if on else "off"), on, True
        if part == "repeat":
            mode = app.repeat.get()
            return mode, mode != "off", False
        if part == "loop":
            info = app.loop_info()
            return (f"on · {MOST_TEXT.get(info['most'], info['most'])}" if info["wanted"] else "off"), info["wanted"], True
        if part == "sleep":
            text = app.sleep_btn.text
            return (text[len("Sleep: "):] if text.startswith("Sleep: ") else text), app.sleep_btn.lit, True
        if part == "eq":
            text = app.eq_btn.text
            return (text[len("Equalizer: "):] if text.startswith("Equalizer: ") else text), app.eq_btn.lit, True
        if part == "volume":
            return f"{round(app.volume_var.get())}%", False, False
        return "", app.option_lit(part), False

    def _row(self, part):
        app, c = self.app, self.colors
        row = tk.Frame(self.box, bg=c["PANEL"], cursor="hand2")
        row.pack(fill="x")
        names = {p: (name, icon) for p, name, icon in OPTIONS}
        if part == "choose":
            name, icon, text, on, own = "Which buttons show…", "\ue713", "", False, False
        else:
            name, icon = names[part]
            text, on, own = self.state(part)
            if part == "repeat" and app.repeat.get() == "one":
                icon = REPEAT_ONE
        color = c["ACCENT"] if on else c["MUTED"]
        widgets = [row]
        spot = tk.Frame(row, bg=c["PANEL"], width=26, height=26)      # (the same width for every picture)
        spot.pack_propagate(False)
        spot.pack(side="left", padx=(8, 6), pady=2)
        mark = tk.Label(spot, text=icon, bg=c["PANEL"], fg=color,
                        font=("Segoe UI Symbol", 13) if icon == "∞" else ICON_FONT)
        mark.pack(expand=True)
        widgets.append(spot)
        label = tk.Label(row, text=name, bg=c["PANEL"], fg=c["FG"], font=("Segoe UI", 10), anchor="w")
        label.pack(side="left", fill="x", expand=True, padx=(0, 14))
        widgets += [mark, label]
        arrow = None
        if own:
            arrow = tk.Label(row, text="▸", bg=c["PANEL"], fg=color, font=("Segoe UI", 10), padx=8)
            arrow.pack(side="right", padx=(0, 4))
        if part == "volume":            # the volume itself, to drag here
            bar = type(app.volume_bar)(row, app.volume_var, lambda f: self._volume(f), width=110)
            bar.configure(bg=c["PANEL"])
            bar.pack(side="right", padx=(0, 12))
            state = self.volume_text = tk.Label(row, text=text, bg=c["PANEL"], fg=c["MUTED"], font=("Segoe UI", 9), width=5)
            state.pack(side="right")
            widgets += [state]
        elif text:
            state = tk.Label(row, text=text, bg=c["PANEL"], fg=color, font=("Segoe UI", 9))
            state.pack(side="right", padx=(0, 0 if own else 12))
            widgets.append(state)
        for widget in widgets:
            widget.bind("<Enter>", lambda e, r=row: self._hover(r, True))
            widget.bind("<Leave>", lambda e, r=row: self._hover(r, False))
            widget.bind("<ButtonRelease-1>", lambda e, p=part: self.press(p))
        if arrow is not None:
            arrow.bind("<Enter>", lambda e, r=row: self._hover(r, True))
            arrow.bind("<ButtonRelease-1>", lambda e, p=part, a=arrow: self.own_menu(p, a))
        self.rows[part] = row

    def _hover(self, row, on):
        if not row.winfo_exists():
            return
        bg = self.colors["TRACK_BG"] if on else self.colors["PANEL"]
        for widget in (row, *row.winfo_children(), *(k for w in row.winfo_children() for k in w.winfo_children())):
            try:
                widget.configure(bg=bg)
            except tk.TclError:
                pass

    def _volume(self, fraction):
        app = self.app
        app.change_volume(fraction * 100 - app.volume_var.get())
        self.volume_text.configure(text=f"{round(app.volume_var.get())}%")

    # ------------------------------------------------------------ what a row does
    def press(self, part):
        """A click: what its button does."""
        app = self.app
        if part == "volume":
            return
        where = self._where(part)
        self.close()
        if part == "choose":
            app.open_row_buttons()
        elif part == "shuffle":
            app.shuffle.set(not app.shuffle.get())
        elif part == "repeat":
            app.cycle_repeat()
        elif part == "loop":
            app.set_loop(not app.loop_on)
        elif part == "sleep":
            app.root.after(1, lambda: app._sleep_menu(*where))
        elif part == "eq":
            eq = app.player.equalizer
            app.set_equalizer(not eq.on, eq.bands)

    def own_menu(self, part, arrow):
        """▸: that button's own menu."""
        app = self.app
        x, y = arrow.winfo_rootx() + arrow.winfo_width(), arrow.winfo_rooty()
        self.close()
        if part == "shuffle":
            app.root.after(1, lambda: app.shuffle_menu(x, y))
        elif part == "loop":
            app.root.after(1, lambda: app.loop_menu(x, y))
        elif part == "sleep":
            app.root.after(1, lambda: app._sleep_menu(x, y))
        elif part == "eq":
            app.root.after(1, app.eq_panel.show)

    def _where(self, part):
        row = self.rows.get(part)
        if row is None or not row.winfo_exists():
            return None, None
        return row.winfo_rootx() + row.winfo_width(), row.winfo_rooty()

    def _click(self, event):
        """(With the grab, a click anywhere comes here: outside it, it closes.)"""
        x, y = event.x_root, event.y_root
        win = self.win
        if not (win.winfo_rootx() <= x < win.winfo_rootx() + win.winfo_width()
                and win.winfo_rooty() <= y < win.winfo_rooty() + win.winfo_height()):
            self.close()

    def close(self):
        if self.app.more_menu is self:
            self.app.more_menu = None
        try:
            self.win.grab_release()
        except tk.TclError:
            pass
        self.win.destroy()


class RowButtons:
    """Which buttons show in the row under the play buttons, and in what order (drag ⋮⋮). The same in every layout."""

    def __init__(self, app):
        self.app = app
        c = self.colors = app._palette
        self.order = app.row_order()
        self.vars = {part: tk.BooleanVar(value=part in app.row_buttons["shown"]) for part in self.order}
        self._dragging = None
        root = app.root
        win = self.win = tk.Toplevel(root, bg=c["BG"])
        win.withdraw()
        win.title("Which buttons show")
        win.resizable(False, False)
        win.transient(root)
        win.bind("<Escape>", lambda e: self.close())
        win.protocol("WM_DELETE_WINDOW", self.close)
        page = ttk.Frame(win, padding=(20, 14, 20, 14))
        page.pack(fill="both", expand=True)
        ttk.Label(page, text="Which buttons show", font=("Segoe UI Semibold", 13)).pack(anchor="w")
        ttk.Label(page, text="In the row under the play buttons. The others are in ⋯. Drag ⋮⋮ to change the order.",
                  style="Muted.TLabel", font=fonts.SMALL, wraplength=300, justify="left").pack(anchor="w", pady=(2, 8))
        self.list = ttk.Frame(page)
        self.list.pack(fill="x")
        self._fill()
        ttk.Label(page, text="The same in every layout. A button that is on also shows in the row while it's on. "
                             "Where a layout has too little room, the last ones go in ⋯ (never the volume).",
                  style="Muted.TLabel", font=fonts.SMALL, wraplength=300, justify="left").pack(anchor="w", pady=(10, 0))
        ttk.Button(page, text="Close", command=self.close).pack(anchor="e", pady=(12, 0))
        win.update_idletasks()
        win.geometry(f"+{max(0, root.winfo_rootx() + (root.winfo_width() - win.winfo_reqwidth()) // 2)}"
                     f"+{max(0, root.winfo_rooty() + (root.winfo_height() - win.winfo_reqheight()) // 2)}")
        win.deiconify()

    def _fill(self):
        names = {part: (name, icon) for part, name, icon in OPTIONS}
        self.rows = {}
        for part in self.order:
            name, icon = names[part]
            row = ttk.Frame(self.list, padding=(0, 3))
            grip = ttk.Label(row, text="⋮⋮", style="Muted.TLabel", cursor="fleur")
            grip.pack(side="left", padx=(0, 8))
            grip.bind("<ButtonPress-1>", lambda e, p=part: setattr(self, "_dragging", p))
            grip.bind("<B1-Motion>", self._drag)
            grip.bind("<ButtonRelease-1>", lambda e: setattr(self, "_dragging", None))
            ttk.Checkbutton(row, variable=self.vars[part], command=self._changed).pack(side="left")
            ttk.Label(row, text=icon, width=2, font=("Segoe UI Symbol", 12) if icon == "∞" else ICON_FONT).pack(side="left")
            label = ttk.Label(row, text=name, cursor="hand2")
            label.pack(side="left", padx=(4, 0))
            label.bind("<Button-1>", lambda e, p=part: (self.vars[p].set(not self.vars[p].get()), self._changed()))
            self.rows[part] = (row, tk.Frame(self.list, height=1, bg=self.colors["TRACK_BG"]))
        self._pack()

    def _pack(self):
        for row, line in self.rows.values():
            row.pack_forget()
            line.pack_forget()
        for part in self.order:
            row, line = self.rows[part]
            row.pack(fill="x")
            line.pack(fill="x")

    def _drag(self, event):
        part = self._dragging
        if part is None:
            return
        index = len(self.order) - 1
        for i, other in enumerate(self.order):
            row = self.rows[other][0]
            if event.y_root < row.winfo_rooty() + row.winfo_height():
                index = i
                break
        self.move(part, index)

    def move(self, part, index):
        """Put this button at this place in the order."""
        if self.order.index(part) == index:
            return
        self.order.remove(part)
        self.order.insert(index, part)
        self._pack()
        self._changed()

    def _changed(self):
        self.app.set_row_buttons(self.order, [part for part in self.order if self.vars[part].get()])

    def lift(self):
        self.win.deiconify()
        self.win.lift()

    def close(self):
        self.app.row_window = None
        self.win.destroy()
