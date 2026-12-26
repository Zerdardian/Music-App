"""The small web server OBS gets the overlay from. Only this PC can reach it, and it only
gives things: the page, the song that's playing, its cover, and who requested it. And the docks for OBS's own window (they
send their buttons to the player's remote control, not here)."""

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
         "credits": "credits.html", "slides": "slides.html", "clips": "clips.html", "bars": "bars.html",         # (the emote wall, at /chat/wall)
         "goal": "goal.html"}           # (each goal of Stream helper, at /goal/1, /goal/2, …)
NAMES = {"/events/list": "/eventlist", "/league/alerts": "/leaguealerts", "/chat/one": "/chatone", "/chat/wall": "/wall"}
FONTS = {"PixelifySans.ttf": "font/ttf"}        # (in fonts: free ones that go with a look)
SHARED = {"/shared.css": "text/css; charset=utf-8", "/shared.js": "text/javascript; charset=utf-8"}      # (what several pages have)
LOCAL = {"127.0.0.1", "localhost"}
DOCKS = {"/dock/music": "dock_music.html", "/dock/chat": "dock_chat.html", "/dock/helper": "dock_helper.html",
         "/dock/sounds": "dock_sounds.html", "/dock/requests": "dock_requests.html", "/dock/break": "dock_break.html",
         "/dock/polls": "dock_polls.html", "/dock/giveaway": "dock_giveaway.html"}      # panels inside OBS (its Docks › Custom Browser Docks): they talk to the player's remote control
ALERTS = ("alert", "events", "leaguealerts")     # pages of alerts: they can have boxes (?box=2), and pictures and videos
PIECE = 1 << 16                 # bytes of a video sent at once
LEVELS = 1 / 30                 # seconds between two measures of the music sent to a page with moving bars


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
        self.media = {}              # of an alert: its number -> {"picture": (bytes, its kind) or None, "video": the path of an MP4 or None}
        self.ready = set()           # numbers of alerts whose video a source has loaded
        self.box_names = {}          # page of alerts -> {box: its name}, so that ?box= can have the name (see alerts.py)
        self.asked = {}              # page -> when OBS last asked for it (a preview doesn't count)
        self.slides = {}             # the pictures of the slideshow: number -> the path of the file (see slides.py)
        self.levels = None           # a function: the music now, for the moving bars (48 numbers 0..1, or None)
        self.listening = 0           # how many pages get them now
        self._server = None

    def box_of(self, page, asked):
        """Which box a link means with ?box=: "" for the first one, else its number (or a name that isn't known)."""
        asked = str(asked or "").strip().casefold()[:30]
        if asked in ("", "1"):
            return ""
        if asked.isdecimal():
            return str(int(asked)) if int(asked) != 1 else ""
        number = links.find(asked, self.box_names.get(page, {}))
        return number if number is not None else links.plain(asked)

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

            def video(self, path):
                """An MP4 (or a see-through WebM), or the part of it that's asked for (OBS asks in parts, to be able to go to a time in it)."""
                try:
                    f = open(path, "rb")
                except (OSError, TypeError):
                    return self.answer(404)
                with f:
                    size = os.fstat(f.fileno()).st_size
                    first, last = 0, size - 1
                    wanted = (self.headers.get("Range") or "").replace(" ", "")
                    if wanted.startswith("bytes=") and "," not in wanted:
                        start, _, end = wanted[6:].partition("-")
                        try:
                            if start:
                                first, last = int(start), int(end) if end else size - 1
                            elif end:
                                first = max(0, size - int(end))
                        except ValueError:
                            pass
                        last = min(last, size - 1)
                        if first > last:
                            self.send_response(416)
                            self.send_header("Content-Range", f"bytes */{size}")
                            self.send_header("Content-Length", "0")
                            return self.end_headers()
                    self.send_response(206 if wanted.startswith("bytes=") else 200)
                    self.send_header("Content-Type", "video/webm" if str(path).lower().endswith(".webm") else "video/mp4")
                    self.send_header("Accept-Ranges", "bytes")
                    self.send_header("Content-Length", str(last - first + 1))
                    if wanted.startswith("bytes="):
                        self.send_header("Content-Range", f"bytes {first}-{last}/{size}")
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    f.seek(first)
                    left = last - first + 1
                    while left > 0:
                        piece = f.read(min(PIECE, left))
                        if not piece:
                            break
                        self.wfile.write(piece)
                        left -= len(piece)

            def levels(self):
                """The moving bars: the music's measures, 30 times a second, for as long as the page is open (server-sent events)."""
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                owner.listening += 1
                try:
                    while owner._server is not None:
                        levels = owner.levels() if owner.levels is not None else None
                        self.wfile.write(b"data: " + json.dumps(levels).encode() + b"\n\n")
                        self.wfile.flush()
                        owner.asked["levels"] = time.monotonic()
                        time.sleep(LEVELS)
                except OSError:
                    pass                # the page was closed
                finally:
                    owner.listening -= 1

            def goal(self, number, what, asked):
                """A goal of Stream helper: each one is a source of its own, /goal/1 and so on."""
                key = f"goal#{number}"
                if not what:
                    with open(os.path.join(HERE, PAGES["goal"]), "rb") as f:
                        return self.answer(200, f.read(), "text/html; charset=utf-8")
                if what == "state":
                    if "preview" not in urlparse(self.path).query:
                        owner.asked[key] = time.monotonic()
                    state = owner.states.get(key) or {**{word: value for word, value in owner.states["goal"].items()
                                                         if word in ("colors", "style")}, "on": False}
                    return self.answer(200, json.dumps({**state, "v": version(PAGES["goal"])}).encode(), "application/json")
                if what == "style":
                    css = owner.style_for("goal", asked["style"]) if asked.get("style") and owner.style_for is not None else None
                    return self.answer(200, (owner.styles["goal"] if css is None else css).encode(), "text/css; charset=utf-8")
                return self.answer(404)

            def do_GET(self):
                # (Another name in Host means that a website is trying to get in.)
                if (self.headers.get("Host") or "").rsplit(":", 1)[0] not in LOCAL:
                    return self.answer(403)
                path, asked = urlparse(self.path).path, links.read(urlparse(self.path).query)
                for name, page in NAMES.items():
                    if path.rstrip("/") == name or path.startswith(name + "/"):
                        path = page + path[len(name):]
                if path.rstrip("/") in DOCKS:
                    with open(os.path.join(HERE, DOCKS[path.rstrip("/")]), "rb") as f:
                        return self.answer(200, f.read(), "text/html; charset=utf-8")
                if path == "/levels":
                    return self.levels()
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
                if path.startswith("/slides/picture/"):
                    number = path.rpartition("/")[2]
                    file = owner.slides.get(int(number)) if number.isdecimal() and len(number) < 20 else None
                    kind = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".bmp": "image/bmp",
                            ".webp": "image/webp"}.get(os.path.splitext(file or "")[1].lower())
                    try:
                        with open(file, "rb") as f:
                            return self.answer(200, f.read(), kind) if kind else self.answer(404)
                    except (OSError, TypeError):
                        return self.answer(404)
                if path.startswith("/league/emblem/"):
                    png = owner.emblem(path.rpartition("/")[2]) if owner.emblem is not None else None
                    return self.answer(200, png, "image/png") if png else self.answer(404)
                parts = path.strip("/").split("/")
                if len(parts) == 3 and parts[0] in ALERTS and parts[1] in ("picture", "video", "ready"):
                    number = int(parts[2]) if parts[2].isdecimal() and len(parts[2]) < 20 else -1
                    media = owner.media.get(number) or {}
                    if parts[1] == "ready":         # (the page has loaded the video of this alert)
                        if media.get("video"):
                            owner.ready.add(number)
                        return self.answer(204)
                    if parts[1] == "video":
                        return self.video(media.get("video"))
                    picture = media.get("picture")
                    return self.answer(200, *picture) if picture else self.answer(404)
                if len(parts) in (2, 3) and parts[0] == "goal" and parts[1].isdecimal() and len(parts[1]) < 6:
                    return self.goal(int(parts[1]), parts[2] if len(parts) == 3 else "", asked)
                page, _, what = path.strip("/").rpartition("/")
                if what in PAGES:           # ("/countdown" is a page, "/countdown/state" belongs to it)
                    page, what = what, ""
                if page in PAGES and not what:
                    with open(os.path.join(HERE, PAGES[page]), "rb") as f:
                        return self.answer(200, f.read(), "text/html; charset=utf-8")
                if page in PAGES and what == "state":
                    box = owner.box_of(page, asked.get("box")) if page in ALERTS else ""
                    key = page + "#" + box if box else page
                    if "preview" not in urlparse(self.path).query:
                        owner.asked[key] = time.monotonic()
                    state = owner.states.get(key) or {**{word: value for word, value in owner.states[page].items()
                                                         if word in ("look", "colors", "style", "variations")}, "on": False}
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
