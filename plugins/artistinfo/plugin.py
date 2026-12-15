"""Artist info plugin: looks up a picture of an artist and a text about them, for the player's Artist info
window (“Look up online…”) and in a tool that goes through the artists without info.

    finder.py   asking Deezer, Wikipedia and Last.fm
    window.py   the choice of what was found, the tool, and the settings page
"""

from .window import ArtistsTool, LookupWindow, SettingsPage


class ArtistInfo:
    """What stays while the plugin is on."""

    def __init__(self, api):
        self.api = api
        self.tool = None
        self.settings = {"last_fm_key": "", **api.load_settings({})}

    def change(self, **settings):
        self.settings.update(settings)
        self.api.save_settings(self.settings)

    def look_up(self, name, parent, use):
        return LookupWindow(self, name, parent, use).win

    def make_tool(self, host):
        self.tool = ArtistsTool(self, host)
        return self.tool

    def library_changed(self):
        if self.tool is not None and self.tool.host.shown:
            self.tool.refresh()


_plugin = None


def activate(api):
    global _plugin
    _plugin = ArtistInfo(api)
    api.add_settings(["Artist info"], lambda host: SettingsPage(_plugin, host))
    api.add_artist_lookup(_plugin.look_up)
    api.add_tool("Artists without info", _plugin.make_tool)
    api.on("library_changed", _plugin.library_changed)


def deactivate(api):
    if _plugin is not None and _plugin.tool is not None:
        _plugin.tool.closed()
