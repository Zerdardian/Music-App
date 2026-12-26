"""The equalizer (see core/equalizer.py): a small panel over the player, opened with the button with the sliders next
to the volume. A click outside it, Esc or the button closes it again."""

import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from ..core.equalizer import BANDS, FLAT, MOST, PRESETS
from . import fonts

STEP, EDGE, KNOB = 70, 34, 8        # pixels: between the sliders, from the edge to the first, radius of a knob
TOP, LINE = 40, 150                 # where the slider starts, and how long it is
WIDTH, HEIGHT = 2 * EDGE + STEP * (len(BANDS) - 1), TOP + LINE + 50
MARGIN = 10


class EqualizerPanel:
    def __init__(self, app):
        self.app = app
        self.frame = None
        self._dragging = None           # the slider that's held
        self._job = None
        self._bands = list(FLAT)
        app.root.bind("<Configure>", self._root_moved, add="+")
        app.root.bind_all("<ButtonPress-1>", self._click_anywhere, add="+")
        app.root.bind_all("<Escape>", self._escape, add="+")

    @property
    def is_open(self):
        return self.frame is not None

    def toggle(self):
        self.close() if self.is_open else self.show()

    # ------------------------------------------------------------ the panel
    def show(self):
        if self.is_open:
            return
        app = self.app
        c = self.colors = app._palette
        self._bands = list(app.player.equalizer.bands)
        self.frame = tk.Frame(app.root, bg=c["BG"], highlightthickness=1, highlightbackground=c["TRACK_BG"], takefocus=1)
        page = ttk.Frame(self.frame, padding=(18, 14, 18, 16))
        page.pack()
        head = ttk.Frame(page)
        head.pack(fill="x")
        ttk.Label(head, text="Equalizer", font=("Segoe UI Semibold", 13)).pack(side="left")
        self.on_var = tk.BooleanVar(self.frame, app.player.equalizer.on)
        ttk.Checkbutton(head, text="On", variable=self.on_var, command=lambda: self._use(self.on_var.get())).pack(side="right")

        row = ttk.Frame(page)
        row.pack(fill="x", pady=(12, 6))
        self.presets = {}
        for name, bands in PRESETS.items():
            self.presets[name] = ttk.Button(row, text=name, takefocus=0, command=lambda b=bands: self._choose(b))
        self.presets[None] = ttk.Button(row, text="My own", takefocus=0, command=self._own_menu)
        for button in self.presets.values():
            button.pack(side="left", padx=(0, 5))

        self.canvas = tk.Canvas(page, width=WIDTH, height=HEIGHT, bg=c["BG"], highlightthickness=0, cursor="hand2")
        self.canvas.pack()
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._move)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.canvas.bind("<Double-Button-1>", self._zero)
        self.canvas.bind("<MouseWheel>", self._wheel)

        row = ttk.Frame(page)
        row.pack(fill="x", pady=(10, 0))
        ttk.Button(row, text="Save as…", takefocus=0, command=self.save_as).pack(side="left")
        ttk.Button(row, text="Back to flat", takefocus=0, command=lambda: self._choose(FLAT, turn_on=False)).pack(side="right")
        self._draw()
        self._place()
        self.frame.focus_set()

    def _place(self):
        """Above its button; below it where the player is at the top; always inside the window."""
        root, button = self.app.root, self.app.anchor_button(self.app.eq_btn)
        root.update_idletasks()
        width, height = self.frame.winfo_reqwidth(), self.frame.winfo_reqheight()
        most_x, most_y = root.winfo_width() - width - MARGIN, root.winfo_height() - height - MARGIN
        if button.winfo_ismapped():
            x = button.winfo_rootx() - root.winfo_rootx() + button.winfo_width() // 2 - width // 2
            y = button.winfo_rooty() - root.winfo_rooty() - height - MARGIN
            if y < 0:
                y = button.winfo_rooty() - root.winfo_rooty() + button.winfo_height() + MARGIN
        else:
            x, y = most_x, most_y
        self.frame.place(x=max(0, min(x, most_x)), y=max(0, min(y, most_y)))
        self.frame.lift()

    def _draw(self):
        canvas, c = self.canvas, self.colors
        canvas.delete("all")
        on = self.on_var.get()
        for i, (band, value) in enumerate(zip(BANDS, self._bands)):
            x, y = EDGE + i * STEP, self._y(value)
            middle = self._y(0)
            canvas.create_text(x, 16, text=f"{value:+d}" if value else "0", fill=c["FG"] if value else c["MUTED"],
                               font=fonts.SMALL)
            canvas.create_line(x, TOP, x, TOP + LINE, fill=c["TRACK_BG"], width=4, capstyle="round")
            if value:
                canvas.create_line(x, middle, x, y, fill=c["ACCENT"] if on else c["MUTED"], width=4)
            canvas.create_oval(x - KNOB, y - KNOB, x + KNOB, y + KNOB, fill=c["FG"] if on else c["MUTED"], outline="")
            canvas.create_text(x, TOP + LINE + 18, fill=c["MUTED"], font=fonts.SMALL,
                               text=f"{band / 1000:g}k" if band >= 1000 else str(band))
            what = {0: "Bass", 3: "Voices", len(BANDS) - 1: "Treble"}.get(i)
            if what:
                canvas.create_text(x, TOP + LINE + 37, text=what, fill=c["MUTED"], font=fonts.SMALL)
        chosen = next((name for name, bands in PRESETS.items() if list(bands) == self._bands), None)
        for name, button in self.presets.items():
            button.configure(style="EqOn.TButton" if name == chosen else "Eq.TButton")
        own = next((name for name, bands in self.app.eq_own.items() if list(bands) == self._bands), None)
        text = "My own" if chosen is not None or own is None else own
        self.presets[None].configure(text=fonts.short(text, tkfont.nametofont(fonts.SMALL, self.frame), 90))

    @staticmethod
    def _y(value):
        return TOP + LINE // 2 - round(value * (LINE / 2) / MOST)

    # ------------------------------------------------------------ changing it
    def _use(self, on):
        self.app.set_equalizer(on, self._bands)
        self.on_var.set(self.app.player.equalizer.on)       # (it can't be turned on everywhere)
        self._draw()

    def _choose(self, bands, turn_on=True):
        self._bands = list(bands)
        self._use(turn_on or self.on_var.get())

    def _slide(self, i, value, now=False):
        """A slider goes there. The sound follows a moment later: not for every pixel of a drag."""
        value = max(-MOST, min(MOST, value))
        if value != self._bands[i]:
            self._bands[i] = value
            self._draw()
        if self._job is not None:
            self.app.root.after_cancel(self._job)
        self._job = self.app.root.after(1 if now else 30, self._heard)

    def _heard(self):
        self._job = None
        if self.is_open:
            self._use(True)

    def _at(self, event):
        i = round((event.x - EDGE) / STEP)
        return i if 0 <= i < len(BANDS) and TOP - 14 <= event.y <= TOP + LINE + 14 else None

    def _press(self, event):
        self._dragging = self._at(event)
        self._move(event)

    def _move(self, event):
        if self._dragging is not None:
            self._slide(self._dragging, round((TOP + LINE / 2 - event.y) * MOST / (LINE / 2)))

    def _release(self, event):
        self._dragging = None

    def _zero(self, event):
        i = self._at(event)
        self._dragging = None
        if i is not None:
            self._slide(i, 0, now=True)

    def _wheel(self, event):
        i = self._at(event)
        if i is not None:
            self._slide(i, self._bands[i] + (1 if event.delta > 0 else -1))

    # ------------------------------------------------------------ own ones
    def _own_menu(self):
        menu = tk.Menu(self.app.root, tearoff=False)
        own = self.app.eq_own
        for name, bands in own.items():
            menu.add_command(label=name, command=lambda b=bands: self._choose(b))
        if own:
            menu.add_separator()
            away = tk.Menu(menu, tearoff=False)
            for name in own:
                away.add_command(label=name, command=lambda n=name: self._forget(n))
            menu.add_cascade(label="Delete", menu=away)
        else:
            menu.add_command(label="Nothing saved yet: drag the sliders, then Save as…", state="disabled")
        button = self.presets[None]
        menu.tk_popup(button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())

    def save_as(self):
        own = self.app.eq_own
        now = next((name for name, bands in own.items() if list(bands) == self._bands), "")
        name = self.app.ask_equalizer_name(now)
        if not name or not self.is_open:
            return
        name = " ".join(name.split())[:40]
        same = next((n for n in own if n.casefold() == name.casefold()), None)      # the same name: replaced
        if same is not None:
            del own[same]
        own[name] = tuple(self._bands)
        self.app.show_equalizer()
        self.app._save_state()
        self._draw()

    def _forget(self, name):
        self.app.eq_own.pop(name, None)
        self.app.show_equalizer()
        self.app._save_state()
        if self.is_open:
            self._draw()

    # ------------------------------------------------------------ closing
    def close(self):
        if self.frame is not None:
            if self._job is not None:
                self.app.root.after_cancel(self._job)
                self._job = None
                self._use(True)
            self.frame.destroy()
            self.frame = None

    def _root_moved(self, event):
        if self.is_open and event.widget is self.app.root:
            self._place()

    def _in_window(self, event):
        if not self.is_open or not isinstance(event.widget, tk.Misc):
            return False
        try:
            return event.widget.winfo_toplevel() is self.app.root
        except (tk.TclError, KeyError):
            return False

    def _click_anywhere(self, event):
        if self._in_window(event) and not str(event.widget).startswith(str(self.frame)) \
                and event.widget is not self.app.eq_btn:
            self.close()

    def _escape(self, event):
        if self._in_window(event):
            self.close()
