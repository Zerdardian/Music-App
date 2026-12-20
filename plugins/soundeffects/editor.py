"""The window to change one sound: its name, group and volume, how often it's picked, and which part plays."""

import tkinter as tk
from tkinter import ttk

import numpy as np

from .output import RATE
from .slider import Slider
from .sounds import OFTEN, SoundError, without_silence

WIDE, HIGH = 500, 70            # of the drawing of the sound
SHORTEST = 0.05                 # seconds that stay between the edges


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
        win = self.win = api.open_window("Sound effect", "560x430")
        win.withdraw()
        win.resizable(False, False)
        parent = api.root
        win.transient(parent)
        page = ttk.Frame(win, padding=(24, 18, 24, 18))
        page.pack(fill="both", expand=True)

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

        self.name = tk.Entry(self._row(page, "Name"), width=30, bg=colors["PANEL"], fg=colors["FG"],
                             insertbackground=colors["FG"], relief="flat", font=("Segoe UI", 11), highlightthickness=1,
                             highlightbackground=colors["TRACK_BG"], highlightcolor=colors["ACCENT"])
        self.name.insert(0, sound["name"])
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

        buttons = ttk.Frame(page)
        buttons.pack(side="bottom", fill="x")
        ttk.Button(buttons, text="Remove…", command=self._remove).pack(side="left")
        ttk.Button(buttons, text="Save", style="Accent.TButton", command=self._save).pack(side="right")
        ttk.Button(buttons, text="Cancel", command=self.close).pack(side="right", padx=8)
        win.bind("<Return>", lambda e: self._save())
        win.bind("<Escape>", lambda e: self.close())
        win.protocol("WM_DELETE_WINDOW", self.close)
        for box in (self.group, self.often):
            box.bind("<<ComboboxSelected>>", lambda e: e.widget.selection_clear())

        try:
            self._peaks = self._drawing(plugin.sounds.whole(sound))
        except SoundError as exc:
            self.hint.configure(text=f"This sound doesn't play: {exc}. Remove it, and add it again.")
            self.listen_btn.state(["disabled"])
        self._draw()
        win.update_idletasks()
        win.geometry(f"+{max(0, parent.winfo_rootx() + (parent.winfo_width() - 560) // 2)}"
                     f"+{max(0, parent.winfo_rooty() + (parent.winfo_height() - 430) // 3)}")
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
        self.sound.update(self._values())
        self.plugin.save()
        self.close()
        if self.plugin.window is not None:
            self.plugin.window.fill()

    def _remove(self):
        if self.window.remove(self.sound, self.win):
            self.close()

    def close(self):
        if self._voice is not None and not self._voice.over:
            self.plugin.line.stop()
        self.win.destroy()
