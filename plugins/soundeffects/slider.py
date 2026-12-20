"""A slider like the player's own volume bar."""

import tkinter as tk


class Slider(tk.Canvas):
    def __init__(self, parent, api, most, value, changed, done, width=130):
        """Goes from 0 to `most`. changed(value) while it's dragged, done() when it's let go."""
        super().__init__(parent, width=width, height=20, highlightthickness=0, borderwidth=0, cursor="hand2")
        self._api, self._most, self._changed, self._done = api, most, changed, done
        self.value = value
        self.bind("<Configure>", lambda e: self.redraw())
        self.bind("<ButtonPress-1>", self._drag)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<ButtonRelease-1>", lambda e: self._done())
        self.bind("<MouseWheel>", self._wheel)

    def set(self, value):
        self.value = max(0.0, min(self._most, value))
        self.redraw()

    def get(self):
        return self.value

    def redraw(self):
        colors, width, y = self._api.colors(), self.winfo_width(), 10
        self.configure(bg=colors["BG"])
        self.delete("all")
        x = 7 + (width - 14) * self.value / self._most
        self.create_rectangle(7, y - 2, width - 7, y + 2, fill=colors["TRACK_BG"], outline="")
        self.create_rectangle(7, y - 2, x, y + 2, fill=colors["ACCENT"], outline="")
        if self._most > 1:                  # where it's as loud as the file
            middle = 7 + (width - 14) / self._most
            self.create_line(middle, y - 6, middle, y + 6, fill=colors["MUTED"])
        self.create_oval(x - 6, y - 6, x + 6, y + 6, fill=colors["FG"], outline="")

    def _use(self, value):
        self.set(value)
        self._changed(self.value)

    def _drag(self, event):
        value = (event.x - 7) / max(1, self.winfo_width() - 14) * self._most
        self._use(1.0 if self._most > 1 and abs(value - 1) < 0.04 else value)

    def _wheel(self, event):
        self._use(self.value + (0.05 if event.delta > 0 else -0.05))
        self._done()
        return "break"
