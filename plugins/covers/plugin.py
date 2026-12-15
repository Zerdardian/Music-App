"""Missing covers plugin: shows the albums without a cover, finds pictures for them online, and saves the
one you choose.

    albums.py   which albums have no cover, and what to search for
    finder.py   asking MusicBrainz, Deezer and Apple Music
    window.py   the tool in the Tools panel
"""

from .albums import from_steam
from .window import CoversWindow


class Covers:
    """What stays while the plugin is on, also when its tool isn't made yet."""

    def __init__(self, api):
        self.api = api
        self.window = None
        self.settings = {"not_needed": [], **api.load_settings({})}

    def open(self):
        """The tool in the player's Tools panel."""
        self.api.open_tool()

    def make_tool(self, host):
        self.window = CoversWindow(self, host)
        return self.window

    def without_cover(self, paths):
        """The first of these songs that a cover can be looked for, or None."""
        return None if self.api.loading else next(
            (p for p in paths if not from_steam(p) and not self.api.has_cover(p)), None)

    def find_for(self, paths):
        """From the right-click menu: the tool, with the album of these songs."""
        path = self.without_cover(paths)
        self.open()
        if path is not None and self.window is not None:
            self.window.go_to(path)

    def set_not_needed(self, name, on):
        """Leave an album out of the list (it's remembered), or put it back."""
        names = [n for n in self.settings["not_needed"] if n != name]
        self.settings["not_needed"] = names + [name] if on else names
        self.api.save_settings(self.settings)


_plugin = None


def activate(api):
    global _plugin
    _plugin = Covers(api)
    api.add_tool("Missing covers", _plugin.make_tool)
    api.add_song_menu_item("Find a cover…", _plugin.find_for, albums=True,
                           when=lambda paths: _plugin.without_cover(paths) is not None)


def deactivate(api):
    if _plugin is not None and _plugin.window is not None:
        _plugin.window.close()
