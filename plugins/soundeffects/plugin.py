"""Sound effects plugin: the user's own short sounds, played next to the music, also on an output of their own.

    sounds.py     the sounds and their groups, and picking a random one
    output.py     the second output, and mixing sounds
    line.py       what plays and what's waiting, and the music meanwhile
    channel.py    on Twitch: rewards for channel points, and commands in chat
    alert.py      the alert on stream, with the OBS overlay plugin
    window.py     the tool in the Tools panel: a tile for each sound
    editor.py     the window to change one sound
    settings.py   the pages in Settings: Sound, Channel points, Chat commands and Alert in OBS
    slider.py     the volume sliders
"""

from .alert import Alert
from .channel import Channel
from .line import Line
from .output import RATE, Output
from .settings import PAGES, SettingsPages
from .sounds import Sounds
from .window import SoundsWindow

DEFAULTS = {
    "sounds": [],           # see sounds.py
    "groups": [],
    "output": "",           # the name of the output; "": the same as the music
    "volume": 0.8,          # of all sounds
    "music": "40",          # while a sound plays: its volume in %, "same" or "pause"
    "more": "turn",         # a new one while one plays: "turn" (it waits), "together" or "replace"
    "most": 10,             # that can wait
    "longest": 15,          # seconds, 0: no limit
    "break": True,          # stop the sounds when a break begins
    # On Twitch, see channel.py
    "rewards": [],
    "points_live": True,    # pause the rewards while not streaming
    "points_break": True,   # and during “Starting soon…” and a break
    "points_blocked": True, # not for viewers that are blocked in the Twitch plugin
    "say": True,            # tell in chat what a random one was
    "say_text": "{user} got “{sound}”!",
    "chat_random": False,   # a command for a random sound
    "chat_word": "!sound",
    "chat_pick": True,      # with a name after it: that sound
    "chat_who": "all",      # who can use commands: all, subs_vips or mods
    "chat_wait": 60,        # seconds until a viewer can use one again
    # The alert in OBS, see alert.py
    "alert_for": "chat",    # points, chat (that, and points) or all (also when the user plays one)
    "alert_size": "large",  # large or small
    "alert_from": "left",   # left, right, top or bottom
    "alert_least": 3,       # seconds it stays, also with a shorter sound
    "alert_roll": True,     # let names roll by before a random one
    "alert_gold": True,     # rare ones are gold
    "alert_who": True,      # say who it was
}


class SoundEffects:
    """What stays while the plugin is on, also when its tool isn't made yet."""
    rate = RATE

    def __init__(self, api):
        self.api = api
        self.window = self.page = self.channel = None
        self._number, self._known = 0, None     # goes up when the list of sounds is different, for the Stream Deck
        self.settings = {**DEFAULTS, "sounds": [], "groups": [], "rewards": [], **api.load_settings({})}
        self.sounds = Sounds(self)
        self.output = Output(api.log)
        self.output.volume = self.settings["volume"]
        self.alert = Alert(self)
        self.line = Line(self)
        self.channel = Channel(self)

    def save(self):
        self.api.save_settings(self.settings)

    def change(self, **values):
        self.settings.update(values)
        self.output.volume = self.settings["volume"]
        self.save()
        self.alert.changed()
        self.channel.look_again()
        if self.window is not None:
            self.window.settings_changed()

    # ------------------------------------------------------------ playing
    def play_random(self, group=None, who=""):
        """Play a random sound of a group (None: of all of them). Returns it, or None."""
        sound = self.sounds.pick(group)
        return sound if sound is not None and self.line.play(sound, who, rolled=True) else None

    def line_changed(self):
        if self.window is not None:
            self.window.line_changed()

    def moved(self):
        """The sounds are a bit further."""
        if self.window is not None:
            self.window.moved()

    def rewards_changed(self):
        if self.window is not None:
            self.window.redraw()
        self.status_changed()

    def status_changed(self):
        if self.page is not None:
            self.page.refresh()

    # ------------------------------------------------------------ the Stream Deck
    def remote_read(self, params):
        """What a key can play."""
        return {"sounds": [{"id": s["id"], "name": s["name"], "color": self.sounds.color(s) or ""} for s in self.sounds.all],
                "groups": [{"name": g["name"], "color": g["color"]} for g in self.sounds.groups]}

    def remote_state(self):
        known = [(s["id"], s["name"], s["group"]) for s in self.sounds.all] + [(g["name"], g["color"]) for g in self.sounds.groups]
        if known != self._known:
            self._known = known
            self._number += 1
        return {"list": self._number, "playing": [n.sound["id"] for n in self.line.now], "waiting": len(self.line.waiting),
                "busy": self.line.busy, "volume": round(self.settings["volume"] * 100)}

    def remote_act(self, params):
        do = params.get("do", "")
        if do == "stop":
            self.line.stop()
        elif do == "volume":
            try:
                volume = float(params["set"]) if "set" in params else self.settings["volume"] * 100 + float(params["change"])
            except (KeyError, ValueError):
                return {"ok": False, "error": "volume: set or change"}
            self.change(volume=max(0, min(100, round(volume))) / 100)
            if self.page is not None:
                self.page.show_volume()
        elif do == "play":
            kind, _, what = params.get("what", "all").partition(":")
            if kind == "sound":
                sound = self.sounds.get(what)
                if sound is None:
                    return {"ok": False, "error": "that sound is gone"}
                played = self.line.play(sound)
            else:
                played = self.play_random(what if kind == "group" else None)
            if not played:
                return {"ok": False, "error": "it can't be played"}
        else:
            return {"ok": False, "error": "do: play, stop or volume"}
        return {}

    # ------------------------------------------------------------ windows
    def make_tool(self, host):
        self.window = SoundsWindow(self, host)
        return self.window

    def make_pages(self, host):
        self.page = SettingsPages(self, host)
        return self.page

    def close(self):
        self.line.close()
        self.channel.close()
        self.output.close()


_plugin = None


def activate(api):
    global _plugin
    _plugin = SoundEffects(api)
    api.add_tool("Sound effects", _plugin.make_tool)
    api.add_settings(PAGES, _plugin.make_pages)
    api.add_remote(_plugin.remote_read, _plugin.remote_act, _plugin.remote_state)
    api.on("output_changing", _plugin.output.let_go)


def deactivate(api):
    if _plugin is not None:
        _plugin.close()
