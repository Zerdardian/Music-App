"""Edit mode: change the layout in the main window itself. Blocks can be dragged to another place, made
larger or smaller, and hidden with their ✕. The window doesn't do anything else meanwhile."""

import tkinter as tk
from tkinter import messagebox, ttk

from ..core import layouts
from ..core.mythemes import new_file
from .blocks import GAP
from .layout import IconButton

TAG = "EditLayout"              # goes before every widget's own events, and stops those
NAMES = {"sidebar": "Sidebar", "player": "Player", "cover": "Cover", "controls": "Play buttons"}
LINE = 2                        # pixels around a block
# (the same parts as in layouts.HIDEABLE -> the widget to put the ✕ on)
CROSS = {"skip": "previous"}
# Where a block from a plugin can go
SPOTS = {"sidebar": "In the sidebar", "below": "Below the song list", "side": "Next to the song list"}


class BlockMarks:
    """What edit mode draws around a block from a plugin."""

    def __init__(self, editor, key):
        root, pal = editor.app.root, editor.app._palette
        self.lines = [tk.Frame(root, bg=pal["ACCENT"]) for _ in range(4)]
        self.cross = editor.make_cross(lambda: editor.remove_block(key))
        self.grip = tk.Frame(root, bg=pal["ACCENT"], cursor="sb_v_double_arrow")      # its height
        editor.make_grip(self.grip, ("size", key))
        self.all = [*self.lines, self.cross, self.grip]


class LayoutEditor:
    def __init__(self, app, layout_id):
        self.app, self.id = app, layout_id
        self.arranger = app.arranger
        self.before = dict(layouts.LAYOUTS[layout_id])
        self.layout = {**self.before, "hidden": list(self.before["hidden"])}
        self.blocks = self.arranger.blocks
        self.marks = {}             # "plugin/block" -> BlockMarks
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
        ttk.Label(text, text="Drag a block to another place, drag the thick coloured edges and corners to change sizes, "
                  "or hide something with ✕.", style="Status.TLabel", wraplength=330,
                  justify="left").pack(anchor="w")
        self.chips = tk.Text(bar, width=1, height=1, wrap="word", bg=pal["PANEL"], bd=0, highlightthickness=0,
                             cursor="arrow", state="disabled", takefocus=0)

        self.frames = {block: [tk.Frame(root, bg=pal["ACCENT"]) for _ in range(4)] for block in NAMES}
        self.crosses = {}
        for part in layouts.HIDEABLE:
            self.crosses[part] = self.make_cross(lambda p=part: self.hide(p))
        self.grips = {"sidebar_width": tk.Frame(root, bg=pal["ACCENT"], cursor="sb_h_double_arrow"),
                      "cover_size": tk.Frame(root, bg=pal["ACCENT"], cursor="sizing"),
                      "side_width": tk.Frame(root, bg=pal["ACCENT"], cursor="sb_h_double_arrow"),
                      "panel_width": tk.Frame(root, bg=pal["ACCENT"], cursor="sb_h_double_arrow"),
                      "player": tk.Frame(root, bg=pal["ACCENT"], cursor="sb_v_double_arrow")}
        for key, grip in self.grips.items():
            self.make_grip(grip, key)
        self.spots = {place: tk.Label(root, text=text, font=("Segoe UI", 10), wraplength=150, bg=pal["BG"],
                                      fg=pal["ACCENT"], highlightthickness=2, highlightbackground=pal["ACCENT"])
                      for place, text in SPOTS.items()}
        self.zone_mark = tk.Frame(root, bg=pal["ACCENT"])
        self.ghost = tk.Label(root, bg=pal["ACCENT"], fg=pal["ON_ACCENT"], font=("Segoe UI Semibold", 10), padx=10,
                              pady=5)
        self._mine = [bar, self.zone_mark, self.ghost, *self.crosses.values(), *self.grips.values(),
                      *self.spots.values(),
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

    def make_cross(self, command):
        pal = self.app._palette
        cross = tk.Label(self.app.root, text="✕", bg=pal["ACCENT"], fg=pal["ON_ACCENT"], padx=3, pady=0,
                         font=("Segoe UI", 7, "bold"), cursor="hand2")
        cross.bind("<Button-1>", lambda e: command())
        return cross

    def make_grip(self, grip, key):
        grip.bind("<Button-1>", lambda e: self._grab(key, e))
        grip.bind("<B1-Motion>", self._resize)
        grip.bind("<ButtonRelease-1>", lambda e: setattr(self, "_pressed", None))

    def _tag(self, widget, on=True):
        """The window's own events off (or on again), except for what belongs to the edit mode."""
        for child in widget.winfo_children():
            if isinstance(child, tk.Toplevel) or child in self._mine:
                continue
            tags = child.bindtags()
            if (tags[0] == TAG) != on:
                child.bindtags((TAG, *tags) if on else tags[1:])
            self._tag(child, on)

    # ------------------------------------------------------------ showing
    def show(self):
        """The window as it is now."""
        self.arranger.use(self.layout)
        self._drawn = None
        self._mark_blocks()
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
        there = self.blocks.available()
        used = {block["block"] for block in self.layout["blocks"]}
        more = [key for key in there if key not in used] if len(used) < layouts.MOST_BLOCKS else []
        if more:
            if hidden:
                self.chips.insert("end", "\n")
            self.chips.window_create("end", window=ttk.Label(self.chips, text="Blocks",
                                                             style="Status.TLabel"), padx=2)
        for key in more:
            chip = ttk.Button(self.chips, text="＋ " + self.blocks.name(key), style="Side.TButton", takefocus=False,
                              command=lambda k=key: self.bar.after_idle(self.add_block, k))
            self.chips.window_create("end", window=chip, padx=2, pady=2)
        self.chips.configure(state="disabled")
        if hidden or more:
            self.chips.pack(side="bottom", fill="x", pady=(6, 0), before=self.bar.pack_slaves()[0])
            self.chips.update_idletasks()
            self.chips.configure(height=1)
            self.chips.after_idle(self._fit_chips)
        else:
            self.chips.pack_forget()

    def plugins_changed(self):
        """One started or stopped meanwhile. (Not right away: that can be while it makes its block.)"""
        self.bar.after_idle(lambda: self.bar.winfo_exists() and self.show())

    def _mark_blocks(self):
        """Lines, a cross and a grip for every block from a plugin that's shown."""
        for key in [k for k in self.marks if k not in self.blocks.shown]:
            for widget in self.marks.pop(key).all:
                self._mine.remove(widget)
                widget.destroy()
        for key in self.blocks.shown:
            if key not in self.marks:
                self.marks[key] = BlockMarks(self, key)
                self._mine += self.marks[key].all
            self._tag_block(key)

    def _tag_block(self, key):
        holder = self.blocks.widget(key)
        if holder.bindtags()[0] != TAG:
            holder.bindtags((TAG, *holder.bindtags()))
        self._tag(holder)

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
        for key in self.marks:
            if key not in self.blocks.shown:
                continue                # (its plugin just stopped)
            self._tag_block(key)        # the plugin may have put something new in it
            box = self._box(self.blocks.widget(key))
            if box and self.blocks.shown[key][0].place == "sidebar" and view:
                box = (box[0], max(box[1], view[1]), box[2], min(box[3], view[3]))
                box = box if box[3] - box[1] > 14 else None
            boxes[key] = box
        boxes["side"] = self._box(self.blocks.places["side"])
        boxes["panel"] = self._box(parts["panel"]) if self.layout["player"] == "panel" else None
        if boxes != self._drawn:
            self._drawn = boxes
            self._draw(boxes)
        self.bar.after(60, self._follow)

    @staticmethod
    def _put(widget, x, y, width=None, height=None, **options):
        widget.place(x=x, y=y, **({"width": width} if width else {}), **({"height": height} if height else {}),
                     **options)
        widget.lift()

    def _put_lines(self, lines, box):
        x0, y0, x1, y1 = box
        self._put(lines[0], x0, y0, x1 - x0, LINE)
        self._put(lines[1], x0, y1 - LINE, x1 - x0, LINE)
        self._put(lines[2], x0, y0, LINE, y1 - y0)
        self._put(lines[3], x1 - LINE, y0, LINE, y1 - y0)

    def _draw_block(self, key, marks, box):
        if box is None:
            for widget in marks.all:
                widget.place_forget()
            return
        self._put_lines(marks.lines, box)
        self._put(marks.cross, box[2], box[1], anchor="ne")
        place = next((b["place"] for b in self.layout["blocks"] if b["block"] == key), None)
        middle = (box[0] + box[2]) // 2 - 30
        if place in ("below", "sidebar"):
            self._put(marks.grip, middle, box[1] if place == "below" else box[3] - 5, 60, 5)
        elif self._next_in_column(key):         # they share the height: between this one and the next
            self._put(marks.grip, middle, box[3], 60, GAP)
        else:
            marks.grip.place_forget()

    def _draw(self, boxes):
        for key, marks in self.marks.items():
            self._draw_block(key, marks, boxes.get(key))
        column = boxes["side"]
        if column is None:
            self.grips["side_width"].place_forget()
        else:
            x = column[0] - 5 if self.layout["sidebar"] == "left" else column[2]
            self._put(self.grips["side_width"], x, (column[1] + column[3]) // 2 - 30, 5, 60)
        put = self._put
        for block, lines in self.frames.items():
            box = boxes[block]
            if box is None:
                for line in lines:
                    line.place_forget()
                continue
            self._put_lines(lines, box)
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
        panel = boxes["panel"]
        if panel is None:
            self.grips["panel_width"].place_forget()
        else:           # (the cover is as wide as this column: this makes it larger too)
            x = panel[0] if self.layout["sidebar"] == "left" else panel[2] - 5
            put(self.grips["panel_width"], x, (panel[1] + panel[3]) // 2 - 30, 5, 60)
        if cover is None or panel is not None:
            self.grips["cover_size"].place_forget()
        else:
            x = cover[2] - 12 if self.layout["cover"] == "left" else cover[0]
            put(self.grips["cover_size"], x, cover[3] - 12, 12, 12)

        player = boxes["player"]
        if player is None or cover is None or panel is not None:     # (its height depends on the cover)
            self.grips["player"].place_forget()
        else:
            put(self.grips["player"], (player[0] + player[2]) // 2 - 30,
                player[3] - 5 if self._hangs() else player[1], 60, 5)

    def _hangs(self):
        """Is the player at the top, so that its lower edge is the one that moves?"""
        return self.layout["player"] == "top" or self.layout["player"] == "side" and self.arranger.hidden("sidebar")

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

    # ------------------------------------------------------------ blocks from plugins
    def _put_block(self, key, place, index=None, size=None):
        """In this place, as number index of the blocks there (None: the last one)."""
        old = next((b for b in self.layout["blocks"] if b["block"] == key), None)
        rest = [b for b in self.layout["blocks"] if b["block"] != key]
        there = [b for b in rest if b["place"] == place and b["block"] in self.blocks.shown]
        at = len(rest) if index is None or index >= len(there) else rest.index(there[index])
        rest.insert(at, {**(old or {"block": key, "size": size}), "place": place})
        if rest != self.layout["blocks"]:
            self.layout["blocks"] = rest
            self.show()
            if place == "sidebar":
                self.bar.after_idle(self._show_block, key)

    def _show_block(self, key):
        """Scroll the sidebar to it."""
        if self.bar.winfo_exists() and key in self.blocks.shown:
            side = self.app.side_scroll
            side.update_idletasks()
            box, view = self.blocks.widget(key), side.canvas
            side.scroll(max(0, box.winfo_rooty() + box.winfo_height() + 12 - view.winfo_rooty() - view.winfo_height()))

    def add_block(self, key):
        there = self.blocks.available()
        if self.bar.winfo_exists() and key in there:
            place = there[key][1]["place"]
            if place == "sidebar" and "sidebar" in self.layout["hidden"]:
                place = "side"
            self._put_block(key, place, size=there[key][1]["height"])

    def remove_block(self, key):
        self.layout["blocks"] = [b for b in self.layout["blocks"] if b["block"] != key]
        self.bar.after_idle(self.show)

    def _block_spots(self, key):
        """{place: (the area to drop on, where to show its name, the boxes of the other blocks there)}."""
        x0, _top, x1, y1 = self._box(self.arranger.parts["main"])
        y0 = self._box(self.arranger.parts["head"])[3] + 8
        x0, x1, y1 = x0 + 16, x1 - 16, y1 - 8
        wide = min(self.layout["side_width"], (x1 - x0) // 3)
        other = {place: [] for place in SPOTS}
        for block in self.layout["blocks"]:
            if block["block"] != key and block["block"] in self.blocks.shown:
                other[block["place"]].append(self._box(self.blocks.widget(block["block"])))
        left = self.layout["sidebar"] == "right"        # (the column is on the other side)
        side = (x0, y0, x0 + wide, y1) if left else (x1 - wide, y0, x1, y1)
        below = (side[2] + 8, y0, x1, y1) if left else (x0, y0, side[0] - 8, y1)
        middle = min([(y0 + y1) // 2, *(box[1] - 10 for box in other["below"] if box)])
        spots = {"side": ((side[0] - 16, 0, side[2] + 16, y1 + 8), side),
                 "below": ((below[0], middle, below[2], y1 + 8), (below[0], max(middle, y1 - 110), below[2], y1))}
        view = self._box(self.app.side_scroll.canvas)
        if view is not None:
            spots["sidebar"] = (view, (view[0] + 8, max(view[1], view[3] - 78), view[2] - 8, view[3] - 8))
        return {place: (area, spot, other[place]) for place, (area, spot) in spots.items()}

    def _drag_block(self, key, x, y):
        pal = self.app._palette
        self._zone = None
        self.zone_mark.place_forget()
        for place, ((x0, y0, x1, y1), spot, others) in self._block_spots(key).items():
            here = x0 <= x < x1 and y0 <= y < y1
            if not others:
                self.spots[place].configure(bg=pal["ACCENT"] if here else pal["BG"],
                                            fg=pal["ON_ACCENT"] if here else pal["ACCENT"])
                self._put(self.spots[place], spot[0], spot[1], spot[2] - spot[0], spot[3] - spot[1])
            if here:
                index = sum(1 for box in others if box and y > (box[1] + box[3]) / 2)
                self._zone = (place, index)
                if others:              # a line between them
                    box = others[min(index, len(others) - 1)]
                    if box:
                        self._put(self.zone_mark, box[0], box[1] - 6 if index < len(others) else box[3] - 2,
                                  box[2] - box[0], 6)

    # ------------------------------------------------------------ sizes
    def _grab(self, key, event):
        if isinstance(key, tuple) and self._next_in_column(key[1]):
            key = "share", key[1], self._next_in_column(key[1])
            value = {k: self.blocks.widget(k).winfo_height() for k in self._column()}
        elif key == "player":
            value = self._player_row()
        elif isinstance(key, tuple):
            value = next(b["size"] for b in self.layout["blocks"] if b["block"] == key[1])
        else:
            value = layouts.cover_size(self.layout) if key == "cover_size" else self.layout[key]
        self._pressed = (key, value, event.x_root, event.y_root)

    def _resize(self, event):
        if self._pressed is None:
            return
        key, start, x, y = self._pressed
        more = event.x_root - x
        if key[0] == "share":
            self._resize_pair(key[1:], start, event.y_root - y)
            return
        if key == "player":
            self._resize_player(start, event.y_root - y)
            return
        if isinstance(key, tuple):              # the height of a block from a plugin
            self._resize_block(key[1], start, event.y_root - y)
            return
        if key == "side_width":
            change, limits = -more if self.layout["sidebar"] == "left" else more, layouts.SIDE_WIDTH
        elif key == "panel_width":
            change, limits = -more if self.layout["sidebar"] == "left" else more, layouts.PANEL_WIDTH
        elif key == "sidebar_width":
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

    def _player_row(self):
        """The height of the part of the player that depends on the cover."""
        parts, size = self.arranger.parts, layouts.cover_size(self.layout)
        text = parts["text"].winfo_reqheight()
        if self.layout["beside"] and self.layout["player"] != "side":
            return max(size, parts["player"].winfo_height() - 20)
        return size + 8 + text if layouts.large_cover(self.layout) else max(size, text)

    def _resize_player(self, start, down):
        """The cover becomes as large as fits in this height."""
        high = start + (down if self._hangs() else -down)
        if self.layout["player"] == "side" and high > layouts.LARGE:
            # (a larger one is above the title, so that needs more: halfway to that height it goes there)
            more = 8 + self.arranger.parts["text"].winfo_reqheight()
            high = max(layouts.LARGE + (high - layouts.LARGE > more / 2), high - more)
        least, most = layouts.cover_limits(self.layout)
        size = max(least, min(most, high))
        if size != self.layout["cover_size"]:
            self.layout["cover_size"] = size
            self.arranger.use(self.layout)

    def _column(self):
        """The blocks next to the songs, from top to bottom."""
        return [b["block"] for b in self.layout["blocks"] if b["place"] == "side" and b["block"] in self.blocks.shown]

    def _next_in_column(self, key):
        """The block below this one, if it's next to the songs."""
        column = self._column()
        at = column.index(key) + 1 if key in column else len(column)
        return column[at] if at < len(column) else None

    def _resize_pair(self, pair, start, down):
        """The edge between two blocks next to the songs: what one gets, the other loses."""
        blocks = {b["block"]: dict(b) for b in self.layout["blocks"]}
        (upper, lower), least = pair, layouts.BLOCK_SIZE[0]
        both = start[upper] + start[lower]
        if both < 2 * least or list(start) != self._column():
            return
        high = max(least, min(both - least, start[upper] + down))
        # (all of them get their share again: one that was kept from being too low took some of the others)
        total = sum(blocks[key].get("share", layouts.USUAL_SHARE) for key in start) / sum(start.values())
        for key, height in {**start, upper: high, lower: both - high}.items():
            blocks[key]["share"] = max(layouts.SHARE[0], min(layouts.SHARE[1], round(total * height)))
        if list(blocks.values()) != self.layout["blocks"]:
            self.layout["blocks"] = list(blocks.values())
            self.arranger.use(self.layout)

    def _resize_block(self, key, start, down):
        blocks = [dict(b) for b in self.layout["blocks"]]
        block = next((b for b in blocks if b["block"] == key), None)
        if block is None:
            return
        least, most = layouts.BLOCK_SIZE
        size = max(least, min(most, start + (down if block["place"] == "sidebar" else -down)))
        if size != block["size"]:
            block["size"] = size
            self.layout["blocks"] = blocks
            self.arranger.use(self.layout)

    # ------------------------------------------------------------ dragging
    def _block_of(self, widget):
        parts = self.arranger.parts
        ours = {self.blocks.widget(key): key for key in self.blocks.shown}
        while widget is not None and widget is not self.app.root:
            if widget in ours:
                return ours[widget]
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
            # The other side, for a column of its own (as wide as it'll be there)
            column = self.layout["panel_width"]
            px0 = x1 - column if self.layout["sidebar"] == "left" else 0
            # (the corner under the sidebar comes first: it's also in the lower half)
            return {"side": ((x0, middle, x0 + wide, y1), (x0, y1 - 180, x0 + wide, y1)),
                    "panel": ((px0, top, px0 + column, y1),
                              (px0, top, px0 + 8, y1) if px0 else (column - 8, top, column, y1)),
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
        if block not in NAMES and block not in self.blocks.shown:       # its plugin just stopped
            return self._drop()
        self.ghost.configure(text=NAMES[block] if block in NAMES else self.blocks.name(block))
        self.ghost.place(x=max(0, min(x + 12, root.winfo_width() - self.ghost.winfo_reqwidth())),
                         y=max(0, min(y + 12, root.winfo_height() - self.ghost.winfo_reqheight())))
        if block not in NAMES:
            self._drag_block(block, x, y)
            self.ghost.lift()
            return "break"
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
        for spot in self.spots.values():
            spot.place_forget()
        if pressed and pressed[0] not in NAMES:
            if zone and pressed[0] in self.blocks.shown:
                self._put_block(pressed[0], *zone)
        elif pressed and zone and self.layout[pressed[0]] != zone:
            before = self.layout[pressed[0]]
            self.layout[pressed[0]] = zone
            if pressed[0] == "player" and "side" in (zone, before):
                self._usual_cover()
            self.show()
        return "break"

    # ------------------------------------------------------------ done
    def standard(self):
        self.layout = {**layouts.STANDARD, "hidden": [], "blocks": [], "name": self.before["name"]}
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
