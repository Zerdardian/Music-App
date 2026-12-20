"""What plays now and what's waiting, and what the music does meanwhile."""

from typing import Any, Callable, NamedTuple, Optional

from .sounds import SoundError

STEP = 60                       # ms between looking how far the sounds are
TOGETHER = 8                    # most sounds at the same time


class Item(NamedTuple):
    """A sound that was asked for."""
    sound: dict
    who: str = ""               # the viewer, "": the user
    source: str = "you"         # you, points or chat; listen: in the window where it's changed
    rolled: bool = False        # was it picked at random?
    answer: Optional[Callable] = None       # answer(""): it plays; answer(why): it doesn't: full, broken or stopped


class Playing(NamedTuple):
    sound: dict
    voice: Any
    who: str
    alert: int                  # its number in OBS, 0: none


class Line:
    def __init__(self, plugin):
        self._plugin, self._api = plugin, plugin.api
        self.now = []           # [Playing]
        self.waiting = []       # [Item]
        self._rolling = None    # (Item, the number of its alert): names roll by in OBS, then it plays
        self._unsure = []       # [(voice, Item)] of those that just started: can it be heard?
        self._music = None      # what was done with the music: "softer", "paused" or None
        self._ticking = False
        self._break = False     # was there a break the last time we looked?

    @property
    def busy(self):
        return bool(self.now or self.waiting or self._rolling)

    def play(self, sound, who="", source="you", rolled=False, answer=None):
        """Returns "playing", "waiting" or "" (the line is full, or it can't be played)."""
        item, choice = Item(sound, who, source, rolled, answer), self._plugin.settings["more"]
        if choice == "replace":
            self.stop()
        elif self._rolling or self.now and (choice == "turn" or len(self.now) >= TOGETHER):
            if len(self.waiting) >= self._plugin.settings["most"]:
                if source == "you":
                    self._api.flash("The line of sounds is full")
                self._answer(item, "full")
                return ""
            self.waiting.append(item)
            self._changed()
            return "waiting"
        return "playing" if self._begin(item) else ""

    def listen(self, sound):
        """Only this one, right now: for the window where it's changed. Returns its Voice, or None."""
        self.stop()
        return self._start(Item(sound, source="listen"), 0)

    def stop(self):
        """Everything, also what's waiting."""
        waiting, self.waiting = self.waiting, []
        if self._rolling:
            waiting.insert(0, self._rolling[0])
            self._plugin.alert.end(self._rolling[1])
            self._rolling = None
        for playing in self.now:
            self._plugin.alert.end(playing.alert)
        self._plugin.output.stop()
        for item in waiting:
            self._answer(item, "stopped")
        self._changed()

    def forget(self, sound):
        """It's taken away: don't play it any more."""
        gone = [item for item in self.waiting if item.sound is sound]
        self.waiting = [item for item in self.waiting if item.sound is not sound]
        if self._rolling and self._rolling[0].sound is sound:
            gone.append(self._rolling[0])
            self._plugin.alert.end(self._rolling[1])
            self._rolling = None
        for playing in self.now:
            if playing.sound is sound:
                playing.voice.stop()
        for item in gone:
            self._answer(item, "stopped")

    @staticmethod
    def _answer(item, why):
        if item.answer is not None:
            item.answer(why)

    # ------------------------------------------------------------ starting one
    def _broken(self, item, exc):
        self._api.flash(f"“{item.sound['name']}” doesn't play: {exc}")
        self._answer(item, "broken")

    def _begin(self, item):
        """Play it, after names have rolled by in OBS if it was picked at random. Returns False if it can't be played."""
        try:
            data, _gain = self._plugin.sounds.to_play(item.sound)
        except SoundError as exc:
            self._broken(item, exc)
            return False
        seconds, longest = len(data) / self._plugin.rate, self._plugin.settings["longest"]
        alert, wait = self._plugin.alert.show(item, min(seconds, longest) if longest else seconds)
        if not wait:
            return self._start(item, alert) is not None
        rolling = self._rolling = (item, alert)

        def rolled():
            if self._rolling is rolling:        # (not stopped meanwhile)
                self._rolling = None
                self._start(item, alert)
        self._api.after(int(wait * 1000), rolled)
        self._tick()
        self._changed()
        return True

    def _start(self, item, alert):
        plugin, settings, sound = self._plugin, self._plugin.settings, item.sound
        try:
            data, gain = plugin.sounds.to_play(sound)
        except SoundError as exc:
            plugin.alert.end(alert)
            self._broken(item, exc)
            return None
        device = settings["output"] or self._api.output
        self._quieter()
        voice = plugin.output.play(data, gain, settings["longest"], device, self._api.output)
        self.now.append(Playing(sound, voice, item.who, alert))
        if item.answer is not None:
            self._unsure.append((voice, item))
        self._tick()
        self._changed()
        return voice

    def _tick(self):
        if not self._ticking:
            self._ticking = True
            self._break = bool(self._api.on_break)
            self._api.after(STEP, self._step)

    def _step(self):
        on_break = bool(self._api.on_break)
        if on_break and not self._break and self._plugin.settings["break"]:
            self.stop()
        self._break = on_break
        unsure, self._unsure = self._unsure, []
        for voice, item in unsure:
            if voice.started or voice.over:
                self._answer(item, "broken" if voice.failed and not voice.started else "")
            else:
                self._unsure.append((voice, item))
        over = [n for n in self.now if n.voice.over]
        self.now = [n for n in self.now if not n.voice.over]
        if any(n.voice.failed for n in over):
            waiting, self.waiting = self.waiting, []
            for item in waiting:
                self._answer(item, "broken")
            for playing in over:
                self._plugin.alert.end(playing.alert)
            self._api.flash("The sounds have no output: choose one in Settings › Sound effects")
        while self.waiting and not self.now and not self._rolling:
            self._begin(self.waiting.pop(0))
        if self.now or self._rolling or self._unsure:
            self._api.after(STEP, self._step)
        else:
            self._ticking = False
            self._back()
        if over:
            self._changed()
        self._plugin.moved()

    # ------------------------------------------------------------ the music
    def _quieter(self):
        choice = self._plugin.settings["music"]
        if self._music is not None or choice == "same":
            return
        if choice == "pause":
            self._music = "paused" if self._api.pause() else None
        else:
            self._music = "softer"
            self._api.set_level(int(choice) / 100, 0.3)

    def _back(self):
        if self._music == "softer":
            self._api.set_level(1, 1.2)
        elif self._music == "paused":
            self._api.resume()
        self._music = None

    def _changed(self):
        self._plugin.line_changed()

    def close(self):
        waiting = ([self._rolling[0]] if self._rolling else []) + self.waiting
        self.waiting, self._rolling = [], None
        for playing in self.now:
            self._plugin.alert.end(playing.alert)
        self.now.clear()
        for item in waiting:
            self._answer(item, "stopped")
        self._back()
