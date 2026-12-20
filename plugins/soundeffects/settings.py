"""The page in Settings, under Plugins › Sound effects: the output, the music meanwhile, and the line."""

import os
import tkinter as tk
from tkinter import ttk

import numpy as np

from .output import RATE, devices
from .slider import Slider

WIDTH = 560                     # of longer texts
SAME = "The same as the music"
MUSIC = {"same": "Stays as it is", "70": "Goes a little softer, to 70%", "40": "Goes softer, to 40%",
         "15": "Goes very soft, to 15%", "pause": "Pauses"}
MORE = {"turn": "Waits for its turn", "together": "Plays at the same time", "replace": "Stops the one that plays"}
MOST = {n: str(n) for n in (3, 5, 10, 20, 50)}
LONGEST = {5: "5 seconds", 10: "10 seconds", 15: "15 seconds", 30: "30 seconds", 60: "1 minute", 0: "No limit"}


def tone():
    """Two short, soft notes, to hear where the sounds play."""
    def note(frequency, seconds):
        at = np.arange(int(seconds * RATE)) / RATE
        return 0.25 * np.sin(2 * np.pi * frequency * at) * np.minimum(1, at / 0.01) * np.exp(-at * 7)
    sound = np.concatenate([note(660, 0.18), note(880, 0.5)]).astype(np.float32)
    return np.stack([sound, sound], axis=1)


class SettingsPage:
    def __init__(self, plugin, host):
        self.plugin, self.win = plugin, host.win
        page = host.frames[0]
        self._head(page, "OUTPUT", first=True)
        self._note(page, "Give the sounds their own output, so you can set them apart from your music, in Wave Link or OBS "
                         "for example.")
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(8, 0))
        self.output = ttk.Combobox(row, state="readonly", width=48, postcommand=self._fill_outputs)
        self.output.pack(side="left")
        self.output.bind("<<ComboboxSelected>>", self._output_chosen)
        ttk.Button(row, text="Test", command=self._test).pack(side="left", padx=8)
        self.where = self._note(page, "")
        row = self._row(page, "Volume of all sounds", top=10)
        self.percent = ttk.Label(row, style="Muted.TLabel", width=6, anchor="e")
        self.percent.pack(side="right")
        self.volume = Slider(row, plugin.api, 1, plugin.settings["volume"], self._volume, plugin.save, 200)
        self.volume.pack(side="right")
        self._volume(plugin.settings["volume"])

        self._head(page, "MEANWHILE, THE MUSIC")
        self._choice(page, "music", "While a sound plays", MUSIC)
        self._head(page, "MORE THAN ONE")
        self._choice(page, "more", "A new one while a sound plays", MORE)
        self._choice(page, "most", "Most sounds that can wait", MOST)
        self._choice(page, "longest", "Longest sound (longer ones fade out)", LONGEST)
        self._head(page, "YOUR SOUNDS")
        self.breaks = tk.BooleanVar(self.win, plugin.settings["break"])
        ttk.Checkbutton(page, text="Stop the sounds when I start a “Break…”", variable=self.breaks, takefocus=0,
                        command=lambda: plugin.change(**{"break": self.breaks.get()})).pack(anchor="w")
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(12, 0))
        ttk.Button(row, text="Open my sounds", style="Accent.TButton", command=self._open).pack(side="left")
        ttk.Button(row, text="Open their folder", command=lambda: os.startfile(plugin.api.data_dir)).pack(
            side="left", padx=8)
        self._fill_outputs()
        self._show_where()

    def closed(self):
        self.plugin.page = None

    # ------------------------------------------------------------ parts
    @staticmethod
    def _head(page, text, first=False):
        ttk.Label(page, text=text, style="Section.TLabel").pack(anchor="w", pady=(0 if first else 18, 6))

    @staticmethod
    def _note(page, text):
        label = ttk.Label(page, text=text, style="Muted.TLabel", wraplength=WIDTH, justify="left")
        label.pack(anchor="w")
        return label

    @staticmethod
    def _row(page, text, top=0):
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(top, 8))
        ttk.Label(row, text=text).pack(side="left")
        return row

    def _choice(self, page, setting, label, choices):
        box = ttk.Combobox(self._row(page, label), state="readonly", width=32, values=list(choices.values()))
        now = self.plugin.settings[setting]
        box.set(choices.get(now, now))
        box.pack(side="right")

        def chosen(event):
            self.plugin.change(**{setting: list(choices)[box.current()]})
            box.selection_clear()
        box.bind("<<ComboboxSelected>>", chosen)

    # ------------------------------------------------------------ the output
    def _fill_outputs(self):
        now = self.plugin.settings["output"]
        self.names = [""] + devices()
        if now not in self.names:
            self.names.append(now)
        self.output.configure(values=[SAME] + [n if n != now or n in devices() else f"{n} (not there now)"
                                               for n in self.names[1:]])
        self.output.current(self.names.index(now))

    def _output_chosen(self, event):
        self.output.selection_clear()
        self.plugin.line.stop()
        self.plugin.change(output=self.names[self.output.current()])
        self._show_where()

    def _show_where(self):
        self.where.configure(text="Not there now: the sounds play where the music does, until it's back."
                             if self.plugin.settings["output"] and self.plugin.settings["output"] not in devices() else "")

    def _test(self):
        api, settings = self.plugin.api, self.plugin.settings
        self.plugin.output.play(tone(), 1, 0, settings["output"] or api.output, api.output)
        self._show_where()

    def _volume(self, value):
        self.plugin.settings["volume"] = self.plugin.output.volume = round(float(value), 2)
        self.percent.configure(text=f"{round(float(value) * 100)}%")

    def _open(self):
        self.plugin.api.open_tool()
        self.plugin.api.root.lift()
