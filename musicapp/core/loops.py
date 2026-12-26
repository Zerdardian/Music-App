"""Where the endless loop of a song is (looper.py plays it).

Game music often has a part made to repeat: a rip plays it twice and fades out. The loop comes from:
1. loop tags in the file (LOOPSTART with LOOPLENGTH or LOOPEND, in samples), as many game rips have;
2. listening (in the analysis helper): the part that comes twice. The sound is cut in short frames; the lag at which
   the frames are most alike is the loop's length; the longest stretch that repeats at that lag says where it starts;
   then the exact sample is found by comparing the sound itself. Only when that's alike enough is it a loop: else it's
   "No loop found", it never guesses.
3. the user (the loop editor), which wins.

Kept in data/library/loops.json, with the choices of Settings › Playback › Endless loop. Files never change.
"""

import os
import time

from .jsonfile import load_json, write_json

FORMAT = (44100, -16, 2)
HOP, FRAME, BANDS = 1024, 2048, 48
SHORTEST = 8.0          # seconds: a loop is at least this long
LONGEST_SONG = 15 * 60
SURE = {"very sure": (0.985, 0.8), "sure": (0.96, 0.55), "not sure": (0.9, 0.35)}   # sample likeness, part repeated
MOST = {"forever": "Loop forever", "2": "Loop 2 times, then go on", "10m": "Loop 10 minutes, then go on"}


# ------------------------------------------------------------------ loop tags
def from_tags(path):
    """(start, end) in seconds from the file's loop tags, or None."""
    try:
        from mutagen import File as MutagenFile
        audio = MutagenFile(path)
    except Exception:
        return None
    if audio is None or audio.tags is None or not getattr(audio, "info", None):
        return None
    rate = getattr(audio.info, "sample_rate", 0) or 44100
    found = {}
    try:
        items = list(audio.tags.items())
    except Exception:
        return None
    for key, value in items:
        name = str(key).upper().replace("TXXX:", "")
        if name in ("LOOPSTART", "LOOPLENGTH", "LOOPEND"):
            text = value.text[0] if hasattr(value, "text") else value[0] if isinstance(value, list) else value
            try:
                found[name] = int(str(text).strip())
            except ValueError:
                pass
    if "LOOPSTART" not in found:
        return None
    end = found.get("LOOPEND") or (found["LOOPSTART"] + found["LOOPLENGTH"] if "LOOPLENGTH" in found else None)
    length = getattr(audio.info, "length", 0) or 0
    if end is None or not 0 <= found["LOOPSTART"] < end or end / rate > length + 0.05:
        return None
    return found["LOOPSTART"] / rate, min(end / rate, length)


# ------------------------------------------------------------------ listening (in the helper process)
def _features(np, mono):
    frames = (len(mono) - FRAME) // HOP
    if frames < 10:
        return None
    window = np.hanning(FRAME).astype(np.float32)
    edges = np.unique(np.geomspace(2, FRAME // 2, BANDS + 1).astype(int))
    parts = []
    for first in range(0, frames, 1000):             # (in parts: all frames at once take too much memory)
        index = np.arange(FRAME)[None, :] + HOP * np.arange(first, min(frames, first + 1000))[:, None]
        spectrum = np.abs(np.fft.rfft(mono[index] * window, axis=1))
        parts.append(np.add.reduceat(spectrum, edges[:-1], axis=1))
    bands = np.concatenate(parts)
    feat = np.log1p(bands)
    feat -= feat.mean(axis=1, keepdims=True)
    feat /= np.linalg.norm(feat, axis=1, keepdims=True) + 1e-9
    return feat.astype(np.float32)


def _alike(np, a, b):
    a, b = a - a.mean(), b - b.mean()
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))


def _exact(np, mono, rate, start, lag):
    """The lag to the sample (around `lag`), and how alike the sound is there."""
    window = rate // 2
    here = mono[start:start + window]
    wide = 2 * HOP
    lo = start + lag - wide
    area = mono[max(0, lo):start + lag + wide + window]
    if len(here) < window or len(area) < window + 1:
        return lag, 0.0
    size = 1
    while size < len(area) + window:
        size *= 2
    corr = np.fft.irfft(np.fft.rfft(area, size) * np.conj(np.fft.rfft(here, size)), size)[:len(area) - window + 1]
    energy = np.sqrt(np.convolve(area ** 2, np.ones(window, np.float32), "valid")[:len(corr)]) * np.linalg.norm(here) + 1e-9
    best = int(np.argmax(corr / energy))
    return max(0, lo) + best - start, float((corr / energy)[best])


def find(np, mono, rate):
    """Loops heard in this sound (mono float32): [{"start", "end", "sure"}], the best first; [] if none."""
    if len(mono) < rate * 2 * SHORTEST or len(mono) > rate * LONGEST_SONG:
        return []
    feat = _features(np, mono)
    if feat is None:
        return []
    n = len(feat)
    size = 1
    while size < 2 * n:
        size *= 2
    spec = np.fft.rfft(feat, size, axis=0)
    auto = np.fft.irfft((spec * np.conj(spec)).real.sum(axis=1), size)[:n]
    auto = auto / np.maximum(n - np.arange(n), 1)
    shortest, tail = int(SHORTEST * rate / HOP), int(2 * rate / HOP)
    if shortest >= n - tail:
        return []
    lags = np.arange(shortest, n - tail)
    values = auto[lags]
    peaks = [int(lags[i]) for i in range(1, len(lags) - 1) if values[i] >= values[i - 1] and values[i] >= values[i + 1]]
    peaks.sort(key=lambda d: -auto[d])
    found = []
    for lag in peaks[:6]:
        sim = np.einsum("ij,ij->i", feat[:n - lag], feat[lag:])
        smooth = int(0.5 * rate / HOP)                 # (quiet frames between notes are only noise: over half a second)
        good = np.convolve(sim, np.ones(smooth) / smooth, "same") > 0.85
        best, run, begin = (0, 0), 0, 0
        for t, ok in enumerate(good):
            if ok:
                if run == 0:
                    begin = t
                run += 1
                if run > best[1]:
                    best = (begin, run)
            else:
                run = 0
        begin, run = best
        part = run / lag
        if run * HOP < 2 * rate:
            continue
        start = (begin + 2) * HOP
        exact, _ = _exact(np, mono, rate, start + run * HOP // 2, lag * HOP)
        checks = [_alike(np, mono[s:s + rate // 2], mono[s + exact:s + exact + rate // 2])
                  for s in np.linspace(start, start + max(0, (run - 4) * HOP - rate // 2), 5).astype(int)
                  if s + exact + rate // 2 <= len(mono)]
        if not checks:
            continue
        likeness = float(np.median(checks))
        sure = next((name for name, (alike, share) in SURE.items() if likeness >= alike and part >= share), None)
        if sure is None:
            continue
        loop = {"start": round(start / rate, 4), "end": round((start + exact) / rate, 4), "sure": sure}
        if all(abs(loop["end"] - loop["start"] - (f["end"] - f["start"])) > 0.05 or abs(loop["start"] - f["start"]) > 0.5
               for f in found):
            found.append(loop)
    order = list(SURE)
    found.sort(key=lambda f: (order.index(f["sure"]), -(f["end"] - f["start"])))
    return found


def measure(np, path, decode):
    """{"tags": (start, end) or None, "found": [...]} for a song. decode(): a pygame Sound in FORMAT."""
    tags = from_tags(path)
    sound = decode()
    rate, _size, channels = FORMAT
    pcm = np.frombuffer(sound.get_raw(), dtype=np.int16)
    del sound
    mono = pcm[:len(pcm) // channels * channels].reshape(-1, channels).astype(np.float32).mean(axis=1) / 32768.0
    from . import trims         # (the silence at the start and the end, for trimming: see trims.py)
    return {"tags": tags, "found": find(np, mono, rate), "silence": trims.silence(np, trims.levels(np, mono, rate))}


# ------------------------------------------------------------------ kept
class LoopStore:
    """data/library/loops.json: path -> {"how": "tags" | "found" | "own" | "none" (no loop, the user said) |
    "nothing" (none found), "start", "end", "sure", "others": [...] , "at": [mtime, size]}; and the choices."""

    def __init__(self, path):
        self.path = path
        data = load_json(path, {})
        songs = data.get("songs")
        self.songs = songs if isinstance(songs, dict) else {}
        self.background = data.get("background", True)      # find the loops of my songs in the background
        self.game = data.get("game", True)                  # loop by itself while Music for a game plays
        self.show = data.get("show", True)                  # ∞ in the song list
        self.most = data.get("most") if data.get("most") in MOST else "forever"
        self.fade = bool(data.get("fade", False))           # fade out after the last loop
        self.version = 0
        self._dirty, self._saved = 0, 0.0

    def get(self, path):
        return self.songs.get(path)

    def loop(self, path):
        """(start, end) to play, or None."""
        entry = self.songs.get(path)
        if entry and entry.get("how") in ("tags", "found", "own") and entry.get("end", 0) > entry.get("start", 0):
            return entry["start"], entry["end"]
        return None

    def known(self, path):
        entry = self.songs.get(path)
        if not entry:
            return False
        if entry.get("how") in ("own", "none"):
            return True
        if "silence" not in entry:              # (looked at before the silence was measured too)
            return False
        try:
            stat = os.stat(path)
        except OSError:
            return True
        at = entry.get("at") or (0, 0)
        return abs(at[0] - stat.st_mtime) < 1 and at[1] == stat.st_size

    @staticmethod
    def wanted(path, meta):
        return (meta or {}).get("length", 0) >= 2 * SHORTEST

    def put_found(self, path, mtime, size, result):
        old = self.songs.get(path) or {}
        if old.get("how") in ("own", "none"):           # what the user chose stays
            old["others"] = (result or {}).get("found", [])
            old["silence"] = (result or {}).get("silence")
            self._changed()
            return
        entry = {"at": [mtime or 0, size or 0], "others": (result or {}).get("found", []),
                 "silence": (result or {}).get("silence")}
        tags = (result or {}).get("tags")
        if tags:
            entry.update(how="tags", start=tags[0], end=tags[1], sure="tags")
        elif entry["others"]:
            best = entry["others"][0]
            entry.update(how="found", start=best["start"], end=best["end"], sure=best["sure"])
        else:
            entry["how"] = "nothing"
        self.songs[path] = entry
        self._changed()

    def set_own(self, path, start, end):
        entry = self.songs.setdefault(path, {"others": []})
        entry.update(how="own", start=round(start, 4), end=round(end, 4), sure="own")
        self._changed(force=True)

    def set_none(self, path):
        entry = self.songs.setdefault(path, {"others": []})
        entry["how"] = "none"
        self._changed(force=True)

    def counts(self, library):
        """(songs looked at, with a loop)."""
        looked = sum(1 for p in library if p in self.songs)
        return looked, sum(1 for p in library if self.loop(p))

    def move(self, moved):
        if any(p in moved for p in self.songs):
            self.songs = {moved.get(p, p): e for p, e in self.songs.items()}
            self._changed(force=True)

    def set_choice(self, **choices):
        for name, value in choices.items():
            setattr(self, name, value)
        self._changed(force=True)

    def _changed(self, force=False):
        self.version += 1
        self._dirty += 1
        self.save(force)

    def save(self, force=False):
        if not self._dirty or (not force and time.monotonic() - self._saved < 30):
            return
        if write_json(self.path, {"version": 1, "background": self.background, "game": self.game, "show": self.show,
                                  "most": self.most, "fade": self.fade, "songs": self.songs}):
            self._dirty, self._saved = 0, time.monotonic()

