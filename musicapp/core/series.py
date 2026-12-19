"""Which game series an album belongs to, for the Series view: "Mario Kart 8" and "Paper Mario" are both Super Mario.

Guessed from the album's name, with the words of each series below. The user can change those words and the name,
hide a series, make their own, and say for one album which series it's in: that always goes before the guess.
Nothing of this is written in the music files. It's kept in data/library/series.json:

    {"series": {"kirby": {"name": "Kirby", "words": ["kirby"], "hidden": false}, "own-3f2a…": {…}},
     "albums": [[artist, title, "kirby"], [artist, title, ""]]}        ("" = in no series)
"""

import re
import unicodedata
import uuid

from .jsonfile import load_json, write_json

# name: words. The first one that fits is it, so Super Smash Bros. (with "… : Kirby Series") comes before the others.
KNOWN = {
    "Super Smash Bros.": "smash bros",
    "The Legend of Zelda": "zelda, hyrule",
    "Pokémon": "pokemon",
    "Kirby": "kirby",
    "Splatoon": "splatoon, splatune, splatunes, squid beatz",
    "Animal Crossing": "animal crossing, k.k, k. funk",
    "Donkey Kong": "donkey kong",
    "Metroid": "metroid, samus",
    "WarioWare": "warioware, wario land, wario world",
    "Super Mario": "mario, luigi, luigi's, captain toad, princess peach, yoshi's, bowser's",
    "Yoshi": "yoshi",
    "Pikmin": "pikmin",
    "Fire Emblem": "fire emblem",
    "Xenoblade Chronicles": "xenoblade",
    "F-Zero": "f-zero",
    "Star Fox": "star fox, starfox",
    "EarthBound": "earthbound, mother 3",
    "Wii Sports & Party": "wii sports, wii party, wii play, wii fit",
    "Rhythm Heaven": "rhythm heaven, rhythm paradise",
    "Minecraft": "minecraft",
    "Persona": "persona 1, persona 2, persona 3, persona 4, persona 5, persona5, persona q, persona4, persona3",
    "Hearthstone": "hearthstone",
    "World of Warcraft": "world of warcraft, warcraft iii, warcraft ii",
    "Genshin Impact": "genshin impact",
    "Honkai": "honkai",
    "Muse Dash": "muse dash, muse radio, happy otaku pack, give up treatment, cute is everything, cute is everyting, "
                 "budget is burning",
    "Kingdom Hearts": "kingdom hearts",
    "Final Fantasy": "final fantasy",
    "Dragon Quest": "dragon quest",
    "NieR": "nier automata, nier replicant, nier gestalt, nier: automata, nier:automata",
    "Sonic the Hedgehog": "sonic the hedgehog, sonic colors, sonic colours, sonic generations, sonic mania, sonic adventure, "
                          "sonic frontiers, sonic unleashed, sonic forces, sonic heroes, sonic rush, sonic cd, sonic riders, "
                          "sonic racing, sonic advance, shadow the hedgehog",
    "Mega Man": "mega man, megaman, rockman",
    "Castlevania": "castlevania",
    "Metal Gear": "metal gear",
    "Street Fighter": "street fighter",
    "Tekken": "tekken",
    "Monster Hunter": "monster hunter",
    "Resident Evil": "resident evil, biohazard",
    "Silent Hill": "silent hill",
    "Devil May Cry": "devil may cry",
    "Ace Attorney": "ace attorney",
    "Bayonetta": "bayonetta",
    "Dark Souls": "dark souls, demon's souls, elden ring, bloodborne",
    "Undertale & Deltarune": "undertale, deltarune",
    "Hollow Knight": "hollow knight",
    "Hades": "hades ii, hades: original soundtrack, hades original soundtrack",
    "Clair Obscur": "clair obscur",
    "Terraria": "terraria",
    "Stardew Valley": "stardew valley",
    "DOOM": "doom eternal, doom: the dark ages, doom original game soundtrack, doom 64, doom 3, doom ii",
    "Halo": "halo: combat evolved, halo combat evolved, halo 2, halo 3, halo 4, halo 5, halo infinite, halo: reach, "
            "halo reach, halo wars",
    "Destiny": "destiny: the, destiny 2, destiny original soundtrack",
    "Horizon": "horizon zero dawn, horizon: zero dawn, horizon forbidden west",
    "The Witcher": "the witcher, witcher 3",
    "The Elder Scrolls": "elder scrolls, skyrim, morrowind",
    "Assassin's Creed": "assassin's creed",
    "Crash Bandicoot": "crash bandicoot",
    "Spyro": "spyro",
    "Rayman & Rabbids": "rayman, rabbids",
    "Ratchet & Clank": "ratchet & clank, ratchet and clank",
    "Portal": "portal 2, portal stories, portal soundtrack, portal original soundtrack, portal",
    "Half-Life": "half-life",
    "Plants vs. Zombies": "plants vs. zombies, plants vs zombies",
    "Friday Night Funkin'": "friday night funkin",
    "A Hat in Time": "a hat in time",
    "Deep Rock Galactic": "deep rock galactic",
    "Risk of Rain": "risk of rain",
    "Dead Cells": "dead cells",
    "Enter the Gungeon": "enter the gungeon, exit the gungeon",
    "Slime Rancher": "slime rancher",
    "Two Point": "two point hospital, two point campus, two point museum",
    "Ultimate Chicken Horse": "ultimate chicken horse",
    "Rhythm Thief": "rhythm thief",
    "Dillon's Rolling Western": "dillon's rolling western",
    "Grim Fandango": "grim fandango",
    "Dorfromantik": "dorfromantik",
    "Ori": "ori and the",
    "Touhou": "touhou",
    "Overwatch": "overwatch",
    "Five Nights at Freddy's": "five nights at freddy's",
}


def plain(text):
    """Lower case, without accents, and with straight apostrophes."""
    text = unicodedata.normalize("NFKD", text.replace("’", "'").casefold())
    return "".join(ch for ch in text if not unicodedata.combining(ch))


def split_words(text):
    """What's typed in the dialog: "kirby, dream land" -> ["kirby", "dream land"]."""
    return list(dict.fromkeys(w for w in (" ".join(part.split()) for part in text.split(",")) if w))


def _pattern(words):
    """Finds one of the words in a plain() name. Whole words only (Persona isn't in "Personal"), but a number may
    follow: "Splatoon2". None if there are no words."""
    words = [plain(w) for w in words if w.strip()]
    return re.compile("|".join(r"(?<!\w)" * bool(re.match(r"\w", w)) + re.escape(w) +
                               r"(?![^\W\d_])" * bool(re.search(r"\w$", w)) for w in words)) if words else None


def _id(name):
    return plain(name)


def is_series(view):
    """One series: ("series", its id)."""
    return isinstance(view, tuple) and len(view) == 2 and view[0] == "series"


class Series:
    def __init__(self, path):
        self.path = path
        saved = load_json(path, {})
        saved = saved if isinstance(saved, dict) else {}
        self.changed = {}           # id -> {"name", "words", "hidden"}: changed by the user, or their own
        series = saved.get("series")
        for sid, spec in (series.items() if isinstance(series, dict) else ()):
            if isinstance(spec, dict) and isinstance(spec.get("name"), str) and spec["name"].strip():
                words = spec.get("words")
                self.changed[sid] = {"name": spec["name"], "hidden": spec.get("hidden") is True, "words":
                                     [w for w in words if isinstance(w, str)] if isinstance(words, list) else []}
        self.albums = {}            # album key -> id, or "" for none: what the user said
        albums = saved.get("albums")
        for entry in albums if isinstance(albums, list) else ():
            if isinstance(entry, list) and len(entry) == 3 and all(isinstance(x, str) for x in entry):
                self.albums[("album", entry[0], entry[1])] = entry[2]
        self._build()

    def _build(self):
        known = {_id(name): {"name": name, "words": split_words(words), "hidden": False}
                 for name, words in KNOWN.items()}
        own = {sid: spec for sid, spec in self.changed.items() if sid not in known}
        # The user's own first: those are there because the guess wasn't right.
        self.all = {**own, **{sid: self.changed.get(sid, spec) for sid, spec in known.items()}}
        self._patterns = [(sid, _pattern(spec["words"])) for sid, spec in self.all.items()]
        self._guesses = {}          # album title -> id or None

    def _guess(self, title, patterns):
        title = plain(title)
        return next((sid for sid, pattern in patterns if pattern is not None and pattern.search(title)), None)

    def of(self, album):
        """The id of the series this album key is in, or None. (Also one that's hidden.)"""
        chosen = self.albums.get(album)
        if chosen == "":
            return None
        if chosen in self.all:
            return chosen
        title = album[2]
        if title not in self._guesses:
            self._guesses[title] = self._guess(title, self._patterns)
        return self._guesses[title]

    def group(self, albums):
        """{id: [album keys]} of these albums, without the hidden ones. A series that's only a guess needs two
        albums: with one there's nothing to put together."""
        found = {}
        for album in albums:
            sid = self.of(album)
            if sid is not None and not self.all[sid]["hidden"]:
                found.setdefault(sid, []).append(album)
        return {sid: keys for sid, keys in found.items()
                if len(keys) > 1 or sid in self.changed or any(self.albums.get(k) == sid for k in keys)}

    def count_with(self, albums, sid, words):
        """How many of these albums would be in the series (None: a new one) with these words."""
        pattern = _pattern(words)
        patterns = [(i, pattern if i == sid else p) for i, p in self._patterns]
        if sid is None:
            patterns.insert(0, (None, pattern))
        count = 0
        for album in albums:
            chosen = self.albums.get(album)
            if chosen is not None and (chosen == "" or chosen in self.all):
                count += sid is not None and chosen == sid
            elif pattern is not None and pattern.search(plain(album[2])):
                count += next(i for i, p in patterns if p is not None and p.search(plain(album[2]))) == sid
        return count

    def named(self, name, but=None):
        """The id of a series with this name, or None."""
        return next((sid for sid, spec in self.all.items() if sid != but and plain(spec["name"]) == plain(name)), None)

    # ------------------------------------------------------------ changing
    def own(self, sid):
        """Is it one the user made?"""
        return sid not in {_id(name) for name in KNOWN}

    def follow(self, now, albums):
        """Albums became part of a larger one: now(old key) is the new one; albums: the ones there are."""
        for old in [k for k in self.albums if k not in albums and now(k) in albums]:
            self.albums.setdefault(now(old), self.albums.pop(old))

    def set_album(self, album, sid):
        """This album is in that series ("" = none)."""
        self.albums[album] = sid
        return self._save()

    def save(self, sid, name, words, hidden=False):
        """Change a series, or make one (sid None). Returns its id."""
        sid = sid or "own-" + uuid.uuid4().hex[:8]
        self.changed[sid] = {"name": name, "words": list(words), "hidden": hidden}
        self._build()
        self._save()
        return sid

    def hide(self, sid, hidden=True):
        spec = self.all[sid]
        return self.save(sid, spec["name"], spec["words"], hidden)

    def delete(self, sid):
        """Take away an own one; its albums go back to the guess."""
        self.changed.pop(sid, None)
        self.albums = {album: s for album, s in self.albums.items() if s != sid}
        self._build()
        self._save()

    def hidden(self):
        return {sid: spec["name"] for sid, spec in self.all.items() if spec["hidden"]}

    def _save(self):
        return write_json(self.path, {"version": 1, "series": self.changed,
                                      "albums": [[*album[1:], sid] for album, sid in self.albums.items()]})
