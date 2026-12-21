"""Going to a scene in OBS by itself: when “Starting soon…” starts, when its countdown ends, and during a break (and back
to the scene from before). Off until the user chooses a scene for it. And muting a microphone during both (setting "mute_mic"), but only
if it wasn't muted already: "mic_muted" is the one that we muted, so it's turned on again afterwards, also after the player was closed."""

import time

KEYS = ("switch_soon", "switch_start", "switch_break")      # settings: the name of a scene, or ""
PATIENCE = 10               # seconds for OBS to do it
SETTLE = 1.5                # seconds for the transition, before the stream may start
LATE = 30                   # seconds: when the PC was asleep at the end of the countdown, leave it


class Switches:
    def __init__(self, plugin):
        self.plugin, self.api, self.scenes = plugin, plugin.api, plugin.scenes
        self._goal = None           # {"name", "done", "quiet", "until", "asked", "there": when it got there}
        self._soon = None           # the countdown that runs: {"left", "end", "began"}
        self._ended = None          # the countdown ("began") that's over
        now = self.api.on_break
        self._break = now and now["began"]
        self._quiet = False         # (a break with its own list: that takes care of the music)
        self._back = None           # (the scene of the break, the one from before)
        self._mic_busy = False      # (waiting for OBS)
        self._mic_asked = None      # the microphone that was looked at during this “Starting soon…” or break

    def scene(self, key):
        return self.plugin.settings[key]

    def change(self, key, name):
        self.plugin.change(**{key: name})
        self.scenes.update()

    def renamed(self, old, new):
        changed = {key: new for key in KEYS if self.scene(key) == old}
        if changed:
            self.plugin.change(**changed)
        if self._back is not None:
            self._back = tuple(new if name == old else name for name in self._back)

    # ------------------------------------------------------------ going to a scene
    @property
    def busy(self):
        return self._goal is not None and self._goal["there"] is None

    def go(self, name, done=None, quiet=False):
        """Go to this scene ("" for none), and then done(""), or what went wrong. quiet: the music stays as it is."""
        goal = self._goal
        if not name:
            if done is not None:
                done("")
            return
        if goal is not None and goal["name"] == name:
            goal["done"] = done or goal["done"]         # (on its way already)
            return
        self._goal = {"name": name, "done": done, "quiet": quiet, "until": time.monotonic() + PATIENCE, "asked": False,
                      "there": None}
        self._move()

    def _move(self):
        goal, scenes, now = self._goal, self.scenes, time.monotonic()
        if goal is None:
            return
        if goal["there"] is not None:
            if now - goal["there"] >= SETTLE:
                self._finish("")
        elif scenes.state == "connected" and scenes.now == goal["name"]:
            goal["there"] = now if goal["asked"] else now - SETTLE
            self._move()
        elif scenes.state not in ("connected", "connecting"):
            self._finish("OBS isn't connected.")
        elif now > goal["until"]:
            self._finish("OBS isn't connected." if scenes.state != "connected" else "OBS didn't do it.")
        elif scenes.state == "connected" and scenes.names and scenes.now is not None and not goal["asked"]:
            if goal["name"] not in scenes.names:
                self._finish(f"There's no scene “{goal['name']}” in OBS.")
                return
            goal["asked"] = True
            if goal["quiet"]:
                scenes.quiet = goal["name"]
            scenes.connection.switch(goal["name"])

    def _forget(self, name):
        """Not needed anymore, if OBS wasn't asked yet."""
        if self._goal is not None and self._goal["name"] == name and not self._goal["asked"]:
            self._goal = None

    def answer(self, error):
        """What OBS says to it. (That the scene is on comes by itself.)"""
        if error and self._goal is not None and self._goal["asked"]:
            self.api.log(f"OBS didn't go to another scene: {error}")
            self._finish("OBS didn't do it.")

    def _finish(self, wrong):
        goal, self._goal = self._goal, None
        if wrong:
            self.scenes.quiet = None
        if goal["done"] is not None:
            goal["done"](wrong)
        elif wrong and self.scenes.state == "connected":    # (without OBS there's nothing to switch)
            self.api.notify(f"OBS isn't in “{goal['name']}”", wrong + " Choose the scene yourself.")

    # ------------------------------------------------------------ the microphone
    def mics(self):
        """The microphones in OBS (when that's known, see effects.look)."""
        return [name for name, kind in self.plugin.effects.known["inputs"].items() if "input_capture" in kind]

    def _mic(self):
        effects, settings = self.plugin.effects, self.plugin.settings
        if self._mic_busy or not effects.connected:
            return
        away = self.api.starting_soon is not None or self.api.on_break is not None
        name, muted = settings["mute_mic"], settings["mic_muted"]
        if not away:
            self._mic_asked = None
            if muted:
                self._mic_busy = True

                def back(ok, answer):           # (if it's gone from OBS, forget it)
                    self._mic_busy = False
                    self.plugin.change(mic_muted="")
                    if ok:
                        self.api.log(f"turned {muted} on again")
                effects._ask("SetInputMute", back, inputName=muted, inputMuted=False)
        elif name and not muted and self._mic_asked != name:
            self._mic_busy, self._mic_asked = True, name

            def was(ok, answer):
                if not ok or answer.get("inputMuted"):      # (muted by the user already: then it stays as it is afterwards)
                    self._mic_busy = False
                    return

                def done(ok, answer):
                    self._mic_busy = False
                    if ok:
                        self.plugin.change(mic_muted=name)
                        self.api.log(f"muted {name}")
                effects._ask("SetInputMute", done, inputName=name, inputMuted=True)
            effects._ask("GetInputMute", was, inputName=name)

    # ------------------------------------------------------------ when
    def at_end(self, done):
        """The countdown ends, and the stream starts after this switch."""
        soon = self.api.starting_soon or self._soon
        self._ended = soon and soon["began"]
        self.go(self.scene("switch_start"), done)

    def step(self):
        """Several times a second."""
        self._move()
        self._mic()
        soon, now = self.api.starting_soon, time.time()
        last, self._soon = self._soon, soon
        ends = soon or last             # (it can be gone right after its end; “Stop this” is before it)
        if soon is None and last is not None and now < last["end"]:
            self._forget(self.scene("switch_soon"))
        if ends is not None and now >= ends["end"] and self._ended != ends["began"] and not self.plugin.golive.at_end:
            self._ended = ends["began"]
            if now - ends["end"] < LATE:
                self.go(self.scene("switch_start"))
        rest = self.api.on_break
        began = rest and rest["began"]
        if began != self._break:
            self._break = began
            if rest is not None:
                self._quiet = rest["music"]
                name, before = self.scene("switch_break"), self.scenes.now
                self._back = (name, before) if name and before and before != name else None
                self.go(name, quiet=self._quiet)
                return
            self._forget(self.scene("switch_break"))
            if self._back is not None:
                (name, before), self._back = self._back, None
                quiet = self._quiet
                if self.busy and self._goal["name"] == name:
                    # (OBS is still on its way there: first let it arrive)
                    self._goal["done"] = lambda wrong: None if wrong else self.go(before, quiet=quiet)
                elif self.scenes.now == name:       # (not if the user went to another scene)
                    self._goal = None
                    self.go(before, quiet=quiet)
