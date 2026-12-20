"""What plays now and what's waiting, and what the music does meanwhile."""

from .sounds import SoundError

STEP = 60                       # ms between looking how far the sounds are
TOGETHER = 8                    # most sounds at the same time


class Line:
    def __init__(self, plugin):
        self._plugin, self._api = plugin, plugin.api
        self.now = []           # [(sound, its Voice, for whom)]
        self.waiting = []       # [(sound, for whom)]
        self._music = None      # what was done with the music: "softer", "paused" or None
        self._ticking = False
        self._break = False     # was there a break the last time we looked?

    @property
    def busy(self):
        return bool(self.now or self.waiting)

    def play(self, sound, who=""):
        """Returns "playing", "waiting" or "" (the line is full, or it can't be played)."""
        choice = self._plugin.settings["more"]
        if choice == "replace":
            self.stop()
        elif self.now and (choice == "turn" or len(self.now) >= TOGETHER):
            if len(self.waiting) >= self._plugin.settings["most"]:
                self._api.flash("The line of sounds is full")
                return ""
            self.waiting.append((sound, who))
            self._changed()
            return "waiting"
        return "playing" if self._start(sound, who) else ""

    def listen(self, sound):
        """Only this one, right now: for the window where it's changed. Returns its Voice, or None."""
        self.stop()
        return self._start(sound, "")

    def stop(self):
        """Everything, also what's waiting."""
        self.waiting.clear()
        self._plugin.output.stop()
        self._changed()

    def forget(self, sound):
        """It's taken away: don't play it any more."""
        self.waiting = [w for w in self.waiting if w[0] is not sound]
        for other, voice, _who in self.now:
            if other is sound:
                voice.stop()

    def _start(self, sound, who):
        plugin, settings = self._plugin, self._plugin.settings
        try:
            data, gain = plugin.sounds.to_play(sound)
        except SoundError as exc:
            self._api.flash(f"“{sound['name']}” doesn't play: {exc}")
            return None
        device = settings["output"] or self._api.output
        self._quieter()
        voice = plugin.output.play(data, gain, settings["longest"], device, self._api.output)
        self.now.append((sound, voice, who))
        if not self._ticking:
            self._ticking = True
            self._break = bool(self._api.on_break)
            self._api.after(STEP, self._step)
        self._changed()
        return voice

    def _step(self):
        on_break = bool(self._api.on_break)
        if on_break and not self._break and self._plugin.settings["break"]:
            self.stop()
        self._break = on_break
        over = [n for n in self.now if n[1].over]
        self.now = [n for n in self.now if not n[1].over]
        if any(n[1].failed for n in over):
            self.waiting.clear()
            self._api.flash("The sounds have no output: choose one in Settings › Sound effects")
        while self.waiting and not self.now:
            self._start(*self.waiting.pop(0))
        if self.now:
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
        self.waiting.clear()
        self.now.clear()
        self._back()
