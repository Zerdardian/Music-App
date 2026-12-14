"""When songs were last played, so the same one can't be requested again too soon."""

import json
import math
import os
import time

from .blocked import about_song, same

AFTER = {0: "Right away", 15: "After 15 minutes", 30: "After 30 minutes", 60: "After 1 hour", 120: "After 2 hours",
         240: "After 4 hours", 480: "After 8 hours"}
LONGEST = max(AFTER) * 60


def _key(song):
    return "\n".join(map(same, about_song(song)[1:]))       # (by name: a copy of the song is the same song)


class Played:
    def __init__(self, plugin):
        self.plugin, self.api = plugin, plugin.api
        self._path = os.path.join(self.api.data_dir, "played.json")
        self._times = {}         # song -> when it started
        try:
            with open(self._path, encoding="utf-8") as f:
                self._times = {k: float(v) for k, v in json.load(f).items()}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            self.api.log(f"can't read which songs were played: {exc!r}")
        self.api.on("song_started", self._started)

    def _started(self, song):
        now = time.time()
        self._times = {k: t for k, t in self._times.items() if 0 <= now - t < LONGEST}
        self._times[_key(song)] = now
        try:
            os.makedirs(self.api.data_dir, exist_ok=True)
            with open(self._path, "w", encoding="utf-8") as f:
                json.dump(self._times, f, ensure_ascii=False)
        except OSError as exc:
            self.api.log(f"can't save which songs were played: {exc!r}")

    def wait(self, song):
        """In how many minutes this song can be requested again; 0 = now."""
        ago = time.time() - self._times.get(_key(song), 0)
        return max(0, math.ceil(self.plugin.settings["repeat_after"] - ago / 60)) if ago >= 0 else 0
