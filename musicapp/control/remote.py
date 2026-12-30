"""Local control server, used by the Stream Deck plugin (and anything else
that can send a web request, such as AutoHotkey or a browser).

Listens on 127.0.0.1 only, so it can't be reached from other computers.
Requests are handled on a background thread, but every command runs on the
GUI thread (Tk isn't thread-safe): the handler hands it over through a queue
and waits for the answer.

Endpoints, all under /api/. Reading (GET):
  state                          current song, position, volume, shuffle, ...
  cover?size=144                 the current song's album cover as PNG
  playlists, outputs             names for the Stream Deck settings panels
  up-next                        the songs in Up next: [{id, title, artist, who (requested by)}] (the Music dock in OBS)
  moods                          the names of the moods
  moments                        Starting soon, a break, the end of the music (the Break & countdown dock; see moments.py)
  read/<plugin>                  what a plugin offers, such as the sounds of Sound effects
Actions (POST only, so a link or picture on a website can't trigger them):
  play-pause, play, pause, next, previous, stop
  shuffle?on=1|0                 (no parameter = toggle)
  reshuffle                      (other songs come next in shuffle)
  loop?on=1|0                    the endless loop, ∞ (no parameter = toggle)
  mini?seconds=8                 the mini player for a while, gone again unless the mouse is on it (again: gone now)
  repeat?mode=off|all|one        (no parameter = cycle)
  volume?set=50 | volume?change=-5,  mute (toggle)
  seek?to=30 | seek?change=10
  random?list=current|all|<playlist name>
  play-playlist?name=<name>,  add-current?playlist=<name>,  play-mood?name=<name>
  up-next-remove?id=<id>,  up-next-move?id=<id>&before=<id>   (no before = to the end)
  output?device=<name>|default
  break?on=1|0&minutes=N,  starting-soon?on=1|0&minutes=N   (no on = toggle; no minutes = as chosen last)
  soon-start, soon-more, soon-now, soon-stop, break-start, break-more, break-text, break-stop, ending   (see moments.py)
  plugin/<plugin>?...            something a plugin does, see PluginAPI.add_remote()
Requests from web pages (an Origin header other than a local file or
localhost) are refused. Actions answer with {"ok": true, "state": {...}}, so a caller sees the result at once.
"""

import io
import json
import queue
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

DEFAULT_PORT = 8765
READ_ONLY = {"state", "cover", "playlists", "outputs", "up-next", "moods", "moments"}


def _origin_allowed(origin):
    """Refuse requests sent by websites. Allowed: no Origin (curl, AutoHotkey), a local
    page such as the Stream Deck plugin (file:// or "null"), or a page on localhost."""
    if origin is None or origin == "null":
        return True
    url = urlparse(origin)
    if url.scheme not in ("http", "https"):
        return True
    return url.hostname in ("localhost", "127.0.0.1")


class Server(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        """The other side hung up before the answer was sent: nothing is wrong."""
        if not isinstance(sys.exception(), ConnectionError):
            super().handle_error(request, client_address)


class RemoteServer:
    def __init__(self, app_api, port=DEFAULT_PORT):
        """app_api: object with handle(command, params) -> dict, run on the GUI thread,
        and cover_png(size, wanted) -> bytes or None, safe to call from any thread."""
        self.api = app_api
        self.port = port
        self.calls = queue.Queue()     # (command, params, reply queue), drained by the GUI
        self.snapshot = None           # latest state, refreshed by the GUI; served without waiting
        self._server = None

    def start(self):
        """Start listening. Returns an error message if the port is taken, else None."""
        server_self = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # keep the console quiet
                pass

            def _send(self, status, body, content_type="application/json"):
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                # Lets the Stream Deck plugin (a local web page) read the answers and draw the cover.
                origin = self.headers.get("Origin")
                if origin and _origin_allowed(origin):
                    self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def _json(self, status, data):
                self._send(status, json.dumps(data).encode("utf-8"))

            def _handle(self, method):
                url = urlparse(self.path)
                if not url.path.startswith("/api/"):
                    return self._json(404, {"ok": False, "error": "unknown path"})
                if not _origin_allowed(self.headers.get("Origin")):
                    return self._json(403, {"ok": False, "error": "not allowed from a web page"})
                command = url.path[len("/api/"):].strip("/")
                if method == "GET" and command not in READ_ONLY and not command.startswith("read/"):
                    return self._json(405, {"ok": False, "error": "use POST for actions"})
                if method == "POST" and command.startswith("read/"):
                    return self._json(405, {"ok": False, "error": "use GET to read"})
                params = {k: v[-1] for k, v in parse_qs(url.query).items()}
                if command == "cover":
                    try:
                        size = max(16, min(512, int(params.get("size", 144))))
                    except ValueError:
                        size = 144
                    # v names the song the cover was asked for; a song that has moved on answers 204.
                    png = server_self.api.cover_png(size, params.get("v"))
                    if png is None:
                        return self._send(204, b"", "image/png")
                    return self._send(200, png, "image/png")
                snapshot = server_self.snapshot
                if command == "state" and snapshot is not None:
                    return self._json(200, {"ok": True, "state": snapshot})
                reply = queue.Queue(maxsize=1)
                server_self.calls.put((command, params, reply))
                try:
                    status, data = reply.get(timeout=3)
                except queue.Empty:
                    status, data = 503, {"ok": False, "error": "app is busy"}
                self._json(status, data)

            def do_GET(self):
                self._handle("GET")

            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                if length:
                    self.rfile.read(min(length, 65536))  # parameters go in the URL; ignore a body
                self._handle("POST")

        try:
            self._server = Server(("127.0.0.1", self.port), Handler)
        except OSError as exc:
            return f"Port {self.port} is already in use ({exc.strerror or exc})"
        self._server.daemon_threads = True
        threading.Thread(target=self._server.serve_forever, daemon=True, name="remote-control").start()
        return None

    def process(self, limit=20):
        """Run waiting commands. Call regularly from the GUI thread."""
        for _ in range(limit):
            try:
                command, params, reply = self.calls.get_nowait()
            except queue.Empty:
                return
            try:
                data = self.api.handle(command, params)
                if data.get("ok"):
                    status = 200
                else:
                    status = 404 if data.get("error") == "unknown command" else 400
            except Exception as exc:  # report, never crash the app
                status, data = 500, {"ok": False, "error": str(exc)}
            reply.put((status, data))

    def stop(self):
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None


def png_bytes(pil_image):
    buf = io.BytesIO()
    pil_image.save(buf, "PNG")
    return buf.getvalue()
