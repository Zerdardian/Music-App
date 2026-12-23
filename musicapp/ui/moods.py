"""Moods (see core/moods.py): the page with a tile for each mood, the menu Mood (right-click on songs), and the window
Edit moods… (the moods themselves, and the guessing)."""

import tkinter as tk
from tkinter import colorchooser, messagebox, ttk
from tkinter import font as tkfont

from PIL import Image, ImageDraw, ImageTk

from ..core import moods as M
from . import fonts
from .playlistfiles import _Dialog

TILE_H = 108
GAP = 12
MIN_TILE_W = 190
PLAY = 30                       # the round ▶ on a tile


def _tile_picture(color, width, height, dark):
    """A tile: from its colour (top left) to dark (bottom right), with a light round ▶ place."""
    mask = Image.new("L", (width, height))
    mask.putdata([min(255, round(255 * 0.85 * (x / width * 0.65 + y / height * 0.35))) for y in range(height) for x in range(width)])
    picture = Image.composite(Image.new("RGB", (width, height), dark), Image.new("RGB", (width, height), color), mask)
    draw = ImageDraw.Draw(picture)
    x, y = width - 10 - PLAY, height - 10 - PLAY
    draw.ellipse((x, y, x + PLAY, y + PLAY), fill=(244, 244, 246))
    draw.polygon(((x + 12, y + 9), (x + 12, y + PLAY - 9), (x + PLAY - 8, y + PLAY // 2)), fill=(17, 17, 17))
    return picture


class MoodsPanel(tk.Frame):
    """The page Moods: a tile for each mood. Click: its songs; ▶: plays them shuffled."""

    def __init__(self, parent, app):
        c = app._palette
        super().__init__(parent, bg=c["BG"])
        self.app = app
        self.font_name = tkfont.Font(self, family="Segoe UI Semibold", size=14)
        self.font_small = tkfont.nametofont(fonts.SMALL, self)
        self.canvas = tk.Canvas(self, bg=c["BG"], highlightthickness=0, borderwidth=0)
        self.scroll = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scroll.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda e: self.refresh())
        self.canvas.bind("<MouseWheel>", lambda e: self._wheel(e))
        self.canvas.bind("<Motion>", self._motion)
        self.canvas.bind("<Button-1>", self._click)
        self.canvas.bind("<Button-3>", self._right_click)
        self._pictures = {}             # (colour, width, dark) -> PhotoImage
        self._places = []               # (x, y, width, mood name)
        self.top = tk.Frame(self.canvas, bg=c["BG"])
        self.note = tk.Label(self.top, text="", bg=c["BG"], fg=c["MUTED"], font=self.font_small, anchor="w", justify="left")
        self.note.pack(side="left", fill="x", expand=True)
        self.edit = ttk.Button(self.top, text="Edit moods…", command=app.edit_moods)
        self.edit.pack(side="right")
        self._top_item = self.canvas.create_window(0, 0, window=self.top, anchor="nw")

    def scroll_to_top(self):
        self.canvas.yview_moveto(0)

    def _wheel(self, event):
        if self.canvas.bbox("all") and self.canvas.bbox("all")[3] > self.canvas.winfo_height():
            self.canvas.yview_scroll(int(-event.delta / 120 * 3), "units")

    def refresh(self):
        app, c, canvas = self.app, self.app._palette, self.canvas
        width = canvas.winfo_width()
        if width <= 10:
            return
        for widget in (self, canvas, self.top, self.note):
            widget.configure(bg=c["BG"])
        self.note.configure(fg=c["MUTED"])
        canvas.delete("tile")
        self._places = []
        canvas.itemconfigure(self._top_item, width=width)
        store = app.moods
        counts = store.counts(app.library, app.meta)
        if not store.guessing:
            note = "Guessing is off: only the moods you set yourself (right-click songs › Mood)."
        else:
            done, total = store.progress(app.library)
            note = (f"Click a mood for its songs, ▶ plays them shuffled. Right-click songs › Mood to set them yourself: "
                    f"that always wins." + (f"\nMeasuring in the background: {done * 100 // max(1, total)}%" if done < total
                                            and store.measure != "never" else ""))
        self.note.configure(text=note, wraplength=max(200, width - 160))
        self.top.update_idletasks()
        y = self.top.winfo_reqheight() + 14
        columns = max(1, (width + GAP) // (MIN_TILE_W + GAP))
        tile_w = (width - GAP * (columns - 1)) // columns
        for i, name in enumerate(store.names):
            x = (i % columns) * (tile_w + GAP)
            top = y + (i // columns) * (TILE_H + GAP)
            key = (store.color(name), tile_w, c["BG"])
            if key not in self._pictures:
                self._pictures[key] = ImageTk.PhotoImage(_tile_picture(store.color(name), tile_w, TILE_H, "#15161b"))
            canvas.create_image(x, top, image=self._pictures[key], anchor="nw", tags="tile")
            canvas.create_text(x + 12, top + 10, text=name, anchor="nw", fill="#ffffff", font=self.font_name, tags="tile")
            n = counts.get(name, 0)
            canvas.create_text(x + 12, top + 40, text=f"{n:,} song{'' if n == 1 else 's'}", anchor="nw", fill="#e0e0e8",
                               font=self.font_small, tags="tile")
            self._places.append((x, top, tile_w, name))
        rows = (len(store.names) + columns - 1) // columns
        canvas.configure(scrollregion=(0, 0, width, y + rows * (TILE_H + GAP) + 8))
        if len(self._pictures) > 64:
            self._pictures.clear()

    def _at(self, event):
        x, y = event.x, self.canvas.canvasy(event.y)
        for left, top, width, name in self._places:
            if left <= x < left + width and top <= y < top + TILE_H:
                px, py = left + width - 10 - PLAY / 2, top + TILE_H - 10 - PLAY / 2
                return name, (x - px) ** 2 + (y - py) ** 2 <= (PLAY / 2 + 3) ** 2
        return None, False

    def _motion(self, event):
        name, _ = self._at(event)
        self.canvas.configure(cursor="hand2" if name else "")

    def _click(self, event):
        name, play = self._at(event)
        if name is None:
            return
        if play:
            self.app.play_mood(name)
        else:
            self.app.show_view(("mood", name))

    def _right_click(self, event):
        name, _ = self._at(event)
        if name is None:
            return
        menu = tk.Menu(self, tearoff=False)
        menu.add_command(label="Play shuffled", command=lambda: self.app.play_mood(name))
        menu.add_command(label="Open", command=lambda: self.app.show_view(("mood", name)))
        menu.add_separator()
        menu.add_command(label="Edit moods…", command=self.app.edit_moods)
        menu.tk_popup(event.x_root, event.y_root)


def mood_menu(parent, app, songs):
    """Right-click on songs › Mood: a tick for each mood (for many songs: on if all of them have it)."""
    store, meta = app.moods, app.meta
    menu = tk.Menu(parent, tearoff=False)
    for name in store.names:
        have = all(name in store.of(p, meta) for p in songs)
        var = tk.BooleanVar(menu, have)
        guessed = len(songs) == 1 and have and not store.is_own(songs[0])
        menu.add_checkbutton(label=name + ("   (guessed)" if guessed else ""), variable=var,
                             command=lambda n=name, v=var: app.set_mood(songs, n, v.get()))
        menu._vars = getattr(menu, "_vars", []) + [var]         # (kept while the menu is there)
    menu.add_separator()
    menu.add_command(label="Back to the guess", command=lambda: app.mood_back_to_guess(songs),
                     state="normal" if any(store.is_own(p) for p in songs) else "disabled")
    menu.add_command(label="Edit moods…", command=app.edit_moods)
    return menu


class MoodsEditor(_Dialog):
    """Edit moods…: rename, colour, order and remove them, add your own; and the guessing."""

    def __init__(self, app):
        super().__init__(app, "Edit moods")
        self.store = app.moods
        self.section("Moods")
        self.rows = ttk.Frame(self.page)
        self.rows.pack(fill="x")
        add = ttk.Frame(self.page)
        add.pack(fill="x", pady=(8, 0))
        c = self.colors
        self.new_var = tk.StringVar(self.win)
        self.new_entry = tk.Entry(add, textvariable=self.new_var, width=22, bg=c["PANEL"], fg=c["FG"], insertbackground=c["FG"],
                                  relief="flat", font=("Segoe UI", 10), highlightthickness=1,
                                  highlightbackground=c["TRACK_BG"], highlightcolor=c["ACCENT"])
        self.new_entry.pack(side="left", ipady=3)
        self.new_entry.bind("<Return>", lambda e: (self._add(), "break")[1])
        ttk.Button(add, text="＋ A mood of your own", command=self._add).pack(side="left", padx=(8, 0))

        self.section("Guessing")
        self.guess_var = tk.BooleanVar(self.win, self.store.guessing)
        self.choice("tick", "Guess moods for songs", self.guess_var,
                    sub="From tempo, energy and brightness, and from words in the title and album.").configure(
            command=lambda: self._rule("guess", self.guess_var.get()))
        self.steam_var = tk.BooleanVar(self.win, self.store.with_steam)
        self.choice("tick", "Also for the Steam soundtracks", self.steam_var).configure(
            command=lambda: self._rule("steam", self.steam_var.get()))
        row = ttk.Frame(self.page)
        row.pack(fill="x", pady=(8, 0))
        ttk.Label(row, text="Measure").pack(side="left")
        self.measure_box = ttk.Combobox(row, state="readonly", width=26, values=[v for _, v in M.MEASURE])
        self.measure_box.set(dict(M.MEASURE)[self.store.measure])
        self.measure_box.pack(side="left", padx=(12, 0))
        self.measure_box.bind("<<ComboboxSelected>>", lambda e: self._rule(
            "measure", next(k for k, v in M.MEASURE if v == self.measure_box.get())))
        ttk.Label(self.page, style="Muted.TLabel", font=fonts.SMALL, wraplength=420, justify="left",
                  text="Measuring reads each song once (about a second a song, so the whole library in a few evenings). "
                       "Nothing changes in your files: moods are kept by the player.").pack(anchor="w", pady=(8, 0))
        self.buttons("Done", cancel="Close")
        self.win.unbind("<Return>")
        self._fill()

    def _fill(self):
        for child in self.rows.winfo_children():
            child.destroy()
        names = self.store.names
        for i, name in enumerate(names):
            row = ttk.Frame(self.rows)
            row.pack(fill="x", pady=2)
            swatch = tk.Label(row, text="", bg=self.store.color(name), width=2, cursor="hand2")
            swatch.pack(side="left", ipady=1)
            swatch.bind("<Button-1>", lambda e, n=name: self._color(n))
            ttk.Label(row, text=name, width=18).pack(side="left", padx=(8, 0))
            for text, command, on in (("Rename…", lambda n=name: self._rename(n), True),
                                      ("↑", lambda n=name: self._move(n, -1), i > 0),
                                      ("↓", lambda n=name: self._move(n, 1), i < len(names) - 1),
                                      ("Remove", lambda n=name: self._remove(n), True)):
                ttk.Button(row, text=text, width=len(text) + 2 if len(text) > 1 else 3, command=command,
                           state="normal" if on else "disabled").pack(side="left", padx=(6, 0))

    def _changed(self):
        self._fill()
        self.app.moods_changed()

    def _color(self, name):
        chosen = colorchooser.askcolor(self.store.color(name), parent=self.win, title=f"The colour of {name}")
        if chosen and chosen[1]:
            self.store.recolor(name, chosen[1])
            self._changed()

    def _rename(self, name):
        rows = self.rows.winfo_children()
        row = rows[self.store.names.index(name)]
        label = row.winfo_children()[1]
        c = self.colors
        var = tk.StringVar(row, name)
        entry = tk.Entry(row, textvariable=var, width=18, bg=c["PANEL"], fg=c["FG"], insertbackground=c["FG"], relief="flat",
                         font=("Segoe UI", 10))
        entry.place(in_=label, x=0, y=0, relwidth=1, relheight=1)
        entry.select_range(0, "end")
        entry.focus_set()

        def done(event=None):
            if not entry.winfo_exists():
                return
            new = " ".join(var.get().split())[:M.MAX_NAME]
            entry.destroy()
            if new and new != name:
                if not self.store.rename(name, new):
                    messagebox.showinfo("Edit moods", f"There's already a mood called “{new}”.", parent=self.win)
                    return
                self.app.mood_renamed(name, new)
            self._changed()
        entry.bind("<Return>", lambda e: (done(), "break")[1])
        entry.bind("<Escape>", lambda e: (entry.destroy(), "break")[1])
        entry.bind("<FocusOut>", done)

    def _move(self, name, step):
        self.store.move_mood(name, step)
        self._changed()

    def _remove(self, name):
        own = sum(1 for names in self.store.own.values() if name in names)
        text = f"Remove the mood “{name}”?" + (f" You set it for {own:,} song{'' if own == 1 else 's'} yourself." if own else "")
        if messagebox.askyesno("Edit moods", text, parent=self.win):
            self.store.remove(name)
            self._changed()

    def _add(self):
        name = self.new_var.get().strip()
        if not name:
            self.new_entry.focus_set()
            return
        if not self.store.add(name):
            messagebox.showinfo("Edit moods", f"There's already a mood called “{name}”.", parent=self.win)
            return
        self.new_var.set("")
        self._changed()

    def _rule(self, name, value):
        self.store.set_rule(name, value)
        self.app.moods_changed(measure=True)

    def done(self):
        self.close()
