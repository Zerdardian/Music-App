"""The Song requests dock inside OBS (the OBS overlay's /dock/requests, in OBS's Docks › Custom Browser Docks).

The page asks the player's remote control (as the Stream Deck does) and the player hands these over (see api.add_remote):
  read(params)     dock=requests: whether requests are open, the song that plays now if it was requested, and the requests
                   that wait (in the order of Up next): {id, title, artist, user, how (command, points or bits), blocked (the
                   viewer is)}. v: the version the dock has; the same: only {"same": True}.
  act(params)      dock=requests, do=open (on: 1 or 0), play (id: now), remove (id), blocksong (id: the song can't be requested
                   any more, and it's taken out), blockviewer (id: its viewer can't request songs any more, and their songs
                   are taken out).
"""

import json
import time
import zlib

from .blocked import about_song

TOLD_FOR = 6                    # seconds that what happened stays in the dock


def song_id(path):
    """Stays the same while the song waits (as the player's own up-next ids)."""
    return f"{zlib.crc32(path.encode('utf-8', 'surrogateescape')):08x}"


class RequestDock:
    def __init__(self, plugin):
        self.plugin, self.api = plugin, plugin.api
        self._told = ("", 0.0)

    def _tell(self, text):
        self._told = (text or "", time.time())

    @staticmethod
    def _how(request):
        return "bits" if request.get("bits") else "points" if request.get("paid") else "command"

    def _row(self, request):
        song = self.api.song(request["path"]) or {}
        return {"id": song_id(request["path"]), "title": song.get("title") or request.get("title", ""),
                "artist": song.get("artist") or request.get("artist", ""), "user": request["user"], "how": self._how(request),
                "blocked": self.plugin.blocked.refuses_viewer(request["user_id"])}

    def read(self, params):
        if params.get("dock") != "requests":
            return {"ok": False, "error": "dock=requests"}
        plugin, requests = self.plugin, self.plugin.requests
        requests.tidy()
        told, at = self._told
        now = requests.current
        found = {"open": bool(plugin.settings["requests"]), "connected": plugin.state == "connected",
                 "now": {"title": now.get("title", ""), "user": now["user"], "how": self._how(now)} if now else None,
                 "waiting": [self._row(request) for request in requests.open],
                 "told": told if time.time() - at < TOLD_FOR else ""}
        version = f"{zlib.crc32(json.dumps(found, sort_keys=True).encode()):08x}"
        if params.get("v") == version:
            return {"same": True, "v": version}
        return {**found, "v": version}

    def act(self, params):
        if params.get("dock") != "requests":
            return {"ok": False, "error": "dock=requests"}
        plugin, requests, do = self.plugin, self.plugin.requests, params.get("do") or ""
        if do == "open":
            on = str(params.get("on")) in ("1", "true")
            plugin.take_requests(on)
            self._tell("Song requests are open." if on else "Song requests are closed.")
            return {"ok": True}
        requests.tidy()
        request = next((r for r in requests.open if song_id(r["path"]) == str(params.get("id") or "")), None)
        if request is None:
            return {"ok": False, "error": "That request isn't waiting any more."}
        title = (self.api.song(request["path"]) or request).get("title", "")
        if do == "play":
            if not hasattr(self.api, "play_up_next"):
                return {"ok": False, "error": "This needs Music Player 1.27.0."}
            if not self.api.play_up_next(request["path"]):
                return {"ok": False, "error": "It can't be played now."}
            self._tell(f"Plays now: {title} (for {request['user']}).")
        elif do == "remove":
            requests.remove([request["path"]])
            self._tell(f"Taken out: {title}.")
        elif do == "blocksong":
            song = self.api.song(request["path"])
            if song is None:
                return {"ok": False, "error": "That song isn't in the library."}
            plugin.blocked.change([about_song(song)], True)
            requests.remove([request["path"]])
            self._tell(f"Viewers can't request “{title}” now.")
        elif do == "blockviewer":
            plugin.blocked.change_viewer(request["user_id"], request["user"], True)
            requests.remove([r["path"] for r in requests.open if r["user_id"] == request["user_id"]])
            self._tell(f"{request['user']} can't request songs now.")
        else:
            return {"ok": False, "error": "do: open, play, remove, blocksong, blockviewer"}
        return {"ok": True}
