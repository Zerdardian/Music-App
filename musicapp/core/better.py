"""Better versions: songs that sound poorer than they could, and where a better one is (ui/better.py).

Poor is: an MP3 under 192 kbps; a file that says 256 kbps or more but stops at about 16 kHz (it was made from a poorer
one); mono (also two channels that are the same); or cut off (the file says it's longer than the music in it, or
another copy of the song is longer and this one stops while it's still loud).

How good a song is, is measured in the analysis helper (analysis.py), a song or two at a time in the background, and
kept in data/library/better.json together with the songs the user said are fine. The Steam soundtracks are left out:
those files belong to Steam. Nothing is changed until the user presses a button.
"""

import os
import re
import time
from urllib.parse import quote_plus

from .duplicates import length_tolerance, song_key
from .filenames import is_steam
from .jsonfile import load_json, write_json

FORMAT = (44100, -16, 2)        # songs are decoded like this to look at them
LOSSY = {".mp3", ".m4a", ".aac", ".ogg", ".opus", ".wma", ".mp2"}
LOSSLESS = {".flac", ".wav", ".aiff", ".aif", ".ape", ".wv", ".alac"}
LOW = 192                       # kbps: an MP3 under this is poor
CLAIMS = 256                    # kbps: says it's this good or better...
FAKE = 17600                    # ...but nothing above this (Hz): made from a poorer file (128 kbps stops at 16-17 kHz)
LONGEST = 30 * 60               # longer songs aren't decoded
YOUTUBE_AGAIN = 30 * 24 * 3600  # look on YouTube Music again after a month
WINDOW = 4096
VERSION = 1


# ------------------------------------------------------------------ measuring (in the helper process)
def _mutagen(path):
    from mutagen import File as MutagenFile
    audio = MutagenFile(path)
    info = getattr(audio, "info", None)
    return {"kbps": int(round((getattr(info, "bitrate", 0) or 0) / 1000)),
            "channels": int(getattr(info, "channels", 0) or 0),
            "rate": int(getattr(info, "sample_rate", 0) or 0),
            "length": float(getattr(info, "length", 0) or 0)}


def measure(np, path, decode):
    """What's known about how good a song sounds. decode(): a pygame Sound in FORMAT (only called for lossy files)."""
    ext = os.path.splitext(path)[1].lower()
    details = {"format": ext.lstrip(".").upper(), "lossy": ext in LOSSY, **_mutagen(path)}
    if not details["lossy"] or not 0 < details["length"] <= LONGEST:
        return details
    sound = decode()
    rate, _size, channels = FORMAT
    pcm = np.frombuffer(sound.get_raw(), dtype=np.int16)
    del sound
    frames = len(pcm) // channels
    details["decoded"] = round(frames / rate, 2)
    if frames < WINDOW * 4:
        return details
    stereo = pcm[:frames * channels].reshape(frames, channels).astype(np.float32) / 32768.0
    left, right = stereo[:, 0], stereo[:, 1]
    details["same"] = bool(details["channels"] == 2 and float(np.max(np.abs(left - right))) < 2 / 32768)
    mono = (left + right) / 2
    details.update(_spectrum(np, mono, rate))
    # Does it stop while it's still loud? (Then a longer copy may be the whole song.)
    tail = mono[-rate // 4:]
    whole = float(np.sqrt(np.mean(mono ** 2))) + 1e-9
    details["loud_end"] = bool(20 * np.log10(float(np.sqrt(np.mean(tail ** 2))) / whole + 1e-9) > -10)
    return details


def _spectrum(np, mono, rate):
    """{"cutoff": where the music stops (Hz), "cliff": how steeply (dB)}: an encoder's low-pass cuts like a cliff, music
    with few highs fades away slowly (then there's no cutoff)."""
    starts = np.linspace(len(mono) * .05, len(mono) * .95 - WINDOW, 48).astype(int)
    hann = np.hanning(WINDOW).astype(np.float32)
    power = np.zeros(WINDOW // 2 + 1)
    for start in starts:
        power += np.abs(np.fft.rfft(mono[start:start + WINDOW] * hann)) ** 2
    db = 10 * np.log10(power / len(starts) + 1e-20)
    step = rate / WINDOW
    span = int(500 / step)
    sums = np.concatenate(([0.0], np.cumsum(db)))
    low, high = int(10000 / step), min(int(21500 / step), len(db) - span)
    at = np.arange(low, high)
    before = (sums[at] - sums[at - span]) / span           # the 500 Hz under each frequency...
    after = (sums[at + span] - sums[at]) / span            # ...and over it
    drops = before - after
    if not len(drops):
        return {}
    i = int(np.argmax(drops))
    if drops[i] < 12:
        return {}
    return {"cutoff": round(float(at[i] * step)), "cliff": round(float(drops[i]), 1)}


# ------------------------------------------------------------------ what's poor
def problems(d):
    """What's poor about a song: some of "cut", "fake", "low", "mono"."""
    if not d:
        return []
    found = []
    length, decoded = d.get("length") or 0, d.get("decoded")
    if decoded and length - decoded > max(2.0, length * .02):
        found.append("cut")
    if (d.get("lossy") and d.get("kbps", 0) >= CLAIMS and d.get("rate", 0) >= 44100 and d.get("cutoff")
            and d["cutoff"] <= FAKE):
        found.append("fake")
    elif d.get("format") == "MP3" and 0 < d.get("kbps", 0) < LOW:
        found.append("low")
    if d.get("channels") == 1 or d.get("same"):
        found.append("mono")
    return found


def sounds_like(d):
    cutoff = d.get("cutoff") or 0
    return 64 if cutoff <= 11500 else 96 if cutoff <= 15800 else 128


def effective(d):
    """How good it is, in kbps of a good MP3 (lossless: 1000)."""
    if not d:
        return 0
    if not d.get("lossy") and d.get("format") in {e.lstrip(".").upper() for e in LOSSLESS}:
        value = 1000
    else:
        value = sounds_like(d) if "fake" in problems(d) else d.get("kbps") or 0
    return value // 2 if (d.get("channels") == 1 or d.get("same")) else value


def clock(seconds):
    seconds = int(round(seconds or 0))
    return f"{seconds // 60}:{seconds % 60:02d}"


def describe(d, found, whole=0):
    """What's poor about it, in words ("128 kbps MP3 · mono")."""
    parts = []
    if "cut" in found:
        heard = d.get("decoded") or d.get("length") or 0
        parts.append(f"Cut off: {clock(heard)} of {clock(whole or d.get('length'))}")
    if "fake" in found:
        parts.append(f"Says {d['kbps']} kbps, sounds like {sounds_like(d)}")
    elif "low" in found:
        parts.append(f"{d['kbps']} kbps MP3")
    elif "cut" not in found:
        parts.append(quality_words(d))
    if "mono" in found:
        parts.append("mono")
    return " · ".join(parts)


def quality_words(d):
    """The quality of a better one ("FLAC", "320 kbps MP3")."""
    if not d:
        return ""
    if not d.get("lossy") and d.get("format") in {e.lstrip(".").upper() for e in LOSSLESS}:
        return d["format"]
    return f"{d['kbps']} kbps {d['format']}" if d.get("kbps") else d.get("format", "")


def is_game_music(meta):
    words = f"{meta.get('genre', '')} {meta.get('album', '')}".casefold()
    return bool(re.search(r"\b(game|video game|soundtrack|ost|vgm)\b", words))


def buy_links(meta):
    """Places to buy it: (name, a search link). Search links only: the player never downloads from these."""
    title, artist = meta.get("title", ""), (meta.get("artist") or meta.get("albumartist") or "")
    text = quote_plus(f"{artist} {title}".strip())
    links = [("Bandcamp", f"https://bandcamp.com/search?q={text}"),
             ("Apple Music", f"https://music.apple.com/search?term={text}")]
    if is_game_music(meta):
        album = meta.get("album") or title
        links.append(("Steam", f"https://store.steampowered.com/search/?term={quote_plus(album + ' soundtrack')}"))
    return links


# ------------------------------------------------------------------ a better one in the library
def index(meta, library):
    """song key -> paths, for finding other copies."""
    found = {}
    for path in library:
        m = meta.get(path)
        key = m and m.get("length") and song_key(m)
        if key:
            found.setdefault(key, []).append(path)
    return found


def better_in_library(path, meta, copies, details_of, found):
    """The best other copy of this song that's really better, or None. details_of(path): what's known of a copy."""
    m = meta.get(path)
    key = m and song_key(m)
    if not key:
        return None
    mine = details_of(path) or {}
    length, cut = m.get("length") or 0, "cut" in found
    best = None
    for other in copies.get(key, ()):
        if other == path:
            continue
        o = meta.get(other)
        d = details_of(other)
        if not o or not d:
            continue
        near = abs((o.get("length") or 0) - length) <= length_tolerance(length)
        longer = (o.get("length") or 0) - length > length_tolerance(length)
        if not (near or cut and longer) or problems(d):
            continue
        value = effective(d)
        if value < max(LOW, effective(mine) + 1) and not (cut and longer and value >= effective(mine)):
            continue
        if best is None or value > best[0]:
            best = (value, other)
    return best and best[1]


def youtube_is_better(found, d, mine_length, song):
    """Would the song from YouTube Music (an MP3 made from its best sound) really be better?"""
    if not song or not song.get("length"):
        return False
    whole = song["length"] - mine_length > length_tolerance(mine_length)
    if "cut" in found:
        return whole or abs(song["length"] - (d.get("length") or 0)) <= length_tolerance(mine_length)
    if abs(song["length"] - mine_length) > max(4, length_tolerance(mine_length) * 2):
        return False                                   # another version of it
    return "mono" in found or "fake" in found or "low" in found and d.get("kbps", 0) < 160


# ------------------------------------------------------------------ kept
class BetterStore:
    """data/library/better.json: what's known per song, the ones that are fine, and what YouTube Music has."""

    def __init__(self, path):
        self.path = path
        data = load_json(path, {})
        ok = data.get("version") == VERSION
        songs = data.get("songs") if ok else None
        self.songs = songs if isinstance(songs, dict) else {}        # path -> [mtime, size, details]
        self.fine = set(data.get("fine") or ())                      # "This one is fine"
        youtube = data.get("youtube") if ok else None
        self.youtube = youtube if isinstance(youtube, dict) else {}  # path -> {"song": … or None, "at": time}
        self.on = bool(data.get("on"))                               # looking (once the window was opened)
        self.looked = float(data.get("looked") or 0)                 # when every song was looked at
        self.version = 0                                             # goes up with every change
        self._dirty, self._saved = 0, 0.0

    def details(self, path):
        entry = self.songs.get(path)
        return entry[2] if entry else None

    def known(self, path):
        entry = self.songs.get(path)
        if not entry:
            return False
        try:
            stat = os.stat(path)
        except OSError:
            return True
        return abs(entry[0] - stat.st_mtime) < 1 and entry[1] == stat.st_size

    @staticmethod
    def wanted(path):
        return not is_steam(path)

    def put(self, path, mtime, size, details):
        self.songs[path] = [mtime or 0, size or 0, details or {}]
        self._changed()

    def set_fine(self, path):
        self.fine.add(path)
        self._changed(force=True)

    def set_youtube(self, path, song):
        self.youtube[path] = {"song": song, "at": time.time()}
        self._changed()

    def youtube_known(self, path):
        entry = self.youtube.get(path)
        return entry is not None and time.time() - entry.get("at", 0) < YOUTUBE_AGAIN

    def forget(self, paths):
        for path in paths:
            self.songs.pop(path, None)
            self.youtube.pop(path, None)
            self.fine.discard(path)
        self._changed(force=True)

    def again(self):
        """Look again: every song is measured once more (what's fine stays fine)."""
        self.songs.clear()
        self.youtube.clear()
        self.looked = 0
        self._changed(force=True)

    def move(self, moved):
        if any(p in moved for p in (*self.songs, *self.fine, *self.youtube)):
            self.songs = {moved.get(p, p): e for p, e in self.songs.items()}
            self.youtube = {moved.get(p, p): e for p, e in self.youtube.items()}
            self.fine = {moved.get(p, p) for p in self.fine}
            self._changed(force=True)

    def _changed(self, force=False):
        self.version += 1
        self._dirty += 1
        self.save(force)

    def save(self, force=False):
        if not self._dirty or (not force and time.monotonic() - self._saved < 30):
            return
        if write_json(self.path, {"version": VERSION, "on": self.on, "looked": self.looked, "songs": self.songs,
                                  "fine": sorted(self.fine), "youtube": self.youtube}):
            self._dirty, self._saved = 0, time.monotonic()


def poor_songs(meta, library, store):
    """[{"path", "found", "text", "better": a copy in the library or None, "whole": the full length or 0}], for every
    song in the library that sounds poorer than it could (in library order). Songs that are fine are left out."""
    copies = index(meta, library)
    out = []
    for path in library:
        d = store.details(path)
        if d is None or path in store.fine or is_steam(path) or path not in meta:
            continue
        found, whole = problems(d), 0
        length = meta[path].get("length") or 0
        if "cut" in found:
            whole = d.get("length") or 0
        elif d.get("loud_end"):          # stops while it's loud: is another copy longer?
            key = song_key(meta[path])
            longer = [meta[o]["length"] for o in copies.get(key, ()) if o != path
                      and meta[o]["length"] - length > max(3.0, length_tolerance(length))]
            if longer:
                found.insert(0, "cut")
                whole = max(longer)
        if not found:
            continue
        better = better_in_library(path, meta, copies, store.details, found)
        out.append({"path": path, "found": found, "text": describe(d, found, whole), "better": better, "whole": whole})
    return out
