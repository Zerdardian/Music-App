"""The part of the sidebar with the lists. It scrolls as a whole (with the mouse wheel, a touchpad or
a slim bar that's only there when needed), so the lists in it are always shown completely."""

import tkinter as tk
from tkinter import ttk

ROW = 24            # pixels, about one line; one notch of the mouse wheel is three
EDGE = 36           # pixels from the top or bottom where dragged songs scroll it
BAR = "Side.Vertical.TScrollbar"


class ScrollingSide(ttk.Frame):
    """Put the contents in .page. (Settings uses it too, for the plugins.)"""

    def __init__(self, parent, background, style="Side.TFrame"):
        super().__init__(parent, style=style)
        self.canvas = tk.Canvas(self, bg=background, highlightthickness=0, borderwidth=0, width=10, height=10,
                                yscrollincrement=1)
        self.bar = ttk.Scrollbar(self, orient="vertical", style=BAR, command=self._bar_used)
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        # As high as its contents, but at least as high as what's visible: the (invisible) strip next
        # to the contents has that height.
        holder = ttk.Frame(self.canvas, style=style)
        holder.columnconfigure(0, weight=1)
        holder.rowconfigure(0, weight=1)
        self.page = ttk.Frame(holder, style=style)
        self.page.grid(row=0, column=0, sticky="nsew")
        self._strip = ttk.Frame(holder, style=style, width=1)
        self._strip.grid(row=0, column=1)
        self._item = self.canvas.create_window(0, 0, window=holder, anchor="nw")
        self._wanted = None             # (listbox, index) to bring into view
        self.canvas.bind("<Configure>", self._fit)
        holder.bind("<Configure>", self._fit)

    @property
    def scrolls(self):
        return self.page.winfo_reqheight() > self.canvas.winfo_height()

    def _fit(self, event=None):
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        if height <= 10:
            return                      # not on the screen yet
        self._strip.configure(height=height)
        self.canvas.itemconfigure(self._item, width=width)
        self.canvas.configure(scrollregion=(0, 0, width, max(self.page.winfo_reqheight(), height)))
        if self.scrolls != bool(self.bar.winfo_manager()):
            if self.scrolls:
                self.bar.pack(side="right", fill="y", before=self.canvas)
            else:
                self.bar.pack_forget()
        if self._wanted is not None:
            self.after_idle(self._show_wanted)

    # ------------------------------------------------------------ scrolling
    def scroll(self, pixels):
        """Returns True if it moved."""
        before = self.canvas.canvasy(0)
        if self.scrolls:
            self.canvas.yview_scroll(int(pixels), "units")
        return self.canvas.canvasy(0) != before

    def _bar_used(self, what, amount, unit=None):
        if what == "scroll" and unit == "units":
            self.scroll(int(amount) * ROW)
        else:
            self.canvas.yview(what, amount, *([unit] if unit else []))

    def bind_wheel(self):
        """Call this when everything is in the page."""
        def wheel(event):
            self.scroll(-event.delta / 120 * ROW * 3)
            return "break"              # (or the list under the mouse would also react)

        def touchpad(event):            # sideways in the upper 16 bits, up and down in the lower
            down = event.delta & 0xFFFF
            self.scroll(-(down if down < 0x8000 else down - 0x10000))
            return "break"

        widgets = [self.canvas, self.bar, self.page]
        for widget in widgets:
            widget.bind("<MouseWheel>", wheel)
            try:
                widget.bind("<TouchpadScroll>", touchpad)
            except tk.TclError:
                pass                    # Tk 8 doesn't have it
            if widget not in (self.canvas, self.bar):
                widgets.extend(widget.winfo_children())

    def see(self, box, index):
        """Scroll as little as needed to show this item of a list."""
        self._wanted = (box, index)
        self.after_idle(self._show_wanted)

    def _show_wanted(self):
        if self._wanted is None or self.canvas.winfo_height() <= 10:
            return                      # (tried again when it's on the screen)
        (box, index), self._wanted = self._wanted, None
        self.update_idletasks()         # the list may just have become longer
        place = box.bbox(index)
        if not place or not box.winfo_manager():
            return
        top = box.winfo_rooty() - self.page.winfo_rooty() + place[1] - 6
        bottom = top + place[3] + 12
        first = self.canvas.canvasy(0)
        if top < first:
            self.scroll(top - first)
        elif bottom > first + self.canvas.winfo_height():
            self.scroll(bottom - first - self.canvas.winfo_height())

    def edge(self, x_root, y_root):
        """Which way to scroll for something dragged to this place: -1, 1, or 0 for not."""
        x, y = x_root - self.winfo_rootx(), y_root - self.winfo_rooty()
        if not (self.scrolls and 0 <= x < self.winfo_width() and 0 <= y < self.winfo_height()):
            return 0
        return -1 if y < EDGE else 1 if y > self.winfo_height() - EDGE else 0
