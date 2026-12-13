"""Discord status plugin: the song that's playing, on the user's Discord profile.

    connection.py  talks to the Discord app on this PC
    window.py      the window: what to show, and how it looks
    logo.png       the picture on the profile (Discord gets it from GitHub, see LOGO)
"""

import time

from .connection import Connection
from .window import StatusWindow

# The application on https://discord.com/developers/applications. Its name is what shows after
# "Listening to". This number isn't a secret.
APPLICATION = "1581623173021962352"
LOGO = "https://raw.githubusercontent.com/Zerdardian/Music-App/main/plugins/discord/logo.png"
DEFAULTS = {"on": True,
            "artist": True,
            "album": True,
            "progress": True,
            "paused": True,         # also show it while paused
            "list": "title"}        # in the list of people: title, artist or name (of the application)
LIST = {"name": 0, "artist": 1, "title": 2}         # Discord's numbers
LONGEST = 128                       # characters Discord takes
PAUSED = 10 * 60                    # seconds; paused for longer: nothing shows
JUMP = 1500                         # milliseconds; a smaller difference isn't worth sending


def fit(text):
    """A text of the length Discord takes: 2 to 128 characters (an emoji counts as two)."""
    text = " ".join(text.split())
    if len(text.encode("utf-16-le")) > LONGEST * 2:
        text = text.encode("utf-16-le")[:LONGEST * 2 - 2].decode("utf-16-le", "ignore").rstrip() + "…"
    return text + "\u200b" if len(text) == 1 else text      # (an invisible character)


class Status:
    def __init__(self, api):
        self.api = api
        self.settings = {**DEFAULTS, **api.load_settings({})}
        self.window = None
        self.connection = Connection(APPLICATION, api.log)
        self.activity = None            # what shows on Discord
        self._start = None              # when the song would have started, in milliseconds
        self._played = 0.0              # when it was last playing
        self._switch()
        self._tick()

    def _switch(self):
        if self.settings["on"] and APPLICATION:
            self.connection.start()
        else:
            self.connection.stop()

    def change(self, **settings):
        self.settings.update(settings)
        self.api.save_settings(self.settings)
        self._switch()
        self.update()

    def _tick(self):
        self.update()
        self.api.after(500, self._tick)

    def update(self):
        self.activity = self._make(self.api.current_song())
        self.connection.show(self.activity)
        if self.window is not None:
            self.window.refresh()

    def _make(self, song):
        choice = self.settings
        if song is None or not choice["on"]:
            self._start = None
            return None
        if song["playing"]:
            self._played = time.monotonic()
        elif not choice["paused"] or not self._played or time.monotonic() - self._played > PAUSED:
            return None                 # (not played yet: the player was only just opened)
        activity = {"type": 2, "details": fit(song["title"]) or "Unknown song",
                    "assets": {"large_image": LOGO}, "instance": False}
        artist, album = fit(song["artist"] or ""), fit(song["album"] or "")
        if choice["artist"] and artist and artist.lower() != "unknown artist":
            activity["state"] = artist
        show = choice["list"]
        activity["status_display_type"] = LIST["title" if show == "artist" and "state" not in activity else show]
        if not song["playing"]:
            activity["assets"]["large_text"] = "Paused"
        elif choice["album"] and album and album.lower() != "unknown album":
            activity["assets"]["large_text"] = album
        if song["playing"] and choice["progress"] and song["length"]:
            start = round((time.time() - song["position"]) * 1000)
            if self._start is None or abs(start - self._start) > JUMP:
                self._start = start
            activity["timestamps"] = {"start": self._start, "end": self._start + round(song["length"] * 1000)}
        return activity

    # ------------------------------------------------------------ window
    def open(self):
        if self.window is not None:
            self.window.lift()
        else:
            self.window = StatusWindow(self)

    def close(self):
        self.connection.stop()
        if self.window is not None:
            self.window.close()


_plugin = None


def activate(api):
    global _plugin
    _plugin = Status(api)
    api.add_sidebar_item("Discord status", _plugin.open)


def deactivate(api):
    if _plugin is not None:
        _plugin.close()
