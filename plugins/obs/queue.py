"""What the queue in OBS shows: the songs in Up next, with who requested them, and what plays after those."""

import io
import time
from collections import OrderedDict

COVER = 128                 # pixels
KEPT = 60                   # covers in memory
AGAIN = 5                   # seconds before looking for a cover again
TRIES = 4
EVERY = 0.5                 # seconds
NEXT = 3                    # songs on the big screen
FRESH = 3                   # seconds: so long a song in Up next is new


class Queue:
    def __init__(self, plugin):
        self.plugin, self.api = plugin, plugin.api
        self._songs = OrderedDict()     # path -> {"id", "cover": its number (0: none yet), "tries", "next"}, the newest last
        self._number = int(time.time())     # (OBS keeps the page open when the player restarts)
        self._since = None              # song in Up next -> when it came (None: not looked yet)
        self._looked = 0.0
        self._looking = False
        self._state = {"on": False, "songs": [], "more": 0, "command": ""}
        self.next = []                  # what comes after this song, for the big screen: [{"title", "who"}]
        self.big = {"songs": [], "command": ""}     # Up next on the big screen: {"songs": [{"id", "cover", "title", "artist", "who"}], "command"}

    def _requests(self):
        """({path: who requested it}, how to request a song or ""), from the Twitch plugin."""
        ask = self.api.shared("twitch", "requests")
        found = ask() if callable(ask) else None
        return (found["songs"], found["command"]) if found else ({}, "")

    def state(self):
        """Without the look. It's made again twice a second."""
        now = time.monotonic()
        if now - self._looked >= EVERY:
            self._looked = now
            self._state = self._make()
        return self._state

    def again(self):
        """Something was changed: don't wait."""
        self._looked = 0.0

    def _make(self):
        settings = self.plugin.settings
        asked, command = self._requests()
        everything = self.api.coming_up(max(NEXT, settings["queue_songs"], settings["big_next_songs"]))
        waiting = [s for s in everything if s["queued"]]
        songs = everything[:max(len(waiting), settings["queue_songs"])]
        requested = [s for s in waiting if s["path"] in asked]
        now, since = time.monotonic(), self._since
        self._since = {s["path"]: -FRESH if since is None else since.get(s["path"], now) for s in waiting}
        fresh = {path for path, came in self._since.items() if now - came < FRESH}
        if settings["queue_what"] == "requests":
            songs = waiting = requested
        elif settings["queue_what"] == "queued":
            songs = waiting
        elif settings["queue_only"] and not requested:
            songs = waiting = []
        after = everything if songs and settings["queue_what"] == "all" else songs
        self.next = [{"title": s["title"], "who": asked.get(s["path"], "") if settings["queue_who"] else ""} for s in after[:NEXT]]
        shown = songs[:settings["queue_songs"]]
        about = [(song, self._about(song["path"])) for song in shown]
        on = bool(shown) or bool(command) and settings["queue_open"]      # (open for requests: it stays, also without songs)
        big = []
        if settings["big_next"]:
            what = settings["big_next_what"]
            big = (everything if what == "all" else waiting if what == "queued" else requested)[:settings["big_next_songs"]]
            known = {song["path"]: one for song, one in about}
            self.big = {"command": command if settings["big_next_how"] else "",
                        "songs": [{"id": one["id"], "cover": one["cover"], "title": song["title"], "artist": song["artist"],
                                   "who": asked.get(song["path"], "") if settings["big_next_who"] else ""}
                                  for song in big for one in [known.get(song["path"]) or self._about(song["path"])]]}
        else:
            self.big = {"songs": [], "command": ""}
        if shown or big:
            self._find([song["path"] for song in shown + big])
        return {"on": on, "more": max(0, len(waiting) - len(shown)), "command": command if settings["queue_how"] else "",
                "songs": [{"id": known["id"], "cover": known["cover"], "title": song["title"], "artist": song["artist"],
                           "fresh": song["path"] in fresh,
                           "who": asked.get(song["path"], "") if settings["queue_who"] else ""} for song, known in about]}

    # ------------------------------------------------------------ covers
    def _about(self, path):
        about = self._songs.pop(path, None)
        if about is None:
            self._number += 1
            about = {"id": self._number, "cover": 0, "tries": 0, "next": 0.0}
        self._songs[path] = about
        while len(self._songs) > KEPT:
            _path, old = self._songs.popitem(last=False)
            self.plugin.server.covers.pop(old["cover"], None)
        return about

    def _find(self, paths):
        """Look for the covers that aren't there yet, one at a time."""
        now = time.monotonic()
        wanted = ((p, self._songs[p]) for p in paths)
        path, about = next(((p, a) for p, a in wanted if not a["cover"] and a["tries"] < TRIES and a["next"] <= now), (None, None))
        if path is None or self._looking:
            return
        self._looking = True
        about["tries"] += 1
        about["next"] = now + AGAIN         # (covers are still being looked up after starting)

        def work():
            image = self.api.cover(path, COVER)
            if image is None:
                return None
            file = io.BytesIO()
            image.convert("RGB").save(file, "JPEG", quality=88)
            return file.getvalue()

        def done(found, error):
            self._looking = False
            if found is not None and self._songs.get(path) is about:
                self.plugin.server.covers[about["id"]] = found
                about["cover"] = about["id"]
            self.again()
        self.api.run_in_background(work, done)
