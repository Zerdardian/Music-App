"""Starting the stream in OBS, for “Starting soon…” in the menu of the moon: right away, so viewers see the countdown, or
when the countdown ends. A panel counts down before it, with a button to stop it."""

import time

NO, NOW, END = "no", "now", "end"
CHOICES = {NO: "I start it myself", NOW: "Start it right away", END: "Start it when the countdown ends"}
WAIT = 5                    # seconds to change your mind, for “right away”
BEFORE = 10                 # the same at the end of the countdown
LATE = 30                   # seconds: when the PC was asleep at the time, don't start it anymore
TAKES = 20                  # seconds for OBS to get the stream on


class GoLive:
    def __init__(self, plugin):
        self.plugin, self.api, self.scenes = plugin, plugin.api, plugin.scenes
        self._plan = None           # what's chosen for the countdown that runs (None: there's none)
        self._due = None            # when the stream starts, while the panel counts down
        self._asked = None          # when OBS was asked to start it, until it's on
        self.api.add_soon_choice("My stream in OBS", CHOICES, self.value, self.note, self.chosen)

    # ------------------------------------------------------------ in the window of “Starting soon…”
    def value(self):
        return self.plugin.settings["soon_stream"] if self._plan is None else self._plan

    def note(self, value):
        """(what to say under the choice, can it be used)."""
        scenes = self.scenes
        if not self.plugin.settings["scenes_on"] and not scenes.password:
            return "For this, first connect with OBS in Settings › Plugins › OBS overlay › Scenes.", False
        if scenes.streaming:
            return "Your stream is on already.", True
        if scenes.state == "password":
            return "OBS doesn't accept the password: see Scenes in the settings of the OBS overlay.", True
        if value != NO and scenes.state == "waiting":
            return "OBS isn't open yet, or its WebSocket server is off.", True
        return {NO: "", NOW: f"After {WAIT} seconds, so you can still stop it. Your viewers see the countdown.",
                END: f"The last {BEFORE} seconds have a button to stop it."}[value], True

    def chosen(self, value, new):
        """The window was closed with Start the music, or (not new) with Save."""
        if not new and value == self.value():
            return
        self._stop_count()
        self._plan = value
        if value != self.plugin.settings["soon_stream"]:
            self.plugin.change(soon_stream=value)
            if not self.plugin.settings["scenes_on"]:
                self.scenes.connect()           # (or not anymore)
        if value == NOW and not self.scenes.streaming:
            self._count(WAIT)

    # ------------------------------------------------------------ while it runs
    def step(self):
        """Several times a second."""
        soon, streaming = self.api.starting_soon, self.scenes.streaming
        if self._asked is not None and (streaming or time.monotonic() - self._asked > TAKES):
            self._asked = None
            if streaming:
                self.api.flash("Your stream is on")
            else:
                self._failed("OBS didn't get it on. Look in OBS for what's wrong.")
        if soon is None:
            if self._due is not None and time.time() < self._due:
                self._stop_count()              # (“Stop this”)
            if self._due is None:
                self._plan = None
            return
        if self._due is not None:
            if streaming or self._plan == END and abs(soon["end"] - self._due) > 1:
                self._stop_count()              # (started in OBS itself, or “5 min later”)
        elif self._plan == END and soon["left"] <= BEFORE:
            if streaming or time.time() - soon["end"] > LATE:
                self._plan = NO
            else:
                self._count(soon["left"])

    def _count(self, seconds):
        self._due = time.time() + seconds

        def stopped():
            if self._due is not None:           # (by the button, not by _stop_count)
                self._due, self._plan = None, NO
                self.api.flash("Your stream isn't started")
        self.api.count_down("Your stream starts in", "OBS starts it then.", "Don't start it", seconds, self._start, stopped)

    def _stop_count(self):
        if self._due is not None:
            self._due = None
            self.api.stop_count()

    def _start(self):
        late, self._due, self._plan = time.time() - self._due, None, NO if self._plan == END else self._plan
        if self.scenes.streaming or late > LATE:
            return
        if self.scenes.state != "connected":
            self._failed("OBS isn't connected. Start it yourself in OBS.")
            return
        self.api.log("starting the stream, as chosen for “Starting soon”")
        self._asked = time.monotonic()
        self.scenes.connection.start_stream()

    def answer(self, error):
        """What OBS says to it: "" is fine, and then it takes a moment."""
        if error:
            self._asked = None
            self.api.log(f"OBS didn't start the stream: {error}")
            self._failed("OBS didn't start it. Start it yourself in OBS.")

    def _failed(self, why):
        self.api.notify("Your stream isn't on", why)
