"""The small web server OBS gets the overlay from. Only this PC can reach it, and it only
gives things: the page, the song that's playing, its cover, and who requested it."""

import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from . import links

_versions = {}                  # a page's file -> (when it was looked at, its version)


def version(file):
    """The version of a page's file (when it was changed), looked at once a minute at most."""
    now = time.monotonic()
    known = _versions.get(file)
    if known is None or now - known[0] > 60:
        try:
            known = _versions[file] = (now, int(os.path.getmtime(os.path.join(HERE, file))))
        except OSError:
            known = (now, 0)
    return known[1]

HERE = os.path.dirname(os.path.abspath(__file__))
PAGES = {"": "overlay.html", "countdown": "countdown.html", "big": "big.html",         # address -> file
         "queue": "queue.html", "alert": "alert.html", "events": "alert.html", "leaguealerts": "alert.html",      # (events: the alerts of Stream helper)
         "eventlist": "queue.html",                         # (its list, at /events/list)
         "chat": "chat.html", "chatone": "chat.html",       # (the last one is at /chat/one)
         "poll": "poll.html", "wall": "wall.html", "league": "league.html",
         "credits": "credits.html"}         # (the emote wall, at /chat/wall)
NAMES = {"/events/list": "/eventlist", "/league/alerts": "/leaguealerts", "/chat/one": "/chatone", "/chat/wall": "/wall"}
FONTS = {"PixelifySans.ttf": "font/ttf"}        # (in fonts: free ones that go with a look)
SHARED = {"/shared.css": "text/css; charset=utf-8", "/shared.js": "text/javascript; charset=utf-8"}      # (what several pages have)
LOCAL = {"127.0.0.1", "localhost"}


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False      # on Windows, True would let two programs share the port

    def handle_error(self, request, client_address):
        pass                         # OBS hung up before the answer was sent


class Server:
    def __init__(self):
        # For each page, what it asks for twice a second, and its CSS (the chosen style and the user's own).
        # They're replaced as a whole by the app's thread.
        self.states = {page: {} for page in PAGES}
        self.styles = {page: "" for page in PAGES}
        self.emblem = None           # a function: tier -> the PNG of Riot's emblem, or None (see riotpics.py)
        self.style_for = None        # a function: (page, the name of a style in a link) -> its CSS, or None
        self.cover = (0, None)       # (song number, PNG bytes or None)
        self.covers = {}             # of the songs in the queue: number -> JPEG bytes
        self.picture = None          # of who requested the song: PNG bytes or None
        self.pictures = {"alert": (0, None), "events": (0, None), "leaguealerts": (0, None)}  # of an alert: (its number, (bytes, its kind) or None)
        self.asked = {}              # page -> when OBS last asked for it (a preview doesn't count)
        self._server = None

    @property
    def running(self):
        return self._server is not None

    def start(self, port):
        """Returns True, or False if another program uses the port."""
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def answer(self, status, body=b"", kind="text/plain"):
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                # (Another name in Host means that a website is trying to get in.)
                if (self.headers.get("Host") or "").rsplit(":", 1)[0] not in LOCAL:
                    return self.answer(403)
                path, asked = urlparse(self.path).path, links.read(urlparse(self.path).query)
                for name, page in NAMES.items():
                    if path.rstrip("/") == name or path.startswith(name + "/"):
                        path = page + path[len(name):]
                if path == "/cover":
                    png = owner.cover[1]
                    return self.answer(200, png, "image/png") if png else self.answer(404)
                if path == "/requester":
                    png = owner.picture
                    return self.answer(200, png, "image/png") if png else self.answer(404)
                if path.startswith("/queue/cover/"):
                    number = path.rpartition("/")[2]
                    cover = owner.covers.get(int(number)) if number.isdecimal() and len(number) < 20 else None
                    return self.answer(200, cover, "image/jpeg") if cover else self.answer(404)
                if path in SHARED:
                    with open(os.path.join(HERE, path[1:]), "rb") as f:
                        return self.answer(200, f.read(), SHARED[path])
                if path.startswith("/fonts/") and path[7:] in FONTS:
                    with open(os.path.join(HERE, "fonts", path[7:]), "rb") as f:
                        return self.answer(200, f.read(), FONTS[path[7:]])
                if path.startswith("/league/emblem/"):
                    png = owner.emblem(path.rpartition("/")[2]) if owner.emblem is not None else None
                    return self.answer(200, png, "image/png") if png else self.answer(404)
                if path.startswith(("/alert/picture/", "/events/picture/", "/leaguealerts/picture/")):
                    number, picture = owner.pictures[path.split("/")[1]]
                    return self.answer(200, *picture) if picture and path.endswith(f"/{number}") else self.answer(404)
                page, _, what = path.strip("/").rpartition("/")
                if what in PAGES:           # ("/countdown" is a page, "/countdown/state" belongs to it)
                    page, what = what, ""
                if page in PAGES and not what:
                    with open(os.path.join(HERE, PAGES[page]), "rb") as f:
                        return self.answer(200, f.read(), "text/html; charset=utf-8")
                if page in PAGES and what == "state":
                    if "preview" not in urlparse(self.path).query:
                        owner.asked[page] = time.monotonic()
                    state = owner.states[page]
                    state = links.look(page, state, asked) if asked else state
                    if isinstance(state, dict):         # (the page's own version: a page that's older reloads, see wall.html)
                        state = {**state, "v": version(PAGES[page])}
                    return self.answer(200, json.dumps(state).encode(), "application/json")
                if page in PAGES and what == "style":
                    css = owner.style_for(page, asked["style"]) if asked.get("style") and owner.style_for is not None else None
                    return self.answer(200, (owner.styles[page] if css is None else css).encode(), "text/css; charset=utf-8")
                return self.answer(404)

        try:
            self._server = _Server(("127.0.0.1", port), Handler)
        except OSError:
            return False
        threading.Thread(target=self._server.serve_forever, daemon=True, name="plugin-obs").start()
        return True

    def stop(self):
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
