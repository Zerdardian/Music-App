"""Trim a song: play only part of it (start later, stop earlier, skip a part in the middle). The file never
changes: the player only remembers where a song starts and stops, in data/library/trims.json.

Also: where a song's talking ends and where its silence starts (for “After the talking”, “Where the silence
starts” and the library check-up), from its sound.
"""

import time

from .jsonfile import load_json, write_json

CUT_FADE = 0.4          # seconds of fade at each cut (when that's ticked)
SHORTEST = 2.0          # a trimmed song plays at least this long
STEP = 0.05             # seconds per measured piece of the sound
QUIET_DB = -45.0        # quieter than this (dBFS) is silence
LONG_SILENCE = 3.0      # a silence this long at the end (often a hidden track after it) is worth trimming
LEAD_SILENCE = 2.0      # the same at the start


def clock(seconds, places=1):
    seconds = max(0.0, seconds)
    if not places:
        seconds = round(seconds)
    return f"{int(seconds // 60)}:{seconds % 60:0{3 + places if places else 2}.{places}f}"


def parse_time(text):
    """“1:23.4”, “83.4” or “1:02:03” -> seconds, or None."""
    text = text.strip().replace(",", ".")
    if not text:
        return None
    try:
        parts = [float(p) for p in text.split(":")]
    except ValueError:
        return None
    if len(parts) > 3 or any(p < 0 for p in parts):
        return None
    seconds = 0.0
    for part in parts:
        seconds = seconds * 60 + part
    return seconds


# ------------------------------------------------------------------ the sound
def levels(np, mono, rate):
    """Loudness in dBFS per STEP seconds of a mono float sound (-1 to 1)."""
    n = max(1, int(rate * STEP))
    count = len(mono) // n
    if not count:
        return np.zeros(0, np.float32)
    pieces = mono[:count * n].reshape(count, n)
    rms = np.sqrt(np.mean(pieces.astype(np.float32) ** 2, axis=1))
    return 20 * np.log10(np.maximum(rms, 1e-6))


def _runs(quiet):
    """(first, last + 1) of each run of True."""
    runs, start = [], None
    for i, q in enumerate(quiet):
        if q and start is None:
            start = i
        elif not q and start is not None:
            runs.append((start, i))
            start = None
    if start is not None:
        runs.append((start, len(quiet)))
    return runs


def silence(np, db):
    """{"lead": seconds of silence at the start, "tail": where the long silence near the end starts (or None)}."""
    if not len(db):
        return {"lead": 0.0, "tail": None}
    quiet = db < QUIET_DB
    loud = np.nonzero(~quiet)[0]
    lead = float(loud[0]) * STEP if len(loud) else 0.0
    tail = None
    half = len(db) // 2
    for first, last in _runs(quiet[half:]):
        if (last - first) * STEP >= LONG_SILENCE:
            tail = round((half + first) * STEP, 2)
            break
    return {"lead": round(lead, 2), "tail": tail}


def after_talking(np, db):
    """Where the music starts after talking (or silence) at the beginning: the first moment the song is about as
    loud as its usual loudness and stays so for a second. 0 if it starts right away."""
    if len(db) < 40:
        return 0.0
    usual = float(np.median(db[db > QUIET_DB])) if np.any(db > QUIET_DB) else QUIET_DB
    loud = db > usual - 6
    hold = int(1.0 / STEP)
    first = int(len(db) * 0.4)          # (only in the first part of the song)
    for i in range(0, max(1, first)):
        if loud[i:i + hold].all():
            return round(max(0.0, i * STEP - 0.1), 2) if i * STEP > 0.5 else 0.0
    return 0.0


def where_silence_starts(np, db):
    """Where the last music ends: the start of the long silence near the end, else of the silence at the very end."""
    found = silence(np, db)["tail"]
    if found is not None:
        return found
    quiet = db < QUIET_DB
    loud = np.nonzero(~quiet)[0]
    if not len(loud):
        return None
    end = (int(loud[-1]) + 1) * STEP
    return round(end, 2) if len(db) * STEP - end >= 0.5 else None


# ------------------------------------------------------------------ kept
class TrimStore:
    """data/library/trims.json: path -> {"start": seconds, "end": seconds or None (the end of the file),
    "skip": [from, to] or None, "fade": a short fade at each cut}."""

    def __init__(self, path):
        self.path = path
        data = load_json(path, {})
        songs = data.get("songs")
        self.songs = {p: e for p, e in songs.items() if isinstance(e, dict)} if isinstance(songs, dict) else {}
        self.version = 0
        self._dirty, self._saved = 0, 0.0

    def get(self, path):
        return self.songs.get(path)

    def cut(self, path, length):
        """(start, end, skip or None, fade) to play, or None for the whole song."""
        entry = self.songs.get(path)
        if not entry:
            return None
        length = length or 0
        start = max(0.0, float(entry.get("start") or 0))
        end = entry.get("end")
        end = min(float(end), length) if end and length else float(end) if end else length
        if not end or end - start < SHORTEST:
            return None
        skip = entry.get("skip")
        if skip and not (start < skip[0] < skip[1] < end):
            skip = None
        return start, end, (tuple(skip) if skip else None), bool(entry.get("fade", True))

    def plays(self, path, length):
        """How long the song plays, trimmed (None: it isn't)."""
        cut = self.cut(path, length)
        if cut is None:
            return None
        start, end, skip, _fade = cut
        return end - start - (skip[1] - skip[0] if skip else 0)

    def put(self, path, start, end, skip=None, fade=True, length=None):
        """Trim a song (end None: to the end of the file); whole again when nothing is cut."""
        start = round(max(0.0, start or 0), 2)
        end = round(end, 2) if end is not None and (not length or end < length - 0.05) else None
        skip = [round(skip[0], 2), round(skip[1], 2)] if skip and skip[1] > skip[0] else None
        if not start and end is None and skip is None:
            return self.clear(path)
        self.songs[path] = {"start": start, "end": end, "skip": skip, "fade": bool(fade)}
        self._changed(force=True)

    def clear(self, path):
        if self.songs.pop(path, None) is not None:
            self._changed(force=True)

    def move(self, moved):
        if any(p in moved for p in self.songs):
            self.songs = {moved.get(p, p): e for p, e in self.songs.items()}
            self._changed(force=True)

    def _changed(self, force=False):
        self.version += 1
        self._dirty += 1
        self.save(force)

    def save(self, force=False):
        if not self._dirty or (not force and time.monotonic() - self._saved < 30):
            return
        if write_json(self.path, {"version": 1, "songs": self.songs}):
            self._dirty, self._saved = 0, time.monotonic()


def silent_songs(loops, library, kind):
    """Songs with a long silence at the end ("end") or the start ("start"), as the loop finder measured (and
    not trimmed there yet: see TrimStore)."""
    out = []
    for path in library:
        entry = loops.get(path) or {}
        found = entry.get("silence")
        if not isinstance(found, dict):
            continue
        if kind == "end" and found.get("tail") is not None:
            out.append(path)
        elif kind == "start" and (found.get("lead") or 0) >= LEAD_SILENCE:
            out.append(path)
    return out

