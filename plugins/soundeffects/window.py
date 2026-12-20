"""The tool in the player's Tools panel: a tile for each sound, and their groups."""

import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from .editor import SoundEditor
from .slider import Slider
from .sounds import COLORS, EXTENSIONS, SoundError, files_in

TILE, HIGH, GAP = 168, 88, 8        # the least width of a tile, its height, and the space between two
DRAG = 8                            # pixels before a click becomes dragging
GOLD, VIOLET = "#e0b040", "#9b7fe0"


def clock(seconds):
    seconds = max(1, round(seconds))
    return f"{seconds // 60}:{seconds % 60:02d}"


class SoundsWindow:
    def __init__(self, plugin, host):
        self.plugin, self.api, self.host = plugin, plugin.api, host
        self.group = None               # the one that's shown, None: all
        self._shown = []                # the sounds on the tiles
        self._boxes = {}                # id -> (x, y, width) of its tile
        self._adding = []               # files that still have to be added
        self._press = None              # (sound, x, y) of the mouse button
        self._dragging = False
        self._before = None             # where it would go: in front of this sound, or None
        self._over = None               # the id under the mouse
        win = self.win = host.frame

        top = ttk.Frame(win)
        top.pack(fill="x")
        ttk.Button(top, text="Add sounds…", style="Accent.TButton", takefocus=0, command=self._choose).pack(side="left")
        ttk.Button(top, text="⚄  Random", takefocus=0, command=self._random).pack(side="left", padx=6)
        ttk.Button(top, text="■  Stop", takefocus=0, command=plugin.line.stop).pack(side="left")
        self.volume = Slider(top, self.api, 1, plugin.settings["volume"], self._volume, plugin.save)
        self.volume.pack(side="right")
        self.volume_label = ttk.Label(top, text="Volume", style="Muted.TLabel")
        top.bind("<Configure>", lambda e: self.volume_label.pack(side="right", padx=(8, 4)) if e.width >= 500 else
                 self.volume_label.pack_forget())

        row = ttk.Frame(win)
        row.pack(fill="x", pady=(10, 0))
        colors = self.api.colors()
        self.search = tk.Entry(row, width=16, bg=colors["PANEL"], fg=colors["FG"], insertbackground=colors["FG"],
                               relief="flat", font=("Segoe UI", 10), highlightthickness=1,
                               highlightbackground=colors["TRACK_BG"], highlightcolor=colors["ACCENT"])
        self.search.pack(side="right", anchor="n", ipady=4, padx=(8, 0))
        self.search.bind("<KeyRelease>", lambda e: self.fill())
        self.search_label = ttk.Label(row, text="Search", style="Muted.TLabel")
        self.search_label.pack(side="right", anchor="n", pady=5, padx=(8, 0))
        self.pills = ttk.Frame(row, height=30)
        self.pills.pack(side="left", fill="x", expand=True, anchor="n")
        self.pills.bind("<Configure>", lambda e: self._place_pills())
        self._pills = []

        foot = ttk.Frame(win)
        foot.pack(side="bottom", fill="x", pady=(8, 0))
        self.where = ttk.Label(foot, style="Muted.TLabel", cursor="hand2")
        self.where.pack(side="right")
        self.where.bind("<Button-1>", lambda e: self.api.open_settings())
        self.status = ttk.Label(foot)
        self.status.pack(side="left")

        middle = ttk.Frame(win)
        middle.pack(fill="both", expand=True, pady=(10, 0))
        self.bar = ttk.Scrollbar(middle, orient="vertical")
        self.canvas = canvas = tk.Canvas(middle, width=10, height=10, highlightthickness=0, borderwidth=0,
                                         yscrollincrement=1, yscrollcommand=self.bar.set)
        self.bar.configure(command=canvas.yview)
        canvas.pack(side="left", fill="both", expand=True)
        canvas.bind("<Configure>", lambda e: self._draw())
        canvas.bind("<MouseWheel>", self._wheel)
        canvas.bind("<Motion>", self._motion)
        canvas.bind("<Leave>", lambda e: self._hover(None))
        canvas.bind("<ButtonPress-1>", self._pressed)
        canvas.bind("<B1-Motion>", self._moved_with)
        canvas.bind("<ButtonRelease-1>", self._released)
        canvas.bind("<Button-3>", self._menu)
        self.fill()
        self.settings_changed()
        self.line_changed()

    def shown(self):
        self.volume.set(self.plugin.settings["volume"])
        self.settings_changed()
        self._fill_pills()
        self._draw()

    def closed(self):
        self.plugin.window = None

    # ------------------------------------------------------------ groups
    def fill(self):
        """The groups and the tiles again."""
        if self.group is not None and self.group not in [g["name"] for g in self.plugin.sounds.groups]:
            self.group = None
        words = self.search.get().casefold().split()
        self._shown = [s for s in self.plugin.sounds.within(self.group) if all(w in s["name"].casefold() for w in words)]
        self._fill_pills()
        self._draw()

    def _fill_pills(self):
        for pill in self._pills:
            pill.destroy()
        colors, sounds = self.api.colors(), self.plugin.sounds
        self._pills = []

        def pill(text, command, on=False, color=None, menu=None):
            box = tk.Frame(self.pills, bg=colors["TRACK_BG"] if on else colors["PANEL"], cursor="hand2")
            if color:
                tk.Frame(box, bg=color, width=4).pack(side="left", fill="y")
            label = tk.Label(box, text=text, bg=box["bg"], fg=colors["ACCENT"] if on else colors["FG"],
                             font=("Segoe UI", 9), padx=9, pady=4)
            label.pack(side="left")
            for widget in (box, label):
                widget.bind("<Button-1>", lambda e: command())
                if menu:
                    widget.bind("<Button-3>", menu)
            self._pills.append(box)
        pill(f"All  {len(sounds.all)}", lambda: self._show_group(None), self.group is None)
        for group in sounds.groups:
            name = group["name"]
            pill(f"{name}  {len(sounds.within(name))}", lambda n=name: self._show_group(n), self.group == name,
                 group["color"], lambda e, n=name: self._group_menu(e, n))
        pill("+ Group", self._new_group)
        self._place_pills()

    def _place_pills(self):
        """In as many rows as they need."""
        x = y = high = 0
        width = self.pills.winfo_width()
        for pill in self._pills:
            pill.update_idletasks()
            w, high = pill.winfo_reqwidth(), pill.winfo_reqheight()
            if x and x + w > width:
                x, y = 0, y + high + 5
            pill.place(x=x, y=y)
            x += w + 5
        if self.pills.winfo_reqheight() != y + high:
            self.pills.configure(height=y + high)

    def _show_group(self, name):
        self.group = name
        self.fill()
        self.canvas.yview_moveto(0)

    def ask_group(self, win, now=""):
        return simpledialog.askstring("Group", "Name of the group:", initialvalue=now, parent=win)

    def _new_group(self):
        name = self.ask_group(self.win)
        if name and name.strip():
            self._show_group(self.plugin.sounds.add_group(name))

    def _group_menu(self, event, name):
        sounds = self.plugin.sounds
        menu = tk.Menu(self.win, tearoff=False)

        def rename():
            new = self.ask_group(self.win, name)
            if new and new.strip() and new.strip() != name:
                if not sounds.rename_group(name, new):
                    messagebox.showinfo("Group", "There's a group with that name already.", parent=self.win)
                elif self.group == name:
                    self.group = " ".join(new.split())[:30]
                self.fill()

        def remove():
            if not sounds.within(name) or messagebox.askyesno(
                    "Remove a group", f"Remove the group “{name}”? Its sounds stay, without a group.", parent=self.win):
                sounds.remove_group(name)
                self.fill()

        def recolor(color):
            next(g for g in sounds.groups if g["name"] == name)["color"] = color
            self.plugin.save()
            self.fill()
        menu.add_command(label="Play a random one", command=lambda: self.plugin.play_random(name))
        menu.add_separator()
        menu.add_command(label="Rename…", command=rename)
        inside = tk.Menu(menu, tearoff=False)
        for color in COLORS:
            inside.add_command(label="■■■■", foreground=color, activeforeground=color, command=lambda c=color: recolor(c))
        menu.add_cascade(label="Colour", menu=inside)
        menu.add_command(label="Remove the group", command=remove)
        menu.tk_popup(event.x_root, event.y_root)

    # ------------------------------------------------------------ the tiles
    def _draw(self):
        c, colors, sounds = self.canvas, self.api.colors(), self.plugin.sounds
        c.configure(bg=colors["BG"])
        c.delete("all")
        self._boxes = {}
        width = c.winfo_width()
        if width <= 10:
            return
        if not self._shown:
            text = "No sounds yet.\n\nPress “Add sounds…”, or drop sound files or a folder here.\nThe player makes a " \
                   "copy of them, so you can move your own files." if not sounds.all else \
                   "Nothing found." if self.search.get().strip() else "No sounds in this group yet."
            c.create_text(width // 2, 60, text=text, anchor="n", justify="center", width=width - 40,
                          fill=colors["MUTED"], font=("Segoe UI", 10))
        columns = max(1, (width + GAP) // (TILE + GAP))
        wide = (width - GAP * (columns - 1)) // columns
        for i, sound in enumerate(self._shown):
            x, y, tag = (i % columns) * (wide + GAP), (i // columns) * (HIGH + GAP), "t" + sound["id"]
            self._boxes[sound["id"]] = (x, y, wide)
            c.create_rectangle(x, y, x + wide, y + HIGH, fill=colors["PANEL"], outline="", tags=(tag, "box" + sound["id"]))
            c.create_rectangle(x, y, x + 4, y + HIGH, fill=sounds.color(sound) or colors["TRACK_BG"], outline="", tags=tag)
            name = c.create_text(x + 15, y + 11, text=sound["name"], anchor="nw", fill=colors["FG"],
                                 font=("Segoe UI Semibold", 10), width=wide - 26, tags=tag)
            if (c.bbox(name) or (0, 0, 0, 0))[3] > y + 50:      # at most two lines
                c.itemconfigure(name, text=self._short(sound["name"], wide - 26))
            c.create_text(x + 15, y + HIGH - 10, text=clock((sound["end"] or sound["length"]) - sound["start"]), anchor="sw",
                          fill=colors["MUTED"], font=("Segoe UI", 8), tags=tag)
            right, reward = x + wide - 11, self.plugin.channel.of(sound)
            for text, color in ((f"◆ {reward['cost']}" if reward and reward["on"] else "", VIOLET),
                                ("★ rare" if sound["often"] == "rare" else "", GOLD),
                                (sound.get("command", ""), colors["MUTED"])):
                if text:
                    mark = c.create_text(right, y + HIGH - 10, text=text, anchor="se", fill=color, font=("Segoe UI", 8), tags=tag)
                    left = (c.bbox(mark) or (right,))[0]
                    if left < x + 46:           # no room: the length is there
                        c.delete(mark)
                    else:
                        right = left - 6
        rows = -(-len(self._shown) // columns)
        high = rows * (HIGH + GAP) - GAP
        c.configure(scrollregion=(0, 0, width, max(c.winfo_height(), high)))
        if (high > c.winfo_height()) != bool(self.bar.winfo_manager()):     # (only when they don't fit)
            if self.bar.winfo_manager():
                self.bar.pack_forget()
            else:
                self.bar.pack(side="right", fill="y", before=c)
        self.moved()
        self._mark()

    def _short(self, text, width):
        """What fits on two lines, more or less."""
        most = max(8, width * 2 // 8)
        return text if len(text) <= most else text[:most - 1].rstrip() + "…"

    def moved(self):
        """How far the sounds are that play."""
        c, colors = self.canvas, self.api.colors()
        c.delete("now")
        if not self.host.shown:
            return
        for sound, voice, *_more in self.plugin.line.now:
            if sound["id"] in self._boxes:
                x, y, wide = self._boxes[sound["id"]]
                part = voice.position / voice.length if voice.length else 1
                c.create_rectangle(x + 4, y + HIGH - 4, x + wide, y + HIGH, fill=colors["TRACK_BG"], outline="", tags="now")
                c.create_rectangle(x + 4, y + HIGH - 4, x + 4 + (wide - 4) * part, y + HIGH, fill=colors["ACCENT"],
                                   outline="", tags="now")
        self._show_output()             # (only known once it plays)

    def _mark(self):
        """The tiles that play, the one under the mouse, and where a dragged one would go."""
        c, colors = self.canvas, self.api.colors()
        playing = {n[0]["id"] for n in self.plugin.line.now}
        for sid in self._boxes:
            c.itemconfigure("box" + sid, fill=colors["TRACK_BG"] if sid in playing or sid == self._over else colors["PANEL"])
        c.delete("place")
        if self._dragging:
            last = self._shown[-1]
            x, y, wide = self._boxes[(self._before or last)["id"]]
            x = max(1, x - GAP // 2) if self._before else min(c.winfo_width() - 2, x + wide + GAP // 2)
            c.create_line(x, y, x, y + HIGH, fill=colors["ACCENT"], width=3, tags="place")

    def line_changed(self):
        line = self.plugin.line

        def named(item):
            return item.sound["name"] + (f", for {item.who}" if item.who else "")
        now = " + ".join(named(n) for n in line.now)
        waiting = [named(item) for item in line.waiting]
        text = f"▶  {now}" if now else ""
        if waiting:
            text += f"   ·   then: {waiting[0]}" + (f" and {len(waiting) - 1} more" if len(waiting) > 1 else "")
        self.status.configure(text=text if len(text) < 70 else text[:69] + "…")
        self._mark()
        self.moved()

    def redraw(self):
        """Something on the tiles is different."""
        self._draw()

    def settings_changed(self):
        self.volume.set(self.plugin.settings["volume"])
        self._show_output()

    def _show_output(self):
        name = self.plugin.settings["output"]
        self.where.configure(text="Plays with the music" if not name else
                             f"{name[:34]} isn't there" if self.plugin.output.gone else f"Plays on: {name[:34]}")

    # ------------------------------------------------------------ the mouse
    def _wheel(self, event):
        if self.canvas.bbox("all") and self.canvas.yview() != (0.0, 1.0):
            self.canvas.yview_scroll(int(-event.delta / 120 * 60), "units")
        return "break"

    def _at(self, event):
        x, y = event.x, self.canvas.canvasy(event.y)
        sid = next((s for s, (bx, by, wide) in self._boxes.items() if bx <= x < bx + wide and by <= y < by + HIGH), None)
        return self.plugin.sounds.get(sid) if sid else None

    def _motion(self, event):
        sound = self._at(event)
        self._hover(sound and sound["id"])

    def _hover(self, sid):
        if sid != self._over:
            self._over = sid
            self.canvas.configure(cursor="hand2" if sid else "")
            self._mark()

    def _pressed(self, event):
        sound = self._at(event)
        self.canvas.focus_set()
        self._press = (sound, event.x, event.y) if sound else None
        self._dragging = False

    def _moved_with(self, event):
        if self._press is None or not self._dragging and abs(event.x - self._press[1]) + abs(event.y - self._press[2]) < DRAG:
            return
        self._dragging = True
        x, y = event.x, self.canvas.canvasy(event.y)
        before = None
        for sound in self._shown:
            bx, by, wide = self._boxes[sound["id"]]
            if y < by + HIGH + GAP / 2 and (x < bx + wide / 2 or y < by - GAP / 2):
                before = sound
                break
        self._before = before
        self._mark()

    def _released(self, event):
        press, dragging, self._press, self._dragging = self._press, self._dragging, None, False
        if press is None:
            return
        if not dragging:
            self.plugin.line.play(press[0])
            return
        before = self._before
        if before is None:              # after the last one that's shown: not behind the other groups
            everything = self.plugin.sounds.all
            after = everything.index(self._shown[-1]) + 1
            before = everything[after] if after < len(everything) else None
        if before is not press[0]:
            self.plugin.sounds.move(press[0], before)
        self.fill()

    def _menu(self, event):
        sound = self._at(event)
        if sound is None:
            return
        sounds = self.plugin.sounds
        menu = tk.Menu(self.win, tearoff=False)
        menu.add_command(label="Play", command=lambda: self.plugin.line.play(sound))
        menu.add_command(label="Settings…", command=lambda: self.edit(sound))
        inside = tk.Menu(menu, tearoff=False)
        var = tk.StringVar(inside, sound["group"])
        for name in [g["name"] for g in sounds.groups] + [""]:
            inside.add_radiobutton(label=name or "No group", value=name, variable=var,
                                   command=lambda n=name: self._to_group(sound, n))
        inside.add_separator()

        def new():
            name = self.ask_group(self.win)
            if name and name.strip():
                self._to_group(sound, sounds.add_group(name))
        inside.add_command(label="New group…", command=new)
        menu.add_cascade(label="Group", menu=inside)
        menu.add_separator()
        menu.add_command(label="Remove…", command=lambda: self.remove(sound, self.win))
        menu._var = var                 # (kept, or its tick is gone)
        menu.tk_popup(event.x_root, event.y_root)

    def _to_group(self, sound, name):
        sound["group"] = name
        self.plugin.save()
        self.fill()

    def edit(self, sound):
        SoundEditor(self.plugin, self, sound)

    def remove(self, sound, win):
        """Returns True if the user said yes."""
        if not messagebox.askyesno("Remove a sound", f"Remove “{sound['name']}”?\n\nThe player's copy of it is deleted. "
                                   "Your own file stays.", default="no", parent=win):
            return False
        self.plugin.line.forget(sound)
        self.plugin.sounds.remove(sound)
        self.fill()
        return True

    def _volume(self, value):
        self.plugin.settings["volume"] = self.plugin.output.volume = round(float(value), 2)

    def _random(self):
        if self.plugin.sounds.within(self.group) and self.plugin.play_random(self.group) is None \
                and self.plugin.sounds.pick(self.group) is None:
            self.api.flash("These sounds are never picked: see their settings")

    # ------------------------------------------------------------ adding
    def _choose(self):
        paths = filedialog.askopenfilenames(parent=self.win, title="Add sounds", filetypes=[
            ("Sounds", " ".join("*" + e for e in EXTENSIONS)), ("All files", "*.*")])
        if paths:
            self.drop_files(list(paths))

    def drop_files(self, paths):
        """Add these files, and what's in these folders."""
        files = files_in(paths)
        if not files:
            self.status.configure(text="No sounds in there: it has to be " + ", ".join(e[1:] for e in EXTENSIONS))
            return
        start = not self._adding
        self._adding += files
        if start:
            self._done, self._same, self._wrong = 0, 0, []
            self.api.after(1, self._add_next)

    def _add_next(self):
        """One at a time, so the window goes on."""
        path, folder = self._adding.pop(0)
        sounds = self.plugin.sounds
        try:
            if sounds.add(path, self.group or sounds.add_group(folder)) is None:
                self._same += 1
            else:
                self._done += 1
        except SoundError as exc:
            self._wrong.append((path, str(exc)))
        if self._adding:
            self.status.configure(text=f"Adding sounds… {len(self._adding)} to go")
            self.api.after(1, self._add_next)
            return
        self.plugin.save()
        if self.plugin.window is not self:
            return
        self.fill()
        parts = [f"{self._done} sound{'s' * (self._done != 1)} added"]
        if self._same:
            parts.append(f"{self._same} {'was' if self._same == 1 else 'were'} there already")
        self.status.configure(text=" · ".join(parts))
        if self._wrong:
            lines = [f"{path.replace(chr(92), '/').rsplit('/', 1)[-1]}: {why}" for path, why in self._wrong[:8]]
            if len(self._wrong) > 8:
                lines.append(f"and {len(self._wrong) - 8} more")
            messagebox.showinfo("Add sounds", f"{len(self._wrong)} file{'s' * (len(self._wrong) != 1)} couldn't be added:\n\n"
                                + "\n".join(lines), parent=self.win)
