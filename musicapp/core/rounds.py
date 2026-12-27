"""Shuffle in rounds: every song of a list plays once before any comes again (board 227).

Each list (All music, a playlist, smart list, album, artist, series, folder, mood…) has its own round, kept in
data/library/shuffle_rounds.json: the songs that started in this round, and the last few songs of the round before (so a
new round doesn't begin with them). A song counts once it started, also when it was skipped. Only songs that are in the
list count; songs that left the list don't, and new songs of the list are still to come.

    {"lists": {key: {"played": [path, ...], "before": [path, ...], "used": time.time()}}}
"""

import time

from .jsonfile import load_json, write_json

KEEP = 60                       # lists remembered at most (the ones used longest ago go first)
BEFORE = 3                      # songs at the end of a round that don't start the next one


class Rounds:
    def __init__(self, path):
        self.path = path
        data = load_json(path, {})
        lists = data.get("lists") if isinstance(data, dict) else None
        self.lists = {}
        for key, one in (lists or {}).items():
            if isinstance(one, dict):
                self.lists[str(key)] = {"played": [str(p) for p in one.get("played") or ()],
                                        "before": [str(p) for p in one.get("before") or ()],
                                        "used": float(one.get("used") or 0)}
        self._sets = {}         # key -> set of played (made when needed)
        self.dirty = False

    def _get(self, key, make=False):
        one = self.lists.get(key)
        if one is None and make:
            one = self.lists[key] = {"played": [], "before": [], "used": time.time()}
        return one

    def played(self, key):
        """The songs that started in this list's round (a set)."""
        found = self._sets.get(key)
        if found is None:
            one = self._get(key)
            found = self._sets[key] = set(one["played"]) if one else set()
        return found

    def mark(self, key, path):
        """This song started, playing from this list."""
        one = self._get(key, make=True)
        one["used"] = time.time()
        done = self.played(key)
        if path not in done:
            done.add(path)
            one["played"].append(path)
        self.dirty = True
        self._trim()

    def left(self, key, songs):
        """The songs of the list that haven't played in this round, in the list's order."""
        done = self.played(key)
        return [p for p in songs if p not in done]

    def progress(self, key, songs):
        """(played in this round, songs in the list)."""
        done = self.played(key)
        return sum(1 for p in songs if p in done), len(songs)

    def last(self, key, count=BEFORE):
        """The songs that started last in this round (the newest at the end)."""
        one = self._get(key)
        return one["played"][-count:] if one else []

    def before(self, key):
        one = self._get(key)
        return set(one["before"]) if one else set()

    def new_round(self, key, songs):
        """Every song of the list is new again. The last songs of the round that ended don't come first."""
        one = self._get(key, make=True)
        in_list = set(songs)
        one["before"] = [p for p in one["played"] if p in in_list][-BEFORE:]
        one["played"], one["used"] = [], time.time()
        self._sets.pop(key, None)
        self.dirty = True

    def start_over(self, key):
        """(By hand.) Every song of this list is new again."""
        if self.lists.pop(key, None) is not None:
            self._sets.pop(key, None)
            self.dirty = True

    def start_all_over(self):
        if self.lists:
            self.lists.clear()
            self._sets.clear()
            self.dirty = True

    def count(self):
        """How many lists have a round going."""
        return sum(1 for one in self.lists.values() if one["played"])

    def _trim(self):
        if len(self.lists) > KEEP:
            for key in sorted(self.lists, key=lambda k: self.lists[k]["used"])[:len(self.lists) - KEEP]:
                del self.lists[key]
                self._sets.pop(key, None)

    def save(self):
        if self.dirty:
            write_json(self.path, {"lists": self.lists})
            self.dirty = False
