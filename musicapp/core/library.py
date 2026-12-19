"""Background loading of songs, so the window never waits on the disk.

The Loader runs one worker thread. It reads tags and finds album covers, then
hands finished rows to the GUI through a queue. The GUI thread only inserts
rows, which is cheap; all Tk calls stay on the GUI thread.

MetaCache remembers each file's tags (keyed by path, checked against the
file's size and modification time), so later starts skip unchanged files.
"""

import json
import os
import queue
import threading
import time

from .player import read_metadata

CACHE_VERSION = 1
MAX_READY = 500  # rows the loader may have waiting for the window


class MetaCache:
    def __init__(self, path):
        self.path = path
        self._lock = threading.Lock()
        self._write_lock = threading.Lock()
        self._entries = {}
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            if data.get("version") == CACHE_VERSION:
                self._entries = data.get("tracks", {})
        except (OSError, ValueError, AttributeError):
            pass

    def get(self, path, stat):
        with self._lock:
            entry = self._entries.get(path)
        if entry and entry["mtime"] == stat.st_mtime and entry["size"] == stat.st_size:
            return entry
        return None

    def songs(self, paths):
        """[(path, meta)] of these songs, as far as they're known, without looking if their files changed."""
        with self._lock:
            return [(p, self._entries[p]["meta"]) for p in paths if p in self._entries]

    def put(self, path, stat, meta, art=None):
        with self._lock:
            self._entries[path] = {"mtime": stat.st_mtime, "size": stat.st_size,
                                   "meta": meta, "art": art}

    def move(self, moved):
        """Files that got another name: {old path: new path}. (Renaming keeps a file's date and size.)"""
        with self._lock:
            for old, new in moved.items():
                if old in self._entries:
                    self._entries[new] = self._entries.pop(old)

    def set_art(self, path, art):
        with self._lock:
            if path in self._entries:
                self._entries[path]["art"] = art

    def save(self, keep_paths, background=True):
        """Write the cache, keeping only entries for the given paths.

        The snapshot is taken now; the (slower) writing happens on a
        background thread unless background=False (used when closing)."""
        with self._lock:
            tracks = {p: self._entries[p] for p in keep_paths if p in self._entries}
        if background:
            threading.Thread(target=self._write, args=(tracks,), daemon=True).start()
        else:
            self._write(tracks)

    def _write(self, tracks):
        with self._write_lock:  # one writer at a time
            tmp = self.path + ".tmp"
            try:
                text = json.dumps({"version": CACHE_VERSION, "tracks": tracks})
                with open(tmp, "w", encoding="utf-8") as f:
                    f.write(text)
                os.replace(tmp, self.path)
            except OSError:
                pass


class Loader:
    """Worker thread: turns paths into (path, meta, album key, cover thumbnail) rows."""

    def __init__(self, covers, cache, doubles, groups):
        self.covers = covers
        self.groups = groups           # which songs are one album (see albumgroups.py)
        self.cache = cache
        self.doubles = doubles         # hidden copies can lend a song details and a cover (see formats.py)
        self._borrowed = set()         # albums a cover was looked for in a hidden copy
        self.results = queue.Queue()   # ("row", gen, path, meta, key, thumb) | ("done", gen)
        self._jobs = queue.Queue()
        self._gen = 0                  # bumped by cancel(); stale jobs are dropped
        self._seen = set()             # paths already loaded in this generation
        self._seen_gen = 0
        self.pending = 0               # jobs submitted but not finished (GUI thread only)
        threading.Thread(target=self._run, daemon=True, name="music-loader").start()

    @property
    def generation(self):
        return self._gen

    def submit(self, paths_iter):
        self.pending += 1
        self._jobs.put((self._gen, paths_iter))

    def cancel(self):
        """Drop all queued and running jobs (e.g. when the playlist is cleared)."""
        self._gen += 1
        self.pending = 0

    def forget(self, path):
        """Allow a removed track to be loaded again later."""
        self._seen.discard(path)

    # -------------------------------------------------------------- worker
    def _run(self):
        while True:
            gen, paths_iter = self._jobs.get()
            if gen != self._gen:
                continue
            if gen != self._seen_gen:  # playlist was cleared: start fresh
                self._seen = set()
                self._seen_gen = gen
            try:
                for path in paths_iter:
                    # Don't race far ahead of the window: wait while plenty of
                    # rows are ready but not yet shown (keeps the GUI smooth).
                    while self.results.qsize() > MAX_READY and gen == self._gen:
                        time.sleep(0.01)
                    if gen != self._gen:
                        break
                    row = self._load(os.path.normpath(path))
                    if row is not None:
                        self.results.put(("row", gen) + row)
            except OSError:
                pass  # folder vanished mid-scan
            except Exception as exc:  # never let one bad file kill the worker
                print("loader error:", exc)
            self.results.put(("done", gen))

    def _load(self, path):
        if path in self._seen:
            return None
        row = self.read(path)
        if row is not None:
            self._seen.add(path)
        return row

    def read(self, path):
        """One song's row, or None if there's no such song. The window uses this too, for a song that
        can't wait for its turn: it still gets its turn after that."""
        try:
            stat = os.stat(path)
        except OSError:
            return None  # file is gone
        if not stat.st_size:
            return None  # empty, for example from a download that broke off

        entry = self.cache.get(path, stat)
        if entry is not None:
            meta, art = entry["meta"], entry["art"]
        else:
            meta, art = read_metadata(path), None
            self.cache.put(path, stat, meta)

        meta = self.doubles.fill(path, meta)
        key = self.groups.key(path, meta)
        thumb, art_now = self.covers.find_thumb(key, path, art)
        if art_now is not None and art_now != art:
            self.cache.set_art(path, art_now)
        if thumb is None and key not in self._borrowed:
            copy = self.doubles.copy_of(path)
            if copy is not None:
                self._borrowed.add(key)
                thumb, _ = self.covers.find_thumb(key, copy)
        return path, meta, key, thumb
