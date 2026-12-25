"""The music follows the scenes in OBS: each one can have a list or a last song, and a volume.

A row is what the user chose for a scene: {"music", "list", "song", "fade", "end", "wait", "volume"}. Only going to a
scene changes the music. The one that's on when OBS is found only sets its volume: otherwise opening the player in the
middle of a stream would start a list, or even end the stream.
"""

import os

from . import secret
from .connection import PORT, Connection
from .switching import KEYS

LEAVE, LIST, PAUSE, LAST, STOP = "leave", "list", "pause", "last", "stop"
ROW = {"music": LEAVE, "list": None, "song": None, "fade": 8, "end": False, "wait": 5, "volume": None}
SLOW = 2                    # seconds for another volume
FADE_OUT = 3                # seconds for “Fade out and stop”


class Scenes:
    def __init__(self, plugin):
        self.plugin, self.api = plugin, plugin.api
        self.connection = None
        self.state, self.text = "off", ""
        self.names = []             # of the scenes, in OBS's order
        self.now = None             # the one that's on
        self.streaming = False
        self._first = True          # the next scene we hear about was on already
        self._heard = False         # do we know if the stream is on?
        self._own = None            # what a scene started: (LIST, its id) or (LAST, path)
        self._before = None         # where the music was before that
        self._paused = False        # by a scene
        self._ending = False        # a scene asked to stop the music
        self._counting = False      # until the stream ends
        self.quiet = None           # going to this scene leaves the music as it is, see switching.py
        self.looking = False       # the user wants to choose from the scenes
        self._file = os.path.join(self.api.data_dir, "obs.dat")
        self.password = secret.load(self._file)
        self.api.on("songs_moved", self._moved)
        self.connect()

    @property
    def settings(self):
        return self.plugin.settings

    def row(self, name):
        return {**ROW, **(self.settings["scenes"].get(name) or {})}

    def change(self, name, **what):
        row = {**self.row(name), **what}
        scenes = dict(self.settings["scenes"])
        if row == ROW:
            scenes.pop(name, None)
        else:
            scenes[name] = row
        self.plugin.change(scenes=scenes)
        if "volume" in what and name == self.now and self.active:
            self._volume(row)

    @property
    def active(self):
        return self.settings["scenes_on"] and self.state == "connected" and (
            self.streaming or not self.settings["scenes_live"])

    # ------------------------------------------------------------ the connection
    def connect(self, password=None):
        """Connect (again), if the user wants this. password: a new one."""
        if password is not None and password != self.password:
            self.password = password
            secret.save(self._file, password, self.api.log)
        self.disconnect()
        if self._wanted:
            self.connection = Connection(self.password, self.settings["scenes_port"] or PORT)
            self._status("connecting")

    @property
    def _wanted(self):
        """Is the connection needed: for the music, or for golive.py or switching.py?"""
        settings = self.settings
        return settings["scenes_on"] or settings["soon_stream"] != "no" or any(settings[key] for key in KEYS) or bool(self.plugin.effects.wanted) or \
            self.looking and bool(self.password)

    def update(self, looking=False):
        """Connect or disconnect when that changed."""
        self.looking = self.looking or looking
        if self._wanted != (self.connection is not None):
            self.connect()

    def disconnect(self):
        if self.connection is not None:
            self.connection.stop()
            self.connection = None
        self._lost()
        self._status("off")

    def _lost(self):
        self._first, self._heard, self.streaming, self.now = True, False, False, None
        self._own = self._before = None
        self._paused = False
        self._stop_count()
        self.api.set_level(1, SLOW)

    def _status(self, state, text=""):
        self.state, self.text = state, text
        self._show()

    def _show(self):
        if self.plugin.window is not None:
            self.plugin.window.refresh_scenes()

    def step(self):
        """Several times a second: what did OBS say?"""
        connection = self.connection
        while connection is not None and connection is self.connection and not connection.events.empty():
            kind, *what = connection.events.get()
            if kind == "answer":
                self.plugin.effects.answered(*what)
            elif kind == "media_ended":
                self.plugin.effects.media_ended(what[0])
            elif kind == "muted":
                self.plugin.effects.mutes[what[0]] = what[1]
            elif kind == "recording":
                self.plugin.effects.recording = what[0]
            elif kind == "vcam":
                self.plugin.effects.vcam_on = what[0]
            elif kind == "status":
                if what[0] != "connected" and self.state == "connected":
                    self._lost()
                    self.plugin.effects.lost()
                if what[0] == "connected" and self.state != "connected":
                    self.api.after(0, self.plugin.effects.found)
                if what[0] != "connecting" or self.state in ("off", "password"):      # (no flashing while OBS is closed)
                    self._status(*what)
            elif kind == "scenes":
                self.names = what[0]
                self._show()
            elif kind == "scene":
                self._scene(what[0])
            elif kind == "renamed":
                self._renamed(*what)
            elif kind == "streaming":
                self._streaming(what[0])
            elif kind == "started":
                self.plugin.golive.answer(what[0])
            elif kind == "switched":
                self.plugin.switches.answer(what[0])
            elif kind == "ended":
                if what[0]:
                    self.api.log(f"OBS didn't end the stream: {what[0]}")
                    self.api.notify("Your stream is still on", "OBS didn't end it. End it yourself in OBS.")
                else:
                    self.api.flash("Your stream has ended")

    def _renamed(self, old, new):
        scenes = dict(self.settings["scenes"])
        if old in scenes:
            scenes[new] = scenes.pop(old)
            self.plugin.change(scenes=scenes)
        if self.now == old:
            self.now = new
        self.plugin.switches.renamed(old, new)

    def _moved(self, moved):
        """Files got another name."""
        scenes = {name: {**row, "song": moved.get(row.get("song"), row.get("song"))}
                  for name, row in self.settings["scenes"].items()}
        if scenes != self.settings["scenes"]:
            self.plugin.change(scenes=scenes)
        if self._own is not None and self._own[0] == LAST:
            self._own = (LAST, moved.get(self._own[1], self._own[1]))

    # ------------------------------------------------------------ what happens
    def live_changed(self):
        """The user changed “Only while I'm streaming”."""
        if self.now is not None:
            self._volume(self.row(self.now)) if self.active else self.api.set_level(1, SLOW)

    def _streaming(self, on):
        was, self.streaming = self.streaming, on
        heard, self._heard = self._heard, True
        if self.now is not None and on != was and self.settings["scenes_live"]:
            row = self.row(self.now)
            if not self.active:
                self.api.set_level(1, SLOW)
            elif heard and row["music"] not in (LAST, STOP):
                self._enter(self.now)           # the stream starts in this scene
            else:
                self._volume(row)
        if was and not on:
            self._stop_count()

    def _scene(self, name):
        if name == self.now:
            return
        first, self._first, self.now = self._first or name == self.quiet, False, name
        self.quiet = None
        self._show()
        if not self.active:
            return
        if first:
            self._volume(self.row(name))
        else:
            self._enter(name)

    def _volume(self, row):
        if row["volume"] is not None:
            self.api.set_level(row["volume"] / 100, SLOW)

    def _still(self):
        """Does what a scene started still play? (Not if the user chose something else.)"""
        if self._own is None:
            return False
        kind, what = self._own
        if kind == LIST:
            return self.api.playing_list == what
        song = self.api.current_song()
        return song is not None and song["path"] == what

    def _enter(self, name):
        api, row = self.api, self.row(name)
        self._volume(row)
        self._stop_count()
        if self._ending:
            self._ending = False
            api.keep_playing()
        soon = api.starting_soon
        if soon is not None and soon["left"] > 0:
            return                              # (those songs are picked to end on time)
        if not self._still():
            self._own = self._before = None
        paused, kind = self._paused, row["music"]
        self._paused = False
        if kind == LIST and api.list_name(row["list"]) is None:
            api.flash(f"The list for your scene “{name}” is gone")
            kind = LEAVE
        if kind == PAUSE:
            self._paused = api.pause() or paused
        elif kind == LIST:
            if api.playing_list == row["list"] and api.current_song() is not None:
                if paused:
                    api.resume()
                return
            before = self._before if self._own else None if soon is not None else api.place()
            if api.play_list(row["list"]):
                self._own, self._before = (LIST, row["list"]), before
        elif kind == LEAVE:
            before, self._own, self._before = self._before, None, None
            if before is not None and self.settings["scenes_back"] and api.go_back(before):
                return
            if paused:
                api.resume()
        else:
            if paused:
                api.resume()
            self._end(name, kind, row)

    def _end(self, name, kind, row):
        api, song = self.api, row["song"]
        if kind == LAST and song is not None and api.song(song) is None:
            api.flash("Your last song isn't in the library any more: the one that plays is the last one")
            song = None
        before = self._before if self._own else api.place()

        def done():
            """The music has stopped by itself."""
            self._ending = False
            self._own = self._before = None
            if row["end"] and self.now == name and self.streaming and self.active:
                self._counting = True
                api.count_down("Your stream ends in", "The music has stopped.", "Don't end it", row["wait"],
                               lambda: self._end_stream(name), self._stopped)
        ok = api.last_song(song, row["fade"], done) if kind == LAST else api.fade_out(FADE_OUT, done)
        if ok:
            self._ending = True
            if song is not None:
                self._own, self._before = (LAST, song), before
        elif row["end"] and self.streaming:
            api.flash("Nothing plays, so your stream isn't ended")

    def _stopped(self):
        self._counting = False

    def _stop_count(self):
        """(Not the one before the stream starts.)"""
        if self._counting:
            self.api.stop_count()

    def _end_stream(self, name):
        self._counting = False
        if self.now == name and self.streaming and self.connection is not None:
            self.api.log(f"ending the stream, as chosen for the scene “{name}”")
            self.connection.end_stream()

    def close(self):
        self.disconnect()
