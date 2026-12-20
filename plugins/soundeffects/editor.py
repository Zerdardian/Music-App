"""The window to change one sound: its name, group and volume, how often it's picked, which part plays, what its alert in OBS
shows, and its own reward and command."""

import os
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import numpy as np
from PIL import Image, ImageTk

from .alert import BIGGEST, KINDS, NORMAL, RARE, ROLLED
from .channel import LONGEST_NAME, MOST_POINTS, command
from .output import RATE
from .settings import COOLDOWNS, RED, waiting
from .slider import Slider
from .sounds import OFTEN, SoundError, without_silence

WIDE, HIGH = 500, 70            # of the drawing of the sound
SHORTEST = 0.05                 # seconds that stay between the edges
SIZE = (900, 560)               # of the window
THUMB = 36                      # pixels of its picture


class SoundEditor:
    def __init__(self, plugin, window, sound):
        self.plugin, self.window, self.sound = plugin, window, sound
        self.length = sound["length"] or 1
        self.start, self.end = sound["start"], sound["end"] or self.length
        self._peaks = None
        self._edge = None               # "start" or "end", while it's dragged
        self._voice = None
        api, colors = plugin.api, plugin.api.colors()
        self.colors = colors
        win = self.win = api.open_window("Sound effect", "%dx%d" % SIZE)
        win.withdraw()
        win.resizable(False, False)
        parent = api.root
        win.transient(parent)
        whole = ttk.Frame(win, padding=(24, 18, 24, 18))
        whole.pack(fill="both", expand=True)
        buttons = ttk.Frame(whole)
        buttons.pack(side="bottom", fill="x")
        right = ttk.Frame(whole, width=310)
        right.pack(side="right", fill="y")
        right.pack_propagate(False)
        page = ttk.Frame(whole, width=WIDE)
        page.pack(side="left", fill="y")

        top = ttk.Frame(page)
        top.pack(fill="x")
        self.listen_btn = ttk.Button(top, text="▶  Listen", width=10, takefocus=0, command=self._listen)
        self.listen_btn.pack(side="left")
        ttk.Button(top, text="Cut off silence", takefocus=0, command=self._no_silence).pack(side="left", padx=8)
        self.time = ttk.Label(top, style="Muted.TLabel")
        self.time.pack(side="right")
        self.canvas = tk.Canvas(page, width=WIDE, height=HIGH, bg=colors["PANEL"], highlightthickness=0)
        self.canvas.pack(pady=(10, 0))
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.canvas.bind("<ButtonRelease-1>", lambda e: setattr(self, "_edge", None))
        self.canvas.bind("<Motion>", lambda e: self.canvas.configure(
            cursor="sb_h_double_arrow" if self._near(e.x) else ""))
        self.hint = ttk.Label(page, style="Muted.TLabel", text="Drag the edges to choose the part that plays. Your file "
                              "doesn't change.")
        self.hint.pack(anchor="w", pady=(6, 14))

        self.name = self._entry(self._row(page, "Name"), 30, sound["name"])
        self.name.pack(side="right", ipady=3)
        self.groups = [""] + [g["name"] for g in plugin.sounds.groups]
        self.group = ttk.Combobox(self._row(page, "Group"), state="readonly", width=32,
                                  values=["No group"] + self.groups[1:])
        self.group.current(self.groups.index(sound["group"]) if sound["group"] in self.groups else 0)
        self.group.pack(side="right")
        row = self._row(page, "Volume")
        self.percent = ttk.Label(row, style="Muted.TLabel", width=6, anchor="e")
        self.percent.pack(side="right")
        self.volume = Slider(row, api, 2, sound["volume"], self._show_volume, lambda: None, 212)
        self.volume.pack(side="right")
        self._show_volume()
        self.often = ttk.Combobox(self._row(page, "When a random one is picked"), state="readonly", width=32,
                                  values=[name for name, _ in OFTEN.values()])
        self.often.current(list(OFTEN).index(sound["often"]))
        self.often.pack(side="right")
        ttk.Label(page, style="Muted.TLabel", text="Sometimes: 3 times less than often. Rare: about 1 in 50. Never: only if "
                  "you choose it yourself.", wraplength=WIDE, justify="left").pack(anchor="w")

        self._alert(page)
        self._points(right)
        self._more(right)
        ttk.Button(buttons, text="Remove…", command=self._remove).pack(side="left")
        ttk.Button(buttons, text="Save", style="Accent.TButton", command=self._save).pack(side="right")
        ttk.Button(buttons, text="Cancel", command=self.close).pack(side="right", padx=8)
        self.wrong = ttk.Label(buttons, foreground=RED, wraplength=520, justify="left")
        self.wrong.pack(side="left", padx=14)
        win.bind("<Return>", lambda e: self._save())
        win.bind("<Escape>", lambda e: self.close())
        win.protocol("WM_DELETE_WINDOW", self.close)
        for box in (self.group, self.often, self.cooldown):
            box.bind("<<ComboboxSelected>>", lambda e: e.widget.selection_clear())

        try:
            self._peaks = self._drawing(plugin.sounds.whole(sound))
        except SoundError as exc:
            self.hint.configure(text=f"This sound doesn't play: {exc}. Remove it, and add it again.")
            self.listen_btn.state(["disabled"])
        self._draw()
        win.update_idletasks()
        win.geometry(f"+{max(0, parent.winfo_rootx() + (parent.winfo_width() - SIZE[0]) // 2)}"
                     f"+{max(0, parent.winfo_rooty() + (parent.winfo_height() - SIZE[1]) // 3)}")
        win.deiconify()
        win.grab_set()
        self.name.focus_set()
        self.name.select_range(0, "end")

    @staticmethod
    def _row(page, text):
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(0, 8))
        ttk.Label(row, text=text).pack(side="left")
        return row

    def _entry(self, parent, width, text):
        colors = self.colors
        entry = tk.Entry(parent, width=width, bg=colors["PANEL"], fg=colors["FG"], insertbackground=colors["FG"], relief="flat",
                         font=("Segoe UI", 11), highlightthickness=1, highlightbackground=colors["TRACK_BG"],
                         highlightcolor=colors["ACCENT"], disabledbackground=colors["BG"], disabledforeground=colors["MUTED"])
        entry.insert(0, text)
        return entry

    # ------------------------------------------------------------ on stream
    @staticmethod
    def _head(page, text, top=14):
        ttk.Label(page, text=text, style="Section.TLabel").pack(anchor="w", pady=(top, 6))

    def _alert(self, page):
        """The picture and the text in OBS."""
        sound = self.sound
        self._head(page, "THE ALERT IN OBS")
        row = self._row(page, "Picture")
        self._picture = os.path.join(self.plugin.api.data_dir, sound["picture"]) if sound.get("picture") else ""
        self.no_picture = ttk.Button(row, text="None", takefocus=0, command=lambda: self._use_picture(""))
        self.no_picture.pack(side="right")
        ttk.Button(row, text="Choose…", takefocus=0, command=self._choose_picture).pack(side="right", padx=6)
        self.thumb = tk.Label(row, bg=self.colors["BG"], fg=self.colors["MUTED"], text="The sign ♪", font=("Segoe UI", 9))
        self.thumb.pack(side="right", padx=6)
        self._use_picture(self._picture)
        row = self._row(page, "Text under the name")
        self.text = self._entry(row, 30, sound.get("text", ""))
        self.text.pack(side="right", ipady=3)
        ttk.Label(page, style="Muted.TLabel", wraplength=WIDE, justify="left",
                  text=f"{{user}} is the viewer. Empty: “{NORMAL}”, “{ROLLED}” or “{RARE}”.").pack(anchor="w")

    def _choose_picture(self):
        path = filedialog.askopenfilename(parent=self.win, title="Picture for the alert", filetypes=[
            ("Pictures, also moving ones", " ".join("*" + kind for kind in KINDS))])
        if path:
            self._use_picture(path)

    def _use_picture(self, path):
        """Show it; it's kept with Save."""
        self._thumb = None
        if path:
            try:
                if os.path.splitext(path)[1].lower() not in KINDS or os.path.getsize(path) > BIGGEST:
                    raise ValueError
                with Image.open(path) as image:
                    image = image.convert("RGBA")
                    image.thumbnail((THUMB, THUMB))
                self._thumb = ImageTk.PhotoImage(image, master=self.win)
            except Exception:           # (not a picture, or a broken one)
                if path != self._picture:
                    messagebox.showinfo("Picture", "This picture can't be used. It has to be a PNG, JPG, GIF or WebP of 8 MB at "
                                        "most.", parent=self.win)
                    path = self._picture
                    self._use_picture(path)
                    return
                path = ""
        self._picture = path
        self.thumb.configure(image=self._thumb or "", text="" if self._thumb else "The sign ♪")
        self.no_picture.state(["!disabled" if path else "disabled"])

    def _points(self, page):
        """A reward that plays this one."""
        channel, sound = self.plugin.channel, self.sound
        self.reward = channel.of(sound)
        now = self.reward or {"on": False, "title": sound["name"], "cost": 300, "cooldown": 60}
        self._head(page, "CHANNEL POINTS", top=0)
        self.own = tk.BooleanVar(self.win, now["on"])
        ttk.Checkbutton(page, text="Its own reward on my channel", variable=self.own, takefocus=0,
                        command=self._turn_reward).pack(anchor="w", pady=(0, 8))
        self.title = self._entry(self._row(page, "Name"), 22, now["title"])
        self.cost = self._entry(self._row(page, "Points"), 22, str(now["cost"]))
        for entry in (self.title, self.cost):
            entry.pack(side="right", ipady=3)
        self._named = not self.reward           # does its name follow that of the sound?
        self.title.bind("<Key>", lambda e: setattr(self, "_named", False))
        self.name.bind("<KeyRelease>", lambda e: self._follow())
        self.seconds = sorted({*COOLDOWNS, now["cooldown"]})
        self.cooldown = ttk.Combobox(self._row(page, "Cooldown"), state="readonly", width=24, values=[waiting(s) for s in self.seconds])
        self.cooldown.current(self.seconds.index(now["cooldown"]))
        self.cooldown.pack(side="right")
        need, text = channel.status()
        ttk.Label(page, style="Muted.TLabel", wraplength=305, justify="left",
                  text=text if need else "All your rewards are in Settings › Sound effects › Channel points.").pack(anchor="w")
        self._turn_reward()

    def _turn_reward(self):
        on = self.own.get()
        for entry in (self.title, self.cost):
            entry.configure(state="normal" if on else "disabled")
        self.cooldown.configure(state="readonly" if on else "disabled")

    def _follow(self):
        if self._named:
            state = self.title["state"]
            self.title.configure(state="normal")
            self.title.delete(0, "end")
            self.title.insert(0, self.name.get()[:LONGEST_NAME])
            self.title.configure(state=state)

    def _more(self, page):
        self._head(page, "ALSO PLAY IT", top=22)
        self.word = self._entry(self._row(page, "With a command in chat"), 13, self.sound.get("command", ""))
        self.word.pack(side="right", ipady=3)
        ttk.Label(page, style="Muted.TLabel", wraplength=305, justify="left",
                  text="Such as !trombone. Empty: no command. Who can use it and how often is in Settings › Sound effects › Chat "
                       "commands.\n\nOn a Stream Deck: add the key Music Player › Sound Effect, and choose this one.").pack(anchor="w")

    def _show_volume(self, value=None):
        self.percent.configure(text=f"{round(self.volume.get() * 100)}%")

    # ------------------------------------------------------------ the drawing
    @staticmethod
    def _drawing(data):
        """How loud it is, for each bar of 5 pixels (from 0 to 1)."""
        bars = WIDE // 5
        loud = np.abs(data).max(axis=1)
        peaks = [float(part.max()) if len(part) else 0.0 for part in np.array_split(loud, bars)]
        return [p / max(0.05, max(peaks)) for p in peaks]

    def _x(self, seconds):
        return seconds / self.length * WIDE

    def _draw(self):
        c, colors = self.canvas, self.colors
        c.delete("all")
        first, last = self._x(self.start), self._x(self.end)
        for i, peak in enumerate(self._peaks or ()):
            x, half = i * 5 + 2, max(1, peak * (HIGH / 2 - 6))
            c.create_line(x, HIGH / 2 - half, x, HIGH / 2 + half, width=3,
                          fill=colors["ACCENT"] if first <= x <= last else colors["TRACK_BG"])
        for x in (max(1, first), min(WIDE - 2, last)):
            c.create_line(x, 0, x, HIGH, width=2, fill=colors["FG"])
            c.create_rectangle(x - 4, HIGH / 2 - 9, x + 4, HIGH / 2 + 9, fill=colors["FG"], outline="")
        self.time.configure(text=f"{self.end - self.start:.1f} of {self.length:.1f} seconds"
                            if self.start or self.end < self.length else f"{self.length:.1f} seconds")

    def _near(self, x):
        edges = {"start": abs(x - self._x(self.start)), "end": abs(x - self._x(self.end))}
        edge = min(edges, key=edges.get)
        return edge if edges[edge] <= 9 else None

    def _press(self, event):
        self._edge = self._near(event.x)

    def _drag(self, event):
        if self._edge is None:
            return
        at = max(0.0, min(self.length, event.x / WIDE * self.length))
        if self._edge == "start":
            self.start = max(0.0, min(at, self.end - SHORTEST))
        else:
            self.end = min(self.length, max(at, self.start + SHORTEST))
        self._draw()

    def _no_silence(self):
        if self._peaks is not None:
            data = self.plugin.sounds.whole(self.sound)
            self.start, self.end = without_silence(data)
            self.end = min(self.length, max(self.end, self.start + SHORTEST))
            self._draw()

    # ------------------------------------------------------------ the buttons
    def _values(self):
        return {"name": " ".join(self.name.get().split())[:60] or self.sound["name"],
                "group": self.groups[self.group.current()], "often": list(OFTEN)[self.often.current()],
                "volume": round(self.volume.get(), 2), "start": round(self.start, 3),
                "end": 0.0 if self.end >= self.length - 0.005 else round(self.end, 3)}

    def _listen(self):
        if self._voice is not None and not self._voice.over:
            self.plugin.line.stop()
            return
        self._voice = self.plugin.line.listen({**self.sound, **self._values()})
        if self._voice is not None:
            self.listen_btn.configure(text="■  Stop")
            self._watch()

    def _watch(self):
        if not self.win.winfo_exists():
            return
        if self._voice.over:
            self.listen_btn.configure(text="▶  Listen")
            self.canvas.delete("at")
            return
        x = self._x(self.start + self._voice.position)
        self.canvas.delete("at")
        self.canvas.create_line(x, 0, x, HIGH, fill=self.colors["FG"], tags="at")
        self.plugin.api.after(40, self._watch)

    def _save(self):
        channel, sound = self.plugin.channel, self.sound
        word = command(self.word.get())
        wrong = channel.command_problem(word, sound)
        own, before = self.own.get(), self.reward
        title = " ".join(self.title.get().split())[:LONGEST_NAME] or sound["name"][:LONGEST_NAME]
        digits = "".join(c for c in self.cost.get() if c in "0123456789")
        if not wrong and own and channel.taken(title, before["id"] if before else ""):
            wrong = f"There's another reward called “{title}”. Choose a different name."
        if not wrong and own and not digits.strip("0"):
            wrong = "How many points does its reward cost?"
        if not wrong:
            kept = os.path.join(self.plugin.api.data_dir, sound["picture"]) if sound.get("picture") else ""
            try:
                if self._picture != kept:
                    self.plugin.sounds.set_picture(sound, self._picture)
            except OSError as exc:
                wrong = f"The picture can't be copied: {exc.strerror or exc}"
        if wrong:
            self.wrong.configure(text=wrong)
            return
        sound.update(self._values(), command=word, text=" ".join(self.text.get().split())[:100])
        self.plugin.save()
        if own:
            values = {"on": True, "cost": min(int(digits[:9]), MOST_POINTS), "cooldown": self.seconds[self.cooldown.current()]}
            if before:
                channel.change(before, title=title, **values)
            else:
                channel.add(title=title, plays="sound:" + sound["id"], **values)
        elif before and before["on"]:
            channel.change(before, on=False)
        self.close()
        self.plugin.status_changed()
        if self.plugin.window is not None:
            self.plugin.window.fill()

    def _remove(self):
        if self.window.remove(self.sound, self.win):
            self.close()

    def close(self):
        if self._voice is not None and not self._voice.over:
            self.plugin.line.stop()
        self.win.destroy()
