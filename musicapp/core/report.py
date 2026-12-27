"""Report a problem (ui/report.py): one zip with what's needed to find a problem, saved on the desktop. Nothing is sent.

In the zip: report.txt (what the user typed, when, what it's about, the versions), the logs of the player and the plugins
of the last days, plugins.txt (which plugins are on, their versions) and settings.json (the player's settings and those of
each plugin). Never anything secret: the plugins' confidential files (.dat, .bin, .key: logins, webhook links, keys, the
same list the backups leave out) are never read, and settings whose name or value looks like a key, a token or a
webhook link are left out as well. Song names are left out too, unless the user ticks them: then the logs keep them.

After a crash: data/session/running.json is there while the player runs, and is taken away when it closes. If it's
still there at the next start (and that player isn't running anymore), the player closed unexpectedly.
"""

import json
import os
import platform
import re
import sys
import time
import zipfile
from urllib.parse import quote

from .backup import SECRET
from .jsonfile import load_json, write_json

DAYS, MOST_DAYS = 3, 14
PLAYER_REPOSITORY = "https://github.com/Zerdardian/Music-App"
LEFT_OUT = "(left out)"
A_SONG = "a song"
_SECRET_NAME = re.compile(r"(token|secret|password|passwd|webhook|api_?key|\bkey$|_key\b|oauth|login|cookie|client_?secret|riot)",
                          re.IGNORECASE)
_SECRET_VALUE = re.compile(r"(discord(app)?\.com/api/webhooks/|oauth:|^RGAPI-|^[A-Za-z0-9_\-]{30,}$)")
_DATE = re.compile(r"^(\d{4}-\d\d-\d\d)\.log$")
SONG_FILES = (".mp3", ".flac", ".wav", ".ogg", ".opus", ".m4a", ".aac", ".wma", ".aiff", ".aif", ".ape", ".wv", ".mp2")


# ------------------------------------------------------------------ after a crash
def _alive(pid):
    if not pid or pid == os.getpid():
        return False
    if sys.platform == "win32":
        import ctypes
        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))     # (only to ask if it's there)
        if not handle:
            return False
        code = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(handle)
        return code.value == 259                                                 # STILL_ACTIVE
    try:
        os.kill(int(pid), 0)
        return True
    except OSError:
        return False


def last_seen(data_dir):
    """When the player last wrote something (a log or the session): about when it stopped."""
    times = []
    for folder in (os.path.join(data_dir, "logs", "app"), os.path.join(data_dir, "logs", "plugins")):
        for name in os.listdir(folder) if os.path.isdir(folder) else ():
            times.append(os.path.getmtime(os.path.join(folder, name)))
    session = os.path.join(data_dir, "session", "session.json")
    if os.path.exists(session):
        times.append(os.path.getmtime(session))
    return max(times) if times else 0


def started(data_dir, version):
    """Note that the player runs. Returns when the last one stopped if it closed unexpectedly, else None."""
    path = os.path.join(data_dir, "session", "running.json")
    before = load_json(path, None)
    crashed = None
    if isinstance(before, dict) and not _alive(before.get("pid")):
        crashed = last_seen(data_dir) or before.get("since") or time.time()
    write_json(path, {"pid": os.getpid(), "since": time.time(), "version": version})
    return crashed


def closed(data_dir):
    """The player closes as it should (only this player's note is taken away)."""
    path = os.path.join(data_dir, "session", "running.json")
    note = load_json(path, None)
    if isinstance(note, dict) and note.get("pid") == os.getpid():
        try:
            os.remove(path)
        except OSError:
            pass


class Choices:
    """data/session/report.json: "Never ask" after a crash, and how many days of logs."""

    def __init__(self, data_dir):
        self.path = os.path.join(data_dir, "session", "report.json")
        data = load_json(self.path, {})
        self.never_ask = bool(data.get("never_ask"))
        days = data.get("days")
        self.days = days if isinstance(days, int) and 1 <= days <= MOST_DAYS else DAYS

    def save(self):
        write_json(self.path, {"never_ask": self.never_ask, "days": self.days})


# ------------------------------------------------------------------ leaving things out
def without_secrets(value, name=""):
    """Settings with everything that looks secret left out."""
    if isinstance(value, dict):
        return {k: (LEFT_OUT if _SECRET_NAME.search(str(k)) and v not in (None, "", [], {}, False, True)
                    and not isinstance(v, (int, float)) else without_secrets(v, str(k))) for k, v in value.items()}
    if isinstance(value, list):
        return [without_secrets(v, name) for v in value]
    if isinstance(value, str) and _SECRET_VALUE.search(value.strip()):
        return LEFT_OUT
    return value


def _trie_pattern(words):
    """One regex for many words that branches letter by letter (a plain a|b|c… tries every word at every place)."""
    trie = {}
    for word in words:
        node = trie
        for char in word:
            node = node.setdefault(char, {})
        node[""] = True

    def pattern(node):
        ends = "" in node
        parts = [re.escape(char) + pattern(child) for char, child in sorted(node.items()) if char]
        if not parts:
            return ""
        body = parts[0] if len(parts) == 1 and not ends else "(?:" + "|".join(parts) + ")"
        return body + "?" if ends else body
    return re.compile(pattern(trie))


class SongNames:
    """Takes song names out of a text: song files (any path or file name with a music extension) and the titles of the
    library's songs (of 4 letters or more).

    It runs on a thread next to the window, and Python's regular expressions hold the interpreter while they search: so a
    text is done in pieces of a few thousand letters, line by line, with a pause between them for the window and the player
    (a song name never goes over a line, so the result is the same as in one go)."""

    PIECE = 1500

    def __init__(self, meta, home=None):
        """meta: {path: tags} or a list of tags (a copy, taken where the library is kept)."""
        tags = meta.values() if isinstance(meta, dict) else meta
        titles = {t.strip() for m in tags for t in [(m or {}).get("title") or ""] if len(t.strip()) >= 4}
        self._lines = not any("\n" in t or "\r" in t for t in titles)     # (else: in one go, as a title goes over a line)
        self._names = _names_pattern(titles)
        ext = "(?:" + "|".join(re.escape(e) for e in SONG_FILES) + r")\b"
        self._files = re.compile(r"[A-Za-z]:[\\/](?:[^\\/\n\"'<>|*?:]+[\\/])*[^\\/\n\"'<>|*?:]*?" + ext       # H:\Music\A b\01 c.mp3
                                 + r"|[^\s\"'<>|*?]*?[^\\/\s\"'<>|*?:]+" + ext, re.IGNORECASE)                 # song.mp3
        self._home = home or os.path.expanduser("~")

    def __call__(self, text):
        done, turn = [], time.perf_counter()
        for piece in (_pieces(text, self.PIECE) if self._lines else [text]):
            piece = self._song_files(piece)
            if self._names is not None:
                piece = self._names.sub(A_SONG, piece)
            done.append(piece)
            if time.perf_counter() - turn > 0.004:          # (the window's and the player's turn)
                time.sleep(0.001)
                turn = time.perf_counter()
        return without_home("".join(done), self._home)


    def _song_files(self, text):
        """The song files out, only in the lines that have a music extension (the pattern takes long on a long line
        without spaces, and it never goes over a line: the result is the same)."""
        lower = text.lower()
        if not any(ext in lower for ext in SONG_FILES):
            return text
        return "".join(self._files.sub(A_SONG, line) if any(ext in line.lower() for ext in SONG_FILES) else line
                       for line in text.splitlines(True))


_KEPT = {}


def _names_pattern(titles):
    """The pattern for these titles (None for none). Making it makes millions of small things: Python's clean-up of those
    would stop the other threads for a moment each time, so it waits until it's done. The last one is kept: the next
    report with the same library doesn't make it again."""
    if not titles:
        return None
    key = hash(tuple(sorted(titles)))
    if key not in _KEPT:
        import gc
        was = gc.isenabled()
        gc.disable()
        try:
            _KEPT.clear()
            _KEPT[key] = _trie_pattern(sorted(titles))
        finally:
            if was:
                gc.enable()
    return _KEPT[key]


def _pieces(text, size):
    """The text in pieces of about `size` letters that end at the end of a line (a longer line is a piece of its own)."""
    start, end = 0, len(text)
    while start < end:
        cut = text.rfind("\n", start, start + size)
        cut = end if start + size >= end else (cut + 1 if cut >= start else (text.find("\n", start + size) + 1 or end))
        yield text[start:cut]
        start = cut


def without_home(text, home=None):
    """The user's own folder (with their Windows name in it) as %USERPROFILE%."""
    home = home or os.path.expanduser("~")
    for form in {home, home.replace("\\", "/"), home.replace("\\", "\\\\")}:
        if len(form) > 3:
            text = re.sub(re.escape(form), "%USERPROFILE%", text, flags=re.IGNORECASE)
    return text


# ------------------------------------------------------------------ what's in the zip
def log_files(data_dir, days):
    """[(name in the zip, path)] of the logs of the last `days` days."""
    since = time.strftime("%Y-%m-%d", time.localtime(time.time() - (days - 1) * 86400))
    found = []
    for kind in ("app", "plugins"):
        folder = os.path.join(data_dir, "logs", kind)
        for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else ():
            date = _DATE.match(name)
            if date and date[1] >= since:
                found.append((f"logs/{kind}/{name}", os.path.join(folder, name)))
    return found


def versions(app_version, plugins):
    """Lines with the versions of the player, Python, Windows and the plugins."""
    lines = [f"Music Player {app_version}", f"Python {platform.python_version()}",
             f"{platform.system()} {platform.release()} ({platform.version()})"]
    return lines


def plugins_text(plugins):
    """plugins: [(id, name, version, on, author)]"""
    lines = ["Plugins (on/off, version):", ""]
    for pid, name, version, on, author in sorted(plugins, key=lambda p: p[1].casefold()):
        lines.append(f"{'on ' if on else 'off'}  {name} {version}  ({pid}{', by ' + author if author else ''})")
    return "\n".join(lines) + "\n"


def read_settings(data_dir):
    """{"player": its settings, "plugins": {id: settings}}, with secrets left out. Confidential files are never read."""
    out = {"player": without_secrets(load_json(os.path.join(data_dir, "settings", "settings.json"), {})), "plugins": {}}
    folder = os.path.join(data_dir, "plugins")
    for pid in sorted(os.listdir(folder)) if os.path.isdir(folder) else ():
        path = os.path.join(folder, pid, "settings.json")
        if os.path.isfile(path) and not path.lower().endswith(SECRET):
            out["plugins"][pid] = without_secrets(load_json(path, {}))
    return out


def contents(data_dir, text, when, about, days, app_version, plugins, songs=None):
    """{name in the zip: its text}, in order. songs: a SongNames to take song names out with (None: they stay)."""
    clean = songs or without_home
    files = {}
    report = ["What happened?", text.strip() or "(nothing typed)", "", f"About when: {when}", f"It's about: {about}", "",
              *versions(app_version, plugins), "", f"Made {time.strftime('%Y-%m-%d %H:%M')}; logs of the last {days} days; "
              f"song names {'left out' if songs else 'in'}."]
    files["report.txt"] = clean("\n".join(report) + "\n")
    for name, path in log_files(data_dir, days):
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                files[name] = clean(f.read())
        except OSError:
            pass
    files["plugins.txt"] = plugins_text(plugins)
    files["settings.json"] = clean(json.dumps(read_settings(data_dir), indent=2, ensure_ascii=False))
    return files


def describe(name):
    """What a file in the zip is, for Look inside…"""
    if name == "report.txt":
        return "what you typed, versions"
    if name == "plugins.txt":
        return "on/off, versions"
    if name == "settings.json":
        return "without anything secret"
    return ""


def zip_name(folder, day=None):
    day = day or time.strftime("%Y-%m-%d")
    path, n = os.path.join(folder, f"Music Player problem {day}.zip"), 2
    while os.path.exists(path):
        path = os.path.join(folder, f"Music Player problem {day} ({n}).zip")
        n += 1
    return path


def save(files, folder):
    """Write the zip into folder; returns its path."""
    path = zip_name(folder)
    part = path + ".part"
    with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in files.items():
            z.writestr(name, text)
    os.replace(part, path)
    return path


def desktop():
    """The user's desktop (also when Windows keeps it in OneDrive)."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes
        buffer = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buffer) == 0 and os.path.isdir(buffer.value):
            return buffer.value
    return os.path.join(os.path.expanduser("~"), "Desktop")


def github_link(text, when, about, version_lines, repository=None):
    """A new report on GitHub, with what the user typed filled in (they add the zip themselves)."""
    repository = (repository or PLAYER_REPOSITORY).rstrip("/")
    first = (text.strip().splitlines() or ["A problem"])[0]
    title = first if len(first) <= 80 else first[:77] + "…"
    body = "\n".join([text.strip(), "", f"**About when:** {when}", f"**It's about:** {about}", "", "**Versions:**",
                      *(f"- {line}" for line in version_lines), "",
                      "(The zip from Report a problem is on my desktop: drag it in here.)"])
    return f"{repository}/issues/new?title={quote(title)}&body={quote(without_home(body))}"
