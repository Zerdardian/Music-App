"""Volume levelling: how loud each song is, and how much to turn it up or down.

Songs are measured in the background (see analysis.py) and remembered in
data/library/loudness.json, together with the file's size and modified time
so a changed file is measured again.
"""

import os
import statistics
import time

from .jsonfile import load_json, write_json

VERSION = 1
TARGET_LUFS = -14.0          # what every song is brought to (like most streaming services)
MIN_GAIN, MAX_GAIN = -12.0, 8.0
DEFAULT_GAIN = -5.0          # for songs not measured yet, until there are measured ones to go by


class LoudnessStore:
    def __init__(self, path):
        self.path = path
        data = load_json(path, {})
        tracks = data.get("tracks") if data.get("version") == VERSION else None
        # path -> [mtime, size, lufs]; lufs None = couldn't be measured
        self.tracks = tracks if isinstance(tracks, dict) else {}
        self.failed = set()       # couldn't be read this session: don't keep retrying
        self._dirty = 0
        self._last_save = time.monotonic()
        self._typical = None

    def __len__(self):
        return len(self.tracks)

    def known(self, path):
        """Measured (or found unmeasurable) already, as far as we know without checking the file."""
        return path in self.tracks or path in self.failed

    def is_current(self, path):
        """Measured, and the file hasn't changed since."""
        entry = self.tracks.get(path)
        if entry is None:
            return path in self.failed
        try:
            stat = os.stat(path)
        except OSError:
            return True
        return entry[0] == stat.st_mtime and entry[1] == stat.st_size

    def put(self, path, mtime, size, lufs):
        if mtime is None:
            self.failed.add(path)
            return
        self.tracks[path] = [mtime, size, lufs]
        self._dirty += 1
        self._typical = None

    def gain_db(self, path):
        """How many dB to turn this song up (+) or down (-)."""
        entry = self.tracks.get(path)
        if entry is None or entry[2] is None:
            return self.typical_gain()
        return max(MIN_GAIN, min(MAX_GAIN, TARGET_LUFS - entry[2]))

    def typical_gain(self):
        """The usual adjustment in this library: used for songs not measured yet,
        so they don't stand out as much louder than the levelled ones."""
        if self._typical is None:
            values = [e[2] for e in self.tracks.values() if e[2] is not None]
            self._typical = (max(MIN_GAIN, min(MAX_GAIN, TARGET_LUFS - statistics.median(values)))
                             if len(values) >= 20 else DEFAULT_GAIN)
        return self._typical

    def move(self, moved):
        """Files that got another name: {old path: new path}. (The music in them is the same.)"""
        for old, new in moved.items():
            if old in self.tracks:
                self.tracks[new] = self.tracks.pop(old)
                self._dirty += 1
        self.save(force=True)

    def save(self, force=False):
        """Write the file if there's news: right away with force, else at most once a minute."""
        if not self._dirty or (not force and time.monotonic() - self._last_save < 60):
            return
        if write_json(self.path, {"version": VERSION, "tracks": self.tracks}):
            self._dirty = 0
            self._last_save = time.monotonic()

    def clear(self):
        self.tracks.clear()
        self.failed.clear()
        self._typical = None
        self._dirty += 1
