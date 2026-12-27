"""Where the endless loop of a song is (looper.py plays it).

Game music often has a part made to repeat: a rip plays it twice and fades out. The loop comes from:
1. loop tags in the file (LOOPSTART with LOOPLENGTH or LOOPEND, in samples), as many game rips have;
2. listening (in the analysis helper): the part that comes twice. The sound is cut in short frames; the lags at which
   the frames are most alike are candidates for the loop's length, the one where the longest stretch repeats first;
   then the exact sample is found by comparing the sound itself, and the start where it's really the same. Only when
   that's alike enough is it a loop: else it's "No loop found", it never guesses. Listen again looks more thorough.
   A file with the loop only once in it can't be heard.
3. the user (the loop editor), which wins.

Kept in data/library/loops.json, with the choices of Settings › Playback › Endless loop. Files never change.
"""

import os
import time

from .jsonfile import load_json, write_json

FORMAT = (44100, -16, 2)
HOP, FRAME, BANDS = 1024, 2048, 48
SHORTEST = 8.0          # seconds: a loop is at least this long
SHARE_OF_SONG = 0.2     # Listen again: and at least this part of the song (a rip has it twice: a shorter one is a bar)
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


def _exact(np, mono, rate, start, lag, wide=2 * HOP):
    """The lag to the sample (within `wide` of `lag`), and how alike the sound is there."""
    window = rate // 2
    here = mono[start:start + window]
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


def _longest(np, good):
    """(begin, length) of the longest stretch of True."""
    edges = np.diff(np.concatenate(([0], good.astype(np.int8), [0])))
    begins, ends = np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)
    if not len(begins):
        return 0, 0
    best = int(np.argmax(ends - begins))
    return int(begins[best]), int(ends[best] - begins[best])


def find(np, mono, rate, again=False):
    """Loops heard in this sound (mono float32): [{"start", "end", "sure"}], the best first; [] if none.

    The lags at which the sound is most alike are only candidates: music repeats its bars and phrases too, often more
    alike than the loop itself, so many of them (spaced apart) are looked at, and those where the longest part repeats
    come first. Only a part that's alike to the sample is a loop.
    again: Listen again, more thorough: shorter loops (from 4 s), more lags, a little less alike in the coarse look, but
    never a loop under a fifth of the song (a bar or a phrase); what it finds is at most "not sure"."""
    shortest_s = 4.0 if again else SHORTEST
    if len(mono) < rate * 2 * shortest_s or len(mono) > rate * LONGEST_SONG:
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
    shortest, tail = int(shortest_s * rate / HOP), int(2 * rate / HOP)
    if shortest >= n - tail:
        return []
    lags = np.arange(shortest, n - tail)
    values = auto[lags]
    peaks = [int(lags[i]) for i in range(1, len(lags) - 1) if values[i] >= values[i - 1] and values[i] >= values[i + 1]]
    peaks.sort(key=lambda d: -auto[d])
    apart, kept = int(0.5 * rate / HOP), []
    for lag in peaks:                                   # (a hump has many tops next to each other: one of them)
        if all(abs(lag - k) > apart for k in kept):
            kept.append(lag)
            if len(kept) >= (200 if again else 40):
                break
    smooth = int(0.5 * rate / HOP)                     # (quiet frames between notes are only noise: over half a second)
    level = 0.8 if again else 0.85
    candidates = []
    for lag in kept:
        sim = np.einsum("ij,ij->i", feat[:n - lag], feat[lag:])
        begin, run = _longest(np, np.convolve(sim, np.ones(smooth) / smooth, "same") > level)
        if run * HOP >= 2 * rate:
            candidates.append((run, lag, begin))
    candidates.sort(key=lambda c: (-c[0], c[1]))
    found = []
    for run, lag, begin in candidates[:12 if again else 8]:
        if again and lag * HOP < SHARE_OF_SONG * len(mono):      # (looking harder hears bars and phrases that repeat too)
            continue
        first = (begin + 2) * HOP
        # The jump has to be seamless where it is. The exact sample is found in the first part that repeats; then, half a
        # second at a time, where the sound is really the same from there on for three seconds: that's the loop's start
        # (the first time can still differ a little at first). That it goes on repeating, the coarse look said already.
        span = min(run * HOP, lag * HOP) - rate                  # (past one loop it's the fade at the end)
        span = min(span, 120 * rate)
        if span < 3 * rate:
            continue
        tries = {_exact(np, mono, rate, int(at), lag * HOP)[0] for at in np.linspace(first, first + span - rate, 5)}
        best = None                                     # (a held note is alike at many lags: the one alike all along)
        for exact in tries:
            grid = [int(s) for s in range(first, first + span - rate // 2, rate // 2) if s + exact + rate // 2 <= len(mono)]
            alike = np.array([_alike(np, mono[s:s + rate // 2], mono[s + exact:s + exact + rate // 2]) for s in grid])
            if len(alike) and (best is None or np.median(alike) > np.median(best[2])):
                best = (exact, grid, alike)
        if best is None:
            continue
        exact, grid, alike = best
        window = 6
        at = next((k for k in range(len(alike) - window + 1)
                   if np.median(alike[k:k + window]) >= 0.9 and alike[k:k + window].min() >= 0.8), None)
        if at is None:
            continue
        start = grid[at]
        # how alike: in the ten seconds from the jump on, or all along (a second time that drifts a little is still
        # the same right at the jump; one with a different sound here and there is the same all along)
        likeness = max(float(np.median(alike[at:at + 20])), float(np.median(alike[at:])))
        part = (run * HOP - (start - first)) / (lag * HOP)
        sure = next((name for name, (alike, share) in SURE.items() if likeness >= alike and part >= share), None)
        if sure is None:
            continue
        if again:
            sure = "not sure"
        loop = {"start": round(start / rate, 4), "end": round((start + exact) / rate, 4), "sure": sure}
        if all(abs(loop["end"] - loop["start"] - (f["end"] - f["start"])) > 0.05 or abs(loop["start"] - f["start"]) > 0.5
               for f in found):
            found.append(loop)
    found.sort(key=lambda f: (f["sure"] == "not sure", -(f["end"] - f["start"])))    # (a bar that repeats is shorter)
    length = [f["end"] - f["start"] for f in found]                # the loop twice over is a loop too: the once first,
    rank = [list(SURE).index(f["sure"]) for f in found]            # but never a less sure one before a surer one
    once = [f for f, n, r in zip(found, length, rank)
            if not any(m < n and q <= r and round(n / m) in (2, 3) and abs(n - round(n / m) * m) < 0.05 * round(n / m)
                       for m, q in zip(length, rank))]
    return once + [f for f in found if f not in once]


def measure(np, path, decode, again=False):
    """{"tags": (start, end) or None, "found": [...]} for a song. decode(): a pygame Sound in FORMAT. again: Listen again
    (see find), then "again" is True in it."""
    tags = from_tags(path)
    sound = decode()
    rate, _size, channels = FORMAT
    pcm = np.frombuffer(sound.get_raw(), dtype=np.int16)
    del sound
    mono = pcm[:len(pcm) // channels * channels].reshape(-1, channels).astype(np.float32).mean(axis=1) / 32768.0
    from . import trims         # (the silence at the start and the end, for trimming: see trims.py)
    out = {"tags": tags, "found": find(np, mono, rate, again), "silence": trims.silence(np, trims.levels(np, mono, rate))}
    if again:
        out["again"] = True
    return out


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
        result = result or {}
        if result.get("again"):                         # Listen again: what it found is added to what was there
            self._put_again(path, mtime, size, old, result)
            return
        if old.get("how") in ("own", "none"):           # what the user chose stays
            old["others"] = result.get("found", [])
            old["silence"] = result.get("silence")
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

    def _put_again(self, path, mtime, size, old, result):
        others = list(old.get("others") or [])
        for loop in result.get("found", []):
            if all(abs(loop["start"] - o["start"]) > 0.05 or abs(loop["end"] - o["end"]) > 0.05 for o in others):
                others.append(loop)
        entry = dict(old, others=others, again=True, at=[mtime or 0, size or 0])
        if "silence" not in entry:
            entry["silence"] = result.get("silence")
        if old.get("how") not in ("tags", "found", "own", "none"):
            new = result.get("found") or []
            if new:
                entry.update(how="found", start=new[0]["start"], end=new[0]["end"], sure=new[0]["sure"])
            else:
                entry["how"] = "nothing"
        self.songs[path] = entry
        self._changed(force=True)

    def again_todo(self, library):
        """The songs to Listen again to: no loop found, and not listened to again yet."""
        return [p for p in library if (self.songs.get(p) or {}).get("how") == "nothing" and not self.songs[p].get("again")]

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

