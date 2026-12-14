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
_NUMBER = re.compile(r"\s*#?([1-9])\s*")
MOST_LINKS = 10          # songs from a link being looked up or downloaded at the same time
MOST_WAITING = 50        # requests being looked up at the same time
CHOOSE_FOR = 180         # seconds that a viewer can choose another song by its number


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
        self._choices = {}       # user_id -> {"songs" that fitted, "path" of the one that was added, "time", "used"}
        self._links = []         # songs from a link that aren't there yet: {"user_id", "paid", "asked", "request"}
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
        own = [r for r in self.open + self._links if r["user_id"] == message["user_id"]]
        if own and all(r.get("paid") for r in own):
            return "Songs you requested with channel points can't be taken back."
        own = [r for r in own if not r.get("paid")]
        if not own:
            return "You have no songs waiting."
        last = max(own, key=lambda r: r.get("asked", 0))
        if last in self._links:
            self._links.remove(last)
            last["request"].cancel()
            return "Removed the song from your link."
        self.remove([last["path"]])
        return f"Removed {named(last)}."

    # ------------------------------------------------------------ a request from chat
    def ask(self, text, message, answer):
        """Look for a song and put it in Up next; then answer(what to say, did it work?)."""
        choice, number = self._choice(text, message["user_id"])
        if not self.plugin.settings["requests"]:
            answer("Song requests are closed right now.", False)
        elif choice is not None:
            answer(*self._choose(choice, number, message))
        elif not search.words(text):
            answer("Type the artist and title of a song." if message.get("paid") else
                   f"Type {self.plugin.command('sr')[1]} and then the artist and title of a song.", False)
        elif self._too_many(message):
            answer(self._too_many(message), False)
        elif _LINK.search(text):
            self._ask_link(text, message, answer)
        elif len(self._queue) >= MOST_WAITING:
            answer("Too many requests at once. Try again in a moment.", False)
        else:
            self._queue.append((text, message, answer))
            self._next()

    def _ask_link(self, text, message, answer):
        """A link to YouTube or Spotify: the YouTube plugin finds the song, and downloads it if it isn't there yet."""
        links, longest = self.plugin.settings["links"], self.plugin.settings["longest"]
        ask = self.api.shared("youtube", "ask")        # (None if that plugin is off)
        if links == "off" or ask is None:
            answer("Links don't work here. Type the artist and title of the song.", False)
            return
        if len(self._links) >= MOST_LINKS:
            answer("Too many requests at once. Try again in a moment.", False)
            return
        paid = bool(message.get("paid"))
        link = {"user_id": message["user_id"], "paid": paid, "asked": time.time(), "request": None}

        def tell(what, value):
            if what == "found":
                # (With points there's only one answer: the points are kept or given back then.)
                if not paid and self.plugin.settings["tell_download"]:
                    answer(f"Downloading {named(value)}. It's in the queue in a moment.", True)
                return
            if link in self._links:
                self._links.remove(link)
            song = self.api.song(value) if what == "ready" else None
            if song is not None:
                answer(*self._put(song, message))
            else:
                answer(value if what == "failed" else "I can't find that song any more.", False)
        # (through after: not anymore if this plugin has been turned off meanwhile)
        request = ask(text, lambda what, value: self.api.after(0, lambda: tell(what, value)), links == "music",
                      0 if self._free(message) else longest * 60)
        if request is None:
            answer("Only links to a song on YouTube or Spotify work here.", False)
        else:
            link["request"] = request
            self._links.append(link)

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
            return made, made.find(text[:200], self._rank)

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
        if sum(r["user_id"] == message["user_id"] and not r.get("paid") for r in self.open + self._links) < most:
            return ""
        if most == 1:
            return "You already have a song waiting. You can request another one once it has played."
        return f"You already have {most} songs waiting. You can request another one once one of them has played."

    def _decide(self, found, message):
        """Put the song in Up next if it's allowed. Returns (what to say, did it work?)."""
        # (What viewers typed isn't repeated: the bot shouldn't say things for them.)
        songs = found.songs or [found.song]
        if songs[0] is None:
            if found.artist:
                return f"Which song by {found.artist}? Type the title too.", False
            return "I can't find that song. Check the spelling, or try another one.", False
        songs = [s for s in songs if not self._too_long(s, message)] or songs[:1]
        self._choices.pop(message["user_id"], None)
        if len(songs) == 1:
            return self._put(songs[0], message)
        too_many = self._too_many(message)         # (they can ask twice in a row)
        if too_many:
            return too_many, False
        pick = self.plugin.settings["pick"]
        said, ok = self._put(songs[0], message) if pick else ("", False)
        now = time.monotonic()
        self._choices = {user: c for user, c in self._choices.items() if now - c["time"] < CHOOSE_FOR}
        self._choices[message["user_id"]] = {"songs": songs, "path": songs[0]["path"] if ok else None, "time": now,
                                             "used": False}
        return (said + " Not that one? " if pick else "Which one? ") + self._offer(songs, pick), ok

    def _rank(self, song):
        """The streamer's favourites first, then what they play the most."""
        return not self.api.is_favourite(song["path"]), -self.api.plays(song["path"])

    def _offer(self, songs, pick):
        """How to choose: "!sr 2 for …, !sr 3 for …"."""
        def cut(text, most):
            return text if len(text) <= most else text[:most - 1].rstrip() + "…"
        titles = [s["title"].casefold() for s in songs]
        # (with the album if there are more with that title: so many games have a "Main Theme")
        names = [cut(named(s), 50) + (f" ({cut(s['album'], 40)})" if titles.count(t) > 1 and s["album"] else "")
                 for s, t in zip(songs, titles)]
        on, command = self.plugin.command("sr")
        command = command + " " if on else ""      # (with channel points only: the number alone, as another request)
        return ", ".join(f"{command}{i} for {n}"
                         for i, n in enumerate(names, 1) if i > 1 or not pick) + "."

    def _choice(self, text, user):
        """(what this viewer can choose from, the number they typed), or (None, 0) if it isn't a choice."""
        typed, choice = _NUMBER.fullmatch(text), self._choices.get(user)
        if typed and choice and time.monotonic() - choice["time"] < CHOOSE_FOR \
                and int(typed[1]) <= len(choice["songs"]):
            return choice, int(typed[1])
        return None, 0

    def is_choice(self, text, user):
        """Is this the first answer to a list? (Then nobody has to wait.)"""
        choice, _number = self._choice(text, user)
        return choice is not None and not choice["used"]

    def _choose(self, choice, number, message):
        """Another song of the list, in the place of the one that was added. Returns (what to say, did it work?)."""
        choice["used"] = True
        song = self.api.song(choice["songs"][number - 1]["path"])
        if song is None:
            return "I can't find that song any more.", False
        self.tidy()
        old = next((r for r in self.open if r["path"] == choice["path"] and r["user_id"] == message["user_id"]), None)
        if old is None:                            # nothing was added yet, or it has played already
            said, ok = self._put(song, message)
            if ok:
                choice["path"] = song["path"]
            return said, ok
        waiting = self.api.up_next()
        problem = self._refuse(song, message, waiting)
        if problem:
            return problem, False
        place = waiting.index(old["path"])
        self.open.remove(old)
        self.api.remove_from_up_next([old["path"]])
        self.api.add_to_up_next([song["path"]], place)
        self.open.append({**old, "path": song["path"], "title": song["title"], "artist": song["artist"]})
        choice["path"] = song["path"]
        self.tidy()
        self._changed()
        # (if this was with channel points again, they get those back: it's no new request)
        return f"Changed it to {named(song)}. {self._place(song)}", not message.get("paid")

    def _place(self, song):
        place = self.api.up_next().index(song["path"]) + 1
        return "It's up next!" if place == 1 else f"It's number {place} in the queue."

    def _too_long(self, song, message):
        longest = self.plugin.settings["longest"]
        return bool(longest and song["length"] > longest * 60 and not self._free(message))

    def _refuse(self, song, message, waiting):
        """Why this song can't be added, or ""."""
        if song["path"] in waiting:
            return f"{named(song)} is already waiting, at number {waiting.index(song['path']) + 1}."
        current = self.api.current_song()
        if current is not None and current["path"] == song["path"]:
            return f"{named(song)} is playing right now!"
        if self._too_long(song, message):
            return f"{named(song)} is too long: {self.plugin.settings['longest']} minutes at most."
        return ""

    def _put(self, song, message):
        """Put this song in Up next, if it's allowed. Returns (what to say, did it work?)."""
        too_many = self._too_many(message)
        if too_many:
            return too_many, False
        self.tidy()
        waiting = self.api.up_next()
        paid = bool(message.get("paid"))
        listed = next((r for r in self.open if r["path"] == song["path"]), None)
        moves = paid and song["path"] in waiting[1:] and not (listed and listed.get("paid"))     # to the front
        problem = self._refuse(song, message, [] if moves else waiting)
        if problem:
            return problem, False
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
        return f"{'Moved up' if listed is not None else 'Added'} {named(song)}. {self._place(song)}", True
