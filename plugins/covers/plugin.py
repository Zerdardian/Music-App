"""Missing covers plugin: shows the albums without a cover, finds pictures for them online, and saves the
one you choose.

    albums.py   which albums have no cover, and what to search for
    finder.py   asking MusicBrainz, Deezer and Apple Music
    window.py   the window
"""

from .window import CoversWindow


class Covers:
    """What stays while the plugin is on, also when its window is closed."""

    def __init__(self, api):
        self.api = api
        self.window = None
        self.settings = {"not_needed": [], **api.load_settings({})}

    def open(self):
        if self.window is not None:
            self.window.lift()
        else:
            self.window = CoversWindow(self)

    def set_not_needed(self, name, on):
        """Leave an album out of the list (it's remembered), or put it back."""
        names = [n for n in self.settings["not_needed"] if n != name]
        self.settings["not_needed"] = names + [name] if on else names
        self.api.save_settings(self.settings)


_plugin = None


def activate(api):
    global _plugin
    _plugin = Covers(api)
    api.add_sidebar_item("Missing covers", _plugin.open)


def deactivate(api):
    if _plugin is not None and _plugin.window is not None:
        _plugin.window.close()
