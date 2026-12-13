"""The connection with the Discord app on this PC.

Discord listens on a "named pipe" (\\\\.\\pipe\\discord-ipc-0, or up to 9 with more than one
Discord). A message is two numbers (what kind it is, and how long) followed by JSON. This needs no
login: Discord shows what it gets on the profile that's logged in, until the pipe is closed.
"""

import _winapi
import collections
import json
import msvcrt
import os
import struct
import threading
import time
import uuid

PIPE = r"\\.\pipe\discord-ipc-%d"
HELLO, MESSAGE, CLOSE, PING, PONG = range(5)
RETRY = 5                       # seconds between looking for Discord
REFUSED = 60                    # the same, after Discord refused the connection
ANSWER = 10                     # seconds to wait for an answer
# Discord drops changes that come too quickly, so the last one would never show.
MOST, PER = 4, 20               # at most this many changes in this many seconds
SETTLE = 0.6                    # wait until it stays the same for this long (while skipping songs)
OFF, SEARCHING, CONNECTED, WRONG = "off", "searching", "connected", "wrong"


class Refused(Exception):
    """Discord closed the connection, and said why."""


class Connection:
    """Keeps Discord up to date from its own thread. Set what to show with show()."""

    def __init__(self, application, log):
        self.application = application
        self.log = log
        self.state = OFF
        self.user = ""              # the name of who's logged in to Discord
        self.problem = ""           # what Discord said when it refused
        self._wanted, self._since = None, 0.0
        self._sent = collections.deque(maxlen=MOST)         # when the last changes were sent
        self._stop = None           # the running thread's stop sign

    def start(self):
        if self._stop is None:
            self.state = SEARCHING
            self._stop = threading.Event()
            threading.Thread(target=self._run, args=(self._stop,), name="discord", daemon=True).start()

    def stop(self):
        """Closing the connection also takes the song off the profile."""
        if self._stop is not None:
            self._stop.set()
            self._stop = None
            self.state, self.user = OFF, ""

    def show(self, activity):
        """Show this activity (a dict, see Discord's documentation), or None for nothing."""
        if activity != self._wanted:
            self._wanted, self._since = activity, time.monotonic()

    # ------------------------------------------------------------ the thread
    def _say(self, stop, state, user="", problem=""):
        if not stop.is_set():
            self.state, self.user, self.problem = state, user, problem

    def _run(self, stop):
        while not stop.is_set():
            wait = RETRY
            for number in range(10):
                try:
                    pipe = open(PIPE % number, "r+b", buffering=0)
                except OSError:
                    continue
                try:
                    with pipe:
                        self._talk(pipe, stop)
                except Refused as exc:
                    if self.state == CONNECTED:         # Discord is closing
                        self._say(stop, SEARCHING)
                        break
                    self.log(f"Discord refused the connection: {exc}")
                    self._say(stop, WRONG, problem=str(exc))
                    wait = REFUSED
                except (OSError, ValueError, struct.error):
                    self._say(stop, SEARCHING)          # Discord was closed
                break
            else:
                self._say(stop, SEARCHING)
            stop.wait(wait)

    def _talk(self, pipe, stop):
        self._send(pipe, HELLO, {"v": 1, "client_id": self.application})
        ready = self._answer(pipe, stop)
        if ready is None:
            return
        if ready.get("evt") != "READY":
            raise Refused((ready.get("data") or {}).get("message") or "no reason given")
        user = (ready.get("data") or {}).get("user") or {}
        self._say(stop, CONNECTED, user.get("global_name") or user.get("username") or "")
        shown, sent = None, self._sent
        while not stop.wait(0.2):
            while self._waiting(pipe):                  # also fails when Discord is gone
                self._read(pipe, stop)
            wanted, now = self._wanted, time.monotonic()
            if wanted == shown or now - self._since < SETTLE or len(sent) == MOST and now - sent[0] < PER:
                continue
            self._send(pipe, MESSAGE, {"cmd": "SET_ACTIVITY", "nonce": str(uuid.uuid4()),
                                       "args": {"pid": os.getpid(), "activity": wanted}})
            shown = wanted
            sent.append(now)
            answer = self._answer(pipe, stop)
            if answer and answer.get("evt") == "ERROR":
                self.log(f"Discord didn't accept the song: {(answer.get('data') or {}).get('message')}")

    @staticmethod
    def _send(pipe, kind, message):
        data = json.dumps(message).encode()
        pipe.write(struct.pack("<II", kind, len(data)) + data)      # in one go: Discord wants that

    @staticmethod
    def _waiting(pipe):
        """How many bytes there are to read. (Reading without looking first would wait forever.)"""
        return _winapi.PeekNamedPipe(msvcrt.get_osfhandle(pipe.fileno()), 0)[0]

    def _bytes(self, pipe, count, stop):
        data, end = b"", time.monotonic() + ANSWER
        while len(data) < count:
            if self._waiting(pipe):
                data += pipe.read(count - len(data))
            elif stop.wait(0.02) or time.monotonic() > end:
                raise OSError("no answer")
        return data

    def _read(self, pipe, stop):
        """The next message, or None if it was only a sign of life."""
        kind, length = struct.unpack("<II", self._bytes(pipe, 8, stop))
        data = self._bytes(pipe, length, stop)
        if kind == PING:
            pipe.write(struct.pack("<II", PONG, length) + data)
            return None
        message = json.loads(data or b"{}")
        if kind == CLOSE:
            raise Refused(message.get("message") or f"code {message.get('code')}")
        return message

    def _answer(self, pipe, stop):
        while not stop.is_set():
            message = self._read(pipe, stop)
            if message is not None:
                return message
        return None
