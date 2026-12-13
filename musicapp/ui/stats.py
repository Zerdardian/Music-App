"""Listening stats: shown in the main area instead of the song table.

A row of periods, totals, a bar chart of listening time, and the top artists,
albums and songs of the period. Everything comes from the listening log
(core/listens.py).
"""

import datetime
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

from ..core.listens import PERIODS, fmt_duration, summarize
from . import fonts

TOP_ROWS = 8


def _plural(n, word):
    return f"{n:,} {word}{'' if n == 1 else 's'}"


def _sub(seconds, plays):
    return f"{fmt_duration(seconds)} · {_plural(plays, 'play')}"


class StatsPanel(tk.Frame):
    period = "month"     # remembered while the app runs

    def __init__(self, parent, app, colors):
        bg, panel, fg, muted, accent, track_bg = colors
        super().__init__(parent, bg=bg)
        self.app = app
        self.bg, self.panel, self.fg, self.muted, self.accent, self.track_bg = colors
        self.hover = "#5ee08f"          # a lighter accent for the bar under the mouse
        self.font, self.font_bold, self.font_small, self.font_tiny = (
            tkfont.nametofont(name, self) for name in (fonts.LIST, fonts.LIST_BOLD, fonts.SMALL, fonts.TINY))
        self._row_h = 42                # of the top lists: depends on the font and the covers
        self.data = None

        # Scrollable page.
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, borderwidth=0)
        self.scroll = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scroll.set)
        self.scroll.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.page = tk.Frame(self.canvas, bg=bg)
        self._page_item = self.canvas.create_window(0, 0, window=self.page, anchor="nw")
        self.page.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._page_item, width=e.width))
        self.bind_all("<MouseWheel>", self._on_wheel, add="+")

        # Periods (one row of choices, like tabs).
        bar = tk.Frame(self.page, bg=bg)
        bar.pack(fill="x", pady=(0, 12))
        self.period_labels = {}
        for key, text in PERIODS:
            label = tk.Label(bar, text=text, bg=panel, fg=muted, padx=12, pady=5, cursor="hand2",
                             font=self.font)
            label.pack(side="left", padx=(0, 6))
            label.bind("<Button-1>", lambda e, k=key: self.set_period(k))
            self.period_labels[key] = label
        self.since_label = tk.Label(bar, text="", bg=bg, fg=muted, font=self.font_small)
        self.since_label.pack(side="right")
        self._since = ""
        bar.bind("<Configure>", lambda e: self._show_since())

        # Totals.
        tiles = tk.Frame(self.page, bg=bg)
        tiles.pack(fill="x", pady=(0, 12))
        self.tiles = {}
        for i, (key, title) in enumerate((("time", "Listening time"), ("plays", "Plays"),
                                          ("songs", "Songs"), ("artists", "Artists"), ("albums", "Albums"))):
            tile = tk.Frame(tiles, bg=panel, padx=14, pady=10)
            tile.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 8, 0))
            tiles.columnconfigure(i, weight=2 if i == 0 else 1, uniform="tiles" if i else None)
            tk.Label(tile, text=title, bg=panel, fg=muted, font=self.font_small).pack(anchor="w")
            value = tk.Label(tile, text="–", bg=panel, fg=fg,
                             font=fonts.LARGE_NUMBER if i == 0 else fonts.NUMBER)
            value.pack(anchor="w")
            self.tiles[key] = value

        # Chart.
        card = tk.Frame(self.page, bg=panel, padx=14, pady=10)
        card.pack(fill="x", pady=(0, 12))
        self.chart_title = tk.Label(card, text="", bg=panel, fg=muted, font=self.font_small)
        self.chart_title.pack(anchor="w")
        self.chart = tk.Canvas(card, bg=panel, height=190, highlightthickness=0, borderwidth=0)
        self.chart.pack(fill="x", pady=(6, 0))
        self.chart.bind("<Configure>", lambda e: self._draw_chart())
        self.chart.bind("<Motion>", self._on_chart_motion)
        self.chart.bind("<Leave>", lambda e: self._set_hover(None))
        self._bar_slots = []     # (x0, x1, index) per bar, for hovering
        self._hover_index = None

        # Top lists, side by side.
        tops = tk.Frame(self.page, bg=bg)
        tops.pack(fill="x")
        self.lists = {}
        for i, (key, title) in enumerate((("artists", "Top artists"), ("albums", "Top albums"),
                                          ("songs", "Top songs"))):
            card = tk.Frame(tops, bg=panel, padx=10, pady=10)
            card.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 8, 0))
            tops.columnconfigure(i, weight=1, uniform="tops")
            tk.Label(card, text=title, bg=panel, fg=muted, font=self.font_small).pack(anchor="w", padx=4)
            c = tk.Canvas(card, bg=panel, height=TOP_ROWS * self._row_h, highlightthickness=0, borderwidth=0)
            c.pack(fill="x", pady=(6, 0))
            c.bind("<Configure>", lambda e, k=key: self._draw_list(k))
            c.bind("<Motion>", lambda e, k=key: self._on_list_motion(k, e))
            c.bind("<Leave>", lambda e, k=key: self._on_list_motion(k, None))
            c.bind("<Button-1>", lambda e, k=key: self._on_list_click(k, e, double=False))
            c.bind("<Double-Button-1>", lambda e, k=key: self._on_list_click(k, e, double=True))
            c.bind("<Button-3>", lambda e, k=key: self._on_list_menu(k, e))
            self.lists[key] = {"canvas": c, "hover": None, "images": []}
        self.hint = tk.Label(self.page, text="", bg=bg, fg=muted, font=self.font_small,
                             justify="left", anchor="w")
        self.hint.pack(fill="x", pady=(10, 4))
        self.page.bind("<Configure>", lambda e: self.hint.configure(wraplength=max(200, e.width - 10)), add="+")

    # ------------------------------------------------------------ data
    def set_period(self, period):
        StatsPanel.period = period
        self.refresh()

    def _show_since(self):
        """As much of it as there's room for at the right of the periods."""
        room = self.since_label.master.winfo_width() - sum(
            label.winfo_reqwidth() + 6 for label in self.period_labels.values()) - 8
        texts = (f"Counting since {self._since}", f"Since {self._since}") if self._since else ()
        measure = tkfont.Font(font=self.font_small).measure
        self.since_label.configure(text=next((text for text in texts if measure(text) <= room), ""))

    def refresh(self):
        app = self.app
        entries = app.listens_now()
        self.data = summarize(entries, self.period, lambda p: app.track_artists.get(p, ()),
                              app.stats_album_of)
        d = self.data
        for key, label in self.period_labels.items():
            on = key == self.period
            label.configure(bg=self.track_bg if on else self.panel, fg=self.accent if on else self.muted)
        if entries:
            first = datetime.datetime.fromtimestamp(entries[0][0])
            self._since = f"{first.day} {first.strftime('%b %Y')}"
        else:
            self._since = ""
        self._show_since()
        self.tiles["time"].configure(text=fmt_duration(d["seconds"]) if d["seconds"] else "0 min")
        self.tiles["plays"].configure(text=f"{d['plays']:,}")
        self.tiles["songs"].configure(text=f"{len(d['songs']):,}")
        self.tiles["artists"].configure(text=f"{len(d['artists']):,}")
        self.tiles["albums"].configure(text=f"{len(d['albums']):,}")
        per = "day" if self.period in ("week", "month") else "month"
        self.chart_title.configure(text=f"Listening time per {per}")
        self.hint.configure(text="A song is counted once you've listened to it for 5 seconds; a play counts "
                                 "at half the song (or 4 minutes). Click an artist or album to open it, "
                                 "double-click a song to play it.")
        self._hover_index = None
        self._draw_chart()
        for key in self.lists:
            self.lists[key]["hover"] = None
            self._draw_list(key)

    # ------------------------------------------------------------ chart
    def _draw_chart(self):
        c = self.chart
        c.delete("all")
        self._bar_slots = []
        if not self.data:
            return
        w, h = max(c.winfo_width(), 200), int(c.cget("height"))
        buckets = self.data["buckets"]
        top = max((b[2] for b in buckets), default=0)
        # (fmt_duration() is at most this wide, on the left)
        left, right, base, roof = max(44, self.font_tiny.measure("00 min") + 12), 6, h - 22, 22
        if not top:
            c.create_line(left, base, w - right, base, fill=self.track_bg)
            c.create_text((left + w) / 2, (roof + base) / 2, text="Nothing played in this period yet",
                          fill=self.muted, font=self.font)
            return
        # Gridlines at round numbers of minutes or hours.
        step = next(s for s in (60, 300, 600, 900, 1800, 3600, 7200, 10800, 18000, 36000, 72000, 180000, 360000)
                    if top / s <= 4) if top <= 4 * 360000 else top / 4
        scale = (base - roof) / max(top, step)
        v = step
        while v <= top * 1.001 or v == step:
            y = base - v * scale
            if y < roof - 1:
                break
            c.create_line(left, y, w - right, y, fill=self.track_bg, dash=(2, 4))
            c.create_text(left - 8, y, text=fmt_duration(v).replace(" 00 min", ""), anchor="e",
                          fill=self.muted, font=self.font_tiny)
            v += step
        c.create_line(left, base, w - right, base, fill=self.track_bg)
        n = len(buckets)
        slot = (w - left - right) / n
        bar_w = max(3, min(28, slot * 0.62))
        label_every = 1 if n <= 14 else 5 if n <= 31 else max(1, round(n / 8))
        peak = max(range(n), key=lambda i: buckets[i][2])
        for i, (short, long, secs, plays) in enumerate(buckets):
            cx = left + slot * (i + 0.5)
            self._bar_slots.append((left + slot * i, left + slot * (i + 1), i))
            if secs:
                y = base - secs * scale
                self._rounded_bar(cx - bar_w / 2, y, cx + bar_w / 2, base,
                                  self.hover if i == self._hover_index else self.accent)
            # Labels: every few bars, and always today/this month.
            if (n - 1 - i) % label_every == 0:
                edge = w - self.font_tiny.measure(short) / 2 - 2
                c.create_text(min(cx, edge), base + 12, text=short, fill=self.muted, font=self.font_tiny)
        # The peak gets its value written on it (the rest: hover).
        if self._hover_index is None:
            secs = buckets[peak][2]
            c.create_text(left + slot * (peak + 0.5), base - secs * scale - 9, text=fmt_duration(secs),
                          fill=self.fg, font=self.font_tiny)
        else:
            self._draw_tooltip(buckets, slot, left, base, scale)

    def _rounded_bar(self, x0, y0, x1, y1, color, r=4):
        c = self.chart
        r = min(r, (x1 - x0) / 2, max(0, y1 - y0))
        if r < 1:
            c.create_rectangle(x0, y0, x1, y1, fill=color, outline="")
            return
        c.create_rectangle(x0, y0 + r, x1, y1, fill=color, outline="")
        c.create_rectangle(x0 + r, y0, x1 - r, y0 + r, fill=color, outline="")
        c.create_oval(x0, y0, x0 + 2 * r, y0 + 2 * r, fill=color, outline="")
        c.create_oval(x1 - 2 * r, y0, x1, y0 + 2 * r, fill=color, outline="")

    def _draw_tooltip(self, buckets, slot, left, base, scale):
        c = self.chart
        i = self._hover_index
        short, long, secs, plays = buckets[i]
        lines = (long, _sub(secs, plays) if secs else "Nothing played")
        width = max(self.font_bold.measure(lines[0]), self.font_small.measure(lines[1])) + 20
        first, second = self.font_bold.metrics("linespace"), self.font_small.metrics("linespace")
        height = first + second + 8
        cx = left + slot * (i + 0.5)
        x0 = min(max(cx - width / 2, 2), c.winfo_width() - width - 2)
        y1 = max(height + 6, base - secs * scale - 8)
        y0 = y1 - height
        c.create_rectangle(x0, y0, x0 + width, y1, fill=self.bg, outline=self.track_bg)
        c.create_text(x0 + 10, y0 + 4 + first / 2, text=lines[0], anchor="w", fill=self.fg, font=self.font_bold)
        c.create_text(x0 + 10, y0 + 4 + first + second / 2, text=lines[1], anchor="w", fill=self.muted, font=self.font_small)

    def _on_chart_motion(self, event):
        hit = next((i for x0, x1, i in self._bar_slots if x0 <= event.x < x1), None)
        self._set_hover(hit)

    def _set_hover(self, index):
        if index != self._hover_index:
            self._hover_index = index
            self._draw_chart()

    # ------------------------------------------------------------ top lists
    def _rows(self, key):
        return (self.data or {}).get(key, [])[:TOP_ROWS]

    def _row_text(self, key, item):
        app = self.app
        if key == "artists":
            return app._artist_name(item), None
        if key == "albums":
            info = app._album_info(item)
            return info["title"] or "Unknown album", info["artist"]
        meta = app.meta.get(item)
        if meta is None:
            return "(removed song)", None
        return meta["title"], meta["artist"]

    def _row_image(self, key, item):
        app = self.app
        if key == "artists":
            cover = app._artist_info(item).get("cover") if item in app.artist_rows else None
        elif key == "albums":
            cover = item
        else:
            cover = app.track_album.get(item)
        return app.covers.thumb(cover) if cover is not None else app.covers.placeholder_thumb

    def _draw_list(self, key):
        entry = self.lists[key]
        c = entry["canvas"]
        c.delete("all")
        entry["images"] = []
        rows = self._rows(key)
        w = max(c.winfo_width(), 150)
        first, second = self.font.metrics("linespace"), self.font_small.metrics("linespace")
        cover = self.app.covers.thumb_size
        row_h = self._row_h = max(first + second + 10, cover + 12)
        if int(c.cget("height")) != TOP_ROWS * row_h:
            c.configure(height=TOP_ROWS * row_h)
        text_y = max(2, (row_h - 6 - first - second) // 2)
        if not rows:
            c.create_text(8, 16, text="Nothing yet", anchor="w", fill=self.muted, font=self.font_small)
            return
        best = rows[0][1] or 1
        for i, (item, secs, plays) in enumerate(rows):
            y = i * row_h
            if entry["hover"] == i:
                c.create_rectangle(0, y, w, y + row_h - 2, fill=self.track_bg, outline="")
            c.create_text(14, y + row_h / 2 - 1, text=str(i + 1), fill=self.muted, font=self.font_small)
            image = self._row_image(key, item)
            entry["images"].append(image)
            c.create_image(28, y + row_h / 2 - 1, image=image, anchor="w")
            x = 28 + cover + 10
            name, by = self._row_text(key, item)
            room = w - x - 8
            c.create_text(x, y + text_y + first / 2, text=fonts.short(name, self.font, room), anchor="w",
                          fill=self.fg, font=self.font)
            sub = _sub(secs, plays) if by is None else f"{by} · {fmt_duration(secs)}"
            c.create_text(x, y + text_y + first + second / 2, anchor="w",
                          text=fonts.short(sub, self.font_small, room),
                          fill=self.muted, font=self.font_small)
            # A thin bar: how this compares with the first.
            c.create_rectangle(x, y + row_h - 4, x + max(2, room * secs / best), y + row_h - 2,
                               fill=self.accent, outline="")
        c.configure(cursor="hand2")

    def _row_at(self, key, event):
        if event is None:
            return None
        i = int(event.y // self._row_h)
        return i if 0 <= i < len(self._rows(key)) else None

    def _on_list_motion(self, key, event):
        i = self._row_at(key, event)
        if i != self.lists[key]["hover"]:
            self.lists[key]["hover"] = i
            self._draw_list(key)

    def _on_list_click(self, key, event, double):
        i = self._row_at(key, event)
        if i is None:
            return
        item = self._rows(key)[i][0]
        app = self.app
        if key == "songs":
            if double and item in app.meta:
                app.play_path(item, app.view_for_stats_song(item))
        elif not double:
            if key == "artists" and item in app.artist_rows:
                app.show_view(item)
            elif key == "albums" and item in app.album_rows:
                app.show_view(item)

    def _on_list_menu(self, key, event):
        i = self._row_at(key, event)
        if i is None:
            return
        item = self._rows(key)[i][0]
        app = self.app
        menu = tk.Menu(self, tearoff=False)
        if key == "songs" and item in app.meta:
            menu.add_command(label="Play", command=lambda: app.play_path(item, app.view_for_stats_song(item)))
            menu.add_command(label="Play next", command=lambda: app.play_next([item]))
            album = app.track_album.get(item)
            if album in app.album_rows:
                menu.add_command(label="Go to album", command=lambda: app.show_view(album))
        elif key == "albums" and item in app.album_rows:
            menu.add_command(label="Play album", command=lambda: app.play_album(item))
            menu.add_command(label="Open album", command=lambda: app.show_view(item))
        elif key == "artists" and item in app.artist_rows:
            menu.add_command(label="Play artist", command=lambda: app.play_artist(item))
            menu.add_command(label="Open artist", command=lambda: app.show_view(item))
        else:
            return
        menu.tk_popup(event.x_root, event.y_root)

    # ------------------------------------------------------------ scrolling
    def _on_wheel(self, event):
        if not self.winfo_ismapped():
            return
        widget = event.widget
        while widget is not None and widget is not self:
            widget = getattr(widget, "master", None)
        if widget is self:
            self.canvas.yview_scroll(int(-event.delta / 120), "units")

    def scroll_to_top(self):
        self.canvas.yview_moveto(0)
