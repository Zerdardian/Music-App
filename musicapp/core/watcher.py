"""Watches the music folders while the app runs, so new songs show up right away.

Windows reports the changes itself (ReadDirectoryChangesW), so nothing has to be
scanned over and over. Each folder has a thread waiting for reports; one more
thread sorts out what they mean and puts the outcome in `results`:

    ("added", [paths])   finished audio files that aren't in the library yet
    ("gone", [paths])    songs of the library whose files were deleted or renamed

A file that's still being copied or downloaded is left alone until it's done.
If a whole music folder disappears (an unplugged drive), nothing is reported as
gone; when it's back, it's checked for new songs.
"""

import ctypes
import os
import queue
import threading
import time
import traceback
from ctypes import wintypes

QUIET = 2.0         # seconds without changes before a file counts as finished
MAX_HOLD = 10.0     # during a long copy: hand over the finished songs this often
RETRY = 5.0         # a folder that isn't there: look again this often (seconds)
BUFFER = 64 * 1024

_ADDED, _REMOVED, _MODIFIED, _RENAMED_OLD, _RENAMED_NEW = 1, 2, 3, 4, 5
_NOTIFY = 0x1 | 0x2 | 0x8 | 0x10        # file names, folder names, sizes, last writes
_SHARE_READ, _SHARE_ALL = 0x1, 0x7
_INVALID = ctypes.c_void_p(-1).value

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                             wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
_k32.CreateFileW.restype = wintypes.HANDLE
_k32.CloseHandle.argtypes = [wintypes.HANDLE]
_k32.CancelIoEx.argtypes = [wintypes.HANDLE, wintypes.LPVOID]
_k32.ReadDirectoryChangesW.argtypes = [wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD, wintypes.BOOL,
                                       wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
                                       wintypes.LPVOID, wintypes.LPVOID]
_k32.ReadDirectoryChangesW.restype = wintypes.BOOL


def is_finished(path):
    """False while another program still has the file open for writing."""
    handle = _k32.CreateFileW(path, 0x80000000, _SHARE_READ, None, 3, 0, None)  # GENERIC_READ, OPEN_EXISTING
    if handle == _INVALID:
        return ctypes.get_last_error() != 32        # ERROR_SHARING_VIOLATION
    _k32.CloseHandle(handle)
    return True


def is_there(path):
    """Does the file exist under exactly this name? (Windows itself sees no
    difference between "Song.mp3" and "song.mp3".)"""
    if not os.path.exists(path):
        return False
    try:
        return os.path.basename(path) in os.listdir(os.path.dirname(path))
    except OSError:
        return True


def _parse(data):
    """The (action, relative path) pairs in a buffer filled by ReadDirectoryChangesW."""
    at = 0
    while True:
        step, action, length = (int.from_bytes(data[at + i:at + i + 4], "little") for i in (0, 4, 8))
        yield action, data[at + 12:at + 12 + length].decode("utf-16-le", "surrogatepass")
        if not step:
            return
        at += step


class _Folder(threading.Thread):
    """Waits for Windows to report changes in one folder (and its subfolders)."""

    def __init__(self, folder, report):
        super().__init__(daemon=True, name="folder-watcher")
        self.folder = folder
        self._report = report           # report(action, path); action None: check everything
        self._ended = threading.Event()
        self._dir = None
        self._lock = threading.Lock()
        self.start()

    def run(self):
        missed = False                  # changes may have happened while we weren't looking
        while not self._ended.is_set():
            handle = _k32.CreateFileW(self.folder, 0x1, _SHARE_ALL, None, 3, 0x02000000, None)
            if handle == _INVALID:
                missed = True
                self._ended.wait(RETRY)
                continue
            with self._lock:
                self._dir = handle
            if missed:
                self._report(None, self.folder)
            try:
                self._read(handle)
            finally:
                with self._lock:
                    self._dir = None
                _k32.CloseHandle(handle)
            missed = True
            self._ended.wait(1)

    def _read(self, handle):
        buffer = ctypes.create_string_buffer(BUFFER)
        size = wintypes.DWORD()
        while not self._ended.is_set():
            if not _k32.ReadDirectoryChangesW(handle, buffer, BUFFER, True, _NOTIFY, ctypes.byref(size),
                                              None, None):
                return                  # stopped, or the folder is gone
            if not size.value:          # more changes at once than fit: look at the whole folder
                self._report(None, self.folder)
                continue
            for action, name in _parse(buffer.raw[:size.value]):
                self._report(action, os.path.normpath(os.path.join(self.folder, name)))

    def stop(self):
        self._ended.set()
        for _ in range(20):             # again if it was just about to start waiting
            with self._lock:
                if self._dir is not None:
                    _k32.CancelIoEx(self._dir, None)
            self.join(0.05)
            if not self.is_alive():
                return


class FolderWatcher:
    def __init__(self, extensions, audio_files, known):
        """extensions: audio file endings; audio_files(folder): the audio files in it;
        known(): a set with the paths in the library (called from another thread)."""
        self.results = queue.Queue()
        self._extensions = extensions
        self._audio_files = audio_files
        self._known = known
        self._folders = {}              # folder -> _Folder
        self._lock = threading.Lock()
        self._changed = {}              # path -> when it last changed
        self._vanished = set()
        self._check = set()             # folders to go through completely
        self._wake = threading.Event()
        self._thread = None
        self._closed = False

    @property
    def folders(self):
        return set(self._folders)

    def set_folders(self, folders):
        """Watch exactly these folders."""
        wanted = set(folders)
        for folder in self.folders - wanted:
            self._folders.pop(folder).stop()
        for folder in wanted - self.folders:
            self._folders[folder] = _Folder(folder, self._report)
        if self._folders and self._thread is None:
            self._thread = threading.Thread(target=self._work, daemon=True, name="folder-changes")
            self._thread.start()

    def close(self):
        self._closed = True
        self._wake.set()
        self.set_folders(())

    # ------------------------------------------------------- folder threads
    def _report(self, action, path):
        audio = os.path.splitext(path)[1].lower() in self._extensions
        with self._lock:
            if action is None:
                self._check.add(path)
            elif action in (_REMOVED, _RENAMED_OLD):
                self._changed.pop(path, None)
                self._vanished.add(path)            # a song, or a folder with songs
            elif action in (_ADDED, _RENAMED_NEW) or (action == _MODIFIED and audio):
                self._changed[path] = time.monotonic()
            else:
                return
        self._wake.set()

    # ------------------------------------------------------- sorting it out
    def _work(self):
        ready, since = {}, None         # finished new songs; when the first one was ready
        while not self._closed:
            with self._lock:
                busy = self._changed or self._vanished or self._check
                if not busy:
                    self._wake.clear()
            if not busy and not ready:
                self._wake.wait()
                continue
            time.sleep(0.5)
            try:
                waiting = self._step(ready)
            except Exception:           # one odd file mustn't end the watching
                traceback.print_exc()
                waiting = False
            if ready and since is None:
                since = time.monotonic()
            if ready and (not waiting or time.monotonic() - since > MAX_HOLD):
                paths = sorted(p for p in ready if os.path.isfile(p))
                if paths:
                    self.results.put(("added", paths))
                ready.clear()
                since = None

    def _step(self, ready):
        """Look at what changed. Returns True while files are still being written."""
        now = time.monotonic()
        with self._lock:
            quiet = [p for p, when in self._changed.items() if now - when >= QUIET]
            for p in quiet:
                del self._changed[p]
            # Wait for things to settle: many programs save a file by deleting the old one first.
            vanished = set()
            if not self._changed:
                vanished, self._vanished = self._vanished, set()
            check, self._check = self._check, set()
        if not (quiet or vanished or check):
            return True
        known = self._known()

        for path in quiet:
            if os.path.isdir(path):     # a folder that was moved or copied in
                files = list(self._audio_files(path))
            elif os.path.splitext(path)[1].lower() in self._extensions:
                files = [path]
            else:
                continue                # a picture, a text file…
            self._take(files, known, ready)
        for folder in check:
            self._take(list(self._audio_files(folder)), known, ready)

        gone = self._gone(vanished, check, known)
        if gone:
            self.results.put(("gone", gone))
        with self._lock:
            return bool(self._changed)

    def _take(self, files, known, ready):
        for path in files:
            path = os.path.normpath(path)
            if path in known or path in ready:
                continue
            try:
                empty = not os.path.getsize(path)
            except OSError:
                continue                # gone again already
            if empty:
                continue                # there'll be another report once something's in it
            if is_finished(path):
                ready[path] = True
            else:
                with self._lock:        # still being written: look again later
                    self._changed.setdefault(path, time.monotonic())

    def _gone(self, vanished, check, known):
        if not vanished and not check:
            return []
        # A song is gone when it, or a folder it's in, vanished, and it isn't there any more. (By looking up each
        # song's folders: thousands of files moving at once, like Tidy up folders does, stay quick.)
        marks = vanished | check
        listed = {}

        def there(path):
            folder, name = os.path.split(path)
            names = listed.get(folder)
            if names is None:
                try:
                    names = listed[folder] = set(os.listdir(folder))
                except OSError:
                    names = listed[folder] = set()
            return name in names

        gone = []
        for p in known:
            hit, q = p in vanished, p
            while not hit:
                parent = os.path.dirname(q)
                if parent == q:
                    break
                q = parent
                hit = q in marks
            if hit and not there(p):
                gone.append(p)
        # A music folder that's missing as a whole: an unplugged drive, not deleted songs.
        missing = tuple(os.path.join(f, "") for f in self.folders if not os.path.isdir(f))
        return sorted(p for p in gone if not missing or not p.startswith(missing))
