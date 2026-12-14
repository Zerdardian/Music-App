"""Blocks in the main window: the player's own, and those from plugins (api.add_block). A layout says which
ones are shown, and where: below the playlists in the sidebar, below the list of songs, or next to it."""

import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from ..core.layouts import USUAL_SHARE, share_heights
from .fonts import LIST_BOLD, SIDE_HEAD, SMALL, short
from .nextblock import NextBlock
from .sidebar import BAR

EDGE = 16                       # pixels around the list of songs
GAP = 8                         # between blocks
OWN_WHEEL = ("Listbox", "Text", "Canvas", "Treeview", "TCombobox", "Spinbox", "TSpinbox", "TScrollbar")
BAR_ROOM = 14                   # pixels that the rows in a block give up for the bar
LEAST_BAR = 36                  # pixels: with a long list the bar would be too small to see


class BlockScroll:
    """For a block with a list that can be too long: a slim bar, and the mouse wheel anywhere on the block."""

    def __init__(self, block, changed):
        self.offset = 0             # how many pixels are above what's visible
        self._changed, self._most, self._page, self._step, self._last = changed, 0, 1, 1, None
        self._part = 1.0            # how long the bar is, compared to the height
        self._bar = ttk.Scrollbar(block.frame, orient="vertical", style=BAR, command=self._used)

    def fit(self, x, y, width, height, content, step):
        """Call this each time you draw: where the list is in block.frame, how high everything in it is together,
        and how high one row is. The bar is only there when needed. Returns the width that's left for the rows."""
        self._page, self._step, self._most = height, step, max(0, content - height)
        self.offset = max(0, min(self._most, self.offset))
        now = (x, y, width, height, content, self.offset)
        if now != self._last:
            self._last = now
            if self._most:
                self._part = min(0.8, max(height / content, LEAST_BAR / height))
                top = self.offset / self._most * (1 - self._part)
                self._bar.set(top, top + self._part)
                self._bar.place(x=x + width - 8, y=y, width=8, height=height)
            else:
                self._bar.place_forget()
        return width - BAR_ROOM if self._most else width

    def move(self, pixels):
        """Returns True if it moved."""
        before, self.offset = self.offset, max(0, min(self._most, self.offset + round(pixels)))
        if self.offset != before:
            self._changed()
        return self.offset != before

    def _used(self, what, amount, unit=None):
        if what == "moveto":
            self.move(float(amount) / (1 - self._part) * self._most - self.offset)
        else:
            self.move(float(amount) * (self._step if unit == "units" else self._page))

    def wheel(self, event):
        return self.move(-event.delta / 120 * self._step * (2 if self._page >= 4 * self._step else 1))

    def touchpad(self, event):          # (up and down is in the lower 16 bits)
        down = event.delta & 0xFFFF
        return self.move(-(down if down < 0x8000 else down - 0x10000))


class Block:
    """What a plugin gets to put its things in. When the block moves to another place, or is taken out of
    the window, this one is closed; in its new place build() is called again with another one."""

    def __init__(self, app, info, spec, place, parent):
        self._app, self._info, self._events = app, info, []
        self._scroll = None
        self.place = place          # "sidebar", "below" or "side"
        self.open = True            # False: it's gone, so don't touch the frame anymore
        colors = app._palette
        side = place == "sidebar"
        # (plain tk widgets get other colours by themselves when the theme changes)
        self._holder = tk.Frame(parent, bg=colors["PANEL"])
        self._holder.pack_propagate(False)
        head = tk.Frame(self._holder, bg=colors["PANEL"])
        head.pack(fill="x", padx=(16, 12) if side else 12, pady=(3, 4) if side else (8, 4))
        self._info_label = tk.Label(head, bg=colors["PANEL"], fg=colors["MUTED"], font=SMALL, bd=0, pady=0)
        self._info_label.pack(side="right")
        tk.Label(head, text=spec["title"].upper() if side else spec["title"], bg=colors["PANEL"], bd=0, pady=0,
                 fg=colors["MUTED" if side else "FG"], font=SIDE_HEAD if side else LIST_BOLD,
                 anchor="w").pack(side="left", fill="x", expand=True)
        box = tk.Frame(self._holder, bg=colors["BG" if side else "PANEL"])
        box.pack(fill="both", expand=True, padx=8 if side else 0)
        self.frame = tk.Frame(box, bg=self.bg)      # yours
        self.frame.pack(fill="both", expand=True, padx=10 if side else 12, pady=8 if side else (2, 10))

    @property
    def bg(self):
        """The colour behind the block, with the theme that's on now."""
        return self._app._palette["BG" if self.place == "sidebar" else "PANEL"]

    def info(self, text):
        """A short text at the right of the title."""
        if self.open:
            self._info_label.configure(text=" ".join(str(text).split()))

    def short(self, text, font, width):
        """The text, ending with … if it's wider than this many pixels. font: one of api.fonts()."""
        return short(" ".join(str(text).split()), tkfont.nametofont(font, self._app.root), width)

    def scroll(self, changed):
        """For a list that can be longer than the block is high: see BlockScroll. changed(): draw it again."""
        self._scroll = BlockScroll(self, lambda: self.open and changed())
        return self._scroll

    def on(self, event, callback):
        """Like api.on, for as long as this block is there."""
        def call(*args):
            if self.open:
                callback(*args)
        self._info.api.on(event, call)
        self._events.append((self._info.api._events[event], call))

    def after(self, ms, callback):
        """Like api.after: not called anymore when this block is gone."""
        self._info.api.after(ms, lambda: self.open and callback())

    def _close(self):
        self.open = False
        for callbacks, call in self._events:
            if call in callbacks:
                callbacks.remove(call)
        self._holder.destroy()


class _Player:
    """In place of the plugin, for the player's own blocks."""

    def __init__(self, app):
        self.id, self.name, self.running = "player", "Music player", False
        self.api, self.after = self, app.root.after


class BlockHost:
    """Keeps the blocks in the window the same as those in the layout. (Those of a plugin that's off stay
    in the layout, so they're back when it's turned on again.)"""

    def __init__(self, app):
        self.app = app
        self.own = {"player/next": (_Player(app), {"title": "Up next", "build": lambda block: NextBlock(app, block),
                                                   "place": "side", "height": 182})}
        self.shown = {}             # "plugin/block" -> (Block, its spec)
        self.places = {}            # place -> the frame with its blocks
        self._column = []           # [("plugin/block", its share)] of those next to the songs
        self._busy = False

    def build(self, main, sidebar_page, scrolling):
        self.places = {"sidebar": ttk.Frame(sidebar_page, style="Side.TFrame"), "below": ttk.Frame(main),
                       "side": ttk.Frame(main)}
        self.places["side"].pack_propagate(False)
        self.places["side"].bind("<Configure>", lambda e: self._share_column())
        # The wheel is for the list in the block that the mouse is on, or else (or at the end of that list)
        # for the sidebar if the block is there. Not on what scrolls by itself.
        for name, how in (("<MouseWheel>", "wheel"), ("<TouchpadScroll>", "touchpad")):
            def on_root(event, how=how):
                on = str(event.widget) + "."
                if not any(on.startswith(str(place) + ".") for place in self.places.values()) \
                        or event.widget.winfo_class() in OWN_WHEEL:
                    return
                for block, _spec in self.shown.values():
                    if block._scroll is not None and on.startswith(str(block._holder) + ".") \
                            and getattr(block._scroll, how)(event):
                        return
                if on.startswith(str(self.places["sidebar"]) + "."):
                    getattr(scrolling, how)(event)
            try:
                self.app.root.bind(name, on_root, add="+")
            except tk.TclError:
                pass                # Tk 8 doesn't have the touchpad one

    def available(self):
        """{"plugin/block": (plugin info, spec)}: the player's own, and those of the running plugins."""
        return {**self.own, **self.app.plugins.blocks(), **self.own}

    def name(self, key):
        info, spec = self.available()[key]
        return spec["title"] if key in self.own else f"{info.name}: {spec['title']}"

    def widget(self, key):
        return self.shown[key][0]._holder

    def _wanted(self, layout):
        there = self.available()
        return [(block, *there[block["block"]]) for block in layout["blocks"] if block["block"] in there]

    def differs(self, layout):
        """Did a plugin start or stop, so there are other blocks to show?"""
        return not self._busy and {key: id(spec) for key, (_block, spec) in self.shown.items()} != \
            {block["block"]: id(spec) for block, _info, spec in self._wanted(layout)}

    def apply(self, layout, head):
        """Returns the room (width, height) it takes from the list of songs. head: what's above that list."""
        if self._busy or not self.places:
            return 0, 0
        self._busy = True           # (a plugin that fails while it makes its block is stopped, which comes here)
        try:
            while True:
                wanted = self._wanted(layout)
                places = {block["block"]: (block["place"], id(spec)) for block, _info, spec in wanted}
                for key, (block, spec) in list(self.shown.items()):
                    if places.get(key) != (block.place, id(spec)):
                        del self.shown[key]
                        block._close()
                new = next(((b, info, spec) for b, info, spec in wanted if b["block"] not in self.shown), None)
                if new is None:
                    break
                self._make(*new)
            return self._arrange(layout, wanted, head)
        finally:
            self._busy = False

    def _make(self, wanted, info, spec):
        block = Block(self.app, info, spec, wanted["place"], self.places[wanted["place"]])
        self.shown[wanted["block"]] = (block, spec)
        self.app.plugins.guard(info, spec["build"], block)
        if block.open:
            self.app._no_button_focus(block._holder)

    def _share_column(self):
        """Each block next to the songs gets its part of the height."""
        column = [(key, share) for key, share in self._column if key in self.shown]
        height = self.places["side"].winfo_height() - GAP * (len(column) - 1)
        if not column or height < len(column):      # (it isn't in the window yet)
            return
        y = 0
        for (key, _share), high in zip(column, share_heights(height, [share for _key, share in column])):
            self.widget(key).place(x=0, y=y, relwidth=1, height=high)
            y += high + GAP

    def _arrange(self, layout, wanted, head):
        used = {place: [b for b, _info, _spec in wanted if b["place"] == place] for place in self.places}
        for place, blocks in used.items():
            for block in blocks:
                holder = self.widget(block["block"])
                if place != "side":
                    holder.pack_forget()
                    holder.configure(height=block["size"])
                    holder.pack(fill="x", pady=(13, 0) if place == "sidebar" else (0, GAP))
        self._column = [(block["block"], block.get("share", USUAL_SHARE)) for block in used["side"]]
        self._share_column()
        for place in self.places.values():
            place.pack_forget()
        if used["sidebar"]:
            self.places["sidebar"].pack(side="top", fill="x", pady=(0, 12))
        # Before the list of songs, so that gets what's left.
        if used["below"]:
            self.places["below"].pack(side="bottom", fill="x", padx=EDGE, after=head)
        if used["side"]:
            left = layout["sidebar"] == "right"
            self.places["side"].configure(width=layout["side_width"])
            self.places["side"].pack(side="left" if left else "right", fill="y", pady=GAP,
                                     padx=(EDGE, 0) if left else (0, EDGE), after=head)
        # (the list can do with a bit less width than usual, so a window of the usual size can stay as it is)
        return (layout["side_width"] + EDGE - 60 if used["side"] else 0,
                sum(block["size"] + GAP for block in used["below"]))
