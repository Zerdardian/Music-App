"""Updates: looks on GitHub for a newer version of the player, and installs it.

A version is a tag there ("v1.3.0"). Installing goes in two parts:
1. The running player downloads the new version, checks it, and gets it ready in data/update.
2. This file, started on its own (see apply), waits until the player is closed, swaps the files
   and starts the new version. If that doesn't start, it puts the old one back.

Only what's in the new version is replaced: the data folder and plugins from elsewhere are left
alone. In the folder the player is made in (it has a .git) nothing is ever installed.
Only uses Python's own modules, because it also runs while the player's files are being replaced.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

REPOSITORY = "Zerdardian/Music-App"     # on GitHub; empty: updates are not set up
API = "https://api.github.com"
WEB = "https://github.com"
RAW = "https://raw.githubusercontent.com"
EVERY = 24 * 3600        # seconds between looking for a new version
TOO_BIG = 200_000_000    # bytes, of a whole version
KEEP_OUT = {"data", ".git"}          # never replaced
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_TAG = re.compile(r"refs/tags/v(\d+)\.(\d+)\.(\d+)$")


class UpdateError(Exception):
    """Something to tell the user. code: what the website answered, or 0."""
    code = 0


def numbers(version):
    return tuple(int(n) for n in version.split("."))


def _get(url, limit, progress=None):
    request = urllib.request.Request(url, headers={"User-Agent": "MusicPlayer"})
    data = bytearray()
    try:
        with urllib.request.urlopen(request, timeout=20) as answer:
            while part := answer.read(65536):
                data += part
                if len(data) > limit:
                    raise UpdateError("The download is much bigger than it should be.")
                if progress is not None:
                    progress(len(data))
    except urllib.error.HTTPError as exc:
        if exc.code in (403, 429):
            raise UpdateError("GitHub is busy. Try again in an hour.") from None
        if exc.code >= 500:
            raise UpdateError("GitHub has a problem right now. Try again later.") from None
        error = UpdateError(f"GitHub can't find it (error {exc.code}).")
        error.code = exc.code
        raise error from None
    except (OSError, ValueError) as exc:
        raise UpdateError("GitHub can't be reached. Check your internet connection.") from exc
    return bytes(data)


def news(changelog, since, until):
    """The player's part of CHANGELOG.md: what's new after version `since`, up to `until`.

    Each day has a heading that starts with its newest version (players up to 1.11 only look at
    that). A change ends with " - " and its own version, unless that's the one in the heading."""
    part = re.split(r"^## ", changelog.replace("\r\n", "\n"), flags=re.MULTILINE)
    player = next((p for p in part if p.startswith("Music Player")), "")
    found = []
    for block in re.split(r"^### ", player, flags=re.MULTILINE)[1:]:
        heading, _, text = block.partition("\n")
        newest = re.match(r"\d+\.\d+\.\d+\b", heading)
        if not newest:
            continue
        new = []
        for change in re.split(r"^(?=- )", text, flags=re.MULTILINE):
            own = re.search(r"\s-\s+(\d+\.\d+\.\d+)\s*$", change)
            if change.strip() and numbers(since) < numbers((own or newest).group(own and 1 or 0)) <= numbers(until):
                new.append(change.strip())
        if new:
            found.append("\n".join([heading.strip()] + new))
    return "\n\n".join(found)


# ---------------------------------------------------------------- getting it ready
def unpack(archive, folder):
    """Unpack GitHub's zip, without the folder everything is in."""
    total = 0
    with zipfile.ZipFile(archive) as z:
        for info in z.infolist():
            parts = info.filename.split("/")[1:]
            if info.is_dir() or not parts:
                continue
            if any(p in ("", ".", "..") or re.search(r'[\\:*?"<>|]', p) for p in parts) or parts[0].lower() in KEEP_OUT:
                raise UpdateError("The new version has files that don't belong in it.")
            total += info.file_size
            if total > TOO_BIG:
                raise UpdateError("The new version is much bigger than it should be.")
            path = os.path.join(folder, *parts)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with z.open(info) as source, open(path, "wb") as target:     # (checks each file's checksum)
                shutil.copyfileobj(source, target)


def check(folder, version):
    """Is it complete, the right version, and can this Python read it?"""
    try:
        with open(os.path.join(folder, "musicapp", "__init__.py"), encoding="utf-8") as f:
            found = re.search(r'__version__ = "([\d.]+)"', f.read())
    except OSError:
        found = None
    if not found or not all(os.path.isfile(os.path.join(folder, *p)) for p in (
            ("Music Player.pyw",), ("requirements.txt",), ("musicapp", "app.py"))):
        raise UpdateError("The new version isn't complete.")
    if found.group(1) != version:
        raise UpdateError(f"This should be version {version}, but it says it's {found.group(1)}.")
    for path, _dirs, files in os.walk(folder):
        for name in files:
            if name.endswith((".py", ".pyw")):
                with open(os.path.join(path, name), "rb") as f:
                    code = f.read()
                try:
                    compile(code, name, "exec", dont_inherit=True)
                except (SyntaxError, ValueError):
                    raise UpdateError(f"The new version needs a newer Python than {sys.version.split()[0]}, "
                                      f"or it's damaged ({name}).") from None


def _modules(folder):
    try:
        with open(os.path.join(folder, "requirements.txt"), encoding="utf-8") as f:
            return {line.strip() for line in f if line.strip()}
    except OSError:
        return set()


def units(folder):
    """What's replaced as a whole: the files and folders at the top, and each plugin on its own."""
    found = []
    for name in sorted(os.listdir(folder)):
        if name.lower() in KEEP_OUT:
            continue
        if name == "plugins":
            found += [os.path.join(name, plugin) for plugin in sorted(os.listdir(os.path.join(folder, name)))]
        else:
            found.append(name)
    return found


class Updater:
    """Used by the player. Works in the background; `state` tells how it's going."""

    def __init__(self, app_dir, data_dir, version):
        self.app_dir, self.version = app_dir, version
        self.folder = os.path.join(data_dir, "update")
        self.state = "idle"      # idle, checking, newest, found, downloading, installing (modules), ready, error
        self.error = ""
        self.latest = ""         # the newest version there is
        self.news = ""
        self.progress = 0        # bytes downloaded
        self._checked = None     # when (monotonic)
        self._lock = threading.Lock()

    @property
    def set_up(self):
        return bool(REPOSITORY)

    @property
    def workshop(self):
        """Is this the folder the player is made in?"""
        return os.path.exists(os.path.join(self.app_dir, ".git"))

    @property
    def busy(self):
        return self.state in ("checking", "downloading", "installing", "ready")

    @property
    def available(self):
        return bool(self.latest) and numbers(self.latest) > numbers(self.version)

    def due(self):
        return self.set_up and not self.workshop and not self.busy and (
            self._checked is None or time.monotonic() - self._checked > EVERY)

    def _start(self, state, work):
        with self._lock:
            if self.busy or not self.set_up:
                return
            self.state, self.error = state, ""

        def run():
            try:
                work()
            except Exception as exc:
                self.error = str(exc) if isinstance(exc, UpdateError) else f"Something went wrong: {exc}"
                self.state = "error"
        threading.Thread(target=run, daemon=True, name="updater").start()

    # ------------------------------------------------------------ is there a new one?
    def check(self):
        self._checked = time.monotonic()
        self._start("checking", self._check)

    def _check(self):
        tags = json.loads(_get(f"{API}/repos/{REPOSITORY}/git/matching-refs/tags/v", 5_000_000))
        versions = [tuple(map(int, m.groups())) for tag in tags if (m := _TAG.match(str(tag.get("ref"))))]
        latest = ".".join(map(str, max(versions))) if versions else self.version
        text = ""
        if numbers(latest) > numbers(self.version):
            try:
                text = news(_get(f"{RAW}/{REPOSITORY}/v{latest}/CHANGELOG.md", 2_000_000).decode("utf-8"),
                            self.version, latest)
            except (UpdateError, UnicodeDecodeError):
                pass                 # it can be installed without the news too
        self.news, self.latest = text, latest
        self.state = "found" if self.available else "newest"

    # ------------------------------------------------------------ getting it
    def download(self):
        if self.available and not self.workshop:
            self.progress = 0
            self._start("downloading", self._download)

    def _download(self):
        version, new = self.latest, os.path.join(self.folder, "new")
        shutil.rmtree(self.folder, ignore_errors=True)
        os.makedirs(new)
        archive = os.path.join(self.folder, "new.zip")

        def progress(size):
            self.progress = size
        data = _get(f"{WEB}/{REPOSITORY}/archive/refs/tags/v{version}.zip", TOO_BIG, progress)
        with open(archive, "wb") as f:
            f.write(data)
        try:
            unpack(archive, new)
        except zipfile.BadZipFile:
            raise UpdateError("The download is damaged. Try again.") from None
        os.remove(archive)
        check(new, version)
        if _modules(new) - _modules(self.app_dir):
            self.state = "installing"
            result = subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "-r",
                                     os.path.join(new, "requirements.txt")], stdin=subprocess.DEVNULL,
                                    capture_output=True, encoding="utf-8", errors="replace", timeout=900,
                                    creationflags=NO_WINDOW)
            if result.returncode:
                print(result.stderr, file=sys.stderr)      # for the log
                raise UpdateError("The new version needs extra modules, and installing those didn't work.")
        self.state = "ready"

    def hand_over(self):
        """Start the helper that swaps the files. The player has to close right after this."""
        job = {"app": self.app_dir, "folder": self.folder, "pid": os.getpid(), "from": self.version,
               "to": self.latest, "start": [sys.executable, os.path.join(self.app_dir, "Music Player.pyw")]}
        path = os.path.join(self.folder, "job.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(job, f)
        # (-I: only Python's own modules, not the player's files next to this one.)
        subprocess.Popen([sys.executable, "-I", os.path.abspath(__file__), path], cwd=self.app_dir,
                         creationflags=NO_WINDOW)

    def result(self):
        """Called once the player has started: how the update went ({"ok", "to", "error"}), or None.
        Taking the result away also tells the helper that the new version works."""
        path = os.path.join(self.folder, "result.json")
        try:
            with open(path, encoding="utf-8") as f:
                result = json.load(f)
            os.remove(path)
            return result
        except (OSError, ValueError):
            return None


# ---------------------------------------------------------------- the helper
def _patiently(action, *args, seconds=20):
    """Windows can keep a file or folder busy for a moment after a program has closed."""
    end = time.monotonic() + seconds
    while True:
        try:
            return action(*args)
        except OSError:
            if time.monotonic() > end:
                raise
            time.sleep(0.3)


def _wait_for(pid, seconds):
    """Wait until this program has closed. False if it's still there."""
    if sys.platform != "win32":
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            try:
                os.kill(pid, 0)
            except OSError:
                return True
            time.sleep(0.2)
        return False
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32")
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = k32.OpenProcess(0x100000, False, pid)       # SYNCHRONIZE
    if not handle:
        return True                                      # closed already
    try:
        return k32.WaitForSingleObject(handle, int(seconds * 1000)) == 0
    finally:
        k32.CloseHandle(handle)


def swap(app, new, old):
    """Put the new files in place and the replaced ones in `old`. All of it, or nothing.
    Returns what was done, for swap_back."""
    done = []
    try:
        for unit in units(new):
            here, there = os.path.join(app, unit), os.path.join(old, unit)
            if os.path.lexists(here):
                os.makedirs(os.path.dirname(there), exist_ok=True)
                _patiently(os.replace, here, there)
                done.append((unit, True))
            else:
                done.append((unit, False))
            os.makedirs(os.path.dirname(here), exist_ok=True)
            _patiently(os.replace, os.path.join(new, unit), here)
    except OSError:
        swap_back(app, old, done)
        raise
    return done


def swap_back(app, old, done):
    for unit, had_old in reversed(done):
        here = os.path.join(app, unit)
        if os.path.isdir(here):
            _patiently(shutil.rmtree, here)
        elif os.path.lexists(here):
            _patiently(os.remove, here)
        if had_old:
            _patiently(os.replace, os.path.join(old, unit), here)


def apply(job):
    folder = job["folder"]
    result_path, old = os.path.join(folder, "result.json"), os.path.join(folder, "old")

    def tell(ok, error=""):
        with open(result_path, "w", encoding="utf-8") as f:
            json.dump({"ok": ok, "from": job["from"], "to": job["to"], "error": error}, f)

    def start():
        # (Output isn't sent anywhere: then the player knows it has to write errors to its log.)
        return subprocess.Popen(job["start"], cwd=job["app"], creationflags=NO_WINDOW)
    if not _wait_for(job["pid"], 90):
        tell(False, "The player didn't close, so nothing was changed.")
        return
    try:
        done = swap(job["app"], os.path.join(folder, "new"), old)
    except OSError as exc:
        tell(False, f"The files couldn't be replaced, so nothing was changed. ({exc})")
        start()
        return
    tell(True)
    player = start()
    while os.path.exists(result_path):       # the new version takes this away once it works
        if player.poll() is not None:
            time.sleep(1)
            if not os.path.exists(result_path):
                break
            swap_back(job["app"], old, done)
            tell(False, f"Version {job['to']} didn't start, so the old version was put back.")
            start()
            return
        time.sleep(0.3)
    shutil.rmtree(os.path.join(folder, "new"), ignore_errors=True)


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as file:
        apply(json.load(file))
