"""Every song that was requested: by whom, when, and what happened to it. Only in a file on this computer."""

import json
import os
import time
from datetime import date, timedelta

MOST = 3000              # requests that are kept
WAITING, PLAYED, SKIPPED, REMOVED = "waiting", "played", "skipped", "removed"


def day_name(day):
    today = date.today()
    if day == today:
        return "Today"
    if day == today - timedelta(days=1):
        return "Yesterday"
    return f"{day:%a} {day.day} {day:%b}" + ("" if day.year == today.year else f" {day.year}")


def result(entry):
    """What happened to it, for in the list."""
    state, heard = entry.get("state"), entry.get("heard")
    if state == SKIPPED and isinstance(heard, (int, float)):
        return f"Skipped after {int(heard) // 60}:{int(heard) % 60:02}"
    return {WAITING: "Waiting", PLAYED: "Played", SKIPPED: "Skipped", REMOVED: "Taken out"}.get(state, "")


class History:
    """A request is known by when it was asked (in seconds): that's in the request itself too, see requests.py."""

    def __init__(self, plugin):
        self.plugin, self.api = plugin, plugin.api
        self._path = os.path.join(self.api.data_dir, "history.json")
        self.entries = []        # dicts: asked, path, title, artist, user, user_id, paid, state, heard; the newest last
        try:
            with open(self._path, encoding="utf-8") as f:
                self.entries = [e for e in json.load(f) if isinstance(e["asked"], (int, float)) and all(
                    isinstance(e[k], str) for k in ("path", "title", "artist", "user"))]
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError) as exc:
            self.api.log(f"can't read the request history: {exc!r}")
            try:                            # (kept, in case it can be saved by hand)
                os.replace(self._path, self._path + ".broken")
            except OSError:
                pass
        self.api.on("song_skipped", self._skipped)
        try:
            self.api.on("songs_moved", self._moved)        # (player 1.19.12 or newer)
        except ValueError:
            pass
        self._paths = None       # the songs ever requested (for smart playlists), made when asked for

    def _moved(self, moved):
        """Files got another name: the history keeps up."""
        changed = False
        for entry in self.entries:
            if entry["path"] in moved:
                entry["path"] = moved[entry["path"]]
                changed = True
        if changed:
            self._changed()

    def _find(self, request):
        asked = request.get("asked")
        return next((e for e in reversed(self.entries) if e["asked"] == asked), None) if asked else None

    def _changed(self):
        self._paths = None
        try:
            os.makedirs(self.api.data_dir, exist_ok=True)
            with open(self._path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(self.entries, f, ensure_ascii=False, separators=(",", ":"))
            os.replace(self._path + ".tmp", self._path)
        except OSError as exc:
            self.api.log(f"can't save the request history: {exc!r}")
        if self.plugin.window is not None:
            self.plugin.window.refresh_history()

    # ------------------------------------------------------------ what happens to a request
    def asked(self, request):
        """It's in Up next now; or it was already, and it's another song now or paid for."""
        entry = self._find(request)
        if entry is None:
            entry = {"asked": request["asked"], "state": WAITING}
            self.entries = [*self.entries[1 - MOST:], entry]
        entry.update({k: request[k] for k in ("path", "title", "artist", "user", "user_id")}, paid=bool(request.get("paid")))
        self._changed()

    def happened(self, request, state, heard=None):
        entry = self._find(request)
        if entry is not None:
            entry["state"] = state
            if heard is not None:
                entry["heard"] = round(heard, 1)
            self._changed()

    def _skipped(self, song):
        request = self.plugin.requests.current
        if request is not None and request["path"] == song["path"]:
            self.happened(request, SKIPPED, song["heard"])

    def clear(self):
        """Forget everything, except what's still waiting."""
        self.entries = [e for e in self.entries if e.get("state") == WAITING]
        self._changed()

    def requested(self, path):
        """Was this song ever requested (as far as the history goes)? For the rule of smart playlists."""
        if self._paths is None:
            self._paths = {e["path"] for e in self.entries}
        return path in self._paths

    # ------------------------------------------------------------ to show
    def days(self, text=""):
        """[(date, its requests)], the newest first. text: only what has these words in it."""
        words, found = text.casefold().split(), {}
        for entry in reversed(self.entries):
            about = f"{entry['title']} {entry['artist']} {entry['user']}".casefold()
            if all(w in about for w in words):
                found.setdefault(date(*time.localtime(entry["asked"])[:3]), []).append(entry)
        return list(found.items())
