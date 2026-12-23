"""Music for a game: when a game starts, its music plays (its soundtrack, or a list chosen for it); when it closes, the
music goes back to what played before.

How it knows which game runs, every few seconds on a thread of its own:
- Steam says which of its games runs (the registry: HKCU\\Software\\Valve\\Steam, RunningAppID), and its name is in
  that game's appmanifest_<id>.acf.
- Other games: the programs that run (by the name of their .exe), for games the user added (or that are known).
- While the user is live on Twitch: their category, if it's the name of a game here (see app.py).
Nothing is sent anywhere. Kept in data/library/games.json.
"""

import ctypes
import os
import re
import sys
import threading
import time

from .jsonfile import load_json, write_json

VERSION = 1
EVERY = 5                               # seconds between two looks
KNOWN = {"league of legends.exe": "League of Legends"}      # programs that are games, without adding them
HELPER = {"League of Legends"}          # their music is up to Stream helper (Settings › League of Legends)
IF_PLAYING = (("after", "Switch after this song"), ("now", "Switch right away"), ("idle", "Only when nothing plays"))
VOLUME = (("as", "As it is"), ("80", "80%"), ("60", "60%"), ("40", "40%"), ("20", "20%"))
AFTER = (("back", "Back to what played before"), ("keep", "Keep playing the game's music"), ("stop", "Stop after this song"))
RULES = {"on": True, "if_playing": "after", "shuffle": True, "volume": "as", "after": "back"}
_WORDS = re.compile(r"[^\w]+")
_LEFT_OUT = {"soundtrack", "original", "ost", "the", "music", "official", "digital", "deluxe", "edition", "complete",
             "gamerip", "score", "vol", "volume", "of", "a"}


def simple(name):
    """A name to compare: small letters, without punctuation and words like "Original Soundtrack"."""
    return " ".join(w for w in _WORDS.sub(" ", str(name).casefold().replace("™", "").replace("®", "")).split()
                    if w not in _LEFT_OUT)


# ------------------------------------------------------------------ what runs
def steam_folder():
    if sys.platform != "win32":
        return None
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            return winreg.QueryValueEx(key, "SteamPath")[0]
    except OSError:
        return None


def steam_running():
    """The appid of the Steam game that runs now, or 0."""
    if sys.platform != "win32":
        return 0
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            return int(winreg.QueryValueEx(key, "RunningAppID")[0] or 0)
    except (OSError, ValueError):
        return 0


def steam_libraries(folder):
    """Steam's library folders (each with a steamapps folder)."""
    found = [folder] if folder else []
    try:
        with open(os.path.join(folder, "steamapps", "libraryfolders.vdf"), encoding="utf-8", errors="replace") as f:
            found += re.findall(r'"path"\s+"([^"]+)"', f.read())
    except (OSError, TypeError):
        pass
    return list(dict.fromkeys(os.path.normcase(os.path.normpath(p.replace("\\\\", "\\"))) for p in found))


def steam_name(appid, libraries):
    for library in libraries:
        try:
            with open(os.path.join(library, "steamapps", f"appmanifest_{appid}.acf"), encoding="utf-8", errors="replace") as f:
                found = re.search(r'"name"\s+"([^"]+)"', f.read())
        except OSError:
            continue
        if found and not re.fullmatch(r"appid_\d+", found.group(1)):
            return found.group(1)
    return None


class _ProcessEntry(ctypes.Structure):
    _fields_ = [("dwSize", ctypes.c_ulong), ("cntUsage", ctypes.c_ulong), ("th32ProcessID", ctypes.c_ulong),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", ctypes.c_ulong), ("cntThreads", ctypes.c_ulong),
                ("th32ParentProcessID", ctypes.c_ulong), ("pcPriClassBase", ctypes.c_long), ("dwFlags", ctypes.c_ulong),
                ("szExeFile", ctypes.c_wchar * 260)]


def programs():
    """The names of the programs that run now, in small letters ("league of legends.exe")."""
    if sys.platform != "win32":
        return set()
    kernel = ctypes.windll.kernel32
    kernel.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    snapshot = kernel.CreateToolhelp32Snapshot(0x2, 0)
    if not snapshot or snapshot == ctypes.c_void_p(-1).value:
        return set()
    names = set()
    try:
        entry = _ProcessEntry()
        entry.dwSize = ctypes.sizeof(_ProcessEntry)
        more = kernel.Process32FirstW(ctypes.c_void_p(snapshot), ctypes.byref(entry))
        while more:
            names.add(entry.szExeFile.casefold())
            more = kernel.Process32NextW(ctypes.c_void_p(snapshot), ctypes.byref(entry))
    finally:
        kernel.CloseHandle(ctypes.c_void_p(snapshot))
    return names


class Watcher:
    """Looks every few seconds which game runs; told(key, name, how) on the app's thread when that changes (key None:
    no game). key: "steam:<appid>" or "exe:<program.exe>"; how: "steam" or "program"."""

    def __init__(self, store, call_soon):
        self.store, self.call_soon = store, call_soon
        self.told = lambda key, name, how: None
        self.now = None                 # (key, name, how) of the game that runs, or None
        self._stop = threading.Event()
        self._libraries = None
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self._thread.start()

    def close(self):
        self._stop.set()

    def _look(self):
        appid = steam_running()
        if appid:
            if self._libraries is None:
                self._libraries = steam_libraries(steam_folder())
            name = steam_name(appid, self._libraries) or self.store.name_of(f"steam:{appid}") or f"Steam game {appid}"
            return f"steam:{appid}", name, "steam"
        wanted = self.store.programs()
        if wanted:
            running = programs()
            for program, name in wanted.items():
                if program in running:
                    return f"exe:{program}", name, "program"
        return None

    def _run(self):
        while not self._stop.is_set():
            try:
                found = self._look()
            except Exception:
                found = self.now
            if (found and found[0]) != (self.now and self.now[0]):
                self.now = found
                self.call_soon(lambda f=found: self.told(*(f or (None, None, None))))
            self._stop.wait(EVERY)


# ------------------------------------------------------------------ what's kept
class GameStore:
    def __init__(self, path):
        self.path = path
        data = load_json(path, {})
        ok = data.get("version") == VERSION
        games = data.get("games") if ok else None
        self.games = {k: v for k, v in games.items() if isinstance(v, dict) and v.get("name")} if isinstance(games, dict) else {}
        rules = data.get("rules") if ok and isinstance(data.get("rules"), dict) else {}
        self.rules = {**RULES, **{k: v for k, v in rules.items() if k in RULES}}

    def save(self):
        write_json(self.path, {"version": VERSION, "games": self.games, "rules": self.rules})

    def name_of(self, key):
        game = self.games.get(key)
        return game["name"] if game else None

    def programs(self):
        """program name -> game name, for the games that are programs (known ones too)."""
        out = dict(KNOWN)
        for key, game in self.games.items():
            if key.startswith("exe:"):
                out[key[4:]] = game["name"]
        return out

    def seen(self, key, name, how):
        """A game ran: it's on the list from then on. Returns its entry."""
        game = self.games.get(key)
        if game is None:
            game = self.games[key] = {"name": name, "how": how, "music": "helper" if name in HELPER else "auto",
                                      "first": time.time()}
            self.save()
        elif name and game["name"] != name and not name.startswith("Steam game "):
            game["name"] = name
            self.save()
        return game

    def add_program(self, path):
        program = os.path.basename(path).casefold()
        if not program.endswith(".exe"):
            return None
        key = f"exe:{program}"
        if key not in self.games:
            name = KNOWN.get(program) or os.path.splitext(os.path.basename(path))[0]
            self.games[key] = {"name": name, "how": "program", "music": "helper" if name in HELPER else "auto",
                               "first": time.time()}
            self.save()
        return key

    def remove(self, key):
        self.games.pop(key, None)
        self.save()

    def set_music(self, key, music):
        if key in self.games:
            self.games[key]["music"] = music
            self.save()

    def set_rule(self, name, value):
        self.rules[name] = value
        self.save()

    def by_name(self, name):
        """The game (key) with this name (the Twitch category), or None."""
        wanted = simple(name)
        return next((k for k, g in self.games.items() if simple(g["name"]) == wanted), None) if wanted else None


def soundtrack(name, albums, is_steam=lambda path: False):
    """The album (key) that is most likely the soundtrack of this game, or None.
    albums: {album key ("album", artist, title): its songs (a set or list)}."""
    wanted = simple(name)
    if not wanted:
        return None
    best, best_score = None, 0
    for key, songs in albums.items():
        if not (isinstance(key, tuple) and len(key) == 3 and key[0] == "album"):
            continue
        title = simple(key[2])
        if not title or not songs:
            continue
        if title == wanted:
            score = 100
        elif title.startswith(wanted + " ") or f" {wanted} " in f" {title} ":
            score = 60 - min(30, len(title) - len(wanted))      # "hollow knight gods nightmares" a bit lower
        elif wanted.startswith(title + " ") and len(title) >= 6:
            score = 40
        else:
            continue
        raw = key[2].casefold()
        if "soundtrack" in raw or "ost" in raw.split():
            score += 15
        if is_steam(next(iter(songs))):
            score += 10
        score += min(10, len(songs) // 5)
        if score > best_score:
            best, best_score = key, score
    return best
