"""The cover of an album as a link. Discord can't get a picture from this PC: it only shows one that's on the
internet. So the album is looked up at Apple Music, Deezer and MusicBrainz (with the Cover Art Archive). Only its
name and artist are sent, and only with "Show the album's cover" on.

It has to be sure: a wrong cover on someone's profile is worse than the logo.
"""

import json
import os
import re
import time
import unicodedata
import urllib.error
import urllib.request
from urllib.parse import quote

HEADERS = {"User-Agent": "MusicPlayer/1.0"}
LONGEST = 256                   # characters of a link Discord takes
BIGGEST = 5 * 1024 * 1024       # bytes of an answer
AGAIN = 30 * 24 * 3600          # seconds; look again for one that wasn't found
TROUBLE = 10 * 60               # the same, when a place couldn't be reached
MOST = 3000                     # albums remembered

# What says an album is a game's or film's music; the rest of its name is what it's about.
MUSIC = re.compile(r"\b(the )?((official|original|complete|full|video|game|digital) )*(soundtracks?|sound ?track|ost|"
                   r"game ?rip|sound (selection|version|collection)|(game|video game) (music|score)|original score)\b")
NOISE = re.compile(r"game ?rip|mp3|flac|windows|macos|android|\bios\b|\bwii|\b3?ds\b|switch|\bps\d|xbox|\bpc\b|mobile|"
                   r"^\s*(19|20)\d\d\s*$|\d{3} ?k(bps)?|lossless|explicit|remaster")
EXTRA = re.compile(r"\b(dis[ck]|cd) ?\d+\b|\b(deluxe|digital|expanded|special) (edition|version)\b| - (single|ep)$")
NOBODY = {"", "various artists", "various", "va", "unknown artist", "unknown", "soundtrack", "ost"}


def plain(text):
    text = unicodedata.normalize("NFKD", text.casefold().replace("&", " and "))
    return "".join(ch for ch in text if not unicodedata.combining(ch))


def parts(title):
    """(what the album is about, is it a soundtrack?): "Celeste (Original Soundtrack)" -> ("celeste", True)."""
    text = plain(title)
    music = bool(MUSIC.search(text))
    text = re.sub(r"[(\[{]([^()\[\]{}]*)[)\]}]", lambda m: " " if NOISE.search(m[1]) else f" {m[1]} ", text)
    text = MUSIC.sub(" ", EXTRA.sub(" ", text))
    words = re.findall(r"\w+", text.replace("'", "").replace("’", ""))
    return " ".join(words), music


def names(artist):
    """The words of an artist's name, without the ones that say nothing."""
    return set() if plain(artist).strip() in NOBODY else \
        {w for w in re.findall(r"\w+", plain(artist)) if len(w) > 1 and w not in ("the", "and", "feat", "ft", "of")}


def same(album, artist, title, by):
    """Is what was found (title, by) this album? The name has to be the same, and the artist too; or both have to
    be soundtracks, because a game's music is by the composer in one place and by the publisher in another."""
    about, music = parts(album)
    found, found_music = parts(title)
    return bool(about) and about == found and (bool(names(artist) & names(by)) or music and found_music)


def _get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=15) as answer:
        data = answer.read(BIGGEST + 1)
    if len(data) > BIGGEST:
        raise ValueError("too big")
    return data


def _apple(text):
    for a in json.loads(_get(f"https://itunes.apple.com/search?entity=album&limit=25&term={quote(text)}"))["results"]:
        link = a.get("artworkUrl100") or ""
        if link.endswith("/100x100bb.jpg"):
            yield a.get("collectionName", ""), a.get("artistName", ""), link.replace("/100x100bb.jpg", "/512x512bb.jpg")


def _deezer(text):
    for a in json.loads(_get(f"https://api.deezer.com/search/album?limit=25&q={quote(text)}")).get("data", []):
        yield a["title"], a["artist"]["name"], a.get("cover_big") or ""


def _music_brainz(text):
    words = " ".join(re.findall(r"\w+", text))
    for attempt in range(3):
        time.sleep(1.2)                 # (one question a second is what they ask for)
        try:
            found = json.loads(_get(f"https://musicbrainz.org/ws/2/release-group?fmt=json&limit=15&query={quote(words)}"))
            break
        except urllib.error.HTTPError as exc:
            if exc.code not in (429, 503) or attempt == 2:
                raise                   # (503: they're busy, which happens a lot)
    for a in found.get("release-groups", []):
        by = "".join(c.get("name", "") + c.get("joinphrase", "") for c in a.get("artist-credit", []))
        yield a["title"], by, f"https://coverartarchive.org/release-group/{a['id']}/front-500"


PLACES = (_apple, _deezer, _music_brainz)


def picture(url):
    """The picture behind a link, as bytes."""
    if not url.startswith("https://"):
        raise ValueError("not a safe link")
    return _get(url)


def find(album, artist):
    """(link or None, could every place be reached?). Takes a while: not on the window's thread."""
    about, music = parts(album)
    who = "" if plain(artist).strip() in NOBODY else re.split(r"[,;/&]| feat\.? ", artist)[0].strip()
    if not about:
        return None, True
    texts = [f"{about} soundtrack" if music else f"{about} {who}".strip()]
    if music:
        texts.append(about)
    reached = True
    for place in PLACES:
        for text in texts:
            try:
                found = [(not names(artist) & names(by), link) for title, by, link in place(text)
                         if link.startswith("https://") and len(link) <= LONGEST and same(album, artist, title, by)]
                for _other_artist, link in sorted(found, key=lambda f: f[0]):       # (the right artist first)
                    if place is _music_brainz:
                        try:
                            _get(link)              # (not every album there has a cover)
                        except urllib.error.HTTPError:
                            continue
                    return link, True
            except Exception:                       # no connection, or an answer that can't be read
                reached = False
                break
    return None, reached


class Covers:
    """Remembers what was found, in a file: {"artist|album": [link or "", when it was looked for]}. Everything but
    the searching is done on the window's thread."""

    def __init__(self, path, background, find=find):
        self.path = path
        self._background = background       # (work, done(result, error)): see api.run_in_background
        self._find = find
        self._busy = None                   # what's being looked for now: one at a time
        self._trouble = {}                  # what couldn't be looked for -> when (not in the file)
        self._found = {}
        try:
            with open(path, encoding="utf-8") as f:
                saved = json.load(f)
            self._found = {k: v for k, v in saved.items() if isinstance(v, list) and len(v) == 2
                           and isinstance(v[0], str) and isinstance(v[1], (int, float))}
        except (OSError, ValueError, AttributeError):
            pass

    def get(self, album, artist):
        """(link or None, what's going on: "found", "none", "searching" or "trouble"). Looks for it when it isn't
        known yet; ask again a little later."""
        key = f"{plain(artist).strip()}|{plain(album).strip()}"
        known = self._found.get(key)
        if known and (known[0] or time.time() - known[1] < AGAIN):
            return known[0] or None, "found" if known[0] else "none"
        if key in self._trouble and time.monotonic() - self._trouble[key] < TROUBLE:
            return None, "trouble"
        if self._busy is None:
            self._busy = key
            self._background(lambda: self._find(album, artist), lambda result, error: self._done(key, result))
        return None, "searching"

    def _done(self, key, result):
        self._busy = None
        link, reached = result or (None, False)
        if link is None and not reached:
            self._trouble[key] = time.monotonic()
            return
        self._found.pop(key, None)
        self._found[key] = [link or "", round(time.time())]
        while len(self._found) > MOST:
            del self._found[next(iter(self._found))]
        tmp = self.path + ".tmp"
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self._found, f, ensure_ascii=False)
            os.replace(tmp, self.path)
        except OSError:
            pass
