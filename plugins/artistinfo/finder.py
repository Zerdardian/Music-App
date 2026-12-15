"""Looking up an artist online: pictures at Deezer and Wikipedia (no account needed), and a text about them at
Last.fm (with the user's own API key). Only the artist's name is sent. Everything here runs on threads of its
own."""

import html
import io
import json
import queue
import re
import threading
import urllib.request
from urllib.parse import quote

from PIL import Image

HEADERS = {"User-Agent": "MusicPlayer/1.0"}
BIGGEST = 20 * 1024 * 1024      # bytes, of a picture
MOST = 3                        # pictures from one place
WORKERS = 4                     # pictures loaded at the same time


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


def words(text):
    return set(re.findall(r"\w+", text.casefold()))


def alike(wanted, found):
    """Is this the name that was searched for? (All its words, and not much more.)"""
    a, b = words(wanted), words(found)
    return bool(a) and a <= b and len(b - a) <= 1


def _deezer(name):
    found = json.loads(_get(f"https://api.deezer.com/search/artist?limit=10&q={quote(name)}"))
    result = []
    for artist in found.get("data", []):
        link = artist.get("picture_xl") or ""
        # (without a picture, Deezer gives a grey one: its link has no picture id in it)
        if alike(name, artist.get("name", "")) and link and "/artist//" not in link:
            result.append({"name": artist["name"], "link": link})
    return result[:MOST]


def _wikipedia(name):
    found = json.loads(_get("https://en.wikipedia.org/w/api.php?action=query&format=json&generator=search"
                            f"&gsrlimit=5&prop=pageimages|description&piprop=thumbnail&pithumbsize=800"
                            f"&gsrsearch={quote(name)}"))
    pages = sorted(found.get("query", {}).get("pages", {}).values(), key=lambda p: p.get("index", 99))
    result = []
    for page in pages:
        link = (page.get("thumbnail") or {}).get("source", "")
        # (a drawing, such as a logo, comes as .svg.png: that's not a picture of them)
        if link and alike(name, re.sub(r"\(.*?\)", "", page.get("title", ""))) \
                and link.split("?")[0].lower().endswith((".jpg", ".jpeg", ".png")) and ".svg" not in link.lower():
            result.append({"name": page["title"], "about": page.get("description", ""), "link": link})
    return result[:MOST]


PICTURE_SOURCES = {"Deezer": _deezer, "Wikipedia": _wikipedia}


def clean_bio(text):
    """Last.fm's text without the links and the licence line at the end."""
    text = re.split(r'<a href="https?://www\.last\.fm', text, maxsplit=1)[0]
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    text = re.sub(r"User-contributed text is available under the Creative Commons.*$", "", text, flags=re.S)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def last_fm(name, key):
    """The text about an artist at Last.fm, or "" if they have none. Raises with a message the user can read."""
    answer = json.loads(_get("https://ws.audioscrobbler.com/2.0/?method=artist.getinfo&format=json&autocorrect=1"
                             f"&artist={quote(name)}&api_key={quote(key)}", limit=2_000_000))
    if "error" in answer:
        if answer["error"] in (10, 26):
            raise ValueError("the Last.fm key isn't right (Settings › Plugins › Artist info)")
        if answer["error"] == 6:
            return ""                   # they don't know the artist
        raise ValueError(answer.get("message") or f"error {answer['error']}")
    bio = (answer.get("artist") or {}).get("bio") or {}
    return clean_bio(bio.get("content") or bio.get("summary") or "")


class Search:
    """Puts what it finds in `results`: ("picture", {"name", "link", "from", "picture"}), ("about", text),
    ("problem", text), and ("done", None) at the end. key: a Last.fm API key, or "" (then no text)."""

    def __init__(self, name, key=""):
        self.name, self.key = name, key.strip()
        self.results = queue.Queue()
        self.stopped = False
        self._work = queue.Queue()
        self._lock = threading.Lock()
        self._left = len(PICTURE_SOURCES) + (1 if self.key else 0)
        self._busy = WORKERS
        for source, ask in PICTURE_SOURCES.items():
            threading.Thread(target=self._ask, args=(source, ask), daemon=True).start()
        if self.key:
            threading.Thread(target=self._text, daemon=True).start()
        for _ in range(WORKERS):
            threading.Thread(target=self._load, daemon=True).start()

    def stop(self):
        self.stopped = True

    def _finished_one(self):
        with self._lock:
            self._left -= 1
            if self._left == 0:
                for _ in range(WORKERS):
                    self._work.put(None)

    def _ask(self, source, ask):
        try:
            for found in ask(self.name):
                if not self.stopped:
                    self._work.put({**found, "from": source})
        except Exception as exc:        # no connection, or an answer that can't be read
            self.results.put(("problem", f"{source}: {exc}"))
        self._finished_one()

    def _text(self):
        try:
            text = last_fm(self.name, self.key)
            if not self.stopped:
                self.results.put(("about", text))
        except Exception as exc:
            self.results.put(("problem", f"Last.fm: {exc}"))
        self._finished_one()

    def _load(self):
        while (found := self._work.get()) is not None:
            if self.stopped:
                continue
            try:
                found["picture"] = load_picture(found["link"])
                self.results.put(("picture", found))
            except Exception:
                pass                    # a picture that can't be loaded is left out
        with self._lock:
            self._busy -= 1
            if self._busy == 0:
                self.results.put(("done", None))
