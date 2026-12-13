"""Puts the blocks of the main window in their places, as a layout says (see core/layouts.py)."""

import tkinter as tk
from tkinter import ttk

from ..core.layouts import STANDARD


class StatusLabel(ttk.Label):
    """The messages at the bottom of the sidebar. While that's hidden they're shown somewhere else."""
    copy = None

    def configure(self, cnf=None, **options):
        result = super().configure(cnf, **options)
        if "text" in options and self.copy is not None:
            self.copy.show(options["text"])
        return result


class StatusCopy(ttk.Label):
    """Under the list of songs; only there while there's something to tell."""

    def __init__(self, parent):
        super().__init__(parent, style="Muted.TLabel", padding=(18, 0, 16, 8))
        self.on, self._text = False, ""

    def show(self, text=None, on=None):
        self._text = self._text if text is None else text
        self.on = self.on if on is None else on
        ttk.Label.configure(self, text=" ".join(self._text.split()))
        if self.on and self._text.strip():
            if not self.winfo_manager():
                self.pack(side="bottom", fill="x", before=self.master.winfo_children()[0])
        else:
            self.pack_forget()


class Arranger:
    """app._build_ui() makes the blocks and puts them here by name in `parts`."""

    def __init__(self, app):
        self.app = app
        self.parts = {}
        self.layout = dict(STANDARD)
        self.peeking = set()        # hidden parts that are shown for now
        self._jobs = {}

    def hidden(self, part):
        return part in self.layout["hidden"] and part not in self.peeking

    def peek(self, part, ms=None):
        """Show a hidden part (for some time)."""
        if part not in self.layout["hidden"]:
            return
        if part in self._jobs:
            self.app.root.after_cancel(self._jobs.pop(part))
        if ms:
            self._jobs[part] = self.app.root.after(ms, self.unpeek, part)
        if part not in self.peeking:
            self.peeking.add(part)
            self.apply()

    def unpeek(self, part):
        job = self._jobs.pop(part, None)
        if job is not None:
            self.app.root.after_cancel(job)
        if part in self.peeking:
            self.peeking.discard(part)
            self.apply()

    def toggle_sidebar(self):
        """The ☰ button, which is there while the sidebar is hidden."""
        if "sidebar" in self.peeking:
            self.unpeek("sidebar")
        else:
            self.peek("sidebar")

    def use(self, layout):
        self.layout = dict(layout)
        self.peeking.clear()
        for job in self._jobs.values():
            self.app.root.after_cancel(job)
        self._jobs.clear()
        if self.hidden("search") and self.app.search_var.get():
            self.app.clear_search()
        self.apply()

    # ------------------------------------------------------------ placing
    def _row(self, *wanted):
        """Pack these again, in this order: (part or None, widget, options)."""
        for _part, widget, _options in wanted:
            widget.pack_forget()
        for part, widget, options in wanted:
            if part is None or not self.hidden(part):
                widget.pack(**options)

    def apply(self):
        layout, p, root = self.layout, self.parts, self.app.root
        # The player first, so it keeps its height when the window is small. Then the rest.
        self._row((None, p["player"], {"side": layout["player"], "fill": "x"}),
                  (None, p["body"], {"side": "top", "fill": "both", "expand": True}))
        side = layout["sidebar"]
        width = layout["sidebar_width"]
        p["sidebar"].configure(width=width)
        self.app.status_label.configure(wraplength=width - 30)
        self._row(("sidebar", p["sidebar"], {"side": side, "fill": "y"}),
                  (None, p["main"], {"side": "left", "fill": "both", "expand": True}))
        self.app.status_copy.show(self.app.status_label.cget("text"), on=self.hidden("sidebar"))
        if self.hidden("smart"):
            p["smart_head"].pack_forget()
            p["smart"].pack_forget()
        elif not p["smart"].winfo_manager():
            p["smart_head"].pack(anchor="w", before=p["playlists_head"])
            p["smart"].pack(fill="x", padx=8, before=p["playlists_head"])

        # The top: from the right, then from the left. (What's packed last gives way first.)
        back = self.app.back_btn
        back_shown = bool(back.winfo_manager())
        back.pack_forget()
        p["menu"].pack_forget()
        self._row(("settings", p["settings"], {"side": "right", "padx": (6, 0)}),
                  ("mini", p["mini"], {"side": "right", "padx": (6, 0)}),
                  (None, self.app.view_label, {"side": "left"}),
                  (None, self.app.view_count, {"side": "left", "padx": 10, "pady": (8, 0)}),
                  ("random", p["random"], {"side": "right", "pady": (4, 0)}),
                  ("search", p["search"], {"side": "right", "padx": (0, 10), "pady": (4, 0)}))
        if back_shown:
            back.pack(side="left", padx=(0, 14), pady=(4, 0), before=self.app.view_label)
        if "sidebar" in layout["hidden"]:
            p["menu"].pack(side="left", padx=(0, 8), before=back if back_shown else self.app.view_label)

        # The player
        cover, right = layout["cover"], layout["cover"] == "right"
        self._row(("cover", p["cover"], {"side": cover, "padx": (14, 0) if right else (0, 14)}),
                  (None, p["text"], {"side": "left", "fill": "x", "expand": True}))
        self.app.set_cover_size(layout["cover_size"])
        p["controls"].pack(anchor={"left": "w", "center": "center", "right": "e"}[layout["controls"]])
        button = {"side": "left", "padx": 4}
        self._row(("skip", p["previous"], button), (None, p["play"], button), ("skip", p["next"], button),
                  ("stop", p["stop"], button))
        self._row(("shuffle", p["shuffle"], {"side": "left", "padx": (0, 10)}),
                  ("repeat", p["repeat"], {"side": "left", "padx": (0, 10)}),
                  ("sleep", p["sleep"], {"side": "left"}),
                  ("volume", p["volume"], {"side": "right"}))
        p["options"].pack_forget()
        if not all(self.hidden(part) for part in ("shuffle", "repeat", "sleep", "volume")):
            p["options"].pack(fill="x", pady=(10, 0))

        wide = 0 if self.hidden("sidebar") else width
        high = 0 if self.hidden("cover") else max(0, layout["cover_size"] - STANDARD["cover_size"])
        root.minsize(max(700, 610 + wide), 560 + high)
