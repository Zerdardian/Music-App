"""When each song was added, for Recently added. Kept in data/library/added.json.

Songs that were already in the library when this was first used get the
moment their file landed on the disk (Windows sets a file's creation time when
it's copied there). A song found later gets that too if the file arrived since
the app last started (copied in while it was closed); otherwise (an old folder
added just now) it gets the moment the app found it.
File dates are read on a background thread: reading 25,000 of them takes a while.
"""

import os
import queue
import threading
import time

from .jsonfile import load_json, write_json

VERSION = 1


class AddedDates:
    def __init__(self, path):
        self.path = path
        data = load_json(path, None)
        valid = isinstance(data, dict) and data.get("version") == VERSION
        self.started = time.time()
        # Files that arrived after this moment are "new" by their own date.
        self.previous_start = data.get("last_start", self.started) if valid else self.started
        self.dates = dict(data.get("dates", {})) if valid else {}   # path -> epoch seconds
        self._todo = queue.Queue()
        self._lock = threading.Lock()
        self._new = 0                       # dated since the app last asked
        self.fresh = not valid              # no dates saved yet (first time)
        self._dirty = not valid
        self._thread = None

    def date_songs(self, paths, backdate=False):
        """Give these songs a date (in the background) if they don't have one.
        backdate: songs that were in the library already: use their file's date."""
        missing = [p for p in paths if p not in self.dates]
        if not missing:
            return
        self._todo.put((missing, backdate))
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._work, daemon=True)
            self._thread.start()

    def _work(self):
        while True:
            try:
                paths, backdate = self._todo.get(timeout=1)
            except queue.Empty:
                return
            found = time.time()
            dated = {}
            for path in paths:
                try:
                    created = min(os.stat(path).st_ctime, found)
                except OSError:
                    created = found
                landed_lately = backdate or created >= self.previous_start
                dated[path] = round(created if landed_lately else found)
            with self._lock:
                for path, when in dated.items():
                    self.dates.setdefault(path, when)
                self._new += len(dated)
                self._dirty = True

    def take_new(self):
        """How many songs got a date since the last call."""
        with self._lock:
            new, self._new = self._new, 0
        return new

    @property
    def busy(self):
        return not self._todo.empty() or (self._thread is not None and self._thread.is_alive())

    def get(self, path):
        return self.dates.get(path)

    def move(self, moved):
        """Files that got another name: {old path: new path}."""
        with self._lock:
            for old, new in moved.items():
                if old in self.dates:
                    self.dates[new] = self.dates.pop(old)
                    self._dirty = True
        self.save()

    def save(self, force=False):
        if not self._dirty and not force:
            return
        with self._lock:
            content = {"version": VERSION, "last_start": round(self.started), "dates": dict(self.dates)}
            self._dirty = False
        write_json(self.path, content)
