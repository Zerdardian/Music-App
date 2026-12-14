"""Scrolling in a block: a slim bar that's only there when needed."""

from tkinter import ttk

ROOM = 14                   # pixels that the contents give up for the bar
WIDE = 8                    # of the bar itself
LEAST = 36                  # pixels: with a long list the bar would be too small to see


class BlockScroll:
    """For a list that can be too long. The block draws it itself, `offset` pixels further up (or to the left)."""

    def __init__(self, frame, changed):
        self.offset = 0             # how many pixels are above what's visible
        self.most = 0               # and how many that can be
        self._changed, self._page, self._step, self._last = changed, 1, 1, None
        self._part = 1.0            # how long the bar is, compared to the room it has
        self._bar = ttk.Scrollbar(frame, orient="vertical", style="Side.Vertical.TScrollbar", command=self._used)
        self._flat = ttk.Scrollbar(frame, orient="horizontal", style="Side.Horizontal.TScrollbar", command=self._used)

    def fit(self, x, y, width, height, content, step, sideways=False):
        """Call this each time you draw: where the list is in block.frame, how high everything in it is together,
        and how high one row is. Returns the width that's left for the rows. (sideways: the same for a row that's
        too wide; returns the height that's left.)"""
        page, across = (width, height) if sideways else (height, width)
        self._page, self._step, self.most = page, step, max(0, content - page)
        self.offset = max(0, min(self.most, self.offset))
        now = (x, y, width, height, content, self.offset, sideways)
        if now != self._last:
            self._last = now
            bar, other = (self._flat, self._bar) if sideways else (self._bar, self._flat)
            other.place_forget()
            if self.most:
                self._part = min(0.8, max(page / content, LEAST / page))
                top = self.offset / self.most * (1 - self._part)
                bar.set(top, top + self._part)
                if sideways:
                    bar.place(x=x, y=y + height - WIDE, width=width, height=WIDE)
                else:
                    bar.place(x=x + width - WIDE, y=y, width=WIDE, height=height)
                bar.lift()
            else:
                bar.place_forget()
        return across - ROOM if self.most else across

    def move(self, pixels):
        """Returns True if it moved."""
        before, self.offset = self.offset, max(0, min(self.most, self.offset + round(pixels)))
        if self.offset != before:
            self._changed()
        return self.offset != before

    def _used(self, what, amount, unit=None):
        if what == "moveto":
            self.move(float(amount) / (1 - self._part) * self.most - self.offset)
        else:
            self.move(float(amount) * (self._step if unit == "units" else self._page))

    def wheel(self, event):
        return self.move(-event.delta / 120 * self._step * (2 if self._page >= 4 * self._step else 1))

    def touchpad(self, event):          # (up and down is in the lower 16 bits)
        down = event.delta & 0xFFFF
        return self.move(-(down if down < 0x8000 else down - 0x10000))
