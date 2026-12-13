"""Edit mode: change the layout in the main window itself. Blocks can be dragged to another place, made
larger or smaller, and hidden with their ✕. The window doesn't do anything else meanwhile."""

import tkinter as tk
from tkinter import messagebox, ttk

from ..core import layouts
from ..core.mythemes import new_file
from .layout import IconButton

TAG = "EditLayout"              # goes before every widget's own events, and stops those
NAMES = {"sidebar": "Sidebar", "player": "Player", "cover": "Cover", "controls": "Play buttons"}
LINE = 2                        # pixels around a block
# (the same parts as in layouts.HIDEABLE -> the widget to put the ✕ on)
CROSS = {"skip": "previous"}


class LayoutEditor:
    def __init__(self, app, layout_id):
        self.app, self.id = app, layout_id
        self.arranger = app.arranger
        self.before = dict(layouts.LAYOUTS[layout_id])
        self.layout = {**self.before, "hidden": list(self.before["hidden"])}
        self._pressed = None        # (block, x, y) or (grip, start value, x, y)
        self._zone = None           # where a dragged block would go
        self._drawn = None
        root, pal = app.root, app._palette

        bar = self.bar = ttk.Frame(root, style="Side.TFrame", padding=(16, 10, 12, 10))
        ttk.Button(bar, text="Done", style="Accent.TButton", command=self.done).pack(side="right")
        ttk.Button(bar, text="Cancel", command=self.cancel).pack(side="right", padx=8)
        ttk.Button(bar, text="Back to standard", command=self.standard).pack(side="right")
        self.beside_btn = ttk.Button(bar, command=self._switch_beside)
        text = ttk.Frame(bar, style="Side.TFrame")
        text.pack(side="left", fill="x", expand=True)
        ttk.Label(text, text="Edit layout", background=pal["PANEL"], font=("Segoe UI Semibold", 11)).pack(anchor="w")
        ttk.Label(text, text="Drag a block to another place, drag the edge of the sidebar or the corner of the "
                  "cover, or hide something with ✕.", style="Status.TLabel", wraplength=330,
                  justify="left").pack(anchor="w")
        self.chips = tk.Text(text, height=1, wrap="word", bg=pal["PANEL"], bd=0, highlightthickness=0,
                             cursor="arrow", state="disabled", takefocus=0)

        self.frames = {block: [tk.Frame(root, bg=pal["ACCENT"]) for _ in range(4)] for block in NAMES}
        self.crosses = {}
        for part in layouts.HIDEABLE:
            cross = self.crosses[part] = tk.Label(root, text="✕", bg=pal["ACCENT"], fg=pal["ON_ACCENT"], padx=3,
                                                  pady=0, font=("Segoe UI", 7, "bold"), cursor="hand2")
            cross.bind("<Button-1>", lambda e, p=part: self.hide(p))
        self.grips = {"sidebar_width": tk.Frame(root, bg=pal["ACCENT"], cursor="sb_h_double_arrow"),
                      "cover_size": tk.Frame(root, bg=pal["ACCENT"], cursor="sizing")}
        for key, grip in self.grips.items():
            grip.bind("<Button-1>", lambda e, k=key: self._grab(k, e))
            grip.bind("<B1-Motion>", self._resize)
            grip.bind("<ButtonRelease-1>", lambda e: setattr(self, "_pressed", None))
        self.zone_mark = tk.Frame(root, bg=pal["ACCENT"])
        self.ghost = tk.Label(root, bg=pal["ACCENT"], fg=pal["ON_ACCENT"], font=("Segoe UI Semibold", 10), padx=10,
                              pady=5)
        self._mine = [bar, self.zone_mark, self.ghost, *self.crosses.values(), *self.grips.values(),
                      *(f for four in self.frames.values() for f in four)]

        for event in ("<Button>", "<ButtonRelease>", "<Motion>", "<MouseWheel>", "<Button-3>", "<Enter>", "<Leave>"):
            root.bind_class(TAG, event, lambda e: "break")
        root.bind_class(TAG, "<Button-1>", self._press)
        root.bind_class(TAG, "<B1-Motion>", self._drag)
        root.bind_class(TAG, "<ButtonRelease-1>", self._drop)
        self._tag(root)
        app._no_button_focus(bar)
        self._escape = root.bind("<Escape>", lambda e: self.cancel(), add="+")
        bar.pack(side="top", fill="x", before=root.pack_slaves()[0])
        self.show()
        self._follow()

    def _tag(self, widget, on=True):
        """The window's own events off (or on again), except for what belongs to the edit mode."""
        for child in widget.winfo_children():
            if isinstance(child, tk.Toplevel) or child in self._mine:
                continue
            tags = [t for t in child.bindtags() if t != TAG]
            child.bindtags([TAG, *tags] if on else tags)
            self._tag(child, on)

    # ------------------------------------------------------------ showing
    def show(self):
        """The window as it is now."""
        self.arranger.use(self.layout)
        self._drawn = None
        self.beside_btn.pack_forget()
        if self.layout["player"] != "side":     # (there it depends on the size of the cover)
            self.beside_btn.configure(text="Buttons below the cover" if self.layout["beside"] else
                                      "Buttons next to the cover")
            self.beside_btn.pack(side="right", padx=8)
        hidden = self.layout["hidden"]
        self.chips.configure(state="normal")
        self.chips.delete("1.0", "end")
        for child in self.chips.winfo_children():
            child.destroy()
        for part in hidden:
            chip = ttk.Button(self.chips, text="＋ " + layouts.HIDEABLE[part], style="Side.TButton", takefocus=False,
                              command=lambda p=part: self.unhide(p))
            self.chips.window_create("end", window=chip, padx=2, pady=2)
        self.chips.configure(state="disabled")
        if hidden:
            self.chips.pack(anchor="w", fill="x", pady=(6, 0))
            self.chips.update_idletasks()
            self.chips.configure(height=1)
            self.chips.after_idle(self._fit_chips)
        else:
            self.chips.pack_forget()

    def _fit_chips(self):
        """As high as the rows of buttons need."""
        if self.chips.winfo_exists() and self.chips.winfo_manager():
            line = max(1, tk.font.Font(font=self.chips.cget("font")).metrics("linespace"))
            high = self.chips.count("1.0", "end", "update", "ypixels")
            high = high[0] if isinstance(high, tuple) else high or line
            self.chips.configure(height=max(1, -(-high // line)))

    def _box(self, widget):
        """Where a widget is in the window, or None if it isn't visible."""
        if not widget.winfo_viewable():     # (mapped isn't enough: what it's in can be hidden)
            return None
        root = self.app.root
        x, y = widget.winfo_rootx() - root.winfo_rootx(), widget.winfo_rooty() - root.winfo_rooty()
        return x, y, x + widget.winfo_width(), y + widget.winfo_height()

    def _follow(self):
        """Keep the lines and crosses at their blocks: the window can change size, for example."""
        if not self.bar.winfo_exists():
            return
        parts = self.arranger.parts
        boxes = {name: self._box(parts[name]) for name in {*NAMES, *(CROSS.get(p, p) for p in layouts.HIDEABLE)}}
        view = self._box(self.app.side_scroll.canvas)
        if boxes["smart"] and view and not view[1] <= boxes["smart"][1] <= view[3] - 14:
            boxes["smart"] = None       # scrolled out of view
        if boxes != self._drawn:
            self._drawn = boxes
            self._draw(boxes)
        self.bar.after(60, self._follow)

    def _draw(self, boxes):
        def put(widget, x, y, width=None, height=None, **options):
            widget.place(x=x, y=y, **({"width": width} if width else {}), **({"height": height} if height else {}),
                         **options)
            widget.lift()
        for block, lines in self.frames.items():
            box = boxes[block]
            if box is None:
                for line in lines:
                    line.place_forget()
                continue
            x0, y0, x1, y1 = box
            put(lines[0], x0, y0, x1 - x0, LINE)
            put(lines[1], x0, y1 - LINE, x1 - x0, LINE)
            put(lines[2], x0, y0, LINE, y1 - y0)
            put(lines[3], x1 - LINE, y0, LINE, y1 - y0)
        for part, cross in self.crosses.items():
            box = boxes[CROSS.get(part, part)]
            if box is None:
                cross.place_forget()
            else:
                # (on a small picture it would hide the picture: above it, there)
                up = 9 if isinstance(self.arranger.parts.get(CROSS.get(part, part)), IconButton) else 0
                put(cross, box[2], max(0, box[1] - up), anchor="ne")
        side, cover = boxes["sidebar"], boxes["cover"]
        if side is None:
            self.grips["sidebar_width"].place_forget()
        else:
            x = side[2] - 5 if self.layout["sidebar"] == "left" else side[0]
            put(self.grips["sidebar_width"], x, (side[1] + side[3]) // 2 - 30, 5, 60)
        if cover is None:
            self.grips["cover_size"].place_forget()
        else:
            x = cover[2] - 12 if self.layout["cover"] == "left" else cover[0]
            put(self.grips["cover_size"], x, cover[3] - 12, 12, 12)

    def _usual_cover(self):
        """A size that suits where the player is now."""
        kind = "long" if self.layout["player"] == "side" else "cover" if self.layout["beside"] else layouts.DEFAULT
        self.layout["cover_size"] = layouts.LAYOUTS[kind]["cover_size"]

    def _switch_beside(self):
        self.layout["beside"] = not self.layout["beside"]
        self._usual_cover()
        self.show()

    # ------------------------------------------------------------ hiding
    def hide(self, part):
        if part not in self.layout["hidden"]:
            self.layout["hidden"] = [p for p in layouts.HIDEABLE if p == part or p in self.layout["hidden"]]
            self.show()

    def unhide(self, part):
        self.layout["hidden"] = [p for p in self.layout["hidden"] if p != part]
        self.bar.after_idle(self.show)

    # ------------------------------------------------------------ sizes
    def _grab(self, key, event):
        value = layouts.cover_size(self.layout) if key == "cover_size" else self.layout[key]
        self._pressed = (key, value, event.x_root, event.y_root)

    def _resize(self, event):
        if self._pressed is None:
            return
        key, start, x, y = self._pressed
        more = event.x_root - x
        if key == "sidebar_width":
            change, limits = more if self.layout["sidebar"] == "left" else -more, layouts.SIDEBAR_WIDTH
        else:
            more = more if self.layout["cover"] == "left" else -more
            # The bottom of the cover is in its place when the player is at the bottom, so also up = larger.
            down = event.y_root - y
            change, limits = more if abs(more) >= abs(down) else down, layouts.cover_limits(self.layout)
        value = max(limits[0], min(limits[1], start + change))
        if value != self.layout[key]:
            self.layout[key] = value
            self.arranger.use(self.layout)

    # ------------------------------------------------------------ dragging
    def _block_of(self, widget):
        parts = self.arranger.parts
        while widget is not None and widget is not self.app.root:
            for block in ("cover", "controls", "sidebar", "player"):
                if widget is parts[block]:
                    return block
            widget = widget.master
        return None

    def _press(self, event):
        block = self._block_of(event.widget)
        self._pressed = (block, event.x_root, event.y_root) if block else None
        return "break"

    def _places(self, block):
        """{place: (the area to drop on, the mark to show)}, as boxes in the window."""
        parts = self.arranger.parts
        if block == "cover" and layouts.large_cover(self.layout):
            return {}                   # it's above the title: there's no left or right
        if block == "player":
            top = self._box(self.bar)[3]
            body, wide = self._box(parts["body"]), self.layout["sidebar_width"]
            x0 = body[0] if self.layout["sidebar"] == "left" else body[2] - wide
            x1, y1 = self.app.root.winfo_width(), self.app.root.winfo_height()
            middle = (top + y1) // 2
            # (the corner under the sidebar comes first: it's also in the lower half)
            return {"side": ((x0, middle, x0 + wide, y1), (x0, y1 - 180, x0 + wide, y1)),
                    "top": ((0, 0, x1, middle), (0, top, x1, top + 8)),
                    "bottom": ((0, middle, x1, y1), (0, y1 - 8, x1, y1))}
        area = {"sidebar": "body", "cover": "player", "controls": "controls_row"}[block]
        x0, y0, x1, y1 = self._box(parts[area])
        high = self.app.root.winfo_height()
        names = layouts.PLACES[block]
        wide = (x1 - x0) / len(names)
        found = {}
        for number, place in enumerate(names):
            left, right = int(x0 + number * wide), int(x0 + (number + 1) * wide)
            mark = {"left": (x0, y0, x0 + 8, y1), "right": (x1 - 8, y0, x1, y1),
                    "center": ((x0 + x1) // 2 - 4, y0, (x0 + x1) // 2 + 4, y1)}[place]
            found[place] = ((left, 0, right, high), mark)
        return found

    def _drag(self, event):
        if self._pressed is None:
            return "break"
        block, x, y = self._pressed
        if not self.ghost.winfo_manager() and max(abs(event.x_root - x), abs(event.y_root - y)) < 6:
            return "break"
        root = self.app.root
        x, y = event.x_root - root.winfo_rootx(), event.y_root - root.winfo_rooty()
        self.ghost.configure(text=NAMES[block])
        self.ghost.place(x=max(0, min(x + 12, root.winfo_width() - self.ghost.winfo_reqwidth())),
                         y=max(0, min(y + 12, root.winfo_height() - self.ghost.winfo_reqheight())))
        self._zone = None
        for place, ((x0, y0, x1, y1), mark) in self._places(block).items():
            if x0 <= x < x1 and y0 <= y < y1:
                self._zone = place
                self.zone_mark.place(x=mark[0], y=mark[1], width=mark[2] - mark[0], height=mark[3] - mark[1])
                self.zone_mark.lift()
                break
        if self._zone is None:
            self.zone_mark.place_forget()
        self.ghost.lift()
        return "break"

    def _drop(self, event=None):
        pressed, zone = self._pressed, self._zone
        self._pressed = self._zone = None
        self.ghost.place_forget()
        self.zone_mark.place_forget()
        if pressed and zone and self.layout[pressed[0]] != zone:
            before = self.layout[pressed[0]]
            self.layout[pressed[0]] = zone
            if pressed[0] == "player" and "side" in (zone, before):
                self._usual_cover()
            self.show()
        return "break"

    # ------------------------------------------------------------ done
    def standard(self):
        self.layout = {**layouts.STANDARD, "hidden": [], "name": self.before["name"]}
        if "file" in self.before:
            self.layout["file"] = self.before["file"]
        self.show()

    def done(self):
        if self.layout == self.before:
            self.cancel()
            return
        if "file" not in self.layout:       # one that comes with the player stays as it is
            name = self.app.ask_layout_name()
            if name is None:
                return
            self.layout["name"] = name
            self.layout["file"] = new_file(self.app.layouts_dir, name)
        if not layouts.save(self.layout):
            if "file" not in self.before:
                del self.layout["file"]
            messagebox.showerror("Edit layout", "The layout couldn't be saved.", parent=self.app.root)
            return
        self.close()
        self.app.layout_saved(self.layout["file"])

    def cancel(self):
        self.close()
        self.arranger.use(self.before)

    def close(self):
        root = self.app.root
        self.app.layout_editor = None
        self._tag(root, on=False)
        for widget in self._mine:
            widget.destroy()
        root.unbind("<Escape>", self._escape)
