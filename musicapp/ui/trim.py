"""Trim a song (right-click › Trim…): where it starts and stops, and a part in the middle to skip. The file stays
as it is (see core/trims.py). Also for more songs at once: the same start and end for all."""

import tkinter as tk
from tkinter import ttk

import numpy as np

from ..core import trims
from ..core.trims import CUT_FADE, SHORTEST, clock, parse_time
from . import fonts

WIDTH, HEIGHT = 760, 130
CLIP = 6.0          # seconds of ▶ From the start, ▶ Around the end


class TrimEditor:
    def __init__(self, app, path, then=None, suggest=None):
        """then: songs to open after this one (the library check-up's “Trim them…”); suggest: "end" or "start", to
        put the marks on the silence there already."""
        self.app, self.path, self.then, self.suggest = app, path, list(then or []), suggest
        self.suggest_next = suggest
        c = self.colors = app._palette
        m = app.meta[path]
        self.length = m.get("length") or 0
        self.sound = None               # (rate, int16 frames × channels) once the helper has decoded it
        self.db = None                  # its loudness per piece (see trims.levels)
        self.peaks = None
        self._drag = None
        old = app.trims.get(path) or {}
        cut = app.trims.cut(path, self.length)
        self.start = tk.DoubleVar(value=cut[0] if cut else 0.0)
        self.end = tk.DoubleVar(value=cut[1] if cut else self.length)
        skip = cut[2] if cut else None
        self.skip = [tk.DoubleVar(value=skip[0] if skip else 0.0), tk.DoubleVar(value=skip[1] if skip else 0.0)]
        self.skipping = tk.BooleanVar(value=bool(skip))
        self.fade = tk.BooleanVar(value=old.get("fade", True))

        win = self.win = tk.Toplevel(app.root, bg=c["BG"])
        win.withdraw()
        win.title(f"Trim · {m.get('title', '')}")
        win.resizable(False, False)
        win.transient(app.root)
        win.bind("<Escape>", lambda e: self.close())
        win.protocol("WM_DELETE_WINDOW", self.close)
        page = ttk.Frame(win, padding=(22, 16, 22, 16))
        page.pack(fill="both", expand=True)
        top = ttk.Frame(page)
        top.pack(fill="x")
        ttk.Label(top, text=m.get("title", ""), font=("Segoe UI Semibold", 14)).pack(side="left")
        self.about = ttk.Label(top, text="", style="Muted.TLabel")
        self.about.pack(side="left", padx=(10, 0), pady=(4, 0))
        if self.then:
            ttk.Label(top, text=f"{len(self.then)} more after this one", style="Muted.TLabel",
                      font=fonts.SMALL).pack(side="right", pady=(4, 0))
        self.canvas = tk.Canvas(page, width=WIDTH, height=HEIGHT, bg=c["PANEL"], highlightthickness=0,
                                cursor="sb_h_double_arrow")
        self.canvas.pack(pady=(10, 2))
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._move)
        self.canvas.bind("<ButtonRelease-1>", lambda e: setattr(self, "_drag", None))
        ends = ttk.Frame(page)
        ends.pack(fill="x")
        ttk.Label(ends, text="0:00", style="Muted.TLabel", font=fonts.SMALL).pack(side="left")
        ttk.Label(ends, text=clock(self.length, 0), style="Muted.TLabel", font=fonts.SMALL).pack(side="right")

        row = ttk.Frame(page)
        row.pack(fill="x", pady=(12, 0))
        self.fields = {}
        for name, var, text, command in (("start", self.start, "After the talking", self.after_talking),
                                         ("end", self.end, "Where the silence starts", self.silence_starts)):
            ttk.Label(row, text="Starts at" if name == "start" else "Stops at", style="Muted.TLabel").pack(
                side="left", padx=(0 if name == "start" else 30, 8))
            field = self.fields[name] = ttk.Entry(row, width=9, font=fonts.LIST)
            field.pack(side="left")
            field.bind("<Return>", lambda e, n=name: self._typed(n))
            field.bind("<FocusOut>", lambda e, n=name: self._typed(n))
            button = ttk.Button(row, text=text, command=command)
            button.pack(side="left", padx=(8, 0))
            self.fields[name + "_button"] = button

        self.skip_row = ttk.Frame(page)
        self.skip_row.pack(fill="x", pady=(10, 0))
        self.skip_btn = ttk.Button(self.skip_row, text="＋ Skip a part in the middle…", command=self.add_skip)
        self.skip_hint = ttk.Label(self.skip_row, text="a third pair of marks; the part between them is skipped",
                                   style="Muted.TLabel", font=fonts.SMALL)
        self.skip_text = ttk.Label(self.skip_row, text="")
        self.skip_remove = ttk.Button(self.skip_row, text="Don't skip", command=self.remove_skip)

        listen = ttk.Frame(page)
        listen.pack(fill="x", pady=(12, 0))
        ttk.Button(listen, text="▶ From the start", command=lambda: self.listen("start")).pack(side="left")
        ttk.Button(listen, text="▶ Around the end", command=lambda: self.listen("end")).pack(side="left", padx=8)
        self.skip_listen = ttk.Button(listen, text="▶ Around the skip", command=lambda: self.listen("skip"))
        ttk.Checkbutton(listen, text="Fade in and out at the cuts", variable=self.fade).pack(side="right")

        tk.Frame(page, bg=c["TRACK_BG"], height=1).pack(fill="x", pady=(14, 12))
        bottom = ttk.Frame(page)
        bottom.pack(fill="x")
        ttk.Button(bottom, text="Back to the whole song", command=self.whole).pack(side="left")
        ttk.Button(bottom, text="Save", style="Accent.TButton", command=self.save).pack(side="right")
        ttk.Button(bottom, text="Cancel", command=self.close).pack(side="right", padx=8)
        for var in (self.start, self.end, *self.skip):
            var.trace_add("write", lambda *a: self._draw())
        self._show_skip()
        self._draw()

        if app._loop_pcm is not None and app._loop_pcm[0] == path:
            self.got_sound(app._loop_pcm[1], app._loop_pcm[2])
        else:
            app.analyzer.whole(path, app.player.audio_format)
        win.update_idletasks()
        root = app.root
        win.geometry(f"+{max(0, root.winfo_rootx() + (root.winfo_width() - win.winfo_reqwidth()) // 2)}"
                     f"+{max(0, root.winfo_rooty() + max(0, root.winfo_height() - win.winfo_reqheight()) // 4)}")
        win.deiconify()
        win.focus_set()

    # ------------------------------------------------------------ the sound
    def got_sound(self, fmt, pcm):
        if pcm is None:
            return
        rate, _size, channels = fmt
        frames = np.frombuffer(pcm, dtype=np.int16)
        frames = frames[:len(frames) // channels * channels].reshape(-1, channels)
        self.sound = (rate, frames)
        mono = frames.astype(np.float32).mean(axis=1) / 32768.0
        self.db = trims.levels(np, mono, rate)
        peaks = np.abs(mono)
        parts = np.array_split(peaks, WIDTH) if len(peaks) >= WIDTH else [peaks]
        peaks = np.array([p.max() if len(p) else 0 for p in parts])
        self.peaks = peaks / (peaks.max() or 1)
        if not self.length:
            self.length = len(frames) / rate
        if self.suggest == "end":
            self.silence_starts()
        elif self.suggest == "start":
            self.after_talking()
        self.suggest = None
        self._draw()

    def after_talking(self):
        if self.db is None:
            return
        self.start.set(min(trims.after_talking(np, self.db) or trims.silence(np, self.db)["lead"],
                           max(0.0, self.end.get() - SHORTEST)))

    def silence_starts(self):
        if self.db is None:
            return
        found = trims.where_silence_starts(np, self.db)
        if found is not None and found > self.start.get() + SHORTEST:
            self.end.set(found)

    # ------------------------------------------------------------ the picture
    def _x(self, seconds):
        return 0 if not self.length else seconds / self.length * WIDTH

    def _plays(self, seconds):
        if not self.start.get() <= seconds <= self.end.get():
            return False
        return not (self.skipping.get() and self.skip[0].get() < seconds < self.skip[1].get())

    def _draw(self):
        c, canvas = self.colors, self.canvas
        canvas.delete("all")
        start, end = self.start.get(), self.end.get()
        canvas.create_rectangle(self._x(start), 0, self._x(end), HEIGHT, fill=c["TRACK_BG"], width=0)
        if self.skipping.get():
            canvas.create_rectangle(self._x(self.skip[0].get()), 0, self._x(self.skip[1].get()), HEIGHT,
                                    fill=c["PANEL"], width=0)
        if self.peaks is not None:
            middle = HEIGHT / 2
            for x, peak in enumerate(self.peaks):
                h = max(1, peak * (middle - 6))
                color = c["ACCENT"] if self._plays(x / WIDTH * self.length) else c["MUTED"]
                canvas.create_line(x, middle - h, x, middle + h, fill=color)
        else:
            canvas.create_text(WIDTH / 2, HEIGHT / 2, text="Reading the song…", fill=c["MUTED"], font=fonts.SMALL)
        marks = [(start, "Starts " + clock(start), False), (end, "Stops " + clock(end), False)]
        if self.skipping.get():         # (the skip's labels away from each other: left of its first mark)
            marks += [(self.skip[0].get(), "Skip " + clock(self.skip[0].get()), True),
                      (self.skip[1].get(), "to " + clock(self.skip[1].get()), False)]
        for seconds, text, left in marks:
            x = self._x(seconds)
            canvas.create_line(x, 0, x, HEIGHT, fill=c["FG"], width=2)
            canvas.create_polygon(x - 6, 0, x + 6, 0, x, 9, fill=c["FG"])
            anchor = "ne" if (left and x > 90) or x > WIDTH - 90 else "nw"
            canvas.create_text(x + (-5 if anchor == "ne" else 5), 10, text=text, anchor=anchor, fill=c["FG"],
                               font=fonts.SMALL)
        for name, var in (("start", self.start), ("end", self.end)):
            field = self.fields[name]
            if self.win.focus_get() is not field:
                field.delete(0, "end")
                field.insert(0, clock(var.get()))
        plays = end - start - (self.skip[1].get() - self.skip[0].get() if self.skipping.get() else 0)
        artist = self.app.meta[self.path].get("artist", "")
        self.about.configure(text=(f"{artist} · " if artist else "") + f"{clock(self.length, 0)} → plays {clock(plays, 0)}")
        if self.skipping.get():
            self.skip_text.configure(text=f"Skips {clock(self.skip[0].get())} → {clock(self.skip[1].get())}")

    def _vars(self):
        out = [self.start, self.end]
        if self.skipping.get():
            out += self.skip
        return out

    def _press(self, event):
        self._drag = min(self._vars(), key=lambda v: abs(event.x - self._x(v.get())))
        self._move(event)

    def _move(self, event):
        if self._drag is None or not self.length:
            return
        self.set(self._drag, event.x / WIDTH * self.length)

    def set(self, var, seconds):
        """Move a mark, keeping them in order (start < skip < end)."""
        seconds = max(0.0, min(self.length, seconds))
        start, end = self.start.get(), self.end.get()
        if var is self.start:
            seconds = min(seconds, end - SHORTEST)
        elif var is self.end:
            seconds = max(seconds, start + SHORTEST)
        elif var is self.skip[0]:
            seconds = max(start + 0.5, min(seconds, self.skip[1].get() - 0.5))
        else:
            seconds = min(end - 0.5, max(seconds, self.skip[0].get() + 0.5))
        var.set(round(seconds, 2))

    def _typed(self, name):
        var = self.start if name == "start" else self.end
        seconds = parse_time(self.fields[name].get())
        if seconds is not None:
            self.set(var, seconds)
        self.win.focus_set()
        self._draw()

    # ------------------------------------------------------------ skipping
    def add_skip(self):
        start, end = self.start.get(), self.end.get()
        middle = (start + end) / 2
        self.skip[0].set(round(max(start + 0.5, middle - 10), 2))
        self.skip[1].set(round(min(end - 0.5, middle + 10), 2))
        self.skipping.set(True)
        self._show_skip()
        self._draw()

    def remove_skip(self):
        self.skipping.set(False)
        self._show_skip()
        self._draw()

    def _show_skip(self):
        for widget in (self.skip_btn, self.skip_hint, self.skip_text, self.skip_remove, self.skip_listen):
            widget.pack_forget()
        if self.skipping.get():
            self.skip_text.pack(side="left")
            self.skip_remove.pack(side="left", padx=8)
            self.skip_listen.pack(side="left")
        else:
            self.skip_btn.pack(side="left")
            self.skip_hint.pack(side="left", padx=8)

    # ------------------------------------------------------------ listening
    def clip(self, where):
        """The sound around a cut, as it will play (bytes), with the fades."""
        if self.sound is None:
            return None
        rate, frames = self.sound
        at = lambda s: int(round(s * rate))
        fade = int(CUT_FADE * rate) if self.fade.get() else 0
        if where == "start":
            start = self.start.get()
            piece = frames[at(start):at(min(self.end.get(), start + CLIP))].astype(np.float32)
            if fade and start > 0:
                piece[:fade] *= np.linspace(0, 1, min(fade, len(piece)))[:, None]
        elif where == "end":
            end = self.end.get()
            piece = frames[at(max(self.start.get(), end - CLIP)):at(end)].astype(np.float32)
            if fade and end < self.length - 0.05:
                n = min(fade, len(piece))
                piece[len(piece) - n:] *= np.linspace(1, 0, n)[:, None]
        else:
            a, b = self.skip[0].get(), self.skip[1].get()
            before = frames[at(max(self.start.get(), a - CLIP / 2)):at(a)].astype(np.float32)
            after = frames[at(b):at(min(self.end.get(), b + CLIP / 2))].astype(np.float32)
            if fade:
                n = min(fade, len(before))
                before[len(before) - n:] *= np.linspace(1, 0, n)[:, None]
                n = min(fade, len(after))
                after[:n] *= np.linspace(0, 1, n)[:, None]
            piece = np.concatenate((before, after))
        return np.clip(piece, -32768, 32767).astype(np.int16).tobytes()

    def listen(self, where):
        clip = self.clip(where)
        if clip is not None:
            self.app.player.play_clip(clip)

    # ------------------------------------------------------------ done
    def save(self):
        skip = (self.skip[0].get(), self.skip[1].get()) if self.skipping.get() else None
        self.app.trims.put(self.path, self.start.get(), self.end.get(), skip, self.fade.get(), self.length)
        self.app.trim_changed(self.path)
        self.close(go_on=True)

    def whole(self):
        self.app.trims.clear(self.path)
        self.app.trim_changed(self.path)
        self.close(go_on=True)

    def close(self, go_on=False):
        self.app.player.stop_clip()
        self.app.trim_editor = None
        self.win.destroy()
        if go_on and self.then:                 # (Trim them…: the next one)
            self.app.open_trim([self.then[0]], then=self.then[1:], suggest=self.suggest_next)


class TrimMany:
    """Right-click › Trim… on more songs: the same start and end for all (such as a 2-second click on a whole album)."""

    def __init__(self, app, paths):
        self.app, self.paths = app, list(paths)
        c = app._palette
        win = self.win = tk.Toplevel(app.root, bg=c["BG"])
        win.withdraw()
        win.title(f"Trim {len(self.paths)} songs")
        win.resizable(False, False)
        win.transient(app.root)
        win.bind("<Escape>", lambda e: self.close())
        win.protocol("WM_DELETE_WINDOW", self.close)
        page = ttk.Frame(win, padding=(22, 16, 22, 16))
        page.pack(fill="both", expand=True)
        ttk.Label(page, text=f"Trim {len(self.paths)} songs", font=("Segoe UI Semibold", 13)).pack(anchor="w")
        ttk.Label(page, text="The same for each of them. The files stay as they are.", style="Muted.TLabel",
                  font=fonts.SMALL).pack(anchor="w", pady=(2, 10))
        self.fields = {}
        for name, text in (("start", "Start later by"), ("end", "Stop earlier by")):
            row = ttk.Frame(page)
            row.pack(fill="x", pady=3)
            ttk.Label(row, text=text, width=16).pack(side="left")
            field = self.fields[name] = ttk.Entry(row, width=8, font=fonts.LIST)
            field.insert(0, "0")
            field.pack(side="left")
            ttk.Label(row, text="seconds", style="Muted.TLabel").pack(side="left", padx=6)
        self.fade = tk.BooleanVar(win, True)
        ttk.Checkbutton(page, text="Fade in and out at the cuts", variable=self.fade).pack(anchor="w", pady=(8, 0))
        bottom = ttk.Frame(page)
        bottom.pack(fill="x", pady=(16, 0))
        ttk.Button(bottom, text="Back to the whole songs", command=self.whole).pack(side="left")
        ttk.Button(bottom, text="Save", style="Accent.TButton", command=self.save).pack(side="right")
        ttk.Button(bottom, text="Cancel", command=self.close).pack(side="right", padx=8)
        win.update_idletasks()
        root = app.root
        win.geometry(f"+{max(0, root.winfo_rootx() + (root.winfo_width() - win.winfo_reqwidth()) // 2)}"
                     f"+{max(0, root.winfo_rooty() + max(0, root.winfo_height() - win.winfo_reqheight()) // 3)}")
        win.deiconify()
        win.focus_set()

    def save(self):
        later = parse_time(self.fields["start"].get()) or 0.0
        earlier = parse_time(self.fields["end"].get()) or 0.0
        for path in self.paths:
            length = self.app.meta.get(path, {}).get("length") or 0
            if not length or length - later - earlier < SHORTEST:
                continue
            self.app.trims.put(path, later, length - earlier if earlier else None, None, self.fade.get(), length)
            self.app.trim_changed(path)
        self.close()

    def whole(self):
        for path in self.paths:
            self.app.trims.clear(path)
            self.app.trim_changed(path)
        self.close()

    def close(self):
        self.app.trim_editor = None
        self.win.destroy()
