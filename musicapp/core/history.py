"""Listening history: how often each song was played and when it was last heard.
Kept in data/library/history.json."""

import time

from .jsonfile import load_json, write_json

VERSION = 1
HEARD_SECONDS = 30       # listened this long: it shows up in Recently played
PLAY_FRACTION = 0.5      # listened to half of it (or PLAY_SECONDS): counts as a play
PLAY_SECONDS = 240
RECENT_LIMIT = 200
MOST_LIMIT = 200


class PlayHistory:
    def __init__(self, path):
        self.path = path
        data = load_json(path, {})
        songs = data.get("songs") if data.get("version") == VERSION else None
        self.songs = songs if isinstance(songs, dict) else {}   # path -> [plays, last heard (epoch s)]

    def heard(self, path):
        entry = self.songs.setdefault(path, [0, 0])
        entry[1] = time.time()
        self.save()

    def played(self, path):
        entry = self.songs.setdefault(path, [0, 0])
        entry[0] += 1
        entry[1] = time.time()
        self.save()

    def plays(self, path):
        entry = self.songs.get(path)
        return entry[0] if entry else 0

    def last_heard(self, path):
        entry = self.songs.get(path)
        return entry[1] if entry else 0

    def recent(self):
        """Most recently heard songs first."""
        heard = [p for p, e in self.songs.items() if e[1]]
        heard.sort(key=lambda p: self.songs[p][1], reverse=True)
        return heard[:RECENT_LIMIT]

    def most(self):
        """Most played songs first; ties: the one heard last first."""
        played = [p for p, e in self.songs.items() if e[0]]
        played.sort(key=lambda p: (self.songs[p][0], self.songs[p][1]), reverse=True)
        return played[:MOST_LIMIT]

    def forget(self, paths):
        for p in paths:
            self.songs.pop(p, None)
        self.save()

    def move(self, moved):
        """Files that got another name: {old path: new path}."""
        for old, new in moved.items():
            if old in self.songs:
                self.songs[new] = self.songs.pop(old)
        self.save()

    def clear(self):
        self.songs.clear()
        self.save()

    def save(self):
        write_json(self.path, {"version": VERSION, "songs": self.songs})
