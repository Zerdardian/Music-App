"""Log files, one per day: data/logs/app/2026-12-12.log for the player's own errors and
data/logs/plugins/2026-12-12.log for the plugins. A day without anything to write has no
file. Files older than KEEP_DAYS are removed."""

import os
import re
import threading
import time

KEEP_DAYS = 30
MAX_SIZE = 2_000_000        # a day: something that goes wrong all the time mustn't fill the disk
_NAME = re.compile(r"^\d{4}-\d\d-\d\d\.log$")


class DayLog:
    def __init__(self, folder):
        self.folder = folder
        self._lock = threading.RLock()
        self._day = None            # of the last line written
        self._full = False

    def path(self, when=None):
        return os.path.join(self.folder, time.strftime("%Y-%m-%d", time.localtime(when)) + ".log")

    def write(self, text):
        """Add text to today's file. Never raises: logging mustn't cause trouble itself."""
        with self._lock:
            try:
                day = time.strftime("%Y-%m-%d")
                if day != self._day:
                    os.makedirs(self.folder, exist_ok=True)
                    self._day, self._full = day, False
                    self._remove_old()
                if self._full:
                    return
                with open(self.path(), "a", encoding="utf-8", errors="backslashreplace") as f:
                    f.write(text)
                    if f.tell() > MAX_SIZE:
                        self._full = True
                        f.write("\n[This file is full: nothing more is written today.]\n")
            except OSError:
                pass

    def line(self, message):
        self.write(f"{time.strftime('%H:%M:%S')} {message}\n")

    def _remove_old(self):
        oldest = time.strftime("%Y-%m-%d", time.localtime(time.time() - KEEP_DAYS * 86400))
        for name in os.listdir(self.folder):
            if _NAME.match(name) and name[:10] < oldest:
                try:
                    os.remove(os.path.join(self.folder, name))
                except OSError:
                    pass            # open in another program: next time

    def take_over(self, old_file):
        """Move what's in a log of before (one file for everything) to the day it was last used."""
        try:
            with open(old_file, encoding="utf-8", errors="replace") as f:
                text = f.read()
            if text.strip():
                os.makedirs(self.folder, exist_ok=True)
                with open(self.path(os.path.getmtime(old_file)), "a", encoding="utf-8") as f:
                    f.write(text.rstrip() + "\n")
            os.remove(old_file)
        except OSError:
            pass


class ErrorStream:
    """Takes the place of sys.stderr and sys.stdout: each error gets its own block in the
    day's file, with the time above it."""

    GAP = 0.5           # seconds of silence between two errors
    encoding = "utf-8"

    def __init__(self, log, about):
        self.log = log
        self.about = about          # e.g. "Music Player 1.2.5, started at 18:04:50"
        self._lock = threading.RLock()
        self._last = {}             # thread id -> when it last wrote
        self._parts = {}            # thread id -> an unfinished line

    def write(self, text):
        with self._lock:
            size, me, now = len(text), threading.get_ident(), time.monotonic()
            text = self._parts.pop(me, "") + text
            done, newline, rest = text.rpartition("\n")
            if rest:
                self._parts[me] = rest
            if not newline or not (done.strip() or me in self._last):
                return size
            if now - self._last.get(me, -9) > self.GAP:
                self.log.write(f"\n=== {time.strftime('%H:%M:%S')} === {self.about}\n")
            self._last = {t: w for t, w in self._last.items() if now - w < 60}
            self._last[me] = now
            self.log.write(done + "\n")
        return size

    def flush(self):
        pass

    def isatty(self):
        return False


def errors_today(log):
    """How many errors are in today's file."""
    try:
        with open(log.path(), encoding="utf-8", errors="replace") as f:
            return sum(line.startswith("=== ") for line in f)
    except OSError:
        return 0
