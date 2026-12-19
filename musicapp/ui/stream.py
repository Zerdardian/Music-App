"""For streams: a break ("Be right back") with a countdown, and the end of the music: one last song that fades out, or
fading out right now. A break is started from the menu of the moon or the Stream Deck, the end by a plugin (the OBS
overlay, when the user goes to a scene). MusicApp has one of each: `breaks` and `ending`.
"""

import random
import time
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from ..core.soon import clock
from . import fonts
from .playlistfiles import _Dialog
from .soon import Over, list_menu

MINUTES = (3, 5, 10, 15)
MOST = 180                  # minutes
TEXT = "Be right back"
LONGEST_TEXT = 60
FADE_TO = 1.0               # seconds; the song that plays fades out this long when a list or the last song starts


# ---------------------------------------------------------------- where the music was
def place(app):
    """Where the music is now, for go_back() later. None: nothing plays."""
    if app.breaks.before is not None and app.queue_src == app.breaks.view:
        return app.breaks.before            # (the music from before the break, not that of the break)
    path = app.player.current
    if path is None:
        return None
    return {"path": path, "position": app.player.position, "source": app.queue_src, "queued": app._playing_queued,
            "at": app._queue_pos, "playing": app.player.is_playing}


def go_back(app, before):
    """Go on with that music, at the same spot of the same song."""
    if before is None or not app._valid_view(before["source"]):
        return False

    def start():
        if not app.play_path(before["path"], before["source"], queued=before["queued"]):
            return
        app.queue_src, app._queue_pos = before["source"], before["at"]
        if before["position"] > 3:
            app.player.seek(before["position"])
        if not before["playing"]:
            app.player.toggle_pause(soft=False)
        app._update_now_playing()
    fade_to(app, start)
    return True


def fade_to(app, start):
    """Fade out the song that plays, and then start(): that plays another one."""
    def go():
        old = app.player.current
        was_playing = app.player.is_playing
        if was_playing:
            app.player.toggle_pause(soft=False)     # (silent already: without this it would be heard once more)
        app.player.glide("end", 1.0)
        start()
        if was_playing and app.player.paused and app.player.current == old:
            app.player.toggle_pause()               # (the other one can't be played)
        app._update_play_button()
    if app.player.is_playing:
        app.player.glide("end", 0.0, FADE_TO, go)
    else:
        go()


def play_list(app, view):
    """A list from its start, or from any song when shuffle is on. False if there's nothing in it."""
    songs = [p for p in app._view_paths(view) if p not in app._broken]
    if not songs:
        return False
    first = random.choice(songs) if app.shuffle.get() else songs[0]
    if app.soon is not None and app.soon.left <= 0:
        app.soon.done = True        # (its last song still played, and may not stop the music anymore)
    fade_to(app, lambda: app.play_path(first, view))
    return True


# ---------------------------------------------------------------- a break
class Breaks:
    """The break that's on, if there is one. After its time nothing happens by itself: it's over when the user says."""

    def __init__(self, app):
        self.app = app
        self.choice = {"minutes": 5, "text": TEXT, "list": None}        # list: None to go on, or (view,)
        self.on = None          # {"began", "end", "text"}
        self.view = self.before = None      # the list that plays meanwhile, and where the music was
        self.panel = BreakPanel(app)

    @property
    def left(self):
        return max(0.0, self.on["end"] - time.time())

    def load(self, saved, view_from_json):
        if isinstance(saved, dict):
            minutes, text, view = saved.get("minutes"), saved.get("text"), saved.get("list")
            if isinstance(minutes, (int, float)) and 0 < minutes <= MOST:
                self.choice["minutes"] = minutes
            if isinstance(text, str):
                self.choice["text"] = text[:LONGEST_TEXT]
            if isinstance(view, list) and len(view) == 1:
                self.choice["list"] = (view_from_json(view[0]),)

    def saved(self, view_to_json):
        return {**self.choice, "list": self.choice["list"] and [view_to_json(self.choice["list"][0])]}

    def open(self):
        """“Break…” in the menu of the moon."""
        dialog = BreakDialog(self.app, dict(self.choice))
        choice = dialog.ask()
        if choice is not None:
            self.choice = choice
            self.start()
        elif dialog.kept != dialog.first:       # closed without starting: what was changed is there the next time
            self.choice = dialog.kept
        else:
            return
        self.app._save_state()

    def start(self, minutes=None):
        """Start it with what was chosen last. False if it can't now."""
        app = self.app
        if app._soon_plays():
            app._flash("Not while your “starting soon” music plays")
            return False
        if self.on is not None:
            return False
        if app.soon is not None:
            app.stop_soon()
        if app.sleep is not None:
            app.set_sleep("off")
        now = time.time()
        self.on = {"began": now, "end": now + 60 * (minutes or self.choice["minutes"]), "text": self.choice["text"]}
        view = self.choice["list"]
        if view is not None and app._valid_view(view[0]) and view[0] != app.queue_src and not app.ending.on:
            before = place(app)
            if play_list(app, view[0]):
                self.view, self.before = view[0], before
        self._changed()
        return True

    def more(self, minutes):
        if self.on is not None:
            self.on["end"] = max(self.on["end"], time.time()) + 60 * minutes
            self._changed()

    def stop(self):
        """The user is back."""
        if self.on is None:
            return
        app, view, before = self.app, self.view, self.before
        self.on = self.view = self.before = None
        if before is not None and app.queue_src == view and not app.ending.on and app.player.current is not None:
            go_back(app, before)            # (not if they chose other music meanwhile, or stopped it)
        self._changed()

    def toggle(self, minutes=None):
        if self.on is None:
            return self.start(minutes)
        self.stop()
        return True

    def step(self):
        """With every tick of the player."""
        if self.on is not None:
            self.app._update_sleep_button()
            self.panel.refresh()

    def _changed(self):
        self.app._update_sleep_button()
        self.panel.refresh()


class BreakDialog(_Dialog):
    """How long, the text for the viewers, and the music. Returns the choice, or None."""

    def __init__(self, app, choice):
        super().__init__(app, "Break")
        c = self.colors
        self.choice = choice
        if choice["list"] is not None and not app._valid_view(choice["list"][0]):
            choice["list"] = None
        self.heading("Take a break")
        self.section("How long")
        row = ttk.Frame(self.page)
        row.pack(anchor="w")
        self.minutes = tk.StringVar(self.win, f"{choice['minutes']:g}")
        for n in MINUTES:
            ttk.Button(row, text=f"{n} min", style="Eq.TButton", takefocus=0, width=0,
                       command=lambda n=n: self.minutes.set(str(n))).pack(side="left", padx=(0, 6))
        self._entry(row, self.minutes, 5).pack(side="left")
        ttk.Label(row, text="minutes", style="Muted.TLabel").pack(side="left", padx=8)
        self.section("Text in OBS")
        self.text = tk.StringVar(self.win, choice["text"])
        self._entry(self.page, self.text, 46).pack(anchor="w", fill="x")
        self.section("Music")
        self.other = tk.BooleanVar(self.win, choice["list"] is not None)
        ttk.Radiobutton(self.page, text="Go on with what's playing", variable=self.other, value=False, takefocus=0,
                        command=lambda: self._use(None)).pack(anchor="w")
        ttk.Radiobutton(self.page, text="Play a list, and go back after", variable=self.other, value=True, takefocus=0,
                        command=self._other).pack(anchor="w", pady=(4, 6))
        self.list = ttk.Button(self.page, style="Eq.TButton", takefocus=0, command=self._menu)
        self.list.pack(fill="x")
        self.buttons("Start the break", cancel="Close")
        self._show()
        self._check()
        self.minutes.trace_add("write", lambda *a: self._check())
        self.first = self.kept = self._now()

    def _entry(self, parent, var, width):
        c = self.colors
        box = tk.Frame(parent, bg=c["PANEL"])
        tk.Entry(box, textvariable=var, width=width, bg=c["PANEL"], fg=c["FG"], insertbackground=c["FG"], relief="flat",
                 font=("Segoe UI", 10)).pack(fill="x", padx=8, pady=5)
        return box

    def _number(self):
        try:
            minutes = float(self.minutes.get().strip().replace(",", "."))
        except ValueError:
            return None
        return minutes if 0 < minutes <= MOST else None

    def _check(self):
        self.main_button.state(["!disabled" if self._number() else "disabled"])

    def _menu(self):
        self.list.menu = list_menu(self.app, self.win, lambda view: self._use((view,)))
        self.list.menu.tk_popup(self.list.winfo_rootx(), self.list.winfo_rooty() + self.list.winfo_height())

    def _other(self):
        if self.choice["list"] is None:
            self._menu()
            self.other.set(self.choice["list"] is not None)

    def _use(self, view):
        self.choice["list"] = view
        self.other.set(view is not None)
        self._show()

    def _show(self):
        view, font = self.choice["list"], tkfont.nametofont(fonts.SMALL, self.win)
        self.list.configure(text=(fonts.short(self.app._view_name(view[0]), font, 260) if view else "Choose a list") + "  ▾")

    def _now(self):
        """What's chosen now."""
        return {"minutes": self._number() or self.choice["minutes"], "text": " ".join(self.text.get().split())[:LONGEST_TEXT],
                "list": self.choice["list"]}

    def done(self):
        if self._number():
            self.result = self._now()
            self.close()

    def close(self):
        self.kept = self._now()
        super().close()


class BreakPanel(Over):
    """Over the player during a break, when the moon is clicked."""

    def can_show(self):
        return self.app.breaks.on is not None

    def build(self, page):
        breaks = self.app.breaks
        self.head(page, "On a break")
        self.sub = ttk.Label(page, style="Muted.TLabel", font=fonts.SMALL)
        self.sub.pack(anchor="w", pady=(0, 10))
        row = ttk.Frame(page)
        row.pack(fill="x")
        for n in (1, 5):
            ttk.Button(row, text=f"{n} min more", takefocus=0, command=lambda n=n: breaks.more(n)).pack(
                side="left", padx=(0, 8))
        ttk.Button(row, text="I'm back", style="Accent.TButton", takefocus=0, command=breaks.stop).pack(
            side="right", padx=(40, 0))

    def update(self):
        on = self.app.breaks.on
        self.clock.configure(text=clock(self.app.breaks.left + .9))
        text = on["text"]
        self.sub.configure(text=("Time's up. " if on["end"] <= time.time() else "") +
                           (f"Viewers see “{text}”" if text else "Viewers see the time"))


# ---------------------------------------------------------------- the end of the music
class Ending:
    """One last song, or fading out right now; then the music stops. The user playing something else, or pressing Next
    or Stop, turns it off again."""

    def __init__(self, app):
        self.app = app
        self.on = None          # {"path", "fade": seconds, "done": called when the music has stopped by itself}
        self.panel = EndingPanel(app)
        self.count = None       # what counts down after that: {"title", "text", "button", "end", "done", "stopped"}

    @property
    def left(self):
        """Seconds until the music stops, or None if the last song doesn't play yet."""
        player = self.app.player
        if self.on is None or player.current != self.on["path"]:
            return None
        return max(0.0, player.length - player.position)

    def last_song(self, path=None, fade=8, done=None):
        """path: the last song; None: the one that plays now. False if nothing plays, or there's no such song."""
        app = self.app
        current = app.player.current
        if path is not None and path not in app.meta:
            path = None
        if path is None and current is None:
            return False
        self._take_over()
        song = path or current
        self.on = {"path": song, "fade": fade, "done": done}
        if song != current or app.player.finished():
            def start():
                if self.on is None or self.on["path"] != song:
                    return                  # (turned off meanwhile)
                if not app.play_path(song, app.queue_src, queued=True):
                    self._cant(current)
            fade_to(app, start)
        self._changed()
        return True

    def _cant(self, current):
        """The last song can't be played: the one that plays is the last one then."""
        app = self.app
        if current is not None and app.player.current == current:
            app._flash("Your last song can't be played, so this is the last one", 8000)
            self.on["path"] = current
        else:
            self.cancel()

    def fade_out(self, seconds=3, done=None):
        """The music fades away now, and stops. False if nothing plays."""
        app = self.app
        if not app.player.is_playing:
            return False
        self._take_over()
        self.on = on = {"path": app.player.current, "fade": 0, "done": done}

        def silent():
            if self.on is on:
                if app.player.is_playing:
                    app.player.toggle_pause(soft=False)
                    self._over()
                else:                       # paused by the user meanwhile
                    self.cancel()
        app.player.glide("end", 0.0, seconds, silent)
        self._changed()
        return True

    def _take_over(self):
        app = self.app
        self.cancel()
        if app.soon is not None:
            app.stop_soon()
        if app.sleep is not None:
            app.set_sleep("off")
        app._tail = app._tail_asked = None

    def cancel(self):
        """Don't stop after all."""
        if self.on is not None:
            self.on = None
            self.app.player.glide("end", 1.0, .5)
            self._changed()

    def stopped(self):
        """The user stopped the music."""
        self.on = None
        self.app.player.glide("end", 1.0, 1)
        self._changed()

    def new_song(self, path):
        self.app.player.glide("end", 1.0)       # (also when the user starts one while another was fading out)
        if self.on is not None and path != self.on["path"]:
            self.cancel()

    def step(self):
        """With every tick of the player."""
        on, player = self.on, self.app.player
        if on is not None and on["fade"] and player.current == on["path"] and player.length:
            left = player.length - player.position
            if player.is_playing:
                fade = min(on["fade"], player.length / 2)
                player.glide("end", min(1.0, max(0.0, (left - .2) / fade)) if left < fade else 1.0)
        if self.count is not None and time.time() >= self.count["end"]:
            count, self.count = self.count, None
            self._changed()
            count["done"]()
        if on is not None or self.count is not None:
            self.app._update_sleep_button()
            self.panel.refresh()

    def finished(self):
        """The song that played is over. True if that was the last one."""
        if self.on is None or self.app.player.current != self.on["path"]:
            return False
        self._over()
        return True

    def _over(self):
        on, self.on = self.on, None
        self.app.stop()
        self.app.player.glide("end", 1.0)
        self.app._update_play_button()
        self._changed()
        if on["done"] is not None:
            on["done"]()

    # ------------------------------------------------------------ something that happens after it
    def count_down(self, title, text, button, seconds, done, stopped=None):
        """Show a small panel that counts down, and then done(). The button, or stop_count(), stops it: stopped()."""
        self.stop_count()
        self.count = {"title": title, "text": text, "button": button, "end": time.time() + seconds, "done": done,
                      "stopped": stopped}
        self.panel.close()
        self.panel.show()
        self._changed()

    def stop_count(self):
        if self.count is not None:
            count, self.count = self.count, None
            self._changed()
            if count["stopped"] is not None:
                count["stopped"]()

    def _changed(self):
        self.app._update_sleep_button()
        self.panel.refresh()


class EndingPanel(Over):
    """The last song and what comes after it."""

    def can_show(self):
        return self.app.ending.on is not None or self.app.ending.count is not None

    def stays(self):
        return self.app.ending.count is not None        # (something happens in a few seconds: don't hide that)

    def build(self, page):
        ending = self.app.ending
        self.about = ending.count
        count = ending.count
        self.head(page, count["title"] if count else "Last song")
        ttk.Label(page, style="Muted.TLabel", font=fonts.SMALL, text=count["text"] if count else
                  "The music stops after this song.").pack(anchor="w", pady=(0, 10))
        ttk.Button(page, text=count["button"] if count else "Go on after it", style="Accent.TButton", takefocus=0,
                   command=ending.stop_count if count else ending.cancel).pack(anchor="w")
        ttk.Frame(page, width=300).pack()           # (at least this wide)

    def update(self):
        ending = self.app.ending
        if self.about is not ending.count:      # (the song is over, and now it counts down)
            self.close()
            self.show()
            return
        left = ending.left if ending.count is None else ending.count["end"] - time.time() + .9
        self.clock.configure(text="" if left is None else clock(left))
