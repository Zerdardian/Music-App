"""Songs viewers liked with !like: which viewers liked which song. Each viewer counts once for a song. Only in a
file on this computer; separate from the user's own Favourites, which chat can't change."""

import json
import os
import time


def count(n):
    return f"{n:,} like" + ("" if n == 1 else "s")


class Likes:
    def __init__(self, plugin):
        self.plugin, self.api = plugin, plugin.api
        self._path = os.path.join(self.api.data_dir, "likes.json")
        self.songs = {}          # path -> {viewer id: name}
        try:
            with open(self._path, encoding="utf-8") as f:
                self.songs = {path: {str(k): str(v) for k, v in viewers.items()}
                              for path, viewers in json.load(f).items() if isinstance(viewers, dict) and viewers}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError, TypeError) as exc:
            self.api.log(f"can't read the likes: {exc!r}")
            try:                            # (kept, in case it can be saved by hand)
                os.replace(self._path, self._path + ".broken")
            except OSError:
                pass
        self.last = {"user": "", "at": 0.0}     # the newest like of the song that plays
        try:
            self.api.on("songs_moved", self._moved)        # (player 1.19.12 or newer)
        except ValueError:
            pass
        self.api.on("song_started", lambda song: self._share(song["path"], new_song=True))
        self._share()

    def _share(self, path=None, new_song=False):
        """Tell the player and other plugins, such as the OBS overlay, how many likes the song that plays has."""
        if path is None:
            song = self.api.current_song()
            path = song and song["path"]
        if new_song:
            self.last = {"user": "", "at": 0.0}
        n = self.count(path)
        self.api.share("likes", {"path": path, "count": n, **self.last})
        if hasattr(self.api, "song_note"):                  # (player 1.19.16 or newer)
            self.api.song_note(path, f"♥ {count(n)} from chat" if n else "", f"♥ {n:,}")

    def like(self, path, viewer_id, name, hidden=False):
        """True if it's new (False: they liked it before). hidden: don't show who it was."""
        viewers = self.songs.setdefault(path, {})
        if viewer_id in viewers:
            return False
        viewers[viewer_id] = name
        self.last = {"user": "" if hidden else name, "at": time.time()}
        self._share(path)
        self._save()
        return True

    def count(self, path):
        return len(self.songs.get(path, ()))

    def liked(self, path):
        """For smart playlists: did any viewer like it?"""
        return path in self.songs

    def _moved(self, moved):
        """Files got another name: the likes go along."""
        changed = False
        for old, new in moved.items():
            if old in self.songs:
                viewers = self.songs.pop(old)
                self.songs[new] = {**self.songs.get(new, {}), **viewers}
                changed = True
        if changed:
            self._save()
        self._share()

    def _save(self):
        try:
            os.makedirs(self.api.data_dir, exist_ok=True)
            tmp = self._path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.songs, f, ensure_ascii=False)
            os.replace(tmp, self._path)
        except OSError as exc:
            self.api.log(f"can't save the likes: {exc!r}")
