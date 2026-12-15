"""Favourite songs, with when each became one. Kept in data/library/favourites.json."""

import time

from .jsonfile import load_json, write_json

VERSION = 1


class Favourites:
    def __init__(self, path):
        self.path = path
        data = load_json(path, {})
        songs = data.get("songs") if data.get("version") == VERSION else None
        self.songs = songs if isinstance(songs, dict) else {}   # path -> when it became a favourite

    def __contains__(self, path):
        return path in self.songs

    def __len__(self):
        return len(self.songs)

    def since(self, path):
        return self.songs.get(path)

    def add(self, paths):
        """Returns how many weren't favourites yet."""
        now = time.time()
        new = [p for p in paths if p not in self.songs]
        for i, p in enumerate(new):
            self.songs[p] = round(now + i * 0.001, 3)   # keeps the order they were added in
        if new:
            self.save()
        return len(new)

    def remove(self, paths):
        gone = [p for p in paths if self.songs.pop(p, None) is not None]
        if gone:
            self.save()
        return len(gone)

    def newest_first(self):
        return sorted(self.songs, key=self.songs.get, reverse=True)

    def move(self, moved):
        """Files that got another name: {old path: new path}."""
        for old, new in moved.items():
            if old in self.songs:
                self.songs[new] = self.songs.pop(old)
        self.save()

    def replace(self, old, new):
        """A song's copy was cleaned up: the kept copy takes over its place."""
        when = self.songs.pop(old, None)
        if when is not None:
            self.songs[new] = min(when, self.songs.get(new, when))

    def save(self):
        write_json(self.path, {"version": VERSION, "songs": self.songs})
