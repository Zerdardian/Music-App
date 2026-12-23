"""Music for a game (see core/games.py): what the player does when a game starts and closes. Settings › Games.

While a game runs, the list the music plays from becomes the game's music (its soundtrack, or a list chosen for it).
Up next (such as song requests) still goes first: it always does. Starting soon, Break and the ending of a stream
win: the game's music waits for them. When the game closes, the music goes back to what played before, unless the
user chose something else in the meantime.
"""

import queue
import random

from .core import games as G
from .core.filenames import is_steam

TWITCH_EVERY = 25           # ticks (5 s) between two looks at the Twitch category


class GameMusic:
    def __init__(self, app, path):
        self.app = app
        self.store = G.GameStore(path)
        self.events = queue.Queue()     # from the watcher's thread
        self.watcher = G.Watcher(self.store, self.events.put)
        self.watcher.told = self._told
        self.game = None                # (key, name, how) of the game that runs now
        self.playing = None             # what the player did for it: {"view", "before": {…}, "name"}, or None
        self._ignored = None            # Undo: this game's music isn't wanted (until it closes)
        self._program_game = None       # what the watcher says
        self._ticks = 0

    def start(self):
        self.watcher.start()

    def close(self):
        self.watcher.close()

    # ------------------------------------------------------------ which game runs
    def tick(self):
        """(From the app's tick, ~5 a second.)"""
        while True:
            try:
                self.events.get_nowait()()
            except queue.Empty:
                break
        self._ticks += 1
        if self._ticks % TWITCH_EVERY == 0:
            self._decide()

    def _told(self, key, name, how):
        self._program_game = (key, name, how) if key else None
        self._decide()

    def twitch_category(self):
        """The category on Twitch while live, or ""."""
        info = self.app.plugins.plugins.get("twitch")
        extras = info.api._shared.get("extras") if info is not None and info.running else None
        if extras is None or getattr(extras, "live", False) is not True:
            return ""
        return str(getattr(extras, "stream", {}).get("game") or "")

    def _decide(self):
        found = self._program_game
        if found is None:
            category = self.twitch_category()
            if category:
                key = self.store.by_name(category)
                if key is not None:
                    found = (key, self.store.name_of(key), "twitch")
                elif self.soundtrack_of(category) is not None:
                    found = ("twitch:" + G.simple(category), category, "twitch")
        if (found and found[0]) == (self.game and self.game[0]):
            return
        if self.game is not None:
            self._closed()
        self.game = found
        if found is not None:
            self.store.seen(*found)
            self._started()
        self._refresh_page()

    # ------------------------------------------------------------ its music
    def soundtrack_of(self, name):
        app = self.app
        return G.soundtrack(name, app.album_rows, is_steam)

    def view_of(self, game):
        """The view (list) its music comes from, and how to name it; (None, why) without music."""
        app, music = self.app, game.get("music", "auto")
        if music == "auto":
            key = self.soundtrack_of(game["name"])
            return (key, "its soundtrack") if key is not None else (None, "no soundtrack found")
        if music.startswith("album:"):
            key = tuple(G_json(music[6:]))
            return (key, "its soundtrack") if key in app.album_rows else (None, "that album isn't there")
        if music.startswith("list:"):
            name = music[5:]
            return (name, f"the playlist {name}") if name in app.playlists else (None, "that playlist isn't there")
        if music.startswith("smart:"):
            name = music[6:]
            return (("smart", name), f"the smart playlist {name}") if name in app.smart else (None, "that playlist isn't there")
        if music.startswith("mood:"):
            name = music[5:]
            return (("mood", name), f"the mood {name}") if name in app.moods.names else (None, "that mood isn't there")
        return None, "nothing" if music == "none" else "Stream helper decides"

    def busy(self):
        """Starting soon, a break or the ending of a stream: those choose the music."""
        app = self.app
        return app.soon is not None or bool(app.breaks.on) or bool(app.ending.on)

    def _started(self):
        app, rules = self.app, self.store.rules
        key, name, _how = self.game
        if not rules["on"] or self._ignored == key or self.busy():
            return
        view, what = self.view_of(self.store.games.get(key, {"name": name}))
        if view is None:
            return
        songs = app._view_paths(view)
        if not songs:
            return
        player = app.player
        playing = player.current is not None and player.is_playing
        if playing and rules["if_playing"] == "idle":
            return
        self.playing = {"view": view, "name": name, "before": {
            "src": app.queue_src, "path": player.current, "pos": player.position, "playing": playing,
            "shuffle": app.shuffle.get(), "volume": app.volume_var.get()}}
        if rules["shuffle"]:
            app.shuffle.set(True)
        if rules["volume"] != "as":
            self._volume(int(rules["volume"]))
        if not playing or rules["if_playing"] == "now":
            app.play_path(random.choice(songs) if app.shuffle.get() else songs[0], view)
            when = ""
        else:
            self._after_this_song(view, None)
            when = " after this song"
        app._save_state()
        app._flash_undo(f"{name} started · {what}{', shuffled' if rules['shuffle'] else ''}{when}", self.undo)

    def _after_this_song(self, view, path):
        """After the song that plays now, the music carries on in this list: after this path, or from its start."""
        app = self.app
        app.queue_src = view
        songs = app._view_paths(view)
        app._carry_on = songs.index(path) if path in songs else -1

    def _volume(self, value):
        app = self.app
        app.volume_var.set(value)
        app.player.volume = value / 100

    def _closed(self):
        app, rules, now = self.app, self.store.rules, self.playing
        self.playing, self._ignored = None, None
        if now is None:
            return
        before = now["before"]
        if rules["volume"] != "as":
            self._volume(before["volume"])
        app.shuffle.set(before["shuffle"])
        if app.queue_src != now["view"] or self.busy():
            return                      # the user chose other music meanwhile (or the stream does): that stays
        if rules["after"] == "keep":
            return
        if rules["after"] == "stop" or not before["playing"]:
            if app.player.is_playing:
                app.set_sleep("song")
            return
        if before["path"] not in app.meta:
            return
        if rules["if_playing"] == "now" or not app.player.is_playing:
            if app.play_path(before["path"], before["src"]) and before["pos"] > 2:
                app.player.seek(before["pos"])
        else:
            self._after_this_song(before["src"], before["path"])
        app._save_state()

    def undo(self):
        """Undo under the message: the music goes back now, and this game is left alone until it closes."""
        if self.playing is None or self.game is None:
            return
        self._ignored = self.game[0]
        rules = dict(self.store.rules)
        self.store.rules.update(after="back", if_playing="now")
        try:
            self._closed()
        finally:
            self.store.rules.update(after=rules["after"], if_playing=rules["if_playing"])
        self._ignored = self.game[0]

    # ------------------------------------------------------------ Settings › Games
    def _refresh_page(self):
        window = self.app.settings_window
        page = getattr(window, "games_page", None) if window is not None else None
        if page is not None:
            page.refresh()

    def set_music(self, key, music):
        self.store.set_music(key, music)
        self._refresh_page()

    def add_program(self, path):
        key = self.store.add_program(path)
        self._refresh_page()
        return key

    def remove(self, key):
        self.store.remove(key)
        self._refresh_page()


def G_json(text):
    import json
    try:
        value = json.loads(text)
    except ValueError:
        return ()
    return value if isinstance(value, list) and len(value) == 3 else ()
