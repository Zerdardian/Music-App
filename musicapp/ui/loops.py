"""The loop editor (right-click a song › The loop…, or ∞ › The loop of this song…): where the endless loop of a song is
(see core/loops.py), for when what was found is wrong. Drag the two marks on the waveform, step 10 ms, listen to the
jump, pick one of the other loops found, Listen again (more thorough), or say there's no loop in this song. Saved in data/library/loops.json: the
file itself never changes."""

import tkinter as tk
from tkinter import ttk

import numpy as np

from . import fonts

WIDTH, HEIGHT = 640, 110
STEP = 0.01             # seconds: ◀ 10 ms / 10 ms ▶
BEFORE, AFTER = 4.0, 3.0  # Listen to the jump: this long before the end, then this long from the start
HOW = {"tags": "From the loop tags in the file", "own": "Set by you", "found": "Found by listening"}


def clock(seconds, places=2):
    seconds = max(0.0, seconds)
    if not places:
        seconds = round(seconds)
    return f"{int(seconds // 60)}:{seconds % 60:0{3 + places if places else 2}.{places}f}"


class LoopEditor:
    def __init__(self, app, path):
        self.app, self.path = app, path
        c = self.colors = app._palette
        m = app.meta[path]
        self.length = m.get("length") or 0
        self.sound = None               # (rate, int16 frames × channels) once the helper has decoded it
        self.peaks = None
        self._drag = None
        win = self.win = tk.Toplevel(app.root, bg=c["BG"])
        win.withdraw()
        win.title(f"The loop · {m.get('title', '')}")
        win.resizable(False, False)
        win.transient(app.root)
        win.bind("<Escape>", lambda e: self.close())
        win.protocol("WM_DELETE_WINDOW", self.close)
        page = ttk.Frame(win, padding=(22, 16, 22, 16))
        page.pack(fill="both", expand=True)
        ttk.Label(page, text=m.get("title", ""), font=("Segoe UI Semibold", 14)).pack(anchor="w")
        about = " · ".join(x for x in (m.get("album") or m.get("artist"), clock(self.length, 0) if self.length else "") if x)
        ttk.Label(page, text=about, style="Muted.TLabel").pack(anchor="w")
        self.how = ttk.Label(page, text="", style="Accent.TLabel", font=fonts.LIST_BOLD)
        self.how.pack(anchor="w", pady=(8, 2))
        top = ttk.Frame(page)
        top.pack(fill="x")
        self.start_label = ttk.Label(top, text="")
        self.start_label.pack(side="left")
        self.end_label = ttk.Label(top, text="")
        self.end_label.pack(side="right")
        self.canvas = tk.Canvas(page, width=WIDTH, height=HEIGHT, bg=c["PANEL"], highlightthickness=0, cursor="sb_h_double_arrow")
        self.canvas.pack(pady=(4, 2))
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._move)
        self.canvas.bind("<ButtonRelease-1>", lambda e: setattr(self, "_drag", None))
        ends = ttk.Frame(page)
        ends.pack(fill="x")
        ttk.Label(ends, text="0:00", style="Muted.TLabel", font=fonts.SMALL).pack(side="left")
        ttk.Label(ends, text=clock(self.length, 0), style="Muted.TLabel", font=fonts.SMALL).pack(side="right")

        self.start, self.end = tk.DoubleVar(win, 0.0), tk.DoubleVar(win, self.length)
        steps = ttk.Frame(page)
        steps.pack(fill="x", pady=(10, 0))
        self.fields = {}
        for column, (name, var) in enumerate((("Start", self.start), ("End", self.end))):
            box = ttk.Frame(steps)
            box.grid(row=0, column=column, sticky="w", padx=(0, 30))
            ttk.Label(box, text=name, font=fonts.LIST_BOLD, width=6).pack(side="left")
            ttk.Button(box, text="◀ 10 ms", width=8, command=lambda v=var: self._step(v, -STEP)).pack(side="left")
            field = ttk.Label(box, text="", width=10, anchor="center", font=("Consolas", 11))
            field.pack(side="left", padx=4)
            self.fields[name] = field
            ttk.Button(box, text="10 ms ▶", width=8, command=lambda v=var: self._step(v, STEP)).pack(side="left")
        listen = ttk.Frame(page)
        listen.pack(fill="x", pady=(10, 0))
        self.listen_btn = ttk.Button(listen, text="▶ Listen to the jump", command=self.listen)
        self.listen_btn.pack(side="left")
        ttk.Label(listen, text=f"plays the last {BEFORE:g} seconds, then jumps back to the start", style="Muted.TLabel",
                  font=fonts.SMALL).pack(side="left", padx=10)
        self.again_btn = ttk.Button(listen, text="Listen again", command=lambda: app.listen_again(path))
        self.again_btn.pack(side="right")
        self._again_wait = False
        bottom = ttk.Frame(page)
        bottom.pack(fill="x", pady=(16, 0))
        self.others_btn = ttk.Button(bottom, text="Other loops found ▾", command=self._others)
        self._others_menu = None
        self.others_btn.pack(side="left")
        ttk.Button(bottom, text="No loop in this song", command=self.no_loop).pack(side="left", padx=8)
        ttk.Button(bottom, text="Save", style="Accent.TButton", command=self.save).pack(side="right")
        ttk.Button(bottom, text="Cancel", command=self.close).pack(side="right", padx=8)
        for var in (self.start, self.end):
            var.trace_add("write", lambda *a: self._draw())
        self._first = True
        self.refresh()
        if not app.loops.known(path) and path not in app._loop_asked and app.analyzer.loop(path, urgent=True):
            app._loop_asked.add(path)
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

    # ------------------------------------------------------------ what's known
    def refresh(self):
        """What the store says (also when the listening is done)."""
        entry = self.app.loops.get(self.path) or {}
        how = entry.get("how")
        again = " (listened again)" if entry.get("again") else ""
        if self._again_wait and self.path in self.app._loop_asked:
            self.how.configure(text="Listening again, more thorough…")
        elif how in HOW:
            sure = f" · {entry.get('sure')}" if how == "found" else ""
            self.how.configure(text=f"∞ {HOW[how]}{sure}{again}")
        elif how == "none":
            self.how.configure(text="No loop in this song (you said so)")
        elif how == "nothing":
            self.how.configure(text="No loop found" + (again or " · Listen again looks more thorough"))
        else:
            self.how.configure(text="Listening for a loop…")
        loop = self.app.loops.loop(self.path)
        others = entry.get("others") or []
        if self._again_wait and self.path not in self.app._loop_asked:
            self._again_wait = False                # (the answer of Listen again: its best one on the marks)
            self.again_btn.state(["!disabled"])
            if loop or others:
                self._first = True
        if self._first and (loop or others):
            self._first = False
            start, end = loop or (others[0]["start"], others[0]["end"])
            self.start.set(start)
            self.end.set(end)
        menu = tk.Menu(self.others_btn, tearoff=False)
        for other in others:
            chosen = abs(other["start"] - self.start.get()) < .005 and abs(other["end"] - self.end.get()) < .005
            menu.add_command(label=f"{'✓ ' if chosen else '   '}{clock(other['start'])} → {clock(other['end'])} · {other['sure']}",
                             command=lambda o=other: (self.start.set(o["start"]), self.end.set(o["end"]), self.refresh()))
        if not others:
            menu.add_command(label="None", state="disabled")
        self._others_menu = menu
        self._draw()

    def listening_again(self):
        """Listen again was asked (app.listen_again): wait for its answer."""
        self._again_wait = True
        self.again_btn.state(["disabled"])
        self.refresh()

    def got_sound(self, fmt, pcm):
        if pcm is None:
            return
        rate, _size, channels = fmt
        frames = np.frombuffer(pcm, dtype=np.int16)
        frames = frames[:len(frames) // channels * channels].reshape(-1, channels)
        self.sound = (rate, frames)
        mono = np.abs(frames.astype(np.float32).mean(axis=1))
        parts = np.array_split(mono, WIDTH) if len(mono) >= WIDTH else [mono]
        peaks = np.array([p.max() if len(p) else 0 for p in parts])
        self.peaks = peaks / (peaks.max() or 1)
        if not self.length:
            self.length = len(frames) / rate
        self._draw()

    # ------------------------------------------------------------ the picture
    def _others(self):
        btn = self.others_btn
        if self._others_menu is not None:
            self._others_menu.tk_popup(btn.winfo_rootx(), btn.winfo_rooty() + btn.winfo_height())

    def _x(self, seconds):
        return 0 if not self.length else seconds / self.length * WIDTH

    def _draw(self):
        c, canvas = self.colors, self.canvas
        canvas.delete("all")
        start, end = self.start.get(), self.end.get()
        canvas.create_rectangle(self._x(start), 0, self._x(end), HEIGHT, fill=c["TRACK_BG"], width=0)
        if self.peaks is not None:
            middle = HEIGHT / 2
            for x, peak in enumerate(self.peaks):
                inside = self._x(start) <= x <= self._x(end)
                h = max(1, peak * (middle - 6))
                canvas.create_line(x, middle - h, x, middle + h, fill=c["ACCENT"] if inside else c["MUTED"])
        else:
            canvas.create_text(WIDTH / 2, HEIGHT / 2, text="Reading the song…", fill=c["MUTED"], font=fonts.SMALL)
        for seconds in (start, end):
            x = self._x(seconds)
            canvas.create_line(x, 0, x, HEIGHT, fill=c["FG"], width=2)
            canvas.create_polygon(x - 6, 0, x + 6, 0, x, 9, fill=c["FG"])
        self.start_label.configure(text=f"Loop start {clock(start)}")
        self.end_label.configure(text=f"Loop end {clock(end)}")
        self.fields["Start"].configure(text=clock(start, 3))
        self.fields["End"].configure(text=clock(end, 3))

    def _press(self, event):
        start, end = self._x(self.start.get()), self._x(self.end.get())
        self._drag = self.start if abs(event.x - start) <= abs(event.x - end) else self.end
        self._move(event)

    def _move(self, event):
        if self._drag is None or not self.length:
            return
        seconds = max(0.0, min(self.length, event.x / WIDTH * self.length))
        if self._drag is self.start:
            seconds = min(seconds, self.end.get() - 1)
        else:
            seconds = max(seconds, self.start.get() + 1)
        self._drag.set(round(seconds, 3))

    def _step(self, var, by):
        value = round(var.get() + by, 3)
        if var is self.start:
            value = max(0.0, min(value, self.end.get() - 1))
        else:
            value = min(self.length, max(value, self.start.get() + 1))
        var.set(value)

    # ------------------------------------------------------------ buttons
    def clip(self):
        """The last BEFORE seconds up to the end, then AFTER seconds from the start: the jump, as bytes."""
        if self.sound is None:
            return None
        rate, frames = self.sound
        end, start = int(round(self.end.get() * rate)), int(round(self.start.get() * rate))
        piece = np.concatenate((frames[max(0, end - int(BEFORE * rate)):end], frames[start:start + int(AFTER * rate)]))
        return piece.tobytes()

    def listen(self):
        clip = self.clip()
        if clip is not None:
            self.app.player.play_clip(clip)

    def save(self):
        start, end = self.start.get(), self.end.get()
        if end - start < 1:
            return
        self.app.loops.set_own(self.path, start, end)
        self._apply()
        self.close()

    def no_loop(self):
        self.app.loops.set_none(self.path)
        player = self.app.player
        if player.current == self.path and player.looper is not None:
            with player.equalizer.lock():
                player.looper.finish()
        self.close()

    def _apply(self):
        """The song that loops now takes the new loop at once."""
        player, app = self.app.player, self.app
        if player.current != self.path:
            return
        looper = player.looper
        if looper is not None:
            with player.equalizer.lock():
                looper.start, looper.end = int(round(self.start.get() * looper.rate)), int(round(self.end.get() * looper.rate))
        else:
            app._loop_tried = None

    def close(self):
        self.app.player.stop_clip()
        self.app.loop_editor = None
        self.win.destroy()
