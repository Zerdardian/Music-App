"""Music player desktop app (Tkinter GUI)."""

import os
import queue
import threading
import datetime
import json
import random
import shutil
import subprocess
import sys
import time
import tkinter as tk
import unicodedata
from collections import Counter, defaultdict
from tkinter import filedialog, messagebox, ttk
from tkinter import font as tkfont

from PIL import Image, ImageTk

from .ui.albums import AlbumGrid
from .core.added import AddedDates
from .core.favourites import Favourites
from .core.better import BetterStore
from .core.loops import MOST as LOOP_MOST, LoopStore
from .core.trims import CUT_FADE, TrimStore, silent_songs
from .core.filenames import is_steam
from .core import opened
from .core.formats import Doubles, find_pairs
from .core import renaming
from .core import tidy
from .core.plfolders import LIST as FOLDER_LIST, SMART as FOLDER_SMART, Folders
from .core.analysis import MAX_LEVEL_SECONDS, MAX_TAIL_SECONDS, Analyzer
from .core.listens import ListenLog, fmt_duration
from .core.artistinfo import ArtistInfo
from .core.series import Series, is_series
from .core.moods import MoodStore, is_mood
from .core.rounds import Rounds
from .gamemusic import GameMusic
from .core.watcher import FolderWatcher, is_there
from . import __version__
from .plugins import PluginManager
from .core.themes import (ACCENTS, DEFAULT_ACCENT, DEFAULT_THEME, ROLES, THEMES, accent_from_cover,
                          palette, set_title_bar)
from .ui.stats import StatsPanel
from .ui.moods import MoodsEditor, MoodsPanel, mood_menu
from .core.history import HEARD_SECONDS, PLAY_FRACTION, PLAY_SECONDS, PlayHistory
from .core import checkup, equalizer, layouts, mythemes, report
from .core.jsonfile import load_json, write_json
from .core.loudness import LoudnessStore
from .core.recycle import to_recycle_bin
from .core.artists import UNKNOWN as UNKNOWN_ARTIST, WHOLE, artist_keys, display_name, is_artist, set_whole, \
    split_names, splits
from .core.albumgroups import VARIOUS, AlbumGroups
from .core.covers import CoverStore
from .ui.dragdrop import FilesFromOutside, SongDrag
from .ui.opened import OpenedBar
from .ui.closing import ASK, CHOICES, CLOSE, MINI, MINIMISE, QUIT, TASKBAR, TRAY, ButtonQuestion
from .ui.hover import CellHover
from .ui.mini import MiniPlayer, TrayPopup
from .ui.sidebar import ScrollingSide
from .core.logs import DayLog, ErrorStream
from .core.library import Loader, MetaCache
from .control.mediakeys import MediaKeys
from .core.player import (CROSSFADE_CHOICES, READ_AHEAD, SOFT_CHOICES, SUPPORTED_EXTENSIONS, Player,
                          output_devices, read_embedded_cover, read_metadata)
from .control.remote import RemoteServer, png_bytes
from .ui.modal import asking, wait_over
from .control.instance import InstanceGuard
from .control.tray import PAUSED, PLAYING, Tray
from .control.filedrop import FileDrop
from .control import autostart, moments, openwith, streamdeck
from .ui.better import BetterWindow
from .ui.loops import LoopEditor
from .ui.trim import TrimEditor, TrimMany
from .ui.report import AfterCrash, ReportWindow
from .ui.checkup import CheckupWindow
from .ui.tidy import TidyWindow
from .ui.copystick import CopyWindow
from .ui.duplicates import DuplicatesWindow
from .ui.equalizer import EqualizerPanel
from .ui.settings import SettingsWindow
from .ui.tools import ToolsPanel
from .ui.playlistfiles import ADD, KEEP, REPLACE, DropSign, ImportCheck, SaveChoice
from .core import playlistfile
from .core import smartlists
from .core.soon import DRIFT, Soon, clock, in_minutes, starts_at
from .ui.soon import MINUTES as SOON_MINUTES
from .ui.soon import SoonDialog, SoonPanel
from .ui.stream import Breaks, Ending
from .ui.smarteditor import SmartBar, SmartEditor
from .core.storage import Storage
from .ui.layout import (EQUALIZER, IN_ROW, MORE, NEXT, OPTIONS, PAUSE, PLAY, PREVIOUS, REPEAT, REPEAT_ONE, SHUFFLE, SLEEP,
                        SPEAKER, STOP, Arranger, IconButton, ShortLabel, StatusCopy, StatusLabel)
from .ui.options import MoreMenu, RowButtons
from .ui import fonts
from .ui.layouteditor import LayoutEditor
from .ui.pluginquestion import short
from .ui.tageditor import TagEditor
from .ui.artistedit import ArtistEditor
from .ui.artisthead import ArtistHead
from .ui.serieshead import SeriesEditor, SeriesHead
from .ui.renamer import RenameFiles
from .ui.themeeditor import ThemeEditor
from .core.tags import TagError, write_tags
from .core.pluginupdates import AGAIN, PluginUpdates
from .core.updater import Updater
from .core import backup

# The project folder (one up from this package): data/ lives there, next to main.py.
APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(APP_DIR, "data")  # settings, library, playlists, session (see storage.py)
PLUGINS_DIR = os.path.join(APP_DIR, "plugins")   # one folder per plugin (see plugins.py)
# Older versions kept everything in these two files; they're converted on first start.
STATE_FILE = os.path.join(APP_DIR, "playlist.json")
CACHE_FILE = os.path.join(APP_DIR, "library_cache.json")

# Colours: set from the theme (core/themes.py) by _set_palette; these are the
# default dark theme with the green accent.
BG = "#181a20"
PANEL = "#22252d"
FG = "#e8e8ec"
MUTED = "#8a8f9c"
ACCENT = "#1db954"
TRACK_BG = "#3a3e49"
SOFT = "#c8cad0"            # the ⚙ button
ACCENT_ACTIVE = "#25d865"   # accent buttons under the mouse
ON_ACCENT = "#000000"       # text on accent buttons


def _set_palette(p):
    globals().update({role: p[role] for role in ROLES})

# Song table columns: id -> (heading, width, stretch, anchor)
COLUMNS = {
    "num": ("#", 44, False, "e"),
    "title": ("Title", 240, True, "w"),
    "artist": ("Artist", 160, True, "w"),
    "album": ("Album", 180, True, "w"),
    "year": ("Year", 56, False, "center"),
    "length": ("Length", 64, False, "e"),
    "stat": ("Plays", 120, False, "e"),   # only in Recently / Most played
}
COVER_MARGIN = 8       # pixels above and below a cover in the list, together
# How the grids can be sorted: {order: (its button, the largest or newest first at first?)}
GRID_SORTS = {"album_sort": {"artist": ("Artist", False), "title": ("A to Z", False), "year": ("Release date", True)},
              "artist_sort": {"title": ("A to Z", False), "albums": ("Number of albums", True)},
              "series_sort": {"songs": ("Number of songs", True), "title": ("A to Z", False)}}
SLEEP_MINUTES = (15, 30, 45, 60, 90)   # the sleep timer's choices
MOST_SKIPPED = 100    # songs in a row that can't be played, before the music stops
OPEN_WAIT = 500       # ms to wait for the other files of a selection opened from Explorer
SLEEP_FADE = 10       # seconds the music fades out before the sleep timer pauses it
PEEK_SECONDS = 8   # how long the mini player shows for the Stream Deck key, unless it says otherwise
TAIL_LEAD = 45   # seconds before a crossfade: get the end of the song ready (decoding a
                 # long song being measured in the background can hold it up a few seconds)

# Gradual loading. Files are read on a background thread; every POLL_MS the
# window adds the rows that are ready, at most MAX_ROWS_PER_POLL of them and
# for at most POLL_BUDGET seconds, so it always stays responsive.
POLL_MS = 30
MAX_ROWS_PER_POLL = 250
POLL_BUDGET = 0.012

# Views (what the main area shows). Playlists are identified by their name
# (a string); one album by its album key, a tuple ("album", artist, title);
# one artist by ("artist", name in lower case); one game series by ("series", its id).
LIBRARY = None          # "All music"
ALBUMS = ("albums",)    # the grid of album covers
ARTISTS = ("artists",)  # the grid of artists
SERIES = ("series",)    # the grid of game series (see core/series.py)
MOODS = ("moods",)      # the page of moods (see core/moods.py); one mood's songs: ("mood", name)
QUEUE = ("queue",)      # "Up next": songs queued with Play next / Add to queue
RECENT = ("recent",)    # songs heard lately, newest first
MOST = ("most",)        # most played songs
GRIDS = (ALBUMS, ARTISTS, SERIES)
ADDED = ("added",)      # songs added lately, newest first
FAVOURITES = ("favourites",)
NEVER = ("never",)      # songs never listened to
REDISCOVER = ("rediscover",)    # played often, but not lately
FORGOTTEN = ("forgotten",)      # favourites not heard lately
STATS = ("stats",)              # listening stats (a page, not a list of songs)
HISTORY_VIEWS = (RECENT, MOST)
SMART_VIEWS = (ADDED, RECENT, MOST, NEVER, REDISCOVER, FORGOTTEN)   # the sidebar's SMART LISTS
LIST_VIEWS = (FAVOURITES,) + SMART_VIEWS   # lists the app puts together (with an extra column)
NAV_VIEWS = (LIBRARY, ALBUMS, ARTISTS, SERIES, MOODS, FAVOURITES, QUEUE, STATS)   # the sidebar's LIBRARY list, top to bottom
FAVOURITES_NAV_INDEX = NAV_VIEWS.index(FAVOURITES)
# Remote names for the app's own lists ("smart:favourites" etc.), so they can't clash with playlists.
REMOTE_LISTS = {"smart:" + view[0]: view for view in LIST_VIEWS}
STAT_HEADINGS = {ADDED: "Added", RECENT: "Last played", MOST: "Plays", FAVOURITES: "Favourited",
                 NEVER: "Added", REDISCOVER: "Last played", FORGOTTEN: "Last played",
                 QUEUE: "Requested"}          # (only when a plugin added requests)
REQUESTED_WIDTH = 96
REQUEST_LOGO = 18
REDISCOVER_PLAYS = 3            # Rediscover: played at least this often…
REDISCOVER_DAYS = 60            # …but not in this many days
FORGOTTEN_DAYS = 30             # Forgotten favourites: not heard in this many days
ADDED_LIMIT = 500   # songs in Recently added (an album at the end is shown whole)
QUEUE_NAV_INDEX = NAV_VIEWS.index(QUEUE)


def is_album(view):
    return isinstance(view, tuple) and len(view) == 3 and view[0] == "album"


def is_smart(view):
    """One of the user's own smart playlists: ("smart", name)."""
    return isinstance(view, tuple) and len(view) == 2 and view[0] == "smart"


def is_folder(view):
    """A folder of playlists, with all their songs: ("folder", its id), see core/plfolders.py."""
    return isinstance(view, tuple) and len(view) == 2 and view[0] == "folder"


PAGES_BACK = 50     # how many pages Back remembers


def on_grid(view):
    """Is this shown as covers, instead of a list of songs?"""
    return view in GRIDS or is_series(view)


def is_check(view):
    """Songs the library check-up found: ("check", one of checkup.SONGS)."""
    return isinstance(view, tuple) and len(view) == 2 and view[0] == "check"


def is_list(view):
    """A list the app puts together (with an extra column): Favourites, the smart lists, own smart playlists.
    And what the check-up found (without one)."""
    return view in LIST_VIEWS or is_smart(view) or is_check(view) or is_mood(view) or is_folder(view)


def fmt_when(timestamp):
    """When a song was last heard: "Today 14:32", "Yesterday 09:10", "Mon 20:15", "3 Dec"."""
    if not timestamp:
        return ""
    then = time.localtime(timestamp)
    days = (datetime.date.today() - datetime.date(then.tm_year, then.tm_mon, then.tm_mday)).days
    clock = time.strftime("%H:%M", then)
    if days <= 0:
        return f"Today {clock}"
    if days == 1:
        return f"Yesterday {clock}"
    if days < 7:
        return f"{time.strftime('%a', then)} {clock}"
    if then.tm_year == time.localtime().tm_year:
        return f"{then.tm_mday} {time.strftime('%b', then)}"
    return f"{then.tm_mday} {time.strftime('%b', then)} {then.tm_year}"


def fmt_day(timestamp):
    """When a song was added: "Today", "Yesterday", "Monday", "3 Dec", "3 Dec 2024"."""
    if not timestamp:
        return ""
    then = time.localtime(timestamp)
    days = (datetime.date.today() - datetime.date(then.tm_year, then.tm_mon, then.tm_mday)).days
    if days <= 0:
        return "Today"
    if days == 1:
        return "Yesterday"
    if days < 7:
        return time.strftime("%A", then)
    if then.tm_year == time.localtime().tm_year:
        return f"{then.tm_mday} {time.strftime('%b', then)}"
    return f"{then.tm_mday} {time.strftime('%b', then)} {then.tm_year}"


def view_to_json(view):
    """Views as saved in the state file (tuples can't go in JSON as-is)."""
    if view == ALBUMS:
        return {"special": "albums"}
    if view == ARTISTS:
        return {"special": "artists"}
    if view == SERIES:
        return {"special": "series"}
    if is_series(view):
        return {"series": view[1]}
    if view in LIST_VIEWS:
        return {"special": view[0]}
    if view == QUEUE:
        return {"special": "queue"}
    if view == STATS:
        return {"special": "stats"}
    if view == MOODS:
        return {"special": "moods"}
    if is_mood(view):
        return {"mood": view[1]}
    if is_album(view):
        return {"album": list(view)}
    if is_artist(view):
        return {"artist": view[1]}
    if is_smart(view):
        return {"smart": view[1]}
    if is_folder(view):
        return {"folder": view[1]}
    if is_check(view):
        return LIBRARY
    return view  # None (All music) or a playlist name


def view_from_json(value):
    if isinstance(value, dict):
        if value.get("special") == "albums":
            return ALBUMS
        if value.get("special") == "artists":
            return ARTISTS
        if value.get("special") == "series":
            return SERIES
        if isinstance(value.get("series"), str):
            return ("series", value["series"])
        for view in LIST_VIEWS:
            if value.get("special") == view[0]:
                return view
        if isinstance(value.get("artist"), str):
            return ("artist", value["artist"])
        if isinstance(value.get("smart"), str):
            return ("smart", value["smart"])
        if isinstance(value.get("folder"), str):
            return ("folder", value["folder"])
        if value.get("special") == "queue":
            return QUEUE
        if value.get("special") == "stats":
            return STATS
        if value.get("special") == "moods":
            return MOODS
        if isinstance(value.get("mood"), str):
            return ("mood", value["mood"])
        if isinstance(value.get("album"), list) and len(value["album"]) == 3:
            return tuple(value["album"])
        return LIBRARY
    return value if isinstance(value, str) else LIBRARY


def iter_audio_files(folder):
    """Yield audio files in a folder (and subfolders), one directory at a time."""
    for dirpath, dirnames, files in os.walk(folder):
        dirnames.sort()
        for name in sorted(files):
            if os.path.splitext(name)[1].lower() in SUPPORTED_EXTENSIONS:
                yield os.path.join(dirpath, name)


def is_mac_leftover(path):
    """A Mac puts a small "._Song.mp3" next to "Song.mp3" (often in a __MACOSX folder of a zip).
    It looks like a song, but there's no music in it."""
    if not os.path.basename(path).startswith("._"):
        return False
    try:
        with open(path, "rb") as f:
            return f.read(4) == b"\x00\x05\x16\x07"
    except OSError:
        return False


def is_inside(path, folder):
    try:
        return os.path.commonpath([os.path.normcase(path), os.path.normcase(folder)]) == os.path.normcase(folder)
    except ValueError:  # different drives
        return False


def fmt_time(seconds):
    seconds = int(max(0, seconds))
    return f"{seconds // 60}:{seconds % 60:02d}"


def normalise(text):
    """Lower-case and without accents, so "beyonce" finds "Beyoncé"."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def backup_day(when):
    """"2026-12-13 01.30.00" -> "13 December 2026, 01:30"."""
    try:
        t = time.strptime(when, "%Y-%m-%d %H.%M.%S")
    except (TypeError, ValueError):
        return "an unknown day"
    return f"{t.tm_mday} {time.strftime('%B %Y, %H:%M', t)}"


def plural(n, word="song"):
    return f"{n:,} {word}{'' if n == 1 else 's'}"


class SeekBar(tk.Canvas):
    """A clickable/draggable progress bar."""

    def __init__(self, master, on_seek, **kw):
        super().__init__(master, height=14, bg=BG, highlightthickness=0, cursor="hand2", **kw)
        self.on_seek = on_seek
        self.fraction = 0.0
        self.dragging = False
        self.bind("<Configure>", lambda e: self.redraw())
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<ButtonRelease-1>", self._release)

    def _fraction_at(self, x):
        width = max(1, self.winfo_width())
        return max(0.0, min(1.0, x / width))

    def _press(self, event):
        self.dragging = True
        self.set(self._fraction_at(event.x), force=True)

    def _drag(self, event):
        self.set(self._fraction_at(event.x), force=True)

    def _release(self, event):
        self.dragging = False
        self.on_seek(self._fraction_at(event.x))

    def set(self, fraction, force=False):
        if self.dragging and not force:
            return
        self.fraction = fraction
        self.redraw()

    def redraw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        mid = h // 2
        self.create_line(6, mid, w - 6, mid, fill=TRACK_BG, width=4, capstyle="round")
        x = 6 + (w - 12) * self.fraction
        self.create_line(6, mid, x, mid, fill=ACCENT, width=4, capstyle="round")
        self.create_oval(x - 6, mid - 6, x + 6, mid + 6, fill=FG, outline="")


class VolumeBar(SeekBar):
    """The volume, looking like the time bar. `variable` is 0 to 100."""

    def __init__(self, master, variable, on_change, **kw):
        super().__init__(master, on_seek=on_change, **kw)
        self.set(variable.get() / 100)
        trace = variable.trace_add("write", lambda *_: self.set(variable.get() / 100, force=True))
        self.bind("<Destroy>", lambda e: e.widget is self and variable.trace_remove("write", trace), add="+")

    def _fraction_at(self, x):          # (it's short, so the knob has to be exactly at the mouse)
        return max(0.0, min(1.0, (x - 6) / max(1, self.winfo_width() - 12)))

    def _press(self, event):
        self.on_seek(self._fraction_at(event.x))

    _drag = _press                      # heard straight away, not only when the mouse button is let go
    _release = _press


def key_down(*keys):
    """Is one of these (Windows key codes) held down now, in whatever window?"""
    try:
        import ctypes
        return any(ctypes.windll.user32.GetAsyncKeyState(key) & 0x8000 for key in keys)
    except (AttributeError, OSError):
        return False


def windows_key_down():
    return key_down(0x5B, 0x5C)


def shift_down():
    return key_down(0x10)


NO_PLUGINS = "--without-plugins"        # starts like with Shift held down


def ask_name(parent, title, prompt, initial=""):
    """Small dark dialog asking for a name. Returns the text, or None if cancelled."""
    win = tk.Toplevel(parent, bg=BG)
    win.title(title)
    win.transient(parent)
    win.resizable(False, False)
    result = {"value": None}
    ttk.Label(win, text=prompt, padding=(16, 14, 16, 6)).pack(anchor="w")
    var = tk.StringVar(value=initial)
    entry = tk.Entry(win, textvariable=var, width=36, bg=PANEL, fg=FG, insertbackground=FG,
                     relief="flat", font=("Segoe UI", 11), highlightthickness=1,
                     highlightbackground=TRACK_BG, highlightcolor=ACCENT)
    entry.pack(padx=16, ipady=4, fill="x")
    entry.select_range(0, "end")
    entry.focus_set()

    def ok(event=None):
        if var.get().strip():
            result["value"] = var.get().strip()
            win.destroy()

    buttons = ttk.Frame(win, padding=(16, 12, 16, 14))
    buttons.pack(fill="x")
    ttk.Button(buttons, text="Cancel", command=win.destroy).pack(side="right")
    ttk.Button(buttons, text="OK", command=ok).pack(side="right", padx=6)
    win.bind("<Return>", ok)
    win.bind("<Escape>", lambda e: win.destroy())
    win.update_idletasks()
    x = parent.winfo_rootx() + (parent.winfo_width() - win.winfo_width()) // 2
    y = parent.winfo_rooty() + (parent.winfo_height() - win.winfo_height()) // 3
    win.geometry(f"+{max(0, x)}+{max(0, y)}")
    wait_over(win, parent)
    parent.wait_window(win)
    return result["value"]


class MusicApp:
    QUEUE_NAV_INDEX = QUEUE_NAV_INDEX
    FAVOURITES_NAV_INDEX = FAVOURITES_NAV_INDEX
    def __init__(self, root, with_windows=False, without_plugins=False):
        self.root = root
        self.with_windows = with_windows    # Windows started it, not the user
        self.player = Player(schedule=root.after)
        self.eq_own = {}            # the user's own settings of the equalizer: name -> bands
        self.player.on_error = self._cant_play

        # Library ("All music") and playlists. Playlists store file paths; a
        # playlist shows the songs that are currently in the library.
        self.library = []           # every song that has been added, in display order
        self._known = set()         # same paths, for fast lookups
        self.playlists = {}         # name -> list of paths (in playlist order)
        self.smart = {}             # name -> rules of the user's own smart playlists (core/smartlists.py)
        self.pl_folders = Folders()     # folders of playlists in the sidebar (core/plfolders.py)
        self._pl_rows = []              # the lines of the sidebar's playlists: (kind, value, depth), see Folders.rows
        self._pl_drag = None            # a playlist or folder dragged in the sidebar: {"row", "y", "moved"}
        self._playlists_seen = None     # what the playlists were, for smart playlists with "In a playlist"
        self._smart_job = None          # the open smart playlist is put together again, songs were loaded
        self.meta = {}              # path -> tags (title, artist, album, ...)

        # What's on screen: the current view and the paths shown in the table.
        self.view = LIBRARY
        self.rows = self.library    # for the library view this IS self.library
        self._sorts = {}            # view -> (column, descending) of its last header click

        # Playback: which list the music is playing from, and where in it.
        self.queue_src = LIBRARY
        self._queue_pos = 0

        self.covers = CoverStore(placeholder_bg=TRACK_BG, placeholder_fg=MUTED)
        self.track_album = {}       # path -> album key
        self.album_rows = defaultdict(set)  # album key -> paths in the library
        self.artist_rows = defaultdict(set)  # artist key -> paths (see core/artists.py)
        self.track_artists = {}     # path -> its artist keys
        self._artist_infos = {}     # artist key -> grid item (name, counts, picture), until they change
        self._row_image = {}        # path -> image name shown on that row (current view)
        self._highlighted = None
        self.folders = []           # music folders, rescanned on every start
        # A backup the user chose to restore goes in place before anything is read.
        restored = None
        try:
            restored = backup.apply_restore(DATA_DIR)
        except OSError as exc:
            restored = exc
        self.backups = backup.Backups(DATA_DIR, __version__)
        self.backup_var = tk.BooleanVar(value=True)     # Settings › Backup: one every day
        self._told_about_backup = False
        # Read the saved data first: converting an old save also moves the tag cache.
        self.storage = Storage(DATA_DIR, legacy_state=STATE_FILE, legacy_cache=CACHE_FILE)
        self._saved = self.storage.load()
        self.cache = MetaCache(self.storage.cache_file)
        self.grid_sorts = {}        # "album_sort" / "artist_sort" -> [order, the other way around?]
        for name, orders in GRID_SORTS.items():
            saved = self._saved.get(name)
            good = isinstance(saved, list) and len(saved) == 2 and saved[0] in list(orders) and isinstance(saved[1], bool)
            self.grid_sorts[name] = list(saved) if good else [next(iter(orders)), False]
        self.base_look = fonts.clean(self._saved)   # Settings › Layout: the font, the text size and the row height
        looks = self._saved.get("layout_looks")
        # layouts with rows and text of their own (Compact): layout id -> {"row_height", "text_size"}
        self.layout_looks = {k: v for k, v in looks.items() if isinstance(k, str) and isinstance(v, dict)} \
            if isinstance(looks, dict) else {}
        self.look = self.base_look                  # what's in use now: with those of the layout
        # Settings › Library: artist names that are never split (before any song is read)
        whole = self._saved.get("whole_artists")
        self.whole_artists = [n for n in whole if isinstance(n, str) and n.strip()] if isinstance(whole, list) \
            else list(WHOLE)
        set_whole(self.whole_artists)
        self.fonts = fonts.Fonts(root)
        self.covers.set_thumb_size(self.look["row_height"] - COVER_MARGIN)
        self.covers.load_thumb_cache(self.storage.thumbs_file)
        library_dir = os.path.dirname(self.storage.cache_file)
        self.history = PlayHistory(os.path.join(library_dir, "history.json"))
        self.added = AddedDates(os.path.join(library_dir, "added.json"))
        self.favourites = Favourites(os.path.join(library_dir, "favourites.json"))
        self.loudness = LoudnessStore(os.path.join(library_dir, "loudness.json"))
        self.moods = MoodStore(os.path.join(library_dir, "moods.json"))
        self.rounds = Rounds(os.path.join(library_dir, "shuffle_rounds.json"))     # shuffle in rounds (227)
        self._rounds_save = None
        self.game_music = GameMusic(self, os.path.join(library_dir, "games.json"))     # Settings › Games
        self.game_music.start()
        self.listens = ListenLog(os.path.join(library_dir, "listens.jsonl"))   # for the stats
        self.artist_info = ArtistInfo(library_dir)  # pictures, names and texts the user gave artists
        self.series = Series(os.path.join(library_dir, "series.json"))
        self._series_cache = {}     # SERIES -> {id: album keys}, ("series", id) -> songs (until something changes)
        self._back_to = None        # the series an album was opened from
        self._pages = []            # the pages seen before this one, for Back (newest last)
        self._going_back = False
        self._title_font = None     # the title, underlined (it's a link to the playing song)
        self._title_was = None
        self._stats_refreshed = 0.0
        self.analyzer = Analyzer()  # helper process: loudness + the ends of songs for crossfades
        # Songs removed from the library that sit in a music folder: the folder
        # scan at start-up leaves them out, so removing them sticks.
        self._excluded_file = os.path.join(library_dir, "removed.json")
        self.excluded = set(load_json(self._excluded_file, {}).get("paths", []))
        # Groups of songs the user said aren't duplicates of each other.
        self._not_dupes_file = os.path.join(library_dir, "not_duplicates.json")
        self.not_duplicates = [set(g) for g in load_json(self._not_dupes_file, {}).get("groups", [])]
        self.duplicates_window = None
        self.checkup = checkup.Choices(os.path.join(library_dir, "checkup.json"))
        self.checkup_window = None
        self.data_dir = DATA_DIR
        self.report_choices = report.Choices(DATA_DIR)      # Report a problem (core/report.py)
        self.report_window = None
        self.crash_window = None
        self._crashed = report.started(DATA_DIR, __version__)   # did the last one close unexpectedly? (when, or None)
        if self._crashed and not self.report_choices.never_ask:
            self.root.after(4000, self._ask_after_crash)
        self.loops = LoopStore(os.path.join(library_dir, "loops.json"))       # the endless loop (core/loops.py)
        self.trims = TrimStore(os.path.join(library_dir, "trims.json"))       # trimmed songs (core/trims.py)
        self.trim_editor = None
        self._trim_job = None
        self.loop_on = False        # ∞ was pressed
        self.loop_editor = None
        self._loop_asked = set()    # songs asked to be listened to for a loop, right now
        self._loop_pcm = None       # (path, audio format, pcm) of the song that plays: what the loop plays from
        self._loop_whole = None     # the song whose pcm was asked for
        self._loop_tried = None     # the song the loop was started for (or found to have none)
        self._loop_todo = None      # songs still to listen to in the background (iterator; False: done)
        self._loop_pending = {}     # path -> since
        self._again_todo = None     # Listen again for all without a loop: songs still to do (list), None: not asked
        self.better = BetterStore(os.path.join(library_dir, "better.json"))   # Better versions (core/better.py)
        self.better_window = None
        # Tidy up folders (core/tidy.py): the folders left out, and the last tidy-up (to undo it, also later)
        self._tidy_file = os.path.join(library_dir, "tidy.json")
        saved = load_json(self._tidy_file, {})
        self.tidy_choices = {"left_out": [p for p in saved.get("left_out", []) if isinstance(p, str)],
                             "names": {k: v for k, v in (saved.get("names") or {}).items()
                                       if isinstance(k, str) and isinstance(v, str)},
                             "series": {k: v for k, v in (saved.get("series") or {}).items()
                                        if isinstance(k, str) and isinstance(v, str)},
                             "unticked": [p for p in saved.get("unticked", []) if isinstance(p, str)]}
        self._tidy_last = saved.get("last") if isinstance(saved.get("last"), dict) else None
        self.tidy_window = None
        self.tidy_job = None
        self._better_todo = None    # songs still to look at (an iterator; False: all done)
        self._better_pending = {}   # path -> since (time.monotonic())
        self.copy_window = None
        # The same song in two formats: only the best one is shown (see core/formats.py)
        self.doubles = Doubles(os.path.join(library_dir, "hidden.json"))
        self.best_var = tk.BooleanVar(value=True)    # Settings › Library
        self._doubles_due = False   # look for them at the next _tick
        self._doubles_later = False # …once the playing song is over: its copy can't be hidden now
        self.groups = AlbumGroups() # which songs are one album, also with many artists
        self.loader = Loader(self.covers, self.cache, self.doubles, self.groups)  # reads files in the background
        self._polling = False
        self._scan_added = 0
        self._unloaded_saved = []   # saved library entries not loaded yet
        self._startup_known = None  # while the saved library loads at start-up: its songs
        self.shuffle = tk.BooleanVar(value=False)
        self.shuffle_how = "rounds"     # "rounds": every song of the list once before any comes again; "classic": any song
        self.unplayed_first = False     # in a round, songs never played come first
        self.repeat = tk.StringVar(value="off")   # off | all | one
        self.output_var = tk.StringVar(value="")  # selected output device ("" = default)
        self.output_pref = None     # the device the user chose (kept even while unplugged)
        self._notice = None         # message to show in the status area once loading is done
        self.query = []             # search words (normalised); empty = show everything
        self._search_job = None
        self._search_text = {}      # path -> normalised "title artist album ..." for searching
        self.autoplay = tk.BooleanVar(value=False)  # start playing the resumed song on launch
        self.crossfade = tk.IntVar(value=6)         # Settings: crossfade seconds (0 = off)
        self.crossfade_albums = tk.BooleanVar(value=False)  # also between songs of one album
        self.levelling = tk.BooleanVar(value=True)  # Settings: volume levelling
        self.tray_var = tk.BooleanVar(value=True)   # Settings: the icon by the clock
        self.popup_var = tk.BooleanVar(value=True)  # Settings: a small player when pointing at that icon
        self.tray_popup = None      # (made when it's needed)
        self.mini = None            # the mini player, the same
        self.mini_place = {}        # where it is ("x", "y"), and if it stays there ("pinned") and on top ("top")
        self.window_buttons = {CLOSE: ASK, MINIMISE: ASK}       # Settings: what ✕ and minimise do
        # The row under the play buttons: the order of its buttons, and which show there (the rest is in ⋯)
        self.row_buttons = {"order": [part for part, _n, _i in OPTIONS], "shown": list(IN_ROW)}
        self.more_menu = self.row_window = None
        self._options_job = None
        self.autostart_hidden = tk.BooleanVar(value=False)  # Settings: in the tray when Windows started it
        self.open_with = tk.BooleanVar(value=True)          # Settings: in Explorer's "Open with" for music files
        self.open_how = tk.StringVar(value="now")           # a file opened while music plays: "now" or "next" (Up next)
        self.open_keep = tk.StringVar(value="stay")         # opened files: "stay" where they are, or "ask" each time
        self.outside = set()        # songs opened from outside the library (Open with): they play, but aren't in it
        self._opening = []          # files opened just now, played together once they've all come in
        self._opening_job = None
        self._resume_library = None     # what to resume: the last library song, while an opened file plays
        self.autostart_wait = tk.BooleanVar(value=False)    # Settings: and no music until the user presses play
        self._autostart_told = False    # the message about starting with Windows was shown
        self._question = None       # the open question about that
        self._just_minimise = False     # the player minimises itself: no question
        self._place = (0, 0, 1060, 740)     # of the window, when it was last visible
        self._zoomed = False        # it was maximised then
        self.notify_var = tk.BooleanVar(value=True)  # Settings: notification when a song starts
        self.theme_var = tk.StringVar(value=DEFAULT_THEME)     # Settings › Appearance
        self.accent_var = tk.StringVar(value=DEFAULT_ACCENT)
        self.theme_accent = tk.BooleanVar(value=True)       # use the theme's own accent, if it has one
        self.themes_dir = os.path.join(DATA_DIR, "themes")  # the user's own themes (see mythemes.py)
        self.theme_problems = []    # files there that can't be used: (file, what's wrong)
        self.theme_editor = None    # the window to make or change a theme, while it's open
        self._accent_before = True  # theme_accent from before that
        self._theme_before = None   # while a theme is being made or changed: the one to save and go back to
        self.watch_var = tk.BooleanVar(value=True)   # Settings › Library: add new songs right away
        self.watcher = FolderWatcher(SUPPORTED_EXTENSIONS, iter_audio_files, lambda: self._known | set(self.doubles.songs))
        self.updater = Updater(APP_DIR, DATA_DIR, __version__)
        self.updates_var = tk.BooleanVar(value=True)   # Settings › Updates: look for new versions
        self._told_about_update = None      # the version there was a message about
        self._gone_playing = set()    # the playing song's file was deleted: dropped once it's done
        self.cover_accent = tk.BooleanVar(value=False)         # accent from the playing song's cover
        self._palette = palette(DEFAULT_THEME, DEFAULT_ACCENT)
        _set_palette(self._palette)
        self._cover_accents = {}      # album key -> accent colour from its cover (None: no clear colour)
        self._cover_accent_key = None  # the album whose colour is in use
        self._cover_results = queue.Queue()
        self.tray = None            # the system tray icon, while it's on
        self.instance_guard = None  # set by main(): another start-up asks this one to show itself
        self.opened_bar = None      # the bar about a song opened from outside the library (ui/opened.py)
        self._told_about_tray = False
        # Sleep timer: None, or {"mode": "time", "end": monotonic time} / {"mode": "song"} / {"mode": "album"}
        self.sleep = None
        self.song_notes = {}        # plugin -> (path, text, shorter text), see show_notes()
        self._sub_text = None
        self.soon = None            # music until the stream starts, while that's on (see core/soon.py)
        self.soon_choice = {"source": LIBRARY, "last": None, "then": None,      # then: None to stop, or (view,)
                            "time": 15}     # minutes, or a time such as "20:00"
        self._soon_fixed = 0.0      # when its songs were last picked again
        self._closed = False
        self._listen = None         # [path, seconds heard, in Recently played yet, counted as a play, started]
        self._last_tick = time.monotonic()
        self._tail = None           # (path, start, pcm): end of the current song, ready to crossfade
        self._tail_asked = None     # the song whose end was asked for
        self._fade_next = 0.0       # crossfade: the next song fades in over this many seconds
        self._broken = set()        # songs that couldn't be played, since the last one that could
        self._played_last = None    # the song that played before those
        self._leaving = None        # (song, after how many seconds), if the user is skipping it
        self._skip_with = None      # next or previous, if the song being loaded may be skipped
        self._preview = None        # while a plugin plays a preview: {"resume", "song", "ended"}, see preview()
        self._plan = []             # in shuffle: the songs chosen to come next
        self._plan_for = None       # from which list, and how many songs that had
        self._level_urgent = set()  # songs about to play, being measured
        self._level_pending = set()  # background measurements in progress
        self._carry_on = None        # after this song, carry on from this place in the list (see _current_pos)
        self._mood_todo = None       # songs still to measure for moods (an iterator; False: all done)
        self._mood_pending = {}      # measuring for moods: path -> since (time.monotonic())
        self._level_todo = None     # iterator over songs still to measure (False: all done)
        self._after_scan = []       # dropped files, to put in a playlist once they're loaded: (kind, name, songs)
        self._stat_width = COLUMNS["stat"][1]
        self._sharpen_job = None    # while the covers in the list are read again, for another row height
        self._logos = {}            # id of a plugin's logo -> (PhotoImage, the logo)
        self._history_lists = {}    # Recently added / played, Most played: the list as it was when opened
        self._resume = None         # song from last time, waiting for it to load
        self._early = None          # that song, while it's ready but the list it's in isn't loaded yet
        self._held = []             # next and previous, pressed in that time
        self._ticks = 0
        self.up_next = []           # songs to play before the list carries on
        self._playing_queued = False  # the current song came from Up next
        self._albums_job = None     # pending refresh of the album grid
        self._grid_shown = None     # the grid (albums/artists) shown instead of the song table
        self.media_keys = None
        self.media_var = tk.BooleanVar(value=True)  # Settings: use keyboard media keys
        self.remote = None          # local control server (Stream Deck plugin)
        self.remote_var = tk.BooleanVar(value=True)  # Settings: allow Stream Deck control
        self._unmute_volume = None  # volume to go back to after "mute"
        self.settings_window = None  # the Settings window while it's open
        self.tools = ToolsPanel(self)       # the tools of plugins, on top of the window
        self.drop_sign = DropSign(self)     # while a playlist file is dragged over the window
        self.pl_files = {"relative": False, "info": True, "folder": ""}     # how playlist files are saved
        self.rename_choice = {"pattern": renaming.DEFAULT, "digits": 2}     # the last new name used for files
        self._undo_job = None       # hides the Undo link after a while
        self._undo_action = None    # what the Undo link does
        self.arranger = Arranger(self)      # puts the blocks of this window in their places
        self.layout_id = layouts.DEFAULT    # Settings › Layout (see core/layouts.py)
        self.layouts_dir = os.path.join(DATA_DIR, "layouts")    # the user's own
        self.layout_problems = []
        self.layout_editor = None           # while the layout is being changed

        root.title("Music Player")
        root.geometry("1060x740")
        root.minsize(820, 560)
        root.configure(bg=BG)

        self.plugins = PluginManager(self, PLUGINS_DIR, os.path.join(DATA_DIR, "plugins"),
                                     DayLog(os.path.join(DATA_DIR, "logs", "plugins")))
        self.plugin_updates = PluginUpdates(self.plugins, DATA_DIR)
        self.player.on_output_change = lambda: self.plugins.emit("output_changing")
        self.plugins.on_change = self._refresh_plugin_nav
        root.report_callback_exception = self.plugins.callback_failed
        self._build_styles()
        self._build_ui()
        self.status_label.copy = self.status_copy
        self.arranger.apply()
        self._no_button_focus(root)
        self._bind_keys()
        self.drag = SongDrag(self, (BG, PANEL, FG, MUTED, ACCENT, TRACK_BG))  # songs -> sidebar
        self._load_state()
        self.file_drop = None
        try:
            self.file_drop = FileDrop(root.winfo_id(), self._can_drop)
            FilesFromOutside(self, self.file_drop)
        except OSError as exc:
            print(f"Dragging from Explorer is off: {exc}", file=sys.stderr)

        # Plugins the user turned on (after everything else is ready).
        self.plugins.discover()
        self.plugins.paused = without_plugins or (not with_windows and shift_down())
        newer = [] if self.plugins.paused else self.plugin_updates.install()
        if newer:
            self._save_state()
            root.after(1500, lambda: self._flash("Updated: " + ", ".join(short(name, 40) for name in newer), 10000))
        self.plugins.start_enabled()
        if self.plugins.paused:
            self.no_plugins_label.pack(side="bottom", fill="x", after=self.status_label)
        self._resume_early()        # (after the plugins: they want to know about the song too)
        if self.plugins.refused:
            names = ", ".join(short(name, 30) for name in self.plugins.refused)
            root.after(1500, lambda: self._flash(f"Not started: {names}. See Settings › Plugins", 15000))
        root.after(400, lambda: self.tools.windows_back(not with_windows))      # (not right when Windows starts)
        root.protocol("WM_DELETE_WINDOW", self.close_window)
        root.bind("<Configure>", self._window_moved, add="+")
        root.bind("<Map>", self._window_back, add="+")
        root.bind("<Unmap>", self._window_gone, add="+")
        # New windows (Settings, dialogs) get a title bar that matches the theme.
        root.bind_class("Toplevel", "<Map>", self._on_window_map, add="+")
        self._tick()
        updated = self.updater.result()
        if updated is not None:             # the player was just updated (or that didn't work)
            self._notice = f"Updated to version {updated['to']}" if updated.get("ok") else "Updating didn't work"
            if updated.get("ok") and streamdeck.outdated():
                self._notice += "  ·  there's a newer Stream Deck plugin too: see Settings › Controls"
            self._flash(self._notice, 8000)
            if not updated.get("ok"):
                self.updater.state, self.updater.error = "error", str(updated.get("error"))
                root.after(1000, lambda: self.open_settings("updates"))
        root.after(5000, self._look_for_updates)
        root.after(1000, self._plugin_updates)
        if restored is not None:
            self._notice = "Restoring the backup didn't work; it's tried again next time" if \
                isinstance(restored, OSError) else f"The backup of {backup_day(restored)} is restored"
            self._flash(self._notice, 8000)
            if backup.last_secrets:
                root.after(6000, self._fill_in_again)       # (once the plugins are there)
        root.after(120_000, self._auto_backup)

    # ------------------------------------------------------------ backups
    def _auto_backup(self):
        """Once a day. Not while songs are loading, or the list isn't complete yet."""
        if not self.scanning and self.backups.due():
            self.make_backup(backup.AUTO)
        if self.backups.error and not self._told_about_backup:
            self._told_about_backup = True
            self._flash("The backup didn't work: see Settings › Backup", 10000)
        self.root.after(60_000, self._auto_backup)

    def make_backup(self, kind=backup.BY_HAND, wait=False):
        self._save_state()
        self.loudness.save(force=True)
        self.moods.save(force=True)
        self.added.save(force=True)
        self.backups.make(kind, {"songs": len(self.library), "playlists": len(self.playlists)}, wait)

    def _fill_in_again(self):
        """After restoring: the confidential files that aren't in a backup, which were there then and aren't here."""
        from .ui.restored import FillInAgain
        missing = []
        for name in backup.last_secrets:
            _, pid, file = name.split("/")
            info = self.plugins.plugins.get(pid)
            api = info.api if info is not None and info.running else None
            if api is not None and os.path.exists(os.path.join(api.data_dir, file)):
                continue                                    # (filled in already)
            what, open_it = (api._secrets.get(file) if api is not None else None) or (
                f"{info.name if info is not None else pid}: {file}", (lambda pid=pid: self.open_settings(f"plugin/{pid}/0")))
            missing.append((what, open_it))
        if missing:
            FillInAgain(self, missing)

    def export_settings(self, parent):
        """Settings only, to a file: ask what's in it and where it goes."""
        from .ui.restored import SettingsOnly
        SettingsOnly(self, parent)

    def restore_backup(self, path, parent):
        """Ask, keep what's there now as a backup too, and start again with the old data."""
        try:
            about, files = backup.read_backup(path, __version__)
        except backup.BackupError as exc:
            messagebox.showerror("Restore a backup", str(exc), parent=parent)
            return
        if about.get("only") == "settings":
            asked = (f"Use the settings of {backup_day(about.get('made', ''))}?\n\nYour settings, themes and layouts"
                     + (", plugin settings" if any(n.startswith("plugins/") for n in files) else "")
                     + (" and playlists" if any(n.startswith("playlists/") for n in files) else "")
                     + " will be as in that file. Your library, history and music files stay as they are.\n\n"
                       "What you have now is kept as a backup first. Then the player restarts.")
        if about.get("only") == "settings" and not messagebox.askyesno("Restore settings", asked, parent=parent):
            return
        if about.get("only") != "settings" and not messagebox.askyesno(
                "Restore a backup", f"Go back to the backup of {backup_day(about.get('made', ''))}?\n\n"
                f"It has {plural(about.get('songs', 0))} and {plural(about.get('playlists', 0), 'playlist')}. "
                "Your library, playlists, favourites, history and settings will be as they were then. "
                "Your music files aren't changed.\n\n"
                "What you have now is kept as a backup first. Then the player restarts.", parent=parent):
            return
        try:
            self.make_backup(backup.SAFETY, wait=True)
        except backup.BackupError as exc:
            if not messagebox.askyesno("Restore a backup", f"{exc}\n\nSo what you have now can't be kept. "
                                       "Restore the old backup anyway?", icon="warning", default="no", parent=parent):
                return
        try:
            backup.prepare_restore(DATA_DIR, files, about, {"backup": self.backups.settings()})
        except (OSError, ValueError) as exc:
            messagebox.showerror("Restore a backup", f"This didn't work, so nothing was changed.\n\n{exc}",
                                 parent=parent)
            return
        self.restart()

    def restart(self, without_plugins=False):
        self.on_close()
        subprocess.Popen([sys.executable, os.path.join(APP_DIR, "Music Player.pyw")]
                         + [NO_PLUGINS] * without_plugins, cwd=APP_DIR)

    # ------------------------------------------------------------ updates
    def _look_for_updates(self):
        """Once a day, and tell about a new version in the sidebar."""
        updater = self.updater
        if self.updates_var.get() and updater.due():
            updater.check()
        if self.updates_var.get() and self.plugin_updates.due():
            self.plugin_updates.look()
        self.show_update()
        self.root.after(5000, self._look_for_updates)

    def look_for_plugin_updates(self):
        """The page with plugins was opened."""
        if self.updates_var.get() and self.plugin_updates.due(AGAIN):
            self.plugin_updates.look()

    def _plugin_updates(self):
        """Is there something new about the downloaded plugins?"""
        updates = self.plugin_updates
        new = updates.pump()
        if new is not None:
            names = [f"{short(info.name, 30)} {short(updates.newer(info).version, 12)}" for info in map(self.plugins.plugins.get, new)
                     if updates.newer(info) and info.id not in self.plugins.hidden and not updates.may_by_itself(info)]
            if names:
                self._flash(f"New: {', '.join(names)}. See Settings › Plugins", 10000)
            ready = updates.take()
            if self.settings_window is not None:
                self.settings_window.plugin_updates_changed(ready)
        self.root.after(300, self._plugin_updates)

    def show_update(self):
        new = self.updater.latest if self.updater.available and not self.updater.workshop else None
        if new != self._told_about_update:
            self._told_about_update = new
            if new:
                self.update_label.configure(text=f"⬆  Version {new} is out")
                self.update_label.pack(side="bottom", fill="x", after=self.status_label)
            else:
                self.update_label.pack_forget()

    def update_now(self):
        """Download the new version; then close, let the helper swap the files, and come back."""
        self.updater.download()
        self._finish_update()

    def _finish_update(self):
        if self.updater.state == "ready":
            self.updater.hand_over()
            self.on_close()
        elif self.updater.busy:
            self.root.after(300, self._finish_update)

    # ------------------------------------------------------------------ UI
    def _build_styles(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TFrame", background=BG)
        style.configure("Side.TFrame", background=PANEL)
        style.configure("TLabel", background=BG, foreground=FG)
        style.configure("Muted.TLabel", background=BG, foreground=MUTED)
        style.configure("Accent.TLabel", background=BG, foreground=ACCENT)
        style.configure("Title.TLabel", background=BG, foreground=FG, font=fonts.TITLE)
        style.configure("View.TLabel", background=BG, foreground=FG, font=("Segoe UI", 18, "bold"))
        style.configure("SideHead.TLabel", background=PANEL, foreground=MUTED,
                        font=("Segoe UI", 8, "bold"))
        style.configure("TButton", background=PANEL, foreground=FG, borderwidth=0,
                        focusthickness=0, padding=(10, 6), font=("Segoe UI", 10))
        style.map("TButton", background=[("active", TRACK_BG)])
        style.configure("Side.TButton", background=PANEL, foreground=MUTED, padding=(8, 4),
                        font=("Segoe UI", 9))
        style.map("Side.TButton", background=[("active", TRACK_BG)], foreground=[("active", FG)])
        style.configure("Main.TButton", font=fonts.LIST)        # (the main window has its own font)
        style.configure("Sort.Main.TButton", font=fonts.SMALL, foreground=MUTED, padding=(10, 4))
        style.map("Sort.Main.TButton", foreground=[("active", FG)])
        style.configure("SortOn.Main.TButton", font=fonts.SMALL, foreground=ACCENT, background=TRACK_BG, padding=(10, 4))
        style.configure("Main.Side.TButton", font=fonts.SMALL)
        style.configure("Eq.TButton", font=fonts.SMALL, padding=(9, 4))
        style.configure("EqOn.TButton", font=fonts.SMALL, padding=(9, 4), foreground=ACCENT, background=TRACK_BG)
        for name, color in (("Tab", FG), ("TabOn", ACCENT)):            # the two kinds of plugins in Settings
            style.configure(f"{name}.TButton", background=BG, foreground=color, padding=(12, 6))
            style.map(f"{name}.TButton", background=[("active", PANEL)])
        style.configure("Accent.TButton", background=ACCENT, foreground=ON_ACCENT,
                        font=("Segoe UI", 10, "bold"), padding=(16, 6))
        style.map("Accent.TButton", background=[("active", ACCENT_ACTIVE)])
        style.configure("Gear.TButton", background=BG, foreground=SOFT, padding=(8, 0),
                        font=("Segoe UI Symbol", 17))
        style.configure("Out.Gear.TButton", font=("Segoe MDL2 Assets", 15))
        style.map("Gear.TButton", background=[("active", PANEL)], foreground=[("active", FG)])
        style.configure("Section.TLabel", background=BG, foreground=MUTED,
                        font=("Segoe UI", 8, "bold"))
        style.configure("Update.TLabel", background=PANEL, foreground=ACCENT, font=("Segoe UI Semibold", 9))
        style.configure("Status.TLabel", background=PANEL, foreground=MUTED, font=("Segoe UI", 9))
        style.configure("TCombobox", fieldbackground=PANEL, background=TRACK_BG, foreground=FG,
                        arrowcolor=FG, bordercolor=TRACK_BG, lightcolor=PANEL, darkcolor=PANEL,
                        padding=(6, 4))
        style.map("TCombobox", fieldbackground=[("readonly", PANEL)], foreground=[("readonly", FG)],
                  selectbackground=[("readonly", PANEL)], selectforeground=[("readonly", FG)],
                  background=[("active", MUTED)])
        # The drop-down list of a combobox is a plain Tk listbox.
        self.root.option_add("*TCombobox*Listbox.background", PANEL)
        self.root.option_add("*TCombobox*Listbox.foreground", FG)
        self.root.option_add("*TCombobox*Listbox.selectBackground", TRACK_BG)
        self.root.option_add("*TCombobox*Listbox.selectForeground", ACCENT)
        self.root.option_add("*TCombobox*Listbox.font", ("Segoe UI", 10))
        for name, color in (("Icon", MUTED), ("IconOn", ACCENT)):       # shuffle, repeat, sleep and equalizer
            style.configure(f"{name}.TButton", background=BG, foreground=color, padding=(4, 4),
                            font=("Segoe MDL2 Assets", 15))
            style.map(f"{name}.TButton", background=[("active", PANEL)],
                      foreground=[("active", FG if name == "Icon" else ACCENT)])
        style.configure("Play.TButton", background=ACCENT, foreground=ON_ACCENT,
                        font=("Segoe MDL2 Assets", 15), padding=(18, 9))
        style.map("Play.TButton", background=[("active", ACCENT_ACTIVE)])
        style.configure("Control.TButton", font=("Segoe MDL2 Assets", 15), padding=(12, 9))     # previous, next, stop
        style.configure("Narrow.Control.TButton", padding=(8, 9))       # (under a narrow sidebar)
        style.configure("Narrow.Play.TButton", padding=(12, 9))
        for kind in ("Control", "Play"):        # (under the sidebar: equal tiles that fill the row, see layout.py)
            style.configure(f"Under.{kind}.TButton", padding=(2, 6))
        for kind in ("TCheckbutton", "TRadiobutton"):
            style.configure(kind, background=BG, foreground=FG)
            style.map(kind, background=[("active", BG)], foreground=[("disabled", MUTED)])
        style.configure("Horizontal.TScale", background=MUTED, troughcolor=TRACK_BG,
                        bordercolor=BG, lightcolor=MUTED, darkcolor=MUTED)
        style.configure("Vertical.TScrollbar", background=TRACK_BG, troughcolor=PANEL,
                        bordercolor=PANEL, lightcolor=TRACK_BG, darkcolor=TRACK_BG,
                        arrowcolor=MUTED, gripcount=0)
        style.map("Vertical.TScrollbar", background=[("active", MUTED)])
        # The sidebar's: slim, without arrows.
        style.layout("Side.Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
            ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
        style.configure("Side.Vertical.TScrollbar", arrowsize=8, width=8)
        style.layout("Side.Horizontal.TScrollbar", [("Horizontal.Scrollbar.trough", {"sticky": "we", "children": [
            ("Horizontal.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
        style.configure("Side.Horizontal.TScrollbar", arrowsize=8, width=8, background=TRACK_BG, troughcolor=PANEL,
                        bordercolor=PANEL, lightcolor=TRACK_BG, darkcolor=TRACK_BG, gripcount=0)
        style.map("Side.Horizontal.TScrollbar", background=[("active", MUTED)])
        style.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=FG,
                        borderwidth=0, rowheight=32, font=("Segoe UI", 10), indent=0)
        style.configure("Songs.Treeview", rowheight=self._row_height(), font=fonts.LIST)
        style.configure("Songs.Treeview.Heading", font=fonts.COLUMN)
        # No foreground rule for selected rows: that would hide the green
        # colour of the playing song while it's selected.
        style.map("Treeview", background=[("selected", TRACK_BG)], foreground=[])
        style.configure("Treeview.Heading", background=BG, foreground=MUTED, borderwidth=0,
                        relief="flat", font=("Segoe UI", 9, "bold"), padding=(6, 4))
        style.map("Treeview.Heading", background=[("active", PANEL)],
                  foreground=[("active", FG)])
        style.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        # Rows: just the cover image in the first column, no expand arrow.
        style.layout("Treeview.Item", [("Treeitem.padding", {"sticky": "nswe", "children": [
            ("Treeitem.image", {"side": "left", "sticky": ""}),
            ("Treeitem.text", {"side": "left", "sticky": ""}),
        ]})])
        style.configure("Treeview.Item", padding=(8, 0, 0, 0))

    def set_output(self, device, parent=None):
        """User picked an output device in Settings > Audio output."""
        if self.player.set_device(device):
            self.output_pref = device
            self._flash(f"Playing on: {device or 'System default'}")
        else:
            self.output_pref = None
            messagebox.showwarning(
                "Audio output",
                f"Couldn't open “{device}”.\nIt may have been unplugged. "
                "Playing on the system default instead.", parent=parent or self.root)
        self.output_var.set(self.player.device or "")
        self._save_state()

    def _build_ui(self):
        # Bottom area (now playing + controls) is packed first so it always
        # keeps its height; the sidebar and song table share what's left.
        bottom_area = ttk.Frame(self.root)
        bottom_area.pack(side="bottom", fill="x")
        self._build_player_area(bottom_area)
        self.opened_bar = OpenedBar(self, self.root, bottom_area)     # (above it, while an opened song plays)
        parts = self.arranger.parts

        body = ttk.Frame(self.root)
        body.pack(side="top", fill="both", expand=True)
        self._build_sidebar(body)

        main = ttk.Frame(body)
        main.pack(side="left", fill="both", expand=True)
        column = ttk.Frame(body)        # for the player under the sidebar
        column.pack_propagate(False)
        panel = ttk.Frame(body)         # for the player in a column of its own (Big cover)
        panel.pack_propagate(False)
        parts.update(player=bottom_area, body=body, main=main, column=column, panel=panel)

        head = ttk.Frame(main, padding=(16, 16, 10, 0))
        head.pack(fill="x")
        parts["head"] = head
        self.arranger.blocks.build(main, self.side_scroll.page, self.side_scroll)
        parts["settings"] = ttk.Button(head, text="⚙", style="Gear.TButton", cursor="hand2", width=2,
                                       command=self.open_settings)
        parts["tools"] = ttk.Button(head, text="⚒", style="Gear.TButton", cursor="hand2", width=2,
                                    command=self.tools.toggle)
        parts["mini"] = ttk.Button(head, text="◲", style="Gear.TButton", cursor="hand2", width=2,
                                   command=self.show_mini)
        parts["menu"] = ttk.Button(head, text="☰", style="Gear.TButton", cursor="hand2", width=2,
                                   command=self.arranger.toggle_sidebar)    # while the sidebar is hidden
        self.back_btn = ttk.Button(head, text="←  Albums", style="Main.TButton", command=self._go_back)
        self.view_label = ttk.Label(head, text="All music", style="View.TLabel", font=fonts.VIEW)
        self.view_count = ttk.Label(head, text="", style="Muted.TLabel", font=fonts.SMALL)
        parts["random"] = ttk.Button(head, text="🔀  Play random", style="Main.TButton",
                                     command=lambda: self.play_random(self.view))
        self._build_search(head)
        self.status_copy = StatusCopy(main)

        # Album grid (shown instead of the song table in the Albums view)
        self.album_grid = AlbumGrid(main, self.covers, (PANEL, FG, MUTED, ACCENT),
                                    on_open=self.show_view, on_play=self.play_album,
                                    on_menu=self._on_album_right_click)
        self.artist_grid = AlbumGrid(main, self.covers, (PANEL, FG, MUTED, ACCENT),
                                     on_open=self.show_view, on_play=self.play_artist,
                                     on_menu=self._on_artist_right_click, round=True)
        self.artist_grid.empty_text = "No artists yet"
        self.series_grid = AlbumGrid(main, self.covers, (PANEL, FG, MUTED, ACCENT),
                                     on_open=self.show_view, on_play=self.play_series,
                                     on_menu=self._on_series_right_click)
        self.stats_panel = StatsPanel(main, self, (BG, PANEL, FG, MUTED, ACCENT, TRACK_BG))
        self.stats_panel.hover = ACCENT_ACTIVE
        self.moods_panel = MoodsPanel(main, self)

        # Only there in an own smart playlist: its rules
        self.smart_bar = SmartBar(main, self, lambda: self.edit_smart(self.view[1]) if is_smart(self.view) else None)
        # Only there for an artist: their picture, name, text and albums
        self.artist_head = ArtistHead(main, self, on_play=self.play_artist,
                                      on_shuffle=lambda key: self.play_artist(key, shuffle=True),
                                      on_edit=self.edit_artist, on_album=self.show_view)
        main.bind("<Configure>", lambda e: e.widget is main and self.artist_head.resized(), add="+")
        # The same for a game series, above its albums
        self.series_head = SeriesHead(main, self, on_play=self.play_series,
                                      on_shuffle=lambda key: self.play_series(key, shuffle=True),
                                      on_edit=self.edit_series)
        main.bind("<Configure>", lambda e: e.widget is main and is_series(self.view) and self.series_head.resized(),
                  add="+")
        # Only there in Up next, when there's something in it
        self.queue_bar = ttk.Frame(main, padding=(16, 8, 16, 0))
        self.queue_shuffle_btn = ttk.Button(self.queue_bar, text="Shuffle", style="Main.TButton",
                                            command=self.shuffle_queue)
        self.queue_shuffle_btn.pack(side="left")
        ttk.Button(self.queue_bar, text="Save as playlist…", style="Main.TButton", command=self.save_queue).pack(
            side="left", padx=6)
        ttk.Button(self.queue_bar, text="Clear", style="Main.TButton", command=self.clear_queue).pack(side="left")

        # Only there in Albums, Artists and Series
        self.sort_bar = ttk.Frame(main, padding=(16, 8, 16, 0))
        ttk.Label(self.sort_bar, text="Sort by", style="Muted.TLabel", font=fonts.SMALL).pack(side="left", padx=(0, 8))
        self.sort_buttons = {name: {order: ttk.Button(self.sort_bar, command=lambda n=name, o=order: self.sort_grid(n, o))
                                    for order in orders} for name, orders in GRID_SORTS.items()}

        # Song table
        list_frame = tk.Frame(main, bg=PANEL)
        list_frame.pack(fill="both", expand=True, padx=16, pady=8)
        self.table_frame = list_frame
        self.tree = ttk.Treeview(list_frame, columns=tuple(COLUMNS), show="tree headings",
                                 selectmode="extended", style="Songs.Treeview")
        self.tree.heading("#0", text="")  # cover column
        cover = self.covers.thumb_size + 16
        self.tree.column("#0", width=cover, minwidth=cover, stretch=False)
        for col, (heading, width, stretch, anchor) in COLUMNS.items():
            self.tree.heading(col, text=heading, anchor=anchor,
                              command=lambda c=col: self.sort_by(c))
            self.tree.column(col, width=width, minwidth=40, stretch=stretch, anchor=anchor)
        self.tree.tag_configure("current", foreground=ACCENT)
        scroll = ttk.Scrollbar(list_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        # Pack the scrollbar first so wide columns can't push it out of view.
        scroll.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=8)
        self.tree.bind("<Double-Button-1>", self._on_double_click)
        self.tree.bind("<Return>", lambda e: self.play_selected())
        self.tree.bind("<Button-3>", self._on_song_right_click)
        CellHover(self.tree, self._request_hover, lambda: (PANEL, FG, TRACK_BG))

    def _build_search(self, parent):
        box = tk.Frame(parent, bg=PANEL, highlightthickness=1, highlightbackground=TRACK_BG,
                       highlightcolor=ACCENT)
        self.arranger.parts["search"] = box
        tk.Label(box, text="🔍", bg=PANEL, fg=MUTED, font=fonts.SMALL).pack(side="left", padx=(8, 2))
        self.search_var = tk.StringVar()
        self.search_entry = tk.Entry(box, textvariable=self.search_var, width=26, bg=PANEL, fg=FG,
                                     insertbackground=FG, relief="flat", font=fonts.LIST)
        self.search_entry.pack(side="left", ipady=5)
        # Grey "Search…" hint, shown while the box is empty.
        self.search_hint = tk.Label(box, text="Search songs, artists, albums", bg=PANEL,
                                    fg=MUTED, font=fonts.LIST, cursor="xterm")
        self.search_hint.place(in_=self.search_entry, x=1, rely=0.5, anchor="w")
        self.search_hint.bind("<Button-1>", lambda e: self.search_entry.focus_set())
        self.search_clear = tk.Label(box, text="✕", bg=PANEL, fg=MUTED, cursor="hand2",
                                     font=fonts.SMALL)
        self.search_clear.bind("<Button-1>", lambda e: self.clear_search())
        self.search_var.trace_add("write", self._on_search_change)
        self.search_entry.bind("<Escape>", lambda e: self.clear_search())
        self.search_entry.bind("<Return>", lambda e: self._search_enter())
        self.search_entry.bind("<Down>", lambda e: self._search_enter(play=False))

    def _build_sidebar(self, parent):
        side = ttk.Frame(parent, style="Side.TFrame", width=210)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        outside = self.arranger.parts["sidebar"] = side

        # Status messages (scanning progress, "Added to …") at the bottom of the sidebar.
        self.status_label = StatusLabel(outside, text="", style="Status.TLabel", wraplength=180, font=fonts.SMALL,
                                        justify="left", padding=(16, 4, 12, 12))
        self.status_label.pack(side="bottom", fill="x")
        # Only there when a new version is out.
        self.update_label = ttk.Label(outside, style="Update.TLabel", cursor="hand2", padding=(16, 4, 12, 0),
                                      font=fonts.SMALL)
        self.update_label.bind("<Button-1>", lambda e: self.open_settings("updates"))
        # "Undo", under a message about something that can be taken back (renamed files).
        self.undo_label = ttk.Label(outside, text="Undo", style="Update.TLabel", cursor="hand2",
                                    padding=(16, 0, 12, 12), font=fonts.SMALL)
        self.undo_label.bind("<Button-1>", lambda e: self._undo())
        # Only there when the player was started without plugins.
        self.no_plugins_label = ttk.Label(outside, text="Started without plugins", style="Update.TLabel",
                                          cursor="hand2", padding=(16, 4, 12, 0), font=fonts.SMALL)
        self.no_plugins_label.bind("<Button-1>", lambda e: self.open_settings("plugins"))

        # Everything above that scrolls together.
        self.side_scroll = ScrollingSide(outside, PANEL)
        self.side_scroll.pack(fill="both", expand=True)
        side = self.side_scroll.page

        box_opts = dict(bg=PANEL, fg=FG, selectbackground=TRACK_BG, selectforeground=ACCENT,
                        activestyle="none", borderwidth=0, highlightthickness=0,
                        font=fonts.LIST, exportselection=False)

        ttk.Label(side, text="LIBRARY", style="SideHead.TLabel", font=fonts.SIDE_HEAD,
                  padding=(16, 16, 16, 4)).pack(anchor="w")
        self.nav_lib = tk.Listbox(side, height=len(NAV_VIEWS), **box_opts)
        for label in ("  ♫   All music", "  ▦   Albums", "  ◉   Artists", "  ❖   Series", "  ☀   Moods", "  ♥   Favourites", "  ☰   Up next",
                      "  ◔   Listening stats"):
            self.nav_lib.insert("end", label)
        self.nav_lib.pack(fill="x", padx=8)
        self.nav_lib.bind("<<ListboxSelect>>", self._on_library_nav)
        self.nav_lib.bind("<Button-3>", self._on_library_right_click)

        smart_head = ttk.Label(side, text="SMART LISTS", style="SideHead.TLabel", font=fonts.SIDE_HEAD,
                               padding=(16, 18, 16, 4))
        smart_head.pack(anchor="w")
        self.nav_smart = tk.Listbox(side, height=len(SMART_VIEWS), **box_opts)
        for label in ("  ✚   Recently added", "  ◷   Recently played", "  ★   Most played",
                      "  ○   Never played", "  ↺   Rediscover", "  ♡   Forgotten favourites"):
            self.nav_smart.insert("end", label)
        self.nav_smart.pack(fill="x", padx=8)
        self.nav_smart.bind("<<ListboxSelect>>", self._on_smart_nav)
        self.nav_smart.bind("<Button-3>", self._on_smart_right_click)

        head = ttk.Frame(side, style="Side.TFrame", padding=(16, 18, 8, 4))
        head.pack(fill="x")
        self.arranger.parts.update(smart_head=smart_head, smart=self.nav_smart, playlists_head=head)
        ttk.Label(head, text="PLAYLISTS", style="SideHead.TLabel", font=fonts.SIDE_HEAD).pack(side="left")
        self.new_pl_btn = ttk.Button(head, text="＋ New", style="Main.Side.TButton",
                                     command=self._new_playlist_menu)
        self.new_pl_btn.pack(side="right")

        self.nav_pl = tk.Listbox(side, height=1, **box_opts)
        self.nav_pl.pack(fill="x", padx=8)
        self.nav_pl.bind("<<ListboxSelect>>", self._on_playlist_select)
        self.nav_pl.bind("<Double-Button-1>", self._on_playlist_double)
        self.nav_pl.bind("<Button-3>", self._on_playlist_right_click)
        self.nav_pl.bind("<Button-1>", self._pl_press)          # (a folder's ▸ / ▾, and dragging into folders)
        self.nav_pl.bind("<B1-Motion>", self._pl_motion)
        self.nav_pl.bind("<ButtonRelease-1>", self._pl_release)
        self.nav_hint = ttk.Label(side, text="No playlists yet.\nDrag songs here, or\n"
                                  "right-click a song\n→ Add to playlist", style="SideHead.TLabel",
                                  padding=(16, 0, 16, 12), font=fonts.SMALL, justify="left")

        # PLUGINS: items added by plugins (only shown when there are any).
        self.plugin_head = ttk.Label(side, text="PLUGINS", style="SideHead.TLabel", font=fonts.SIDE_HEAD,
                                     padding=(16, 18, 16, 4))
        self.nav_plugins = tk.Listbox(side, height=1, **box_opts)
        # These open a window, so only for a whole click on one of them. (By itself the list also chooses another one
        # while the mouse is dragged, and it thinks so if a window opens in the middle of a double click.)
        for event, action in (("<Button-1>", self._on_plugin_press), ("<ButtonRelease-1>", self._on_plugin_release),
                              ("<Double-Button-1>", None), ("<Triple-Button-1>", None), ("<B1-Motion>", None),
                              ("<B1-Leave>", None), ("<B1-Enter>", None)):
            self.nav_plugins.bind(event, lambda e, do=action: (do and do(e), "break")[1])
        self.nav_plugins.bind("<Return>", lambda e: self._open_plugin_item(self.nav_plugins.index("active")))
        self._plugin_pressed = None
        self._plugin_nav_items = []
        self.side_scroll.bind_wheel()

    def _build_player_area(self, parent):
        # Now playing
        self.cover_label = tk.Label(parent, image=self.covers.placeholder_large, bg=BG, bd=0)
        text = ttk.Frame(parent)
        title_row = ttk.Frame(text)
        title_row.pack(anchor="w", fill="x")
        self.title_label = ShortLabel(title_row, text="Nothing playing", style="Title.TLabel")
        self.title_label.pack(side="left")
        # Click the title: go to the playing song (board 237). Underlined under the mouse, while there's one.
        self.title_label.bind("<Button-1>", lambda e: self.go_to_playing())
        self.title_label.bind("<Enter>", lambda e: self._title_hover(True))
        self.title_label.bind("<Leave>", lambda e: self._title_hover(False))
        # ♡ / ♥: the playing song in or out of Favourites (shown while a song is loaded).
        self.heart = tk.Label(title_row, text="♡", bg=BG, fg=MUTED, cursor="hand2",
                              font=("Segoe UI Symbol", 16))
        self.heart.bind("<Button-1>", lambda e: self.toggle_favourite(
            [self.player.current] if self.player.current else []))
        self.sub_label = ShortLabel(text, text="Add music in Settings (⚙) to get started", style="Muted.TLabel",
                                    font=fonts.SMALL)
        self.sub_label.pack(anchor="w")
        self.from_row = ttk.Frame(text)
        self.from_row.pack(anchor="w")
        self.from_label = ttk.Label(self.from_row, text="", style="Muted.TLabel", font=fonts.SMALL)
        self.from_label.pack(side="left")
        self.note_label = ttk.Label(self.from_row, text="", style="Accent.TLabel", font=fonts.SMALL)
        self.notes_short = False        # (a small player: they're in front of the artist)

        # Seek bar + times
        seek = ttk.Frame(parent, padding=(16, 8, 16, 0))
        self.seekbar = SeekBar(seek, on_seek=self.seek_fraction, width=100)
        self.seekbar.pack(fill="x")
        times = ttk.Frame(seek)
        times.pack(fill="x")
        self.pos_label = ttk.Label(times, text="0:00", style="Muted.TLabel", font=fonts.SMALL)
        self.pos_label.pack(side="left")
        self.len_label = ttk.Label(times, text="0:00", style="Muted.TLabel", font=fonts.SMALL)
        self.len_label.pack(side="right")

        # Controls
        controls = ttk.Frame(parent, padding=(16, 6, 16, 16))
        center = ttk.Frame(controls)
        previous = ttk.Button(center, text=PREVIOUS, width=0, style="Control.TButton", command=self.previous)
        self.play_btn = ttk.Button(center, text=PLAY, width=0, style="Play.TButton",
                                   command=self.play_pause)
        next_btn = ttk.Button(center, text=NEXT, width=0, style="Control.TButton", command=self.next)
        next_btn.bind("<Button-3>", self._on_next_right_click)
        stop = ttk.Button(center, text=STOP, width=0, style="Control.TButton", command=self.stop)

        bottom = ttk.Frame(controls)
        shuffle = IconButton(bottom, SHUFFLE, lambda: self.shuffle.set(not self.shuffle.get()))
        shuffle.bind("<Button-3>", lambda e: self.shuffle_menu(e.x_root, e.y_root))
        repeat = IconButton(bottom, REPEAT, self.cycle_repeat)
        self.loop_btn = IconButton(bottom, "∞", self._loop_button)
        self.loop_btn.bind("<Button-3>", lambda e: self.loop_menu(e.x_root, e.y_root))
        self.sleep_btn = IconButton(bottom, SLEEP, self._sleep_menu)
        self.sleep_btn.tell("Sleep: off", False)
        self.sleep_label = ttk.Label(bottom, style="Accent.TLabel", font=fonts.SMALL, cursor="hand2")
        self.sleep_label.bind("<Button-1>", lambda e: self._sleep_menu())

        def tell(*_):           # (whoever changes them: the buttons, the keys, the Stream Deck…)
            shuffle.tell(f"Shuffle: {'on' if self.shuffle.get() else 'off'}", self.shuffle.get())
            mode = self.repeat.get()
            repeat.tell(f"Repeat: {mode}", mode != "off", REPEAT_ONE if mode == "one" else REPEAT)
        self.shuffle.trace_add("write", tell)
        self.shuffle.trace_add("write", lambda *args: self._plan.clear())
        self.repeat.trace_add("write", tell)
        tell()
        self.show_loop()

        self.soon_panel = SoonPanel(self)
        self.breaks, self.ending = Breaks(self), Ending(self)      # (see ui/stream.py)
        self.eq_panel = EqualizerPanel(self)
        self.eq_btn = IconButton(bottom, EQUALIZER, self.eq_panel.toggle)
        self.show_equalizer()
        self.more_btn = IconButton(bottom, MORE, self.open_more)
        self.more_btn.tell("More buttons", False)
        self.more_dot = tk.Frame(self.more_btn, width=6, height=6, bg=ACCENT)
        for button in (shuffle, repeat, self.loop_btn, self.sleep_btn, self.eq_btn):
            button.lit_changed = self._options_changed
        self.volume_var = tk.DoubleVar(value=self.player.volume * 100)
        volume = ttk.Frame(bottom)
        self.volume_bar = VolumeBar(volume, self.volume_var,
                                    lambda part: self.change_volume(part * 100 - self.volume_var.get()), width=100)
        self.volume_bar.pack(side="right")
        ttk.Label(volume, text=SPEAKER, style="Muted.TLabel", font=("Segoe MDL2 Assets", 15)).pack(
            side="right", padx=(0, 6))
        self.arranger.parts.update(
            controls_row=controls, controls=center, previous=previous, play=self.play_btn, next=next_btn, stop=stop,
            options=bottom, shuffle=shuffle, repeat=repeat, loop=self.loop_btn, sleep=self.sleep_btn, sleep_label=self.sleep_label, eq=self.eq_btn, volume=volume,
            volume_bar=self.volume_bar, more=self.more_btn, cover=self.cover_label, text=text, seek=seek)
        # Right-click the row (where a button has no menu of its own): Which buttons show…
        for widget in (bottom, repeat, self.eq_btn, self.more_btn, volume, *volume.winfo_children()):
            widget.bind("<Button-3>", lambda e: self.row_menu(e.x_root, e.y_root))
        self.root.bind("<Configure>", self._window_resized, add="+")

    def _bind_keys(self):
        r = self.root

        def key(action):
            # Ignore player shortcuts while typing (search box, playlist names),
            # so Space types a space and the arrow keys move the cursor.
            return lambda e: None if isinstance(e.widget, (tk.Entry, tk.Text, tk.Spinbox)) else action()

        r.bind("<space>", key(self.play_pause))
        r.bind("<Right>", key(lambda: self.seek_relative(5)))
        r.bind("<Left>", key(lambda: self.seek_relative(-5)))
        r.bind("<Control-Right>", key(self.next))
        r.bind("<Control-Left>", key(self.previous))
        r.bind("<Control-Shift-Right>", key(self.next_album))
        r.bind("<Control-Up>", lambda e: self.change_volume(5))
        r.bind("<Control-Down>", lambda e: self.change_volume(-5))
        r.bind("<Control-o>", lambda e: self.add_files())
        r.bind("<Control-comma>", lambda e: self.open_settings())
        r.bind("<Control-i>", lambda e: self.edit_selected())
        r.bind("<Control-r>", lambda e: self.rename_selected())
        r.bind("<Control-l>", lambda e: self.toggle_favourite())
        r.bind("<Control-m>", lambda e: self.show_mini())
        r.bind("<Control-f>", lambda e: self.focus_search())
        r.bind("<Control-g>", lambda e: self.go_to_playing())
        r.bind("<Alt-Left>", lambda e: self.go_back_page())
        for button in ("<Button-8>", "<Button-4>"):     # the mouse's back button (Tk 9: 8; before: 4)
            try:
                r.bind(button, lambda e: self.go_back_page())
            except tk.TclError:
                pass
        for shift in ("<KeyPress-Shift_L>", "<KeyPress-Shift_R>"):     # it can be hidden, so this always works
            r.bind(shift, key(lambda: self.arranger.peek("settings", 6000)))
        self.tree.bind("<Delete>", lambda e: self.remove_selected())

    def _no_button_focus(self, widget):
        """Clicked buttons keep the keyboard focus, and Space then presses them again
        (reopening Settings, toggling Shuffle…) besides playing/pausing. In the main
        window Space should only play/pause, so its buttons don't take the focus."""
        for child in widget.winfo_children():
            if isinstance(child, (ttk.Button, ttk.Checkbutton, ttk.Radiobutton)):
                child.configure(takefocus=False)
            elif not isinstance(child, tk.Toplevel):
                self._no_button_focus(child)

    def _flash(self, text, ms=4000):
        """Show a short message in the status area (unless a scan is reporting)."""
        self.status_label.configure(text=text)
        self.root.after(ms, lambda: self.scanning or self.status_label.cget("text") != text
                        or self.status_label.configure(text=""))

    # -------------------------------------------------------------- search
    def focus_search(self):
        self.arranger.peek("search")       # (until it's cleared, if it's hidden)
        self.search_entry.focus_set()
        self.search_entry.select_range(0, "end")

    def clear_search(self):
        self.search_var.set("")
        self._apply_search()
        self.tree.focus_set()
        self.arranger.unpeek("search")

    def _on_search_change(self, *args):
        has_text = bool(self.search_var.get())
        if has_text:
            self.search_hint.place_forget()
            self.search_clear.pack(side="left", padx=(2, 8))
        else:
            self.search_hint.place(in_=self.search_entry, x=1, rely=0.5, anchor="w")
            self.search_clear.pack_forget()
        # Wait until typing pauses briefly, so big libraries don't redraw on every key.
        if self._search_job is not None:
            self.root.after_cancel(self._search_job)
        self._search_job = self.root.after(150, self._apply_search)

    def _apply_search(self):
        self._search_job = None
        query = normalise(self.search_var.get()).split()
        if query == self.query:
            return
        self.query = query
        self._rebuild_rows()
        self.tree.yview_moveto(0)

    def _search_enter(self, play=True):
        """Enter in the search box plays the first result; Down moves into the list."""
        if self._search_job is not None:  # apply a search that's still waiting
            self.root.after_cancel(self._search_job)
            self._apply_search()
        if not self.rows:
            return
        first = self.rows[0]
        self.tree.selection_set(first)
        self.tree.focus(first)
        self.tree.see(first)
        self.tree.focus_set()
        if play:
            self._play_from_view(first)

    def _matches(self, path):
        text = self._search_text.get(path)
        if text is None:
            m = self.meta[path]
            text = normalise(" ".join(str(m[k]) for k in
                                      ("title", "artist", "albumartist", "album", "year", "genre")))
            self._search_text[path] = text
        return all(word in text for word in self.query)

    def _visible_paths(self, view):
        """Songs of a view that match the search (all of them when not searching)."""
        paths = self._view_paths(view)
        if not self.query:
            return paths
        return [p for p in paths if self._matches(p)]

    # --------------------------------------------------------------- views
    def _valid_view(self, view):
        if view is LIBRARY or view in GRIDS or view in (QUEUE, STATS, MOODS) or view in LIST_VIEWS:
            return True
        if is_mood(view):
            return view[1] in self.moods.names
        if is_album(view):
            return view in self.album_rows
        if is_artist(view):
            return view in self.artist_rows
        if is_series(view):
            return view[1] in self._series_albums()
        if is_smart(view):
            return view[1] in self.smart
        if is_check(view):
            return view[1] in checkup.SONGS
        if is_folder(view):
            return self.pl_folders.get(view[1]) is not None
        return isinstance(view, str) and view in self.playlists

    def _view_name(self, view):
        if view is LIBRARY:
            return "All music"
        if is_folder(view):
            return (self.pl_folders.get(view[1]) or {}).get("name", "Folder")
        if view == ALBUMS:
            return "Albums"
        if view == ARTISTS:
            return "Artists"
        if view == SERIES:
            return "Series"
        if view == ADDED:
            return "Recently added"
        if view == FAVOURITES:
            return "Favourites"
        if view == NEVER:
            return "Never played"
        if view == REDISCOVER:
            return "Rediscover"
        if view == FORGOTTEN:
            return "Forgotten favourites"
        if view == RECENT:
            return "Recently played"
        if view == MOST:
            return "Most played"
        if view == QUEUE:
            return "Up next"
        if view == STATS:
            return "Listening stats"
        if view == MOODS:
            return "Moods"
        if is_mood(view):
            return view[1]
        if is_album(view):
            return self._album_info(view)["title"]
        if is_artist(view):
            return self._artist_name(view)
        if is_series(view):
            return self.series.all[view[1]]["name"] if view[1] in self.series.all else "Series"
        if is_smart(view):
            return view[1]
        if is_check(view):
            return checkup.CHECKS[view[1]][0]
        return view

    def show_view(self, view):
        """Show All music, Albums, one album, Up next or a playlist."""
        if not self._valid_view(view):
            view = LIBRARY
        if view != self.view and (self.query or self.search_var.get()):
            # A new list starts unfiltered.
            self.search_var.set("")
            self.query = []
        if view != self.view:
            self._back_to = self.view if is_series(self.view) and is_album(view) else None
            if not self._going_back:                # (the pages Back goes through: mouse back button, Alt+←)
                self._pages.append(self.view)
                del self._pages[:-PAGES_BACK]
        self.view = view
        if is_list(view) and view != self.queue_src:
            # Opening the list shows it as it is now. (Not while playing from it:
            # then it keeps the order the music is going through.)
            self._history_lists.pop(view, None)
        self._select_nav()
        for box in (self.nav_lib, self.nav_smart, self.nav_pl):
            if box.curselection():
                self.side_scroll.see(box, box.curselection()[0])
        self._rebuild_rows()
        self.tree.yview_moveto(0)
        if on_grid(view) or view in (STATS, MOODS):
            self._grid_for(view).scroll_to_top()

    def _select_nav(self):
        self.nav_lib.selection_clear(0, "end")
        self.nav_smart.selection_clear(0, "end")
        self.nav_pl.selection_clear(0, "end")
        if self.view in SMART_VIEWS:
            self.nav_smart.selection_set(SMART_VIEWS.index(self.view))
        elif is_smart(self.view) and self.view[1] in self.pl_folders.loose_smart(self.smart):
            self.nav_smart.selection_set(len(SMART_VIEWS) + self.pl_folders.loose_smart(self.smart).index(self.view[1]))
        elif is_smart(self.view) and self.view[1] in self.smart:
            self._select_pl_row(("smart", self.view[1]))
        elif is_folder(self.view):
            self._select_pl_row(("folder", self.view[1]))
        elif self.view in NAV_VIEWS:
            self.nav_lib.selection_set(NAV_VIEWS.index(self.view))
        elif is_series(self.view) or (is_album(self.view) and self._back_to is not None):
            self.nav_lib.selection_set(NAV_VIEWS.index(SERIES))
        elif is_album(self.view):
            self.nav_lib.selection_set(NAV_VIEWS.index(ALBUMS))
        elif is_artist(self.view):
            self.nav_lib.selection_set(NAV_VIEWS.index(ARTISTS))
        elif is_check(self.view):
            self.nav_lib.selection_set(NAV_VIEWS.index(LIBRARY))
        elif is_mood(self.view):
            self.nav_lib.selection_set(NAV_VIEWS.index(MOODS))
        elif self.view in self.playlists:
            self._select_pl_row(("list", self.view))

    def _select_pl_row(self, wanted):
        index = next((n for n, row in enumerate(self._pl_rows) if row[:2] == wanted), None)
        if index is not None:
            self.nav_pl.selection_set(index)

    def _on_library_nav(self, event):
        sel = self.nav_lib.curselection()
        if sel:
            self.show_view(NAV_VIEWS[sel[0]])

    def _on_smart_nav(self, event):
        sel = self.nav_smart.curselection()
        if sel:
            self.show_view(self._smart_nav_view(sel[0]))

    def _smart_nav_view(self, index):
        """The view of a line in SMART LISTS: one that comes with the player, or an own smart playlist."""
        if index < len(SMART_VIEWS):
            return SMART_VIEWS[index]
        names = self.pl_folders.loose_smart(self.smart)
        return ("smart", names[min(index - len(SMART_VIEWS), len(names) - 1)]) if names else SMART_VIEWS[-1]

    def _smart_at(self, y):
        """The own smart playlist at a height in SMART LISTS, or None."""
        i = self.nav_smart.nearest(y)
        bbox = self.nav_smart.bbox(i)
        if i < len(SMART_VIEWS) or not bbox or not bbox[1] <= y <= bbox[1] + bbox[3]:
            return None
        return self._smart_nav_view(i)[1]

    def _refresh_smart_nav(self):
        self.nav_smart.delete(len(SMART_VIEWS), "end")
        loose = self.pl_folders.loose_smart(self.smart)
        for name in loose:
            self.nav_smart.insert("end", f"  ✦   {name}")
        self.nav_smart.configure(height=len(SMART_VIEWS) + len(loose))
        self._select_nav()

    def _view_paths(self, view):
        """Songs of a view that are loaded and can be shown/played."""
        if view is LIBRARY:
            return self.library
        if view in GRIDS or view in (STATS, MOODS):
            return []
        if view == QUEUE:
            return [p for p in self.up_next if p in self.meta]
        if is_album(view):
            return self._album_tracks(view)
        if is_artist(view):
            return self._artist_tracks(view)
        if is_series(view):
            return self._series_tracks(view)
        if is_list(view):
            return self._history_list(view)
        return [p for p in self.playlists.get(view, []) if p in self.meta]

    def _rebuild_rows(self):
        """Fill the table (or the album / artist grid) with the current view."""
        grid = self._grid_for(self.view)
        if grid is not self._grid_shown:
            (self._grid_shown or self.table_frame).pack_forget()
            self._grid_shown = grid
            (grid or self.table_frame).pack(fill="both", expand=True, padx=16, pady=8)
        if self.view in GRIDS:
            self._show_grid_sort()
            self.sort_bar.pack(fill="x", before=grid)
        else:
            self.sort_bar.pack_forget()
        waiting = len(self._view_paths(QUEUE)) if self.view == QUEUE else 0
        if waiting:
            self.queue_bar.pack(fill="x", before=self.table_frame)
            self.queue_shuffle_btn.state(["!disabled" if waiting > 1 else "disabled"])
        else:
            self.queue_bar.pack_forget()
        if is_artist(self.view) and self.view != UNKNOWN_ARTIST:
            self._show_artist_head()
            self.artist_head.frame.pack(fill="x", before=self.table_frame)
        else:
            self.artist_head.frame.pack_forget()
        if is_series(self.view):
            self._show_series_head()
            self.series_head.frame.pack(fill="x", before=grid)
        else:
            self.series_head.frame.pack_forget()
        if is_smart(self.view):
            self.smart_bar.show(self.smart[self.view[1]])
            self.smart_bar.frame.pack(fill="x", before=self.table_frame)
        else:
            self.smart_bar.frame.pack_forget()
        requests = self.view == QUEUE and any(self.plugins.requested(p)[0] for p in self._view_paths(QUEUE))
        with_stat = self.view in LIST_VIEWS or (is_smart(self.view) and self._smart_stat(self.view) is not None)
        shown = tuple(c for c in COLUMNS if c != "stat" or with_stat or requests)
        stat_width = REQUESTED_WIDTH if requests else COLUMNS["stat"][1]
        if shown != tuple(self.tree.cget("displaycolumns")) or \
                ("stat" in shown and stat_width != self._stat_width):
            self._stat_width = stat_width
            self.tree.configure(displaycolumns=shown)
            # Once the table is laid out (it may have just replaced a grid).
            self.root.after_idle(self._fit_columns, shown)
        if self._albums_job is not None:
            self.root.after_cancel(self._albums_job)
            self._albums_job = None

        self.tree.delete(*self.tree.get_children())
        self._row_image.clear()
        self._highlighted = None
        self.rows = [] if is_series(self.view) else self._visible_paths(self.view)
        for path in self.rows:
            self.tree.insert("", "end", iid=path, values=self._row_values(path))
        self._refresh_cover_images()
        if requests:
            self._show_request_logos()
        if grid is not None:
            self._refresh_grid()
        self._update_view_header()
        self._refresh_highlight()
        column, desc = self._sorts.get(self.view, (None, False))
        self._show_sort_arrow(column, desc)

    def _show_request_logos(self):
        """In Up next: the logo of where a song was requested (it's part of the row, so it moves along)."""
        for path in self.rows:
            logo = self.plugins.requested(path)[1]
            if logo is None:
                continue
            if id(logo) not in self._logos:
                small = logo.resize((REQUEST_LOGO, REQUEST_LOGO), Image.Resampling.LANCZOS)
                self._logos[id(logo)] = (ImageTk.PhotoImage(small), logo)    # (kept: the id stays in use)
            tag = f"logo-{id(logo)}"
            try:
                self.tree.tk.call(self.tree, "tag", "configure", tag, "-image", self._logos[id(logo)][0],
                                  "-imageanchor", "center")
                self.tree.tk.call(self.tree, "tag", "cell", "add", tag, ((path, "stat"),))
            except tk.TclError:          # Tk 8 has no pictures in cells
                self.tree.set(path, "stat", self.plugins.requested(path)[0])

    def _request_hover(self, path, column):
        """The text when the mouse is on a logo in Up next: who requested the song."""
        if self.view != QUEUE or column != "stat" or self.drag.active:
            return ""
        who, logo = self.plugins.requested(path)
        return f"Requested by {who}" if logo is not None else ""

    def _update_view_header(self):
        view = self.view
        if view == STATS:
            self.back_btn.pack_forget()
            self.view_label.configure(text="Listening stats")
            self.view_count.configure(text="")
            return
        if view == MOODS:
            self.back_btn.pack_forget()
            self.view_label.configure(text="Moods")
            with_one = self.moods.with_any(self.library, self.meta)
            self.view_count.configure(text=f"a mood for {with_one:,} of {plural(len(self.library))}" if self.library else "")
            return
        if is_album(view) or is_artist(view) or is_check(view) or is_series(view) or is_mood(view):
            back = self._back_to if is_album(view) and self._back_to is not None else ALBUMS if is_album(view) else \
                ARTISTS if is_artist(view) else MOODS if is_mood(view) else SERIES
            self.back_btn.configure(text="←  Check-up" if is_check(view) else f"←  {self._view_name(back)}")
            self.back_btn.pack(side="left", padx=(0, 14), pady=(4, 0), before=self.view_label)
        else:
            self.back_btn.pack_forget()

        if is_series(view):
            self.view_label.configure(text="")          # (it's all in the header under it: see SeriesHead)
            total, shown = len(self._series_albums().get(view[1], ())), len(self.album_grid.albums)
            self.view_count.configure(text=f"{shown:,} of {plural(total, 'album')}" if self.query else "")
            return
        if view == SERIES:
            found = self._series_albums()
            songs = sum(len(self.album_rows[k]) for keys in found.values() for k in keys)
            shown = len(self.series_grid.albums)
            self.view_label.configure(text="Series")
            self.view_count.configure(text=f"{shown:,} of {len(found):,} series" if self.query else
                                      f"{len(found):,} series · {plural(songs)}" if found else "")
            return
        if view in GRIDS:
            word = "album" if view == ALBUMS else "artist"
            total = len(self._all_albums()) if view == ALBUMS else len(self.artist_rows)
            shown = len(self._grid_for(view).albums)
            count = (f"{shown:,} of {plural(total, word)}" if shown else
                     f"No matches in {plural(total, word)}") if self.query else plural(total, word)
            self.view_label.configure(text=self._view_name(view))
            self.view_count.configure(text=count)
            return

        total = len(self._view_paths(view)) if self.query else len(self.rows)
        if self.query:
            count = f"No matches in {plural(total)}" if not self.rows else \
                f"{len(self.rows):,} of {plural(total)}"
        else:
            count = plural(total)
        if view is LIBRARY:
            self.view_count.configure(text=count)
        elif view == QUEUE:
            self.view_count.configure(text=f"{count} · plays before the list carries on"
                                      if total else "Right-click a song → Play next / Add to queue")
        elif is_album(view):
            info = self._album_info(view)
            extra = " · ".join(x for x in (info["artist"], info["year"]) if x)
            self.view_count.configure(text=f"Album · {extra} · {count}" if extra else f"Album · {count}")
        elif is_artist(view) and view != UNKNOWN_ARTIST and not self.query:
            self.view_count.configure(text="")      # (it's all in the header under it: see ArtistHead)
        elif is_artist(view):
            albums = len({self.track_album[p] for p in self.artist_rows.get(view, ())
                          if is_album(self.track_album.get(p))})
            self.view_count.configure(text=f"Artist · {plural(albums, 'album')} · {count}")
        elif view == ADDED:
            self.view_count.configure(text=f"{count} · newest first" if total else
                                      "Songs you add to your music folders show up here")
        elif view == FAVOURITES:
            self.view_count.configure(text=count if total else
                                      "Click ♡ next to the playing song, or right-click songs → Add to Favourites")
        elif view == NEVER:
            self.view_count.configure(text=f"{count} you haven't listened to yet · newest first" if total
                                      else "You've listened to every song")
        elif view == REDISCOVER:
            self.view_count.configure(text=f"{count} · played {REDISCOVER_PLAYS}+ times, but not in "
                                      f"{REDISCOVER_DAYS} days" if total else
                                      f"Songs you played {REDISCOVER_PLAYS}+ times but not in {REDISCOVER_DAYS} "
                                      "days show up here")
        elif view == FORGOTTEN:
            self.view_count.configure(text=f"{count} · not heard in {FORGOTTEN_DAYS} days" if total else
                                      f"Favourites you haven't heard in {FORGOTTEN_DAYS} days show up here")
        elif view in HISTORY_VIEWS:
            empty = ("Songs you listen to show up here" if view == RECENT
                     else "Songs you play most show up here, once you've heard at least half of them")
            self.view_count.configure(text=count if total else empty)
        elif is_check(view):
            self.view_count.configure(text=f"{count} · select them and press Ctrl+I to edit their info"
                                      if total and view[1] != "broken" else count if total else "None left")
        elif is_mood(view):
            self.view_count.configure(text=f"Mood · {count}" if total else
                                      "No songs yet: right-click songs › Mood, or wait for the guesses")
        else:
            lists = self.pl_folders.count(view[1], self.playlists, self.smart) if is_folder(view) else 0
            self.view_count.configure(text=f"Smart playlist · {count}" if is_smart(view) else
                                      f"Folder · {plural(lists, 'playlist')} · {count}" if is_folder(view) else f"Playlist · {count}")
        shown_below = is_artist(view) and view != UNKNOWN_ARTIST and not self.query   # (see ArtistHead)
        self.view_label.configure(text="" if shown_below else self._view_name(view))

    # -------------------------------------------------------------- albums
    def _album_tracks(self, key):
        """An album's songs in disc/track order."""
        def order(p):
            m = self.meta[p]
            return (m["discnumber"], m["tracknumber"] or 999, m["title"].casefold())
        return sorted((p for p in self.album_rows.get(key, ()) if p in self.meta), key=order)

    def _album_info(self, key):
        tracks = [p for p in self.album_rows.get(key, ()) if p in self.meta]
        if not tracks:
            return {"key": key, "title": key[2], "artist": key[1], "year": "", "count": 0}
        metas = [self.meta[p] for p in tracks]
        first = metas[0]
        by = Counter(m["albumartist"] or m["artist"] for m in metas)
        artist = next((a for a in by if a.strip().casefold() == key[1]), "") if is_album(key) else next(iter(by))
        if not artist:                  # (in many albums every song has its own: see core/albumgroups.py)
            artist = VARIOUS if any(by) else ""
        years = sorted(m["year"] for m in metas if m["year"])
        return {"key": key, "title": first["album"], "artist": artist,
                "year": years[0] if years else "", "count": len(tracks)}

    def _all_albums(self):
        return [k for k in self.album_rows if is_album(k)]

    def _refresh_album_grid(self):
        """Rebuild the album grid: sorted by artist, then year, then title; filtered by search. (Or sorted by what's
        chosen above it.)"""
        self._albums_job = None
        series = is_series(self.view)
        albums = [self._album_info(k) for k in (self._series_albums().get(self.view[1], ()) if series else
                                                self._all_albums())]
        if self.query:
            albums = [a for a in albums
                      if all(w in normalise(f"{a['title']} {a['artist']} {a['year']}") for w in self.query)]
        # The order within the same artist, year or title; then the order that's chosen, either way around.
        albums.sort(key=lambda a: (a["artist"].casefold(), a["year"] or "9999", a["title"].casefold()))
        order, other_way = ("year", True) if series else self.grid_sorts["album_sort"]      # (a series: oldest first)
        albums.sort(key={"artist": lambda a: a["artist"].casefold(), "title": lambda a: normalise(a["title"]),
                         "year": lambda a: a["year"]}[order],
                    reverse=GRID_SORTS["album_sort"][order][1] != other_way)
        if order == "year":
            albums.sort(key=lambda a: not a["year"])        # without a year: always at the end
        self.album_grid.empty_text = ("No albums match your search" if self.query else
                                      "No albums yet. Albums appear here once songs with album tags are added.")
        self.album_grid.set_albums(albums)
        self._update_view_header()

    def sort_grid(self, name, order):
        """A button above the albums or artists: sort by this, or the other way around if it already is."""
        chosen, other_way = self.grid_sorts[name]
        self.grid_sorts[name] = [order, not other_way if order == chosen else False]
        self._show_grid_sort()
        self._refresh_grid()
        self._grid_for(self.view).scroll_to_top()
        self._save_state()

    def _show_grid_sort(self):
        for name, buttons in self.sort_buttons.items():
            chosen, other_way = self.grid_sorts[name]
            for order, button in buttons.items():
                button.pack_forget()
                if name != {ALBUMS: "album_sort", ARTISTS: "artist_sort", SERIES: "series_sort"}.get(self.view):
                    continue
                text, down = GRID_SORTS[name][order]
                arrow = "" if order != chosen else "  ▼" if down != other_way else "  ▲"
                button.configure(text=text + arrow, style="SortOn.Main.TButton" if arrow else "Sort.Main.TButton")
                button.pack(side="left", padx=(0, 6))

    def _schedule_album_refresh(self):
        # While a folder is loading, redraw the grid at most twice a second.
        if on_grid(self.view) and self._albums_job is None:
            self._albums_job = self.root.after(500, self._refresh_grid)

    def _grid_for(self, view):
        if is_series(view):
            return self.album_grid
        return {ALBUMS: self.album_grid, ARTISTS: self.artist_grid, SERIES: self.series_grid, STATS: self.stats_panel,
                MOODS: self.moods_panel}.get(view)

    def _refresh_grid(self):
        if self.view == STATS:
            self._refresh_stats()
        elif self.view == MOODS:
            self.moods_panel.refresh()
        elif self.view == ARTISTS:
            self._refresh_artist_grid()
        elif self.view == SERIES:
            self._refresh_series_grid()
        else:
            if is_series(self.view):
                self._show_series_head()
            self._refresh_album_grid()

    def go_back_page(self):
        """Back to the page that was shown before (the mouse's back button, Alt+←). Skips pages that are gone."""
        while self._pages:
            view = self._pages.pop()
            if view != self.view and self._valid_view(view):
                self._going_back = True
                try:
                    self.show_view(view)
                finally:
                    self._going_back = False
                return True
        return False

    def go_to_playing(self):
        """Show the playing song in the list it plays from (click its title, Ctrl+G)."""
        path = self.player.current
        if not path:
            return
        if path not in self._known:
            self._flash("The song that plays isn't in your library")
            return
        view = self.queue_src
        if not self._valid_view(view) or on_grid(view) or view in (STATS, MOODS):
            key = self.track_album.get(path)
            view = key if is_album(key) and self._valid_view(key) else LIBRARY
        if view != self.view:
            self.show_view(view)
        if not self.tree.exists(path) and (self.query or self.search_var.get()):
            self.clear_search()
        if not self.tree.exists(path) and self.view is not LIBRARY:
            self.show_view(LIBRARY)
        if self.tree.exists(path):
            self._select_song(path)
            self.tree.focus_set()

    def _title_hover(self, on):
        """The title is a link to the playing song: underlined under the mouse."""
        label = self.title_label
        if on and self.player.current in self._known:
            base = tkfont.nametofont(str(label.cget("font")) or fonts.TITLE, root=self.root)
            if self._title_font is None:
                self._title_font = tkfont.Font(root=self.root)
            self._title_font.configure(**{**base.actual(), "underline": 1})
            if self._title_was is None:
                self._title_was = str(label.cget("font"))
            label.configure(font=self._title_font, cursor="hand2")
        elif self._title_was is not None:
            label.configure(font=self._title_was, cursor="")
            self._title_was = None

    def _go_back(self):
        if is_check(self.view):
            self.show_view(LIBRARY)
            self.open_checkup()
            return
        if is_album(self.view) and self._back_to is not None:
            self.show_view(self._back_to if self._valid_view(self._back_to) else SERIES)
            return
        self.show_view(ARTISTS if is_artist(self.view) else SERIES if is_series(self.view) else MOODS if is_mood(self.view) else ALBUMS)

    def play_album(self, key, shuffle=False):
        tracks = self._album_tracks(key)
        if tracks:
            self.play_path(random.choice(tracks) if shuffle else tracks[0], key)

    def _on_album_right_click(self, key, event):
        tracks = self._album_tracks(key)
        menu = tk.Menu(self.root, tearoff=False)
        menu.add_command(label="Play", command=lambda: self.play_album(key))
        menu.add_command(label="Open", command=lambda: self.show_view(key))
        menu.add_separator()
        self._add_queue_items(menu, tracks)
        menu.add_cascade(label="Add album to playlist", menu=self._playlist_submenu(menu, tracks))
        artists = [("artist", n) for n in split_names(key[1])]
        artists = [a for a in dict.fromkeys(artists) if a in self.artist_rows]
        if artists:
            menu.add_separator()
        for artist in artists:
            menu.add_command(label=f"Go to artist “{self._artist_name(artist)}”",
                             command=lambda a=artist: self.show_view(a))
        if is_album(key):
            menu.add_cascade(label="Series", menu=self._series_submenu(menu, key))
        self._add_split_items(menu, tracks)
        self._add_plugin_items(menu, tracks, "album", key[2] if is_album(key) else "")
        menu.tk_popup(event.x_root, event.y_root)

    # -------------------------------------------------------- game series
    def _series_albums(self):
        """{id: [album keys]} of every series there is something of."""
        found = self._series_cache.get(SERIES)
        if found is None:
            found = self._series_cache[SERIES] = self.series.group(self._all_albums())
        return found

    def _series_tracks(self, key):
        """The songs of a series: album by album (oldest first), each in track order."""
        songs = self._series_cache.get(key)
        if songs is None:
            infos = [self._album_info(k) for k in self._series_albums().get(key[1], ())]
            infos.sort(key=lambda a: (a["year"] or "9999", a["artist"].casefold(), a["title"].casefold()))
            songs = self._series_cache[key] = [p for a in infos for p in self._album_tracks(a["key"])]
        return list(songs)

    def _series_info(self, sid):
        """A series as an item of the grid: its name, numbers and covers."""
        albums = sorted(self._series_albums().get(sid, ()), key=lambda k: -len(self.album_rows[k]))
        count = sum(len(self.album_rows[k]) for k in albums)
        covers = [a for a in albums if self.covers.has_cover(a)]
        info = {"key": ("series", sid), "title": self.series.all[sid]["name"], "count": count,
                "subtitle": f"{plural(len(albums), 'album')} · {plural(count)}", "cover": covers[0] if covers else None}
        if len(covers) >= 4:
            info["covers"] = covers[:4]
        return info

    def _refresh_series_grid(self):
        self._albums_job = None
        items = [self._series_info(sid) for sid in self._series_albums()]
        if self.query:
            items = [a for a in items if all(w in normalise(a["title"]) for w in self.query)]
        items.sort(key=lambda a: normalise(a["title"]))
        order, other_way = self.grid_sorts["series_sort"]
        items.sort(key=(lambda a: a["count"]) if order == "songs" else (lambda a: normalise(a["title"])),
                   reverse=GRID_SORTS["series_sort"][order][1] != other_way)
        self.series_grid.empty_text = ("No series match your search" if self.query else
                                       "No game series yet. Two albums of one game series show up here together.")
        self.series_grid.set_albums(items)
        self._update_view_header()

    def _show_series_head(self):
        info = self._series_info(self.view[1])
        self.series_head.show(self.view, info["title"], info["subtitle"],
                              ("four", *info["covers"]) if "covers" in info else info["cover"])

    def _series_changed(self):
        """The user changed which albums are in a series, or a series itself."""
        self._series_cache.clear()
        if is_series(self.view) and not self._valid_view(self.view):
            self.show_view(SERIES)
        elif on_grid(self.view):
            self._refresh_grid()
        self._update_now_playing()

    def play_series(self, key, shuffle=False):
        tracks = self._series_tracks(key)
        if tracks:
            self.play_path(random.choice(tracks) if shuffle else tracks[0], key)

    def _on_series_right_click(self, key, event):
        tracks = self._series_tracks(key)
        menu = tk.Menu(self.root, tearoff=False)
        menu.add_command(label="Play", command=lambda: self.play_series(key))
        menu.add_command(label="Shuffle", command=lambda: self.play_series(key, shuffle=True))
        menu.add_command(label="Open", command=lambda: self.show_view(key))
        menu.add_command(label="Edit series…", command=lambda: self.edit_series(key))
        menu.add_separator()
        self._add_queue_items(menu, tracks)
        menu.add_cascade(label=f"Add {plural(len(tracks))} to playlist", menu=self._playlist_submenu(menu, tracks))
        menu.tk_popup(event.x_root, event.y_root)

    def _series_submenu(self, parent, album):
        """Right-click on an album › Series: which one it's in."""
        menu = tk.Menu(parent, tearoff=False)
        now = self.series.of(album)
        now = now if now in self._series_albums() else ""
        menu.chosen = tk.StringVar(self.root, now)
        # Every series there's an album of (also those that aren't shown, with just one), and the user's own.
        there = {self.series.of(k) for k in self._all_albums()} - {None}
        there |= {sid for sid in self.series.all if self.series.own(sid)}
        names = sorted(((self.series.all[sid]["name"], sid) for sid in there if not self.series.all[sid]["hidden"]),
                       key=lambda item: (item[1] != now, normalise(item[0])))       # the one it's in on top
        for i, (name, sid) in enumerate(names):
            menu.add_radiobutton(label=name, variable=menu.chosen, value=sid, columnbreak=i > 0 and i % 25 == 0,
                                 command=lambda s=sid: self.set_series(album, s))
        menu.add_separator()
        menu.add_radiobutton(label="No series", variable=menu.chosen, value="",
                             command=lambda: self.set_series(album, ""))
        menu.add_command(label="＋ New series…", command=lambda: self.new_series(album))
        return menu

    def set_series(self, album, sid):
        self.series.set_album(album, sid)
        self._series_changed()
        title = self._album_info(album)["title"]
        self._flash(f"“{title}” is in {self.series.all[sid]['name']} now" if sid else f"“{title}” is in no series now")

    def new_series(self, album=None):
        """Make one; album: the one it's made for goes in it."""
        answer = SeriesEditor(self, self.series, [a for a in self._all_albums() if a != album],
                              album=self._album_info(album)["title"] if album else None).ask()
        if not isinstance(answer, dict):
            return
        sid = self.series.save(None, answer["name"], answer["words"])
        if album is not None:
            self.series.set_album(album, sid)
        self._series_changed()
        self._flash(f"Made the series {answer['name']}" if self._valid_view(("series", sid)) else
                    f"Made {answer['name']}. It shows up once there's an album in it.")

    def edit_series(self, key):
        sid = key[1]
        if sid not in self.series.all:
            return
        name = self.series.all[sid]["name"]
        answer = SeriesEditor(self, self.series, self._all_albums(), sid).ask()
        if answer is None:
            return
        if answer == "hide":
            self.series.hide(sid)
            self._flash(f"{name} is hidden. Right-click Series to show it again.")
        elif answer == "delete":
            self.series.delete(sid)
            self._flash(f"Deleted the series {name}. Nothing happened to the songs.")
        else:
            self.series.save(sid, answer["name"], answer["words"])
        self._series_changed()

    def show_series_again(self, sid):
        self.series.hide(sid, False)
        self._series_changed()

    # ------------------------------------------------------------- artists
    def _add_artist(self, path, meta):
        keys = artist_keys(meta)
        self.track_artists[path] = keys
        for key in keys:
            self.artist_rows[key].add(path)
            self._artist_infos.pop(key, None)

    def _drop_artist(self, path):
        for key in self.track_artists.pop(path, ()):
            self._artist_infos.pop(key, None)
            rows = self.artist_rows.get(key)
            if rows is not None:
                rows.discard(path)
                if not rows:
                    del self.artist_rows[key]

    # (names that are never split: Settings › Library, or the right-click menus)
    def keep_whole(self, name, on=True):
        """Never split this artist name (on), or split it again."""
        names = [n for n in self.whole_artists if n.casefold() != " ".join(name.split()).casefold()]
        self.set_whole_artists(names + [name] if on else names)

    def set_whole_artists(self, names):
        self.whole_artists = list({" ".join(n.split()).casefold(): " ".join(n.split())
                                   for n in names if n and n.strip()}.values())
        set_whole(self.whole_artists)
        for path, meta in self.meta.items():        # every song's artists again
            if path in self.outside:
                continue
            self._drop_artist(path)
            self._add_artist(path, meta)
        self._artist_infos.clear()
        self._save_state()
        view = self.view
        if is_artist(view) and view not in self.artist_rows:
            view = ARTISTS
        self.show_view(view)
        if self.settings_window is not None:
            self.settings_window.refresh_whole()

    def _add_split_items(self, menu, songs):
        """“Don't split “AC/DC”” for artist tags of these songs that are split into more names, and “Split … again”
        for names in them that are kept whole."""
        tags = {}
        for path in songs[:3000]:
            meta = self.meta.get(path)
            for field in ("artist", "albumartist"):
                tag = " ".join((meta or {}).get(field, "").split())
                if tag:
                    tags.setdefault(tag.casefold(), tag)
        split = sorted((t for t in tags.values() if splits(t)), key=str.casefold)[:3]
        whole = [n for n in self.whole_artists if any(n.casefold() in t for t in tags)][:3]
        if split or whole:
            menu.add_separator()

        def short(text):
            return text if len(text) <= 40 else text[:39].rstrip() + "…"
        for tag in split:
            menu.add_command(label=f"Don't split “{short(tag)}”", command=lambda t=tag: self.keep_whole(t))
        for name in whole:
            menu.add_command(label=f"Split “{short(name)}” again", command=lambda n=name: self.keep_whole(n, False))

    def _artist_tracks(self, key):
        """An artist's songs: album by album (oldest first), each in track order;
        songs without an album at the end."""
        def order(p):
            m = self.meta[p]
            return (not m["album"], m["year"] or "9999", m["album"].casefold(),
                    m["discnumber"], m["tracknumber"] or 999, m["title"].casefold())
        return sorted((p for p in self.artist_rows.get(key, ()) if p in self.meta), key=order)

    def _artist_name(self, key):
        return self.artist_info.name(key) or \
            display_name(key, (self.meta[p] for p in self.artist_rows.get(key, ()) if p in self.meta))

    def _artist_info(self, key):
        info = self._artist_infos.get(key)
        if info is None:
            info = self._artist_infos[key] = self._make_artist_info(key)
            info["search"] = normalise(info["title"])
        # Picture: the cover of the album they have the most songs on. Chosen
        # each time, since album pictures can turn up after this was made.
        info["cover"] = next((a for a in info["albums"] if self.covers.has_cover(a)), None)
        # For the wall with four covers: their four biggest albums that have one.
        if len(info["albums"]) >= 4:
            info["covers"] = [a for a in info["albums"] if self.covers.has_cover(a)][:4]
        # A picture the user gave them (Edit artist info) goes before all that.
        own = self.artist_info.get(key)
        if own.get("picture"):
            info["cover"] = ("file", own["picture"])
            info.pop("covers", None)
        elif own.get("cover") and self.covers.has_cover(own["cover"]):
            info["cover"] = own["cover"]
            info.pop("covers", None)
        return info

    def artist_picture(self, key):
        """Their picture: ("file", path) of their own, ("album", album key) of a chosen or their biggest album,
        or None."""
        cover = self._artist_info(key)["cover"]
        if cover is None:
            return None
        return cover if cover[:1] == ("file",) else ("album", cover)

    def _show_artist_head(self, again=False):
        """The header of an artist's songs (see ArtistHead). Only when something in it changed, or again."""
        key = self.view
        tracks = self._artist_tracks(key)
        albums = list(dict.fromkeys(self.track_album[p] for p in tracks if is_album(self.track_album.get(p))))
        seconds = sum(self.meta[p]["length"] or 0 for p in tracks)
        numbers = " · ".join(x for x in (plural(len(albums), "album") if albums else "", plural(len(tracks)),
                                          fmt_duration(seconds) if seconds >= 60 else "") if x)
        shown = (key, self._artist_name(key), numbers, self.artist_info.get(key).get("about", ""),
                 tuple((a, self._album_info(a)["title"]) for a in albums), self.artist_picture(key))
        if again or shown != getattr(self.artist_head, "_shown", None):
            self.artist_head.show(*shown)

    def edit_artist(self, key):
        """Edit artist info… (see ui/artistedit.py)."""
        if not is_artist(key) or key == UNKNOWN_ARTIST or key not in self.artist_rows:
            return
        albums = [a for a in self._make_artist_info(key)["albums"] if self.covers.has_cover(a)]
        tag_name = display_name(key, (self.meta[p] for p in self.artist_rows.get(key, ()) if p in self.meta))
        result = ArtistEditor(self, key, tag_name, self.artist_info.get(key), albums,
                              self.plugins.artist_lookup()).ask()
        if result is None:
            return
        if not self.artist_info.save(key, **result):
            self._flash("Couldn't save the artist info")
            return
        self.artist_info_changed(key)
        self._flash(f"Saved the info of {self._artist_name(key)}")

    def set_artist_info(self, key, picture=None, about=None, about_from=""):
        """From a plugin: a picture and/or a text for an artist; the rest stays. True if it was saved."""
        if not is_artist(key) or key == UNKNOWN_ARTIST:
            return False
        own = self.artist_info.get(key)
        keep = own.get("picture") if picture is None else picture
        ok = self.artist_info.save(key, name=own.get("name", ""),
                                   about=own.get("about", "") if about is None else about,
                                   about_from=own.get("about_from", "") if about is None else about_from,
                                   picture=keep, cover=None if keep else own.get("cover"))
        if ok:
            self.artist_info_changed(key)
        return ok

    def artist_info_changed(self, key):
        self._artist_infos.pop(key, None)
        if self.view == ARTISTS:
            self._refresh_artist_grid()
        elif self.view == key:
            self._show_artist_head(again=True)
            self._update_view_header()

    def _make_artist_info(self, key):
        paths = [p for p in self.artist_rows.get(key, ()) if p in self.meta]
        album_counts = defaultdict(int)
        for p in paths:
            album = self.track_album.get(p)
            if is_album(album):
                album_counts[album] += 1
        albums = len(album_counts)
        subtitle = f"{plural(albums, 'album')} · {plural(len(paths))}" if albums else plural(len(paths))
        return {"key": key, "title": self.artist_info.name(key) or display_name(key, (self.meta[p] for p in paths)),
                "subtitle": subtitle, "count": len(paths),
                "albums": sorted(album_counts, key=album_counts.get, reverse=True)}

    def _refresh_artist_grid(self):
        """Rebuild the artist grid: alphabetical (Unknown artist last); filtered by search."""
        self._albums_job = None
        artists = [self._artist_info(k) for k in self.artist_rows]
        if self.query:
            artists = [a for a in artists if all(w in a["search"] for w in self.query)]
        artists.sort(key=lambda a: a["search"])
        order, other_way = self.grid_sorts["artist_sort"]
        artists.sort(key=(lambda a: len(a["albums"])) if order == "albums" else (lambda a: a["search"]),
                     reverse=GRID_SORTS["artist_sort"][order][1] != other_way)
        artists.sort(key=lambda a: a["key"] == UNKNOWN_ARTIST)
        self.artist_grid.empty_text = ("No artists match your search" if self.query else
                                       "No artists yet. Artists appear here once songs are added.")
        self.artist_grid.set_albums(artists)
        self._update_view_header()

    def play_artist(self, key, shuffle=False):
        tracks = self._artist_tracks(key)
        if tracks:
            self.play_path(random.choice(tracks) if shuffle else tracks[0], key)

    def _on_artist_right_click(self, key, event):
        tracks = self._artist_tracks(key)
        menu = tk.Menu(self.root, tearoff=False)
        menu.add_command(label="Play", command=lambda: self.play_artist(key))
        menu.add_command(label="Open", command=lambda: self.show_view(key))
        if key != UNKNOWN_ARTIST:
            menu.add_command(label="Edit artist info…", command=lambda: self.edit_artist(key))
        menu.add_separator()
        self._add_queue_items(menu, tracks)
        menu.add_cascade(label=f"Add {plural(len(tracks))} to playlist",
                         menu=self._playlist_submenu(menu, tracks))
        self._add_split_items(menu, tracks)
        self._add_plugin_items(menu, tracks, "artist", "" if key == UNKNOWN_ARTIST else self._artist_name(key))
        menu.tk_popup(event.x_root, event.y_root)

    # --------------------------------------------------------------- queue
    def _add_queue_items(self, menu, songs):
        """Add “Play next” and “Add to queue” for these songs to a right-click menu."""
        state = "normal" if songs else "disabled"
        menu.add_command(label="Play next", command=lambda: self.play_next(songs), state=state)
        menu.add_command(label="Add to queue", command=lambda: self.add_to_queue(songs), state=state)

    def _list_songs(self, view):
        """The songs of a playlist or smart list, as it is right now."""
        if view != self.queue_src:
            self._history_lists.pop(view, None)
        return list(self._view_paths(view))

    def play_next(self, songs):
        """Put songs at the front of Up next (in the given order)."""
        songs = [p for p in songs if p != self.player.current]
        if not songs:
            self._flash("That song is playing now")
            return
        moving = set(songs)
        self.up_next[:] = songs + [p for p in self.up_next if p not in moving]
        self._sorts.pop(QUEUE, None)    # not sorted by a column any more
        self._queue_changed(f"Playing next: {plural(len(songs))}" if len(songs) != 1
                            else f"Playing next: {self.meta[songs[0]]['title']}")

    def add_to_queue(self, songs):
        present = set(self.up_next)
        new = [p for p in songs if p not in present]
        self.up_next.extend(new)
        self._queue_changed(f"Added {plural(len(new))} to Up next" if new else "Already in Up next")

    def shuffle_queue(self):
        """Put Up next in a random order. Songs that aren't loaded (an unplugged drive) go to the end."""
        songs = [p for p in self.up_next if p in self.meta]
        if len(set(songs)) < 2:
            return
        before = list(songs)
        while songs == before:          # (with a few songs, it can come out the same)
            random.shuffle(songs)
        self.up_next[:] = songs + [p for p in self.up_next if p not in self.meta]
        self._sorts.pop(QUEUE, None)
        self._queue_changed(f"Shuffled {plural(len(songs))}")

    def reshuffle(self):
        """Other songs of the list come next in shuffle. Up next (queued and requested songs) stays as it is."""
        if not self.shuffle.get():
            return
        before = list(self._plan)
        for _ in range(5):              # (with a short list it can come out the same)
            self._plan.clear()
            if self._shuffled(max(1, len(before))) != before[:max(1, len(before))] or not before:
                break
        self._flash("Reshuffled: other songs come next")

    def shuffle_menu(self, x, y):
        """Right-click on the shuffle button, or on the songs that come next."""
        menu = tk.Menu(self.root, tearoff=False)
        if self.shuffle.get():
            done = self.round_progress()
            if done is not None:
                menu.add_command(label=f"{self.source_name()}: {done[0]:,} of {done[1]:,} played this round", state="disabled")
                menu.add_separator()
            how = tk.StringVar(menu, self.shuffle_how)
            menu.add_radiobutton(label="In rounds", variable=how, value="rounds", command=lambda: self.set_shuffle_how("rounds"))
            menu.add_radiobutton(label="Any song each time (classic)", variable=how, value="classic",
                                 command=lambda: self.set_shuffle_how("classic"))
            menu.add_separator()
            menu.add_command(label="Reshuffle", command=self.reshuffle)
            if done is not None:
                menu.add_command(label="Start the round over…", command=self.start_round_over, state="normal" if done[0] else "disabled")
            menu.add_separator()
            menu.add_command(label="Shuffle off", command=lambda: self.shuffle.set(False))
        else:
            menu.add_command(label="Shuffle on", command=lambda: self.shuffle.set(True))
        menu.tk_popup(x, y)

    def save_queue(self):
        """Make a playlist of the songs in Up next. They stay in Up next too."""
        if self.up_next:
            self.new_playlist(list(dict.fromkeys(self.up_next)))

    def _update_queue_nav(self):
        """Show how many songs are waiting in Up next, in the sidebar."""
        count = len([p for p in self.up_next if p in self.meta])
        self.nav_lib.delete(QUEUE_NAV_INDEX)
        self.nav_lib.insert(QUEUE_NAV_INDEX, f"  ☰   Up next ({count})" if count else "  ☰   Up next")
        self._select_nav()

    def _queue_changed(self, message=None):
        self._update_queue_nav()
        if self.view == QUEUE:
            self._rebuild_rows()
        if message:
            self._flash(message)
        self._save_state()

    def requests_changed(self):
        """A plugin tells which songs in Up next were requested, and where."""
        if self.view == QUEUE:
            self._rebuild_in_place()

    def _take_from_queue(self):
        """Remove and return the next playable song in Up next, or None."""
        while self.up_next:
            path = self.up_next.pop(0)
            if path in self.meta:
                return path
        return None

    # ------------------------------------------------ files opened from Explorer ("Open with": control/openwith.py)
    def open_files(self, paths):
        """Files opened from Explorer. Each file of a selection may come on its own: they're collected for a moment,
        then played together."""
        self._opening += [p for p in map(os.path.normpath, paths) if p not in self._opening]
        if self._opening_job is not None:
            self.root.after_cancel(self._opening_job)
        self._opening_job = self.root.after(OPEN_WAIT, self._open_now)

    def _open_now(self):
        self._opening_job = None
        paths, self._opening = self._opening, []
        if len(paths) > 1:
            paths.sort(key=lambda p: os.path.basename(p).casefold())     # (as Explorer shows them)
        songs = list(dict.fromkeys(filter(None, map(self._opened_song, paths))))
        self.show_window()
        if not songs:
            self._flash("This file can't be played" if len(paths) == 1 else "These files can't be played", 6000)
            return
        if self.open_how.get() == "next" and self.player.current is not None and self.player.is_playing:
            self.play_next(songs)
        else:
            first, rest = songs[0], [p for p in songs[1:] if p != songs[0]]
            if rest:
                waiting = set(rest)
                self.up_next[:] = rest + [p for p in self.up_next if p not in waiting]
            self.play_path(first, self.queue_src, queued=True)      # (what was playing goes on after them)
            self._queue_changed()
        first_outside = next((p for p in songs if p in self.outside), None)
        if first_outside is not None and self.open_keep.get() == "ask" and self.opened_bar is not None:
            self.opened_bar.bring_in(first_outside, asking=True)

    def _opened_song(self, path):
        """The song for an opened file: from the library when it's in there, else read now (it stays outside the
        library). None: it can't be played."""
        best = self.doubles.best(path)
        if best in self._known:
            return best
        if path in self.outside:
            return path
        if os.path.splitext(path)[1].lower() not in SUPPORTED_EXTENSIONS or not os.path.isfile(path):
            return None
        row = self.loader.read(path)
        if row is None:
            return None
        _path, self.meta[path], key, thumb = row
        self.track_album[path] = key
        if thumb is not None:
            self.covers.add_thumb(key, thumb)
        self.outside.add(path)
        return path

    def set_open_with(self, on):
        """Settings › Window: the player in Explorer's "Open with" for music files, or not."""
        self.open_with.set(on)
        try:
            openwith.turn_on() if on else openwith.turn_off()
        except OSError as exc:
            self._flash(f"Windows didn't allow that: {exc.strerror or exc}", 8000)
        self._save_state()

    def own_music_folders(self):
        """The music folders a song can be moved into: not Steam's (those files belong to Steam)."""
        return [f for f in self.folders if not is_steam(f) and os.path.isdir(f)]

    def same_in_library(self, path):
        """("file" or "song", the song in the library) when the library may have this opened song already, else None."""
        return opened.find_same(path, self.meta.get(path, {}), self.library, self.meta)

    def bring_in(self, path, target, copy=False, replace=None, recycle=False):
        """An opened song into the library, at target (a free name is found). copy: the original stays where it was.
        replace: the song in the library it takes the place of (playlists, Up next, Favourites and plays go over to it;
        recycle: the old file to the Recycle Bin). Returns the new path; raises OSError when the file can't go there."""
        target = opened.free_name(os.path.normpath(target))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        self.meta[target] = dict(self.meta[path])
        self.track_album[target] = self.track_album.get(path)
        if copy:
            shutil.copy2(path, target)
        else:
            state = self.player.release() if self.player.current == path else None
            try:
                shutil.move(path, target)
            finally:
                if state is not None:       # it keeps playing, from where it is now
                    self.player.restore(((target if os.path.exists(target) else path),) + tuple(state[1:]))
            self.outside.discard(path)
            self.meta.pop(path, None)
            self.track_album.pop(path, None)
            self.up_next[:] = [target if p == path else p for p in self.up_next]
            self.plugins.emit("songs_moved", {path: target})
        self._bring_back([target])
        if replace is not None:
            self._after_scan.append(lambda: self._replace_with(replace, target, recycle))
        self.scan(iter([target]))
        self._queue_changed()
        self._update_now_playing()
        return target

    def _replace_with(self, old, new, recycle):
        title = self.meta.get(new, {}).get("title") or os.path.basename(new)
        if new in self._known and self.use_better(old, new, recycle):
            self._flash(f"“{title}” took the place of the one you had", 6000)
        else:
            self._flash(f"“{title}” is in your library, but the one you had couldn't be replaced", 8000)

    def remove_opened(self, path):
        """An opened song's file to the Recycle Bin. True if it's gone."""
        if self.player.current == path:
            self.player.release()       # close the file, so it can be moved
            self.stop()
        if not to_recycle_bin([path]) and os.path.exists(path):
            return False
        self.outside.discard(path)
        self.up_next[:] = [p for p in self.up_next if p != path]
        self._queue_changed()
        self._update_now_playing()
        return True

    def play_queued(self, path):
        """Play a song from Up next now, and take it out of there."""
        if path in self.up_next:
            self.up_next.remove(path)
        self.play_path(path, self.queue_src, queued=True)
        self._queue_changed()

    def unqueue(self, paths):
        doomed = set(paths)
        self.up_next[:] = [p for p in self.up_next if p not in doomed]
        self._queue_changed()

    def move_queued(self, path, before):
        """Put a song in Up next in front of another one (None: at the end)."""
        if path not in self.up_next or path == before:
            return
        rest = [p for p in self.up_next if p != path]
        at = rest.index(before) if before in rest else len(rest)
        new = rest[:at] + [path] + rest[at:]
        if new != self.up_next:
            self.up_next[:] = new
            self._sorts.pop(QUEUE, None)
            self._queue_changed()

    def coming_up(self, count):
        """What plays after Up next, without changing anything: (at most this many songs, how), with how "one"
        (this song repeats), "shuffle", "wait" (the list isn't there yet) or ""."""
        if self._wait_for_list() or self.scanning and not self.library:
            return [], "wait"
        if self._soon_plays():
            return [p for p in self.soon.plan if p in self.meta][:count], "soon"
        if self.ending.on:
            return [], "last"
        if self.repeat.get() == "one" and self.player.current:
            return [], "one"
        songs = self._queue()
        if self.shuffle.get() and len(songs) > 1:
            # (while the library is still loading, they'd all be from its start)
            loading = self.scanning and len(self.library) < len(self._startup_known or ())
            waiting = set(self.up_next)     # (those are played first, and then aren't chosen anymore)
            return [p for p in self._shuffled(1 if loading else count) if p not in waiting], "shuffle"
        start = self._current_pos(songs) + 1
        found = []
        for i in range(start, start + len(songs) if self.repeat.get() != "off" else len(songs)):
            if len(found) >= count:
                break
            path = songs[i % len(songs)]
            if path not in self._broken:
                found.append(path)
        return found, ""

    def _refresh_playlist_nav(self):
        self.nav_pl.delete(0, "end")
        self._pl_rows = self.pl_folders.rows(self.playlists, self.smart)
        for kind, value, depth in self._pl_rows:
            indent = "     " * depth
            if kind == "folder":
                folder = self.pl_folders.get(value)
                count = self.pl_folders.count(value, self.playlists, self.smart)
                self.nav_pl.insert("end", f"{indent}  {'▾' if folder['open'] else '▸'}   {folder['name']}"
                                          + ("" if folder["open"] or not count else f"   ·  {count}"))
            else:
                self.nav_pl.insert("end", f"{indent}  {'♪' if kind == 'list' else '✦'}   {value}")
        # One empty line at the end, to drop songs on for a new playlist.
        self.nav_pl.configure(height=len(self._pl_rows) + 1)
        if self.playlists or self.pl_folders.folders:
            self.nav_hint.pack_forget()
        else:
            self.nav_hint.pack(anchor="w", before=self.nav_pl)
        self._select_nav()

    def _on_playlist_select(self, event):
        sel = self.nav_pl.curselection()
        if sel and sel[0] < len(self._pl_rows):
            kind, value, _ = self._pl_rows[sel[0]]
            self.show_view(value if kind == "list" else (kind, value))

    # ----------------------------------------------------------- playlists
    def new_playlist(self, songs=None, suggested=None):
        """Ask for a name and create a playlist (optionally with some songs)."""
        name = self._ask_unique_name("New playlist", "Name of the new playlist:",
                                     suggested or f"Playlist {len(self.playlists) + 1}")
        if name is None:
            return None
        self.playlists[name] = []
        self._refresh_playlist_nav()
        if songs:
            self.add_to_playlist(name, songs)
        else:
            self.show_view(name)
        self._save_state()
        return name

    def _new_playlist_menu(self):
        """＋ New: a new playlist, one from a file, or all of them saved as files."""
        menu = tk.Menu(self.root, tearoff=False)
        menu.add_command(label="New playlist", command=self.new_playlist)
        menu.add_command(label="New smart playlist…", command=self.new_smart)
        menu.add_command(label="Import playlist file…   (.m3u, .m3u8)", command=self.import_playlist_files)
        menu.add_separator()
        menu.add_command(label="Save all playlists as files…", command=self.save_all_playlist_files,
                         state="normal" if self.playlists else "disabled")
        menu.add_command(label="Copy to a USB stick or phone…", command=self.open_copy)
        button = self.new_pl_btn
        menu.tk_popup(button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())

    def unique_playlist_name(self, name):
        """The name, or "Name (2)", "Name (3)", … when it's taken."""
        if name not in self.playlists:
            return name
        n = 2
        while f"{name} ({n})" in self.playlists:
            n += 1
        return f"{name} ({n})"

    # Own smart playlists ---------------------------------------------------
    def _smart_loaded(self):
        self._smart_job = None
        if is_smart(self.view) and self.view != self.queue_src and not self.drag.active:
            self._history_lists.pop(self.view, None)
            self._rebuild_in_place()

    def _smart_views(self):
        return tuple(("smart", name) for name in self.smart)

    def _mood_views(self):
        return tuple(("mood", name) for name in self.moods.names)

    def _smart_context(self):
        return smartlists.Context(
            self.meta, self.history.plays, self.history.last_heard, self.added.get,
            lambda p: p in self.favourites, self.playlists, lambda p: self._artist_names_of(p),
            self.plugins.rule_fields(), album_by=self._album_by, moods=lambda p: self.moods.of(p, self.meta))

    def _album_by(self, path):
        """Who a song's album is by, in small letters, to sort albums; None without an album."""
        album = self.track_album.get(path)
        return album[1] if is_album(album) else None

    def _artist_names_of(self, path):
        return split_names((self.meta.get(path) or {}).get("artist") or "")

    def _smart_songs(self, name, spec=None):
        spec = self.smart[name] if spec is None else spec
        picked = list(spec.get("picked", ()))
        songs = smartlists.songs(spec, self.library, self._smart_context())
        if spec is self.smart.get(name) and spec.get("picked", []) != picked:
            self.root.after_idle(self._save_state)      # (not in the middle of filling a list)
        return songs

    def _smart_stat(self, view):
        spec = self.smart.get(view[1])
        return smartlists.stat_kind(spec) if spec else None

    def _check_playlists_for_smart(self):
        """Smart playlists that look at playlists are put together again when those change."""
        if not any(r["field"] == "playlist" for spec in self.smart.values() for r in spec["rules"]):
            return
        seen = tuple((name, len(songs), songs[-1] if songs else None) for name, songs in self.playlists.items())
        if seen != self._playlists_seen:
            first = self._playlists_seen is None
            self._playlists_seen = seen
            if not first:
                self._lists_changed()

    def _taken_names(self):
        return set(self.playlists) | set(self.smart)

    def new_smart(self):
        answer = SmartEditor(self, count=self._smart_preview, taken=self._taken_names(),
                             plugin_fields=self.plugins.rule_fields()).ask()
        if answer is None:
            return None
        name, spec = answer
        self.smart[name] = spec
        self._refresh_smart_nav()
        self.show_view(("smart", name))
        self._save_state()
        return name

    def _smart_preview(self, spec):
        loose = dict(spec, limit=dict(spec["limit"], on=False))
        loose.pop("picked", None)
        context = self._smart_context()
        matching = len(smartlists.songs(loose, self.library, context))
        if not spec["limit"]["on"]:
            return matching, matching
        trial = dict(spec)
        return matching, len(smartlists.songs(trial, self.library, context))

    def edit_smart(self, name):
        if name not in self.smart:
            return
        answer = SmartEditor(self, name, self.smart[name], count=self._smart_preview, taken=self._taken_names(),
                             plugin_fields=self.plugins.rule_fields()).ask()
        if answer is None:
            return
        new, spec = answer
        old = self.smart[name]
        if old.get("picked") and spec["rules"] == old["rules"] and spec["match"] == old["match"]:
            spec["picked"] = old["picked"]      # same rules: the songs picked at random stay
        else:
            spec.pop("picked", None)
        self.smart = {(new if k == name else k): (spec if k == name else v) for k, v in self.smart.items()}
        self._renamed_smart(name, new)
        self._history_lists.pop(("smart", name), None)
        self._history_lists.pop(("smart", new), None)
        self._refresh_smart_nav()
        if self.view in (("smart", name), ("smart", new)):
            self.view = ("smart", new)
            self._rebuild_rows()
        self._save_state()

    def _renamed_smart(self, name, new):
        if name == new:
            return
        if self.view == ("smart", name):
            self.view = ("smart", new)
        if self.queue_src == ("smart", name):
            self.queue_src = ("smart", new)
            if ("smart", name) in self._history_lists:
                self._history_lists[("smart", new)] = self._history_lists.pop(("smart", name))
            self._update_now_playing()
        self._sorts[("smart", new)] = self._sorts.pop(("smart", name), (None, False))
        self.pl_folders.renamed(FOLDER_SMART + name, FOLDER_SMART + new)
        self._refresh_playlist_nav()

    def rename_smart(self, name):
        while True:
            new = ask_name(self.root, "Rename smart playlist", "New name:", name)
            if new is None or new == name:
                return
            if new not in self._taken_names():
                break
            messagebox.showinfo("Rename smart playlist", f"There's already a playlist called “{new}”.")
        self.smart = {(new if k == name else k): v for k, v in self.smart.items()}
        self._renamed_smart(name, new)
        self._refresh_smart_nav()
        if self.view == ("smart", new):
            self._update_view_header()
        self._save_state()

    def delete_smart(self, name):
        if not messagebox.askyesno("Delete smart playlist", f"Delete the smart playlist “{name}”?\n\n"
                                   "The songs stay in All music."):
            return
        view = ("smart", name)
        del self.smart[name]
        self.pl_folders.gone(FOLDER_SMART + name)
        self._refresh_playlist_nav()
        self._sorts.pop(view, None)
        if self.queue_src == view:      # keep playing, carry on from the library
            self.queue_src = LIBRARY
            self._update_now_playing()
        self._history_lists.pop(view, None)
        self._refresh_smart_nav()
        if self.view == view:
            self.show_view(LIBRARY)
        self._save_state()

    def copy_smart(self, name):
        """A normal playlist with the songs the smart playlist has right now."""
        songs = self._list_songs(("smart", name))
        new = name
        n = 2
        while new in self._taken_names():
            new, n = f"{name} ({n})", n + 1
        self.playlists[new] = list(songs)
        self._refresh_playlist_nav()
        self.show_view(new)
        self._flash(f"Copied {plural(len(songs))} into “{new}”")
        self._save_state()

    def _own_smart_menu(self, name, event):
        view = ("smart", name)
        menu = tk.Menu(self.root, tearoff=False)
        menu.add_command(label="Play", command=lambda: self._play_list(view))
        menu.add_command(label="Play random song", command=lambda: self.play_random(view))
        self._add_queue_items(menu, self._list_songs(view))
        menu.add_separator()
        menu.add_command(label="Edit rules…", command=lambda: self.edit_smart(name))
        menu.add_command(label="Rename…", command=lambda: self.rename_smart(name))
        menu.add_command(label="Copy as a normal playlist", command=lambda: self.copy_smart(name))
        menu.add_command(label="Save as playlist file…",
                         command=lambda: self.save_playlist_file(name, self._list_songs(view)))
        menu.add_command(label="Copy to a USB stick or phone…", command=lambda: self.open_copy(["smart:" + name]))
        menu.add_separator()
        self._move_menu(menu, FOLDER_SMART + name)
        menu.add_separator()
        menu.add_command(label="Delete", command=lambda: self.delete_smart(name))
        menu.tk_popup(event.x_root, event.y_root)

    # Playlist files (.m3u, .m3u8) ------------------------------------------
    def import_playlist_files(self, paths=None, into=None):
        """Each file becomes a playlist (into: its songs are added to that playlist), after a check."""
        if paths is None:
            paths = filedialog.askopenfilenames(
                title="Import playlist files", parent=self.root, initialdir=self.pl_files.get("folder") or None,
                filetypes=[("Playlist files", "*.m3u8 *.m3u"), ("All files", "*.*")])
            if not paths:
                return
            self.pl_files["folder"] = os.path.dirname(paths[0])
            self._save_state()
        for path in map(os.path.normpath, paths):
            if self._closed:
                return
            self._import_playlist_file(path, into if into in self.playlists else None)

    def _import_playlist_file(self, path, into):
        self.root.configure(cursor="watch")
        self.root.update_idletasks()
        try:
            imported = playlistfile.Imported(path, self.meta, self._can_play)
        except OSError as error:
            messagebox.showerror("Import playlist file", f"“{os.path.basename(path)}” can't be read.\n\n{error}",
                                 parent=self.root)
            return
        finally:
            self.root.configure(cursor="")
        how = ImportCheck(self, imported, into).ask()
        if how is None:
            return
        name = into
        if name is None:
            name = imported.name
            if name in self.playlists and how == KEEP:
                name = self.unique_playlist_name(name)
            if name not in self.playlists or how == REPLACE:
                self.playlists[name] = []
                if self.view == name:
                    self._rebuild_rows()
            self._refresh_playlist_nav()
            self._save_state()
            self.show_view(name)
        self.take_files("playlist", name, imported.songs)

    @staticmethod
    def _can_play(path):
        return os.path.splitext(path)[1].lower() in SUPPORTED_EXTENSIONS

    def _ask_save_choices(self, heading, sub, button):
        choices = SaveChoice(self, heading, sub, button, relative=self.pl_files.get("relative", False),
                             info=self.pl_files.get("info", True)).ask()
        if choices is not None:
            self.pl_files["relative"], self.pl_files["info"] = choices
            self._save_state()
        return choices

    def save_playlist_file(self, name, songs=None):
        songs = list(self.playlists.get(name, ()) if songs is None else songs)
        choices = self._ask_save_choices(f"Save “{name}” as a file", f"{plural(len(songs))} · then you choose where",
                                         "Save…")
        if choices is None:
            return
        path = filedialog.asksaveasfilename(
            title="Save as playlist file", parent=self.root, initialdir=self.pl_files.get("folder") or None,
            initialfile=playlistfile.file_name(name) + ".m3u8", defaultextension=".m3u8",
            filetypes=[("Playlist files", "*.m3u8"), ("Old playlist files", "*.m3u")])
        if not path:
            return
        path = os.path.normpath(path)
        self.pl_files["folder"] = os.path.dirname(path)
        self._save_state()
        try:
            playlistfile.write(path, songs, self.meta, *choices)
        except OSError as error:
            messagebox.showerror("Save as playlist file", f"“{os.path.basename(path)}” can't be saved.\n\n{error}",
                                 parent=self.root)
            return
        self._flash(f"Saved “{name}” as {os.path.basename(path)}")

    def save_all_playlist_files(self):
        if not self.playlists:
            return
        n = len(self.playlists)
        choices = self._ask_save_choices(
            f"Save all {n:,} playlists as files" if n > 1 else "Save the playlist as a file",
            "One file each, named after the playlist · then you choose the folder", "Choose folder…")
        if choices is None:
            return
        folder = filedialog.askdirectory(title="Save the playlists in", parent=self.root,
                                         initialdir=self.pl_files.get("folder") or None, mustexist=True)
        if not folder:
            return
        folder = os.path.normpath(folder)
        self.pl_files["folder"] = folder
        self._save_state()
        files, taken = {}, set()
        for name in self.playlists:
            base = playlistfile.file_name(name)
            file, i = base, 2
            while file.casefold() in taken:
                file, i = f"{base} ({i})", i + 1
            taken.add(file.casefold())
            files[name] = os.path.join(folder, file + ".m3u8")
        there = [p for p in files.values() if os.path.exists(p)]
        if there and not messagebox.askyesno(
                "Save all playlists as files",
                (f"“{os.path.basename(there[0])}” is" if len(there) == 1 else f"{len(there):,} of the files are")
                + f" in that folder already. Replace {'it' if len(there) == 1 else 'them'}?", parent=self.root):
            return
        failed = []
        for name, path in files.items():
            try:
                playlistfile.write(path, self.playlists[name], self.meta, *choices)
            except OSError:
                failed.append(os.path.basename(path))
        if failed:
            messagebox.showerror("Save all playlists as files", "These couldn't be saved:\n\n" + "\n".join(failed),
                                 parent=self.root)
        saved = len(files) - len(failed)
        if saved:
            self._flash(f"Saved {plural(saved, 'playlist')} in {os.path.basename(folder) or folder}")

    def _ask_unique_name(self, title, prompt, initial, current=None):
        while True:
            name = ask_name(self.root, title, prompt, initial)
            if name is None or name == current or name not in self.playlists:
                return name
            messagebox.showinfo(title, f"There's already a playlist called “{name}”.")
            initial = name

    def add_to_playlist(self, name, songs):
        tracks = self.playlists[name]
        present = set(tracks)
        new = [p for p in songs if p not in present]
        tracks.extend(new)
        if new:
            self._flash(f"Added {plural(len(new))} to “{name}”")
        else:
            self._flash(f"Already in “{name}”")
        if self.view == name:
            self._rebuild_rows()
        self._save_state()

    def rename_playlist(self, name):
        new = self._ask_unique_name("Rename playlist", "New name:", name, current=name)
        if not new or new == name:
            return
        self.playlists = {(new if k == name else k): v for k, v in self.playlists.items()}
        self.pl_folders.renamed(FOLDER_LIST + name, FOLDER_LIST + new)
        for spec in self.smart.values():        # "In a playlist" rules follow the new name
            for rule in spec["rules"]:
                if rule["field"] == "playlist" and rule["value"] == name:
                    rule["value"] = new
        if self.smart_bar.frame.winfo_ismapped() and is_smart(self.view):
            self.smart_bar.show(self.smart[self.view[1]])
        if self.view == name:
            self.view = new
            self._update_view_header()
        if self.queue_src == name:
            self.queue_src = new
            self._update_now_playing()
        self._sorts[new] = self._sorts.pop(name, (None, False))
        self._refresh_playlist_nav()
        self._save_state()

    def delete_playlist(self, name):
        if not messagebox.askyesno("Delete playlist",
                                   f"Delete the playlist “{name}”?\n\n"
                                   "The songs stay in All music."):
            return
        del self.playlists[name]
        self.pl_folders.gone(FOLDER_LIST + name)
        self._sorts.pop(name, None)
        if self.queue_src == name:  # keep playing, carry on from the library
            self.queue_src = LIBRARY
            self._update_now_playing()
        self._refresh_playlist_nav()
        if self.view == name:
            self.show_view(LIBRARY)
        self._save_state()

    def play_playlist(self, name):
        songs = self._view_paths(name)
        if not songs:
            self._flash(f"“{name}” is empty")
            return
        start = random.choice(songs) if self.shuffle.get() else songs[0]
        self.play_path(start, name)

    def play_random(self, view):
        """Play a random song from a list (in the Albums grid: a random album).
        Next/previous then carry on inside that list."""
        if view == STATS:
            view = LIBRARY
        if view == MOODS:
            names = [n for n, count in self.moods.counts(self.library, self.meta).items() if count]
            if names:
                self.play_mood(random.choice(names))
            else:
                self._flash("No songs with a mood yet")
            return
        if view == ALBUMS:
            # (what's found while searching; the same grid also shows the albums of a series)
            albums = self.view == ALBUMS and [a["key"] for a in self.album_grid.albums] or self._all_albums()
            if albums:
                self.play_album(random.choice(albums))
            else:
                self._flash("No albums yet")
            return
        if view == ARTISTS:
            artists = [a["key"] for a in self.artist_grid.albums] or list(self.artist_rows)
            if artists:
                self.play_artist(random.choice(artists), shuffle=True)
            else:
                self._flash("No artists yet")
            return
        if view == SERIES:
            series = self.view == SERIES and [a["key"] for a in self.series_grid.albums] or \
                [("series", sid) for sid in self._series_albums()]
            if series:
                self.play_series(random.choice(series), shuffle=True)
            else:
                self._flash("No series yet")
            return
        songs = self._view_paths(view)
        if not songs:
            self._flash("Nothing to play here yet" if view is LIBRARY
                        else f"“{self._view_name(view)}” is empty")
            return
        choices = [p for p in songs if p != self.player.current] or songs
        if view == QUEUE:
            if self.view != QUEUE:
                self.show_view(QUEUE)
            self._play_from_view(random.choice(choices))
        else:
            self.play_path(random.choice(choices), view)

    def _pl_row_at(self, y):
        """(index, (kind, value, depth)) of the line in the sidebar's playlists at this height, or (None, None)."""
        i = self.nav_pl.nearest(y)
        if i < 0 or i >= len(self._pl_rows):
            return None, None
        bbox = self.nav_pl.bbox(i)
        if not bbox or not (bbox[1] <= y <= bbox[1] + bbox[3]):
            return None, None  # the empty space below the list
        return i, self._pl_rows[i]

    def _playlist_at(self, y):
        """The (normal) playlist at this height, or None."""
        _, row = self._pl_row_at(y)
        return row[1] if row is not None and row[0] == "list" else None

    def pl_row_index(self, name):
        return next((n for n, row in enumerate(self._pl_rows) if row[:2] == ("list", name)), None)

    def _play_playlist_at(self, y):
        name = self._playlist_at(y)
        if name:
            self.play_playlist(name)

    def _on_playlist_double(self, event):
        _, row = self._pl_row_at(event.y)
        if row is None or row[0] == "folder":
            return "break"                  # (a folder opens and folds with its ▸ / ▾)
        if row[0] == "list":
            self.play_playlist(row[1])
        else:
            self._play_list(("smart", row[1]))

    # Folders of playlists ----------------------------------------------------
    def _pl_folder_songs(self, fid):
        """All songs of the playlists in a folder (and its folders); a song in two of them once."""
        seen, songs = set(), []
        for key in self.pl_folders.keys_in(fid, self.playlists, self.smart):
            view = key[len(FOLDER_LIST):] if key.startswith(FOLDER_LIST) else ("smart", key[len(FOLDER_SMART):])
            for path in self._view_paths(view):
                if path not in seen:
                    seen.add(path)
                    songs.append(path)
        return songs

    def _arrow_end(self, depth):
        """Where a folder's ▸ / ▾ ends in the sidebar (pixels from the left of its list)."""
        import tkinter.font as tkfont
        return tkfont.Font(root=self.root, name=fonts.LIST, exists=True).measure("     " * depth + "  ▸  ") + 6

    def _pl_press(self, event):
        index, row = self._pl_row_at(event.y)
        self._pl_drag = None
        if row is None:
            return None
        if row[0] == "folder" and event.x <= self._arrow_end(row[2]):
            self.toggle_folder(row[1])
            return "break"
        self._pl_drag = {"row": row, "y": event.y, "moved": False}
        return None

    def _pl_motion(self, event):
        drag = self._pl_drag
        if drag is None:
            return "break"
        if not drag["moved"] and abs(event.y - drag["y"]) < 6:
            return "break"
        drag["moved"] = True
        self.nav_pl.configure(cursor="fleur")
        index, row = self._pl_row_at(event.y)
        self.nav_pl.selection_clear(0, "end")
        if row is not None and row != drag["row"]:
            self.nav_pl.selection_set(index)            # where it goes
        return "break"

    def _pl_release(self, event):
        drag, self._pl_drag = self._pl_drag, None
        if drag is None or not drag["moved"]:
            return None
        self.nav_pl.configure(cursor="")
        _, row = self._pl_row_at(event.y)
        kind, value, _ = drag["row"]
        if row is None:                                 # under the list: out of any folder
            target = ""
        elif row[0] == "folder":
            target = row[1]
        else:                                           # on a playlist: next to it, in its folder
            target = self.pl_folders.of.get((FOLDER_LIST if row[0] == "list" else FOLDER_SMART) + row[1], "")
            if kind == row[0] and kind in ("list", "smart") and value != row[1]:
                self._put_before(kind, value, row[1])
        if kind == "folder":
            if target != value and not self.pl_folders.move_folder(value, target):
                self._flash("A folder can't go into itself")
        else:
            self.pl_folders.move((FOLDER_LIST if kind == "list" else FOLDER_SMART) + value, target)
        self._folders_changed()
        return "break"

    def _put_before(self, kind, name, before):
        """Change the order: this playlist right before that one."""
        lists = self.playlists if kind == "list" else self.smart
        if name not in lists or before not in lists:
            return
        moving = lists.pop(name)
        order = {}
        for key, value in lists.items():
            if key == before:
                order[name] = moving
            order[key] = value
        if kind == "list":
            self.playlists = order
        else:
            self.smart = order

    def _folders_changed(self):
        self._refresh_smart_nav()
        self._refresh_playlist_nav()
        if is_folder(self.view):
            if self.pl_folders.get(self.view[1]) is None:
                self.show_view(LIBRARY)
            else:
                self._rebuild_in_place()
                self._update_view_header()
        self._save_state()

    def toggle_folder(self, fid, open_=None):
        self.pl_folders.toggle(fid, open_)
        self._folders_changed()

    def new_folder(self, parent="", put=None):
        """Ask for a name; put: a key ("list:Name") that goes in it."""
        name = ask_name(self.root, "New folder", "Name of the new folder:", "New folder")
        if not name:
            return None
        fid = self.pl_folders.add(name.strip(), parent)
        if put:
            self.pl_folders.move(put, fid)
        self._folders_changed()
        return fid

    def rename_folder(self, fid):
        folder = self.pl_folders.get(fid)
        name = folder and ask_name(self.root, "Rename folder", "New name:", folder["name"])
        if name and name.strip():
            self.pl_folders.rename(fid, name.strip())
            self._folders_changed()

    def remove_pl_folder(self, fid):
        folder = self.pl_folders.get(fid)
        if folder is None or not messagebox.askyesno(
                "Remove folder", f"Remove the folder “{folder['name']}”?\n\nIts playlists stay: they move up a step."):
            return
        self.pl_folders.remove(fid)
        if self.queue_src == ("folder", fid):
            self.queue_src = LIBRARY
            self._update_now_playing()
        self._folders_changed()

    def fold_others(self, fid):
        keep = set()
        folder = self.pl_folders.get(fid)
        while folder is not None:
            keep.add(folder["id"])
            folder = self.pl_folders.get(folder["parent"])
        for one in self.pl_folders.folders:
            one["open"] = one["id"] in keep
        self._folders_changed()

    def _move_menu(self, menu, key):
        """“Move to folder ▸” for a playlist (key "list:Name" or "smart:Name")."""
        sub = tk.Menu(menu, tearoff=False)
        now = self.pl_folders.of.get(key, "")
        for fid, path in self.pl_folders.all_paths():
            sub.add_command(label=("✓  " if fid == now else "     ") + path,
                            command=lambda fid=fid: (self.pl_folders.move(key, fid), self._folders_changed()))
        if self.pl_folders.folders:
            sub.add_separator()
        sub.add_command(label="Out of any folder", state="normal" if now else "disabled",
                        command=lambda: (self.pl_folders.move(key, ""), self._folders_changed()))
        sub.add_command(label="New folder…", command=lambda: self.new_folder(put=key))
        menu.add_cascade(label="Move to folder", menu=sub)

    def _folder_menu(self, fid, event):
        view = ("folder", fid)
        menu = tk.Menu(self.root, tearoff=False)
        menu.add_command(label="Play the whole folder", command=lambda: self._play_list(view))
        menu.add_command(label="Shuffle the whole folder", command=lambda: self.play_random(view))
        self._add_queue_items(menu, self._pl_folder_songs(fid))
        menu.add_separator()
        menu.add_command(label="New playlist in here", command=lambda: self._new_playlist_in(fid))
        menu.add_command(label="New folder in here", command=lambda: self.new_folder(fid))
        menu.add_separator()
        menu.add_command(label="Rename…", command=lambda: self.rename_folder(fid))
        menu.add_command(label="Fold all others", command=lambda: self.fold_others(fid))
        menu.add_separator()
        menu.add_command(label="Remove folder… (keeps the playlists)", command=lambda: self.remove_pl_folder(fid))
        menu.tk_popup(event.x_root, event.y_root)

    def _new_playlist_in(self, fid):
        name = self.new_playlist()
        if name:
            self.pl_folders.move(FOLDER_LIST + name, fid)
            self.pl_folders.toggle(fid, True)
            self._folders_changed()

    def _on_playlist_right_click(self, event):
        _, row = self._pl_row_at(event.y)
        if row is not None and row[0] == "folder":
            return self._folder_menu(row[1], event)
        if row is not None and row[0] == "smart":
            return self._own_smart_menu(row[1], event)
        name = self._playlist_at(event.y)
        menu = tk.Menu(self.root, tearoff=False)
        if name:
            menu.add_command(label="Play", command=lambda: self.play_playlist(name))
            menu.add_command(label="Play random song", command=lambda: self.play_random(name))
            self._add_queue_items(menu, self._list_songs(name))
            menu.add_separator()
            menu.add_command(label="Rename…", command=lambda: self.rename_playlist(name))
            menu.add_command(label="Save as playlist file…", command=lambda: self.save_playlist_file(name))
            menu.add_command(label="Copy to a USB stick or phone…", command=lambda: self.open_copy(["list:" + name]))
            menu.add_command(label="Clear…", command=lambda: self.clear_playlist(name))
            menu.add_command(label="Delete", command=lambda: self.delete_playlist(name))
            menu.add_separator()
            self._move_menu(menu, FOLDER_LIST + name)
            menu.add_separator()
        menu.add_command(label="New playlist…", command=self.new_playlist)
        menu.add_command(label="New folder…", command=self.new_folder)
        menu.tk_popup(event.x_root, event.y_root)

    def _on_library_right_click(self, event):
        """Right-click on All music / Albums / Up next in the sidebar."""
        i = self.nav_lib.nearest(event.y)
        menu = tk.Menu(self.root, tearoff=False)
        if NAV_VIEWS[i] == STATS:
            return
        if NAV_VIEWS[i] == MOODS:
            menu.add_command(label="Play a random mood", command=lambda: self.play_random(MOODS))
            menu.add_command(label="Edit moods…", command=self.edit_moods)
            menu.tk_popup(event.x_root, event.y_root)
            return
        if i == QUEUE_NAV_INDEX:
            state = "normal" if self.up_next else "disabled"
            menu.add_command(label="Shuffle Up next", command=self.shuffle_queue,
                             state="normal" if len(self._view_paths(QUEUE)) > 1 else "disabled")
            menu.add_command(label="Save Up next as a playlist…", command=self.save_queue, state=state)
            menu.add_command(label="Clear Up next", command=self.clear_queue, state=state)
        else:
            view = NAV_VIEWS[i]
            what = {ALBUMS: "album", ARTISTS: "artist", SERIES: "series"}.get(view, "song")
            menu.add_command(label=f"Play random {what}", command=lambda: self.play_random(view))
            if view == FAVOURITES:
                self._add_queue_items(menu, self._list_songs(view))
            if view is LIBRARY:
                menu.add_command(label="Find duplicates…", command=self.open_duplicates)
                menu.add_command(label="Library check-up…", command=self.open_checkup)
                menu.add_command(label="Find better versions…", command=self.open_better)
                menu.add_command(label="Tidy up folders…", command=self.open_tidy,
                                 state="normal" if self.own_music_folders() else "disabled")
                menu.add_command(label="Copy to a USB stick or phone…", command=self.open_copy)
            if view == FAVOURITES:
                menu.add_command(label="Copy to a USB stick or phone…", command=lambda: self.open_copy(["favourites"]))
            if view == SERIES:
                menu.add_command(label="New series…", command=self.new_series)
                hidden = self.series.hidden()
                if hidden:
                    again = tk.Menu(menu, tearoff=False)
                    for sid, name in sorted(hidden.items(), key=lambda item: normalise(item[1])):
                        again.add_command(label=name, command=lambda s=sid: self.show_series_again(s))
                    menu.add_cascade(label="Show again", menu=again)
        menu.add_separator()
        menu.add_command(label="Settings…", command=self.open_settings)
        menu.tk_popup(event.x_root, event.y_root)

    def _on_smart_right_click(self, event):
        own = self._smart_at(event.y)
        if own is not None:
            return self._own_smart_menu(own, event)
        view = SMART_VIEWS[min(self.nav_smart.nearest(event.y), len(SMART_VIEWS) - 1)]
        menu = tk.Menu(self.root, tearoff=False)
        menu.add_command(label="Play", command=lambda: self._play_list(view))
        menu.add_command(label="Play random song", command=lambda: self.play_random(view))
        self._add_queue_items(menu, self._list_songs(view))
        if view in HISTORY_VIEWS:
            menu.add_separator()
            menu.add_command(label="Clear listening history…", command=self.clear_history,
                             state="normal" if self.history.songs else "disabled")
        menu.add_separator()
        menu.add_command(label="Settings…", command=self.open_settings)
        menu.tk_popup(event.x_root, event.y_root)

    def _play_list(self, view):
        """Play a list from its first song (shuffle on: a random one)."""
        if view != self.queue_src:
            self._history_lists.pop(view, None)   # as it is right now
        songs = self._view_paths(view)
        if not songs:
            self._flash(f"{self._view_name(view)} is empty")
            return
        self.play_path(random.choice(songs) if self.shuffle.get() else songs[0], view)

    def _on_song_right_click(self, event):
        row = self.tree.identify_row(event.y)
        if not row:
            return
        if row not in self.tree.selection():
            self.tree.selection_set(row)
            self.tree.focus(row)
        songs = self._selected_paths()
        n = len(songs)

        menu = tk.Menu(self.root, tearoff=False)
        menu.add_command(label="Play", command=lambda: self.play_selected())
        if self.view == QUEUE:
            menu.add_command(label="Move to the top", command=lambda: self.play_next(songs))
        else:
            self._add_queue_items(menu, songs)
        menu.add_separator()
        menu.add_cascade(label=f"Add {'song' if n == 1 else plural(n)} to playlist",
                         menu=self._playlist_submenu(menu, songs))
        menu.add_cascade(label="Mood", menu=mood_menu(menu, self, songs))
        key = self.track_album.get(songs[0])
        if n == 1 and is_album(key) and self.view != key:
            menu.add_command(label="Go to album", command=lambda: self.show_view(key))
        if n == 1:
            for artist in sorted(self.track_artists.get(songs[0], ())):
                if artist != self.view and artist != UNKNOWN_ARTIST:
                    menu.add_command(label=f"Go to artist “{self._artist_name(artist)}”",
                                     command=lambda a=artist: self.show_view(a))
        menu.add_command(label="Show in Explorer", command=lambda: self.show_in_explorer(songs[0]))

        menu.add_separator()
        if all(p in self.favourites for p in songs):
            menu.add_command(label="Remove from Favourites", command=lambda: self.remove_favourites(songs),
                             accelerator="Ctrl+L")
        else:
            menu.add_command(label="Add to Favourites", command=lambda: self.add_favourites(songs),
                             accelerator="Ctrl+L")
        menu.add_command(label="Edit song info…" if n == 1 else f"Edit info of {plural(n)}…",
                         command=lambda: self.edit_songs(songs), accelerator="Ctrl+I")
        menu.add_command(label="Rename file…" if n == 1 else f"Rename {plural(n, 'file')}…",
                         command=lambda: self.rename_songs(songs), accelerator="Ctrl+R")
        menu.add_command(label="Copy to a USB stick or phone…", command=lambda: self.open_copy(songs=songs))
        if n == 1 and not is_steam(songs[0]):
            menu.add_command(label="Find a better version…", command=lambda: self.open_better(songs[0]))
        if n == 1:
            menu.add_command(label="The loop…", command=lambda: self.open_loop_editor(songs[0]))
            if (self.loops.get(songs[0]) or {}).get("how") == "nothing":
                menu.add_command(label="Listen again for a loop", command=lambda: self.listen_again(songs[0]))
        menu.add_command(label="Trim…", command=lambda: self.open_trim(songs))
        menu.add_separator()
        if self.view == QUEUE:
            menu.add_command(label="Remove from Up next", command=self.remove_selected)
            menu.add_command(label="Clear Up next", command=self.clear_queue)
        elif isinstance(self.view, str):
            menu.add_command(label=f"Remove from “{self.view}”", command=self.remove_selected)
        elif self.view in HISTORY_VIEWS:
            menu.add_command(label="Remove from listening history", command=self.remove_selected)
        elif self.view in (FAVOURITES, FORGOTTEN):
            menu.add_command(label="Remove from Favourites", command=self.remove_selected)
        elif is_mood(self.view):
            menu.add_command(label=f"Remove from “{self.view[1]}”", command=self.remove_selected)
        else:
            menu.add_command(label="Remove from All music", command=self.remove_selected)
        self._add_split_items(menu, songs)
        self._add_plugin_items(menu, songs)
        menu.tk_popup(event.x_root, event.y_root)

    def _add_plugin_items(self, menu, songs, kind="songs", name=""):
        items = [] if kind == "artist" else self.plugins.song_menu_items(songs, kind == "album")
        menus = self.plugins.song_menus(songs, kind, name)
        if items or menus:
            menu.add_separator()
        for info, label, callback in items:
            menu.add_command(label=label, command=lambda i=info, cb=callback, s=list(songs):
                             self.plugins.guard(i, cb, s))
        menu.ticks = []                        # (Tk forgets a tick if nothing keeps its variable)
        for info, label, entries in menus:
            inside = tk.Menu(menu, tearoff=False, selectcolor=ACCENT)
            for text, ticked, callback in entries:
                menu.ticks.append(tk.BooleanVar(self.root, bool(ticked)))
                inside.add_checkbutton(label=text, variable=menu.ticks[-1],
                                       command=lambda i=info, cb=callback: self.plugins.guard(i, cb))
            menu.add_cascade(label=label, menu=inside)

    def _playlist_submenu(self, parent, songs):
        add_menu = tk.Menu(parent, tearoff=False)
        add_menu.add_command(label="＋ New playlist…", command=lambda: self.new_playlist(songs))
        if self.playlists:
            add_menu.add_separator()
        for name in self.playlists:
            if name == self.view:
                continue  # already looking at this playlist
            add_menu.add_command(label=name, command=lambda nm=name: self.add_to_playlist(nm, songs))
        return add_menu

    # ------------------------------------------------------------- library
    def open_settings(self, page=None):
        """Open Settings (on `page`: "library", "playback", "history", "controls", or "plugin/<id>/<page>")."""
        if self.settings_window is not None:
            self.settings_window.lift(page)
        else:
            self.settings_window = SettingsWindow(self, (BG, PANEL, FG, MUTED, TRACK_BG, ACCENT), page)

    def _refresh_settings(self):
        if self.settings_window is not None:
            self.settings_window.refresh()

    def add_files(self, parent=None):
        patterns = " ".join(f"*{ext}" for ext in sorted(SUPPORTED_EXTENSIONS))
        paths = filedialog.askopenfilenames(
            title="Add music files", parent=parent or self.root,
            filetypes=[("Audio files", patterns), ("All files", "*.*")],
        )
        if paths:
            paths = [os.path.normpath(p) for p in paths]
            self._bring_back(paths)
            self.scan(iter(paths))

    # Files and folders dropped on the window -------------------------------
    @staticmethod
    def _can_drop(path):
        """(Called in the middle of Tk's work: don't touch the window here.)"""
        ext = os.path.splitext(path)[1].lower()
        return ext in SUPPORTED_EXTENSIONS or ext in playlistfile.EXTENSIONS or os.path.isdir(path)

    @staticmethod
    def songs_in(paths):
        """The music files among dropped files and folders, in order. Reads folders: use a thread."""
        songs = []
        for path in paths:
            songs += iter_audio_files(path) if os.path.isdir(path) else [path]
        return [p for p in dict.fromkeys(map(os.path.normpath, songs)) if not is_mac_leftover(p)]

    def add_dropped(self, folders, files):
        """Dropped on All music: folders become music folders, like with Settings › Library › Add."""
        for folder in folders:
            if not any(is_inside(folder, f) for f in self.folders):
                self.folders.append(folder)
            self.scan(self._folder_songs(folder))
        if files:
            self._bring_back(files)
            self.scan(iter(files))
        self._save_state()
        self._refresh_settings()

    def take_files(self, kind, name, songs):
        """Dropped on a playlist, Up next or Favourites: add them there, once they're in the library."""
        songs = list(dict.fromkeys(map(self.doubles.best, songs)))
        self._bring_back(songs)
        new = [p for p in songs if p not in self._known]
        if not songs:
            self._flash("There's no music in there")
        elif new:
            self._after_scan.append((kind, name, songs))
            self.scan(iter(new))
        else:
            self._place_songs(kind, name, songs)

    def _bring_back(self, paths):
        """Songs added by hand are no longer "removed from the library"."""
        if self.excluded & set(paths):
            self.excluded.difference_update(paths)
            self._save_excluded()

    def _place_songs(self, kind, name, songs):
        songs = [p for p in dict.fromkeys(map(self.doubles.best, songs)) if p in self.meta]      # (files that can't be read stay out)
        if not songs:
            self._flash("These files can't be played")
        elif kind == "queue":
            self.add_to_queue(songs)
        elif kind == "favourite":
            self.add_favourites(songs)
        elif name in self.playlists:
            self.add_to_playlist(name, songs)

    def add_folder(self, parent=None):
        folder = filedialog.askdirectory(title="Add a music folder", parent=parent or self.root)
        if not folder:
            return
        folder = os.path.normpath(folder)
        if folder not in self.folders:
            self.folders.append(folder)
            self._save_state()
        self.scan(self._folder_songs(folder))

    def _folder_songs(self, folder):
        """A folder's songs, minus the ones removed from the library before."""
        excluded = self.excluded
        return (p for p in iter_audio_files(folder) if not excluded or os.path.normpath(p) not in excluded)

    def _save_excluded(self):
        write_json(self._excluded_file, {"version": 1, "paths": sorted(self.excluded)})

    def restore_removed(self):
        """Settings > Library: bring back songs removed from the library."""
        self.excluded.clear()
        self._save_excluded()
        self.rescan_folders()

    def _insert_rows(self, rows):
        """Add songs the loader has finished reading: (path, meta, album key, thumb)."""
        start = len(self.library)
        rows_start = len(self.rows)
        for path, meta, key, thumb in rows:
            if thumb is not None and self.covers.add_thumb(key, thumb):
                self._apply_album_cover(key)
            if path in self._known:
                continue
            self.outside.discard(path)      # (an opened file that's in a music folder after all)
            self.library.append(path)
            self._known.add(path)
            self.meta[path] = meta
            self.track_album[path] = key
            self.album_rows[key].add(path)
            self._add_artist(path, meta)
        added = self.library[start:]
        if added:
            known = self._startup_known
            if known is not None and self.added.fresh:
                # First time: everything found at start-up gets its file's date.
                self.added.date_songs(added, backdate=True)
            elif known is not None:
                # Start-up: songs from the saved library were in it already.
                self.added.date_songs([p for p in added if p in known], backdate=True)
                self.added.date_songs([p for p in added if p not in known])
            else:
                self.added.date_songs(added)
            self._series_cache.clear()

        if self.view is LIBRARY:
            if self.rows is self.library:  # not searching: the table shows the library itself
                shown = added
            else:                          # searching: only add new songs that match
                shown = [p for p in added if self._matches(p)]
                self.rows.extend(shown)
            for path in shown:
                self.tree.insert("", "end", iid=path, values=self._row_values(path))
            self._refresh_cover_images(rows_start)
            self._update_view_header()
        elif on_grid(self.view):
            if added:
                self._schedule_album_refresh()
        elif added:
            # Songs of the open list (playlist, album, Up next) just finished loading: show them.
            if self.view == QUEUE:
                members = set(self.up_next)
            elif is_album(self.view):
                members = set(self.album_rows.get(self.view, ()))
            elif is_artist(self.view):
                members = set(self.artist_rows.get(self.view, ()))
            elif is_smart(self.view):
                # Which songs belong in it is only known once they're loaded: put it together again
                # (now and then, not for every few songs).
                if self._smart_job is None:
                    self._smart_job = self.root.after(700, self._smart_loaded)
                members = ()
            elif is_list(self.view):
                members = set(self._history_lists.get(self.view) or ())
            else:
                members = set(self.playlists.get(self.view, ()))
            if any(p in members for p in added):
                self._rebuild_in_place()
        return len(added)

    def _regroup_albums(self):
        """Look again at which songs are one album (see core/albumgroups.py): after loading, and when songs changed,
        moved or went away. True if an album changed: what's on the screen isn't updated yet then."""
        if self.scanning:
            return False                # (not every song is there yet: it's done at the end)
        self.groups.learn((p, self.meta[p]) for p in self.library)
        moved = defaultdict(set)        # new key -> the keys its songs had
        for path in self.library:
            old, key = self.track_album[path], self.groups.key(path, self.meta[path])
            if key != old:
                self.track_album[path] = key
                self.album_rows[key].add(path)
                self.album_rows[old].discard(path)
                moved[key].add(old)
        if moved:
            self._series_cache.clear()
            self._artist_infos.clear()
            olds = set().union(*moved.values())
            for key, before in moved.items():
                if not self.covers.has_cover(key):
                    for old in before:
                        kind, file = self.covers.source(old) or (None, None)
                        if (kind == "image" or self.track_album.get(file) == key) and self.covers.adopt(key, old):
                            break
                    else:
                        if any(map(self.covers.has_cover, before)):
                            self.covers.reload(key, sorted(self.album_rows[key]))
            for old in olds:
                if not self.album_rows[old]:
                    del self.album_rows[old]
                    self.covers.forget(old)
                elif self.track_album.get((self.covers.source(old) or (0, None))[1], old) != old:
                    self.covers.reload(old, sorted(self.album_rows[old]))       # (its cover was in a song that left)
            for key in olds | set(moved):
                for grid in (self.album_grid, self.artist_grid, self.series_grid):
                    grid.forget_cover(key)
        # What the user chose for an album that's part of a larger one now
        self.series.follow(self.groups.now, self.album_rows)
        self.artist_info.follow(self.groups.now, self.album_rows)

        def same(view):
            """The album that was open, or plays, can have another key now."""
            new = [key for key, before in moved.items() if view in before]
            return new[0] if len(new) == 1 and is_album(view) and view not in self.album_rows else view
        self.view, self.queue_src = same(self.view), same(self.queue_src)
        return bool(moved)

    def _apply_album_cover(self, key):
        """An album just got its cover: swap the placeholder on its rows that
        show a picture, and update the now-playing cover if it's this album."""
        image = str(self.covers.thumb(key))
        for path in self.album_rows[key]:
            if self._row_image.get(path):  # first row of a run: shows the cover
                self.tree.item(path, image=image)
                self._row_image[path] = image
        current = self.player.current
        if current and self.track_album.get(current) == key:
            self._update_now_playing()

    def _refresh_cover_images(self, start=0):
        """Show the cover once per album: on the first row of each run of
        consecutive songs from the same album; the rows below it stay empty.
        Pass start to only check rows from that position on (after appending)."""
        prev_key = self.track_album[self.rows[start - 1]] if start > 0 else None
        for path in self.rows[start:]:
            key = self.track_album[path]
            image = str(self.covers.thumb(key)) if key != prev_key else ""
            if self._row_image.get(path) != image:  # only touch rows that change
                self.tree.item(path, image=image)
                self._row_image[path] = image
            prev_key = key

    def _row_values(self, path):
        m = self.meta[path]
        stat = ""
        if self.view in (ADDED, NEVER):
            stat = fmt_day(self.added.get(path))
        elif self.view == FAVOURITES:
            stat = fmt_day(self.favourites.since(path))
        elif self.view in (RECENT, REDISCOVER):
            stat = fmt_when(self.history.last_heard(path))
        elif self.view == FORGOTTEN:
            stat = fmt_when(self.history.last_heard(path)) or "Never"
        elif self.view == MOST:
            stat = self.history.plays(path) or ""
        elif is_smart(self.view):
            kind = self._smart_stat(self.view)
            if kind == "plays":
                stat = self.history.plays(path) or ""
            elif kind == "last":
                stat = fmt_when(self.history.last_heard(path)) or "Never"
            elif kind == "added":
                stat = fmt_day(self.added.get(path))
        elif self.view == QUEUE:
            who, logo = self.plugins.requested(path)
            stat = who if logo is None else ""
        return (m["tracknumber"] or "", m["title"], m["artist"], m["album"], m["year"],
                self._length_text(path, m), stat)

    def _length_text(self, path, m):
        """The length in the list: with ∞ for a song with a loop (Settings › Playback)."""
        text = fmt_time(m["length"]) if m["length"] else ""
        plays = self.trims.plays(path, m["length"]) if text else None
        if plays is not None:
            text = "✂  " + fmt_time(plays)
        if text and self.loops.show and self.loops.loop(path):
            text = "∞  " + text
        return text

    def sort_by(self, column):
        """Sort the current view by a column; clicking the same header again reverses it."""
        last_col, last_desc = self._sorts.get(self.view, (None, False))
        desc = (not last_desc) if column == last_col else False
        self._sorts[self.view] = (column, desc)

        def text(v):
            return str(v).casefold()

        def key(path):
            m = self.meta[path]
            by = self._album_by(path)
            album_order = (text(m["albumartist"] or m["artist"]) if by is None else by, text(m["album"]),
                           m["discnumber"], m["tracknumber"], text(m["title"]))
            if column == "title":
                return (text(m["title"]), text(m["artist"]))
            if column == "artist":
                return (text(m["artist"]), m["year"] or "9999") + album_order
            if column == "album":
                return (text(m["album"]),) + album_order
            if column == "year":
                return (m["year"] or "9999",) + album_order
            if column == "length":
                return (m["length"],)
            if column == "stat":
                if self.view == QUEUE:      # the requests together, before the other songs
                    asked = self.plugins.requested(path)[0]
                    return (not asked, text(asked))
                if self.view in (ADDED, NEVER):
                    return (self.added.get(path) or 0,) + album_order
                if self.view == FAVOURITES:
                    return (self.favourites.since(path) or 0,)
                return ((self.history.plays(path),) if self.view == MOST else ()) + \
                    (self.history.last_heard(path),)
            return album_order          # "#": album order, by track number

        if on_grid(self.view):
            return
        if self.view is LIBRARY:
            self.library.sort(key=key, reverse=desc)
            self.rows = self._visible_paths(self.view)  # same songs as shown, in the new order
        elif is_album(self.view) or is_artist(self.view) or is_list(self.view):
            self.rows.sort(key=key, reverse=desc)  # just this view; the album keeps its track order
        else:
            # Sorting a playlist (or Up next) changes its saved order. Songs that
            # aren't loaded (e.g. on an unplugged drive) keep their place at the end.
            tracks = self.up_next if self.view == QUEUE else self.playlists[self.view]
            loaded = sorted((p for p in tracks if p in self.meta), key=key, reverse=desc)
            tracks[:] = loaded + [p for p in tracks if p not in self.meta]
            self.rows = self._visible_paths(self.view)
        for i, path in enumerate(self.rows):
            self.tree.move(path, "", i)
        self._refresh_cover_images()
        self._show_sort_arrow(column, desc)
        self._update_now_playing()
        self._save_state()

    # Editing song info -------------------------------------------------------
    def edit_selected(self):
        songs = self._selected_paths()
        if songs and not self._grid_shown:
            self.edit_songs(songs)

    def edit_songs(self, songs):
        TagEditor(self, songs, (BG, PANEL, FG, MUTED, ACCENT, TRACK_BG))

    # ---------------------------------------------------------- renaming files
    def rename_selected(self):
        songs = self._selected_paths()
        if songs and not self._grid_shown:
            self.rename_songs(songs)

    def rename_songs(self, songs):
        """Right-click › Rename files…: new file names from the song info, after a preview."""
        songs = [p for p in songs if p in self.meta]
        if not songs:
            return
        answer = RenameFiles(self, songs, self.rename_choice).ask()
        if answer is None:
            return
        pattern, digits, moves = answer
        self.rename_choice = {"pattern": pattern, "digits": digits}
        self._save_state()
        if not moves:
            return
        renamed, failed = self.rename_files(moves)
        if renamed:
            back = {new: old for old, new in renamed.items()}
            self._flash_undo(f"Renamed {plural(len(renamed), 'file')}.", lambda: self._rename_back(back))
        if failed:
            lines = "\n".join(f"{os.path.basename(p)}: {why}" for p, why in failed[:8])
            more = f"\n…and {len(failed) - 8:,} more" if len(failed) > 8 else ""
            messagebox.showwarning("Rename files", f"{plural(len(failed), 'file')} couldn't be renamed:\n\n"
                                   f"{lines}{more}", parent=self.root)

    def _rename_back(self, back):
        """Undo: the files get their old names again (the ones that are still where they were left)."""
        back = {new: old for new, old in back.items() if new in self._known and os.path.exists(new)}
        renamed, failed = self.rename_files(back)
        if failed:
            messagebox.showwarning("Rename files", f"{plural(len(failed), 'file')} couldn't get the old name back.",
                                   parent=self.root)
        elif renamed:
            self._flash(f"{plural(len(renamed), 'file')} got the old name back.")

    def rename_files(self, moves):
        """Give files new names ({old path: new path}), and everything that knows them follows along.
        Returns ({old: new} of the ones that worked, [(old path, why not)])."""
        moves = {old: new for old, new in moves.items() if old != new and old in self._known}
        where = {old: old for old in moves}         # each file, where it is now
        failed = {}
        # The playing song's file is open: let go of it while it's renamed.
        resume = self.player.release() if self.player.current in moves else None
        try:
            for src, dst in renaming.order(moves):
                old = next(o for o, w in where.items() if w == src)
                if old in failed:
                    continue
                try:
                    if os.path.exists(dst) and os.path.normcase(dst) != os.path.normcase(src):
                        raise FileExistsError("another file already has that name")
                    os.rename(src, dst)
                    where[old] = dst
                except OSError as exc:
                    failed[old] = exc.strerror or str(exc)
            for old, now in list(where.items()):
                if now.endswith(".renaming"):       # half way round a circle of names: back to where it was
                    try:
                        os.rename(now, old)
                        where[old] = old
                    except OSError:
                        pass
                    failed.setdefault(old, "its new name was taken")
        finally:
            if resume is not None:
                resume = (where.get(resume[0], resume[0]),) + tuple(resume[1:])
                self.player.restore(resume)
        renamed = {old: now for old, now in where.items() if now != old and not now.endswith(".renaming")}
        self.files_renamed(renamed)
        return renamed, list(failed.items())

    def files_renamed(self, moved):
        """Files that got another name ({old path: new path}): everything that knows them by their path
        follows: the library, playlists, Favourites, the listening history and stats, Up next, hidden
        doubles, loudness, and plugins (the "songs_moved" event)."""
        if not moved:
            return
        get = lambda p: moved.get(p, p)
        selected = [get(p) for p in self.tree.selection()]
        top = self.tree.yview()[0]
        touched, adopted = set(), set()
        for old, new in moved.items():
            meta = self.meta.pop(old, None)
            if meta is None:
                continue
            self.meta[new] = meta
            self._search_text.pop(old, None)
            self._row_image.pop(old, None)
            self.loader.forget(old)
            keys = self.track_artists.pop(old, ())
            self.track_artists[new] = keys
            for key in keys:
                rows = self.artist_rows.get(key)
                if rows is not None:
                    rows.discard(old)
                    rows.add(new)
            key, new_key = self.track_album.pop(old, None), self.groups.key(new, meta)
            if key != new_key and key is not None and new_key not in self.album_rows \
                    and self.covers.adopt(new_key, key):
                adopted.add(new_key)                # (its cover stays: nothing to look up again)
            rows = self.album_rows.get(key)
            if rows is not None:
                rows.discard(old)
                if not rows:
                    del self.album_rows[key]
                    self.covers.forget(key)
            self.track_album[new] = new_key
            self.album_rows[new_key].add(new)
            if key != new_key:                      # a song without an album: its cover goes by its file
                touched.add(new_key)
        self._series_cache.clear()
        self._known = {get(p) for p in self._known}
        self.library[:] = [get(p) for p in self.library]
        if self.rows is not self.library:
            self.rows[:] = [get(p) for p in self.rows]
        for tracks in self.playlists.values():
            tracks[:] = [get(p) for p in tracks]
        for spec in self.smart.values():
            if isinstance(spec.get("picked"), list):
                spec["picked"] = [get(p) for p in spec["picked"]]
        for view, rows in self._history_lists.items():
            self._history_lists[view] = [get(p) for p in rows]
        self.up_next[:] = [get(p) for p in self.up_next]
        self._plan[:] = [get(p) for p in self._plan]
        self._broken = {get(p) for p in self._broken}
        self._gone_playing = {get(p) for p in self._gone_playing}
        self.soon_choice["last"] = get(self.soon_choice["last"])
        if self.soon is not None:
            soon = self.soon
            soon.songs = {get(p): seconds for p, seconds in soon.songs.items()}
            soon.plan, soon.played = [get(p) for p in soon.plan], [(start, get(p)) for start, p in soon.played]
            soon.last = soon.last and (get(soon.last[0]), soon.last[1])
        for place in (self.breaks.before, self.ending.on):
            if place:
                place["path"] = get(place["path"])
        self._played_last = get(self._played_last) if self._played_last else self._played_last
        if self._listen:
            self._listen[0] = get(self._listen[0])
        if self._tail:
            self._tail = (get(self._tail[0]),) + tuple(self._tail[1:])
        if self._tail_asked:
            self._tail_asked = get(self._tail_asked)
        if any(p in moved for group in self.not_duplicates for p in group):
            self.not_duplicates = [{get(p) for p in group} for group in self.not_duplicates]
            write_json(self._not_dupes_file, {"version": 1, "groups": [sorted(g) for g in self.not_duplicates]})
        self.history.move(moved)
        self.listens.replace(moved)
        self.favourites.move(moved)
        self.added.move(moved)
        self.loudness.move(moved)
        self.moods.move(moved)
        self.cache.move(moved)
        self.doubles.move(moved)
        self.better.move(moved)
        self.loops.move(moved)
        self.trims.move(moved)
        self._reload_covers(touched - adopted)
        self._regroup_albums()

        self._rebuild_rows()
        if self._grid_shown is None:
            self.tree.yview_moveto(top)
            self.tree.selection_set([p for p in selected if self.tree.exists(p)])
        self._update_now_playing()
        self._update_queue_nav()
        self.cache.save(self.library + self._unloaded_saved)
        self._save_state()
        self.plugins.emit("songs_moved", dict(moved))
        self.plugins.emit("library_changed")

    def _reload_covers(self, keys, batch=40):
        """Look for these albums' covers again: a batch at a time, so the player keeps going (after a tidy-up it
        can be thousands)."""
        keys = list(keys)

        def step():
            for key in keys[:batch]:
                if key in self.album_rows:
                    for grid in (self.album_grid, self.artist_grid, self.series_grid):
                        grid.forget_cover(key)
                    self.covers.reload(key, sorted(self.album_rows[key]))
            del keys[:batch]
            if keys:
                self.root.after(15, step)
            elif len_all > batch:
                self._covers_changed()
        len_all = len(keys)
        if keys:
            step()

    def show_in_explorer(self, path):
        """Explorer with the song's folder open and its file selected."""
        if not os.path.exists(path):
            self._flash("The file isn't there any more")
            return
        try:
            subprocess.Popen(f'explorer /select,"{os.path.normpath(path)}"')
        except OSError as exc:
            self._flash(f"Couldn't open Explorer: {exc.strerror or exc}")

    def _flash_undo(self, text, undo, ms=15000):
        """A message with "Undo" under it, for a while."""
        self._flash(text, ms)
        self._undo_action = undo
        self.undo_label.pack(side="bottom", fill="x", before=self.status_label)
        if self._undo_job is not None:
            self.root.after_cancel(self._undo_job)
        self._undo_job = self.root.after(ms, self._hide_undo)

    def _hide_undo(self):
        self._undo_job = None
        self._undo_action = None
        self.undo_label.pack_forget()

    def _undo(self):
        undo = self._undo_action
        if self._undo_job is not None:
            self.root.after_cancel(self._undo_job)
        self._hide_undo()
        if undo is not None:
            undo()

    def apply_tag_changes(self, paths, changes, cover, per_song=None, progress=None, done=None):
        """Write new tags / cover into files, then show the new info everywhere. per_song: {path: {field: value}}
        on top of the changes for all (such as titles from the file names).
        Without done: all at once, and returns [(path, error message)] for files that couldn't be changed.
        With done: a few files at a time with the window working in between; progress(number so far) along
        the way, and done([(path, error message)]) at the end."""
        todo, details, failed = list(paths), {}, []
        self.moods.forget_meta()        # (a title or album can change the guess)

        def write(path):
            # The playing song's file is open: let go of it while it's rewritten.
            resume = self.player.release() if self.player.current == path else None
            try:
                write_tags(path, {**(per_song or {}).get(path, {}), **changes}, cover)
            except TagError as exc:
                failed.append((path, str(exc)))
                return
            finally:
                self.player.restore(resume)
            # Read the file back, so what's shown is exactly what's in it.
            try:
                stat = os.stat(path)
            except OSError:
                return
            details[path] = read_metadata(path)
            self.cache.put(path, stat, details[path])

        def finish():
            self._show_details(details, new_cover=cover is not None)
            self._update_now_playing()
            if details:
                self.cache.save(self.library + self._unloaded_saved)
                self.covers.save_thumb_cache(self.album_rows)
                first = next(iter(details))
                self._flash(f"Saved info of {plural(len(details))}" if len(details) != 1
                            else f"Saved “{self.meta[first]['title']}”")

        if done is None:
            for path in todo:
                write(path)
            finish()
            return failed

        def step():
            if self._closed:
                return
            until = time.monotonic() + 0.04
            while todo and time.monotonic() < until:
                write(todo.pop(0))
            if progress is not None:
                progress(len(paths) - len(todo))
            if todo:
                self.root.after(5, step)
                return
            finish()
            done(failed)
        step()

    def save_cover(self, paths, cover, progress=None, done=None):
        """Put a cover (image bytes, mime type) in songs that have none, or take it out again ("remove").
        Songs with a picture of their own keep that. It can be hundreds of files, so a few at a time with
        the window working in between. progress(number so far); done(changed paths, [(path, error)])."""
        todo, details, failed = list(dict.fromkeys(paths)), {}, []

        def step():
            if self._closed:
                return
            until = time.monotonic() + 0.04
            while todo and time.monotonic() < until:
                path = todo.pop(0)
                if path in self.meta and (cover == "remove" or read_embedded_cover(path) is None):
                    measured = self.loudness.tracks[path][2] if self.loudness.is_current(path) else None
                    resume = self.player.release() if self.player.current == path else None
                    try:
                        write_tags(path, {}, cover)
                        stat = os.stat(path)
                        details[path] = read_metadata(path)
                        self.cache.put(path, stat, details[path])
                        if measured is not None:        # (the music in it is the same)
                            self.loudness.put(path, stat.st_mtime, stat.st_size, measured)
                    except (TagError, OSError) as exc:
                        failed.append((path, str(exc)))
                    finally:
                        self.player.restore(resume)
            if todo:
                if progress is not None:
                    progress(len(details) + len(failed))
                self.root.after(5, step)
                return
            self._show_details({p: m for p, m in details.items() if p in self.meta}, new_cover=True)
            self._covers_changed()
            self.cache.save(self.library + self._unloaded_saved)
            if done is not None:
                done(list(details), failed)
        step()

    def _covers_changed(self):
        self._update_now_playing()
        if not self.scanning:
            self.covers.save_thumb_cache(self.album_rows)

    def folder_cover_changed(self, folder):
        """A cover.jpg was put in this folder, or taken out: look again for the albums in it."""
        self.covers.forget_folder(folder)
        self._show_details({p: self.meta[p] for p in self.library if os.path.dirname(p) == folder}, new_cover=True)
        self._covers_changed()

    def _show_details(self, details, new_cover=False):
        """Songs got other details ({path: what's in the file}): update everything that shows them."""
        touched_keys = set()
        for path, meta in details.items():
            meta = self.meta[path] = self.doubles.fill(path, meta)
            self._search_text.pop(path, None)
            self._drop_artist(path)
            self._add_artist(path, meta)
            old_key, new_key = self.track_album[path], self.groups.key(path, meta)
            if old_key != new_key:
                rows = self.album_rows[old_key]
                rows.discard(path)
                if not rows:
                    del self.album_rows[old_key]
                    self.covers.forget(old_key)
                self.track_album[path] = new_key
                self.album_rows[new_key].add(path)
                touched_keys.update((old_key, new_key))
            elif new_cover:
                touched_keys.add(new_key)
            if self.tree.exists(path):
                self.tree.item(path, values=self._row_values(path))

        if details:
            self._series_cache.clear()
        regrouped = bool(details) and self._regroup_albums()
        # Covers of the albums that changed: look them up again.
        if touched_keys:
            self.series_head.again()
        for key in touched_keys:
            for grid in (self.album_grid, self.artist_grid, self.series_grid):
                grid.forget_cover(key)
            if key in self.album_rows:
                songs = sorted(self.album_rows[key])
                self.covers.reload(key, songs) or self.covers.reload(
                    key, [p for p in map(self.doubles.copy_of, songs[:3]) if p])
        if regrouped:
            touched_keys.add(self.view)
            self._update_now_playing()
        if touched_keys and self.rows:
            self._refresh_cover_images()  # new cover images have new names: only changed rows update
        if is_album(self.view) and self.view not in self.album_rows:
            self.show_view(ALBUMS)  # renamed the whole album that was open
        elif is_artist(self.view) and self.view not in self.artist_rows:
            self.show_view(ARTISTS)  # renamed the artist that was open
        elif is_series(self.view) and not self._valid_view(self.view):
            self.show_view(SERIES)
        elif (is_album(self.view) and touched_keys) or is_artist(self.view):
            self._rebuild_rows()
        elif on_grid(self.view):
            self._refresh_grid()
        elif is_check(self.view) and details:       # what's filled in now is out of the list
            if self.view != self.queue_src:
                self._history_lists.pop(self.view, None)
            self._rebuild_in_place()

    # Reordering by dragging ----------------------------------------------
    def reorder_blocked(self):
        """Why songs can't be dragged into a new order here, or None if they can."""
        if is_smart(self.view):
            return "Smart playlists fill themselves"
        if not (self.view == QUEUE or (isinstance(self.view, str) and self.view in self.playlists)):
            return "other"  # All music and albums keep their own order
        if self.query:
            return "Clear the search to change the order"
        return None

    def move_songs(self, songs, before):
        """Move songs (in their current order) to just before the song `before`
        (None = to the end) in the open playlist or Up next. Saves the new order."""
        tracks = self.up_next if self.view == QUEUE else self.playlists[self.view]
        moving = set(songs)
        rest = [p for p in tracks if p not in moving]
        at = rest.index(before) if before in rest else len(rest)
        new = rest[:at] + [p for p in tracks if p in moving] + rest[at:]
        if new == tracks:
            return False
        tracks[:] = new
        # The list isn't sorted by a column any more.
        self._sorts.pop(self.view, None)
        self._show_sort_arrow(None, False)
        # Move just the dragged rows (much faster than refilling a long playlist).
        self.rows = self._visible_paths(self.view)
        for index, path in enumerate(self.rows):
            if path in moving:
                self.tree.move(path, "", index)
        self._refresh_cover_images()
        shown = [p for p in self.rows if p in moving]
        self.tree.selection_set(shown)
        if shown:
            self.tree.focus(shown[0])
        if self.view == QUEUE:
            self._update_queue_nav()
        self._flash(f"Moved {plural(len(shown))}" if len(shown) != 1
                    else f"Moved “{self.meta[shown[0]]['title']}”")
        self._save_state()
        return True

    def _fit_columns(self, shown):
        """A column appeared or went: the table doesn't make room by itself, so
        give the shown columns their normal widths, with the stretchy ones
        (title, artist, album) sharing what's left of the table's width."""
        if tuple(self.tree.cget("displaycolumns")) != tuple(shown):
            return   # another view was opened in the meantime
        self.root.update_idletasks()
        room = self.tree.winfo_width() - self.tree.column("#0", "width")
        # (the narrow columns get wider with a larger or wider font; the others share what's left)
        standard = tkfont.Font(self.root, family=fonts.STANDARD, size=fonts.SIZE)
        wider = max(1.0, self.fonts.by_name[fonts.LIST].measure("Length 0:00") / standard.measure("Length 0:00"))
        widths = {c: COLUMNS[c][1] for c in shown}
        if "stat" in shown:
            widths["stat"] = self._stat_width
        widths = {c: width if COLUMNS[c][2] else round(width * wider) for c, width in widths.items()}
        fixed = sum(widths[c] for c in shown if not COLUMNS[c][2])
        stretchy = [c for c in shown if COLUMNS[c][2]]
        normal = sum(COLUMNS[c][1] for c in stretchy)
        scale = (room - fixed) / normal if room > 1 and room - fixed > 0 else 1.0
        for col in shown:
            width, stretch = widths[col], COLUMNS[col][2]
            self.tree.column(col, width=max(60, int(width * scale)) if stretch else width)

    def _show_sort_arrow(self, column, desc):
        for col, (heading, *_rest) in COLUMNS.items():
            if col == "stat":
                heading = STAT_HEADINGS.get(self.view, "") if not is_smart(self.view) else \
                    {"plays": "Plays", "last": "Last played", "added": "Added"}.get(self._smart_stat(self.view), "")
            arrow = (" ▼" if desc else " ▲") if col == column else ""
            self.tree.heading(col, text=heading + arrow)

    # Gradual scanning ----------------------------------------------------
    def scan(self, paths_iter):
        """Load an iterator of paths in the background; rows appear as they're ready."""
        if not self.scanning:
            self._scan_added = 0
        self.loader.submit(p for p in paths_iter if not is_mac_leftover(p)
                           and os.path.normpath(p) not in self.doubles)
        if not self._polling:
            self._polling = True
            self.root.after(POLL_MS, self._poll)

    @property
    def scanning(self):
        return self.loader.pending > 0 or not self.loader.results.empty()

    def _poll(self):
        """Take finished rows from the loader, within a small time budget."""
        deadline = time.perf_counter() + POLL_BUDGET
        rows = []
        gen = self.loader.generation
        finished = False
        while len(rows) < MAX_ROWS_PER_POLL and time.perf_counter() < deadline:
            try:
                item = self.loader.results.get_nowait()
            except queue.Empty:
                break
            if item[1] != gen:
                continue  # result of a cancelled scan
            if item[0] == "done":
                self.loader.pending = max(0, self.loader.pending - 1)
                finished = True         # (at start-up the saved library comes first)
            else:
                rows.append(item[2:])
        if rows:
            self._scan_added += self._insert_rows(rows)
            if self._resume:
                self._try_resume()
        if self._early is not None:
            self._refresh_highlight()
            if finished or self._list_loaded():
                self._list_ready()

        known = self._startup_known
        if self.scanning:
            if known is not None and len(self.library) < len(known):
                text = f"Loading your library… {len(self.library):,} of {len(known):,}"
            elif known is not None:
                text = "Checking your folders for new songs…"
            else:
                text = f"Scanning… {plural(self._scan_added)} added"
            self.status_label.configure(text=text)
            self.root.after(POLL_MS, self._poll)
            return
        self._polling = False
        self._unloaded_saved = []
        if self._regroup_albums():
            if self._grid_shown is None:
                self._rebuild_in_place()
            self._update_now_playing()
        self._resume = None  # last song never showed up (deleted or moved): start fresh
        if known is not None:
            # Start-up: only songs that weren't in the library last time are news.
            new = sum(1 for p in self.library if p not in known)
            text = f"{plural(len(self.library))} in your library"
            if new:
                text += f" · {new} new"
            self._startup_known = None
            self._doubles_due = bool(new) or not self.doubles.checked
        else:
            self._doubles_due = self._doubles_due or bool(self._scan_added)
            text = f"Added {plural(self._scan_added)}" if self._scan_added else "No new songs found"
        if self._notice:  # e.g. saved output device missing: show it after loading
            text, self._notice = self._notice, None
        self.status_label.configure(text=text)
        self.root.after(6000, lambda: self.scanning or self.status_label.configure(text=""))
        self.plugins.emit("library_changed")
        self._save_state()
        self.cache.save(self.library)
        self.covers.save_thumb_cache(self.album_rows)
        self._level_todo = None     # new songs to measure for volume levelling
        self.added.save()
        for view in (ADDED, NEVER, *self._smart_views(), *self._mood_views()):
            if self.queue_src != view:
                self._history_lists.pop(view, None)   # put together again, now that every song is loaded
        if is_list(self.view):
            self._rebuild_in_place()    # in list order, now that every song is loaded
        self._refresh_settings()
        self._update_queue_nav()
        if on_grid(self.view):
            self._refresh_grid()
        if self.player.current is None:
            self._update_now_playing()
        self._show_lost_copies()
        waiting, self._after_scan = self._after_scan, []
        for dropped in waiting:
            if callable(dropped):
                dropped()           # (something to do once a song is in the library, such as Replace)
            else:
                self._place_songs(*dropped)

    def _resume_early(self):
        """Last time's song first: in a large library it takes seconds before it's its turn. Until then the
        player doesn't know what's next in the list: see _wait_for_list()."""
        path = os.path.normpath(self._resume["path"]) if self._resume else None
        if path not in (self._startup_known or ()):
            return
        for song in [path] + [p for p in self.up_next if p in self._startup_known][:20]:
            row = self.loader.read(song)
            if row is not None:
                _path, self.meta[song], key, thumb = row
                self.track_album[song] = key
                if thumb is not None:
                    self.covers.add_thumb(key, thumb)
        if path in self.meta:
            self._early = path
            self._try_resume()
            if self.player.current != path:
                self._early = None

    def _wait_for_list(self, action=None):
        """Is the song from last time still the only one that's ready? Then action is done once the
        songs around it are there too."""
        if self._early is None or self.player.current != self._early:
            return False
        if action is not None and (action != self._next_auto or action not in self._held):
            self._held.append(action)
        return True

    def _list_loaded(self):
        """Is what comes after last time's song known, before the whole library is loaded?"""
        return (self.queue_src is LIBRARY and self._early in self._known and self.library[-1] != self._early
                and all(p in self.meta or p not in self._startup_known for p in self.up_next))

    def _list_ready(self):
        path, self._early = self._early, None
        held, self._held = self._held, []
        if self.player.current != path:
            return                      # the user already started something else
        self._find_in_list(path)
        if not self.tree.selection():
            self._select_song(path)
        if self.levelling.get():
            self._measure_soon(self._upcoming())
        self._update_now_playing()
        for action in held:
            action()

    def _find_in_list(self, path):
        queue_list = self._queue()
        if path in queue_list and not self._playing_queued:
            self._queue_pos = queue_list.index(path)

    def _select_song(self, path):
        if self.tree.exists(path):
            self.tree.selection_set(path)
            self.tree.focus(path)
            self.tree.see(path)

    def _try_resume(self):
        """Get last time's song ready at the same spot, once it has loaded."""
        saved = self._resume
        path = os.path.normpath(saved.get("path") or "")
        if path not in self.meta:
            return  # not loaded yet; try again after the next batch
        self._resume = None
        if self.player.current is not None:
            return  # the user already started something else
        source = view_from_json(saved.get("source"))
        if source in GRIDS or source == QUEUE or (self._early is None and not self._valid_view(source)):
            source = LIBRARY
        try:
            start, length, trimmed, cut_fade = self._cut_for(path)
            self.player.cue(path, max(start, float(saved.get("position") or 0)),
                            length=length, gain=self._gain_for(path), trimmed=trimmed, cut_fade=cut_fade)
        except Exception:
            return  # file can't be opened any more
        self.queue_src = source
        self._playing_queued = bool(saved.get("queued"))
        if "queue_pos" in saved:
            self._queue_pos = int(saved["queue_pos"])
        self._find_in_list(path)
        self._select_song(path)
        self._new_song_started(path)
        # Started by Windows: not if the user wants to press play first, or if the chosen output isn't
        # there (the music would surprise everyone on another one).
        wait = self.with_windows and (self.autostart_wait.get() or self.output_pref != self.player.device)
        if self.autoplay.get() and not wait:
            self.player.toggle_pause()
        self._update_now_playing()

    # Folder list -----------------------------------------------------------
    def remove_folder(self, folder):
        """Stop using a music folder; its songs leave the library (unless
        another listed folder also contains them)."""
        if folder not in self.folders:
            return
        self.folders.remove(folder)
        doomed = [p for p in self.library
                  if is_inside(p, folder) and not any(is_inside(p, f) for f in self.folders)]
        self._remove_from_library(doomed)
        self._save_state()

    def rescan_folders(self):
        for folder in self.folders:
            if os.path.isdir(folder):
                self.scan(self._folder_songs(folder))

    def _check_folders(self):
        """Called by _tick: what the folder watcher found since the last time."""
        if self.tidy_job is not None:
            if self.tidy_job.result is None:
                return                      # (files are moving: what the watcher sees waits until they're done)
            self._tidy_finished()
        self.watcher.set_folders(self.folders if self.watch_var.get() else ())
        new, gone = [], self._gone_playing
        while True:
            try:
                what, paths = self.watcher.results.get_nowait()
            except queue.Empty:
                break
            if what == "added":
                new += paths
            else:
                gone.update(paths)
        if gone and not self.drag.active:
            # Not the song that's playing: it may finish first. And not files that
            # came back in the meantime.
            playing = self.player.current
            doomed = [p for p in gone if p != playing and p in self._known and not is_there(p)]
            self._gone_playing = {playing} & gone
            if doomed:
                self._rebuild_in_place(lambda: self._remove_from_library(doomed, remember=False))
                self._lists_changed(ADDED, NEVER)
                self._show_lost_copies()
                self._flash(f"{plural(len(doomed))} removed: the file{'s are' if len(doomed) > 1 else ' is'} gone")
                self._refresh_settings()
        new = [p for p in new if p not in self._known and p not in self.excluded
               and any(is_inside(p, f) for f in self.folders)]
        if new:
            self.scan(iter(new))

    def _remove_from_library(self, paths, remember=True):
        """Remove songs from All music. Playlists keep their entries, so the
        songs show up in them again if they're added back later.
        remember: songs in a music folder stay out when it's scanned again."""
        doomed = set(paths) & self._known
        if not doomed:
            return
        in_folders = {p for p in doomed if any(is_inside(p, f) for f in self.folders)} if remember else set()
        if in_folders:
            self.excluded |= in_folders
            self._save_excluded()
        if self.player.current in doomed:
            self.stop()
        for path in doomed:
            self._known.discard(path)
            self.loader.forget(path)
            self.meta.pop(path, None)
            self._search_text.pop(path, None)
            key = self.track_album.pop(path, None)
            rows = self.album_rows.get(key)
            if rows is not None:
                rows.discard(path)
                if not rows:  # last song of the album: drop its cover too
                    del self.album_rows[key]
                    self.covers.forget(key)
            self._drop_artist(path)
        self.library[:] = [p for p in self.library if p not in doomed]
        self._series_cache.clear()
        self._regroup_albums()
        if is_album(self.view) and self.view not in self.album_rows:
            self.view = ALBUMS  # removed the whole album we were looking at
            self._select_nav()
        elif is_artist(self.view) and self.view not in self.artist_rows:
            self.view = ARTISTS
            self._select_nav()
        elif is_series(self.view) and not self._valid_view(self.view):
            self.view = SERIES
            self._select_nav()
        self._rebuild_rows()
        self._update_queue_nav()
        self._update_now_playing()
        self._save_state()

    def recycle_songs(self, paths):
        """Songs to the Recycle Bin, and out of the library (not the one that's playing). Returns the ones that
        are gone."""
        paths = [p for p in dict.fromkeys(paths) if p in self._known and p != self.player.current]
        if not paths:
            return []
        gone = set(to_recycle_bin(paths))
        gone = [p for p in paths if p in gone or not os.path.exists(p)]
        if gone:
            self.up_next[:] = [p for p in self.up_next if p not in gone]
            self._rebuild_in_place(lambda: self._remove_from_library(gone, remember=False))
            self._refresh_settings()
            self.plugins.emit("library_changed")
        return gone

    # ---------------------------------------------------------- duplicates
    def open_duplicates(self, parent=None):
        if self.duplicates_window is not None:
            self.duplicates_window.lift()
        else:
            self.duplicates_window = DuplicatesWindow(self, (BG, PANEL, FG, MUTED, TRACK_BG, ACCENT))

    # ---------------------------------------------- copy to a USB stick or phone
    def open_copy(self, ticked=(), songs=()):
        """ticked: keys of lists to tick ("favourites", "list:<name>", "smart:<name>", "most"); songs: chosen by hand."""
        if self.copy_window is not None and (not songs or self.copy_window.job is not None):
            self.copy_window.lift(ticked)
            return
        if self.copy_window is not None:
            self.copy_window.close()
        lists = [("favourites", "Favourites", FAVOURITES)]
        lists += [("list:" + name, name, name) for name in self.playlists]
        lists += [("smart:" + name, f"{name} (smart)", ("smart", name)) for name in self.smart]
        lists.append(("most", "Most played (smart)", MOST))
        self.copy_window = CopyWindow(self, lists, ticked, songs)

    # ---------------------------------------------------- library check-up
    def open_checkup(self):
        if self.checkup_window is not None:
            self.checkup_window.lift()
        else:
            self.checkup_window = CheckupWindow(self)

    def songs_to_check(self, kind, steam=None):
        """The songs of one of the checks (see core/checkup.py). steam: with the Steam soundtracks? (As chosen.)"""
        without = self.checkup.without_steam if steam is None else not steam or self.checkup.without_steam
        return checkup.songs_with(kind, self.meta, self.library, self.track_album, self._broken,
                                  self.covers.has_cover, without)

    # ---------------------------------------------------------- better versions
    def open_better(self, path=None):
        """The Better versions window (ui/better.py); path: a song to look at first (right-click › Find a better version…)."""
        if not self.better.on:
            self.better.on = True
            self.better.save(force=True)
            self._better_todo = None
        if path is not None and not self.better.known(path) and self.better.wanted(path) and path not in self._better_pending:
            if self.analyzer.quality(path):
                self._better_pending[path] = time.monotonic()
        if self.better_window is not None:
            self.better_window.lift(path)
        else:
            self.better_window = BetterWindow(self, path)

    # ---------------------------------------------------------- tidy up folders
    def open_tidy(self):
        """Tidy up folders (ui/tidy.py, core/tidy.py): sorts a music folder of the user's own."""
        if self.tidy_window is not None:
            self.tidy_window.lift()
        else:
            self.tidy_window = TidyWindow(self)

    def tidy_left_out(self, root):
        """The folders a tidy-up of root leaves alone: where the YouTube plugin downloads, and the user's own."""
        out = []
        settings = load_json(os.path.join(DATA_DIR, "plugins", "youtube", "settings.json"), {})
        folder = settings.get("folder") if isinstance(settings, dict) else None
        if isinstance(folder, str) and folder.strip():
            out.append(os.path.normpath(folder))
        out += [os.path.normpath(p) for p in self.tidy_choices.get("left_out", [])]
        return [p for p in dict.fromkeys(out) if is_inside(p, root)]

    def save_tidy_choices(self):
        write_json(self._tidy_file, {"version": 1, **self.tidy_choices, "last": self._tidy_last})

    def tidy_plan(self, root, series_names=None):
        """What a tidy-up of root would do now, with the user's names and unticks (see core/tidy.py)."""
        choices = self.tidy_choices
        moves = tidy.plan(root, SUPPORTED_EXTENSIONS, left_out=self.tidy_left_out(root), is_steam=is_steam,
                          series_names={**choices["series"], **(series_names or {})}, own_names=choices["names"])
        unticked = set(choices["unticked"])
        for m in moves:
            m.on = m.src not in unticked
            m.unticked_before = not m.on
        return moves

    def tidy_pending(self):
        """How many folders a tidy-up would move now (not the ones the user unticked): for the library check-up."""
        if self.scanning:
            return 0
        return sum(m.on and m.kind == tidy.MOVE for root in self.own_music_folders() for m in self.tidy_plan(root))

    def tidy_log(self):
        """The last tidy-up (to undo it), or None."""
        return self._tidy_last if self._tidy_last and self._tidy_last.get("moved") else None

    def tidy_up(self, root, moves, done):
        """Move the ticked folders (in a thread); done(result) on the GUI thread when it's finished."""
        if self.tidy_job is not None:
            return
        sources = [m.src for m in moves if m.kind == tidy.MOVE]
        empties = [m.src for m in moves if m.kind == tidy.EMPTY]
        job = self.tidy_job = tidy.Job("tidy", 0)
        job.root, job.when_done = root, done
        playing = self.player.current
        job.resume = self.player.release() if playing and any(is_inside(playing, s) for s in sources) else None

        def work():
            try:
                mapping = tidy.file_moves(moves)            # (in here too: going through every file takes a while)
                job.total = len(mapping)
                trees = {e: tidy.empty_tree(e) for e in empties}     # (first: some are in folders that move)
                gone = set(to_recycle_bin(empties)) if empties else set()
                gone = [e for e in empties if os.path.abspath(e) in gone or not os.path.exists(e)]
                moved, made, failed = tidy.do_moves(mapping, job)
                removed = tidy.remove_empty_dirs(sources, stop=[root])
                for src in sources:                 # (and the folders they were in, once they're empty)
                    parent = os.path.dirname(src)
                    while is_inside(parent, root) and os.path.normcase(parent) != os.path.normcase(root):
                        try:
                            os.rmdir(parent)
                            removed.append(parent)
                        except OSError:
                            break
                        parent = os.path.dirname(parent)
                job.result = {"moved": moved, "made": made, "failed": failed, "removed": removed,
                              "emptied": [trees[e] for e in gone], "recycled": len(gone),
                              "folders": tidy.folders_with(sources, moved)}
            except Exception as exc:                # (never leaves the player waiting)
                job.result = {"moved": {}, "made": [], "failed": [("", str(exc))], "removed": [], "emptied": [],
                              "recycled": 0, "folders": 0}
        threading.Thread(target=work, daemon=True).start()

    def undo_tidy(self, done):
        """Put the last tidy-up back (in a thread)."""
        log = self.tidy_log()
        if self.tidy_job is not None or log is None:
            return
        back = {new: old for old, new in log["moved"].items()}
        job = self.tidy_job = tidy.Job("undo", len(back))
        job.root, job.when_done = log.get("root"), done
        job.resume = self.player.release() if self.player.current in back else None

        def work():
            try:
                went, failed = tidy.undo_moves(log, job)
            except Exception as exc:
                went, failed = {}, [("", str(exc))]
            job.result = {"moved": went, "failed": failed}
        threading.Thread(target=work, daemon=True).start()

    def _tidy_finished(self):
        """GUI thread: the files moved; everything that knows them follows."""
        job, self.tidy_job = self.tidy_job, None
        result, moved = job.result, job.result["moved"]
        if job.kind == "tidy":
            if moved:
                self._tidy_last = {"when": time.time(), "root": job.root, "moved": moved, "made": result["made"],
                                   "removed": result["removed"], "emptied": result["emptied"]}
        elif not result["failed"]:
            self._tidy_last = None
        else:                                   # (what couldn't go back can still be tried again)
            left = {o: n for o, n in self._tidy_last["moved"].items() if n not in moved}
            self._tidy_last = dict(self._tidy_last, moved=left)
        self.save_tidy_choices()
        self.covers.files_moved(moved)
        songs = {old: new for old, new in moved.items() if old in self._known}
        if job.resume is not None:
            self.player.restore((moved.get(job.resume[0], job.resume[0]),) + tuple(job.resume[1:]))
        if any(p in moved for p in self.excluded):
            self.excluded = {moved.get(p, p) for p in self.excluded}
            self._save_excluded()
        self._broken -= set(moved)
        self.files_renamed(songs)
        self._flash(f"{plural(len(songs))} moved" if job.kind == "tidy" else f"{plural(len(songs))} put back")
        if job.when_done is not None:
            job.when_done(result)

    # ---------------------------------------------------------- report a problem
    def open_report(self, about=None, when=None):
        """Report a problem (ui/report.py); about: a plugin's id; when: about when it happened (a time)."""
        if self.report_window is not None:
            self.report_window.lift(about)
        else:
            self.report_window = ReportWindow(self, about, when)

    def _ask_after_crash(self):
        """Once, at the start after the player closed unexpectedly."""
        if self._closed or self.crash_window is not None:
            return
        if asking(self.root):                               # (another question first)
            self.root.after(3000, self._ask_after_crash)
            return
        self.crash_window = AfterCrash(self, self._crashed)

    # ---------------------------------------------------------- trimming (core/trims.py, ui/trim.py)
    def _cut_for(self, path):
        """(where it starts, where it stops, stops before the end of the file, fade at the cuts) of a song."""
        length = self.meta.get(path, {}).get("length") or 0
        cut = self.trims.cut(path, length)
        if cut is None:
            return 0.0, length, False, 0.0
        start, end, _skip, fade = cut
        return start, end, end < length - 0.05, CUT_FADE if fade else 0.0

    def open_trim(self, paths, then=None, suggest=None):
        paths = [p for p in paths if p in self.meta]
        if not paths:
            return
        if self.trim_editor is not None:
            self.trim_editor.close()
        self.trim_editor = TrimEditor(self, paths[0], then, suggest) if len(paths) == 1 else TrimMany(self, paths)

    def silent_songs(self, kind):
        """Songs with a long silence at the end ("end") or the start ("start"), not trimmed yet."""
        return [p for p in silent_songs(self.loops, self.library, kind) if p in self.meta and not self.trims.get(p)]

    def trim_silent(self, kind):
        """The library check-up's Trim them…: each one in turn, the marks already on the silence."""
        songs = self.silent_songs(kind)
        if songs:
            self.open_trim([songs[0]], then=songs[1:], suggest=kind)

    def trim_changed(self, path):
        """A song was trimmed (or is whole again): the list, and the song that plays."""
        player = self.player
        if path == player.current:
            start, length, trimmed, cut_fade = self._cut_for(path)
            player.length, player.trimmed, player.cut_fade = length, trimmed, cut_fade
            if player.position < start - 0.3:
                player.seek(start)
        self._rebuild_rows()

    def _trim_step(self):
        """(Every tick.) A trimmed song: skip its part in the middle, fade out before a cut, stop where it's trimmed
        (on the dot: a timer for the last bit)."""
        player = self.player
        path = player.current
        if path is None or not player.is_playing:
            return
        cut = self.trims.cut(path, self.meta.get(path, {}).get("length"))
        if cut is None:
            return
        start, end, skip, fade = cut
        pos = player.position
        looper = player.looper
        looping = looper is not None and player.looping and looper.looping
        if start and pos < start - 0.5 and not looping:
            player.seek(start)              # (sought before where it starts)
            return
        at = None
        if skip is not None and not looping and skip[0] - 0.25 - CUT_FADE <= pos < skip[1] - 0.1:
            if pos >= skip[0] - 0.02:
                player.seek(skip[1])
                player.glide("cut", 1.0)
                return
            at = skip[0]
        elif player.trimmed and pos >= end - 0.25 - CUT_FADE:
            at = end
        if at is None:
            return
        if fade and player.cut_fade:
            player.glide("cut", 0.0, max(0.05, at - pos))
        if at - pos < 0.25 and self._trim_job is None:
            self._trim_job = self.root.after(max(1, int((at - pos) * 1000)), self._trim_check)

    def _trim_check(self):
        self._trim_job = None
        if self.player.finished():
            self._song_end()
        else:
            self._trim_step()

    # ---------------------------------------------------------- the row under the play buttons
    def _load_row_buttons(self, saved):
        """As saved; a button that's new since then goes in ⋯ until it's ticked."""
        known = [part for part, _n, _i in OPTIONS]
        if not isinstance(saved, dict) or not isinstance(saved.get("order"), list):
            return                                      # (the first time: as it comes)
        order = [part for part in saved["order"] if part in known]
        order = list(dict.fromkeys(order)) + [part for part in known if part not in order]
        shown = saved.get("shown") if isinstance(saved.get("shown"), list) else []
        self.row_buttons = {"order": order, "shown": [part for part in order if part in shown]}

    def row_order(self):
        known = [part for part, _n, _i in OPTIONS]
        order = [part for part in self.row_buttons["order"] if part in known]
        return order + [part for part in known if part not in order]

    def set_row_buttons(self, order, shown):
        """From Which buttons show… (one choice for every layout)."""
        self.row_buttons = {"order": list(order), "shown": [part for part in order if part in shown]}
        self.arranger.place_options()
        self._save_state()

    def option_lit(self, part):
        """Is this button on now (so it shows in the row, also when it's normally in ⋯)?"""
        button = self.arranger.parts.get(part)
        return isinstance(button, IconButton) and button.lit

    def _options_changed(self):
        """(A button in the row lit up or went out.)"""
        if self._options_job is None and "more" in self.arranger.parts:
            self._options_job = self.root.after_idle(self._place_options)

    def _place_options(self):
        self._options_job = None
        self.arranger.place_options()

    def _window_resized(self, event):
        """Wider: more buttons fit in the row (narrower: fewer)."""
        if event.widget is not self.root or "more" not in self.arranger.parts:
            return
        if self.arranger.options_now()[0] != getattr(self.arranger, "in_row", None):
            self._options_changed()

    def show_more(self, dot):
        """⋯: a dot while a button in it is on."""
        more = self.arranger.in_more
        names = {part: name for part, name, _i in OPTIONS}
        self.more_btn.text = "More: " + ", ".join(names[part] for part in more) if more else "Which buttons show…"
        self.more_dot.configure(bg=ACCENT)
        if dot:
            self.more_dot.place(relx=1, x=-5, y=4, anchor="ne")
        else:
            self.more_dot.place_forget()

    def anchor_button(self, button):
        """Where a menu or panel of this button opens: at the button, or at ⋯ when it's in there."""
        return button if button.winfo_ismapped() else self.more_btn

    def open_more(self):
        if self.more_menu is not None:
            self.more_menu.close()
            return
        self.more_menu = MoreMenu(self)

    def row_menu(self, x, y):
        menu = tk.Menu(self.root, tearoff=False)
        menu.add_command(label="Which buttons show…", command=self.open_row_buttons)
        menu.tk_popup(x, y)

    def open_row_buttons(self):
        if self.row_window is not None:
            self.row_window.lift()
        else:
            self.row_window = RowButtons(self)

    # ---------------------------------------------------------- the endless loop
    def loop_wanted(self):
        """Should songs loop now? (∞, or Music for a game plays and that's chosen.)"""
        return self.loop_on or (self.loops.game and self.game_music.game is not None)

    def set_loop(self, on, most=None):
        """∞ on or off; most: "forever", "2" or "10m" (how long it loops)."""
        if most is not None and most in LOOP_MOST:
            self.loops.set_choice(most=most)
        self.loop_on = bool(on)
        looper = self.player.looper
        if looper is not None:
            with self.player.equalizer.lock():
                if not self.loop_wanted():
                    looper.finish()                     # (the song goes on to its own end)
                else:
                    self._loop_rules(looper)
        if self.loop_on and self._loop_tried == self.player.current and looper is None:
            self._loop_tried = None                     # (try again: it may have been off before)
        self.show_loop()
        self.plugins.emit("loop_changed", self.loop_info())

    def set_loop_fade(self, on):
        self.loops.set_choice(fade=bool(on))
        if self.player.looper is not None:
            with self.player.equalizer.lock():
                self.player.looper.fade_after = bool(on)

    def _loop_rules(self, looper):
        """How long it loops, as chosen (in the equalizer's lock)."""
        most = self.loops.most
        looper.looping = True
        looper.times = 2 if most == "2" else None
        looper.until = time.monotonic() + 600 if most == "10m" else None
        looper.fade_after = self.loops.fade

    def loop_info(self):
        """{"on", "pass", "most", "wanted"} for Now playing (also in OBS)."""
        looper = self.player.looper
        playing = looper is not None and self.player.looping and looper.looping
        return {"on": bool(playing), "pass": looper.passes if playing else 0, "most": self.loops.most,
                "wanted": self.loop_wanted()}

    def _loop_step(self):
        """(Every tick.) Start the loop of the song that plays, once its loop and its sound are there."""
        player = self.player
        player.loop_step()
        path = player.current
        looper = player.looper
        if looper is not None:
            if self.up_next and looper.looping and looper.state == "on":   # a request waits for this loop to end
                with player.equalizer.lock():
                    looper.times, looper.until, looper.fade_after = looper.passes, None, True
            if self._ticks % 5 == 0:
                self.show_loop()
            return
        if not self.loop_wanted() or path is None or not player.is_playing or self._loop_tried == path:
            return
        loop = self.loops.loop(path)
        cut = self.trims.cut(path, self.meta.get(path, {}).get("length"))
        if loop is not None and cut is not None and not (cut[0] <= loop[0] and loop[1] <= cut[1]):
            self._loop_tried = path             # (the loop isn't inside the part that's played)
            if self.loop_on:
                self._flash("The loop of this song is outside the part it's trimmed to")
            return
        if loop is None:
            if self.loops.known(path):
                self._loop_tried = path
                if self.loop_on:
                    self._flash("No loop found in this song")
            elif path not in self._loop_asked and self.analyzer.loop(path, urgent=True):
                self._loop_asked.add(path)
            return
        if player.position > loop[1] + 1 and not self.loop_on:
            return                                      # (Music for a game: this one is past its loop already)
        if self._loop_pcm is not None and self._loop_pcm[0] == path and self._loop_pcm[1] == tuple(player.audio_format):
            self._loop_tried = path
            if player.start_loop(self._loop_pcm[2], *loop):
                with player.equalizer.lock():
                    self._loop_rules(player.looper)
            self.show_loop()
        elif self._loop_whole != path:
            self._loop_pcm = None
            if self.analyzer.whole(path, player.audio_format):
                self._loop_whole = path

    def _feed_loops(self):
        """Listen for loops in the background, a song at a time, after everything else."""
        if not self.loops.background or self._loop_todo is False or self.scanning or self._level_pending \
                or self._mood_pending or self._better_pending or self._loop_asked:
            return
        now = time.monotonic()
        for path, since in list(self._loop_pending.items()):
            if now - since > 300:
                del self._loop_pending[path]
        if self._loop_pending:
            return
        if self._loop_todo is None:
            self._loop_todo = iter(list(self.library))
        while True:
            path = next(self._loop_todo, None)
            if path is None:
                self._loop_todo = False
                return
            m = self.meta.get(path)
            if m and not self.loops.known(path) and self.loops.wanted(path, m) and m["length"] <= MAX_LEVEL_SECONDS:
                if self.analyzer.loop(path):
                    self._loop_pending[path] = now
                else:
                    self._loop_todo = False
                return

    def listen_again(self, path):
        """Listen again for the loop of one song, more thorough (see loops.find): right away."""
        if path is None or path not in self.meta:
            return
        if self.analyzer.loop(path, urgent=True, again=True):
            self._loop_asked.add(path)
            self._flash("Listening again for a loop…")
            if self.loop_editor is not None and self.loop_editor.path == path:
                self.loop_editor.listening_again()

    def listen_again_all(self):
        """Listen again to every song without a loop, in the background, one at a time, after everything else."""
        self._again_todo = self.loops.again_todo(self.library)
        self._feed_again()
        return len(self._again_todo)

    def again_left(self):
        """How many songs Listen again for all still has to do (None: not asked)."""
        return None if self._again_todo is None else len(self._again_todo) + len(self._loop_pending)

    def _feed_again(self):
        if not self._again_todo or self.scanning or self._level_pending or self._mood_pending or self._better_pending \
                or self._loop_asked or self._loop_pending:
            return
        while self._again_todo:
            path = self._again_todo.pop(0)
            m = self.meta.get(path)
            if m and m.get("length", 0) <= MAX_LEVEL_SECONDS and (self.loops.get(path) or {}).get("how") == "nothing":
                if self.analyzer.loop(path, again=True):
                    self._loop_pending[path] = time.monotonic()
                else:
                    self._again_todo.insert(0, path)
                return

    def show_loop(self):
        """The ∞ button: lit while songs loop, and what it does by the mouse."""
        if not hasattr(self, "loop_btn"):
            return
        info = self.loop_info()
        if info["on"]:
            most = {"forever": "∞", "2": "2", "10m": "10 minutes"}[info["most"]]
            text = f"Endless loop: loop {info['pass']} of {most}"
        else:
            text = "Endless loop: " + ("on" if info["wanted"] else "off")
        self.loop_btn.tell(text, info["wanted"])

    def _loop_button(self):
        """∞: on; pressed again: how long, the loop of this song, a fade, or off."""
        if not self.loop_on:
            self.set_loop(True)
            return
        self.loop_menu()

    def loop_menu(self, x=None, y=None):
        menu = self._loop_menu = tk.Menu(self.root, tearoff=False)
        most = tk.StringVar(menu, self.loops.most if self.loop_on else "off")
        for key, label in LOOP_MOST.items():
            menu.add_radiobutton(label=label, variable=most, value=key, command=lambda k=key: self.set_loop(True, k))
        menu.add_radiobutton(label="Off", variable=most, value="off", command=lambda: self.set_loop(False))
        menu.add_separator()
        menu.add_command(label="The loop of this song…", state="normal" if self.player.current else "disabled",
                         command=lambda: self.open_loop_editor(self.player.current))
        if self.player.current and (self.loops.get(self.player.current) or {}).get("how") == "nothing":
            menu.add_command(label="Listen again for a loop", command=lambda: self.listen_again(self.player.current))
        fade = tk.BooleanVar(menu, self.loops.fade)
        menu.add_checkbutton(label="Then fade out after the last loop", variable=fade,
                             command=lambda: self.set_loop_fade(fade.get()))
        self._loop_menu_vars = (most, fade)
        if x is None:
            btn = self.anchor_button(self.loop_btn)
            x, y = btn.winfo_rootx(), btn.winfo_rooty() - 10
        menu.tk_popup(x, y)

    def open_loop_editor(self, path):
        if path is None or path not in self.meta:
            return
        if self.loop_editor is not None:
            self.loop_editor.close()
        self.loop_editor = LoopEditor(self, path)

    def look_for_better_again(self):
        self.better.again()
        self._better_todo = None
        self._feed_better()

    def better_progress(self):
        """(songs looked at, songs to look at), without the Steam soundtracks."""
        todo = [p for p in self.library if self.better.wanted(p)]
        return sum(1 for p in todo if p in self.better.songs), len(todo)

    def _feed_better(self):
        """Look at a song or two at a time, once the Better versions window was opened."""
        if not self.better.on or self._better_todo is False or self.scanning:
            return
        if self._tail_asked is not None and self._tail is None and self._tail_asked == self.player.current:
            return
        now = time.monotonic()
        for path, since in list(self._better_pending.items()):
            if now - since > 120:
                del self._better_pending[path]      # (dropped by the helper: asked again another time)
        if self._better_todo is None:
            self._better_todo = iter(list(self.library))
        while len(self._better_pending) < 2:
            path = next(self._better_todo, None)
            if path is None:
                if not self._better_pending:
                    self._better_todo = False
                    self.better.looked = time.time()
                    self.better.save(force=True)
                return
            if path in self.meta and self.better.wanted(path) and not self.better.known(path):
                if not self.analyzer.quality(path):
                    self._better_todo = False
                    return
                self._better_pending[path] = now

    def use_better(self, old, new, recycle=False):
        """Use `new` instead of `old` everywhere: playlists (same spot), Up next, Favourites, plays, moods, Twitch likes
        (and what other plugins keep, through "songs_moved"). recycle: the old file goes to the Recycle Bin, else it
        stays where it is, only left out of the library. Steam's files are never touched. Returns True if it's done."""
        if old == new or is_steam(old) or not os.path.exists(new):
            return False
        if new not in self._known:
            return False
        own = self.moods.own.get(old)
        if own is not None and new not in self.moods.own:
            self.moods.own[new] = own
            self.moods._changed()
        removed, failed = self.merge_duplicates([(new, [old])], recycle)
        if failed:
            return False
        self.better.forget([old])
        self.plugins.emit("songs_moved", {old: new})
        self.plugins.emit("library_changed")
        return bool(removed)

    def mark_not_duplicates(self, paths):
        self.not_duplicates.append(set(paths))
        write_json(self._not_dupes_file, {"version": 1, "groups": [sorted(g) for g in self.not_duplicates]})

    def playlist_count(self, path):
        return sum(1 for tracks in self.playlists.values() if path in tracks)

    def merge_duplicates(self, plan, recycle):
        """Clean up copies. plan: [(path to keep, [copies to drop])].
        recycle: move the copies' files to the Recycle Bin (else they only
        leave the library, and stay out of it). Playlists, Up next and the
        listening history switch to the kept copy.
        Returns (copies removed, [copies whose file couldn't be recycled])."""
        keep_for = {drop: keep for keep, drops in plan for drop in drops if drop != keep}
        if not keep_for:
            return 0, []
        failed = []
        if recycle:
            playing = self.player.current in keep_for
            if playing:
                self.player.release()   # close the file, so it can be moved
                self.stop()
            done = set(to_recycle_bin(list(keep_for)))
            failed = [p for p in keep_for if p not in done and os.path.exists(p)]
            for p in failed:
                del keep_for[p]
        self._use_instead(keep_for)
        self.doubles.replace(keep_for)
        self._remove_from_library(list(keep_for), remember=not recycle)
        self._refresh_playlist_nav()
        self._update_queue_nav()
        self._save_state()
        self._refresh_settings()
        return len(keep_for), failed

    def _use_instead(self, keep_for):
        """{copy: the one to use}: playlists, Up next, favourites and the listening history switch over."""
        for name, tracks in self.playlists.items():
            seen, merged = set(), []
            for p in tracks:
                p = keep_for.get(p, p)
                if p not in seen:
                    seen.add(p)
                    merged.append(p)
            tracks[:] = merged
        self.up_next[:] = [keep_for.get(p, p) for p in self.up_next]
        for drop, keep in keep_for.items():
            entry = self.history.songs.pop(drop, None)
            if entry:
                target = self.history.songs.setdefault(keep, [0, 0])
                target[0] += entry[0]
                target[1] = max(target[1], entry[1])
        self.history.save()
        self.listens.replace(keep_for)
        for drop, keep in keep_for.items():
            self.favourites.replace(drop, keep)
        self.favourites.save()
        self._history_lists.clear()

    # --------------------------------------------------- the same song in two formats
    def _hide_doubles(self):
        """Show a song only once if it's there in two formats: the best one."""
        self._doubles_due = False
        pairs = find_pairs(self.meta, self.library)
        for group in self.not_duplicates if pairs else ():      # the user wants both of these
            for path in group:
                if pairs.get(path) in group:
                    del pairs[path]
        if self.player.current in pairs:
            del pairs[self.player.current]
            self._doubles_later = True
        self.doubles.checked = not self._doubles_later
        if not pairs:
            self.doubles.save()
            return
        self.doubles.hide(pairs, self.meta)
        self._use_instead(pairs)

        def update():
            self._remove_from_library(list(pairs), remember=False)
            best = set(pairs.values())
            self._show_details({p: self.meta[p] for p in best if self.doubles.fill(p, self.meta[p]) != self.meta[p]})
            for key in {self.track_album[p] for p in best}:
                if not self.covers.has_cover(key):
                    songs = [p for p in self.album_rows[key] if p in best]
                    if self.covers.reload(key, [self.doubles.copy_of(p) for p in songs[:3]]):
                        self._apply_album_cover(key)
        self._rebuild_in_place(update)
        self._lists_changed(ADDED, NEVER)
        self._update_queue_nav()
        self._flash(f"{plural(len(pairs))} hidden: you have {'it' if len(pairs) == 1 else 'them'} in better quality", 8000)
        self.plugins.emit("library_changed")
        self.covers.save_thumb_cache(self.album_rows)
        self._save_state()
        self._refresh_settings()

    def _show_copies(self, paths):
        """Hidden copies go back in the library."""
        self.doubles.release(paths)
        if paths:
            self.scan(iter(paths))

    def _show_lost_copies(self):
        """The better one is gone (not just on a drive that's unplugged): its copy takes over again."""
        if self.scanning:
            return          # (called again when every song is loaded)
        lost = {p: entry["best"] for p, entry in self.doubles.songs.items()
                if entry["best"] not in self.meta and entry["best"] not in self.excluded and is_there(p)
                and not is_there(entry["best"])}
        if lost:
            self._use_instead({best: p for p, best in lost.items()})
            self._show_copies(list(lost))

    def toggle_best(self):
        """Settings › Library: show a song once, or in every format."""
        if self.best_var.get():
            self._doubles_due = True
        else:
            borrowed = {entry["best"] for entry in self.doubles.songs.values() if entry["lends"]}
            self._show_copies(list(self.doubles.songs))
            details = {}
            for path in borrowed & self._known:
                try:
                    entry = self.cache.get(path, os.stat(path))
                except OSError:
                    continue
                details[path] = entry["meta"] if entry else read_metadata(path)
            if details:
                self._show_details(details)
        self._save_state()
        self._refresh_settings()

    def _remove_from_playlist(self, name, paths):
        doomed = set(paths)
        tracks = self.playlists[name]
        tracks[:] = [p for p in tracks if p not in doomed]
        if self.view == name:
            self._rebuild_rows()
        self._save_state()

    def remove_selected(self):
        paths = self._selected_paths()
        if not paths:
            return
        if self.view in (FAVOURITES, FORGOTTEN):
            self.remove_favourites(paths)
        elif is_mood(self.view):
            self.set_mood(paths, self.view[1], False)
        elif self.view is LIBRARY or is_album(self.view) or is_artist(self.view) or is_smart(self.view) or \
                is_check(self.view) or self.view in (ADDED, NEVER, REDISCOVER):
            self._remove_from_library(paths)
        elif self.view == QUEUE:
            self.unqueue(paths)
        elif self.view in HISTORY_VIEWS:
            self.history.forget(paths)
            self.listens.forget(paths)
            doomed = set(paths)
            for view in HISTORY_VIEWS:
                if view == self.queue_src and view in self._history_lists:   # playing from it: keep its order
                    self._history_lists[view] = [p for p in self._history_lists[view] if p not in doomed]
                else:
                    self._history_lists.pop(view, None)
            self._rebuild_rows()
            self._flash(f"Removed {plural(len(paths))} from your listening history")
        else:
            self._remove_from_playlist(self.view, paths)

    def _selected_paths(self):
        """Selected songs, in the order they appear in the table."""
        selected = set(self.tree.selection())
        return [p for p in self.rows if p in selected]

    def clear_queue(self):
        self.up_next.clear()
        self._queue_changed("Up next cleared")

    def clear_playlist(self, name):
        if self.playlists.get(name) and messagebox.askyesno(
                "Clear playlist", f"Remove all songs from “{name}”?\n\nThey stay in All music."):
            self.playlists[name].clear()
            if self.view == name:
                self._rebuild_rows()
            self._save_state()

    def clear_library(self):
        """Remove every song and music folder (playlists are kept)."""
        self.stop()
        self.folders.clear()
        self.excluded.clear()
        self._save_excluded()
        self.doubles.release(list(self.doubles.songs))
        self.library.clear()
        self._known.clear()
        self.meta.clear()
        self._search_text.clear()
        self.track_album.clear()
        self.groups.learn(())
        self.album_rows.clear()
        self.artist_rows.clear()
        self.track_artists.clear()
        self._artist_infos.clear()
        self._series_cache.clear()
        self.covers.clear()
        self.loader.cancel()
        self._after_scan = []
        self._unloaded_saved = []
        self._resume = self._early = None
        self._held = []
        self._rebuild_rows()
        self._update_now_playing()
        self._save_state()

    # ------------------------------------------------------------ playback
    def _queue(self):
        """The list the music is playing from (All music, an album or a playlist)."""
        if self._wait_for_list():
            return []
        if self.queue_src in GRIDS or self.queue_src == QUEUE or not self._valid_view(self.queue_src):
            self.queue_src = LIBRARY
        return self._view_paths(self.queue_src)

    def play_path(self, path, source, queued=False, skip_with=None):
        """Play a song; next/previous then move through `source` (a view).

        queued=True: the song comes from Up next. The list that was playing
        (and the place in it) is kept, so it carries on once Up next is empty.

        skip_with: self.next or self.previous, if it isn't a song the user picked.
        When it can't be played, the one after (or before) it is tried.
        Returns False if it can't be played.
        """
        fade, self._fade_next = self._fade_next, 0.0
        if path not in self.meta:
            return False
        self._skip_with = skip_with
        if self.player.current is not None and self.player.current not in self._broken:
            self._played_last = self.player.current
        start, length, trimmed, cut_fade = self._cut_for(path)
        try:
            self.player.load_and_play(path, start=start, length=length, gain=self._gain_for(path), fade_in=fade,
                                      trimmed=trimmed, cut_fade=cut_fade)
        except Exception as exc:
            self._broken.add(path)
            if skip_with is None:
                self._show_cant_play(path, exc)
            return False
        self._playing_queued = queued
        if not queued:
            self._carry_on = None
            self.queue_src = source
            queue_list = self._queue()
            if path in queue_list:
                self._queue_pos = queue_list.index(path)
        if self.tree.exists(path):
            self.tree.selection_set(path)
            self.tree.focus(path)
            self.tree.see(path)
        self._new_song_started(path)
        self._update_now_playing()
        self._notify_song(path)
        self._save_state()  # remember the song in case the app is closed unexpectedly
        return True

    @staticmethod
    def _show_cant_play(path, exc):
        # ("Out of memory" is what the sound library says when it finds no music in a file.)
        reason = exc
        try:
            if not os.path.getsize(path):
                reason = "This file is empty. Maybe a download or copy broke off."
            elif "out of memory" in str(exc).lower() or "corrupt" in str(exc).lower():
                reason = "There's no playable music in this file. It may be damaged."
        except OSError:
            reason = "The file isn't there any more."
        messagebox.showerror("Can't play file", f"{os.path.basename(path)}\n\n{reason}")

    def _cant_play(self, path, exc):
        """The song that was skipped to can't be loaded: nothing plays now."""
        self._broken.add(path)
        self._update_now_playing()
        if self._skip_with is not None:
            self.root.after_idle(self._skip_with)
        else:
            self._show_cant_play(path, exc)

    def _skipping(self):
        """Songs couldn't be played: say so. False if it's time to give up."""
        n = len(self._broken)
        if n:
            name = self.meta.get(next(iter(self._broken)), {}).get("title", "a song")
            self._flash(f"Skipped “{name}”: it can't be played" if n == 1 else
                        f"Skipped {plural(n)} that can't be played", 8000)
        if n < MOST_SKIPPED:
            return True
        self._broken.clear()
        self.stop()
        self._flash("The music stopped: these songs can't be played", 8000)
        return False

    def _play_from_view(self, path):
        """Play a song the user picked in the current view."""
        if self.view == QUEUE:
            # Picked from Up next: play it now and take it out of Up next.
            self.play_queued(path)
        else:
            self.play_path(path, self.view)

    def play_selected(self):
        sel = self._selected_paths()
        if sel:
            self._play_from_view(sel[0])

    def _on_double_click(self, event):
        # Ignore double-clicks on the column headers (those sort instead).
        if self.tree.identify_region(event.x, event.y) == "cell":
            self.play_selected()

    def play_pause(self):
        if self.player.current is None or not (self.player.is_playing or self.player.paused):
            if self._soon_plays():
                self.next()
                self._update_play_button()
                return
            # Nothing loaded (or stopped): start the selection or the first song.
            sel = self._selected_paths()
            if sel:
                self._play_from_view(sel[0])
            elif self.rows:
                self._play_from_view(self.rows[0])
            elif self.up_next or self._queue():
                self.next()  # e.g. in the Albums grid: carry on with Up next / the list
        else:
            self.player.toggle_pause()
        self._update_play_button()

    def stop(self):
        self.ending.stopped()
        self.player.stop()
        self.player.current = None
        self._update_now_playing()

    def preview(self, path, ended=None, seconds=30):
        """Play a short sound file (a piece of a song to listen to first) on the same output and volume. The
        music pauses meanwhile and goes on after, unless the user started something else. ended() once it's over.
        False if it can't be played."""
        self.stop_preview(resume=False)
        resume = self.player.is_playing
        try:
            self.player.play_preview(path, seconds)
        except Exception:
            return False
        if resume:
            self.player.toggle_pause(soft=False)
            self._update_play_button()
        self._preview = {"resume": resume, "song": self.player.current, "ended": ended}
        return True

    def stop_preview(self, resume=True):
        """Stop the preview, if one plays; the music goes on if it was playing before."""
        preview, self._preview = self._preview, None
        if preview is None:
            return
        self.player.stop_preview()
        if resume and preview["resume"] and self.player.current == preview["song"] and self.player.paused:
            self.player.toggle_pause()
            self._update_play_button()
        if preview["ended"] is not None:
            preview["ended"]()

    def _preview_step(self):
        """In the tick: the preview is over, or the user started the music (then that goes on)."""
        if self._preview is not None:
            if self.player.is_playing:
                self.stop_preview(resume=False)
            elif not self.player.previewing:
                self.stop_preview()

    def _current_pos(self, queue_list):
        """Position of the current song in the list, or where it used to be."""
        current = self.player.current
        if self._carry_on is not None:
            return self._carry_on       # (another list was chosen to carry on with: see gamemusic.py)
        if self._playing_queued:
            return self._queue_pos      # an Up next song: carry on after the list's last song
        if current in queue_list:
            return queue_list.index(current)
        if current is not None:
            return self._queue_pos - 1  # current song was removed from the list
        return self._queue_pos          # stopped: carry on from the last song

    def next(self, auto=False):
        """The next song. Ones that can't be played are skipped."""
        if self._wait_for_list(self._next_auto if auto else self.next):
            return
        if not auto:
            self._leave_song()
        elif not self._broken:
            self._leaving = None
        while self._skipping() and not self._play_next(auto):
            pass

    def _leave_song(self):
        """The user skips the song that's playing: for plugins, see _new_song_started."""
        listen, path = self._listen, self.player.current
        self._leaving = None if path is None or listen is None or listen[0] != path else \
            (path, max(listen[1], self.player.position))

    def _play_next(self, auto):
        """True: a song plays, or there's nothing more to play. False: it can't be played."""
        if self._soon_plays():
            return self._soon_next()
        # Up next always goes first.
        queued = self._take_from_queue()
        if queued is not None:
            played = self.play_path(queued, self.queue_src, queued=True, skip_with=self._next_auto)
            self._queue_changed()
            return played
        queue_list = self._queue()
        if all(p in self._broken for p in queue_list):
            self.stop()
            return True
        if self.shuffle.get() and len(queue_list) > 1:
            return self.play_path(self._shuffled(1)[0], self.queue_src, skip_with=self._next_auto)
        nxt = self._current_pos(queue_list) + 1
        while nxt < len(queue_list) and queue_list[nxt] in self._broken:
            nxt += 1
        if nxt >= len(queue_list):
            if auto and self.repeat.get() == "off":
                self.stop()
                return True
            nxt = next(i for i, p in enumerate(queue_list) if p not in self._broken)
        return self.play_path(queue_list[nxt], self.queue_src, skip_with=self._next_auto)

    def _next_auto(self):
        self.next(auto=True)

    def _shuffled(self, count):
        """The songs that come next in shuffle: at least one, at most this many, and never more than half of the
        list (or a short one would always play in the same order). They stay the same until they're played."""
        songs, current = self._queue(), self.player.current
        about = (self.queue_src, len(songs))
        if about != self._plan_for:         # another list, or songs came or went
            there = set(songs)
            self._plan, self._plan_for = [p for p in self._plan if p in there], about
        plan = self._plan = [p for p in self._plan if p != current and p in self.meta and p not in self._broken]
        if self.shuffle_how == "rounds":
            return self._from_round(songs, plan, count)
        while len(plan) < min(count, max(1, len(songs) // 2)):
            avoid = {current, self._played_last, *plan}
            for _ in range(30):             # (usually the first one is fine: much faster than making a list)
                pick = random.choice(songs)
                if pick not in avoid and pick not in self._broken:
                    break
            else:
                fine = [p for p in songs if p not in self._broken and p not in plan]
                fine = [p for p in fine if p not in avoid] or [p for p in fine if p != current] or fine
                if not fine:
                    break
                pick = random.choice(fine)
            plan.append(pick)
        return plan[:count] or songs[:1]

    # ---------------------------------------------------- shuffle in rounds (227)
    def round_key(self, view=None):
        """The name a list's round is kept under."""
        return json.dumps(view_to_json(self.queue_src if view is None else view), sort_keys=True)

    def _from_round(self, songs, plan, count):
        """In rounds: the next songs are ones of the list that haven't played in this round. When every song has played,
        the songs planned next are those of the next round (it starts when the first of them does: see _mark_round), not
        with the songs that ended this one. Never more than half of the list is planned ahead."""
        key, current = self.round_key(), self.player.current
        done = self.rounds.played(key)
        still = [p for p in songs if p not in done]
        if still:                           # (planned in another list, where it played since)
            plan[:] = [p for p in plan if p not in done]
        want = min(count, max(1, len(songs) // 2))
        if len(plan) >= want:
            return plan[:count]
        taken = {current, *plan}
        left = [p for p in still if p not in taken and p not in self._broken]
        if not left and not plan:           # the round is over: the next one
            ending = set(self.rounds.last(key)) | {self._played_last}
            left = [p for p in songs if p not in taken and p not in ending and p not in self._broken] \
                or [p for p in songs if p not in taken and p not in self._broken] or songs[:1]
        if self.unplayed_first:
            never = [p for p in left if not self.history.plays(p)]
            others = [p for p in left if self.history.plays(p)]
            random.shuffle(never)
            random.shuffle(others)
            picks = never + others
        else:
            picks = random.sample(left, min(len(left), want - len(plan)))
        plan.extend(picks[:max(0, want - len(plan))])
        return plan[:count] or songs[:1]

    def round_progress(self, view=None):
        """(played in this round, songs in the list), or None when shuffle isn't in rounds."""
        if self.shuffle_how != "rounds":
            return None
        songs = self._queue() if view is None else self._view_paths(view)
        return self.rounds.progress(self.round_key(view), songs) if songs else None

    def _mark_round(self, path):
        """A song started: it counts for the round of the list it's in (also skipped, or played by hand)."""
        if self.shuffle_how != "rounds" or self._wait_for_list():
            return
        songs = self._queue()
        if path in songs:
            key = self.round_key()
            done, total = self.rounds.progress(key, songs)
            if total and done >= total:     # every song has played: this one starts the next round
                self.rounds.new_round(key, songs)
                self._flash(f"⤮ Every song of {self.source_name()} has played: a new round starts.", 6000)
            self.rounds.mark(key, path)
            self._save_rounds_soon()

    def _save_rounds_soon(self):
        if self._rounds_save is None:
            def save():
                self._rounds_save = None
                self.rounds.save()
            self._rounds_save = self.root.after(5000, save)

    def start_round_over(self, parent=None):
        """Every song of the list that plays is new again (asks first)."""
        name = self.source_name()
        if not messagebox.askyesno("Start the round over", f"Every song of {name} is new again in shuffle: songs that played "
                                   "in this round can come again.", parent=parent or self.root):
            return
        self.rounds.start_over(self.round_key())
        self._save_rounds_soon()
        self._plan.clear()
        self._flash(f"A new round of {name}")

    def set_shuffle_how(self, how):
        if how != self.shuffle_how:
            self.shuffle_how = how
            self._plan.clear()
            self._save_state()
            self._flash("Shuffle: in rounds" if how == "rounds" else "Shuffle: any song each time")

    def set_unplayed_first(self, on):
        self.unplayed_first = bool(on)
        self._plan.clear()
        self._save_state()

    def _upcoming(self):
        """The song that will play after this one (None: the music will stop),
        without changing anything."""
        current = self.player.current
        if self._wait_for_list():
            return None
        if self._soon_plays():
            return next((p for p in self.soon.plan if p in self.meta and p not in self._broken), None)
        if self.ending.on:
            return None
        if self.repeat.get() == "one" and current:
            return current
        for path in self.up_next:
            if path in self.meta:
                return path
        queue_list = self._queue()
        if not queue_list:
            return None
        if self.shuffle.get() and len(queue_list) > 1:
            return self._shuffled(1)[0]
        nxt = self._current_pos(queue_list) + 1
        if nxt >= len(queue_list):
            if self.repeat.get() == "off":
                return None
            nxt = 0
        return queue_list[nxt]

    def _new_song_started(self, path):
        """A song was just loaded: reset the per-song state, and get the volume
        levelling of this song and the next one ready."""
        self.ending.new_song(path)
        self._log_listen()
        leaving, self._leaving = self._leaving, None
        if leaving is not None and leaving[0] != path and self.plugins.enabled:
            m = self.meta.get(leaving[0], {})
            self.plugins.emit("song_skipped", {"path": leaving[0], "title": m.get("title", ""),
                                               "artist": m.get("artist", ""), "album": m.get("album", ""),
                                               "length": m.get("length", 0), "heard": leaving[1]})
        # (a song opened from outside the library isn't counted: not in the history, Most played or the stats)
        self._listen = None if path in self.outside else [path, 0.0, False, False, time.time()]
        if self._doubles_later:
            self._doubles_later, self._doubles_due = False, True
        if self.plugins.enabled:
            m = self.meta.get(path, {})
            self.plugins.emit("song_started", {"path": path, "title": m.get("title", ""),
                                               "artist": m.get("artist", ""), "album": m.get("album", ""),
                                               "length": m.get("length", 0), "playing": True})
        self._tail = self._tail_asked = None
        if path in self._plan:
            self._plan.remove(path)
        self._mark_round(path)
        upcoming = self._upcoming()
        READ_AHEAD.ask(upcoming)        # (so a skip to it, or the next song, starts at once)
        if self.levelling.get():
            for p in {path, upcoming}:
                self._measure_soon(p)

    def _gain_for(self, path):
        """Volume levelling for a song, as a volume factor (1.0 = unchanged)."""
        if not self.levelling.get():
            return 1.0
        return 10 ** (self.loudness.gain_db(path) / 20)

    # ---------------------------------------------------- listening history
    def _count_listening(self, seconds):
        """Called every tick: counts how long the current song has been heard."""
        listen = self._listen
        if listen is None or listen[0] != self.player.current or not self.player.is_playing:
            return
        listen[1] += seconds
        length = self.meta[listen[0]]["length"] if listen[0] in self.meta else 0
        if not listen[2] and listen[1] >= min(HEARD_SECONDS, length * PLAY_FRACTION or HEARD_SECONDS):
            listen[2] = True
            self.history.heard(listen[0])
            self._history_changed()
        if not listen[3] and listen[1] >= min(PLAY_SECONDS, length * PLAY_FRACTION or PLAY_SECONDS):
            listen[3] = True
            self.history.played(listen[0])
            self._history_changed()

    # ---------------------------------------------------- listening stats
    def _seed_listens(self):
        """The first time: start the stats log from the play counts kept so far
        (each song at the time it was last heard)."""
        if not self.listens.fresh:
            return
        entries = []
        for path, (plays, last) in self.history.songs.items():
            if last:
                length = self.meta[path]["length"] if path in self.meta else 0
                entries.append([round(last), path, round((length or 200) * (plays or 0.3)), plays])
        self.listens.seed(entries)

    def _log_listen(self):
        """The song that was playing is done: log how long it was listened to."""
        listen = self._listen
        if listen is None or len(listen) < 5:
            return
        self._listen = None
        self._seed_listens()
        self.listens.add(listen[4], listen[0], listen[1], 1 if listen[3] else 0)
        if self.view == STATS:
            self._refresh_stats()

    def listens_now(self):
        """The listening log, with the song playing now counted so far."""
        self._seed_listens()
        entries = self.listens.entries
        listen = self._listen
        if listen is not None and len(listen) == 5 and listen[1] >= 5:
            entries = entries + [[listen[4], listen[0], listen[1], 1 if listen[3] else 0]]
        return entries

    def stats_album_of(self, path):
        album = self.track_album.get(path)
        return album if is_album(album) else None

    def view_for_stats_song(self, path):
        """Played from the stats: next/previous carry on in its album (or All music)."""
        album = self.track_album.get(path)
        return album if is_album(album) and album in self.album_rows else LIBRARY

    def _refresh_stats(self):
        self._stats_refreshed = time.monotonic()
        self.stats_panel.refresh()

    def _history_changed(self):
        self._lists_changed(RECENT, MOST, NEVER, REDISCOVER, FORGOTTEN)

    def _lists_changed(self, *views):
        """What these lists are made of changed: they're put together again (the user's own smart
        playlists too: they can look at anything)."""
        views = views + self._smart_views() + self._mood_views()
        for view in views:
            if view != self.queue_src:   # the list the music plays from keeps its order
                self._history_lists.pop(view, None)
        # The open list updates right away (unless the music plays from it, or
        # songs are being dragged), keeping its scroll position and selection.
        if self.view in views and self.view != self.queue_src and not self.drag.active:
            self._rebuild_in_place()

    def _rebuild_in_place(self, rebuild=None):
        """Fill the table again, keeping the scroll position and selection."""
        view, top, selected = self.view, self.tree.yview()[0], self.tree.selection()
        (rebuild or self._rebuild_rows)()
        if self.view == view:
            self.tree.yview_moveto(top)
            self.tree.selection_set([p for p in selected if self.tree.exists(p)])

    def _history_list(self, view):
        rows = self._history_lists.get(view)
        if rows is None and is_smart(view):
            rows = self._smart_songs(view[1])
            if self.library and not self.scanning:     # (while songs load, it's only known in part)
                self._history_lists[view] = rows
        if rows is None and is_check(view):
            rows = self._history_lists[view] = self.songs_to_check(view[1])
        if rows is None and is_folder(view):
            return self._pl_folder_songs(view[1])
        if rows is None and is_mood(view):
            rows = self.moods.songs(view[1], self.library, self.meta)
            if self.library and not self.scanning:
                self._history_lists[view] = rows
        if rows is None:
            make = {ADDED: self._recently_added, RECENT: self.history.recent, MOST: self.history.most,
                    FAVOURITES: self.favourites.newest_first, NEVER: self._never_played,
                    REDISCOVER: self._rediscover, FORGOTTEN: self._forgotten_favourites}[view]
            rows = self._history_lists[view] = make()
        return [p for p in rows if p in self.meta]

    def _recently_added(self):
        return self._newest_first([p for p in self.library if p in self.added.dates], ADDED_LIMIT)

    def _never_played(self):
        songs = self.history.songs
        return self._newest_first([p for p in self.library if p not in songs], None)

    def _rediscover(self):
        cutoff = time.time() - REDISCOVER_DAYS * 86400
        songs = [p for p, (plays, last) in self.history.songs.items()
                 if plays >= REDISCOVER_PLAYS and last < cutoff and p in self.meta]
        return sorted(songs, key=lambda p: (-self.history.plays(p), self.history.last_heard(p)))

    def _forgotten_favourites(self):
        cutoff = time.time() - FORGOTTEN_DAYS * 86400
        songs = [p for p in self.favourites.newest_first() if self.history.last_heard(p) < cutoff]
        return sorted(songs, key=self.history.last_heard)   # longest ago (or never) first

    def _newest_first(self, paths, limit):
        """Songs newest first, by batch: the songs of one folder added on the same
        day (an album, or a set of songs copied in together), each batch in track
        order. limit: about this many (the last batch is shown whole)."""
        dates = self.added.dates

        def batch(p):
            return os.path.dirname(p), time.localtime(dates.get(p, 0))[:3]

        batch_time = defaultdict(float)
        for p in paths:
            key = batch(p)
            batch_time[key] = max(batch_time[key], dates.get(p, 0))

        def order(p):
            m, key = self.meta[p], batch(p)
            return (-batch_time[key], key, m["discnumber"], m["tracknumber"] or 999,
                    m["album"].casefold(), os.path.basename(p).casefold())

        paths.sort(key=order)
        rows = []
        if limit is None:
            return paths
        for p in paths:
            if len(rows) >= limit and batch(p) != batch(rows[-1]):
                break
            rows.append(p)
        return rows

    def _check_added_dates(self):
        """New dates came in from the background: refresh Recently added (if it's
        not what's playing, whose order mustn't change under the music)."""
        if not self.added.take_new():
            return
        if self.added.busy:
            for view in (ADDED, NEVER):
                if view != self.queue_src:
                    self._history_lists.pop(view, None)   # refreshed once all are in
        else:
            self._lists_changed(ADDED, NEVER)

    def add_favourites(self, songs):
        new = self.favourites.add(songs)
        if new:
            self._flash("Added to Favourites" if len(songs) == 1 else f"Added {plural(new)} to Favourites")
        else:
            self._flash("Already in Favourites")
        self._favourites_changed()

    def remove_favourites(self, songs):
        gone = self.favourites.remove(songs)
        if gone:
            self._flash("Removed from Favourites" if gone == 1 else f"Removed {plural(gone)} from Favourites")
        self._favourites_changed()

    def toggle_favourite(self, songs=None):
        """Heart button / Ctrl+L: the selected songs (or the playing one) in or out of Favourites."""
        if songs is None:
            focused = self.root.focus_get() is self.tree
            songs = (self._selected_paths() if focused else []) or \
                ([self.player.current] if self.player.current else [])
        if not songs:
            return
        if any(p in self.outside for p in songs):
            self._flash("Move it into your library first: it was opened from outside it")
            return
        if all(p in self.favourites for p in songs):
            self.remove_favourites(songs)
        else:
            self.add_favourites(songs)

    def _favourites_changed(self):
        self._lists_changed(FAVOURITES, FORGOTTEN)
        self._update_heart()

    def _update_heart(self):
        path = self.player.current
        if path is None:
            self.heart.pack_forget()
            return
        on = path in self.favourites
        self.heart.configure(text="♥" if on else "♡", fg=ACCENT if on else MUTED)
        if not self.heart.winfo_ismapped():
            self.heart.pack(side="left", padx=(10, 0), pady=(2, 0))

    def clear_history(self, parent=None):
        if not self.history.songs:
            return
        if messagebox.askyesno("Clear listening history",
                               "Forget which songs you played and how often?\n\n"
                               "Recently played, Most played and the listening stats start over.", parent=parent or self.root):
            self.history.clear()
            self.listens.clear()
            self._history_lists.clear()
            if self.queue_src in HISTORY_VIEWS:
                self.queue_src = LIBRARY
            if self.view in HISTORY_VIEWS:
                self._rebuild_rows()
            self._flash("Listening history cleared")

    # ---------------------------------------------- crossfade and levelling
    def _handle_analysis(self):
        """Results from the helper process: loudness measurements and song ends."""
        for result in self.analyzer.results():
            if result[0] == "level":
                _, path, mtime, size, lufs = result
                self.loudness.put(path, mtime, size, lufs)
                self._level_urgent.discard(path)
                self._level_pending.discard(path)
                # The song that's starting was just measured: level it now (not
                # later on, when the jump in volume would be noticeable).
                if (path == self.player.current and self.levelling.get()
                        and (self.player.position < 8 or not self.player.is_playing)):
                    self.player.gain = self._gain_for(path)
            elif result[0] == "tail":
                _, path, start, pcm = result
                if path == self.player.current and pcm:
                    self._tail = (path, start, pcm)
            elif result[0] == "loop":
                _, path, mtime, size, found = result
                asked = path in self._loop_asked
                self._loop_asked.discard(path)
                self._loop_pending.pop(path, None)
                self.loops.put_found(path, mtime, size, found or {})
                if (found or {}).get("again"):
                    if path == self.player.current:
                        self._loop_tried = None             # (try it again: there may be one now)
                    if asked or self.loop_editor is not None and self.loop_editor.path == path:
                        self._flash("Listened again: " + ("a loop found, not sure: listen to the jump" if (found or {}).get("found")
                                                          else "still no loop found"))
                if self.loop_editor is not None and self.loop_editor.path == path:
                    self.loop_editor.refresh()
            elif result[0] == "whole":
                _, path, fmt, pcm = result
                if pcm is not None and path == self.player.current and tuple(fmt) == tuple(self.player.audio_format):
                    self._loop_pcm = (path, tuple(fmt), pcm)
                if self.loop_editor is not None and self.loop_editor.path == path:
                    self.loop_editor.got_sound(fmt, pcm)
                if isinstance(self.trim_editor, TrimEditor) and self.trim_editor.path == path:
                    self.trim_editor.got_sound(fmt, pcm)
            elif result[0] == "quality":
                _, path, mtime, size, details = result
                self._better_pending.pop(path, None)
                self.better.put(path, mtime, size, details)
            elif result[0] == "mood":
                _, path, mtime, size, features = result
                self.moods.put(path, mtime, size, features)
                self._mood_pending.pop(path, None)
                self._moods_measured = True
        self._feed_levelling()
        self._feed_moods()
        self._feed_better()
        self._feed_loops()
        self._feed_again()
        self.loops.save()
        self.loudness.save()
        self.moods.save()

    def _feed_levelling(self):
        """Keep a few songs at a time measuring in the background, until all are done."""
        if not self.levelling.get() or self.scanning or self._level_todo is False:
            return
        if self._tail_asked is not None and self._tail is None and self._tail_asked == self.player.current:
            return   # a crossfade is being prepared: it goes first
        if self._level_todo is None:
            self._level_todo = iter(list(self.library))
        while len(self._level_pending) < 4:
            path = next(self._level_todo, None)
            if path is None:
                self._level_todo = False
                return
            if (path in self.meta and not self.loudness.known(path) and path not in self._level_urgent
                    and self.meta[path]["length"] <= MAX_LEVEL_SECONDS):
                if not self.analyzer.measure(path):
                    self._level_todo = False   # the helper can't run: give up for now
                    return
                self._level_pending.add(path)

    def _feed_moods(self):
        """Measure for moods in the background, a song or two at a time: when the player is idle (or always, as
        chosen in Edit moods…), after volume levelling, which goes first."""
        store = self.moods
        if self._mood_todo is False or self.scanning or not store.guessing or store.measure == "never" \
                or store.measure == "idle" and self.player.is_playing or self._level_pending:
            return
        if self._tail_asked is not None and self._tail is None and self._tail_asked == self.player.current:
            return
        now = time.monotonic()
        for path, since in list(self._mood_pending.items()):
            if now - since > 120:
                del self._mood_pending[path]    # (dropped by the helper: asked again another time)
        if self._mood_todo is None:
            self._mood_todo = iter(list(self.library))
        while len(self._mood_pending) < 2:
            path = next(self._mood_todo, None)
            if path is None:
                self._mood_todo = False
                return
            if path in self.meta and store.wanted(path) and self.meta[path]["length"] <= MAX_LEVEL_SECONDS:
                if not self.analyzer.mood(path):
                    self._mood_todo = False
                    return
                self._mood_pending[path] = now

    def play_mood(self, name):
        """▶ on a mood: its songs, shuffled."""
        view = ("mood", name)
        self._history_lists.pop(view, None)
        songs = self._view_paths(view)
        if not songs:
            self._flash(f"No songs with the mood {name} yet")
            return
        self.shuffle.set(True)
        self.play_path(random.choice(songs), view)

    def set_mood(self, songs, name, on):
        self.moods.set(songs, name, on, self.meta)
        self._moods_shown_again()
        self._flash(f"{'Set' if on else 'Cleared'} the mood {name} for {plural(len(songs))}")

    def mood_back_to_guess(self, songs):
        self.moods.back_to_guess(songs)
        self._moods_shown_again()

    def mood_renamed(self, old, new):
        """Edit moods…: a mood got another name. Its list, and smart playlists that look at it, go along."""
        for spec in self.smart.values():
            for rule in spec["rules"]:
                if rule["field"] == "mood" and rule["value"] == old:
                    rule["value"] = new
        if self.view == ("mood", old):
            self.view = ("mood", new)
        if self.queue_src == ("mood", old):
            self.queue_src = ("mood", new)
        self._history_lists.pop(("mood", old), None)
        self._save_state()

    def moods_changed(self, measure=False):
        """Edit moods… changed something."""
        if measure:
            self._mood_todo = None
        self._moods_shown_again()

    def _moods_shown_again(self):
        self._lists_changed()
        if self.view == MOODS:
            self.moods_panel.refresh()
            self._update_view_header()
        elif is_mood(self.view) and not self._valid_view(self.view):
            self.show_view(MOODS)
        if self.settings_window is not None:
            self._refresh_settings()

    def edit_moods(self):
        MoodsEditor(self).ask()

    def levelling_progress(self):
        """(songs measured, songs in the library) for Settings."""
        tracks = self.loudness.tracks
        return sum(1 for p in self.library if p in tracks), len(self.library)

    def set_levelling(self, on):
        self.levelling.set(on)
        if on:
            self._level_todo = None
            self._measure_soon(self.player.current)
        else:
            self.analyzer.forget_background()
            self._level_pending.clear()
        self.player.gain = self._gain_for(self.player.current) if self.player.current else 1.0
        self._save_state()

    def _measure_soon(self, path):
        """Measure a song that's about to play, ahead of the background ones."""
        if (path in self.meta and path not in self._level_urgent and not self.loudness.is_current(path)
                and self.meta[path]["length"] <= MAX_LEVEL_SECONDS):
            if self.analyzer.measure(path, urgent=True):
                self._level_urgent.add(path)

    def set_crossfade(self, seconds):
        self.crossfade.set(seconds)
        self._tail = self._tail_asked = None
        self._save_state()

    def set_soft(self, seconds):
        """Settings: how long the music fades in and out on play, pause and stop (0 = off)."""
        self.player.soft = seconds
        self._save_state()

    def _crossfade_step(self):
        """Near the end of a song: get its last seconds ready, then hand over to
        the next song, the two overlapping while one fades out and the other in."""
        fade = self.crossfade.get()
        player = self.player
        path = player.current
        if not fade or path is None or not player.is_playing or path not in self.meta or self.ending.on \
                or player.looper is not None:           # (a loop: the crossfade waits until the song really ends)
            return
        length = player.length
        if not length or length < 3 * fade or length > MAX_TAIL_SECONDS:
            return
        position = player.position
        if self._tail_asked != path:
            if position >= length - fade - TAIL_LEAD:
                self._tail_asked = path
                self.analyzer.tail(path, player.audio_format, fade, player.length if player.trimmed else None)
            return
        tail = self._tail
        if tail is None or tail[0] != path or position < tail[1]:
            return
        self._tail = None   # one try per song
        upcoming = self._upcoming()
        if upcoming is None or upcoming == path:
            return          # the music stops here (or repeats this song): no crossfade
        if self._sleep_ends_after(path, upcoming):
            return          # the sleep timer pauses the music after this song
        album = self.track_album.get(path)
        if not self.crossfade_albums.get() and not self._soon_plays() and is_album(album) and album == self.track_album.get(upcoming):
            return          # songs of one album flow into each other as they are
        if player.fade_out_with(tail[1], tail[2]):
            self._fade_next = fade
            self.next(auto=True)
            self._fade_next = 0.0

    # ---------------------------------------------------------- next album
    def _albums_in_order(self):
        """All albums the way the Albums grid sorts them: by artist, year, title."""
        infos = [self._album_info(k) for k in self._all_albums()]
        infos.sort(key=lambda a: (a["artist"].casefold(), a["year"] or "9999", a["title"].casefold()))
        return [a["key"] for a in infos if a["count"]]

    def next_album(self):
        """Skip to the next album: in a list, its next song from another album;
        playing an album, the album after it (shuffle on: a random one)."""
        if self._wait_for_list(self.next_album):
            return
        self._leave_song()
        current = self.player.current
        src = self.queue_src
        album = self.track_album.get(current) if current else None
        if current is not None and not is_album(src):
            queue_list = self._queue()
            if queue_list:
                pos = self._current_pos(queue_list)
                n = len(queue_list)
                for i in range(1, n):
                    path = queue_list[(pos + i) % n]
                    if self.track_album.get(path) != album:
                        self.play_path(path, src)
                        return
            # The whole list is one album: carry on with the album after it.
        albums = self._albums_in_order()
        if not albums:
            self._flash("No albums yet")
            return
        here = src if is_album(src) else album
        if self.shuffle.get() and len(albums) > 1:
            choice = random.choice([a for a in albums if a != here])
        elif here in albums:
            choice = albums[(albums.index(here) + 1) % len(albums)]
        else:
            choice = albums[0]
        self.play_album(choice)

    def _on_next_right_click(self, event):
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label="Next song", accelerator="Ctrl+→", command=self.next)
        menu.add_command(label="Next album", accelerator="Ctrl+Shift+→", command=self.next_album)
        menu.tk_popup(event.x_root, event.y_root)

    # ---------------------------------------------------------- sleep timer
    def set_sleep(self, mode, minutes=None):
        """Start the sleep timer ("time" with minutes, "song", "album") or turn it off ("off")."""
        if self.soon is not None:
            if mode != "off":
                self._flash("Not while your “starting soon” music plays")
            return
        if mode != "off" and (self.breaks.on or self.ending.on):
            self._flash("Not during a break" if self.breaks.on else "The music stops after this song already")
            return
        self.player.fade = 1.0
        if mode == "time" and minutes:
            self.sleep = {"mode": "time", "end": time.monotonic() + minutes * 60}
            self._flash(f"Sleep timer: the music pauses in {minutes:g} minutes")
        elif mode in ("song", "album"):
            self.sleep = {"mode": mode}
            self._flash(f"Sleep timer: the music pauses at the end of this {mode}")
        else:
            if self.sleep is not None:
                self._flash("Sleep timer off")
            self.sleep = None
        self._update_sleep_button()

    def sleep_left(self):
        """Seconds until the sleep timer pauses the music (time mode), else None."""
        if self.sleep is None or self.sleep["mode"] != "time":
            return None
        return max(0.0, self.sleep["end"] - time.monotonic())

    def _sleep_text(self):
        if self.soon is not None:
            return f"{clock(self.soon.left)}"
        if self.sleep is None:
            return "off"
        if self.sleep["mode"] == "song":
            return "end of song"
        if self.sleep["mode"] == "album":
            return "end of album"
        left = self.sleep_left()
        if left < 60:
            return f"0:{int(left):02d}"
        return f"{-int(-left // 60)} min"     # rounded up: 14:20 left shows "15 min"

    def _update_sleep_button(self):
        if self.ending.count is not None or self.ending.on:
            left = self.ending.left
            what, now = "Last song", "" if left is None else f" {clock(left)}"
            if self.ending.count is not None:
                what, now = self.ending.count["title"] + " ", clock(self.ending.count["end"] - time.time() + .9)
        elif self.breaks.on:
            what, now = "Break ", clock(self.breaks.left + .9)
        else:
            what, now = "Sleep: " if self.soon is None else "Stream starts in ", self._sleep_text()
        if self.sleep_btn.text != what + now:
            self.sleep_btn.tell(what + now, what + now != "Sleep: off")
            before = self.sleep_label.cget("text")
            self.sleep_label.configure(text=what + now if what != "Sleep: " else now if self.sleep else "")
            if bool(before) != bool(self.sleep_label.cget("text")):
                self.arranger.place_sleep_label()

    def _sleep_menu(self, x=None, y=None):
        for panel in (self.ending.panel, self.breaks.panel, self.soon_panel):
            if panel.can_show():
                panel.toggle()
                return
        menu = tk.Menu(self.root, tearoff=0)
        mode = self.sleep["mode"] if self.sleep else "off"
        menu.add_command(label=("✓  " if mode == "off" else "     ") + "Off",
                         command=lambda: self.set_sleep("off"))
        menu.add_separator()
        for minutes in SLEEP_MINUTES:
            label = f"{minutes} minutes" if minutes < 60 else \
                f"{minutes // 60} hour" + (f" {minutes % 60} minutes" if minutes % 60 else "")
            menu.add_command(label="     " + label, command=lambda m=minutes: self.set_sleep("time", m))
        menu.add_separator()
        loaded = "normal" if self.player.current else "disabled"
        menu.add_command(label=("✓  " if mode == "song" else "     ") + "End of this song",
                         state=loaded, command=lambda: self.set_sleep("song"))
        menu.add_command(label=("✓  " if mode == "album" else "     ") + "End of this album",
                         state=loaded, command=lambda: self.set_sleep("album"))
        menu.add_separator()
        menu.add_command(label="     Starting soon…", command=self.open_soon, state="disabled" if self.scanning else "normal")
        menu.add_command(label="     Break…", command=self.breaks.open)
        if x is None:
            btn = self.anchor_button(self.sleep_btn)
            x, y = btn.winfo_rootx(), btn.winfo_rooty() + btn.winfo_height()
        menu.tk_popup(x, y)

    def _sleep_step(self):
        """Time mode: fade the music out over the last seconds, then pause it."""
        left = self.sleep_left()
        if left is None:
            return
        if left <= 0:
            self._sleep_done()
        elif left < SLEEP_FADE and self.player.is_playing:
            self.player.fade = left / SLEEP_FADE
        elif self.player.fade != 1.0 and left >= SLEEP_FADE:
            self.player.fade = 1.0

    def _sleep_ends_after(self, path, upcoming):
        """Does the sleep timer pause the music when this song ends?"""
        mode = self.sleep["mode"] if self.sleep else None
        if mode == "song":
            return True
        if mode == "album":
            album = self.track_album.get(path)
            return not (is_album(album) and upcoming not in (None, path)
                        and self.track_album.get(upcoming) == album)
        return False

    def _sleep_at_song_end(self):
        """A song just ended. If the sleep timer stops here: get the next song
        ready, paused, so Play carries on from there. True if it did."""
        path = self.player.current
        if not self._sleep_ends_after(path, self._upcoming()):
            return False
        self.player.fade = 0.0          # silent while the next song is loaded
        if self.repeat.get() == "one":
            self.play_path(path, self.queue_src, queued=self._playing_queued)
        else:
            self.next(auto=True)
        if self.player.is_playing:
            self.player.toggle_pause(soft=False)
        self._sleep_done()
        return True

    def _sleep_done(self):
        if self.player.is_playing:
            self.player.toggle_pause(soft=False)    # it has faded out already
        self.player.fade = 1.0
        self.sleep = None
        self._update_play_button()
        self._update_sleep_button()
        self._flash("Sleep timer: music paused. Good night!", 8000)

    # ------------------------------------------------------- starting soon
    @staticmethod
    def normalise(text):
        return normalise(text)

    @staticmethod
    def is_album_view(view):
        return is_album(view)

    @staticmethod
    def is_artist_view(view):
        return is_artist(view)

    def lists_to_choose(self):
        """[(name, [views])] of the lists to choose music from, besides the playlists."""
        series = sorted(self._series_albums(), key=lambda sid: self.series.all[sid]["name"].casefold())
        return [("Smart playlists", [("smart", name) for name in self.smart]),
                ("Smart lists", [FAVOURITES, *SMART_VIEWS]),
                ("Series", [("series", sid) for sid in series])]

    def _soon_plays(self):
        """Is the music until the stream starts on? (Not any more when that's over, and it only counts down.)"""
        return self.soon is not None and not self.soon.done

    def _soon_overlap(self, seconds):
        fade = self.crossfade.get()
        return fade if 3 * fade <= seconds <= MAX_TAIL_SECONDS else 0

    def make_soon(self, end, choice):
        """A Soon with what was chosen (see soon_choice), without songs picked yet."""
        songs = {p: self.meta[p]["length"] for p in self._view_paths(choice["source"])
                 if self.meta[p]["length"] and p not in self._broken}
        last = choice["last"]
        return Soon(end, songs, (last, self.meta[last]["length"]) if last in self.meta else None, choice["then"],
                    self._soon_overlap, self._view_name(choice["source"]))

    def soon_free(self):
        """(when the first song of the plan starts, what plays until then)."""
        now, path = time.time(), self.player.current
        if path is None or self.player.finished():
            return now, None
        length = self.player.length or self.meta.get(path, {}).get("length", 0)
        left = max(0.0, length - self.player.position)
        return now + max(0.0, left - (self._soon_overlap(length) if self.soon and self.soon.plan else 0)), path

    def open_soon(self):
        """“Starting soon…” in the menu of the moon, and Change… while it's on."""
        if self.scanning:
            self._flash("Your library is still loading")
            return
        choice = dict(self.soon_choice)
        if not self._view_there(choice["source"]):
            choice["source"] = LIBRARY
        if choice["then"] is not None and not self._view_there(choice["then"][0]):
            choice["then"] = None
        running = self.soon if self._soon_plays() else None
        dialog = SoonDialog(self, choice, running)
        soon = dialog.ask()
        if soon is None:
            if running is None:         # closed without starting: what was changed is there the next time
                for info, extra, value in dialog.chosen_extras(changed=True):
                    self.plugins.guard(info, extra["chosen"], value, "keep")
                if dialog.choice != choice:
                    self.soon_choice = dialog.choice
                    self._save_state()
            return
        self.soon_choice = dialog.choice
        if running is not None and self.soon is running:
            soon.began, soon.played = running.began, running.played
            self.soon = soon
            self._soon_changed()
        else:
            self.start_soon(soon)
        for info, choice, value in dialog.chosen_extras():
            self.plugins.guard(info, choice["chosen"], value, "start" if running is None else "change")
        self._save_state()

    def soon_now(self, minutes=None):
        """Starting soon without the window (the Stream Deck): with what was chosen last. False if it can't."""
        if self.scanning or self.breaks.on:
            return False
        choice = dict(self.soon_choice)
        if not self._view_there(choice["source"]):
            choice["source"] = LIBRARY
        if choice["then"] is not None and not self._view_there(choice["then"][0]):
            choice["then"] = None
        if minutes is None:
            chosen = choice.get("time", 15)
            end = starts_at(chosen) if isinstance(chosen, str) else in_minutes(chosen)
            if end is None or not 60 < end - time.time() <= 6 * 3600:
                end = in_minutes(15)
        else:
            end = time.time() + minutes * 60
        soon = self.make_soon(end, choice)
        soon.pick(time.time(), None)
        if not soon.plan:
            return False
        self.start_soon(soon)
        for info, extra in self.plugins.soon_choices():         # (what plugins do with it, as chosen last)
            value = self.plugins.guard(info, extra["now"])
            usable = info.running and value in extra["choices"] and (self.plugins.guard(info, extra["note"], value) or ("", False))[1]
            if usable:
                self.plugins.guard(info, extra["chosen"], value, "start")
        self._flash(f"Starting soon: your stream starts at {time.strftime('%H:%M', time.localtime(end))}")
        return True

    def _view_there(self, view):
        return self._valid_view(view) and view not in GRIDS and view not in (QUEUE, STATS, MOODS)

    def start_soon(self, soon):
        if self.sleep is not None:
            self.set_sleep("off")
        self.soon = soon
        self._soon_fixed = time.monotonic()
        self.next()
        self._soon_changed()

    def _soon_changed(self):
        self._tail = self._tail_asked = None
        self._update_sleep_button()
        self.soon_panel.refresh()

    def _soon_next(self):
        """The next song of it (see _play_next)."""
        soon = self.soon
        soon.plan = [p for p in soon.plan if p in self.meta and p not in self._broken]
        if not soon.plan:
            if soon.left > 20 and not self._broken:     # (skipped the last one, or it couldn't be planned)
                soon.pick(time.time(), self.player.current)
            if not soon.plan:
                self._soon_over()
                return True
        path = soon.plan.pop(0)
        started = time.time()
        if not self.play_path(path, self.queue_src, queued=True, skip_with=self._next_auto):
            return False
        soon.played.append((started, path))
        return True

    def _soon_step(self):
        """Runs with every tick: still on time? A pause, a skipped song or moving in a song changes that."""
        soon = self.soon
        if soon is None:
            return
        # (the last song just ended: _tick still has to see that, to stop or go on with the chosen list)
        idle = soon.done or not self.player.is_playing and not self.player.finished()
        if idle and soon.left <= 0 and time.time() > soon.end + 1:
            self.soon = None
        elif not idle and time.monotonic() - self._soon_fixed > 1.5:
            free, current = self.soon_free()
            off = soon.over_at(free)[0] - soon.end
            if abs(off - soon.off) > DRIFT:
                self._soon_fixed = time.monotonic()
                soon.pick(free, current)
        self._update_sleep_button()
        if self._ticks % 2 == 0 or self.soon is None:
            self.soon_panel.refresh()

    def soon_later(self, minutes):
        """The stream starts this much later."""
        if self._soon_plays():
            self.soon.end = max(self.soon.end, time.time()) + minutes * 60
            free, current = self.soon_free()
            self.soon.pick(free, current)
            self._soon_fixed = time.monotonic()
            self._flash(f"Your stream starts at {time.strftime('%H:%M', time.localtime(self.soon.end))}")
            self._soon_changed()

    def stop_soon(self):
        """No countdown any more: the song goes on, and then the list that played before."""
        self.soon = None
        self._soon_changed()

    def _soon_over(self):
        """The last song ended: stop, or go on with a list (after what waits in Up next)."""
        soon = self.soon
        soon.done = True
        songs = self._view_paths(soon.then[0]) if soon.then is not None else []
        if not songs:
            self.stop()
            self._flash("Your stream starts now!" if soon.left < 15 else "The music is over: your stream starts soon", 8000)
        elif any(p in self.meta for p in self.up_next):
            self.queue_src, self._queue_pos, self._playing_queued = soon.then[0], -1, True
            self.next(auto=True)
        else:
            first = random.choice(songs) if self.shuffle.get() else songs[0]
            self.play_path(first, soon.then[0], skip_with=self._next_auto)
        self._soon_changed()

    def previous(self):
        # Like most players: restart the song if we're more than 3s in.
        if self.player.current and (self.player.position > 3 + self._cut_for(self.player.current)[0] or self._soon_plays()):
            start = self._cut_for(self.player.current)[0]
            if start:
                self.player.seek(start)
            else:
                self.player.restart()
            return
        if self._wait_for_list(self.previous):
            return
        queue_list = self._queue()
        if not queue_list:
            return
        if self._playing_queued:
            # Back from an Up next song: return to the list's song before it.
            prev = min(self._queue_pos, len(queue_list) - 1)
        else:
            prev = (self._current_pos(queue_list) - 1) % len(queue_list)
        while self._skipping() and not all(p in self._broken for p in queue_list):
            while queue_list[prev] in self._broken:
                prev = (prev - 1) % len(queue_list)
            if self.play_path(queue_list[prev], self.queue_src, skip_with=self.previous):
                return

    def seek_fraction(self, fraction):
        if self.player.current and self.player.length:
            self.player.seek(fraction * self.player.length)

    def seek_relative(self, delta):
        if self.player.current:
            self.player.seek(self.player.position + delta)

    def change_volume(self, delta):
        value = max(0, min(100, self.volume_var.get() + delta))
        self.volume_var.set(value)
        self.player.volume = value / 100

    def set_equalizer(self, on, bands):
        """The equalizer on or off, with these bands; kept for the next time."""
        if not self.player.set_equalizer(on, bands):
            self._flash("The equalizer doesn't work with this output")
        self.output_var.set(self.player.device or "")
        self.show_equalizer()
        self._save_state()

    def show_equalizer(self):
        """Its button: coloured while it's on, and the text by the mouse tells what it's set to."""
        on, bands = self.player.equalizer.on, self.player.equalizer.bands
        name = next((n for n, b in [*equalizer.PRESETS.items(), *self.eq_own.items()] if b == bands), "on")
        self.eq_btn.tell(f"Equalizer: {name if on else 'off'}", on)

    def ask_equalizer_name(self, now=""):
        return ask_name(self.root, "Equalizer", "Name for these settings:", now or "My sound")

    def open_equalizer(self):
        """From Settings."""
        if self.settings_window is not None:
            self.settings_window.close()
        self.show_window()
        self.eq_panel.show()

    def cycle_repeat(self):
        order = ["off", "all", "one"]
        self.repeat.set(order[(order.index(self.repeat.get()) + 1) % 3])

    def _song_end(self):
        """The song is over (or where it's trimmed): what comes next."""
        if self.ending.finished() or self._sleep_at_song_end():
            pass
        elif self._soon_plays():
            self.next(auto=True)
        elif self.repeat.get() == "one":
            self.play_path(self.player.current, self.queue_src, queued=self._playing_queued)
        else:
            self.next(auto=True)

    # ------------------------------------------------------------ updates
    def _tick(self):
        """Runs ~5x per second: updates the seek bar and handles the end of a song."""
        now = time.monotonic()
        self._count_listening(min(now - self._last_tick, 1.0))
        self._last_tick = now
        self._handle_analysis()
        self.game_music.tick()
        self._crossfade_step()
        self._sleep_step()
        self._soon_step()
        self.breaks.step()
        self.ending.step()
        self._loop_step()
        self._preview_step()
        if self._broken and self.player.is_playing and self.player.position > 1:
            self._broken.clear()        # the music goes on
        self._trim_step()
        if self.player.finished() and self.tidy_job is None:    # (a tidy-up let go of the song)
            self._song_end()

        if self.player.current and self.player.length:
            pos = min(self.player.position, self.player.length)
            self.seekbar.set(pos / self.player.length)
            self.pos_label.configure(text=fmt_time(pos))
            self.len_label.configure(text=fmt_time(self.player.length))
        elif self.player.current is None:
            self.seekbar.set(0)
            self.pos_label.configure(text="0:00")

        # Keyboard media keys (pressed anywhere in Windows).
        if self.media_keys is not None:
            actions = {"play_pause": self.play_pause, "next": self.next,
                       "previous": self.previous, "stop": self.stop}
            for key in self.media_keys.poll():
                actions[key]()

        # The tray icon's menu, and a second start-up asking to show this window.
        if self.tray is not None:
            for command in self.tray.poll():
                self._tray_command(command)
                if self._closed:
                    return      # "Quit" from the tray menu
            if self._ticks % 5 == 0:
                self._update_tray()
            if self.popup_var.get():
                if self.tray_popup is None and self.tray.pointed > 0:
                    self.tray_popup = TrayPopup(self)
                if self.tray_popup is not None:
                    self.tray_popup.step(self.tray)
        if self.tray_popup is not None and (self.tray is None or not self.popup_var.get()):
            self.tray_popup.hide()
        if self.instance_guard is not None:
            request = self.instance_guard.request()
            if request == "replace":         # a newer version is starting: hand over to it
                self.on_close()
                return
            if request == "show":
                self.show_window()
            opened = self.instance_guard.opened()
            if opened:
                self.open_files(opened)

        # Commands from the Stream Deck plugin.
        if self.remote is not None:
            self.remote.process()
            self.remote.snapshot = self.remote_state()

        # Every 30 s while playing, save the position (in case of a crash or power cut).
        self._ticks += 1
        if self._ticks % 150 == 0 and self.player.is_playing:
            self._save_state()

        if self._ticks % 5 == 0:
            self._check_folders()
        if self._doubles_due and self.best_var.get() and not self.scanning and not self.drag.active:
            self._hide_doubles()
            self._check_added_dates()
            if self.view == STATS and time.monotonic() - self._stats_refreshed > 30:
                self._refresh_stats()      # the song playing now keeps adding up
        if self.settings_window is not None and self._ticks % 10 == 0:
            self.settings_window.update_levelling()
        if self._ticks % 25 == 0 and getattr(self, "_moods_measured", False):
            self._moods_measured = False
            if self.view == MOODS:
                self.moods_panel.refresh()
                self._update_view_header()
            elif is_mood(self.view) and self.view != self.queue_src and not self.drag.active:
                self._history_lists.pop(self.view, None)
                self._rebuild_in_place()

        self._update_play_button()
        self._update_sleep_button()
        self._take_cover_accents()
        self.plugins.poll()
        # Faster ticks while media keys or the remote are on, so a press feels instant
        # (and when a crossfade is about to start, so it starts on time).
        fast = self.media_keys is not None or self.remote is not None
        self.root.after(50 if self.remote is not None or self._tail is not None
                        else 100 if fast else 200, self._tick)

    # ------------------------------------------------------------ plugins
    def _refresh_plugin_nav(self):
        """Show the plugins' sidebar items (or hide the PLUGINS section)."""
        if self._closed:
            return
        if any(r["field"].startswith(smartlists.PLUGIN_PREFIX) for s in self.smart.values() for r in s["rules"]):
            self._lists_changed()       # a plugin that answers a rule came or went
        items = self.plugins.sidebar_items()
        self._plugin_nav_items = items
        box = self.nav_plugins
        box.delete(0, "end")
        for info, label, _cb in items:
            box.insert("end", "  ⧉   " + label)
        if items:
            box.configure(height=len(items))
            if not box.winfo_manager():
                self.plugin_head.pack(anchor="w", fill="x", after=self.nav_pl)
                box.pack(fill="x", padx=8, pady=(0, 8), after=self.plugin_head)
        else:
            self.plugin_head.pack_forget()
            box.pack_forget()
        self.arranger.plugins_changed()
        if self.layout_editor is not None:
            self.layout_editor.plugins_changed()
        if self.settings_window is not None:
            self.settings_window.plugins_changed()
        self.tools.plugins_changed()
        self.arranger.place_top()

    def _plugin_item_at(self, event):
        box = self.nav_plugins
        inside = 0 <= event.x < box.winfo_width() and 0 <= event.y < box.winfo_height()
        return box.nearest(event.y) if inside and self._plugin_nav_items else None

    def _on_plugin_press(self, event):
        self._plugin_pressed = item = self._plugin_item_at(event)
        if item is not None:
            self.nav_plugins.selection_set(item)

    def _on_plugin_release(self, event):
        pressed, self._plugin_pressed = self._plugin_pressed, None
        self.nav_plugins.selection_clear(0, "end")      # an action, not a place to stay
        if pressed is not None and pressed == self._plugin_item_at(event):
            self._open_plugin_item(pressed)

    def _open_plugin_item(self, item):
        self.nav_plugins.selection_clear(0, "end")
        if item < len(self._plugin_nav_items):
            info, _label, callback = self._plugin_nav_items[item]
            self.plugins.guard(info, callback)

    def open_plugins_folder(self):
        os.makedirs(PLUGINS_DIR, exist_ok=True)
        os.startfile(PLUGINS_DIR)

    # ------------------------------------------------------------ themes
    def apply_theme(self, save=True):
        """Recolour the running app for the chosen theme and accent: ttk styles
        are set again, and every other colour is swapped old -> new."""
        cover = self._cover_accents.get(self._cover_accent_key) if self.cover_accent.get() else None
        theme = self.theme_var.get() if self.theme_var.get() in THEMES else DEFAULT_THEME
        new = palette(theme, self.accent_var.get(), cover, self.theme_accent.get())
        old = self._palette
        if new != old:
            self.eq_panel.close()
            opened = [p for p in (self.soon_panel, self.breaks.panel, self.ending.panel) if p.is_open]
            for panel in opened:
                panel.close()
            self._palette = new
            _set_palette(new)
            mapping = {old[r].lower(): new[r] for r in ROLES if old[r].lower() != new[r].lower()}
            self._build_styles()
            self.tree.tag_configure("current", foreground=ACCENT)
            grids = (self.album_grid, self.artist_grid, self.series_grid)
            self._recolor(self.root, mapping, {str(g.canvas) for g in grids})
            for obj in grids + (self.drag, self.stats_panel, self.settings_window, self.duplicates_window):
                if obj is not None:
                    for name, value in list(vars(obj).items()):
                        if isinstance(value, str) and value.lower() in mapping:
                            setattr(obj, name, mapping[value.lower()])
            self.drag.on_accent = ON_ACCENT
            for grid in grids:
                grid._on_accent = ON_ACCENT
            self.stats_panel.hover = ACCENT_ACTIVE
            bg_changed = old["BG"] != new["BG"]
            if bg_changed or old["TRACK_BG"] != new["TRACK_BG"] or old["MUTED"] != new["MUTED"]:
                self.covers.recolor(TRACK_BG, MUTED)
            accent_only = all(old[r] == new[r] for r in ROLES if not r.startswith("ACCENT") and r != "ON_ACCENT")
            for grid in grids:
                grid.recolor(bg_changed, accent_only)
            self.artist_head.recolor()
            self.series_head.again()
            if is_series(self.view):
                self._show_series_head()
            self.seekbar.redraw()
            self.volume_bar.redraw()
            self._update_heart()
            if self.view == STATS:
                self._refresh_stats()
            if self.view == MOODS:
                self.moods_panel.refresh()
            if self.settings_window is not None:
                self.settings_window.theme_changed()
            for panel in opened:
                panel.show()
        dark = THEMES[theme]["dark"]
        if dark != getattr(self, "_title_bar_dark", None):
            self._title_bar_dark = dark
            for window in [self.root] + [w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel)]:
                set_title_bar(window, dark)
            self.tools.dark_bars()
        if save:
            self._save_state()

    def _on_window_map(self, event):
        window = event.widget
        if isinstance(window, tk.Toplevel) and not getattr(window, "_title_bar_done", False):
            window._title_bar_done = True
            set_title_bar(window, THEMES.get(self.theme_var.get(), THEMES[DEFAULT_THEME])["dark"])

    _COLOR_OPTIONS = ("background", "foreground", "selectbackground", "selectforeground", "activebackground",
                      "activeforeground", "highlightbackground", "highlightcolor", "insertbackground",
                      "disabledforeground", "troughcolor", "selectcolor", "fieldbackground")

    def _recolor(self, widget, mapping, skip_canvases):
        """Swap old theme colours for new ones on a widget and everything in it."""
        for option in self._COLOR_OPTIONS:
            try:
                value = str(widget.cget(option)).lower()
            except (tk.TclError, ValueError):
                continue
            if value in mapping:
                try:
                    widget.configure({option: mapping[value]})
                except tk.TclError:
                    pass
        if isinstance(widget, tk.Canvas) and str(widget) not in skip_canvases:
            for item in widget.find_all():
                for option in ("fill", "outline", "activefill"):
                    try:
                        value = widget.itemcget(item, option).lower()
                    except tk.TclError:
                        continue
                    if value in mapping:
                        widget.itemconfigure(item, {option: mapping[value]})
        elif isinstance(widget, tk.Listbox):
            for i in range(widget.size()):
                for option in ("background", "foreground", "selectbackground", "selectforeground"):
                    value = str(widget.itemcget(i, option)).lower()
                    if value in mapping:
                        widget.itemconfigure(i, {option: mapping[value]})
        for child in widget.winfo_children():
            self._recolor(child, mapping, skip_canvases)

    # ------------------------------------------------------------ the font and the rows
    def _row_height(self):
        """Of the songs: at least as high as the text in it."""
        return max(self.look["row_height"], self.fonts.height(fonts.LIST) + 4)

    def set_look(self, **changes):
        """The font, the rows and the albums, from Settings › Layout (see fonts.clean). In a layout with rows
        and text of its own (Compact), those two change for that layout only."""
        own = {k: changes.pop(k) for k in ("row_height", "text_size") if k in changes} \
            if self.own_look() is not None else {}
        if own:
            self.layout_looks[self.layout_id] = {**self.own_look(), **own}
        self.base_look = fonts.clean({**self.base_look, **changes})
        self.look = self.current_look()
        self.apply_look()
        self._save_state()

    def standard_look(self):
        """Settings › Layout › Standard: also the rows and text a layout comes with."""
        self.layout_looks.pop(self.layout_id, None)
        self.base_look = fonts.clean({})
        self.look = self.current_look()
        self.apply_look()
        self._save_state()

    def own_look(self, layout_id=None):
        """The rows and text of a layout that has its own ({"row_height", "text_size"}), else None."""
        layout_id = layout_id or self.layout_id
        own = layouts.LAYOUTS.get(layout_id, {}).get("own_look")
        if own is None:
            return None
        chosen = self.layout_looks.get(layout_id, {})
        size = chosen.get("text_size")
        sizes = fonts.SIZES
        return {"row_height": chosen["row_height"] if isinstance(chosen.get("row_height"), int)
                and fonts.ROW_LIMITS[0] <= chosen["row_height"] <= fonts.ROW_LIMITS[1] else own["row_height"],
                "text_size": size if size in sizes else
                max(sizes[0], min(sizes[-1], self.base_look["text_size"] - own["smaller_text"]))}

    def current_look(self):
        return {**self.base_look, **(self.own_look() or {})}

    def _layout_look(self):
        """Another layout is in use: its own rows and text, or the usual ones again."""
        look = self.current_look()
        if look != self.look:
            self.look = look
            self.apply_look()

    def apply_look(self):
        self.fonts.use(self.look["font"], self.look["text_size"])
        ttk.Style().configure("Songs.Treeview", rowheight=self._row_height())
        if self.covers.set_thumb_size(self.look["row_height"] - COVER_MARGIN):
            cover = self.covers.thumb_size + 16
            self.tree.column("#0", width=cover, minwidth=cover)
            self._refresh_cover_images()
            if self._sharpen_job is None:
                self._sharpen_covers()
        self.arranger.apply()           # the player's texts may need to be cut off somewhere else
        self.root.after_idle(self._fit_columns, tuple(self.tree.cget("displaycolumns")))
        self._grid_looks()
        for grid in (self.album_grid, self.artist_grid, self.series_grid):
            if grid.winfo_ismapped():
                grid._layout()
        if self.view == STATS:
            self._refresh_stats()

    def _grid_looks(self):
        """Settings › Layout › Albums, Artists and Covers, on the two cover grids."""
        self.album_grid.set_look(self.look["albums"] == "wall", self.look["album_covers"])
        self.artist_grid.set_look(self.look["artists"] != "round", self.look["album_covers"],
                                  four=self.look["artists"] == "four")
        self.series_grid.set_look(self.look["albums"] == "wall", self.look["album_covers"], four=True)

    def _sharpen_covers(self):
        more = self.covers.sharpen()
        self._sharpen_job = self.root.after(50, self._sharpen_covers) if more else None

    # ------------------------------------------------------------ layouts
    def set_cover_size(self, size):
        if self.covers.set_large_size(size):
            path = self.player.current
            self.cover_label.configure(image=self.covers.large(self.track_album[path]) if path in self.meta
                                       else self.covers.placeholder_large)

    def find_layouts(self):
        """Look in the folder with the user's layouts."""
        if self.layout_editor is not None:
            return
        before = layouts.LAYOUTS.get(self.layout_id)
        self.layout_problems = layouts.load(self.layouts_dir)
        if self.layout_id not in layouts.LAYOUTS:
            self.layout_id = layouts.DEFAULT
        if layouts.LAYOUTS[self.layout_id] != before:
            self.arranger.use(layouts.LAYOUTS[self.layout_id])
            self._layout_look()

    def set_layout(self, layout_id):
        if self.layout_editor is not None:
            self.layout_editor.cancel()
        self.layout_id = layout_id if layout_id in layouts.LAYOUTS else layouts.DEFAULT
        self.arranger.use(layouts.LAYOUTS[self.layout_id])
        self._layout_look()
        self._save_state()

    def edit_layout(self):
        """Change the chosen layout, in this window itself."""
        if self.settings_window is not None:
            self.settings_window.close()
        if self.layout_editor is None:
            self.show_window()
            self.layout_editor = LayoutEditor(self, self.layout_id)

    def ask_layout_name(self, name=None):
        if name is None:
            names = {layout["name"].casefold() for layout in layouts.LAYOUTS.values()}
            name, number = "My layout", 2
            while name.casefold() in names:
                name, number = f"My layout {number}", number + 1
        name = ask_name(self.root, "Layout", "Name of your layout:", name)
        return " ".join(name.split())[:40] if name else None

    def layout_saved(self, file):
        self.layout_problems = layouts.load(self.layouts_dir)
        self.set_layout(layouts.PREFIX + os.path.basename(file)[:-5])

    def rename_layout(self):
        layout = layouts.LAYOUTS[self.layout_id]
        name = self.ask_layout_name(layout["name"])
        if name and layout.get("file") and layouts.save({**layout, "name": name}):
            self.find_layouts()

    def delete_layout(self, parent):
        layout = layouts.LAYOUTS[self.layout_id]
        if not layout.get("file") or not messagebox.askyesno(
                "Delete layout", f"Delete the layout “{layout['name']}”?\n\nIts file goes to the Recycle Bin.",
                parent=parent):
            return
        try:
            to_recycle_bin([layout["file"]])
        except OSError:
            pass
        if os.path.exists(layout["file"]):
            messagebox.showerror("Delete layout", "The file couldn't be deleted.", parent=parent)
            return
        self.find_layouts()
        self._save_state()

    def export_layout(self, parent):
        """Save the chosen layout as a file, to give to someone else."""
        layout = layouts.LAYOUTS[self.layout_id]
        path = filedialog.asksaveasfilename(title="Export layout", parent=parent, defaultextension=".json",
                                            initialfile=mythemes.safe_name(layout["name"]) + ".json",
                                            filetypes=[("Layouts", "*.json")])
        if path and not layouts.save(layout, path):
            messagebox.showerror("Export layout", "The file couldn't be saved there.", parent=parent)

    def import_layout(self, parent):
        """Add a layout from a file, and use it."""
        path = filedialog.askopenfilename(title="Import layout", parent=parent, filetypes=[("Layouts", "*.json")])
        if not path:
            return
        try:
            layout = layouts.read_shared(path)
        except ValueError as exc:
            messagebox.showerror("Import layout", f"{os.path.basename(path)} can't be used: {exc}.", parent=parent)
            return
        self.find_layouts()
        same = next((layout_id for layout_id, other in layouts.LAYOUTS.items()
                     if layouts.without_file(other) == layout), None)
        if same:                        # it's there already
            self.set_layout(same)
            return
        names = {other["name"].casefold() for other in layouts.LAYOUTS.values()}
        name, number = layout["name"], 2
        while layout["name"].casefold() in names:
            layout["name"], number = f"{name[:36]} {number}", number + 1
        layout["file"] = mythemes.new_file(self.layouts_dir, layout["name"])
        if layouts.save(layout):
            self.layout_saved(layout["file"])
        else:
            messagebox.showerror("Import layout", "The layout couldn't be saved.", parent=parent)

    def blocks_missing(self):
        """The plugins of blocks in the chosen layout that aren't shown: (names of those that are off, ids of
        those that aren't there)."""
        there, plugins = self.arranger.blocks.available(), self.plugins.plugins
        missing = dict.fromkeys(block["block"].split("/")[0] for block in layouts.LAYOUTS[self.layout_id]["blocks"]
                                if block["block"] not in there)
        return ([plugins[pid].name for pid in missing if pid in plugins and not plugins[pid].running],
                [pid for pid in missing if pid not in plugins])

    def open_layouts_folder(self):
        os.makedirs(self.layouts_dir, exist_ok=True)
        os.startfile(self.layouts_dir)

    def set_theme(self, theme=None, accent=None, cover=None):
        """From Settings › Appearance."""
        if theme is not None and theme != self.theme_var.get():
            self.theme_var.set(theme)
            self.theme_accent.set(True)
            self._cover_accents.clear()      # cover colours are made to suit the theme
        if accent is not None:
            self.theme_accent.set(accent == "")      # "": the theme's own
            if accent:
                self.accent_var.set(accent)
        if cover is not None:
            self.cover_accent.set(cover)
        self._update_cover_accent(force=True)
        self.apply_theme()

    def find_themes(self):
        """Look in the folder with the user's themes: files may have been added, changed or removed."""
        if self._theme_before is not None:
            return
        before = {name: dict(theme) for name, theme in THEMES.items()}
        self.theme_problems = mythemes.load(self.themes_dir)
        if THEMES != before:
            self._cover_accents.clear()
            if self.theme_var.get() not in THEMES:
                self.theme_var.set(DEFAULT_THEME)
            self._update_cover_accent(force=True)
            self.apply_theme()

    def edit_theme(self, parent, new=False):
        """Change the chosen theme, or make a new one that starts as a copy of it."""
        before = name = self.theme_var.get()
        if new:
            colors = {role: THEMES[before][role] for role, _label, _use in mythemes.COLORS.values()
                      if role in THEMES[before]}
            name = mythemes.PREFIX + "?"        # (no file can have this name)
            names = {theme["name"].casefold() for theme in THEMES.values()}
            title, number = "My theme", 2
            while title.casefold() in names:
                title, number = f"My theme {number}", number + 1
            THEMES[name] = mythemes.make(title, colors, None)
            self.theme_var.set(name)
        self._theme_before = before
        self._accent_before = self.theme_accent.get()
        self.theme_editor = ThemeEditor(self, parent, name, before)

    def theme_edited(self):
        """The theme that's being changed has other colours now."""
        self._cover_accents.clear()
        if "ACCENT" in THEMES[self.theme_var.get()]:
            self.theme_accent.set(True)
        self._update_cover_accent(force=True)
        self.apply_theme(save=False)

    def theme_saved(self, file, back_to=None):
        """The theme editor is done: show the theme in this file, or the one from before."""
        if file is None and self._theme_before is not None:
            self.theme_accent.set(self._accent_before)
        self._theme_before = self.theme_editor = None
        self.theme_problems = mythemes.load(self.themes_dir)
        name = back_to if file is None else mythemes.PREFIX + os.path.basename(file)[:-5]
        self.theme_var.set(name if name in THEMES else DEFAULT_THEME)
        self._cover_accents.clear()
        self._update_cover_accent(force=True)
        self.apply_theme()
        if self.settings_window is not None:
            self.settings_window.theme_changed()

    def delete_theme(self, parent):
        """The chosen theme (one of the user's) goes to the Recycle Bin."""
        theme = THEMES[self.theme_var.get()]
        if not theme.get("file") or not messagebox.askyesno(
                "Delete theme", f"Delete the theme “{theme['name']}”?\n\nIts file goes to the Recycle Bin.", parent=parent):
            return
        try:
            gone = to_recycle_bin([theme["file"]])
        except OSError:
            gone = []
        if not gone and os.path.exists(theme["file"]):
            messagebox.showerror("Delete theme", "The file couldn't be deleted.", parent=parent)
            return
        self.theme_saved(None, DEFAULT_THEME)

    def open_themes_folder(self):
        os.makedirs(self.themes_dir, exist_ok=True)
        os.startfile(self.themes_dir)

    def _update_cover_accent(self, force=False):
        """Accent from the cover: work out the playing album's colour (in the
        background: it reads the picture from disk), then recolour."""
        if not self.cover_accent.get():
            if self._cover_accent_key is not None:
                self._cover_accent_key = None
                self.apply_theme(save=False)
            return
        path = self.player.current
        key = self.track_album.get(path) if path else None
        if key == self._cover_accent_key and not force:
            return
        self._cover_accent_key = key
        if key is None or key in self._cover_accents:
            self.apply_theme(save=False)
            return
        theme = self.theme_var.get()

        def work():
            try:
                image = self.covers.album_image(key, 96)
                color = accent_from_cover(image, theme) if image is not None else None
            except Exception:
                color = None
            self._cover_results.put((key, theme, color))
        threading.Thread(target=work, daemon=True, name="cover-accent").start()

    def _take_cover_accents(self):
        """Called by _tick: cover colours worked out in the background."""
        changed = False
        while True:
            try:
                key, theme, color = self._cover_results.get_nowait()
            except queue.Empty:
                break
            if theme == self.theme_var.get():
                self._cover_accents[key] = color
                changed = changed or key == self._cover_accent_key
        if changed and self.cover_accent.get():
            self.apply_theme(save=False)

    def _update_play_button(self):
        self._update_tray()
        self.play_btn.configure(text=PAUSE if self.player.is_playing else PLAY)

    def _update_now_playing(self):
        if self.opened_bar is not None:
            self.opened_bar.refresh()
        self._update_heart()
        self._update_cover_accent()
        path = self.player.current
        if path is None or path not in self.meta:
            self.title_label.configure(text="Nothing playing")
            count = len(self.library)
            self.sub_label.configure(
                text=f"{plural(count)} in your library" if count else "Add music in Settings (⚙) to get started")
            self.from_label.configure(text="")
            self.len_label.configure(text="0:00")
            self.cover_label.configure(image=self.covers.placeholder_large)
        else:
            m = self.meta[path]
            self.cover_label.configure(image=self.covers.large(self.track_album[path]))
            self.title_label.configure(text=m["title"])
            album = m["album"]
            if album and m["year"]:
                album = f"{album} ({m['year']})"
            parts = [p for p in (m["artist"], album) if p]
            self.sub_label.configure(text="  ·  ".join(parts) or "Unknown artist")
            source = "Up next" if self._playing_queued else self.source_name()
            self.from_label.configure(text=f"Playing from {source}")
        self._sub_text = self.sub_label.cget("text")
        self.show_notes()
        self._refresh_highlight()

    def show_notes(self):
        """What plugins say about the song that plays, such as how many viewers like it."""
        notes = [note for path, *note in self.song_notes.values() if path == self.player.current]
        text = "  ·  ".join(long for long, _short in notes)
        self.note_label.configure(text=f"·  {text}")
        if text and not self.notes_short:
            self.note_label.pack(side="left", padx=(6, 0))
        else:
            self.note_label.pack_forget()
        if self._sub_text is not None:
            self.sub_label.configure(text="  ·  ".join(
                [*(short for _long, short in notes if self.notes_short), self._sub_text]))

    def source_name(self):
        """The list the music is playing from, as in “Playing from …”."""
        src = self.queue_src
        if src is LIBRARY:
            return "All music"
        if is_album(src):
            return f"album “{self._view_name(src)}”"
        if is_series(src):
            return f"series “{self._view_name(src)}”"
        if is_artist(src):
            return f"artist “{self._view_name(src)}”"
        if src in LIST_VIEWS:
            return self._view_name(src)
        if is_smart(src):
            return f"smart playlist “{src[1]}”"
        if is_folder(src):
            return f"folder “{self._view_name(src)}”"
        if is_check(src):
            return self._view_name(src)
        return f"playlist “{src}”"

    def _refresh_highlight(self):
        """Colour the playing song green (only touches the old and new row)."""
        playing = self.player.current
        if playing is not None and not self.tree.exists(playing):
            playing = None
        old = self._highlighted
        if old != playing:
            if old is not None and self.tree.exists(old):
                self.tree.item(old, tags=())
            if playing is not None:
                self.tree.item(playing, tags=("current",))
            self._highlighted = playing

    # ------------------------------------------------------------ persistence
    def _save_state(self):
        self._check_playlists_for_smart()
        library = list(self.library)
        if self.scanning:
            # Closing mid-load: keep saved entries that haven't been loaded yet.
            library += [p for p in self._unloaded_saved if p not in self._known]
        data = {
            "folders": self.folders,
            "library": library,
            "playlists": self.playlists,
            "smart_playlists": self.smart,
            "playlist_folders": self.pl_folders.to_json(),
            "up_next": [p for p in self.up_next if p not in self.outside],     # (opened files are for now only)
            "view": view_to_json(self.view),
            "media_keys": self.media_var.get(),
            "remote_control": self.remote_var.get(),
            "volume": self.player.volume,
            "shuffle": self.shuffle.get(),
            "shuffle_how": self.shuffle_how,
            "shuffle_unplayed_first": self.unplayed_first,
            "repeat": self.repeat.get(),
            "output_device": self.output_pref,
            "autoplay": self.autoplay.get(),
            "crossfade": self.crossfade.get(),
            "crossfade_albums": self.crossfade_albums.get(),
            "soft_start_stop": self.player.soft,
            "equalizer": {"on": self.player.equalizer.on, "bands": list(self.player.equalizer.bands),
                          "own": {name: list(bands) for name, bands in self.eq_own.items()}},
            "starting_soon": {"source": view_to_json(self.soon_choice["source"]), "last": self.soon_choice["last"],
                              "then": self.soon_choice["then"] and [view_to_json(self.soon_choice["then"][0])],
                              "time": self.soon_choice.get("time", 15)},
            "break": self.breaks.saved(view_to_json),
            "volume_levelling": self.levelling.get(),
            "tray": self.tray_var.get(),
            "tray_popup": self.popup_var.get(),
            "mini": self.mini_place,
            **self.window_buttons,
            "autostart_hidden": self.autostart_hidden.get(),
            "open_with": self.open_with.get(),
            "open_how": self.open_how.get(),
            "open_keep": self.open_keep.get(),
            "autostart_wait": self.autostart_wait.get(),
            "autostart_told": self._autostart_told,
            "notifications": self.notify_var.get(),
            "theme": self._theme_before or self.theme_var.get(),
            "theme_accent": self._accent_before if self._theme_before else self.theme_accent.get(),
            "accent": self.accent_var.get(),
            "layout": self.layout_id,
            "row_buttons": self.row_buttons,
            **self.base_look,
            "layout_looks": self.layout_looks,
            **self.grid_sorts,
            "cover_accent": self.cover_accent.get(),
            "watch_folders": self.watch_var.get(),
            "best_format": self.best_var.get(),
            "check_updates": self.updates_var.get(),
            "backup": self.backups.settings(),
            "plugins": sorted(self.plugins.enabled),
            "trusted_plugins": self.plugins.trusted,
            "auto_plugins": sorted(self.plugin_updates.auto),
            "hidden_plugins": sorted(self.plugins.hidden),
            "plugins_in_sidebar": self.plugins.in_sidebar,
            "whole_artists": self.whole_artists,
            "tools_width": self.tools.width,
            "tool_windows": self.tools.windows,
            "playlist_files": self.pl_files,
            "rename_files": self.rename_choice,
            "now_playing": self._now_playing_state(),
        }
        self.storage.save(data)  # writes only the files that changed

    def _now_playing_state(self):
        """What to resume next time: the current song, or the one still waiting to load."""
        path = self.player.current
        if path is None:
            return self._resume  # closed before last time's song loaded: keep it
        if path in self.outside:
            # An opened file can't be resumed (it isn't in the library): the song from before it, as it was then.
            return self._resume_library or self._resume
        self._resume_library = {"path": path, "position": round(self.player.position, 1),
                                "source": view_to_json(self.queue_src), "queued": self._playing_queued,
                                "queue_pos": self._queue_pos}
        return self._resume_library

    def _load_state(self):
        data, self._saved = self._saved, None
        self.player.volume = data.get("volume", 0.7)
        self.volume_var.set(self.player.volume * 100)
        self.shuffle.set(data.get("shuffle", False))
        self.shuffle_how = "classic" if data.get("shuffle_how") == "classic" else "rounds"
        self.unplayed_first = bool(data.get("shuffle_unplayed_first", False))
        self.repeat.set(data.get("repeat", "off"))
        self.autoplay.set(bool(data.get("autoplay", False)))
        crossfade = data.get("crossfade", 6)
        self.crossfade.set(crossfade if crossfade in CROSSFADE_CHOICES else 6)
        self.crossfade_albums.set(bool(data.get("crossfade_albums", False)))
        soft = data.get("soft_start_stop", 0.3)
        self.player.soft = soft if soft in SOFT_CHOICES else 0.3
        self.levelling.set(bool(data.get("volume_levelling", True)))
        self.breaks.load(data.get("break"), view_from_json)
        soon = data.get("starting_soon")
        if isinstance(soon, dict):
            last, then, when = soon.get("last"), soon.get("then"), soon.get("time")
            self.soon_choice = {"source": view_from_json(soon.get("source")), "last": last if isinstance(last, str) else None,
                                "then": (view_from_json(then[0]),) if isinstance(then, list) and len(then) == 1 else None,
                                "time": when if isinstance(when, str) or when in SOON_MINUTES else 15}
        eq = data.get("equalizer")
        eq = eq if isinstance(eq, dict) else {}
        self.eq_own = {name: equalizer.clean(bands) for name, bands in eq["own"].items()} \
            if isinstance(eq.get("own"), dict) else {}
        self.player.set_equalizer(eq.get("on") is True, equalizer.clean(eq.get("bands")))
        self.show_equalizer()
        self.tray_var.set(bool(data.get("tray", True)))
        self.popup_var.set(bool(data.get("tray_popup", True)))
        self.mini_place = dict(data["mini"]) if isinstance(data.get("mini"), dict) else {}
        self.autostart_hidden.set(bool(data.get("autostart_hidden", False)))
        self.open_with.set(data.get("open_with", True) is not False)
        self.open_how.set("next" if data.get("open_how") == "next" else "now")
        self.open_keep.set("ask" if data.get("open_keep") == "ask" else "stay")
        self.autostart_wait.set(bool(data.get("autostart_wait", False)))
        self._autostart_told = bool(data.get("autostart_told", False))
        # (Before version 1.10.0, ✕ stopped the player if the tray icon was turned off.)
        old = {CLOSE: ASK if self.tray_var.get() else QUIT, MINIMISE: ASK}
        for button, choices in CHOICES.items():
            choice = data.get(button)
            self.window_buttons[button] = choice if choice in choices else old[button]
        self.notify_var.set(bool(data.get("notifications", True)))
        self._load_row_buttons(data.get("row_buttons"))
        self.layout_problems = layouts.load(self.layouts_dir)
        layout = data.get("layout")
        self.layout_id = layout if isinstance(layout, str) and layout in layouts.LAYOUTS else layouts.DEFAULT
        self.look = self.current_look()
        self.covers.set_thumb_size(self.look["row_height"] - COVER_MARGIN)
        self.fonts.use(self.look["font"], self.look["text_size"])
        ttk.Style().configure("Songs.Treeview", rowheight=self._row_height())
        self._grid_looks()
        self.arranger.use(layouts.LAYOUTS[self.layout_id])
        theme, accent = data.get("theme"), data.get("accent")
        self.theme_problems = mythemes.load(self.themes_dir)
        self.theme_var.set(theme if theme in THEMES else DEFAULT_THEME)
        self.theme_accent.set(bool(data.get("theme_accent", True)))
        self.accent_var.set(accent if accent in ACCENTS else DEFAULT_ACCENT)
        self.cover_accent.set(bool(data.get("cover_accent", False)))
        self.watch_var.set(bool(data.get("watch_folders", True)))
        self.best_var.set(bool(data.get("best_format", True)))
        self.updates_var.set(bool(data.get("check_updates", True)))
        self.backups.load_settings(data.get("backup"))
        self.backup_var.set(self.backups.auto)
        enabled = data.get("plugins")
        self.plugins.enabled = {p for p in enabled if isinstance(p, str)} if isinstance(enabled, list) else set()
        auto = data.get("auto_plugins")
        self.plugin_updates.auto = {p for p in auto if isinstance(p, str)} if isinstance(auto, list) else set()
        hidden = data.get("hidden_plugins")
        self.plugins.hidden = {p for p in hidden if isinstance(p, str)} - self.plugins.enabled \
            if isinstance(hidden, list) else set()
        files = data.get("playlist_files")
        files = files if isinstance(files, dict) else {}
        self.pl_files = {"relative": files.get("relative") is True, "info": files.get("info") is not False,
                         "folder": files["folder"] if isinstance(files.get("folder"), str) else ""}
        rename = data.get("rename_files")
        rename = rename if isinstance(rename, dict) else {}
        self.rename_choice = {
            "pattern": rename["pattern"] if isinstance(rename.get("pattern"), str) and rename["pattern"].strip()
            and not renaming.unknown_words(rename["pattern"]) else renaming.DEFAULT,
            "digits": rename["digits"] if rename.get("digits") in renaming.DIGITS else 2}
        width = data.get("tools_width")
        self.tools.width = width if isinstance(width, int) and not isinstance(width, bool) and width >= 0 else 0
        self.tools.load_windows(data.get("tool_windows"))
        in_sidebar = data.get("plugins_in_sidebar")
        self.plugins.in_sidebar = {p: v for p, v in in_sidebar.items() if isinstance(v, bool)} \
            if isinstance(in_sidebar, dict) else {}
        trusted = data.get("trusted_plugins")
        self.plugins.trusted = {p: f for p, f in trusted.items() if isinstance(f, str)} \
            if isinstance(trusted, dict) else {}
        self.apply_theme(save=False)
        self._toggle_tray(save=False)
        resume = data.get("now_playing")
        self._resume = resume if isinstance(resume, dict) and resume.get("path") else None

        playlists = data.get("playlists") or {}
        self.playlists = {str(name): [os.path.normpath(p) for p in tracks]
                          for name, tracks in playlists.items()}
        self.up_next = [os.path.normpath(p) for p in data.get("up_next", [])]
        smart = data.get("smart_playlists")
        self.smart = {str(name): smartlists.clean(spec) for name, spec in smart.items()} \
            if isinstance(smart, dict) else {}
        self.pl_folders.load(data.get("playlist_folders"))
        self._refresh_smart_nav()
        self._refresh_playlist_nav()
        view = view_from_json(data.get("view"))
        if is_folder(view) and self.pl_folders.get(view[1]) is None:
            view = LIBRARY
        if is_album(view) or is_artist(view) or is_series(view):
            # albums / artists aren't loaded yet at this point; open the grid
            view = ALBUMS if is_album(view) else ARTISTS if is_artist(view) else SERIES
        self.show_view(view)
        self._update_now_playing()

        self.media_var.set(bool(data.get("media_keys", True)))
        self._toggle_media_keys(save=False)
        self.remote_var.set(bool(data.get("remote_control", True)))
        self._toggle_remote(save=False)

        # Output device: use the saved one if it's plugged in. If it isn't,
        # play on the default for now but remember the choice for next time.
        self.output_pref = data.get("output_device") or None
        if self.output_pref:
            if self.output_pref in output_devices() and self.player.set_device(self.output_pref):
                self.output_var.set(self.output_pref)
            else:
                self._notice = f"“{self.output_pref}” not found · using system default"
                self.status_label.configure(text=self._notice)

        # Keep folders that are missing right now (e.g. an unplugged drive),
        # but only scan the ones that exist.
        self.folders = list(data.get("folders", []))
        # "playlist" is what older versions called the library.
        saved = data.get("library", data.get("playlist", []))
        self._unloaded_saved = [os.path.normpath(p) for p in saved]
        self._startup_known = set(self._unloaded_saved)
        self.groups.learn(self.cache.songs(self._unloaded_saved))       # (as it was: looked at again once it's loaded)
        # Saved order first, then anything new found in the folders.
        self.scan(iter(self._unloaded_saved))
        for folder in self.folders:
            if os.path.isdir(folder):
                self.scan(self._folder_songs(folder))

    def _toggle_media_keys(self, save=True):
        """Settings > Use keyboard media keys: claim or release the keys."""
        want = self.media_var.get()
        if want and self.media_keys is None:
            self.media_keys = MediaKeys()
            if not self.media_keys.available:
                self.media_keys = None
            elif self.media_keys.failed:
                names = ", ".join(k.replace("_", "/") for k in self.media_keys.failed)
                self._notice = f"Media keys in use by another app: {names}"
                self.status_label.configure(text=self._notice)
        elif not want and self.media_keys is not None:
            self.media_keys.stop()
            self.media_keys = None
            self._flash("Media keys released")
        if save:
            self._save_state()

    def _toggle_remote(self, save=True):
        """Settings > Allow Stream Deck control: start or stop the local server."""
        want = self.remote_var.get()
        if want and self.remote is None:
            server = RemoteServer(self)
            error = server.start()
            if error:
                self.remote_var.set(False)
                self._notice = f"Stream Deck control off: {error}"
                self.status_label.configure(text=self._notice)
            else:
                self.remote = server
        elif not want and self.remote is not None:
            self.remote.stop()
            self.remote = None
            self._flash("Stream Deck control off")
        if save:
            self._save_state()

    # ------------------------------------------------------------ remote control
    def remote_state(self):
        """Everything the Stream Deck shows, as plain JSON values."""
        path = self.player.current
        m = self.meta.get(path) if path else None
        src = self.queue_src
        if path is None:
            source = ""
        elif self._playing_queued:
            source = "Up next"
        elif src is LIBRARY:
            source = "All music"
        else:
            source = self._view_name(src)
        key = self.track_album.get(path) if path else None
        # Which list is playing, in the form the Stream Deck keys are set up with.
        if path is None or self._playing_queued:
            source_id = ""
        elif src in LIST_VIEWS:
            source_id = "smart:" + src[0]
        elif is_smart(src):
            source_id = "own:" + src[1]
        elif isinstance(src, str):
            source_id = src
        else:
            source_id = ""
        return {
            "playing": self.player.is_playing,
            "paused": bool(path) and not self.player.is_playing,
            "loaded": path is not None,
            "title": m["title"] if m else "",
            "artist": m["artist"] if m else "",
            "album": m["album"] if m else "",
            "position": round(min(self.player.position, self.player.length or 0), 1) if path else 0,
            "length": round(self.player.length or 0, 1) if path else 0,
            "volume": round(self.volume_var.get()),
            "muted": self._unmute_volume is not None,
            "shuffle": self.shuffle.get(),
            "repeat": self.repeat.get(),
            "source": source,
            "source_id": source_id,
            # Changes when the cover does, so the plugin only downloads it when needed.
            "cover_id": f"{abs(hash(key)):x}" if key and self.covers.has_cover(key) else "",
            "up_next": len(self.up_next),
            "in_playlists": [n for n, songs in self.playlists.items() if path in songs] if path else [],
            "output": self.player.device or "System default",
            "favourite": bool(path) and path in self.favourites,
            "sleep": self.sleep["mode"] if self.sleep else "off",
            "sleep_left": round(self.sleep_left() or 0),
            # The endless loop: ∞ is on (loop), or only because Music for a game loops (loop_game).
            "loop": bool(self.loop_on),
            "loop_game": not self.loop_on and bool(self.loop_wanted()),
            "loop_pass": self.loop_info()["pass"],
            "mini": "off" if self.mini is None or not self.mini.visible else "peek" if self.mini.peeking else "open",
            "starting_soon": round(self.soon.left) if self.soon is not None else None,
            "break": round(self.breaks.left) if self.breaks.on else None,
            "break_minutes": self.breaks.choice["minutes"],
            "plugins": self.plugins.remote_states(),
        }

    @staticmethod
    def _remote_id(path):
        """A short id of a song in Up next, for the remote control."""
        import zlib
        return f"{zlib.crc32(path.encode('utf-8', 'surrogatepass')):08x}"

    def cover_png(self, size, wanted=None):
        """The current song's cover as PNG bytes (called on the server's thread). With wanted
        (a cover_id from the state), None when the song playing now has another cover."""
        path = self.player.current
        key = self.track_album.get(path) if path else None
        if wanted and (not key or wanted != f"{abs(hash(key)):x}"):
            return None
        image = self.covers.album_image(key, size) if key else None
        return png_bytes(image) if image is not None else None

    def handle(self, command, p):
        """Run a remote command on the GUI thread. Returns a JSON-ready dict."""
        def number(name, default=None):
            try:
                return float(p[name])
            except (KeyError, ValueError):
                return default

        def on(name):
            value = p.get(name, "").lower()
            return None if value == "" else value in ("1", "true", "on", "yes")

        message = None
        if command == "state":
            return {"ok": True, "state": self.remote_state()}
        elif command == "playlists":
            # Everything the playlist dial can scroll through: Favourites, playlists, smart lists.
            items = [{"id": "smart:favourites", "name": "Favourites", "kind": "smart:favourites",
                      "count": len(self._view_paths(FAVOURITES))}]
            items += [{"id": name, "name": name, "kind": "playlist", "count": len(self._view_paths(name))}
                      for name in self.playlists]
            items += [{"id": "smart:" + view[0], "name": self._view_name(view), "kind": "smart:" + view[0],
                       "count": len(self._view_paths(view))} for view in SMART_VIEWS]
            # Own smart playlists: "own:" so they can't clash with a playlist, and with the smart lists
            # (the dial's "Favourites and smart lists" shows them).
            items += [{"id": "own:" + name, "name": name, "kind": "smart:own",
                       "count": len(self._view_paths(("smart", name)))} for name in self.smart]
            lists = [[name, self._view_name(view)] for name, view in REMOTE_LISTS.items()]
            lists += [["own:" + name, name] for name in self.smart]
            return {"ok": True, "playlists": list(self.playlists), "items": items, "lists": lists}
        elif command == "outputs":
            return {"ok": True, "outputs": output_devices(), "current": self.player.device}
        elif command.startswith("read/"):
            return self.plugins.remote("read", command[len("read/"):], p)
        elif command.startswith("plugin/"):
            reply = self.plugins.remote("act", command[len("plugin/"):], p)
            return {**reply, "state": self.remote_state()} if reply["ok"] else reply
        elif command == "play-pause":
            self.play_pause()
        elif command == "play":
            if not self.player.is_playing:
                self.play_pause()
        elif command == "pause":
            if self.player.is_playing:
                self.player.toggle_pause()
                self._update_play_button()
        elif command == "next":
            self.next()
        elif command == "previous":
            self.previous()
        elif command == "next-album":
            self.next_album()
        elif command == "sleep":
            mode = p.get("mode", "")
            if on("toggle") and self.sleep is not None:
                mode = "off"
            if mode == "time":
                minutes = number("minutes")
                if not minutes or minutes <= 0:
                    return {"ok": False, "error": "how many minutes?"}
                self.set_sleep("time", int(minutes) if minutes == int(minutes) else minutes)
            elif mode in ("song", "album"):
                if self.player.current is None:
                    return {"ok": False, "error": "nothing is playing"}
                self.set_sleep(mode)
            elif mode == "off":
                self.set_sleep("off")
            else:
                return {"ok": False, "error": "mode: time, song, album or off"}
        elif command == "break":
            # on: start or end it; without that it changes. minutes: instead of what was chosen last.
            want, minutes = on("on"), number("minutes")
            if minutes is not None and not 0 < minutes <= 180:
                return {"ok": False, "error": "how many minutes?"}
            if want is None or want != bool(self.breaks.on):
                if not self.breaks.toggle(minutes):
                    return {"ok": False, "error": "not while your “starting soon” music plays"}
        elif command == "starting-soon":
            # on: start or end it; without that it changes. minutes: instead of the time chosen last.
            want, minutes = on("on"), number("minutes")
            if minutes is not None and not 0 < minutes <= 360:
                return {"ok": False, "error": "how many minutes?"}
            if want is None or want != self._soon_plays():
                if self._soon_plays():
                    self.stop_soon()
                elif not self.soon_now(minutes):
                    return {"ok": False, "error": "not now" if not self.scanning else "the library is still loading"}
        elif command == "stop":
            self.stop()
        elif command == "loop":
            want = on("on")
            self.set_loop(not self.loop_on if want is None else want)
        elif command == "mini":
            seconds = number("seconds", PEEK_SECONDS)
            if not 1 <= seconds <= 120:
                return {"ok": False, "error": "seconds: 1 to 120"}
            self.peek_mini(seconds)
        elif command == "shuffle":
            want = on("on")
            self.shuffle.set(not self.shuffle.get() if want is None else want)
        elif command == "reshuffle":
            self.reshuffle()
        elif command == "repeat":
            mode = p.get("mode", "")
            if mode in ("off", "all", "one"):
                self.repeat.set(mode)
            else:
                self.cycle_repeat()
        elif command == "volume":
            target = number("set")
            if target is None:
                target = self.volume_var.get() + number("change", 0)
            self._unmute_volume = None
            self.change_volume(target - self.volume_var.get())
        elif command == "mute":
            want = on("on")
            muted = self._unmute_volume is not None
            if want is None:
                want = not muted
            if want and not muted:
                self._unmute_volume = self.volume_var.get()
                self.change_volume(-100)
            elif not want and muted:
                restore, self._unmute_volume = self._unmute_volume, None
                self.change_volume(restore - self.volume_var.get())
        elif command == "seek":
            if self.player.current:
                to = number("to")
                if to is None:
                    to = self.player.position + number("change", 0)
                self.player.seek(max(0, min(to, max(0, (self.player.length or 0) - 0.5))))
        elif command == "random":
            target = p.get("list", "current")
            if target == "current":
                view = self.queue_src if self.player.current else self.view
                if view == QUEUE or (self.player.current and self._playing_queued):
                    view = self.queue_src
            elif target == "all":
                view = LIBRARY
            elif target == "albums":
                view = ALBUMS
            elif target in REMOTE_LISTS:
                view = REMOTE_LISTS[target]
                if view != self.queue_src:
                    self._history_lists.pop(view, None)   # as it is right now
            elif target in self.playlists:
                view = target
            elif target.startswith("own:") and target[4:] in self.smart:
                view = ("smart", target[4:])
                if view != self.queue_src:
                    self._history_lists.pop(view, None)
            else:
                return {"ok": False, "error": f"no playlist called “{target}”"}
            if view != ALBUMS and not self._valid_view(view):
                view = LIBRARY
            self.play_random(view)
        elif command == "play-playlist":
            name = p.get("name", "")
            if name in REMOTE_LISTS:
                self._play_list(REMOTE_LISTS[name])
            elif name.startswith("own:") and name[4:] in self.smart:
                self._play_list(("smart", name[4:]))
            elif name in self.playlists:
                self.play_playlist(name)
            else:
                return {"ok": False, "error": f"no playlist called “{name}”"}
        elif command == "up-next":
            # The songs in Up next (at most 50), for the Music dock in OBS: id stays the same while the song is there.
            songs = [path for path in self.up_next if path in self.meta]
            return {"ok": True, "count": len(songs), "songs": [
                {"id": self._remote_id(path), "title": self.meta[path]["title"], "artist": self.meta[path]["artist"],
                 "who": self.plugins.requested(path)[0]} for path in songs[:50]]}
        elif command == "moods":
            return {"ok": True, "moods": list(self.moods.names)}
        elif command == "play-mood":
            name = p.get("name", "")
            if name not in self.moods.names:
                return {"ok": False, "error": f"no mood called “{name}”"}
            self.play_mood(name)
        elif command in ("up-next-remove", "up-next-move"):
            ids = {self._remote_id(path): path for path in self.up_next}
            path = ids.get(p.get("id", ""))
            if path is None:
                return {"ok": False, "error": "that song isn't in Up next any more"}
            if command == "up-next-remove":
                self.unqueue([path])
            else:
                self.move_queued(path, ids.get(p.get("before", "")))
        elif command == "moments":
            return moments.read(self)
        elif command in moments.COMMANDS:
            error = moments.act(self, command, p)
            if error is not None:
                return error
        elif command == "favourite":
            if self.player.current is None:
                return {"ok": False, "error": "nothing is playing"}
            self.toggle_favourite([self.player.current])
            message = "added to Favourites" if self.player.current in self.favourites \
                else "removed from Favourites"
        elif command == "add-current":
            name = p.get("playlist", "")
            if name not in self.playlists:
                return {"ok": False, "error": f"no playlist called “{name}”"}
            if self.player.current is None:
                return {"ok": False, "error": "nothing is playing"}
            already = self.player.current in self.playlists[name]
            self.add_to_playlist(name, [self.player.current])
            message = f"already in “{name}”" if already else f"added to “{name}”"
        elif command == "output":
            device = p.get("device", "")
            if device in ("", "default"):
                device = None
            elif device not in output_devices():
                return {"ok": False, "error": f"“{device}” isn't plugged in"}
            if not self.player.set_device(device):
                return {"ok": False, "error": f"couldn't open “{device}”"}
            self.output_pref = device
            self.output_var.set(device or "")
            self._flash(f"Playing on: {device or 'System default'}")
            self._save_state()
        else:
            return {"ok": False, "error": "unknown command"}
        reply = {"ok": True, "state": self.remote_state()}
        if message:
            reply["message"] = message
        return reply

    # ------------------------------------------------------------ window & tray
    def close_window(self):
        """The window's ✕."""
        self._window_button(CLOSE)

    def button_choices(self, button):
        """What the ✕ or minimise button can do now: hiding in the tray needs the icon there."""
        return [c for c in CHOICES[button] if c != TRAY or self.tray is not None]

    def button_choice(self, button):
        """What it does now."""
        choice = self.window_buttons[button]
        if choice in self.button_choices(button):
            return choice
        return TASKBAR if button == MINIMISE else ASK       # (hiding in the tray, without the icon)

    def set_button_choice(self, button, choice):
        self.window_buttons[button] = choice
        self._save_state()
        if self.settings_window is not None:
            self.settings_window.refresh()

    def _window_button(self, button):
        choice = self.button_choice(button)
        if choice != ASK:
            self._do_window_button(choice)
            return
        if self._question is not None and self._question.open:
            if self._question.button == button:
                self._question.lift()
                return
            self._question.close()

        def done(choice, remember):
            if remember:
                self.set_button_choice(button, choice)
            self._told_about_tray = True        # the question already did
            self._do_window_button(choice)
        choices = [c for c in self.button_choices(button) if c != ASK]
        self._question = ButtonQuestion(self, button, choices, self._place, done)

    def _do_window_button(self, choice):
        if choice == QUIT:
            self.on_close()
        elif choice == MINI:
            self.show_mini()
        elif choice == TASKBAR:
            if self.root.state() != "iconic":
                self._just_minimise = True
                self.root.iconify()
        else:
            self._save_state()
            self.root.withdraw()
            if not self._told_about_tray and self.tray is not None:
                self._told_about_tray = True
                self.tray.notify("Still playing" if self.player.is_playing else "Music Player is still open",
                                 "It's in the system tray. Right-click its icon to quit.")

    def _window_moved(self, event):
        if event.widget is self.root and self.root.state() in ("normal", "zoomed"):
            self._zoomed = self.root.state() == "zoomed"
            self._place = (self.root.winfo_rootx(), self.root.winfo_rooty(), event.width, event.height)

    def _window_back(self, event):
        if event.widget is self.root and self._question is not None and self._question.open and \
                self._question.button == MINIMISE:
            self._question.close()

    def _window_gone(self, event):
        """Minimised, or hidden by the player itself."""
        if event.widget is not self.root or self._closed or self.root.state() != "iconic":
            return
        if self._just_minimise:
            self._just_minimise = False
        elif not windows_key_down():    # (Win+D and Win+M minimise everything: just for a moment)
            self.root.after_idle(self._window_button, MINIMISE)

    def show_mini(self):
        """The mini player, instead of this window."""
        if self.mini is None:
            self.mini = MiniPlayer(self)
        self._save_state()
        self.root.withdraw()
        self.mini.show()

    def peek_mini(self, seconds=None):
        """The Stream Deck key: the mini player for a while, then gone again (unless the mouse is on it).
        Pressed while it peeks: gone now. While the mini player is open as the player, it just comes forward."""
        if self.mini is None:
            self.mini = MiniPlayer(self)
        if self.mini.visible and not self.mini.peeking:
            self.mini.win.lift()
        elif self.mini.peeking:
            self.mini.end_peek()
        else:
            self.mini.peek(seconds or PEEK_SECONDS)

    def set_mini_on_top(self, on):
        """Settings: the mini player stays on top of other windows."""
        self.mini_place["top"] = bool(on)
        self._save_state()
        if self.mini is not None:
            self.mini.update_on_top()

    def show_window(self):
        if self.mini is not None:
            self.mini.hide()
        self.root.deiconify()
        self.root.state("zoomed" if self._zoomed else "normal")
        self.root.lift()
        self.root.attributes("-topmost", True)     # come to the front, then behave normally
        self.root.after(200, lambda: self.root.attributes("-topmost", False))
        self.root.focus_force()

    def set_autostart(self, on, parent=None):
        """Settings: start the player together with Windows."""
        try:
            autostart.turn_on() if on else autostart.turn_off()
        except OSError as exc:
            messagebox.showerror("Start with Windows", f"Windows didn't allow that.\n\n{exc}", parent=parent or self.root)
            return
        if on and not self._autostart_told:         # only the very first time
            self._autostart_told = True
            self._save_state()
            messagebox.showinfo("Start with Windows", "Music Player now starts by itself when you start your PC.\n\n"
                                "You can turn this off in Settings › Window.", parent=parent or self.root)

    def _toggle_tray(self, save=True):
        """Settings: tray icon on or off."""
        if self.tray_var.get() and self.tray is None:
            tray = Tray(os.path.join(ASSETS_DIR, "icon.png"))
            if tray.start():
                self.tray = tray
                self._update_tray()
            else:
                self.tray_var.set(False)
                self._flash("The tray icon isn't available (pystray isn't installed)")
        elif not self.tray_var.get() and self.tray is not None:
            self.tray.stop()
            self.tray = None
        if save:
            self._save_state()

    def _tray_command(self, command):
        if command == "show":
            self.show_window()
        elif command == "mini":
            self.show_mini()
        elif command == "settings":
            self.show_window()
            self.open_settings()
        elif command == "quit":
            self.on_close()
        elif command == "play_pause":
            self.play_pause()
        elif command == "next":
            self.next()
        elif command == "previous":
            self.previous()
        elif command == "favourite" and self.player.current:
            self.toggle_favourite([self.player.current])
        if not self._closed:
            self._update_tray()

    def _update_tray(self):
        if self.tray is None:
            return
        path = self.player.current
        m = self.meta.get(path) if path else None
        if m:
            title = f"{m['title']} — {m['artist']}" if m["artist"] else m["title"]
            tooltip = f"{'' if self.player.is_playing else 'Paused: '}{title}"
        else:
            title, tooltip = "Nothing playing", "Music Player"
        if self.popup_var.get() and self.tray.pointed > 0:
            tooltip = ""                # the pop-up shows it
        # (Between two songs it's neither for a moment: then the icon stays as it is.)
        if path is None or self.player.is_playing or self.player.paused:
            self.tray.show_status(None if path is None else PLAYING if self.player.is_playing else PAUSED)
        self.tray.update(title if len(title) <= 60 else title[:59] + "…", self.player.is_playing,
                         path is not None, bool(path) and path in self.favourites, tooltip)

    def _notify_song(self, path):
        """A notification for the song that just started, while the window is hidden or
        in the background (not while you're using it: you can see it there)."""
        if self.tray is None or not self.notify_var.get() or path not in self.meta:
            return
        if self.mini is not None and self.mini.visible:
            return                      # it's visible there
        hidden = self.root.state() == "withdrawn" or self.root.state() == "iconic"
        if not hidden and self.root.focus_displayof() is not None:
            return
        m = self.meta[path]
        self.tray.notify(m["title"], " — ".join(x for x in (m["artist"], m["album"]) if x))

    def on_close(self):
        """Quit: save everything and close."""
        self.plugins.stop_all()
        if self.file_drop is not None:
            self.file_drop.close()
        self._closed = True
        self._save_state()
        if self.tray is not None:
            self.tray.stop()
            self.tray = None
        if self.instance_guard is not None:
            self.instance_guard.close()
        self.analyzer.close()
        self.game_music.close()
        self.watcher.close()
        self._log_listen()
        self.loudness.save(force=True)
        self.moods.save(force=True)
        self.rounds.save()
        self.better.save(force=True)
        self.loops.save(force=True)
        self.trims.save(force=True)
        self.added.save(force=True)
        self.cache.save(self.library + self._unloaded_saved, background=False)
        self.covers.save_thumb_cache(None if self.scanning else self.album_rows, background=False)
        if self.media_keys is not None:
            self.media_keys.stop()
        if self.remote is not None:
            self.remote.stop()
        self.album_grid.close()
        self.artist_grid.close()
        self.series_grid.close()
        if self.duplicates_window is not None:
            self.duplicates_window.close()
        if self.checkup_window is not None:
            self.checkup_window.close()
        if self.copy_window is not None:
            self.copy_window.stop()
            self.copy_window.job = None
            self.copy_window.close()
        # Cancel pending timers (tick, scan steps) so none fire after the window is gone.
        # (Cancelled in Tcl directly: root.after_cancel() would also delete the
        # callback of a timer owned by another widget, which then fails to clean up.)
        for after_id in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.tk.call("after", "cancel", after_id)
        self.player.quit()
        report.closed(DATA_DIR)
        self.root.destroy()


ASSETS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")


def _log_errors_to_file():
    """Started without a console (the shortcut / pythonw): errors would vanish,
    so write them to the day's file in data/logs/app instead."""
    if sys.stderr is not None:
        return None
    log = app_log()
    sys.stderr = sys.stdout = ErrorStream(
        log, f"Music Player {__version__}, started at {time.strftime('%H:%M:%S')}")
    return log


def app_log():
    return DayLog(os.path.join(DATA_DIR, "logs", "app"))


def main():
    log = _log_errors_to_file()
    guard = InstanceGuard(files=openwith.files_in(sys.argv[1:]))
    if not guard.claim():
        return      # already running: that one shows itself
    for folder, name in (("app", "errors.log"), ("plugins", "plugins.log")):    # from before 1.2.5
        for old in (name + ".old", name):
            if os.path.exists(os.path.join(DATA_DIR, "logs", old)):
                DayLog(os.path.join(DATA_DIR, "logs", folder)).take_over(os.path.join(DATA_DIR, "logs", old))
    if sys.platform == "win32":
        try:  # own taskbar button and icon, instead of Python's
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("MusicPlayer.App")
        except (AttributeError, OSError):
            pass
    with_windows = autostart.FLAG in sys.argv
    # Shift held down: no plugins this time, in case one of them breaks the player. Looked at now and
    # right before they'd start. (Not when Windows starts the player: someone may just be typing.)
    without_plugins = NO_PLUGINS in sys.argv or (not with_windows and shift_down())
    autostart.repair()
    if with_windows:
        settings = load_json(os.path.join(DATA_DIR, "settings", "settings.json"), {})
        autostart.wait_for_output(settings.get("output_device") if isinstance(settings, dict) else None, guard.asked)
    root = tk.Tk()
    if with_windows:
        root.withdraw()         # until it's known if it should stay hidden
    try:
        root.iconbitmap(default=os.path.join(ASSETS_DIR, "icon.ico"))
    except tk.TclError:
        pass
    try:
        app = MusicApp(root, with_windows, without_plugins)
        app.instance_guard = guard
        if guard.files:
            root.after(300, lambda: app.open_files(guard.files))
        threading.Thread(target=openwith.repair, args=(app.open_with.get(),), daemon=True).start()
        if with_windows and not (app.autostart_hidden.get() and app.tray is not None):
            root.deiconify()
    except Exception:
        if log is None:
            raise
        import traceback
        traceback.print_exc()
        messagebox.showerror("Music Player", "The music player couldn't start.\n\n"
                             f"Details were saved to:\n{log.path()}")
        root.destroy()
        return
    root.mainloop()
