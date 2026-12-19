"""Starting soon (see core/soon.py): the window to choose when the stream starts and what plays until then, and the
small panel over the player while it's running. Both show the songs with the time each one starts."""

import time
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from ..core.soon import DRIFT, Soon, clock, in_minutes, starts_at
from . import fonts
from .playlistfiles import _Dialog

ROW, TIME, LENGTH = 42, 70, 50      # pixels: a song, and the columns left and right of it
MINUTES = (10, 15, 20, 30)
FAR = 6 * 3600                      # seconds; further away it's probably the wrong time
SHOWN = 200                         # in a list to choose from
MARGIN = 10


def wall(moment, seconds=True):
    return time.strftime("%H:%M:%S" if seconds else "%H:%M", time.localtime(moment))


def length_text(seconds):
    return clock(round(seconds))


class Times(tk.Canvas):
    """The songs with when they start, and the stream at the end."""

    def __init__(self, parent, app, width, rows, fits=False):
        """rows: how many are in view; fits: lower when there are fewer."""
        self.app, self.colors, self.fits = app, app._palette, fits
        frame = self.frame = ttk.Frame(parent)
        super().__init__(frame, width=width, height=ROW * rows, bg=self.colors["BG"], highlightthickness=0)
        self.pack(side="left", fill="both", expand=True)
        self.bar = ttk.Scrollbar(frame, orient="vertical", command=self.yview)
        self.configure(yscrollcommand=self.bar.set)
        self.bind("<MouseWheel>", lambda e: self._high > self.winfo_height() and
                  self.yview_scroll(-1 if e.delta > 0 else 1, "units"))
        self.configure(yscrollincrement=ROW)
        self.wide, self.tall, self._high, self._shown = width, ROW * rows, 0, None

    def show(self, rows, end, last=None, playing=None):
        """rows: [(start, path)]; playing: the place in it of the song that plays (the ones before it are over)."""
        meta, c = self.app.meta, self.colors
        songs = [(wall(start), m["title"], m["album"] or m["artist"], length_text(m["length"]), path == last)
                 for start, path in rows if (m := meta.get(path))]
        state = (songs, end, playing)
        if state == self._shown:
            return
        at = self.yview()[0] if self._shown is not None else 0
        first, self._shown = self._shown is None or playing != self._shown[2], state
        self._high = ROW * (len(songs) + 1)
        scrolls = self._high > self.tall
        if scrolls != bool(self.bar.winfo_manager()):
            self.bar.pack(side="right", fill="y", padx=(4, 0)) if scrolls else self.bar.pack_forget()
        if self.fits:
            self.configure(height=min(self._high, self.tall))
        self.delete("all")
        self.configure(scrollregion=(0, 0, self.wide, self._high if self.fits else max(self._high, self.tall)))
        big, small = (tkfont.nametofont(name, self) for name in (fonts.LIST, fonts.SMALL))
        room = self.wide - TIME - LENGTH
        for i, (start, title, album, length, is_last) in enumerate(songs):
            y = ROW * i
            here, over = i == playing, playing is not None and i < playing
            color = c["ACCENT"] if here else c["MUTED"] if over else c["FG"]
            mark = " · last" if is_last else ""
            middle = y + (13 if album else ROW // 2)
            self.create_text(0, y + ROW // 2, text=start, anchor="w", font=small, fill=color if here else c["MUTED"])
            title = fonts.short(title, big, room - small.measure(mark))
            self.create_text(TIME, middle, text=title, anchor="w", font=big, fill=color)
            if mark:
                self.create_text(TIME + big.measure(title), middle + 1, text=mark, anchor="w", font=small, fill=c["MUTED"])
            self.create_text(TIME, y + 30, text=fonts.short(album, small, room), anchor="w", font=small, fill=c["MUTED"])
            self.create_text(self.wide - 2, y + ROW // 2, text=length, anchor="e", font=small, fill=color)
            self.create_line(0, y + ROW - 1, self.wide, y + ROW - 1, fill=c["TRACK_BG"])
        y = ROW * len(songs) + ROW // 2
        self.create_text(0, y, text=wall(end), anchor="w", font=small, fill=c["ACCENT"])
        self.create_text(TIME, y, text="Your stream starts", anchor="w", font=big, fill=c["ACCENT"])
        if first and playing:
            at = max(0, playing - 1) * ROW / max(self._high, self.tall)
        self.yview_moveto(at)


class Chooser(_Dialog):
    """Pick one of many, with a search box. items: [(value, text, smaller text)]; more: what's searched in as well
    as soon as something is typed. Returns [value], or None."""

    def __init__(self, app, title, items, more=()):
        super().__init__(app, title)
        c = self.colors
        self.items, self.more, self.found, self._job = items, more, [], None
        self.heading(title)
        self.query = tk.StringVar(self.win)
        box = tk.Frame(self.page, bg=c["PANEL"])
        box.pack(fill="x", pady=(12, 8))
        self.entry = tk.Entry(box, textvariable=self.query, bg=c["PANEL"], fg=c["FG"], insertbackground=c["FG"],
                              relief="flat", font=("Segoe UI", 10), width=54)
        self.entry.pack(fill="x", padx=8, pady=6)
        frame = ttk.Frame(self.page)
        frame.pack(fill="both", expand=True)
        self.list = tk.Listbox(frame, height=12, bg=c["PANEL"], fg=c["FG"], selectbackground=c["TRACK_BG"],
                               selectforeground=c["ACCENT"], relief="flat", highlightthickness=0, borderwidth=0,
                               activestyle="none", font=fonts.LIST, exportselection=False)
        self.list.pack(side="left", fill="both", expand=True)
        bar = ttk.Scrollbar(frame, orient="vertical", command=self.list.yview)
        bar.pack(side="right", fill="y")
        self.list.configure(yscrollcommand=bar.set)
        self.note = ttk.Label(self.page, style="Muted.TLabel", font=fonts.SMALL)
        self.note.pack(anchor="w", pady=(6, 0))
        self.buttons("Choose")
        self.query.trace_add("write", lambda *a: self._soon())
        self.list.bind("<Double-Button-1>", lambda e: self.done())
        self.entry.bind("<Down>", lambda e: self._step(1))
        self.entry.bind("<Up>", lambda e: self._step(-1))
        self._fill()
        self.entry.focus_set()

    def _soon(self):
        if self._job is not None:
            self.win.after_cancel(self._job)
        self._job = self.win.after(150, self._fill)

    def _step(self, by):
        now = self.list.curselection()
        at = max(0, min(self.list.size() - 1, (now[0] if now else -1) + by))
        self.list.selection_clear(0, "end")
        self.list.selection_set(at)
        self.list.see(at)
        return "break"

    def _fill(self):
        self._job = None
        words = self.app.normalise(self.query.get()).split()
        fits = lambda item: all(w in self.app.normalise(f"{item[1]} {item[2]}") for w in words)
        found = [i for i in self.items if fits(i)]
        if words and len(found) < SHOWN:
            there = {i[0] for i in found}
            found += [i for i in self.more if i[0] not in there and fits(i)]
        self.found = found[:SHOWN]
        self.list.delete(0, "end")
        self.list.insert("end", *(f"  {text}" + (f"  ·  {sub}" if sub else "") for _v, text, sub in self.found))
        if self.found:
            self.list.selection_set(0)
        self.note.configure(text="Nothing found" if not found else f"The first {SHOWN}: type more to find others"
                            if len(found) > SHOWN else "")

    def done(self):
        chosen = self.list.curselection()
        if chosen and self._job is None:
            self.result = [self.found[chosen[0]][0]]
            self.close()


def ask_over(win, dialog):
    """Ask something over a window that waits for an answer itself."""
    waits = win.grab_current() is not None
    answer = dialog.ask()
    if win.winfo_exists():
        if waits:
            win.grab_set()
        win.focus_force()
    return answer


def choose_song(app, win, title="Choose a song"):
    """A song of the library, or None."""
    meta = app.meta
    songs = sorted(app.library, key=lambda p: meta[p]["title"].casefold())
    answer = ask_over(win, Chooser(app, title, [(p, meta[p]["title"], meta[p]["artist"] or meta[p]["album"]) for p in songs]))
    return answer[0] if answer else None


def list_menu(app, win, use, menu=None):
    """A menu with every list there is: use(view). menu: add them to that one."""
    menu = tk.Menu(win, tearoff=0) if menu is None else menu

    def add(parent, view, name=None):
        parent.add_command(label=name or app._view_name(view), command=lambda: use(view))

    def choose_album():
        infos = [app._album_info(k) for k in app._all_albums()]
        infos.sort(key=lambda a: a["title"].casefold())
        answer = ask_over(win, Chooser(app, "Choose an album", [(a["key"], a["title"], a["artist"]) for a in infos]))
        if answer:
            use(answer[0])
    for view in dict.fromkeys((app.view, app.queue_src)):
        if app.is_album_view(view) or app.is_artist_view(view):
            add(menu, view, f"{app._view_name(view)} ({'open' if view == app.view else 'playing'} now)")
    for name in app.playlists:
        add(menu, name)
    if menu.index("end") is not None and menu.type("end") != "separator":
        menu.add_separator()
    for label, views in app.lists_to_choose():
        if views:
            below = tk.Menu(menu, tearoff=0)
            for view in views:
                add(below, view)
            menu.add_cascade(label=label, menu=below)
    menu.add_command(label="An album…", command=choose_album)
    menu.add_separator()
    add(menu, None)
    return menu


class SoonDialog(_Dialog):
    """Choosing. soon: the one that's running, to change it. Returns a Soon with its songs picked, or None."""

    def __init__(self, app, choice, soon=None):
        super().__init__(app, "Starting soon")
        self.choice = dict(choice)          # {"source", "last", "then", "time"}: see MusicApp.soon_choice
        self.running = soon
        self.soon = None
        self.end = soon.end if soon is not None else self._time()
        self._job = None
        self.heading("Starting soon")
        body = ttk.Frame(self.page)
        body.pack(fill="both", expand=True, pady=(0, 4))
        left = ttk.Frame(body)
        left.pack(side="left", anchor="n")
        right = ttk.Frame(body)
        right.pack(side="left", anchor="n", padx=(26, 0))
        self._build_left(left)

        head = ttk.Frame(right)
        head.pack(fill="x", pady=(16, 4))
        self._caption(head, "What will play").pack(side="left")
        self.total = ttk.Label(head, style="Muted.TLabel", font=fonts.SMALL)
        self.total.pack(side="right")
        self.times = Times(right, app, 350, 8)
        self.times.frame.pack()
        self.warning = ttk.Label(right, font=fonts.SMALL, wraplength=350, justify="left")
        self.warning.pack(anchor="w", pady=(6, 0))

        row = ttk.Frame(self.win, padding=(22, 12, 22, 16))
        row.pack(fill="x")
        self.other = ttk.Button(row, text="Pick other songs", command=lambda: self._pick(again=True))
        self.other.pack(side="left")
        self.main_button = ttk.Button(row, text="Save" if soon else "Start the music", style="Accent.TButton", command=self.done)
        self.main_button.pack(side="right")
        ttk.Button(row, text="Cancel" if soon else "Close", command=self.close).pack(side="right", padx=8)
        self.entry.bind("<Return>", lambda e: self._typed())
        self._show_choices()
        self._pick(again=True)
        self._look()

    def _time(self):
        """When it ends, from what was chosen last: a number of minutes, or a time such as "20:00"."""
        time_ = self.choice.get("time", 15)
        if isinstance(time_, str):
            end = starts_at(time_)
            return end if end is not None and end - time.time() <= FAR else in_minutes(15)
        return in_minutes(time_)

    def _caption(self, parent, text):
        return ttk.Label(parent, text=text.upper(), style="Muted.TLabel", font=fonts.SIDE_HEAD)

    def _build_left(self, left):
        c = self.colors
        self._caption(left, "My stream starts at").pack(anchor="w", pady=(16, 6))
        row = ttk.Frame(left)
        row.pack(anchor="w")
        box = tk.Frame(row, bg=c["PANEL"])
        box.pack(side="left")
        self.when = tk.StringVar(self.win, wall(self.end, False))
        self.entry = tk.Entry(box, textvariable=self.when, width=6, justify="center", bg=c["PANEL"], fg=c["FG"],
                              insertbackground=c["FG"], relief="flat", font=("Segoe UI Semibold", 12))
        self.entry.pack(padx=8, pady=5)
        self.entry.bind("<FocusOut>", lambda e: self._typed())
        self.when_note = ttk.Label(row, style="Muted.TLabel")
        self.when_note.pack(side="left", padx=10)
        row = ttk.Frame(left)
        row.pack(anchor="w", pady=(8, 0))
        for minutes in MINUTES:
            ttk.Button(row, text=f"in {minutes} min" if minutes == MINUTES[0] else str(minutes), style="Eq.TButton",
                       takefocus=0, width=0, command=lambda m=minutes: self._set_end(in_minutes(m), m)).pack(
                side="left", padx=(0, 6))
        self._caption(left, "Music from").pack(anchor="w", pady=(18, 6))
        self.source = self._menu_button(left, self._source_menu)
        self._caption(left, "Last song").pack(anchor="w", pady=(18, 6))
        self.last = self._menu_button(left, self._last_menu)
        self._caption(left, "When the stream starts").pack(anchor="w", pady=(18, 6))
        self.goes_on = tk.BooleanVar(self.win, self.choice.get("then") is not None)
        ttk.Radiobutton(left, text="Stop the music", variable=self.goes_on, value=False, takefocus=0,
                        command=lambda: self._set(then=None)).pack(anchor="w")
        ttk.Radiobutton(left, text="Go on with", variable=self.goes_on, value=True, takefocus=0,
                        command=self._go_on).pack(anchor="w", pady=(4, 4))
        self.then = self._menu_button(left, lambda: self._list_menu(lambda view: self._set(then=(view,))))
        self.extras = [extra for info, choice in self.app.plugins.soon_choices() if (extra := self._extra(left, info, choice))]

    # ------------------------------------------------------------ what plugins add
    def _extra(self, left, info, choice):
        """A choice of a plugin, see PluginAPI.add_soon_choice()."""
        value = self.app.plugins.guard(info, choice["now"])
        if value not in choice["choices"]:
            return None
        self._caption(left, choice["title"]).pack(anchor="w", pady=(18, 6))
        extra = {"info": info, "choice": choice, "value": value, "first": value}

        def use(value):
            extra["value"] = value
            self._show_extras()

        def menu():
            menu = tk.Menu(self.win, tearoff=0)
            for value, text in choice["choices"].items():
                menu.add_command(label=text, command=lambda v=value: use(v))
            return menu
        extra["button"] = self._menu_button(left, menu)
        extra["note"] = ttk.Label(left, style="Muted.TLabel", font=fonts.SMALL, wraplength=256, justify="left")
        extra["note"].pack(anchor="w", pady=(4, 0))
        return extra

    def _show_extras(self):
        for extra in self.extras:
            info, choice = extra["info"], extra["choice"]
            text, usable = info.running and self.app.plugins.guard(info, choice["note"], extra["value"]) or ("", False)
            extra["button"].configure(text=choice["choices"][extra["value"]] + "  ▾")
            extra["button"].state(["!disabled" if usable else "disabled"])
            extra["note"].configure(text=text)
            extra["usable"] = usable

    def chosen_extras(self, changed=False):
        """[(plugin info, its choice, the value)]. changed: only the ones that are different now."""
        return [(e["info"], e["choice"], e["value"]) for e in self.extras if e["info"].running and e["usable"]
                and (not changed or e["value"] != e["first"])]

    def close(self):
        if self.result is None:
            self._typed()           # (what's typed is kept too)
        super().close()

    def _menu_button(self, parent, build):
        """A button that says what's chosen, and opens a menu under it."""
        button = ttk.Button(parent, style="Eq.TButton", takefocus=0, width=40)

        def open_menu():
            button.menu = build()
            button.menu.tk_popup(button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())
        button.configure(command=open_menu)
        button.pack(anchor="w", fill="x")
        return button

    # ------------------------------------------------------------ the menus
    def _list_menu(self, use):
        return list_menu(self.app, self.win, use)

    def _source_menu(self):
        return self._list_menu(lambda view: self._set(source=view))

    def _last_menu(self):
        app, menu = self.app, tk.Menu(self.win, tearoff=0)
        menu.add_command(label="No matter which", command=lambda: self._set(last=None))
        playing = app.player.current
        if playing in app.meta:
            menu.add_command(label=f"“{app.meta[playing]['title']}” (playing now)", command=lambda: self._set(last=playing))
        menu.add_command(label="Choose a song…", command=self._choose_last)
        return menu

    def _choose_last(self):
        meta = self.app.meta
        item = lambda p: (p, meta[p]["title"], meta[p]["artist"] or meta[p]["album"])
        by_title = lambda p: meta[p]["title"].casefold()
        here = self.app._view_paths(self.choice["source"])
        answer = ask_over(self.win, Chooser(self.app, "Choose your last song", [item(p) for p in sorted(here, key=by_title)],
                                            [item(p) for p in sorted(self.app.library, key=by_title)]))
        if answer:
            self._set(last=answer[0])

    # ------------------------------------------------------------ the choices
    def _go_on(self):
        if self.choice.get("then") is None:
            self._set(then=(self.choice["source"],))

    def _set(self, **choice):
        self.choice.update(choice)
        self.goes_on.set(self.choice["then"] is not None)
        self._show_choices()
        if "then" not in choice:
            self._pick(again="source" in choice)

    def _show_choices(self):
        app, font = self.app, tkfont.nametofont(fonts.SMALL, self.win)
        name = lambda view: fonts.short(app._view_name(view), font, 230) + "  ▾"
        self.source.configure(text=name(self.choice["source"]))
        last, then = self.choice["last"], self.choice["then"]
        self.last.configure(text=fonts.short(app.meta[last]["title"], font, 230) + "  ▾" if last in app.meta
                            else "No matter which  ▾")
        self.then.configure(text=name(then[0]) if then is not None else "Choose a list  ▾")

    def _set_end(self, end, chosen):
        self.end = end
        self.choice["time"] = chosen
        self.when.set(wall(end, False))
        self._pick()

    def _typed(self):
        if self.when.get().strip() == wall(self.end, False):
            return "break"
        end = starts_at(self.when.get())
        if end is None:
            self.when.set(wall(self.end, False))
        else:
            self._set_end(end, wall(end, False))
        return "break"

    # ------------------------------------------------------------ the songs
    def _free(self):
        """(when the first song that's picked here can start, what plays until then)."""
        if self.running is not None:
            return self.app.soon_free()
        return time.time(), None

    def _pick(self, again=False):
        soon = self.app.make_soon(self.end, self.choice)
        if self.soon is not None and not again:
            soon.plan = self.soon.plan
        elif self.running is not None and self.soon is None:
            soon.plan, again = self.running.plan, False
        free, current = self._free()
        soon.played = self.running.played if self.running is not None else []
        if self.end - time.time() <= FAR:
            soon.pick(free, current, again)
        self.soon = soon
        self._show()

    def _show(self):
        soon, far = self.soon, self.end - time.time() > FAR
        free, _current = self._free()
        over, rows = soon.over_at(free)
        self.times.show(rows, soon.end, soon.last and soon.last[0])
        self.total.configure(text=f"{len(rows)} song{'' if len(rows) == 1 else 's'} · {clock(round(over - free))}" if rows else "")
        self.when_note.configure(text="in " + (f"{round(soon.left / 60)} minutes" if soon.left < 5400 else
                                               f"{soon.left / 3600:.1f} hours"))
        off, text = over - soon.end, ""
        if far:
            text = "That's more than 6 hours away. Is the time right?"
        elif not rows:
            text = "There are no songs here that fit in this time."
        elif soon.last is not None and rows[-1][1] != soon.last[0]:
            text = "There's no time for your last song."
        elif abs(off) > 2 * DRIFT:
            text = f"These songs don't fit better: the music ends {clock(abs(off))} {'too late' if off > 0 else 'early'}. " \
                   "A list with more songs works better."
        self.warning.configure(text=text)
        self.main_button.state(["!disabled" if rows and not far else "disabled"])
        self.other.state(["!disabled" if rows else "disabled"])

    def _look(self):
        """The time goes on while the window is open: change a song when it doesn't fit any more."""
        if self.soon.left <= 0:
            self.close()
            return
        if abs(self.soon.over_at(self._free()[0])[0] - self.soon.end - self.soon.off) > DRIFT:
            self._pick()
        else:
            self._show()
        self._show_extras()
        self._job = self.win.after(1000, self._look)

    def done(self):
        self._typed()
        if self.main_button.instate(["disabled"]):
            return
        self._pick()
        self.result = self.soon
        self.close()


class Over:
    """A small panel over the player, at the moon."""

    def __init__(self, app):
        self.app, self.frame = app, None
        app.root.bind("<Configure>", lambda e: e.widget is app.root and self.is_open and self._place(), add="+")
        app.root.bind_all("<ButtonPress-1>", self._click_anywhere, add="+")
        app.root.bind_all("<Escape>", lambda e: self._here(e) and not self.stays() and self.close(), add="+")

    @property
    def is_open(self):
        return self.frame is not None

    def can_show(self):
        """Is there something to show? Otherwise it closes."""
        return True

    def stays(self):
        """Does it stay when the user clicks somewhere else?"""
        return False

    def build(self, page):
        """Put what's in it in this frame."""

    def update(self):
        """What changes meanwhile."""

    def toggle(self):
        self.close() if self.is_open else self.show()

    def show(self):
        app = self.app
        if self.is_open or not self.can_show():
            return
        c = app._palette
        self.frame = tk.Frame(app.root, bg=c["BG"], highlightthickness=1, highlightbackground=c["TRACK_BG"], takefocus=1)
        page = ttk.Frame(self.frame, padding=(18, 14, 18, 16))
        page.pack()
        self.build(page)
        self.refresh()
        self._place()
        if not self.stays():
            self.frame.focus_set()

    def head(self, page, title):
        """The title, with a clock next to it."""
        head = ttk.Frame(page)
        head.pack(fill="x")
        ttk.Label(head, text=title, font=("Segoe UI Semibold", 13)).pack(side="left")
        self.clock = ttk.Label(head, font=("Segoe UI Semibold", 15), foreground=self.app._palette["ACCENT"])
        self.clock.pack(side="right", padx=(24, 0))

    def refresh(self):
        """Once a second or more, from the player."""
        if self.is_open:
            self.update() if self.can_show() else self.close()

    def _place(self):
        app, root = self.app, self.app.root
        root.update_idletasks()
        moon, width, height = app.sleep_btn, self.frame.winfo_reqwidth(), self.frame.winfo_reqheight()
        most_x, most_y = root.winfo_width() - width - MARGIN, root.winfo_height() - height - MARGIN
        x, y = most_x, most_y
        if moon.winfo_ismapped():
            x = moon.winfo_rootx() - root.winfo_rootx() + moon.winfo_width() // 2 - width // 2
            y = moon.winfo_rooty() - root.winfo_rooty() - height - MARGIN
            if y < 0:
                y = moon.winfo_rooty() - root.winfo_rooty() + moon.winfo_height() + MARGIN
        self.frame.place(x=max(MARGIN, min(x, most_x)), y=max(0, min(y, most_y)))
        self.frame.lift()

    def _here(self, event):
        if not self.is_open or not isinstance(event.widget, tk.Misc):
            return False
        try:
            return event.widget.winfo_toplevel() is self.app.root
        except (tk.TclError, KeyError):
            return False

    def _click_anywhere(self, event):
        if self._here(event) and not self.stays() and not str(event.widget).startswith(str(self.frame)) \
                and event.widget not in (self.app.sleep_btn, self.app.sleep_label):
            self.close()

    def close(self):
        if self.is_open:
            frame, self.frame = self.frame, None
            frame.destroy()


class SoonPanel(Over):
    """While it runs, like the equalizer."""

    def can_show(self):
        return self.app.soon is not None

    def build(self, page):
        app = self.app
        self.head(page, "Starting soon")
        self.starts = ttk.Label(page, style="Muted.TLabel", font=fonts.SMALL)
        self.starts.pack(anchor="w", pady=(0, 6))
        self.times = Times(page, app, 360, 7, fits=True)
        self.times.frame.pack()
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(12, 0))
        ttk.Button(row, text="5 min later", takefocus=0, command=lambda: app.soon_later(5)).pack(side="left")
        ttk.Button(row, text="Change…", takefocus=0, command=self._change).pack(side="left", padx=8)
        ttk.Button(row, text="Stop this", takefocus=0, command=app.stop_soon).pack(side="right")

    def _change(self):
        self.close()
        self.app.open_soon()

    def update(self):
        app, soon = self.app, self.app.soon
        self.clock.configure(text=clock(soon.left))
        free, _current = app.soon_free()
        playing = len(soon.played) - 1 if soon.played and app.player.current == soon.played[-1][1] else None
        text = f"Your stream starts at {wall(soon.end, False)}"
        if not app.player.is_playing and not soon.done:
            text += " · the music is paused"
        self.starts.configure(text=text)
        # (while it's paused the times would change every second: they're right again once it plays)
        rows = soon.over_at(free if app.player.is_playing else round(free, -1))[1]
        self.times.show(soon.played + rows, soon.end, soon.last and soon.last[0],
                        playing if playing is not None else len(soon.played))
        if self.frame.winfo_ismapped() and self.times.winfo_reqheight() != self.times.winfo_height():
            self._place()
