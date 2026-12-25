"""The connection with OBS itself: which scenes there are, which one is on, going to another one, and starting or ending the stream.

OBS has a WebSocket server for this (Tools › WebSocket Server Settings). This speaks its protocol, version 5, with
only what Python has itself. A thread does the work; what happens is put in `events`, for the app's thread:
    "status", state, text     state: "connecting", "connected", "waiting" (OBS isn't there: it tries again by itself),
                              "password" (it's wrong, or missing) or "off"
    "scenes", names           in the order of OBS
    "scene", name             this one is on now
    "renamed", old, new
    "streaming", on           is the stream on?
    "ended", text             the answer to end_stream(): "" if it worked
    "started", text           the same for start_stream(); it's on a moment later
    "switched", text          the same for switch()
    "answer", number, ok, data  the answer to request() (data: the comment of OBS if it isn't ok)
    "media_ended", name       a video is over
    "muted", name, on         a source was muted, or not any more
And levels: {name of a source: how loud it is now, 0 to 1}, while meters(True) (OBS sends it about 20 times a second).
"""

import base64
import hashlib
import json
import os
import queue
import socket
import struct
import threading
import time

PORT = 4455
EVENTS = 1 | 4 | 8 | 64 | 256   # general, scenes, inputs, outputs, media
METERS = 1 << 16                # how loud each source is: only while it's wanted
WAITS = (2, 3, 5, 10)           # seconds before trying again
ANSWERS = {"StartStream": "started", "StopStream": "ended", "SetCurrentProgramScene": "switched"}
QUIET = 20                      # seconds without a word from OBS: see if it's still there
LARGEST = 16 * 1024 * 1024
WRONG_PASSWORD = 4009
GUID = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


class Closed(Exception):
    def __init__(self, code=None):
        super().__init__(f"closed ({code})")
        self.code = code


class Socket:
    """As much of WebSocket as is needed to talk to a program on this PC."""

    def __init__(self, port, timeout=5):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout)
        self._lock = threading.Lock()
        self._had = b""
        key = base64.b64encode(os.urandom(16))
        self.sock.sendall(b"GET / HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                          b"Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n" % (port, key))
        while b"\r\n\r\n" not in self._had:
            more = self.sock.recv(4096)
            if not more or len(self._had) > 65536:
                raise Closed()
            self._had += more
        head, self._had = self._had.split(b"\r\n\r\n", 1)
        accept = base64.b64encode(hashlib.sha1(key + GUID).digest())
        if b" 101 " not in head.split(b"\r\n")[0] + b" " or accept not in head:
            raise Closed()              # another program uses this port

    def _exactly(self, n):
        while len(self._had) < n:
            more = self.sock.recv(65536)
            if not more:
                raise Closed()
            self._had += more
        data, self._had = self._had[:n], self._had[n:]
        return data

    def send(self, data, kind=1):
        mask, n = os.urandom(4), len(data)
        size = bytes([0x80 | n]) if n < 126 else b"\xfe" + struct.pack(">H", n) if n < 65536 else \
            b"\xff" + struct.pack(">Q", n)
        body = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        with self._lock:
            self.sock.sendall(bytes([0x80 | kind]) + size + mask + body)

    def receive(self):
        """The next text. A timeout only comes between two messages or when OBS hangs."""
        whole = b""
        while True:
            if not self._had:
                more = self.sock.recv(65536)        # (nothing is lost if this one takes too long)
                if not more:
                    raise Closed()
                self._had = more
            first, second = self._exactly(2)
            size = second & 127
            if size > 125:
                size = struct.unpack(">H", self._exactly(2))[0] if size == 126 else struct.unpack(">Q", self._exactly(8))[0]
            if size > LARGEST:
                raise Closed()
            mask = self._exactly(4) if second & 128 else None
            data = self._exactly(size)
            if mask:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            kind = first & 15
            if kind == 8:
                raise Closed(struct.unpack(">H", data[:2])[0] if size >= 2 else None)
            if kind == 9:
                self.send(data, 10)
            elif kind in (0, 1, 2):
                whole += data
                if len(whole) > LARGEST:
                    raise Closed()
                if first & 128:
                    return whole.decode("utf-8", "replace")

    def close(self):
        for end in (lambda: self.sock.shutdown(socket.SHUT_RDWR), self.sock.close):
            try:
                end()
            except OSError:
                pass


def answer_to(password, salt, challenge):
    """What OBS wants to hear instead of the password itself."""
    secret = base64.b64encode(hashlib.sha256((password + salt).encode()).digest())
    return base64.b64encode(hashlib.sha256(secret + challenge.encode()).digest()).decode()


class Connection:
    def __init__(self, password, port=PORT):
        self.password, self.port = password, port
        self.events = queue.Queue()
        self._stop = threading.Event()
        self._socket = None
        self._number = 0
        self._asked = set()         # the numbers of requests whose answer is wanted
        self._meters = False        # are the levels wanted?
        self.levels, self.levels_at = {}, 0.0      # (see above; levels_at: time.monotonic())
        self._lock = threading.Lock()
        threading.Thread(target=self._run, daemon=True, name="plugin-obs-scenes").start()

    def stop(self):
        self._stop.set()
        if self._socket is not None:
            self._socket.close()

    def end_stream(self):
        """End the stream in OBS. The answer comes as "ended"."""
        try:
            self._ask("StopStream")
        except (OSError, AttributeError):
            self._tell("ended", "OBS isn't connected")

    def start_stream(self):
        """Start the stream in OBS. The answer comes as "started"."""
        try:
            self._ask("StartStream")
        except (OSError, AttributeError):
            self._tell("started", "OBS isn't connected")

    def switch(self, scene):
        """Go to this scene. The answer comes as "switched", and the scene itself as "scene"."""
        try:
            self._ask("SetCurrentProgramScene", sceneName=scene)
        except (OSError, AttributeError):
            self._tell("switched", "OBS isn't connected")

    def request(self, kind, data, answer=True):
        """Ask OBS for anything. Returns its number: its answer comes as "answer", if it's wanted."""
        with self._lock:
            self._number += 1
            number = self._number
            if answer:
                self._asked.add(number)
        try:
            self._socket.send(json.dumps({"op": 6, "d": {"requestType": kind, "requestId": str(number), "requestData": data}}).encode())
        except (OSError, AttributeError):
            if answer:
                self._asked.discard(number)
                self._tell("answer", number, False, "OBS isn't connected")
        return number

    def meters(self, on):
        """Does OBS send how loud the sources are?"""
        if on != self._meters:
            self._meters = on
            if not on:
                self.levels = {}
            try:
                self._socket.send(json.dumps({"op": 3, "d": {"eventSubscriptions": self._events()}}).encode())
            except (OSError, AttributeError):
                pass                    # (not connected: _hello asks for them)

    def _events(self):
        return EVENTS | (METERS if self._meters else 0)

    def _tell(self, *event):
        if not self._stop.is_set():
            self.events.put(event)

    def _ask(self, kind, **data):
        with self._lock:
            self._number += 1
            number = self._number
        self._socket.send(json.dumps({"op": 6, "d": {"requestType": kind, "requestId": f"{kind} {number}",
                                                     "requestData": data}}).encode())

    def _run(self):
        tries = 0
        while not self._stop.is_set():
            self._tell("status", "connecting", "")
            connected = False
            try:
                self._socket = Socket(self.port)
                if self._stop.is_set():
                    self._socket.close()
                    return
                self._hello()
                connected, tries = True, 0
                self._tell("status", "connected", "")
                self._listen()
            except Closed as exc:
                if exc.code == WRONG_PASSWORD or exc.code == "password":
                    self._tell("status", "password", "")
                    return
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                pass
            finally:
                if self._socket is not None:
                    self._socket.close()
                self._socket = None
            self._tell("status", "waiting", "")
            self._stop.wait(WAITS[min(tries, len(WAITS) - 1)])
            tries += not connected

    def _hello(self):
        message = json.loads(self._socket.receive())
        if message["op"] != 0:
            raise Closed()
        reply, wants = {"rpcVersion": 1, "eventSubscriptions": self._events()}, message["d"].get("authentication")
        if wants:
            if not self.password:
                raise Closed("password")
            reply["authentication"] = answer_to(self.password, wants["salt"], wants["challenge"])
        self._socket.send(json.dumps({"op": 1, "d": reply}).encode())
        if json.loads(self._socket.receive())["op"] != 2:
            raise Closed()
        self._ask("GetSceneList")
        self._ask("GetStreamStatus")

    def _listen(self):
        self._socket.sock.settimeout(QUIET)
        asked = False
        while not self._stop.is_set():
            try:
                message = json.loads(self._socket.receive())
            except TimeoutError:
                if asked:
                    raise Closed() from None
                asked = True
                self._ask("GetStreamStatus")
                continue
            asked = False
            if message["op"] == 5:
                self._event(message["d"]["eventType"], message["d"].get("eventData") or {})
            elif message["op"] == 7:
                self._answer(message["d"])

    def _event(self, kind, data):
        if kind == "InputVolumeMeters":
            levels = {}
            for one in data.get("inputs") or ():
                peaks = [channel[1] for channel in one.get("inputLevelsMul") or () if len(channel) > 1]
                if peaks:                   # (a source without sound has no channels)
                    levels[one.get("inputName", "")] = max(peaks)
            self.levels, self.levels_at = levels, time.monotonic()
        elif kind == "InputMuteStateChanged":
            self._tell("muted", data["inputName"], bool(data["inputMuted"]))
        elif kind == "CurrentProgramSceneChanged":
            self._tell("scene", data["sceneName"])
        elif kind == "SceneListChanged":
            self._ask("GetSceneList")
        elif kind == "SceneNameChanged":
            self._tell("renamed", data["oldSceneName"], data["sceneName"])
            self._ask("GetSceneList")
        elif kind == "CurrentSceneCollectionChanged":
            self._ask("GetSceneList")
        elif kind == "MediaInputPlaybackEnded":
            self._tell("media_ended", data["inputName"])
        elif kind == "StreamStateChanged":
            self._tell("streaming", bool(data["outputActive"]))
        elif kind == "RecordStateChanged":
            self._tell("recording", bool(data["outputActive"]))
        elif kind == "VirtualcamStateChanged":
            self._tell("vcam", bool(data["outputActive"]))

    def _answer(self, answer):
        kind, status, data = answer["requestType"], answer["requestStatus"], answer.get("responseData") or {}
        number = int(answer["requestId"]) if answer.get("requestId", "").isdigit() else None
        if number is not None:
            if number in self._asked:
                self._asked.discard(number)
                self._tell("answer", number, status["result"], data if status["result"] else status.get("comment") or f"error {status.get('code')}")
        elif kind in ANSWERS:
            self._tell(ANSWERS[kind], "" if status["result"] else status.get("comment") or f"error {status.get('code')}")
        elif not status["result"]:
            return                      # (OBS is busy with another scene collection: it tells when it's ready)
        elif kind == "GetSceneList":
            scenes = sorted(data["scenes"], key=lambda s: -s["sceneIndex"])     # (OBS counts from the last one)
            self._tell("scenes", [s["sceneName"] for s in scenes])
            if data.get("currentProgramSceneName"):
                self._tell("scene", data["currentProgramSceneName"])
        elif kind == "GetStreamStatus":
            self._tell("streaming", bool(data["outputActive"]))
