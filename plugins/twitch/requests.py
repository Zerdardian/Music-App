"""Song requests: the rules, who asked for which song, and putting them in Up next.

A request is open as long as its song waits in Up next. If the user takes it out there, it's
gone here too.
"""

import json
import os
import re
import time

from . import search
from .logo import logo
from .pictures import Pictures

_LINK = re.compile(r"https?://|www\.|\b(?:youtu\.be|youtube\.com|spotify\.com)\b", re.IGNORECASE)
MOST_WAITING = 50        # requests being looked up at the same time


def named(song):
    return f"{song['title']} by {song['artist']}" if song["artist"] else song["title"]


class Requests:
    def __init__(self, plugin):
        self.plugin = plugin
        self.api = plugin.api
        self.open = []           # dicts: path, title, artist, user, user_id, time, asked (in seconds), paid (with points)
        self.current = None      # the one that's playing now
        self._logo = logo()      # for Up next
        self._index = None       # search.Index of the library; made when needed
        self._version = 0        # goes up when the library changes
        self._queue = []         # (text, message, answer) still to look up
        self._busy = False
        self._path = os.path.join(self.api.data_dir, "requests.json")
        self._load()
        self.pictures = Pictures(plugin, self._share)
        self._share()
        self._mark()
        self.api.on("library_changed", self._library_changed)
        self.api.on("song_started", self._song_started)

    # ------------------------------------------------------------ kept for next time
    def _load(self):
        try:
            with open(self._path, encoding="utf-8") as f:
                saved = json.load(f)
            self.open = [r for r in saved if all(isinstance(r[k], str) for k in (
                "path", "title", "artist", "user", "user_id", "time"))]
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError) as exc:
            self.api.log(f"can't read the saved requests: {exc!r}")

    def _mark(self):
        """Show in Up next who requested which song."""
        self.api.mark_requested({r["path"]: r["user"] + (" with channel points" if r.get("paid") else "")
                                 for r in self.open}, self._logo)

    def _changed(self):
        self._mark()
        try:
            os.makedirs(self.api.data_dir, exist_ok=True)
            with open(self._path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(self.open, f, ensure_ascii=False, indent=1)
            os.replace(self._path + ".tmp", self._path)
        except OSError as exc:
            self.api.log(f"can't save the requests: {exc!r}")
        if self.plugin.window is not None:
            self.plugin.window.refresh_requests()

    # ------------------------------------------------------------ what the player does
    def _library_changed(self):
        self._index = None
        self._version += 1

    def _song_started(self, song):
        """A song from Up next is taken out of it just before it starts."""
        self.current = None
        waiting = set(self.api.up_next(unloaded=True))
        for request in self.open:
            if request["path"] == song["path"] and request["path"] not in waiting:
                self.current = request
                self.open.remove(request)
                self._changed()
                break
        self._share()

    def _share(self):
        """Tell other plugins, such as the OBS overlay, who requested the song that's playing."""
        now = self.current
        self.api.share("request", now and {"path": now["path"], "user": now["user"],
                                           "picture": self.pictures.get(now["user_id"])})

    def tidy(self):
        """Forget requests that aren't in Up next any more, and follow its order."""
        order = {path: i for i, path in enumerate(self.api.up_next(unloaded=True))}
        now = sorted((r for r in self.open if r["path"] in order), key=lambda r: order[r["path"]])
        if now != self.open:
            self.open = now
            self._changed()

    def remove(self, paths):
        self.api.remove_from_up_next(paths)
        self.tidy()

    def take_back(self, message):
        """Remove this viewer's last request. Returns what to say."""
        self.tidy()
        own = [r for r in self.open if r["user_id"] == message["user_id"]]
        if own and all(r.get("paid") for r in own):
            return "Songs you requested with channel points can't be taken back."
        own = [r for r in own if not r.get("paid")]
        if not own:
            return "You have no songs waiting."
        last = max(own, key=lambda r: r.get("asked", 0))
        self.remove([last["path"]])
        return f"Removed {named(last)}."

    # ------------------------------------------------------------ a request from chat
    def ask(self, text, message, answer):
        """Look for a song and put it in Up next; then answer(what to say, did it work?)."""
        if not self.plugin.settings["requests"]:
            answer("Song requests are closed right now.", False)
        elif not search.words(text):
            answer("Type the artist and title of a song." if message.get("paid") else
                   f"Type {self.plugin.command('sr')[1]} and then the artist and title of a song.", False)
        elif _LINK.search(text):
            answer("Links don't work here. Type the artist and title of the song.", False)
        elif self._too_many(message):
            answer(self._too_many(message), False)
        elif len(self._queue) >= MOST_WAITING:
            answer("Too many requests at once. Try again in a moment.", False)
        else:
            self._queue.append((text, message, answer))
            self._next()

    def _next(self):
        """Searching happens in the background, one at a time."""
        if self._busy or not self._queue:
            return
        self._busy = True
        text, message, answer = self._queue.pop(0)
        index, version = self._index, self._version
        songs = self.api.songs() if index is None else None

        def work():
            # ("._name" files are leftovers from a Mac, not songs.)
            made = index or search.Index([s for s in songs if not os.path.basename(s["path"]).startswith("._")])
            return made, made.find(text[:200])

        def done(result, error):
            self._busy = False
            if error is not None:
                answer("Something went wrong with that request.", False)
            else:
                if version == self._version:
                    self._index = result[0]
                answer(*self._decide(result[1], message))
            self._next()
        self.api.run_in_background(work, done)

    @staticmethod
    def _free(message):
        """The streamer and the mods have no limits."""
        return bool(message["roles"] & {"broadcaster", "moderator"})

    def _too_many(self, message):
        most = self.plugin.settings["per_viewer"]
        if self._free(message) or message.get("paid") or not most:
            return ""
        self.tidy()
        if sum(r["user_id"] == message["user_id"] and not r.get("paid") for r in self.open) < most:
            return ""
        if most == 1:
            return "You already have a song waiting. You can request another one once it has played."
        return f"You already have {most} songs waiting. You can request another one once one of them has played."

    def _decide(self, found, message):
        """Put the song in Up next if it's allowed. Returns (what to say, did it work?)."""
        # (What viewers typed isn't repeated: the bot shouldn't say things for them.)
        song = found.song
        if song is None:
            if found.songs:
                return "Which one do you mean: " + ", ".join(named(s) for s in found.songs) + "?", False
            if found.artist:
                return f"Which song by {found.artist}? Type the title too.", False
            return "I can't find that song. Check the spelling, or try another one.", False
        too_many = self._too_many(message)         # (they can ask twice in a row)
        if too_many:
            return too_many, False
        waiting = self.api.up_next()
        paid = bool(message.get("paid"))
        listed = next((r for r in self.open if r["path"] == song["path"]), None)
        if song["path"] in waiting:
            place = waiting.index(song["path"])
            if not paid or place == 0 or (listed and listed.get("paid")):
                return f"{named(song)} is already waiting, at number {place + 1}.", False
        current = self.api.current_song()
        if current is not None and current["path"] == song["path"]:
            return f"{named(song)} is playing right now!", False
        longest = self.plugin.settings["longest"]
        if longest and song["length"] > longest * 60 and not self._free(message):
            return f"{named(song)} is too long: {longest} minutes at most.", False
        at = None
        if paid:                                   # at the front, after others with points
            self.api.remove_from_up_next([song["path"]])
            waiting = self.api.up_next()
            asked = {r["path"] for r in self.open if r.get("paid")}
            at = max((i + 1 for i, path in enumerate(waiting) if path in asked), default=0)
        elif self.plugin.settings["first"]:        # before the user's own songs, after the other requests
            asked = {r["path"] for r in self.open}
            at = max((i + 1 for i, path in enumerate(waiting) if path in asked), default=0)
        if not self.api.add_to_up_next([song["path"]], at):
            return "I can't find that song any more.", False
        if listed is not None:                     # it waited already, and moves up
            self.open.remove(listed)
        self.open.append({**listed, "paid": True} if listed is not None else {"path": song["path"], "title": song["title"], "artist": song["artist"],
                          "user": message["user"], "user_id": message["user_id"], "time": time.strftime("%H:%M"),
                          "asked": time.time(), "paid": paid})
        self.tidy()
        self._changed()
        self.pictures.get(message["user_id"])      # so it's there when the song starts
        place = self.api.up_next().index(song["path"]) + 1
        return (f"{'Moved up' if listed is not None else 'Added'} {named(song)}. "
                + ("It's up next!" if place == 1 else f"It's number {place} in the queue.")), True
