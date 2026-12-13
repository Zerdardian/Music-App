"""Looking for covers online, at MusicBrainz (with the Cover Art Archive), Deezer and Apple Music. Only the
text that's searched for is sent. Everything here runs on threads of its own."""

import io
import json
import queue
import re
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import quote

from PIL import Image

HEADERS = {"User-Agent": "MusicPlayer/1.0"}
MOST = 10                       # covers from one place
ENOUGH = 3                      # with fewer, the shorter text is tried too
BIGGEST = 20 * 1024 * 1024      # bytes, of a picture
WORKERS = 5                     # pictures loaded at the same time
SMALL = 250                     # pixels, about, of the pictures to choose from
_musicbrainz = threading.Lock()
_last = [0.0]


def _get(url, limit=BIGGEST):
    if not url.startswith("https://"):
        raise ValueError("not a safe link")
    with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=20) as answer:
        data = answer.read(limit + 1)
    if len(data) > limit:
        raise ValueError("too big")
    return data


def load_picture(url):
    image = Image.open(io.BytesIO(_get(url)))
    if image.width * image.height > 60_000_000 or min(image.size) < 60:
        raise ValueError("not a useful size")
    image.load()
    return image.convert("RGB")


def _deezer(text):
    found = json.loads(_get(f"https://api.deezer.com/search/album?limit={MOST}&q={quote(text)}"))
    return [{"title": a["title"], "artist": a["artist"]["name"], "small": a["cover_medium"],
             "large": [a["cover_xl"]]} for a in found.get("data", []) if a.get("cover_medium") and a.get("cover_xl")]


def _apple(text):
    found = json.loads(_get(f"https://itunes.apple.com/search?entity=album&limit={MOST}&term={quote(text)}"))
    result = []
    for a in found.get("results", []):
        link = a.get("artworkUrl100") or ""
        if link.endswith("/100x100bb.jpg"):
            size = lambda n: link.replace("/100x100bb.jpg", f"/{n}x{n}bb.jpg")
            result.append({"title": a.get("collectionName", ""), "artist": a.get("artistName", ""),
                           "small": size(SMALL), "large": [size(1000), size(600)]})
    return result


def _music_brainz(text):
    words = " ".join(re.sub(r'[^\w\s]', " ", text).split())
    link = f"https://musicbrainz.org/ws/2/release-group?fmt=json&limit={MOST}&query={quote(words)}"
    with _musicbrainz:                  # (one question a second is what they ask for)
        for attempt in range(5):
            time.sleep(max(0.0, _last[0] + 1.2 - time.monotonic()))
            _last[0] = time.monotonic()
            try:
                found = json.loads(_get(link))
                break
            except urllib.error.HTTPError as exc:
                if exc.code not in (429, 503) or attempt == 4:
                    raise               # (503: they're busy, which happens a lot)
    result = []
    for a in found.get("release-groups", []):
        place = f"https://coverartarchive.org/release-group/{a['id']}/front"
        result.append({"title": a["title"], "artist": "".join(
            c.get("name", "") + c.get("joinphrase", "") for c in a.get("artist-credit", [])),
            "small": f"{place}-250", "large": [f"{place}-1200", f"{place}-500"]})
    return result


SOURCES = {"MusicBrainz": _music_brainz, "Deezer": _deezer, "Apple Music": _apple}


def likeness(text, cover):
    """How much a cover looks like what was searched for, from its words (0 to 1)."""
    words = lambda t: set(re.findall(r"\w+", t.casefold()))
    wanted, title = words(text), words(cover["title"])
    if not wanted or not title:
        return 0
    both = title | words(cover["artist"])
    return 0.6 * len(wanted & both) / len(wanted) + 0.4 * len(title & wanted) / len(title)


class Search:
    """Puts what it finds in `results`: ("cover", cover with "picture", "from" and "score"),
    ("problem", name of the place), and ("done", None) at the end."""

    def __init__(self, text, shorter=""):
        """shorter: what to try as well where `text` finds little."""
        self.text = text
        self.texts = list(dict.fromkeys(t for t in (text, shorter) if t))
        self.results = queue.Queue()
        self.stopped = False
        self._work = queue.Queue()      # covers to load, None: a place is done
        self._left = len(SOURCES)
        self._lock = threading.Lock()
        self._busy = WORKERS
        for name, ask in SOURCES.items():
            threading.Thread(target=self._ask, args=(name, ask), daemon=True).start()
        for _ in range(WORKERS):
            threading.Thread(target=self._load, daemon=True).start()

    def stop(self):
        self.stopped = True

    def _ask(self, name, ask):
        try:
            found = {}
            for text in self.texts:
                if len(found) < ENOUGH and not self.stopped:
                    for cover in ask(text):
                        if cover["small"] not in found:
                            found[cover["small"]] = cover
                            self._work.put({**cover, "from": name, "score": likeness(self.text, cover)})
        except Exception as exc:        # no connection, or an answer that can't be read
            self.results.put(("problem", f"{name}: {exc}"))
        with self._lock:
            self._left -= 1
            if self._left == 0:
                for _ in range(WORKERS):
                    self._work.put(None)

    def _load(self):
        while (cover := self._work.get()) is not None:
            if self.stopped:
                continue
            try:
                cover["picture"] = load_picture(cover["small"])
                self.results.put(("cover", cover))
            except Exception:
                pass                    # it has no cover there: that's normal
        with self._lock:
            self._busy -= 1
            if self._busy == 0:
                self.results.put(("done", None))


def load_large(cover):
    for link in cover["large"]:
        try:
            return load_picture(link)
        except Exception as exc:
            error = exc
    raise error
