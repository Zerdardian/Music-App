"""Sound effects plugin: the user's own short sounds, played next to the music, also on an output of their own.

    sounds.py     the sounds and their groups, and picking a random one
    output.py     the second output, and mixing sounds
    line.py       what plays and what's waiting, and the music meanwhile
    window.py     the tool in the Tools panel: a tile for each sound
    editor.py     the window to change one sound
    settings.py   the page in Settings
    slider.py     the volume sliders
"""

from .line import Line
from .output import Output
from .settings import SettingsPage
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
}


class SoundEffects:
    """What stays while the plugin is on, also when its tool isn't made yet."""

    def __init__(self, api):
        self.api = api
        self.window = self.page = None
        self.settings = {**DEFAULTS, "sounds": [], "groups": [], **api.load_settings({})}
        self.sounds = Sounds(self)
        self.output = Output(api.log)
        self.output.volume = self.settings["volume"]
        self.line = Line(self)

    def save(self):
        self.api.save_settings(self.settings)

    def change(self, **values):
        self.settings.update(values)
        self.output.volume = self.settings["volume"]
        self.save()
        if self.window is not None:
            self.window.settings_changed()

    # ------------------------------------------------------------ playing
    def play_random(self, group=None, who=""):
        """Play a random sound of a group (None: of all of them). Returns it, or None."""
        sound = self.sounds.pick(group)
        return sound if sound is not None and self.line.play(sound, who) else None

    def line_changed(self):
        if self.window is not None:
            self.window.line_changed()

    def moved(self):
        """The sounds are a bit further."""
        if self.window is not None:
            self.window.moved()

    # ------------------------------------------------------------ windows
    def make_tool(self, host):
        self.window = SoundsWindow(self, host)
        return self.window

    def make_page(self, host):
        self.page = SettingsPage(self, host)
        return self.page

    def close(self):
        self.line.close()
        self.output.close()


_plugin = None


def activate(api):
    global _plugin
    _plugin = SoundEffects(api)
    api.add_tool("Sound effects", _plugin.make_tool)
    api.add_settings(["Sound effects"], _plugin.make_page)
    api.on("output_changing", _plugin.output.let_go)


def deactivate(api):
    if _plugin is not None:
        _plugin.close()
