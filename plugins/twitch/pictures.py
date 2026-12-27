"""The profile pictures of viewers who request songs, for the OBS overlay.

They're looked up at Twitch in the background, and only kept while the plugin is on.
"""

import http.client
import io
import urllib.request

from PIL import Image

from .account import LoginNeeded, Offline, TwitchError

SIZE = 160               # pixels
MOST = 100               # pictures kept
TOO_BIG = 5_000_000      # bytes


class Pictures:
    def __init__(self, plugin, found):
        """found(): called when there's a new picture."""
        self.plugin = plugin
        self._found = found
        self._pictures = {}      # user id -> PNG bytes
        self._asking = set()

    def get(self, user_id):
        """The picture, or None. If it isn't here yet, it's looked up, and found() is called later."""
        if user_id in self._pictures:
            return self._pictures[user_id]
        if not str(user_id).isdigit():          # (a request from Discord: no Twitch picture)
            return None
        if user_id not in self._asking and self.plugin.account.ready:
            self._asking.add(user_id)

            def done(picture, error):
                self._asking.discard(user_id)
                if picture:
                    while len(self._pictures) >= MOST:
                        del self._pictures[next(iter(self._pictures))]
                    self._pictures[user_id] = picture
                    self._found()
            self.plugin.api.run_in_background(lambda: self._look_up(user_id), done)
        return None

    def _look_up(self, user_id):
        """Without a picture the overlay just shows the name, so problems aren't a big deal."""
        try:
            users = self.plugin.account.api("GET", "users", {"id": user_id})["data"]
            link = users[0].get("profile_image_url") if users else ""
            if not link:
                return None
            with urllib.request.urlopen(link, timeout=15) as answer:
                data = answer.read(TOO_BIG + 1)
            if len(data) > TOO_BIG:
                return None
            image = Image.open(io.BytesIO(data)).convert("RGBA")
            image.thumbnail((SIZE, SIZE))
            file = io.BytesIO()
            image.save(file, "PNG")
            return file.getvalue()
        except (Offline, TwitchError, LoginNeeded, OSError, ValueError, KeyError, http.client.HTTPException,
                Image.DecompressionBombError) as exc:
            self.plugin.api.log(f"no profile picture: {exc!r}")
            return None
