"""One player at a time: starting the app again shows the one that's running
(it may be hidden in the system tray) instead of opening a second player.

The first app listens on a local port; a second one connects, asks it to show
itself (and play the files it was started with, see openwith.py), and quits. Unless the second one's code is newer (the app was updated
while the old one kept running in the tray): then the old one saves and quits,
and the new one takes over.
"""

import os
import queue
import socket
import threading
import time

PORT = 8766
TAKE_OVER_WAIT = 20     # seconds the new app waits for the old one to close
MOST = 256 * 1024       # bytes read from another start-up


def code_stamp():
    """When the app's code last changed: the newest .py file in the package."""
    package = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    newest = 0
    for folder, _dirs, files in os.walk(package):
        for name in files:
            if name.endswith(".py"):
                try:
                    newest = max(newest, int(os.path.getmtime(os.path.join(folder, name))))
                except OSError:
                    pass
    return newest


class InstanceGuard:
    def __init__(self, port=PORT, stamp=None, files=()):
        self.port = port
        self.stamp = code_stamp() if stamp is None else stamp
        self.files = list(files)        # music files this start-up was asked to open
        self._server = None
        self._requests = queue.Queue()
        self._opened = queue.Queue()    # lists of files that other start-ups were asked to open

    def claim(self):
        """True: this is the only player (carry on starting). False: another one is
        running and has been asked to show itself (quit)."""
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            server.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            server.bind(("127.0.0.1", self.port))
            server.listen(4)
        except OSError:
            server.close()
            answer = self._wake_other()
            if answer == "bye":
                return self._take_over()
            return answer != "ok"
        self._server = server
        threading.Thread(target=self._serve, daemon=True).start()
        return True

    def _wake_other(self):
        """"ok": it showed itself; "bye": it's older and is closing; None: no player there."""
        try:
            with socket.create_connection(("127.0.0.1", self.port), timeout=1.5) as conn:
                # "show <stamp> <how many files>", then a line for each file (older players read the first words only).
                conn.sendall(f"show {self.stamp} {len(self.files)}\n".encode()
                             + "".join(f"open {path}\n" for path in self.files).encode("utf-8"))
                reply = conn.recv(16)
        except OSError:
            return None     # the port is taken by something else: just start
        return "bye" if reply.startswith(b"bye") else "ok" if reply.startswith(b"ok") else None

    def _take_over(self):
        """Wait for the old player to close, then become the player."""
        end = time.monotonic() + TAKE_OVER_WAIT
        while time.monotonic() < end:
            time.sleep(0.2)
            server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                server.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            try:
                server.bind(("127.0.0.1", self.port))
                server.listen(4)
            except OSError:
                server.close()
                continue
            self._server = server
            threading.Thread(target=self._serve, daemon=True).start()
            return True
        return False        # it didn't close: leave it be

    def _serve(self):
        while self._server is not None:
            try:
                conn, _addr = self._server.accept()
            except OSError:
                return
            with conn:
                try:
                    conn.settimeout(1.5)
                    data = b""
                    while len(data) < MOST:
                        part = conn.recv(4096)
                        if not part:
                            break
                        data += part
                        head = data.split(b"\n", 1)[0].split()
                        count = int(head[2]) if len(head) > 2 and head[2].isdigit() else 0     # (older players: none)
                        if data.count(b"\n") >= 1 + count:
                            break
                    lines = data.decode("utf-8", "replace").splitlines()
                    files = [line[5:] for line in lines[1:] if line.startswith("open ")]
                    message = lines[0].split() if lines else []
                    if message and message[0] == "show":
                        try:
                            theirs = int(message[1])
                        except (IndexError, ValueError):
                            theirs = 0
                        if theirs > self.stamp:          # newer code: hand over to it (it opens the files)
                            self._requests.put("replace")
                            conn.sendall(b"bye\n")
                        else:
                            if files:
                                self._opened.put(files)
                            self._requests.put("show")
                            conn.sendall(b"ok\n")
                except OSError:
                    pass

    def opened(self):
        """The files other start-ups were asked to open, since the last time (in the order they came)."""
        found = []
        while True:
            try:
                found += self._opened.get_nowait()
            except queue.Empty:
                return found

    def asked(self):
        """Something is waiting in request()."""
        return not self._requests.empty()

    def request(self):
        """What another start-up asked: "replace" (quit for a newer version),
        "show", or None."""
        found = None
        while True:
            try:
                item = self._requests.get_nowait()
            except queue.Empty:
                return found
            if item == "replace" or found is None:
                found = item

    def close(self):
        server, self._server = self._server, None
        if server is not None:
            server.close()
