"""Song requests: the rules, who asked for which song, and putting them in Up next.

A request is open as long as its song waits in Up next. If the user takes it out there, it's
gone here too.
"""

import json
import os
import random
import re
import time

from . import search
from .history import PLAYED, REMOVED
from .logo import logo
from .pictures import Pictures
from .texts import TEXTS, Said, song_values
from .viewers import SAID, allowed, most_waiting

_RANDOM = re.compile(r"^\s*random\b\s*(.*)$", re.IGNORECASE | re.DOTALL)     # !sr random, !sr random kirby
_LINK = re.compile(r"https?://|www\.|\b(?:youtu\.be|youtube\.com|spotify\.com|soundcloud\.com)\b", re.IGNORECASE)
_NUMBER = re.compile(r"\s*#?([1-9])\s*")
_PRIVATE = re.compile(r"[A-Za-z]:[\\/]|\\\\|/\w+/")      # a path on this computer isn't for chat
MOST_LINKS = 10          # songs from a link being looked up or downloaded at the same time
MOST_WAITING = 50        # requests being looked up at the same time
CHOOSE_FOR = 180         # seconds that a viewer can choose another song by its number


def named(song):
    return song_values(song)["song"]


class Requests:
    def __init__(self, plugin):
        self.plugin = plugin
        self.api = plugin.api
        self.say = plugin.texts.say
        self.open = []           # dicts: path, title, artist, user, user_id, time, asked (in seconds), paid (with points)
        self.current = None      # the one that's playing now
        self._logo = logo()      # for Up next
        self._index = None       # search.Index of the library; made when needed
        self._version = 0        # goes up when the library changes
        self._choices = {}       # user_id -> {"songs" that fitted, "path" of the one that was added, "time", "used"}
        self._links = []         # songs from a link that aren't there yet: {"user_id", "paid", "asked", "request"}
        self._queue = []         # (text, message, answer) still to look up
        self._busy = False
        self._tidied = False     # (the first time is after a restart: nobody took those out)
        self._path = os.path.join(self.api.data_dir, "requests.json")
        self._load()
        self.pictures = Pictures(plugin, self._share)
        self._share()
        self.api.share("requests", self.waiting)        # (a function: so it's right too when somebody gets blocked)
        self.api.share("discord_request", self.ask_discord)     # (for the plugin “Discord bot”: /request)
        self.api.share("discord_choices", self.discord_choices)     # (its buttons with the other songs)
        self.api.share("discord_take_back", self.discord_take_back)
        self._discord_last = {}  # "discord:<id>" -> time.time() of their last request from Discord
        self._mark()
        self.api.on("library_changed", self._library_changed)
        self.api.on("song_started", self._song_started)
        try:
            self.api.on("songs_moved", self._moved)        # (player 1.19.12 or newer)
        except ValueError:
            pass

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
        self.api.mark_requested({r["path"]: r["user"] + (" with Bits" if r.get("bits") else " with channel points" if r.get("paid") else "")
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
    def _moved(self, moved):
        """Files got another name: the requests waiting for them follow."""
        changed = False
        for request in self.open + ([self.current] if self.current else []):
            if request.get("path") in moved:
                request["path"] = moved[request["path"]]
                changed = True
        for choice in self._choices.values():
            if choice.get("path") in moved:
                choice["path"] = moved[choice["path"]]
        if changed:
            self._changed()
            self._share()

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
                self.plugin.history.happened(request, PLAYED)
                break
        self._share()

    def _share(self):
        """Tell other plugins, such as the OBS overlay, who requested the song that's playing."""
        now = self.current
        self.api.share("request", now and {"path": now["path"], "user": now["user"],
                                           "picture": self.pictures.get(now["user_id"]),
                                           "how": "bits" if now.get("bits") else "points" if now.get("paid") else "command"})

    def waiting(self):
        """For the queue in the OBS overlay: {"songs": {path: who requested it, "" for a blocked viewer}, "command": how
        every viewer can request a song now, or ""}."""
        settings, (on, command) = self.plugin.settings, self.plugin.command("sr")
        open_now = on and settings["requests"] and settings["sr_who"] == "all" and self.plugin.state == "connected"
        return {"songs": {r["path"]: "" if self.plugin.blocked.refuses_viewer(r["user_id"]) else r["user"] for r in self.open},
                "command": command if open_now else ""}

    def tidy(self):
        """Forget requests that aren't in Up next any more, and follow its order."""
        order = {path: i for i, path in enumerate(self.api.up_next(unloaded=True))}
        now = sorted((r for r in self.open if r["path"] in order), key=lambda r: order[r["path"]])
        gone = [r for r in self.open if r["path"] not in order] if self._tidied else []
        self._tidied = True
        if now != self.open:
            self.open = now
            self._changed()
        for request in gone:
            self.plugin.history.happened(request, REMOVED)
            self.plugin.cleanup.dropped(request)

    def remove(self, paths):
        self.api.remove_from_up_next(paths)
        self.tidy()

    def discord_choices(self, user_id):
        """For the Discord bot's buttons: {"songs": [{"number", "title", "artist", "album", "path"}], "added": the path of the one
        that was put in Up next, or None}, or None when there's nothing (any more) to choose from."""
        choice = self._choices.get("discord:" + str(user_id))
        if choice is None or time.monotonic() - choice["time"] >= CHOOSE_FOR:
            return None
        return {"added": choice["path"], "left": CHOOSE_FOR - (time.monotonic() - choice["time"]),
                "songs": [{"number": n, "title": s["title"], "artist": s["artist"], "album": s.get("album") or "", "path": s["path"]}
                          for n, s in enumerate(choice["songs"], 1)]}

    def discord_take_back(self, user_id, path):
        """The button “Take it out” on Discord: this request of theirs out of Up next. Returns (what to say, did it work?)."""
        self.tidy()
        key = "discord:" + str(user_id)
        own = next((r for r in self.open if r["user_id"] == key and r["path"] == path), None)
        if own is None:
            return self.say("none_waiting"), False
        self.remove([own["path"]])
        self._choices.pop(key, None)
        return self.say("removed", own), True

    def take_back(self, message):
        """Remove this viewer's last request. Returns what to say."""
        self.tidy()
        own = [r for r in self.open + self._links if r["user_id"] == message["user_id"]]
        if own and all(r.get("paid") for r in own):
            return self.say("paid_stays")
        own = [r for r in own if not r.get("paid")]
        if not own:
            return self.say("none_waiting")
        last = max(own, key=lambda r: r.get("asked", 0))
        if last in self._links:
            self._links.remove(last)
            last["request"].cancel()
            return self.say("removed_link")
        self.remove([last["path"]])
        return self.say("removed", last)

    def when(self, message):
        """When this viewer's first song plays: after the rest of this song, and the ones before theirs."""
        self.tidy()
        waiting, now = self.api.up_next(), self.api.current_song()
        own = {r["path"] for r in self.open if r["user_id"] == message["user_id"]}
        places = [i for i, path in enumerate(waiting) if path in own]
        if places:
            songs = [self.api.song(path) for path in waiting[:places[0] + 1]]
            wait = sum(s["length"] or 0 for s in songs[:-1])
            soon = getattr(self.api, "starting_soon", None)
            if soon is not None:            # (requests wait until the stream starts)
                wait += soon["left"]
            elif now is not None:
                wait += max(0, (now["length"] or 0) - (now["position"] or 0))
            part, number = self.plugin.texts.part, places[0] + 1
            return self.say("when", songs[-1], minutes=max(1, round(wait / 60)), number=number,
                            place=part("place_first" if number == 1 else "place_other", number=number),
                            yours=part("when_yours", numbers=" and ".join(str(i + 1) for i in places[1:6])) if places[1:] else "")
        link = next((l for l in self._links if l["user_id"] == message["user_id"] and l.get("song")), None)
        if link is not None:
            return self.say("downloading", link["song"])
        if now is not None and self.current and self.current["path"] == now["path"] \
                and self.current["user_id"] == message["user_id"]:
            return self.say("playing_now", now)
        return self.say("none_waiting")

    # ------------------------------------------------------------ a request from chat
    def ask_discord(self, text, user_id, name, limits, answer):
        """/request on Discord, with the same rules as !sr except who may (the Discord bot decides that) and the limits, which are
        those of that person's roles on Discord: {"most": songs in Up next at once, "wait": minutes between, "longest": minutes of a
        song; 0 = no limit}. answer(what to say, did it work?, the request or None)."""
        key = "discord:" + str(user_id)
        wait = int(limits.get("wait") or 0) * 60 - (time.time() - self._discord_last.get(key, 0))
        if wait > 0 and self._choice(text.strip(), key)[0] is None:      # (choosing another song of the list isn't a new request)
            answer(f"You can request a song again in {max(1, round(wait / 60))} min.", False, None)
            return
        message = {"user": name, "user_id": key, "roles": set(), "badges": set(), "discord": dict(limits)}

        def told(said, ok):
            if ok:
                self._discord_last[key] = time.time()
            request = next((r for r in reversed(self.open) if r["user_id"] == key), None) if ok else None
            answer(str(said), ok, request)
        self.ask(text, message, told)

    def ask(self, text, message, answer):
        """Look for a song and put it in Up next; then answer(what to say, did it work?)."""
        choice, number = self._choice(text, message["user_id"])
        paid = message.get("paid")
        who = "all" if message.get("bits") else self.plugin.settings["points_who" if paid else "sr_who"]
        if not self.plugin.settings["requests"]:
            answer(self.say("closed"), False)
        elif self.plugin.blocked.refuses_viewer(message["user_id"]):
            answer(self.say("viewer_blocked"), False)
        elif "discord" not in message and not allowed(who, message.get("badges", message["roles"])):
            answer(self.say("not_allowed_points" if paid else "not_allowed", who=SAID[who]), False)
        elif choice is not None:
            answer(*self._choose(choice, number, message))
        elif not search.words(text):
            answer(self.say("how_points") if message.get("paid") else
                   self.say("how", command=self.plugin.command("sr")[1]), False)
        elif (too_many := self._too_many(message)) is not None:
            answer(too_many, False)
        elif _LINK.search(text):
            self._ask_link(text, message, answer)
        elif len(self._queue) >= MOST_WAITING:
            answer(self.say("busy"), False)
        else:
            self._queue.append((text, message, answer))
            self._next()

    def _ask_link(self, text, message, answer):
        """A link to YouTube or Spotify: the YouTube plugin finds the song, and downloads it if it isn't there yet."""
        links = self.plugin.settings["links"]
        ask = self.api.shared("youtube", "ask")        # (None if that plugin is off)
        if links == "off" or ask is None:
            answer(self.say("no_links"), False)
            return
        if len(self._links) >= MOST_LINKS:
            answer(self.say("busy"), False)
            return
        paid = bool(message.get("paid"))
        link = {"user_id": message["user_id"], "paid": paid, "asked": time.time(), "request": None}

        def tell(what, value):
            if link not in self._links:
                return                             # taken back, or refused below
            if what == "found" and self.plugin.blocked.refuses(value):
                self._links.remove(link)
                link["request"].cancel()           # (before it's downloaded)
                answer(self.say("blocked", value), False)
                return
            if what == "found":
                link["new"], link["song"] = value.get("new", False), value
                # (With points there's only one answer: the points are kept or given back then.)
                if not paid and self.plugin.settings["tell_download"]:
                    answer(self.say("downloading", value), True)
                return
            self._links.remove(link)
            song = self.api.song(value) if what == "ready" else None
            if song is not None:
                answer(*self._put(song, message, downloaded=link.get("new", False)))
            else:
                answer(self._why(value, link.get("song")) if what == "failed" else self.say("gone"), False)
        # (through after: not anymore if this plugin has been turned off meanwhile)
        request = ask(text, lambda what, value: self.api.after(0, lambda: tell(what, value)), links == "music",
                      self._longest(message) * 60)
        if request is None:
            answer(self.say("other_link"), False)
        else:
            link["request"] = request
            self._links.append(link)

    def _why(self, why, song=None):
        """What the YouTube plugin said is wrong with a link. song: if it was being downloaded."""
        code = getattr(why, "code", "")
        if code == "too_long":
            return self.say("too_long", {"title": why.title, "artist": why.artist}, minutes=self.plugin.settings["longest"])
        if code and "link_" + code in TEXTS:
            return self.say("link_" + code)
        reason = "" if _PRIVATE.search(why) else why[:200]
        if song is not None:
            return self.say("download_failed", song, reason=reason)
        return self.say("link_failed", reason=reason)

    def _next(self):
        """Searching happens in the background, one at a time."""
        if self._busy or not self._queue:
            return
        self._busy = True
        text, message, answer = self._queue.pop(0)
        index, version = self._index, self._version
        songs = self.api.songs() if index is None else None

        random_of = _RANDOM.match(text)

        def work():
            # ("._name" files are leftovers from a Mac, not songs.)
            made = index or search.Index([s for s in songs if not os.path.basename(s["path"]).startswith("._")])
            if random_of is not None:
                rest = random_of.group(1).strip()[:200]
                if not search.words(rest):
                    return made, ("favourites", made.songs)
                fitting = made.matching(rest)
                if fitting:
                    return made, ("random", fitting)
                # (Nothing of that: maybe it was a song with "random" in its name.)
            return made, made.find(text[:200], self._rank)

        def done(result, error):
            self._busy = False
            if error is not None:
                answer(self.say("went_wrong"), False)
            else:
                if version == self._version:
                    self._index = result[0]
                found = result[1]
                if isinstance(found, tuple):
                    answer(*self._pick_random(found[1] if found[0] == "random" else self._favourites(found[1]), message))
                else:
                    answer(*self._decide(found, message))
            self._next()
        self.api.run_in_background(work, done)

    # ------------------------------------------------------------ !sr random
    def _favourites(self, everything):
        """What !sr random with nothing after it picks from: the playlist the user chose, or else the songs chat
        requested before that were played. Without any of those yet: the whole library."""
        source = self.plugin.settings["random_from"]
        if source:
            paths = self.api.get_playlist(source) or []
        else:
            paths = list(dict.fromkeys(e["path"] for e in self.plugin.history.entries if e.get("state") == PLAYED))
        songs = [s for s in (self.api.song(p) for p in paths) if s is not None]
        return songs if songs or source else everything

    def _pick_random(self, songs, message):
        """One of these songs, at random, of those that can be requested now."""
        waiting, songs = self.api.up_next(), list(songs)
        random.shuffle(songs)
        song = next((s for s in songs if self._refuse(s, message, waiting) is None), None)
        if song is None:
            return self.say("random_none"), False
        return self._put(song, message)

    @staticmethod
    def _free(message):
        """The streamer and the mods have no limits."""
        return bool(message["roles"] & {"broadcaster", "moderator"})

    def _longest(self, message):
        """Minutes a song may last for them; 0: any length."""
        if "discord" in message:
            return int(message["discord"].get("longest") or 0)
        return 0 if self._free(message) else self.plugin.settings["longest"]

    def _too_many(self, message):
        """What to say if this viewer has enough songs waiting, or None. (The user can have made that text empty.)"""
        most = (message["discord"].get("most") or None) if "discord" in message else most_waiting(self.plugin.settings, message["roles"])
        if most is None or message.get("paid"):
            return None
        self.tidy()
        if sum(r["user_id"] == message["user_id"] and not r.get("paid") for r in self.open + self._links) < most:
            return None
        if most == 1:
            return self.say("one_waiting")
        return self.say("more_waiting", number=most)

    def _decide(self, found, message):
        """Put the song in Up next if it's allowed. Returns (what to say, did it work?)."""
        # (What viewers typed isn't repeated: the bot shouldn't say things for them.)
        songs = found.songs or [found.song]
        if songs[0] is None:
            if found.artist:
                return self.say("only_artist", artist=found.artist), False
            return self.say("not_found"), False
        songs = [s for s in songs if not self._too_long(s, message) and not self.plugin.blocked.refuses(s)] or songs[:1]
        self._choices.pop(message["user_id"], None)
        if len(songs) == 1:
            return self._put(songs[0], message)
        too_many = self._too_many(message)         # (they can ask twice in a row)
        if too_many is not None:
            return too_many, False
        pick = self.plugin.settings["pick"]
        said, ok = self._put(songs[0], message) if pick else (None, False)
        now = time.monotonic()
        self._choices = {user: c for user, c in self._choices.items() if now - c["time"] < CHOOSE_FOR}
        self._choices[message["user_id"]] = {"songs": songs, "path": songs[0]["path"] if ok else None, "time": now,
                                             "used": False}
        if "discord" in message:           # (Discord shows the other songs as buttons: discord_choices)
            return (said, ok) if pick else (Said.made("Which one?", "which_song"), False)
        choices = self._offer(songs, pick)
        if not pick:
            return self.say("which_song", choices=choices), False
        return said.then(self.plugin.texts.part("other_songs", choices=choices, user=message["user"])), ok

    def _rank(self, song):
        """The streamer's favourites first, then what they play the most. (And what's blocked at the end.)"""
        return self.plugin.blocked.refuses(song), not self.api.is_favourite(song["path"]), -self.api.plays(song["path"])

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
        return ", ".join(self.plugin.texts.part("choice", command=f"{command}{i}", song=n)
                         for i, n in enumerate(names, 1) if i > 1 or not pick)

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
            return self.say("gone"), False
        self.tidy()
        old = next((r for r in self.open if r["path"] == choice["path"] and r["user_id"] == message["user_id"]), None)
        if old is None:                            # nothing was added yet, or it has played already
            said, ok = self._put(song, message)
            if ok:
                choice["path"] = song["path"]
            return said, ok
        waiting = self.api.up_next()
        problem = self._refuse(song, message, waiting)
        if problem is not None:
            return problem, False
        place = waiting.index(old["path"])
        self.open.remove(old)
        self.api.remove_from_up_next([old["path"]])
        self.api.add_to_up_next([song["path"]], place)
        self.open.append({**old, "path": song["path"], "title": song["title"], "artist": song["artist"], "downloaded": False})
        self.plugin.history.asked(self.open[-1])
        choice["path"] = song["path"]
        self.tidy()
        self._changed()
        # (if this was with channel points again, they get those back: it's no new request)
        return self._placed("changed", song), not message.get("paid")

    def _placed(self, key, song):
        """What to say about a song that has its place in the queue now."""
        number = self.api.up_next().index(song["path"]) + 1
        place = self.plugin.texts.part("place_first" if number == 1 else "place_other", number=number)
        return self.say(key, song, place=place, number=number)

    def _too_long(self, song, message):
        longest = self._longest(message)
        return bool(longest and song["length"] > longest * 60)

    def _refuse(self, song, message, waiting):
        """What to say if this song can't be added, or None."""
        if song["path"] in waiting:
            return self.say("in_queue", song, number=waiting.index(song["path"]) + 1)
        current = self.api.current_song()
        if current is not None and current["path"] == song["path"]:
            return self.say("playing_now", song)
        if self.plugin.blocked.refuses(song):
            return self.say("blocked", song)
        minutes = 0 if self._free(message) else self.plugin.played.wait(song)
        if minutes:
            return self.say("played_lately", song, minutes=minutes)
        if self._too_long(song, message):
            return self.say("too_long", song, minutes=self._longest(message))
        return None

    def _put(self, song, message, downloaded=False):
        """Put this song in Up next, if it's allowed. downloaded: only for this request. Returns (what to say, did it work?)."""
        if self.plugin.blocked.refuses_viewer(message["user_id"]):     # (during a search or a download)
            return self.say("viewer_blocked"), False
        too_many = self._too_many(message)
        if too_many is not None:
            return too_many, False
        self.tidy()
        waiting = self.api.up_next()
        paid = bool(message.get("paid"))
        listed = next((r for r in self.open if r["path"] == song["path"]), None)
        moves = paid and song["path"] in waiting[1:] and not (listed and listed.get("paid"))     # to the front
        problem = self._refuse(song, message, [] if moves else waiting)
        if problem is not None:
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
            return self.say("gone"), False
        if listed is not None:                     # it waited already, and moves up
            self.open.remove(listed)
        self.open.append({**listed, "paid": True, "bits": bool(message.get("bits"))} if listed is not None else {"path": song["path"], "title": song["title"], "artist": song["artist"],
                          "user": message["user"], "user_id": message["user_id"], "time": time.strftime("%H:%M"),
                          "asked": time.time(), "paid": paid, "bits": bool(message.get("bits")), "downloaded": downloaded})
        self.plugin.history.asked(self.open[-1])
        self.tidy()
        self._changed()
        self.pictures.get(message["user_id"])      # so it's there when the song starts
        return self._placed("added" if listed is None else "moved", song), True
