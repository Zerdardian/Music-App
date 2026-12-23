"""Riot's pictures for the League source (league.py): nothing of Riot's is in the plugin, it's fetched once and kept on this PC.

- The emblems of the ranks: from Riot's developer site, in a zip of 64 MB that's mostly other pictures. Only the ten emblems are read
  from it (about 8 MB, with ranges of bytes), made small, and kept in <data>/league/emblem-<tier>.png. If that fails, the source shows
  our own emblems (in league.html).
- The newest version of Data Dragon, for the pictures of champions and profile icons: the page of the source loads those itself.
"""

import io
import json
import os
import threading
import time
import urllib.request
import zipfile

from PIL import Image

EMBLEMS = "https://static.developer.riotgames.com/docs/lol/ranked-emblems-latest.zip"
VERSIONS = "https://ddragon.leagueoflegends.com/api/versions.json"
TIERS = ("iron", "bronze", "silver", "gold", "platinum", "emerald", "diamond", "master", "grandmaster", "challenger")
SIZE = 320                      # pixels: the longest side of a kept emblem
MOST = 4 * 1024 * 1024          # bytes of one emblem in the zip
MOST_ZIP = 200 * 1024 * 1024
BLOCK = 256 * 1024              # bytes asked at once
AGAIN = 3600                    # seconds before trying again after it failed
VERSION_FRESH = 24 * 3600
TIMEOUT = 20
AGENT = "MusicPlayer-OBS"


class _Remote(io.RawIOBase):
    """A file on a server, read in parts (the server has to answer a range of bytes with 206)."""

    def __init__(self, url):
        self.url, self.at, self._block = url, 0, (-1, b"")
        status, data, total = self._get(0, 0)
        if status != 206 or not total or total > MOST_ZIP:
            raise OSError("the server doesn't give parts of the file")
        self.size = total

    def _get(self, start, end):
        request = urllib.request.Request(self.url, headers={"User-Agent": AGENT, "Range": f"bytes={start}-{end}"})
        with urllib.request.urlopen(request, timeout=TIMEOUT) as answer:
            data = answer.read(end - start + 1)
            total = answer.headers.get("Content-Range", "").rpartition("/")[2]
            return answer.status, data, int(total) if total.isdecimal() else 0

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.at

    def seek(self, offset, whence=0):
        self.at = max(0, offset if whence == 0 else self.at + offset if whence == 1 else self.size + offset)
        return self.at

    def read(self, n=-1):
        end = self.size if n is None or n < 0 else min(self.size, self.at + n)
        parts = []
        while self.at < end:
            start = self.at - self.at % BLOCK
            if self._block[0] != start:
                status, data, _ = self._get(start, min(self.size, start + BLOCK) - 1)
                if status != 206:
                    raise OSError("the server doesn't give parts of the file")
                self._block = (start, data)
            piece = self._block[1][self.at - start:end - start]
            if not piece:
                raise OSError("the file ended too soon")
            parts.append(piece)
            self.at += len(piece)
        return b"".join(parts)

    def readinto(self, buffer):
        data = self.read(len(buffer))
        buffer[:len(data)] = data
        return len(data)


def _small(data):
    """The PNG of an emblem, cut to what's in it and made small."""
    with Image.open(io.BytesIO(data)) as picture:
        if picture.width * picture.height > 4000 * 4000:
            raise ValueError("too big")
        picture = picture.convert("RGBA")
    box = picture.getchannel("A").getbbox()
    if box:
        picture = picture.crop(box)
    picture.thumbnail((SIZE, SIZE), Image.LANCZOS)
    out = io.BytesIO()
    picture.save(out, "PNG", optimize=True)
    return out.getvalue()


class RiotPictures:
    def __init__(self, api, changed):
        """changed(): there's something new for the source."""
        self.api, self.changed = api, changed
        self.folder = os.path.join(api.data_dir, "league")
        self.status = ""                # "", "getting", "ready" or "failed"
        self._failed_at = -1e9
        self._version = ("", 0.0)       # (version, time.time() it was asked)
        self._asking_version = False
        self._lock = threading.Lock()
        if self._have():
            self.status = "ready"
        try:
            with open(os.path.join(self.folder, "version.json"), encoding="utf-8") as f:
                found = json.load(f)
            self._version = (str(found["version"])[:20], float(found["at"]))
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def path(self, tier):
        return os.path.join(self.folder, f"emblem-{tier}.png")

    def _have(self):
        return all(os.path.isfile(self.path(tier)) for tier in TIERS)

    def emblem(self, tier):
        """(For the server's threads.) The PNG bytes, or None."""
        if tier not in TIERS:
            return None
        try:
            with open(self.path(tier), "rb") as f:
                return f.read()
        except OSError:
            return None

    @property
    def version(self):
        """Of Data Dragon, "" while it isn't known."""
        return self._version[0]

    def want(self, emblems=True):
        """(Now and then, while the source is used.) Get what isn't there yet."""
        if time.time() - self._version[1] > VERSION_FRESH and not self._asking_version:
            self._asking_version = True
            self.api.run_in_background(self._ask_version, self._got_version)
        if emblems and self.status not in ("ready", "getting") and time.monotonic() - self._failed_at > AGAIN:
            self.status = "getting"
            self.api.run_in_background(self._get_emblems, self._got_emblems)
            self.changed()

    def _ask_version(self):
        request = urllib.request.Request(VERSIONS, headers={"User-Agent": AGENT})
        with urllib.request.urlopen(request, timeout=TIMEOUT) as answer:
            newest = json.loads(answer.read(200_000))[0]
        if not isinstance(newest, str) or not newest.replace(".", "").isdecimal():
            raise ValueError("not a version")
        return newest

    def _got_version(self, version, error):
        self._asking_version = False
        if error is not None:
            self._version = (self._version[0], time.time() - VERSION_FRESH + AGAIN)       # (again in an hour)
            return
        self._version = (version, time.time())
        try:
            os.makedirs(self.folder, exist_ok=True)
            with open(os.path.join(self.folder, "version.json"), "w", encoding="utf-8") as f:
                json.dump({"version": version, "at": self._version[1]}, f)
        except OSError:
            pass
        self.changed()

    def _get_emblems(self):
        with self._lock:
            found = {}
            with zipfile.ZipFile(_Remote(EMBLEMS)) as z:
                names = {os.path.basename(one.filename).casefold(): one for one in z.infolist()}
                for tier in TIERS:
                    one = names.get(f"rank={tier}.png")
                    if one is None or one.file_size > MOST:
                        raise OSError(f"no emblem for {tier}")
                    found[tier] = _small(z.read(one))
            os.makedirs(self.folder, exist_ok=True)
            for tier, png in found.items():
                with open(self.path(tier) + ".new", "wb") as f:
                    f.write(png)
                os.replace(self.path(tier) + ".new", self.path(tier))

    def _got_emblems(self, result, error):
        if error is not None:
            self.api.log(f"League: Riot's emblems couldn't be downloaded ({error!r}); our own are shown")
            self.status, self._failed_at = "failed", time.monotonic()
        else:
            self.status = "ready"
        self.changed()
