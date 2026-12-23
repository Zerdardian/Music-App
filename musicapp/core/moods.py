"""Moods: the songs by how they feel (Calm, Chill, Happy, Hype, Epic, Sad, Dark, Focus, and moods of the user's own).

The player guesses one or two moods for each song. It measures tempo, energy and brightness in the background (see
analysis.py, "mood"), as it does for loudness, and looks at words in the title and album ("Boss", "Lullaby", "Battle").
What the user sets themselves always wins over the guess. Nothing is written in the files: it's all kept in
data/library/moods.json, with the size and modified time of each measured file so a changed file is measured again.
"""

import re
import time

from .filenames import is_steam
from .jsonfile import load_json, write_json

VERSION = 1
DEFAULT_MOODS = (("Calm", "#3f7fbf"), ("Chill", "#3fa6a0"), ("Happy", "#d8b040"), ("Hype", "#d8507a"),
                 ("Epic", "#8a4bd8"), ("Sad", "#4b5fa0"), ("Dark", "#5a5a6c"), ("Focus", "#3fa66b"))
COLORS = ("#3f7fbf", "#3fa6a0", "#d8b040", "#d8507a", "#8a4bd8", "#4b5fa0", "#5a5a6c", "#3fa66b", "#c8743c", "#a0a040")
MEASURE = (("idle", "When the player is idle"), ("always", "Always, in the background"), ("never", "Never"))
MAX_NAME = 30

# Words in a title or album (whole words, small letters) that say something about a mood.
WORDS = {
    "Calm": ("lullaby", "sleep", "sleeping", "rest", "calm", "peace", "peaceful", "quiet", "gentle", "serene", "dawn",
             "snow", "starlight", "stars", "moonlight", "ocean", "rain", "ambient", "reverie", "dream", "dreams"),
    "Chill": ("chill", "lofi", "lo-fi", "relax", "relaxing", "cafe", "café", "beach", "lounge", "breeze", "town",
              "village", "shop", "home", "garden", "afternoon", "summer", "island", "jazz", "bossa"),
    "Happy": ("happy", "joy", "fun", "sunny", "sunshine", "party", "celebration", "festival", "smile", "sweet",
              "candy", "picnic", "friends", "victory", "fanfare", "jolly", "cheerful", "bright", "carnival"),
    "Hype": ("hype", "rush", "race", "racing", "speed", "run", "running", "chase", "turbo", "fever", "dance",
             "rave", "drive", "rock", "go", "jump", "fast", "power", "beat"),
    "Epic": ("boss", "battle", "final", "epic", "legend", "legendary", "hero", "heroes", "war", "showdown", "overture",
             "anthem", "rage", "titan", "king", "queen", "kingdom", "destiny", "fight", "duel", "clash", "storm", "rise", "ascension"),
    "Sad": ("sad", "tears", "farewell", "goodbye", "lament", "loss", "sorrow", "alone", "lonely", "memories",
            "memory", "requiem", "elegy", "grief", "melancholy", "forgotten", "regret", "rain", "lost"),
    "Dark": ("dark", "darkness", "shadow", "shadows", "evil", "death", "doom", "haunted", "nightmare", "cave",
             "dungeon", "ghost", "abyss", "creepy", "hell", "demon", "void", "crypt", "sinister", "fear", "curse"),
    "Focus": ("study", "focus", "work", "puzzle", "menu", "map", "lab", "laboratory", "think", "thinking", "code",
              "factory", "research", "library", "loop"),
}
_WORD = re.compile(r"[\w'-]+")
_MOODS_OF = {}
for _mood, _words in WORDS.items():
    for _word in _words:
        _MOODS_OF.setdefault(_word, []).append(_mood)


def guess(features, title="", album=""):
    """One or two moods (names of DEFAULT_MOODS), from what was measured and words in the title and album.
    features: {"bpm", "energy" (0-1), "bright" (0-1), "minor" (-1 major … 1 minor), "steady" (0-1)} or None."""
    scores = dict.fromkeys((name for name, _ in DEFAULT_MOODS), 0.0)
    hits = {}
    for word in set(_WORD.findall(f"{title} {album}".casefold())):
        for mood in _MOODS_OF.get(word, ()):
            hits[mood] = hits.get(mood, 0) + 1
    for mood, n in hits.items():
        scores[mood] += 1.2 + 0.3 * (n - 1)
    if features:
        bpm, energy, bright = features.get("bpm") or 0, features.get("energy", 0.5), features.get("bright", 0.5)
        minor, steady = features.get("minor", 0.0), features.get("steady", 0.5)
        fast = max(0.0, min(1.0, (bpm - 95) / 50)) if bpm else 0.5
        slow = 1 - fast
        quiet, loud = 1 - energy, energy
        major = max(0.0, -minor)
        sad = max(0.0, minor)
        steady = max(0.0, min(1.0, (steady - 0.7) / 0.25))     # (most music keeps a beat: only a very even one counts)
        scores["Calm"] += quiet * slow * 1.5 + 0.2 * (1 - bright)
        scores["Chill"] += (1 - abs(energy - 0.4) * 2) * 0.6 + 0.3 * slow + 0.2 * major
        scores["Happy"] += major * 0.8 + 0.4 * bright * (1 - loud * fast) + 0.2 * fast
        scores["Hype"] += loud * fast * 2.0 + 0.2 * bright
        scores["Epic"] += loud * 0.9 + 0.5 * sad + 0.2 * (1 - steady)
        scores["Sad"] += sad * quiet * 1.7 + 0.2 * slow
        scores["Dark"] += sad * 0.6 + 0.5 * (1 - bright) * (0.5 + loud / 2)
        scores["Focus"] += steady * 0.7 + 0.3 * (1 - abs(energy - 0.45) * 2) - 0.2 * fast
    elif not any(scores.values()):
        return []
    order = sorted(scores, key=scores.get, reverse=True)
    best = scores[order[0]]
    if best <= 0.6:
        return []
    return order[:2] if scores[order[1]] >= best * 0.85 else order[:1]


def features_from(entry):
    """What's kept for a measured song -> the features for guess, or None."""
    if not entry or len(entry) < 7 or entry[2] is None:
        return None
    return {"bpm": entry[2], "energy": entry[3], "bright": entry[4], "minor": entry[5], "steady": entry[6]}


class MoodStore:
    def __init__(self, path):
        self.path = path
        data = load_json(path, {})
        ok = data.get("version") == VERSION
        measured, own, moods = (data.get(k) if ok else None for k in ("measured", "own", "moods"))
        self.measured = measured if isinstance(measured, dict) else {}     # path -> [mtime, size, bpm, energy, bright, minor, steady]
        self.own = {p: [str(n) for n in v] for p, v in own.items() if isinstance(v, list)} if isinstance(own, dict) else {}
        self.moods = ([{"name": str(m["name"])[:MAX_NAME], "color": str(m.get("color") or COLORS[0])}
                       for m in moods if isinstance(m, dict) and m.get("name")]
                      if isinstance(moods, list) else [{"name": n, "color": c} for n, c in DEFAULT_MOODS])
        self.guessing = data.get("guess") is not False if ok else True
        self.with_steam = data.get("steam") is not False if ok else True
        self.measure = data.get("measure") if ok and data.get("measure") in dict(MEASURE) else "idle"
        renamed = data.get("renamed") if ok else None
        self.renamed = renamed if isinstance(renamed, dict) else {}     # a default mood -> its name now (for the guess)
        self.failed = set()
        self._guessed = {}              # path -> the guess (until something changes)
        self._dirty = 0
        self._last_save = time.monotonic()
        self.version = 0                # goes up with every change: lists of a mood are put together again

    # ------------------------------------------------------------ the moods themselves
    @property
    def names(self):
        return [m["name"] for m in self.moods]

    def color(self, name):
        return next((m["color"] for m in self.moods if m["name"] == name), COLORS[0])

    def add(self, name, color=None):
        name = " ".join(str(name).split())[:MAX_NAME]
        if not name or name.casefold() in {n.casefold() for n in self.names}:
            return False
        self.moods.append({"name": name, "color": color or COLORS[len(self.moods) % len(COLORS)]})
        self._changed()
        return True

    def rename(self, old, new):
        new = " ".join(str(new).split())[:MAX_NAME]
        if not new or new == old or new.casefold() in {n.casefold() for n in self.names if n != old}:
            return False
        for mood in self.moods:
            if mood["name"] == old:
                mood["name"] = new
        for path, names in self.own.items():
            self.own[path] = [new if n == old else n for n in names]
        for default, now in list(self.renamed.items()):
            if now == old:
                self.renamed[default] = new
        if old in dict(DEFAULT_MOODS) and old not in self.renamed:
            self.renamed[old] = new
        self._changed()
        return True

    def recolor(self, name, color):
        for mood in self.moods:
            if mood["name"] == name:
                mood["color"] = color
        self._changed()

    def remove(self, name):
        self.moods = [m for m in self.moods if m["name"] != name]
        for path in list(self.own):
            self.own[path] = [n for n in self.own[path] if n != name]
        self._changed()

    def move_mood(self, name, step):
        names = self.names
        if name not in names:
            return
        i = names.index(name)
        j = max(0, min(len(names) - 1, i + step))
        self.moods.insert(j, self.moods.pop(i))
        self._changed()

    def set_rule(self, name, value):
        setattr(self, {"guess": "guessing", "steam": "with_steam", "measure": "measure"}[name], value)
        self._changed()

    # ------------------------------------------------------------ the moods of songs
    def guessed(self, path, meta):
        """The guess for a song (the default moods only, as far as they're still there)."""
        found = self._guessed.get(path)
        if found is None:
            m = meta.get(path) or {}
            names = guess(features_from(self.measured.get(path)), m.get("title") or "", m.get("album") or "")
            found = self._guessed[path] = tuple(n for n in (self.renamed.get(n, n) for n in names) if n in self.names)
        return found

    def of(self, path, meta):
        """The moods of a song: the user's own, or else the guess."""
        if path in self.own:
            return tuple(n for n in self.own[path] if n in self.names)
        if not self.guessing or not self.with_steam and is_steam(path):
            return ()
        return self.guessed(path, meta)

    def is_own(self, path):
        return path in self.own

    def songs(self, name, library, meta):
        return [p for p in library if name in self.of(p, meta)]

    def counts(self, library, meta):
        out = dict.fromkeys(self.names, 0)
        for path in library:
            for name in self.of(path, meta):
                if name in out:
                    out[name] += 1
        return out

    def with_any(self, library, meta):
        return sum(1 for p in library if self.of(p, meta))

    def set(self, paths, name, on, meta):
        """Set (or clear) a mood for these songs: from then on, their moods are the user's own."""
        for path in paths:
            now = list(self.of(path, meta))
            if on and name not in now:
                now.append(name)
            elif not on:
                now = [n for n in now if n != name]
            self.own[path] = now
        self._changed()

    def back_to_guess(self, paths):
        for path in paths:
            self.own.pop(path, None)
        self._changed()

    # ------------------------------------------------------------ measuring
    def known(self, path):
        return path in self.measured or path in self.failed

    def put(self, path, mtime, size, features):
        if mtime is None:
            self.failed.add(path)
            return
        f = features or {}
        self.measured[path] = [mtime, size, f.get("bpm"), f.get("energy"), f.get("bright"), f.get("minor"), f.get("steady")]
        self._guessed.pop(path, None)
        self._dirty += 1
        self.version += 1

    def wanted(self, path):
        """Worth measuring? (Not when guessing is off, nor Steam's files when those are left out.)"""
        return self.guessing and (self.with_steam or not is_steam(path)) and not self.known(path) and path not in self.own

    def progress(self, library):
        """(measured, songs that can be measured)."""
        todo = [p for p in library if self.with_steam or not is_steam(p)]
        return sum(1 for p in todo if p in self.measured or p in self.failed), len(todo)

    def move(self, moved):
        for old, new in moved.items():
            for store in (self.measured, self.own):
                if old in store:
                    store[new] = store.pop(old)
        self._guessed.clear()
        self._changed()
        self.save(force=True)

    def forget_meta(self):
        """Titles or albums changed: guess again."""
        self._guessed.clear()
        self.version += 1

    def _changed(self):
        self._guessed.clear()
        self._dirty += 1
        self.version += 1
        self.save(force=True)

    def save(self, force=False):
        if not self._dirty or (not force and time.monotonic() - self._last_save < 60):
            return
        if write_json(self.path, {"version": VERSION, "moods": self.moods, "own": self.own, "measured": self.measured,
                                  "guess": self.guessing, "steam": self.with_steam, "measure": self.measure,
                                  "renamed": self.renamed}):
            self._dirty = 0
            self._last_save = time.monotonic()


def is_mood(view):
    """One mood's songs: ("mood", name)."""
    return isinstance(view, tuple) and len(view) == 2 and view[0] == "mood"

