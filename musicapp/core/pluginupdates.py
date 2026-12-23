"""New versions of downloaded plugins.

A plugin says in its plugin.json where it lives on GitHub ("repository": "https://github.com/…"). The player reads the
plugin.json there, and if that has a higher version, the user can update with a button. If the user ticked "Update by
itself" for that plugin, the new version is downloaded right away, and put in place at the next start of the player,
before any plugin runs: so nothing stops in the middle of a stream.

Everything here runs on the app's thread, except _look() and _get_it().
"""

import json
import os
import queue
import re
import shutil
import threading
import time
from typing import NamedTuple

from .addplugin import AddError
from .updater import RAW, WEB, UpdateError, _get

EVERY = 3600                # seconds between looking by itself (GitHub can be a few minutes behind)
AGAIN = 10 * 60             # the same when the page with plugins is opened
TOO_BIG = 200_000_000       # bytes of a zip file
NEWS = 700                  # characters of what's new, at most
_REPOSITORY = re.compile(r"https://github\.com/([A-Za-z0-9-]{1,39})/([A-Za-z0-9._-]{1,100}?)(?:\.git)?/?$")
# Where plugins of the player's maker went, for versions that don't say so yet.
HOMES = {"youtube": "Zerdardian/Music-App-Youtube", "soundeffects": "Zerdardian/Music-App-SoundEffects"}
MAKER = "zerdardian"         # the player's maker on GitHub: see is_ours()


def repository(text):
    """"Owner/Name" of a link to GitHub, or ""."""
    found = _REPOSITORY.match(text.strip()) if isinstance(text, str) else None
    return f"{found[1]}/{found[2]}" if found and found[2] not in (".", "..") else ""


def home(info):
    return repository(info.repository) or HOMES.get(info.id, "")


def is_ours(info):
    """A plugin of the player's maker, from a GitHub repository of their own."""
    return home(info).partition("/")[0].casefold() == MAKER


def numbers(version):
    """(1, 2) for "1.2.0": so 1.2 and 1.2.0 are the same."""
    found = [int(n) for n in re.findall(r"\d+", str(version)[:40])[:4]]
    while found and not found[-1]:
        found.pop()
    return tuple(found)


def news(changelog, since, until):
    """What's new after version `since`, from a CHANGELOG.md with a heading, or a bold line, that starts with a version."""
    parts = re.split(r"^(?:#+ *\[?v?|\*\*v?)(\d+(?:\.\d+)+)", changelog.replace("\r\n", "\n"), flags=re.MULTILINE)
    found = []
    for version, text in zip(parts[1::2], parts[2::2]):
        if numbers(since) < numbers(version) <= numbers(until):
            found.append(text.partition("\n")[2].split("\n## ")[0].strip())
    text = "\n".join(filter(None, found))
    return text if len(text) <= NEWS else text[:NEWS].rsplit(None, 1)[0] + " …"


class Found(NamedTuple):
    """A newer version of a plugin."""
    version: str
    news: str
    needs: str              # the player it needs, "" if any
    by_itself: bool         # can it be installed without asking? (Not if it moved, or needs other modules.)


class PluginUpdates:
    def __init__(self, plugins, data_dir):
        self._plugins = plugins                 # the PluginManager
        self._folder = os.path.join(data_dir, "plugin_updates")
        self.auto = set()                       # ids of plugins that update by themselves (saved in the settings)
        self.looking = False
        self.getting = set()                    # ids of those that are being downloaded
        self.wrong = {}                         # id -> why looking or downloading didn't work
        self._found = {}                        # id -> Found
        self._asked = set()                     # ids the user wants now: see take()
        self._last = None                       # when we looked (monotonic)
        self._answers = queue.Queue()           # from the threads

    # ------------------------------------------------------------ what there is
    def newer(self, info):
        """The newer version there is of a plugin, or None."""
        found = self._found.get(info.id)
        return found if found is not None and not info.standard and numbers(found.version) > numbers(info.version) else None

    def waiting(self, info):
        """Is it downloaded, and put in place at the next start?"""
        return info.id in self.auto and self.newer(info) is not None and os.path.isfile(self.file(info.id))

    def file(self, pid):
        return os.path.join(self._folder, pid + ".zip")

    def _theirs(self):
        """The downloaded plugins that say where they live. (Not one whose folder is a link: somebody's making that.)"""
        return [info for info in self._plugins.plugins.values() if not info.standard and not info.lookalike and home(info)
                and not (os.path.islink(info.folder) or os.path.isjunction(info.folder))]

    # ------------------------------------------------------------ looking
    def due(self, after=EVERY):
        return not self.looking and (self._last is None or time.monotonic() - self._last > after)

    def look(self):
        if self.looking:
            return
        self._last = time.monotonic()
        jobs = [(info.id, info.version, home(info), os.path.basename(info.folder)) for info in self._theirs()]
        if jobs:
            self.looking = True
            threading.Thread(target=self._look, args=(jobs,), daemon=True, name="plugin-updates").start()

    def _look(self, jobs):
        for pid, version, where, folder in jobs:
            try:
                manifest = self._manifest(pid, where, folder)
                found, text = str(manifest.get("version") or "")[:40], ""
                if numbers(found) > numbers(version):
                    try:
                        text = news(_get(f"{RAW}/{where}/HEAD/CHANGELOG.md", 2_000_000).decode("utf-8"), version, found)
                    except (UpdateError, UnicodeDecodeError):
                        pass                    # (it doesn't have to tell)
                self._answers.put(("found", pid, (where, manifest, text)))
            except UpdateError as exc:
                self._answers.put(("wrong", pid, str(exc)))
            except Exception as exc:            # (such as a plugin.json that can't be read)
                self._answers.put(("wrong", pid, f"Its page on GitHub can't be read: {exc}"))
        self._answers.put(("looked", "", None))

    @staticmethod
    def _manifest(pid, where, folder):
        """The plugin.json there: at the top, or in a folder with the name of the plugin."""
        for path in dict.fromkeys(("plugin.json", f"{pid}/plugin.json", f"{folder}/plugin.json")):
            if not re.fullmatch(r"[A-Za-z0-9._/-]+", path):
                continue
            try:
                manifest = json.loads(_get(f"{RAW}/{where}/HEAD/{path}", 200_000).decode("utf-8"))
            except UpdateError as exc:
                if exc.code != 404:
                    raise
                continue
            if isinstance(manifest, dict) and manifest.get("id") == pid:
                return manifest
        raise UpdateError("It can't be found on GitHub any more.")

    # ------------------------------------------------------------ getting one
    def get(self, info, asked=False):
        """Download the new version. asked: the user wants it now, see take()."""
        pid = info.id
        if asked:
            self._asked.add(pid)
        if pid in self.getting:
            return
        self.wrong.pop(pid, None)
        self.getting.add(pid)
        threading.Thread(target=self._get_it, args=(pid, home(info)), daemon=True, name="plugin-update").start()

    def _get_it(self, pid, where):
        path = self.file(pid)
        try:
            data = _get(f"{WEB}/{where}/archive/HEAD.zip", TOO_BIG)
            os.makedirs(self._folder, exist_ok=True)
            with open(path + ".tmp", "wb") as f:
                f.write(data)
            os.replace(path + ".tmp", path)
            self._answers.put(("got", pid, None))
        except UpdateError as exc:
            self._answers.put(("not got", pid, str(exc)))
        except OSError as exc:
            self._answers.put(("not got", pid, f"The update can't be saved: {exc.strerror or exc}"))

    def take(self):
        """(id, zip file) of one that the user wanted right now and that's downloaded, or None."""
        for pid in self._asked:
            if pid not in self.getting:
                self._asked.discard(pid)
                return (pid, self.file(pid)) if pid not in self.wrong else None
        return None

    def forget(self, pid):
        """It's installed, or the user doesn't want it: the download isn't needed any more."""
        try:
            os.remove(self.file(pid))
        except OSError:
            pass

    # ------------------------------------------------------------ on the app's thread, all the time
    def pump(self):
        """What the threads found. Returns None if nothing changed, or else the ids of plugins with a new version that the
        user doesn't know about yet."""
        new, changed = [], False
        while not self._answers.empty():
            kind, pid, what = self._answers.get()
            changed, info = True, self._plugins.plugins.get(pid)
            if kind == "looked":
                self.looking = False
            elif kind in ("wrong", "not got"):
                self.getting.discard(pid)
                self.wrong[pid] = what
                self._plugins.log(f"[{pid}] looking for a new version: {what}")
            elif kind == "got":
                self.getting.discard(pid)
            elif info is not None:
                self.wrong.pop(pid, None)
                before, self._found[pid] = self._found.get(pid), self._read(*what)
                if self.newer(info) and (before is None or before.version != self._found[pid].version):
                    new.append(pid)
                    self.forget(pid)            # (an older one, that was waiting)
                self._by_itself(info)
        return new if changed else None

    def _read(self, where, manifest, text):
        info = self._plugins.read(manifest)
        moved = home(info) != where
        return Found(info.version[:40], text, info.min_app_version[:20] if info.needs_newer() else "",
                     not moved and not info.problem())

    def may_by_itself(self, info):
        """Only if the user ticked that, and said yes to the files it has now."""
        found = self.newer(info)
        return found is not None and found.by_itself and info.id in self.auto and self._plugins.may_run(info)

    def _by_itself(self, info):
        if self.may_by_itself(info) and not self.waiting(info):
            self.get(info)

    def set_auto(self, info, on):
        (self.auto.add if on else self.auto.discard)(info.id)
        if on:
            self._by_itself(info)
        elif info.id not in self._asked:
            self.forget(info.id)

    # ------------------------------------------------------------ when the player starts
    def install(self):
        """Put the ones in place that were downloaded last time, before the plugins start. Returns their names."""
        plugins, done = self._plugins, []
        try:
            files = sorted(os.listdir(self._folder))
        except OSError:
            return done
        for file in files:
            pid = file.removesuffix(".zip")
            info = plugins.plugins.get(pid)
            if pid != file and info is not None and pid in self.auto and not info.standard and plugins.may_run(info):
                try:
                    new = plugins.unpack(os.path.join(self._folder, file))
                    if new.info.id != pid or numbers(new.info.version) <= numbers(info.version) or \
                            home(new.info) != home(info) or new.info.problem():
                        plugins.forget(new)
                    else:
                        now = plugins.add(new)
                        plugins.trust(now)      # (also if it's off now: it's the update the user wanted)
                        done.append(f"{now.name} {now.version}")
                except AddError as exc:
                    plugins.log(f"[{pid}] couldn't update by itself: {exc}. {exc.text}")
        shutil.rmtree(self._folder, ignore_errors=True)
        return done
