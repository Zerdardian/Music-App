"""Plugins: extra features in their own folder, turned on or off in Settings › Plugins.

Each plugin is a folder in plugins/ (next to the musicapp folder) with:

    plugin.json   {"id": "hello", "name": "Hello", "version": "1.0.0",
                   "description": "...", "author": "...",
                   "min_app_version": "1.1.0",          (optional)
                   "requires": ["yt_dlp"]}               (optional: Python modules it needs)
    plugin.py     def activate(api): ...                 (required)
                  def deactivate(api): ...               (optional)

A plugin only does things through `api` (a PluginAPI): sidebar items, song menu
items, events, adding songs, a settings file, background work and so on. See
plugins/README.md. Everything a plugin does is wrapped: an error in a plugin is
shown in Settings and logged, and never takes the player down.

That's not protection against bad plugins: a plugin is ordinary Python code that can do anything.
So one that doesn't come with the player only runs after the user said yes to it, and to exactly
the files it has now (see core/trust.py).
"""

import importlib.util
import io
import json
import os
import re
import sys
import threading
import time
import traceback
import types
from collections import Counter

from . import __version__
from .core import addplugin, trust
from .core.addplugin import AddError
from .core.artists import split_names
from .core.jsonfile import replace
from .core.layouts import BLOCK_PLACES, BLOCK_SIZE
from .core.recycle import to_recycle_bin
from .core.tags import prepare_cover
from .core.themes import DEFAULT_THEME, accent_from_cover
from .ui import fields, fonts, soon, stream

EVENTS = ("song_started", "song_skipped", "library_changed", "songs_moved", "output_changing", "loop_changed",
          "app_closing")
_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$")


def version_tuple(text):
    return tuple(int(n) for n in re.findall(r"\d+", str(text))[:3]) or (0,)


def tool_id(plugin, key):
    """What a tool is known by in the Tools panel: the id of its plugin, with the key if it has one (see add_tool)."""
    return f"{plugin}/{key}" if key else plugin


class PluginInfo:
    """A plugin found on disk (whether it's running or not)."""

    def __init__(self, folder, manifest):
        self.folder = folder
        self.id = manifest["id"]
        self.name = str(manifest.get("name") or self.id)
        self.version = str(manifest.get("version") or "")
        self.description = str(manifest.get("description") or "")
        self.author = str(manifest.get("author") or "")
        self.min_app_version = str(manifest.get("min_app_version") or "")
        self.repository = str(manifest.get("repository") or "")     # its page on GitHub, see core/pluginupdates.py
        requires = manifest.get("requires")
        self.requires = [str(r) for r in requires] if isinstance(requires, list) else []
        self.module = None
        self.api = None
        self.error = None         # why it isn't running (text), or None
        self.fingerprint = None   # of its files, as they were when last looked at
        self.standard = False     # it comes with the player, and nothing in it was changed
        self.lookalike = False    # it has the id of one that does, but other files
        self.changed = False      # its files aren't the ones the user said yes to anymore

    @property
    def running(self):
        return self.api is not None

    def missing(self):
        """Python modules it needs that aren't installed."""
        def there(name):
            try:
                return importlib.util.find_spec(name) is not None
            except (ImportError, ValueError):       # (a name like "a.b" without an "a")
                return False
        return [r for r in self.requires if not there(r)]

    def needs_newer(self):
        """Does it need a newer player?"""
        return bool(self.min_app_version) and version_tuple(__version__) < version_tuple(self.min_app_version)

    def problem(self):
        """Why it can't be turned on, or None."""
        if self.needs_newer():
            return f"Needs Music Player {self.min_app_version} or newer (this is {__version__})."
        missing = self.missing()
        if missing:
            return "Needs " + ", ".join(missing) + ": install with  pip install " + " ".join(
                m.replace("_", "-") for m in missing)
        return None


class NewPlugin:
    """A plugin from a zip file that's ready to be added."""

    def __init__(self, info, files, size):
        self.info, self.files, self.size = info, files, size

    def facts(self):
        size = f"{self.size / 1e6:,.1f} MB" if self.size >= 1e6 else f"{max(1, round(self.size / 1e3))} KB"
        return f"{self.files:,} file{'s' * (self.files != 1)} · {size}"


class PluginAPI:
    """What a plugin can use. One per running plugin; it cleans up after the
    plugin when it's turned off (menu items, sidebar items, events, windows)."""

    def __init__(self, manager, info):
        self._manager = manager
        self._app = manager.app
        self._info = info
        self._items = []          # sidebar items: (label, callback)
        self._song_items = []     # song menu items: (label, callback, when, for albums: False, True or "only")
        self._listening = False   # a preview of this plugin plays (see listen)
        self._song_menus = []     # the same with a menu of their own: (label, build)
        self._hidden = set()      # the numbers of those that aren't shown now, see hide_pages()
        self._settings = None     # its pages in Settings: {"pages", "build", "sidebar"}, see add_settings()
        self._tools = {}          # its tabs in the Tools panel: key -> (name, build), see add_tool()
        self._soon_choice = None  # see add_soon_choice()
        self._rule_fields = {}    # label -> test(path): yes-or-no rules for smart playlists, see add_rule_field()
        self._artist_lookup = None    # lookup(name, parent, use), see add_artist_lookup()
        self._blocks = {}         # in the main window: id -> {"title", "build", "place", "height"}
        self._ready = False       # True when activate() is done: then the blocks can be made
        self._events = {e: [] for e in EVENTS}
        self._windows = []
        self._level = 1           # see set_level()
        self._meter = False       # see measure_music()
        self._ends = False        # it asked for a last song, or something like that
        self._shared = {}         # what other plugins can read: name -> value
        self._secrets = {}        # its confidential files: file -> (what it is, open it), see add_secret()
        self._remote = {}         # for the Stream Deck, see add_remote()
        self._requested = {}      # songs in Up next that were requested: path -> by whom
        self._logo = None         # shown at those songs (a PIL image)
        self._closed = False
        self.id = info.id
        self.name = info.name
        self.app_version = __version__
        self.plugin_dir = info.folder
        self.data_dir = os.path.join(manager.data_dir, info.id)   # the plugin's own files

    # ---------------------------------------------------------------- the UI
    def add_sidebar_item(self, label, callback):
        """An item in the sidebar's PLUGINS list; callback() when it's clicked."""
        self._items.append((str(label), callback))
        self._manager.changed()

    def add_settings(self, pages, build, sidebar=False):
        """Pages of this plugin in Settings, under Plugins › (its name). pages: their titles; with only one,
        that's the plugin's own page. A title such as "Settings › General" puts that page under "Settings", one level deeper
        (the pages of one group are next to each other). build(host) makes them, the first time Settings shows one of them: put
        their contents in host.frames, one ttk.Frame for each page. host.win is the Settings window, and
        host.show(index) goes to another page. build can return an object with shown(index) (that page is
        shown now) and closed() (Settings is closed). sidebar: also an item with the plugin's name in the
        player's sidebar that opens them; the user can change that on the pages."""
        self._settings = {"pages": [" ".join(str(p).split()) for p in pages] or [self.name], "build": build,
                          "sidebar": bool(sidebar)}
        self._manager.changed()

    def hide_pages(self, pages=()):
        """Don't show these pages in Settings (their numbers, from 0), as another plugin has what's on them. (): show them
        all again. At least one stays."""
        pages = set(pages)
        if pages != self._hidden:
            self._hidden = pages
            self._manager.changed()

    def open_settings(self, index=0):
        """Open Settings on one of this plugin's pages (see add_settings)."""
        if self._settings is not None:
            self._app.open_settings(f"plugin/{self.id}/{index}")

    def add_tool(self, name, build, key=""):
        """A tool of this plugin: a tab in the Tools panel, which the button next to Settings opens on top of the
        player's window. build(host) makes it, the first time it's shown: put its contents in host.frame (a
        ttk.Frame). It stays made while the panel is closed, until the plugin is turned off. host.show() opens
        the panel on it, host.shown tells if it's on screen now, and host.set_count(n) puts a number next to
        its name and on the button (0: none), such as how many downloads are running. build can return an
        object with shown() (it's on screen now), hidden() (the panel was closed, or another tool is shown),
        closed() (it's taken away: the plugin is turned off) and drop_files(paths) (music files or folders from
        Explorer were dropped on it; without it, they go to the library).
        A plugin can have more tools: give each its own key (a short word), also for open_tool() and tool()."""
        self._tools[str(key)] = (" ".join(str(name).split()) or self.name, build)
        self._manager.changed()

    def open_tool(self, key=""):
        """Open the Tools panel on this plugin's tool (see add_tool)."""
        if key in self._tools:
            self._app.tools.show(tool_id(self.id, key))

    def tool(self, key=""):
        """The host of this plugin's tool (see add_tool), or None while there's none."""
        return self._app.tools.host(tool_id(self.id, key)) if key in self._tools else None

    def add_rule_field(self, label, test):
        """Something a rule of a smart playlist can look at, under OTHER LISTS: yes or no for each song.
        test(path) answers it, so it has to be quick (it's asked for every song). While the plugin is off,
        the answer is no."""
        self._rule_fields[" ".join(str(label).split())] = test
        self._manager.changed()

    def add_soon_choice(self, title, choices, now, note, chosen):
        """A choice of the plugin in the window of “Starting soon…”. choices: {value: text}; now(): the value that's
        chosen when it opens; note(value): (a text under it, can the choice be used), asked every second; chosen(value,
        how): called with "start" after the music for it was started, "change" after the running one was changed, and
        "keep" when the window was closed after choosing something else: it's only for the next time."""
        self._soon_choice = {"title": title, "choices": choices, "now": now, "note": note, "chosen": chosen}

    def add_artist_lookup(self, lookup):
        """“Look up online…” in the window where the user edits an artist's info. lookup(name, parent, use) is
        called when it's clicked: show your own window over parent (a Toplevel) and return it; the edit window
        waits until it's closed. Call use(picture=a PIL picture, about=a text, about_from="where it's from")
        with what the user picked: it's put in the edit window, and saved when they press Save there."""
        self._artist_lookup = lookup
        self._manager.changed()

    def add_song_menu_item(self, label, callback, when=None, albums=False):
        """An item in the menu when you right-click songs; callback(paths). when(paths): should it be there
        for these songs? (It has to be quick.) albums: also in the menu of an album, with all its songs;
        "only": only there."""
        self._song_items.append((str(label), callback, when, albums if albums == "only" else bool(albums)))

    def add_song_menu(self, label, build):
        """A menu inside the menu when you right-click songs, an album or an artist. build(paths, kind, name) makes
        it each time, so it has to be quick: a list of (text, ticked?, callback()). It isn't there if that's empty.
        kind: "songs", "album" or "artist"; name: of that album or artist ("" if it has none)."""
        self._song_menus.append((str(label), build))

    def add_block(self, block_id, title, build, place="side", height=120):
        """A block for the main window, which the user can add in Settings › Layout › Edit layout.
        build(block) puts the contents in block.frame (see ui/blocks.py). It's called each time the block
        appears: place is only where it goes at first ("sidebar", "below" or "side"), the user can move it.
        height isn't used at the side, where the blocks share the height."""
        if not _ID.match(str(block_id)):
            raise ValueError(f"not a good id for a block: {block_id!r}")
        if place not in BLOCK_PLACES:
            raise ValueError(f"place must be one of {', '.join(BLOCK_PLACES)}")
        self._blocks[str(block_id)] = {"title": " ".join(str(title).split()), "build": build, "place": place,
                                       "height": int(max(BLOCK_SIZE[0], min(BLOCK_SIZE[1], height)))}
        if self._ready:
            self._manager.changed()

    def fonts(self):
        """The fonts of the main window, for blocks: they follow what the user chose in Settings › Layout."""
        return {"normal": fonts.LIST, "bold": fonts.LIST_BOLD, "small": fonts.SMALL, "tiny": fonts.TINY,
                "large": fonts.LARGE_NUMBER}

    def open_window(self, title, size="640x480"):
        """A window in the app's colours. Closed when the plugin is turned off."""
        import tkinter as tk
        win = tk.Toplevel(self._app.root, bg=self.colors()["BG"])
        win.title(title)
        win.geometry(size)
        self._windows.append(win)
        win.bind("<Destroy>", lambda e: e.widget is win and win in self._windows
                 and self._windows.remove(win), add="+")
        return win

    def colors(self):
        """The current colours: BG, PANEL, FG, MUTED, TRACK_BG, SOFT, ACCENT, ACCENT_ACTIVE, ON_ACCENT."""
        return dict(self._app._palette)

    def field_menu(self, box, words, changed=None):
        """A list of the {words} a text can have, which opens when the user types { in this tk.Text or tk.Entry.
        words: [(name, what it is)], or a function that returns them. changed(): after it put one in."""
        return fields.FieldMenu(box, words, self.colors, changed)

    def field_list(self, parent, words, target, columns=1, changed=None):
        """The same list on a page: pack or grid its .frame, and .set(words) for other ones. A click on a word puts it in
        the box that target() returns."""
        return fields.FieldList(parent, words, self.colors, target, columns, changed)

    def flash(self, text):
        """A short message at the bottom of the sidebar."""
        self._app._flash(text)

    def notify(self, title, message):
        """A Windows notification (if the tray icon is on)."""
        if self._app.tray is not None:
            self._app.tray.notify(title, message)

    @property
    def root(self):
        """The main Tk window (to make dialogs belong to it)."""
        return self._app.root

    # ---------------------------------------------------------------- music
    def music_folders(self):
        return list(self._app.folders)

    def add_songs(self, paths):
        """Add music files to the library (for example ones the plugin made)."""
        paths = [os.path.normpath(p) for p in paths if os.path.isfile(p)]
        if paths:
            app = self._app
            if app.excluded & set(paths):
                app.excluded.difference_update(paths)
                app._save_excluded()
            app.scan(iter(paths))
        return len(paths)

    def recycle_songs(self, paths):
        """Move these songs' files to the Recycle Bin and take them out of the library. The song that's playing
        stays. Returns the paths that are gone (a file can be in use). Only for songs the user doesn't want!"""
        return self._app.recycle_songs([os.path.normpath(p) for p in paths])

    def current_song(self):
        """The song that's playing (or paused) as a dict, or None."""
        song = self.song(self._app.player.current)
        if song is not None:
            song["playing"] = self._app.player.is_playing
            song["position"] = self._app.player.position
        return song

    @property
    def starting_soon(self):
        """While the music until the stream starts is on ("Starting soon…" in the menu of the moon): {"left": seconds,
        "end": when, "began": when it was started (both time.time())}; left is 0 for a second when it starts.
        Otherwise None."""
        soon = self._app.soon
        return None if soon is None else {"left": soon.left, "end": soon.end, "began": soon.began}

    @property
    def on_break(self):
        """During a break ("Break…" in the menu of the moon): {"left": seconds, "end": when its time is up, "began":
        when it was started (both time.time()), "text": for the viewers, "music": does
        it have its own list}. left stays 0 until the user is back. Otherwise None."""
        breaks = self._app.breaks
        return breaks.on and {**breaks.on, "left": breaks.left, "music": breaks.view is not None}

    def start_break(self, minutes=None):
        """Start a break, as the user does with "Break…", with the text and music chosen there. minutes: up to 180, or None for what was
        chosen there. Returns False if it can't now: one is on already, or "Starting soon…" is."""
        return bool(self._app.breaks.start(minutes and min(minutes, 180)))

    def end_break(self):
        self._app.breaks.stop()

    def song_note(self, path, text="", short=""):
        """A few words about a song, shown in the player while it plays, such as "♥ 3 likes from chat". short: for a
        small player. One for each plugin; "" takes it away."""
        notes = self._app.song_notes
        new = (path, str(text), str(short or text)) if text else None
        if notes.get(self.id) != new:
            notes.pop(self.id, None) if new is None else notes.update({self.id: new})
            self._app.show_notes()

    # ---------------------------------------------------------------- what plays
    # A list is an id here: something that can be kept in the plugin's settings (see list_menu).
    @staticmethod
    def _view(list_id):
        from .app import view_from_json         # (that one imports this file)
        return view_from_json(list_id)

    def list_menu(self, win, use, menu=None):
        """A menu with every list in the player, for over win: use(list id) when one is chosen. With menu, they're
        added to that one."""
        from .app import view_to_json
        return soon.list_menu(self._app, win, lambda view: self._manager.guard(self._info, use, view_to_json(view)), menu)

    def list_name(self, list_id):
        """What a list is called, or None if it's gone."""
        view = self._view(list_id)
        there = self._app._view_there(view) and (view is None) == (list_id is None)
        return self._app._view_name(view) if there else None

    def choose_song(self, win, title="Choose a song"):
        """Ask the user for a song of the library, over win. Its path, or None."""
        return soon.choose_song(self._app, win, title)

    @property
    def playing_list(self):
        """The list that plays now."""
        from .app import view_to_json
        return view_to_json(self._app.queue_src)

    def play_list(self, list_id):
        """Play a list: the song from before fades out first. False if there's nothing in it."""
        return self.list_name(list_id) is not None and stream.play_list(self._app, self._view(list_id))

    def place(self):
        """Where the music is now, for go_back(). None if nothing plays."""
        return stream.place(self._app)

    def go_back(self, place):
        """Go on with the music from then, at the same spot."""
        return stream.go_back(self._app, place)

    def pause(self):
        """Pause the music. False if it didn't play."""
        app = self._app
        if not app.player.is_playing:
            return False
        app.player.toggle_pause()
        app._update_play_button()
        return True

    def resume(self):
        app = self._app
        if app.player.paused:
            app.player.toggle_pause()
            app._update_play_button()

    @property
    def volume(self):
        """How loud the user has the music: 0 to 100."""
        return round(self._app.volume_var.get())

    def set_volume(self, percent):
        """Change the slider of the volume: 0 to 100. (To make the music softer for a moment, use set_level.)"""
        self._app.handle("volume", {"set": max(0, min(100, percent))})

    def play_sound(self, path, volume=50):
        """A very short sound file (at most 5 seconds of it) over the music, on the same output, such as a ding. volume: 0 to 100, apart from
        that of the music. Returns False if it can't be played."""
        return self._app.player.play_sound(path, volume / 100)

    def set_level(self, part, seconds=2):
        """Make the music softer, on top of the user's own volume: part 1 is as loud as they chose, 0.4 is 40% of
        that. It changes slowly, and goes back when the plugin is turned off. When more plugins do this, it
        adds up: 40% of 50% is 20%."""
        self._level = part
        self._app.player.glide("level", self._manager.level(self), seconds)

    def measure_music(self, on=True):
        """Have the player measure the music it plays (for moving bars and the like), or stop. Then music_levels() says how
        loud each part of it is. Turning it on can open the output again for a moment (the sound is gone briefly).
        Returns False if it can't be done with this output."""
        self._meter = bool(on)
        wanted = any(info.api is not None and info.api._meter for info in self._manager.plugins.values()) or self._meter
        return self._app.player.set_meter(wanted)

    def music_levels(self):
        """What's heard now: 48 numbers from 0 to 1, from the lowest notes to the highest, measured from the music the
        player plays (its volume doesn't change them). None when it isn't measured or nothing is heard."""
        return self._app.player.equalizer.levels()

    def loop_info(self):
        """The endless loop of the song that plays: {"on": loops now, "pass": the how-manieth time through (from 1),
        "most": "forever", "2" or "10m", "wanted": the ∞ button is on}."""
        return self._app.loop_info()

    @property
    def output(self):
        """The name of the output the music plays on, or None for the standard one of Windows."""
        return self._app.player.device

    def last_song(self, path=None, fade=8, done=None):
        """Stop the music after one last song: this one, or None for the one that plays now. It fades out in its last
        seconds (fade 0: it doesn't). done() when the music has stopped because of this, so not when the user
        stops it or plays something else. False if nothing plays."""
        self._ends = True
        return self._app.ending.last_song(path, fade, done and (lambda: self._manager.guard(self._info, done)))

    def fade_out(self, seconds=3, done=None):
        """Fade the music out now, and stop it. done: see last_song. False if nothing plays."""
        self._ends = True
        return self._app.ending.fade_out(seconds, done and (lambda: self._manager.guard(self._info, done)))

    def keep_playing(self):
        """Don't stop after the last song after all."""
        self._app.ending.cancel()

    @property
    def stops_after(self):
        """The path of the last song, if the music stops after it (or fades out now); otherwise None."""
        return self._app.ending.on and self._app.ending.on["path"]

    def count_down(self, title, text, button, seconds, done, stopped=None):
        """Show a small panel over the player that counts down, and then call done(). With its button the user stops
        it: stopped(). So does stop_count()."""
        self._ends, guard = True, self._manager.guard
        self._app.ending.count_down(title, text, button, seconds, lambda: guard(self._info, done),
                                    stopped and (lambda: guard(self._info, stopped)))

    def stop_count(self):
        self._app.ending.stop_count()

    def song(self, path):
        """One song of the library as a dict (path, title, artist, album, album_artist, length), or None."""
        m = self._app.meta.get(path)
        return m and {"path": path, "title": m["title"], "artist": m["artist"], "album": m["album"],
                      "album_artist": m.get("albumartist") or "", "length": m["length"]}

    @property
    def loading(self):
        """Is the player still reading the library? Then it doesn't know every song and cover yet."""
        return bool(self._app.scanning)

    def albums(self):
        """Every album in the library: [{"album", "artist", "songs": [paths], "cover": has it one?}]. A song
        without an album is on its own, with "album": ""."""
        app, found = self._app, []
        for key, paths in app.album_rows.items():
            songs = sorted(p for p in paths if p in app.meta)
            if songs:
                first = app.meta[songs[0]]
                found.append({"album": first["album"], "artist": app._album_info(key)["artist"] or first["artist"],
                              "songs": songs, "cover": app.covers.has_cover(key)})
        return found

    def has_cover(self, path):
        """Does the album of this song have a cover?"""
        return self._app.covers.has_cover(self._app.track_album.get(path))

    def save_cover(self, paths, picture, progress=None, done=None):
        """Put a picture (a PIL image) in these songs' files as their cover; songs that have one already keep
        it. None takes the picture out again. It's done a few songs at a time: progress(how many so far),
        and at the end done(changed paths, [(path, what went wrong)])."""
        cover = "remove"
        if picture is not None:
            data = io.BytesIO()
            picture.save(data, "PNG")
            cover = prepare_cover(data, 800)

        def guarded(callback):
            return callback and (lambda *args: self._closed or self._manager.guard(self._info, callback, *args))
        self._app.save_cover(paths, cover, guarded(progress), guarded(done))

    def folder_cover_changed(self, folder):
        """Tell the player that a cover.jpg was put in a folder with songs, or taken out."""
        self._app.folder_cover_changed(os.path.normpath(folder))

    def cover(self, path, size=300):
        """The cover of a song as a square picture (a PIL image), or None. Reads from disk, so
        use it in run_in_background()."""
        key = self._app.track_album.get(path)
        return self._app.covers.album_image(key, size) if key else None

    @staticmethod
    def cover_color(image):
        """A clear colour from a cover ("#rrggbb") that reads well on dark, or None if it has none."""
        return accent_from_cover(image, DEFAULT_THEME)

    def listen(self, path, ended=None, seconds=30):
        """Play a short sound file, such as a piece of a song to listen to before downloading it (not a song of the
        library), on the player's output and at its volume, at most `seconds` long. The music pauses meanwhile
        and goes on after. ended() when it's over: played to the end, stopped, or the user pressed Play. Returns
        False if the file can't be played. One at a time: a new one stops the one before."""
        def over():
            self._listening = False
            if ended is not None and not self._closed:
                self._manager.guard(self._info, ended)
        started = self._app.preview(os.path.normpath(path), over, seconds)
        self._listening = started
        return started

    def stop_listening(self):
        """Stop what listen() plays (if it's this plugin's); ended() is called."""
        if self._listening:
            self._app.stop_preview()

    def next_song(self):
        """Skip to the next song, like the Next button."""
        self._app.next()

    def play(self, path, list_id=None, fade=False):
        """Play a song of the library: in that list (it goes on with the list after it), or else in its album or the library.
        fade: the song that plays fades out first. False if the song isn't there."""
        app = self._app
        if path not in app.meta:
            return False
        view = self._view(list_id) if list_id is not None else None
        view = view if list_id is not None and self.list_name(list_id) is not None else app.view_for_stats_song(path)
        if fade:
            stream.fade_to(app, lambda: app.play_path(path, view))
        else:
            app.play_path(path, view)
        return True

    def list_songs(self, list_id):
        """The paths of the songs in a list (see list_menu), in its order; [] if it's gone."""
        if self.list_name(list_id) is None:
            return []
        return [p for p in self._app._view_paths(self._view(list_id)) if p not in self._app._broken]

    def up_next(self, unloaded=False):
        """The paths of the songs waiting in Up next, in order. unloaded=True: also songs the
        player can't find (yet), for example while it's still starting up."""
        return [p for p in self._app.up_next if unloaded or p in self._app.meta]

    def coming_up(self, count=5):
        """What plays next, in order: all the songs in Up next, and then from the list that's playing until there are
        `count`: [{"path", "title", "artist", "album", "album_artist", "length", "queued": is it from Up next?}]. Only
        Up next while nothing plays, a song repeats or the “starting soon” music plays; nothing if the music stops
        after this song."""
        app, waiting = self._app, self.up_next()
        if app.ending.on:
            return []
        found, there = [], set(waiting)
        if app.player.current is not None and len(waiting) < count:
            found, how = app.coming_up(count + len(waiting))
            found = [] if how == "soon" else [p for p in found if p in app.meta and p not in there][:count - len(waiting)]
        return [{**self.song(p), "queued": p in there} for p in waiting + found]

    def add_to_up_next(self, paths, at=None):
        """Put songs from the library in Up next: at the end, or at place `at` (0 = first).
        Songs that are waiting already stay where they are. Returns how many were added."""
        app = self._app
        waiting = self.up_next()
        new = [p for p in dict.fromkeys(paths) if p in app.meta and p not in app.up_next]
        if new:
            at = len(waiting) if at is None else max(0, at)
            # (Counted in the whole list, which can also have songs that aren't loaded yet.)
            at = app.up_next.index(waiting[at]) if at < len(waiting) else len(app.up_next)
            app.up_next[at:at] = new
            app._queue_changed()
        return len(new)

    def play_up_next(self, path):
        """Play a song that waits in Up next now: it goes first, and the player goes to the next song. False if it isn't
        waiting there (app 1.27.0 or newer)."""
        app = self._app
        if path not in app.up_next or path not in app.meta:
            return False
        app.move_queued(path, app.up_next[0])
        app.next()
        return True

    def remove_from_up_next(self, paths):
        app, paths = self._app, set(paths)
        if paths & set(app.up_next):
            app.up_next[:] = [p for p in app.up_next if p not in paths]
            app._queue_changed()

    def mark_requested(self, requests, logo=None):
        """Show which songs in Up next were requested: {path: by whom}. They get the logo (a square
        PIL image of where the requests come from), with the name when the mouse is on it; without a
        logo, the name is in the list. Replaces what this plugin showed before."""
        if requests != self._requested or logo is not self._logo:
            self._requested, self._logo = dict(requests), logo
            self._app.requests_changed()

    def library(self):
        """All song paths in the library."""
        return list(self._app.library)

    def songs(self):
        """Every song in the library: [{"path", "title", "artist", "album", "album_artist", "length"}]."""
        meta = self._app.meta
        return [{"path": p, "title": m["title"], "artist": m["artist"], "album": m["album"],
                 "album_artist": m.get("albumartist") or "", "length": m["length"]}
                for p in self._app.library if (m := meta.get(p))]

    def is_favourite(self, path):
        """Also fine in run_in_background, just like plays()."""
        return path in self._app.favourites

    def plays(self, path):
        """How many times the user played a song."""
        return self._app.history.plays(path)

    @staticmethod
    def artist_names(text):
        """The separate artists in the artist of a song: "A, B feat. C" is A, B and C. Also fine in
        run_in_background."""
        return split_names(text)

    def artists(self):
        """The names of all artists in the library, each in its most used spelling."""
        spellings = {}
        for path in self._app.library:
            meta = self._app.meta.get(path)
            if meta:
                for name in split_names(meta["artist"]) + split_names(meta.get("albumartist") or ""):
                    spellings.setdefault(name.casefold(), Counter())[name] += 1
        return [names.most_common(1)[0][0] for names in spellings.values()]

    def artist_list(self):
        """Every artist (not “Unknown artist”), with what's known about them: [{"name" (as it's shown),
        "key" (for artist_info and set_artist_info), "songs", "albums", "picture" (do they have a picture of
        their own, or a chosen cover?), "about" (a text?)}]."""
        app = self._app
        found = []
        for key in list(app.artist_rows):
            if key[1]:
                info, own = app._artist_info(key), app.artist_info.get(key)
                found.append({"name": info["title"], "key": key[1], "songs": info["count"],
                              "albums": len(info["albums"]), "picture": bool(own.get("picture") or own.get("cover")),
                              "about": bool(own.get("about"))})
        return found

    def artist_info(self, key):
        """What's known about an artist (key from artist_list, or a name): {"name", "about", "about_from",
        "picture" (a path to their own picture, or "")}."""
        own = self._app.artist_info.get(("artist", str(key).casefold()))
        return {"name": own.get("name", ""), "about": own.get("about", ""), "about_from": own.get("about_from", ""),
                "picture": own.get("picture", "")}

    def set_artist_info(self, key, picture=None, about=None, about_from=""):
        """Give an artist a picture (a PIL picture) and/or a text; what isn't given stays as it is. Returns True
        if it was saved."""
        return self._app.set_artist_info(("artist", str(key).casefold()), picture=picture, about=about,
                                         about_from=about_from)

    def playlists(self):
        """The names of the user's playlists."""
        return list(self._app.playlists)

    def get_playlist(self, name):
        """The song paths in this playlist, or None if there's no such playlist."""
        songs = self._app.playlists.get(name)
        return None if songs is None else list(songs)

    def save_playlist(self, name, paths):
        """Make a playlist, or give an existing one these songs. Songs that aren't in the
        library (yet) show up once they are."""
        app = self._app
        app.playlists[name] = list(dict.fromkeys(os.path.normpath(p) for p in paths))
        app._refresh_playlist_nav()
        if app.view == name:
            app._rebuild_in_place()
        app._save_state()

    # ---------------------------------------------------------------- events
    def on(self, event, callback):
        """Get told when something happens: "song_started" (callback(song dict)),
        "library_changed" (callback()), "songs_moved" (callback({old path: new path}): files got another
        name, keep what you saved about them), "loop_changed" (callback(loop_info()): the endless loop went on or off),
        "app_closing" (callback())."""
        if event not in self._events:
            raise ValueError(f"unknown event {event!r}; choose from {', '.join(EVENTS)}")
        self._events[event].append(callback)

    # ---------------------------------------------------------------- the Stream Deck
    def add_remote(self, read=None, act=None, state=None):
        """Let the Stream Deck (or another program on this PC) use this plugin, through the player's remote control.
        read(params) gives something to choose from: GET /api/read/<id>; act(params) does something: POST
        /api/plugin/<id>; state() is put in the player's state, as state.plugins.<id>. They all return a dict (act:
        with "ok": False and "error" if it can't be done), and have to be quick: state() is asked all the time."""
        self._remote = {"read": read, "act": act, "state": state}

    # ---------------------------------------------------------------- other plugins
    def share(self, name, value):
        """Let other plugins read this value (see shared). It's gone when this plugin is turned off."""
        self._shared[name] = value

    def add_secret(self, file, name, open_it=None):
        """A confidential file of this plugin in its data_dir (a login, a webhook link, a key): name it .dat, .bin or .key, and
        it's never put in a backup. After restoring a backup on a computer that doesn't have it, the player lists it as
        something to fill in again, with this name ("Twitch login") and a button that calls open_it() (to its page)."""
        self._secrets[file] = (name, open_it)

    def shared(self, plugin_id, name, default=None):
        """What another plugin shares under this name; default if it doesn't, or isn't on."""
        info = self._manager.plugins.get(plugin_id)
        return info.api._shared.get(name, default) if info is not None and info.running else default

    # ---------------------------------------------------------------- helpers
    def run_in_background(self, work, done=None):
        """Run work() on a separate thread (for slow things such as downloads);
        then done(result, error) on the app's thread. Don't touch the window from work()."""
        def run():
            try:
                result, error = work(), None
            except Exception as exc:     # handed to done()
                result, error = None, exc
                self.log("background work failed:\n" + traceback.format_exc())
            if done is not None and not self._closed:
                self._manager.call_soon(self, done, result, error)
        threading.Thread(target=run, daemon=True, name=f"plugin-{self.id}").start()

    def after(self, ms, callback):
        """callback() after ms milliseconds, on the app's thread."""
        self._app.root.after(ms, lambda: not self._closed and self._manager.guard(self._info, callback))

    def load_settings(self, default=None):
        path = os.path.join(self.data_dir, "settings.json")
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {} if default is None else default

    def save_settings(self, settings):
        os.makedirs(self.data_dir, exist_ok=True)
        path = os.path.join(self.data_dir, "settings.json")
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(settings, f, indent=1, ensure_ascii=False)
        replace(tmp, path)

    def log(self, message):
        """A line in today's file in data/logs/plugins."""
        self._manager.log(f"[{self.id}] {message}")


class PluginManager:
    def __init__(self, app, plugins_dir, data_dir, day_log):
        self.app = app
        self.plugins_dir = plugins_dir
        self.data_dir = data_dir
        self.day_log = day_log     # see core/logs.py
        self.plugins = {}          # id -> PluginInfo, in name order
        self.enabled = set()       # ids the user turned on (saved in the settings)
        self.trusted = {}          # id -> fingerprint of the files the user said yes to (saved too)
        self.seen = []             # what was in the plugins folder the last time (see in_folder)
        self.hidden = set()        # ids that aren't in the list in Settings (saved too); always off
        self.in_sidebar = {}       # id -> is the item that opens its pages in Settings in the sidebar? (saved too)
        self.paused = False        # started without plugins: none runs until the next start
        self.refused = []          # names of plugins that were on, but weren't started without asking
        # Python would run what's saved in a plugin's __pycache__ instead of the code itself, and
        # fingerprints leave that out. So for plugins it's kept elsewhere.
        sys.pycache_prefix = os.path.join(os.path.dirname(data_dir), "pycache")
        self._pending = []         # (api, callback, args) from background threads
        self._lock = threading.Lock()
        self.on_change = None      # called when sidebar items change

    # ---------------------------------------------------------------- finding
    def in_folder(self):
        """What tells if a plugin was put in the plugins folder, or taken out."""
        found = []
        try:
            names = sorted(os.listdir(self.plugins_dir))
        except OSError:
            names = []
        for name in names:
            try:
                found.append((name, os.stat(os.path.join(self.plugins_dir, name, "plugin.json")).st_mtime_ns))
            except OSError:
                pass            # not a plugin
        return found

    def discover(self):
        """Look for plugins in the plugins folder (running ones stay as they are)."""
        self.seen = self.in_folder()
        found = {}
        try:
            names = sorted(os.listdir(self.plugins_dir))
        except OSError:
            names = []
        for name in names:
            folder = os.path.join(self.plugins_dir, name)
            manifest_path = os.path.join(folder, "plugin.json")
            if not os.path.isfile(manifest_path) or not os.path.isfile(os.path.join(folder, "plugin.py")):
                continue
            try:
                with open(manifest_path, encoding="utf-8") as f:
                    manifest = json.load(f)
                if not isinstance(manifest, dict) or not _ID.match(str(manifest.get("id", ""))):
                    raise ValueError('plugin.json needs an "id" (lowercase letters, digits, - and _)')
            except (OSError, ValueError) as exc:
                self.log(f"skipped {folder}: {exc}")
                continue
            pid = manifest["id"]
            if pid in found:
                # Two plugins with one id (say, a copy of a folder): the one whose
                # folder is named after the id wins.
                keep, drop = (folder, found[pid].folder) if name == pid else (found[pid].folder, folder)
                self.log(f"skipped {drop}: the id “{pid}” is already used by {keep}")
                if keep == found[pid].folder:
                    continue
            old = self.plugins.get(pid)
            found[pid] = old if old is not None and old.running else PluginInfo(folder, manifest)
        # Plugins whose folder is gone: turn them off.
        for pid, info in self.plugins.items():
            if pid not in found and info.running:
                self.stop(pid)
        self.plugins = dict(sorted(found.items(), key=lambda kv: kv[1].name.casefold()))
        for info in self.plugins.values():
            self.may_run(info)
        return list(self.plugins.values())

    # ---------------------------------------------------------------- adding one from a zip file
    def unpack(self, archive):
        """Get the plugin in that zip file ready. Nothing in it runs. Returns a NewPlugin; raises
        AddError if it can't be added. (Can be used in a thread.)"""
        folder = os.path.join(os.path.dirname(self.data_dir), "adding")
        manifest, files, size = addplugin.unpack(archive, folder)
        try:
            if not isinstance(manifest, dict) or not _ID.match(str(manifest.get("id", ""))):
                raise AddError("There's a mistake in this plugin", "Its plugin.json has no good “id”. Ask who made it.")
            new = NewPlugin(PluginInfo(folder, manifest), files, size)
            info = new.info
            standard = trust.standard()
            same = next((other.name for other in list(self.plugins.values()) if other.id in standard and (
                other.id == info.id or other.name.casefold().strip() == info.name.casefold().strip())), None)
            if same or info.id in standard:
                raise AddError("It has the same name as a plugin of the player",
                               f"“{same or info.id}” comes with the player, and only an update can change it.")
            if info.needs_newer():
                raise AddError("It needs a newer player", f"It needs version {info.min_app_version[:20]}, and you have "
                               f"{__version__}. Look at Settings › Updates.")
            info.fingerprint = trust.fingerprint(folder)
            if info.fingerprint is None:
                raise AddError("It can't be unpacked", "Its files can't be read. Maybe your virus scanner stopped it.")
            return new
        except AddError:
            addplugin.clean(folder)
            raise

    def add(self, new):
        """Put it in the plugins folder. An older version goes to the Recycle Bin. A new one is off,
        and an updated one that was on runs again. Raises AddError."""
        pid, old = new.info.id, self.plugins.get(new.info.id)
        was_on = old is not None and (old.running or pid in self.enabled)
        try:
            if trust.fingerprint(new.info.folder) != new.info.fingerprint:
                raise AddError("Its files have changed", "Something changed them in the meantime. Nothing was added.")
            os.makedirs(self.plugins_dir, exist_ok=True)
            if old is None:
                target, number = os.path.join(self.plugins_dir, pid), 2
                while os.path.lexists(target):      # (something that isn't a plugin: leave that alone)
                    target, number = os.path.join(self.plugins_dir, f"{pid}-{number}"), number + 1
            else:
                target = old.folder
                if os.path.islink(target) or os.path.isjunction(target):
                    raise AddError("It can't be updated here", "Its folder in the plugins folder is a link to another "
                                   "folder. Change the files there.")
                self.stop(pid)
                # If something uses its files, this already fails, before anything is gone.
                addplugin.move(target, target + "~")
                addplugin.move(target + "~", target)
                to_recycle_bin([target])
                if os.path.lexists(target):
                    raise OSError("the old version couldn't be moved to the Recycle Bin")
            addplugin.move(new.info.folder, target)
        except (OSError, AddError) as exc:
            self.log(f"[{pid}] couldn't be added: {exc}")
            addplugin.clean(new.info.folder)
            self.discover()
            if was_on and pid in self.plugins and not self.plugins[pid].running:
                self.set_enabled(pid, True)
            if isinstance(exc, AddError):
                raise
            raise AddError(f"It couldn't be {'updated' if old else 'added'}", "Maybe one of its files is still in use. "
                           "Restart the player, and try again.") from None
        self.hidden.discard(pid)
        self.enabled.discard(pid)
        self.trusted.pop(pid, None)
        self.discover()
        info = self.plugins[pid]
        self.log(f"[{pid}] " + (f"updated from {old.version} to {info.version}" if old else f"added (version {info.version})"))
        if was_on and info.fingerprint == new.info.fingerprint:
            self.trust(info)                        # (the question about the update was about these files)
            self.set_enabled(pid, True)
        return self.plugins[pid]

    @staticmethod
    def read(manifest):
        """What a plugin.json says, of a plugin that isn't here (yet)."""
        return PluginInfo("", manifest)

    @staticmethod
    def forget(new):
        """The user doesn't want it after all."""
        addplugin.clean(new.info.folder)

    @staticmethod
    def same_files(info, new):
        return trust.fingerprint(info.folder) == new.info.fingerprint

    # ---------------------------------------------------------------- trust
    def may_run(self, info):
        """Look at its files: does it come with the player, or did the user say yes to it?"""
        info.fingerprint = now = trust.fingerprint(info.folder)
        standard, trusted = trust.standard().get(info.id), self.trusted.get(info.id)
        info.standard = now is not None and now == standard
        info.lookalike = standard is not None and not info.standard
        info.changed = trusted is not None and now != trusted and not info.standard
        return info.standard or (now is not None and now == trusted)

    def trust(self, info):
        """The user said yes to the files as they were when may_run() looked."""
        if info.fingerprint is not None:
            self.trusted[info.id] = info.fingerprint

    # ---------------------------------------------------------------- on / off
    def start_enabled(self):
        if self.paused:
            self.log("the player was started without plugins")
            return
        standard = trust.standard()
        for pid in list(self.enabled):
            if pid in self.plugins and pid not in standard and pid not in self.trusted and \
                    self.plugins[pid].fingerprint in trust.MOVED_OUT.get(pid, ()):
                self.trust(self.plugins[pid])       # (it came with the player when the user turned it on)
                self.log(f"[{pid}] doesn't come with the player any more; it stays on")
            if pid in self.plugins and not self.start(pid):
                info = self.plugins[pid]
                if not (info.standard or info.fingerprint == self.trusted.get(pid)):
                    self.refused.append(info.name)
                self._turned_off(pid)

    def _turned_off(self, pid):
        """It failed: show it as off in Settings, and don't try again next time."""
        self.enabled.discard(pid)
        try:
            self.app._save_state()
        except Exception:
            pass

    def set_enabled(self, pid, on):
        """The user's choice in Settings: start or stop it, and remember. (Started without plugins:
        only remember, it's for the next time.)"""
        if on:
            self.hidden.discard(pid)
            self.enabled.add(pid)
            info = self.plugins.get(pid)
            if self.paused and info is not None:
                info.error = info.problem()
                ok = not info.error
            else:
                ok = self.start(pid)
            if not ok:
                self.enabled.discard(pid)
            return ok
        self.enabled.discard(pid)
        self.stop(pid)
        return True

    def hide(self, pid, hidden=True):
        """Leave it out of the list in Settings. It's turned off too: nothing runs unseen."""
        if hidden:
            self.set_enabled(pid, False)
            self.hidden.add(pid)
        else:
            self.hidden.discard(pid)

    def remove(self, pid):
        """Turn it off and move its folder to the Recycle Bin. Returns False if that doesn't work.
        What it saved (in data/plugins) stays."""
        info = self.plugins[pid]
        self.set_enabled(pid, False)
        try:
            if os.path.islink(info.folder) or os.path.isjunction(info.folder):
                os.rmdir(info.folder)       # only the link: the real folder is somewhere else
            else:
                to_recycle_bin([info.folder])
        except OSError as exc:
            self.log(f"[{pid}] couldn't be removed: {exc}")
        gone = not os.path.lexists(info.folder)
        if gone:
            self.trusted.pop(pid, None)
            self.hidden.discard(pid)
            self.log(f"[{pid}] removed")
        self.discover()
        return gone

    def start(self, pid):
        info = self.plugins.get(pid)
        if info is None:
            return False
        if info.running:
            return True
        info.error = info.problem()
        if not info.error and not self.may_run(info):
            info.error = "Its files can't be read." if info.fingerprint is None else \
                "Its files have changed. Turn it on again if you trust that." if info.changed else \
                "Turned off, because it isn't from the player. Turn it on again if you trust it."
            self.log(f"[{pid}] not started: the user didn't say yes to these files")
        if info.error:
            return False
        api = PluginAPI(self, info)
        try:
            module = self._load(info)
            if not callable(getattr(module, "activate", None)):
                raise AttributeError("plugin.py has no activate(api) function")
            info.module, info.api = module, api
            module.activate(api)
        except Exception as exc:
            self.log(f"[{pid}] couldn't start:\n" + traceback.format_exc())
            info.error = f"Couldn't start: {exc}"
            info.api = None
            self._cleanup(api)
            return False
        api._ready = True
        self.log(f"[{pid}] started (version {info.version})")
        self.changed()
        return True

    def stop(self, pid):
        info = self.plugins.get(pid)
        if info is None or not info.running:
            return
        api = info.api
        deactivate = getattr(info.module, "deactivate", None)
        if callable(deactivate):
            self.guard(info, deactivate, api, stop_on_error=False)
        info.api = None
        self._cleanup(api)
        self.log(f"[{pid}] stopped")
        self.changed()

    def stop_all(self):
        self.emit("app_closing")
        for pid in list(self.plugins):
            self.stop(pid)

    def _cleanup(self, api):
        api._closed = True
        if api._listening and self.app is not None:
            self.app.stop_preview()
        if self.app is not None and hasattr(self.app, "ending"):
            if api._level != 1:
                api.set_level(1)
            if api._meter:
                api.measure_music(False)
            if api._ends:
                self.app.ending.count = None
                self.app.ending.cancel()
            api.song_note("")
        for win in list(api._windows):
            try:
                win.destroy()
            except Exception:
                pass
        api._windows.clear()
        api._items.clear()
        api._song_items.clear()
        api._song_menus.clear()
        api._blocks.clear()
        api._settings = None
        api._tools = {}
        api._rule_fields.clear()
        api._soon_choice = None
        api.mark_requested({})
        for callbacks in api._events.values():
            callbacks.clear()
        sys.modules.pop(self._module_name(api._info), None)
        self.changed()

    @staticmethod
    def _module_name(info):
        return f"musicplayer_plugins.{info.id.replace('-', '_')}"

    def _load(self, info):
        """Import plugin.py as a package, so it can import its own other files
        (from . import helpers)."""
        sys.modules.setdefault("musicplayer_plugins", types.ModuleType("musicplayer_plugins"))
        name = self._module_name(info)
        for key in [k for k in sys.modules if k == name or k.startswith(name + ".")]:
            del sys.modules[key]            # fresh code each time it's turned on
        spec = importlib.util.spec_from_file_location(
            name, os.path.join(info.folder, "plugin.py"), submodule_search_locations=[info.folder])
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        try:
            spec.loader.exec_module(module)
        except BaseException:
            sys.modules.pop(name, None)
            raise
        return module

    # ---------------------------------------------------------------- calling plugins
    def guard(self, info, callback, *args, stop_on_error=True):
        """Call into a plugin; an error stops that plugin instead of the app."""
        try:
            return callback(*args)
        except Exception as exc:
            self.log(f"[{info.id}] error:\n" + traceback.format_exc())
            if info.running and stop_on_error:
                info.error = f"Stopped after an error: {exc}"
                self.stop(info.id)
                self._turned_off(info.id)
                self.app._flash(f"Plugin “{info.name}” stopped after an error")
            return None

    def emit(self, event, *args):
        for info in list(self.plugins.values()):
            if info.running:
                for callback in list(info.api._events[event]):
                    self.guard(info, callback, *args)

    def remote(self, what, pid, params):
        """What a plugin answers to the remote control, see PluginAPI.add_remote()."""
        info = self.plugins.get(pid)
        ask = info.api._remote.get(what) if info is not None and info.running else None
        if ask is None:
            return {"ok": False, "error": f"the plugin “{pid}” isn't on"}
        found = self.guard(info, ask, params)
        return {"ok": True, **found} if isinstance(found, dict) else {"ok": False, "error": "that didn't work"}

    def remote_states(self):
        states = {}
        for info in list(self.plugins.values()):
            ask = info.api._remote.get("state") if info.running else None
            if ask is not None:
                found = self.guard(info, ask)
                if isinstance(found, dict):
                    states[info.id] = found
        return states

    def level(self, api):
        """How loud the music is with what this plugin and all the running ones want, see PluginAPI.set_level()."""
        part = api._level
        for info in self.plugins.values():
            if info.api is not None and info.api is not api:
                part *= info.api._level
        return part

    def sidebar_items(self):
        """[(plugin info, label, callback)] of the running plugins."""
        items = []
        for info in self.plugins.values():
            if info.running:
                if info.api._settings is not None and self.shows_in_sidebar(info):
                    items.append((info, info.name, info.api.open_settings))
                items += [(info, label, cb) for label, cb in info.api._items]
        return items

    def settings_pages(self):
        """[(plugin info, the titles of its pages)] of the running plugins that have pages in Settings."""
        return [(info, list(info.api._settings["pages"])) for info in self.plugins.values()
                if info.running and info.api._settings is not None]

    def page_hidden(self, pid, index):
        """Is this page of a plugin hidden now? (see hide_pages)"""
        info = self.plugins.get(pid)
        return info is not None and info.api is not None and index in info.api._hidden

    def rule_fields(self):
        """{label: test(path)} of the running plugins (see add_rule_field)."""
        fields = {}
        for info in self.plugins.values():
            if info.running:
                fields.update(info.api._rule_fields)
        return fields

    def soon_choices(self):
        """[(plugin info, its choice)] of the running plugins for “Starting soon…” (see add_soon_choice)."""
        return [(info, info.api._soon_choice) for info in self.plugins.values()
                if info.running and info.api._soon_choice is not None]

    def tools(self):
        """[(plugin info, name, build, its id)] of the tools of the running plugins."""
        return [(info, *tool, tool_id(info.id, key)) for info in self.plugins.values() if info.running
                for key, tool in info.api._tools.items()]

    def artist_lookup(self):
        """(name of the plugin, its lookup) of a running plugin that looks up artist info, or None."""
        return next(((info.name, (info, info.api._artist_lookup)) for info in self.plugins.values()
                     if info.running and info.api._artist_lookup is not None), None)

    def guard_lookup(self, lookup, name, parent, use):
        """Call a plugin's artist lookup (see artist_lookup); its window, or None."""
        info, callback = lookup[1]

        def guarded_use(**what):
            if info.running:            # (turned off in the meantime: nothing)
                use(**what)
        window = self.guard(info, callback, name, parent, guarded_use)
        return window if hasattr(window, "winfo_exists") else None

    def shows_in_sidebar(self, info):
        return self.in_sidebar.get(info.id, info.api is not None and info.api._settings is not None
                                   and info.api._settings["sidebar"])

    def show_in_sidebar(self, pid, on):
        self.in_sidebar[pid] = bool(on)
        self.changed()

    def blocks(self):
        """{"plugin/block": (plugin info, the block's details)} of the running plugins."""
        return {f"{info.id}/{name}": (info, spec) for info in self.plugins.values()
                if info.running and info.api._ready for name, spec in info.api._blocks.items()}

    def callback_failed(self, kind, exc, trace):
        """An error in something that was clicked, for example. The player goes on; if it's in a plugin, it
        goes to that plugin's log."""
        text = "".join(traceback.format_exception(kind, exc, trace))
        files = [os.path.normcase(os.path.abspath(f.filename)) for f in traceback.extract_tb(trace)]
        for info in self.plugins.values():
            folder = os.path.normcase(os.path.abspath(info.folder)) + os.sep
            if any(file.startswith(folder) for file in files):
                self.log(f"[{info.id}] error:\n" + text)
                return
        if sys.stderr is not None:
            print(text, file=sys.stderr)

    def song_menu_items(self, songs, album=False):
        """[(plugin info, label, callback)] for the menu of these songs, or of an album with these songs."""
        found = []
        for info in list(self.plugins.values()):
            for label, callback, when, albums in list(info.api._song_items) if info.running else ():
                if (albums if album else albums != "only") and (when is None or self.guard(info, when, list(songs))):
                    found.append((info, label, callback))
        return [item for item in found if item[0].running]      # (one can just have been stopped by an error)

    def song_menus(self, songs, kind, name=""):
        """[(plugin info, label, [(text, ticked?, callback)])], see PluginAPI.add_song_menu()."""
        found = []
        for info in list(self.plugins.values()):
            for label, build in list(info.api._song_menus) if info.running else ():
                items = self.guard(info, build, list(songs), kind, name)
                if items:
                    found.append((info, label, items))
        return [menu for menu in found if menu[0].running]

    def call_soon(self, api, callback, *args):
        """From a background thread: run on the app's thread (see poll)."""
        with self._lock:
            self._pending.append((api, callback, args))

    def poll(self):
        """Called by the app's tick."""
        with self._lock:
            pending, self._pending = self._pending, []
        for api, callback, args in pending:
            if not api._closed:
                self.guard(api._info, callback, *args)

    def requested(self, path):
        """Who requested this song in Up next, and the logo to show (or None): ("Ann", logo), or ("", None)."""
        return next(((info.api._requested[path], info.api._logo) for info in self.plugins.values()
                     if info.api is not None and path in info.api._requested), ("", None))

    def changed(self):
        if self.on_change is not None:
            self.on_change()

    # ---------------------------------------------------------------- log
    def log(self, message):
        self.day_log.line(message)
