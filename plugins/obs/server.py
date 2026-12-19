"""The small web server OBS gets the overlay from. Only this PC can reach it, and it only
gives things: the page, the song that's playing, its cover, and who requested it."""

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
LOCAL = {"127.0.0.1", "localhost"}


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False      # on Windows, True would let two programs share the port

    def handle_error(self, request, client_address):
        pass                         # OBS hung up before the answer was sent


class Server:
    def __init__(self):
        self.state = {}              # what /state answers; replaced as a whole by the app's thread
        self.cover = (0, None)       # (song number, PNG bytes or None)
        self.picture = None          # of who requested the song: PNG bytes or None
        self.style = ""              # the user's own CSS
        self.countdown = {}          # the same as state and style, for the countdown
        self.countdown_style = ""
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
                path = urlparse(self.path).path
                if path == "/":
                    with open(os.path.join(HERE, "overlay.html"), "rb") as f:
                        return self.answer(200, f.read(), "text/html; charset=utf-8")
                if path == "/state":
                    return self.answer(200, json.dumps(owner.state).encode(), "application/json")
                if path == "/cover":
                    png = owner.cover[1]
                    return self.answer(200, png, "image/png") if png else self.answer(404)
                if path == "/requester":
                    png = owner.picture
                    return self.answer(200, png, "image/png") if png else self.answer(404)
                if path == "/countdown":
                    with open(os.path.join(HERE, "countdown.html"), "rb") as f:
                        return self.answer(200, f.read(), "text/html; charset=utf-8")
                if path == "/countdown/state":
                    return self.answer(200, json.dumps(owner.countdown).encode(), "application/json")
                if path == "/countdown/style":
                    return self.answer(200, owner.countdown_style.encode(), "text/css; charset=utf-8")
                if path == "/style":
                    return self.answer(200, owner.style.encode(), "text/css; charset=utf-8")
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
