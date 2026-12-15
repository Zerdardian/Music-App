"""Puts the blocks of the main window in their places, as a layout says (see core/layouts.py)."""

import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from ..core.layouts import STANDARD, cover_size, large_cover
from .blocks import BlockHost
from .fonts import SMALL, SMALL_TITLE, short

# Pictures from Windows' own icon font, "Segoe MDL2 Assets"
SHUFFLE, REPEAT, REPEAT_ONE, SLEEP = "\ue8b1", "\ue8ee", "\ue8ed", "\ue708"
PREVIOUS, PLAY, PAUSE, NEXT, STOP = "\ue892", "\ue768", "\ue769", "\ue893", "\ue71a"
SPEAKER = "\ue767"


class ShortLabel(ttk.Label):
    """A text that ends with … where there's little room (`room` pixels; None: there's enough)."""
    room = None
    whole = None

    def configure(self, cnf=None, **options):
        if "text" in options:
            self.whole = options["text"]
            options["text"] = self._fit(self.whole, options.get("font"))
        return super().configure(cnf, **options)

    def make_room(self, room, font=None):
        self.room = room
        self.configure(font=str(self.cget("font")) if font is None else font, text=self.cget("text") if self.whole is None else self.whole)

    def _fit(self, text, font=None):
        if self.room is None:
            return text
        font = tkfont.Font(font=font or str(self.cget("font")) or
                           ttk.Style().lookup(self.cget("style"), "font") or "TkDefaultFont")
        return short(text, font, self.room)


class IconButton(ttk.Button):
    """A button that's only a picture, with its text by the mouse. It's in the accent colour while it's on."""

    def __init__(self, parent, icon, command):
        super().__init__(parent, text=icon, style="Icon.TButton", cursor="hand2", width=0, command=command)
        self.text, self._tip, self._job = "", None, None
        self.bind("<Enter>", lambda e: self._wait())
        for event in ("<Leave>", "<ButtonPress>", "<Unmap>", "<Destroy>"):
            self.bind(event, lambda e: self._hide(), add="+")

    def tell(self, text, on, icon=None):
        self.text = text
        self.configure(style="IconOn.TButton" if on else "Icon.TButton", **({"text": icon} if icon else {}))

    def _wait(self):
        self._hide()
        self._job = self.after(500, self._show)

    def _show(self):
        self._job = None
        if not self.winfo_viewable():
            return
        style = ttk.Style()
        tip = self._tip = tk.Toplevel(self, bg=style.lookup("TCombobox", "background"))
        tip.withdraw()
        tip.overrideredirect(True)
        tip.attributes("-topmost", True)
        tk.Label(tip, text=self.text, bg=style.lookup("TButton", "background"), fg=style.lookup("TButton", "foreground"),
                 font=("Segoe UI", 9), padx=8, pady=3).pack(padx=1, pady=1)
        tip.update_idletasks()
        tip.geometry(f"+{self.winfo_rootx()}+{self.winfo_rooty() - tip.winfo_reqheight() - 4}")
        tip.deiconify()

    def _hide(self):
        if self._job is not None:
            self.after_cancel(self._job)
            self._job = None
        if self._tip is not None:
            self._tip.destroy()
            self._tip = None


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
        super().__init__(parent, style="Muted.TLabel", font=SMALL, padding=(18, 0, 16, 8))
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
        self.blocks = BlockHost(app)        # from plugins
        self.peeking = set()        # hidden parts that are shown for now
        self._jobs = {}

    def hidden(self, part):
        if part == "tools" and not self.app.tools.hosts:         # (no plugin has a tool)
            return True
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
        under = layout["player"] == "side"          # the player under the sidebar, in one column with it
        side, width = layout["sidebar"], layout["sidebar_width"]
        p["sidebar"].configure(width=width)
        p["column"].configure(width=width)
        self.app.status_label.configure(wraplength=width - 30)
        for part in ("player", "body", "sidebar", "column", "main"):
            p[part].pack_forget()
        if not under:       # the player first, so it keeps its height when the window is small
            p["player"].pack(side=layout["player"], fill="x")
        p["body"].pack(side="top", fill="both", expand=True)
        if under:
            alone = self.hidden("sidebar")
            p["column"].pack(side=side, fill="y")
            p["column"].lower()
            p["player"].pack(in_=p["column"], side="top" if alone else "bottom", fill="x")
            p["player"].lift(p["body"])
            if not alone:
                p["sidebar"].pack(in_=p["column"], side="top", fill="both", expand=True)
        elif not self.hidden("sidebar"):
            p["sidebar"].pack(side=side, fill="y")
        p["main"].pack(side="left", fill="both", expand=True)
        self.app.status_copy.show(self.app.status_label.cget("text"), on=self.hidden("sidebar"))
        if self.hidden("smart"):
            p["smart_head"].pack_forget()
            p["smart"].pack_forget()
        elif not p["smart"].winfo_manager():
            p["smart_head"].pack(anchor="w", before=p["playlists_head"])
            p["smart"].pack(fill="x", padx=8, before=p["playlists_head"])
        self.place_top()
        self._place_player()
        more_wide, more_high = self.blocks.apply(layout, p["head"])

        size = 0 if self.hidden("cover") else cover_size(layout)
        if under:
            wide, high = 610 + width, 360 + (size if large_cover(layout) else 0)
        else:
            wide = 610 if self.hidden("sidebar") else 610 + width
            high = 560 + max(0, size - (150 if layout["beside"] else STANDARD["cover_size"]))
        larger = max(0, self.app.fonts.size - 10)       # (of the text: see Settings › Layout)
        wide, high = max(700, wide) + 25 * larger, max(560, high) + 8 * larger
        # (with many blocks: not larger than the screen)
        root.minsize(max(wide, min(wide + more_wide, root.winfo_screenwidth() - 40)),
                     max(high, min(high + more_high, root.winfo_screenheight() - 120)))

    def plugins_changed(self):
        if self.blocks.differs(self.layout):
            self.apply()

    def place_top(self):
        """The row above the songs: from the right, then from the left. (What's packed last gives way first.)"""
        p = self.parts
        back = self.app.back_btn
        back_shown = bool(back.winfo_manager())
        back.pack_forget()
        p["menu"].pack_forget()
        self._row(("settings", p["settings"], {"side": "right", "padx": (6, 0)}),
                  ("mini", p["mini"], {"side": "right", "padx": (6, 0)}),
                  ("tools", p["tools"], {"side": "right", "padx": (6, 0)}),
                  (None, self.app.view_label, {"side": "left"}),
                  (None, self.app.view_count, {"side": "left", "padx": 10, "pady": (8, 0)}),
                  ("random", p["random"], {"side": "right", "pady": (4, 0)}),
                  ("search", p["search"], {"side": "right", "padx": (0, 10), "pady": (4, 0)}))
        if back_shown:
            back.pack(side="left", padx=(0, 14), pady=(4, 0), before=self.app.view_label)
        if "sidebar" in self.layout["hidden"]:
            p["menu"].pack(side="left", padx=(0, 8), before=back if back_shown else self.app.view_label)

    def place_sleep_label(self):
        """What the sleep timer is at, next to the moon: while it's on, and where there's room for it."""
        label, moon = self.parts["sleep_label"], self.parts["sleep"]
        label.pack_forget()             # (the moon can have got another place in the row)
        if self.layout["player"] != "side" and moon.winfo_manager() and label.cget("text"):
            label.pack(side="left", padx=(0, 6), after=moon)

    def _place_player(self):
        layout, p, app = self.layout, self.parts, self.app
        under, above = layout["player"] == "side", large_cover(layout)
        beside = layout["beside"] and not under
        shown, right, size = not self.hidden("cover"), layout["cover"] == "right", cover_size(layout)
        app.set_cover_size(size)
        edge = 12 if under else 16
        box = p["player"]
        for part in ("cover", "text", "seek", "controls_row"):
            p[part].grid_forget()
        # Two columns: the cover and the rest. Three or four rows: the title, the time, the buttons.
        first, other = (1, 0) if right and not above else (0, 1)
        box.columnconfigure(first, weight=1 if above else 0)
        box.columnconfigure(other, weight=0 if above else 1)
        box.rowconfigure(1, weight=1 if beside else 0)
        gap = 10 if under else 20 if beside else 14
        if shown:
            around = (gap, edge) if right else (edge, gap)
            if above:
                p["cover"].grid(row=0, column=0, columnspan=2, padx=edge, pady=(12, 0))
            elif beside:
                p["cover"].grid(row=0, column=first, rowspan=3, padx=around, pady=(8, 12))
            else:
                p["cover"].grid(row=0, column=first, padx=around, pady=(12 if under else 6, 0))
        near = 0 if shown else edge         # next to the cover there's already some room
        sides = (edge, near) if right else (near, edge)
        row = 1 if above else 0
        if above:
            p["text"].grid(row=1, column=0, columnspan=2, sticky="ew", padx=edge, pady=(8, 0))
        else:
            p["text"].grid(row=0, column=other, sticky="ew", padx=sides, pady=(8 if beside else 12 if under else 6, 0))
        if beside:
            p["seek"].configure(padding=(sides[0], 2, sides[1], 0))
            p["controls_row"].configure(padding=(sides[0], 2, sides[1], 12))
            p["seek"].grid(row=1, column=other, sticky="ew")
            p["controls_row"].grid(row=2, column=other, sticky="ew")
        else:
            p["seek"].configure(padding=(edge, 8, edge, 0))
            p["controls_row"].configure(padding=(edge, 2, edge, 8) if under else (16, 6, 16, 16))
            p["seek"].grid(row=row + 1, column=0, columnspan=2, sticky="ew")
            p["controls_row"].grid(row=row + 2, column=0, columnspan=2, sticky="ew")

        # The texts
        room = None
        if under:
            room = layout["sidebar_width"] - 2 * edge - 6 - (size + gap if shown and not above else 0)
        app.title_label.make_room(room and room - 30, SMALL_TITLE if under else "")
        app.heart.configure(font=("Segoe UI Symbol", 12 if under else 16))
        app.sub_label.make_room(room)
        app.from_label.pack_forget()
        if not under:
            app.from_label.pack(anchor="w")

        # The buttons
        narrow = under and layout["sidebar_width"] < 210
        for part in ("previous", "play", "next", "stop"):
            style = "Play.TButton" if part == "play" else "Control.TButton"
            p[part].configure(style="Narrow." + style if narrow else style)
        button = {"side": "left", "padx": 4 if not under else 1 if narrow else 2}
        self._row(("skip", p["previous"], button), (None, p["play"], button), ("skip", p["next"], button),
                  ("stop", p["stop"], button))
        p["volume_bar"].configure(width=min(160, layout["sidebar_width"] - 135) if under else 140)
        space = {"side": "left", "padx": (0, 2)}
        self._row(("shuffle", p["shuffle"], space), ("repeat", p["repeat"], space), ("sleep", p["sleep"], space),
                  ("volume", p["volume"], {"side": "left", "padx": (12, 0)} if beside else {"side": "right"}))
        self.place_sleep_label()
        p["options"].pack_forget()
        p["controls"].pack_forget()
        place = layout["controls"]
        any_option = not all(self.hidden(part) for part in ("shuffle", "repeat", "sleep", "volume"))
        if beside:
            p["controls"].pack(side="right" if place == "right" else "left")
            if any_option:
                p["options"].pack(side="left" if place == "right" else "right")
        else:
            p["controls"].pack(anchor={"left": "w", "center": "center", "right": "e"}[place])
            if any_option:
                p["options"].pack(fill="x", pady=(6 if under else 10, 0))
