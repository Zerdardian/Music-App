"""Backups of the user's data: one zip per backup, in a folder the user chooses.

In it: the song list, music folders, playlists, favourites, history, stats, settings, artist info, own
themes, plugin settings, and what took hours to measure (loudness). Not in it: the music itself, what the player
makes again by itself (tags, small covers), logs, and anything confidential: logins, webhook links and keys (the .dat, .bin
and .key files of plugins). A backup only says which of those there were (their names), so that after restoring the player
can tell what to fill in again (see secrets_in and last_secrets).

"Settings only" (settings_only) is a smaller file for another computer: the settings, themes, layouts and plugin settings,
and if chosen the playlists. Restoring it changes only those.

Made once a day, and by hand. Restoring gets the files ready in data/restore; they're put in place
when the player starts again (apply_restore), because a running player would save over them.
"""

import json
import os
import re
import shutil
import threading
import time
import zipfile

LIBRARY = {"songs.json", "folders.json", "favourites.json", "history.json", "listens.jsonl", "added.json",
           "removed.json", "hidden.json", "not_duplicates.json", "loudness.json",
           "smart_playlists.json", "artists.json", "checkup.json",
           "series.json", "moods.json", "games.json", "shuffle_rounds.json"}
DEFAULT_FOLDER = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "Music Player", "Backups")
EVERY = 24 * 3600        # seconds between automatic backups
AGAIN = 3600             # and after one that didn't work
KEEP_DAYS, KEEP_MONTHS, KEEP_SAFETY = 14, 12, 5
TOO_BIG = 500_000_000    # bytes, of everything in a backup
PLUGIN_FILE = 10_000_000          # bigger plugin files are left out
AUTO, BY_HAND, SAFETY = "", "by hand", "before restoring"
SECRET = (".dat", ".bin", ".key")           # files of plugins that are confidential: never in a backup
last_secrets = []                           # after apply_restore: the confidential files that were there when that backup was made
_NAME = re.compile(r"^Music Player (\d{4}-\d\d-\d\d \d\d\.\d\d\.\d\d)(?: \((by hand|before restoring)\))?\.zip$")


class BackupError(Exception):
    """Something to tell the user."""


def covered(name):
    """Does this file (its path inside data, with /) belong in a backup?"""
    parts = name.split("/")
    if any(p in ("", ".", "..") or re.search(r'[\\:*?"<>|\x00-\x1f]', p) for p in parts):
        return False
    if len(parts) == 2:
        folder, file = parts
        return (folder == "library" and file in LIBRARY) \
            or (folder in ("playlists", "themes", "layouts") and file.endswith(".json")) \
            or name in ("settings/settings.json", "session/session.json")
    if len(parts) == 3 and parts[:2] == ["library", "artist_pictures"]:
        return parts[2].endswith(".jpg")          # pictures given to artists (core/artistinfo.py)
    if len(parts) == 4 and parts[:3] == ["plugins", "obs", "styles"]:
        return parts[3].endswith(".json")         # the user's own styles for OBS (plugins/obs/styles.py)
    return len(parts) == 3 and parts[0] == "plugins" and not parts[2].lower().endswith(SECRET + (".tmp", ".damaged"))


def secrets_in(data_dir):
    """The confidential files of plugins that are there now: ["plugins/twitch/login.dat", …] (only their names)."""
    found, plugins = [], os.path.join(data_dir, "plugins")
    for plugin in sorted(os.listdir(plugins)) if os.path.isdir(plugins) else ():
        folder = os.path.join(plugins, plugin)
        for file in sorted(os.listdir(folder)) if os.path.isdir(folder) else ():
            if file.lower().endswith(SECRET) and os.path.isfile(os.path.join(folder, file)):
                found.append(f"plugins/{plugin}/{file}")
    return found


def settings_only(files, playlists=False):
    """Of everything in a backup: only the settings, themes, layouts and plugin settings (and the playlists)."""
    keep = ("settings/", "themes/", "layouts/", "plugins/") + (("playlists/",) if playlists else ())
    return {name: content for name, content in files.items() if name.startswith(keep) and name != "session/session.json"}


def read_data(data_dir):
    """{name: contents} of everything that belongs in a backup."""
    found = {}
    for base, folders, files in os.walk(data_dir):
        inside = os.path.relpath(base, data_dir).replace(os.sep, "/")
        if inside == ".":
            folders[:] = [f for f in folders if f in ("library", "playlists", "themes", "layouts", "settings", "session", "plugins")]
            continue
        for file in files:
            name, path = f"{inside}/{file}", os.path.join(base, file)
            if covered(name) and not (name.startswith("plugins/") and os.path.getsize(path) > PLUGIN_FILE):
                with open(path, "rb") as f:
                    found[name] = f.read()
    return found


def write_backup(folder, kind, files, about):
    """Returns the path. All or nothing: a half backup never gets the name of a real one."""
    when = time.strftime("%Y-%m-%d %H.%M.%S")
    path = os.path.join(folder, f"Music Player {when}{f' ({kind})' if kind else ''}.zip")
    return write_file(path, files, about, when)


def write_file(path, files, about, when=None):
    """A backup (or a file of settings only) at this path. Returns the path."""
    when, folder = when or time.strftime("%Y-%m-%d %H.%M.%S"), os.path.dirname(path) or "."
    part = path + ".part"
    try:
        os.makedirs(folder, exist_ok=True)
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("backup.json", json.dumps({"app": "Music Player", "made": when, **about}))
            for name, content in files.items():
                z.writestr(name, content)
        with zipfile.ZipFile(part) as z:            # can it be read back?
            if z.testzip() is not None or len(z.namelist()) != len(files) + 1:
                raise BackupError("The backup couldn't be read back. Is something wrong with the drive?")
        os.replace(part, path)
    except (OSError, zipfile.BadZipFile) as exc:
        raise BackupError(f"The backup couldn't be saved in {folder} ({getattr(exc, 'strerror', None) or exc}).") from exc
    finally:
        try:
            os.remove(part)
        except OSError:
            pass
    return path


def find_backups(folder):
    """[(when "2026-12-13 01.30.00", kind, path)], newest first."""
    try:
        names = os.listdir(folder)
    except OSError:
        return []
    found = [(m.group(1), m.group(2) or AUTO, os.path.join(folder, n)) for n in names if (m := _NAME.match(n))]
    return sorted(found, reverse=True)


def too_many(backups):
    """The ones that can go: of the automatic ones, the last 14 stay and the last one of each of 12
    months. Those made by hand always stay."""
    auto = [b for b in backups if b[1] == AUTO]
    keep, months = set(auto[:KEEP_DAYS]), set()
    for backup in auto:
        month = backup[0][:7]
        if month not in months and len(months) < KEEP_MONTHS:
            months.add(month)
            keep.add(backup)
    return [b for b in auto if b not in keep] + [b for b in backups if b[1] == SAFETY][KEEP_SAFETY:]


def about_backup(path):
    """What's written in backup.json, or {}."""
    try:
        with zipfile.ZipFile(path) as z:
            about = json.loads(z.read("backup.json"))
        return about if isinstance(about, dict) and about.get("app") == "Music Player" else {}
    except (OSError, KeyError, ValueError, zipfile.BadZipFile, RuntimeError):
        return {}


def read_backup(path, version):
    """(about, {name: contents}), checked."""
    about = about_backup(path)
    if not about:
        raise BackupError("This isn't a backup of the player, or it's damaged.")
    numbers = [tuple(int(n) for n in re.findall(r"\d+", str(v))[:3]) for v in (about.get("version", "0"), version)]
    if numbers[0] > numbers[1]:
        raise BackupError(f"This backup was made by a newer version ({about['version']}). Update the player first.")
    files = {}
    try:
        with zipfile.ZipFile(path) as z:
            if sum(i.file_size for i in z.infolist()) > TOO_BIG:
                raise BackupError("This file is much bigger than a backup should be.")
            for name in z.namelist():
                if name != "backup.json" and covered(name):
                    files[name] = z.read(name)           # (checks the checksum too)
                    if name.endswith(".json"):
                        json.loads(files[name])
    except (OSError, ValueError, zipfile.BadZipFile, RuntimeError) as exc:
        raise BackupError("This backup is damaged. Choose another one.") from exc
    if "settings/settings.json" not in files:
        raise BackupError("This backup isn't complete. Choose another one.")
    if about.get("only") == "settings":
        files = settings_only(files, playlists=True)        # (whatever else is in it)
    return about, files


# ---------------------------------------------------------------- restoring
def prepare_restore(data_dir, files, about, keep_settings):
    """Get the files ready; the next start of the player puts them in place.
    keep_settings: settings that stay as they are now (where the backups go)."""
    settings = json.loads(files["settings/settings.json"])
    settings.update(keep_settings)
    files = {**files, "settings/settings.json": json.dumps(settings, indent=1, ensure_ascii=False).encode("utf-8")}
    staged = os.path.join(data_dir, "restore")
    shutil.rmtree(staged, ignore_errors=True)
    for name, content in files.items():
        path = os.path.join(staged, "files", *name.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(content)
    ready = os.path.join(staged, "ready.json")      # last: without it, nothing happens
    with open(ready + ".tmp", "w", encoding="utf-8") as f:
        json.dump({"made": about.get("made", ""), "names": sorted(files), "only": about.get("only", ""),
                   "secrets": [s for s in about.get("secrets", []) if isinstance(s, str)]}, f)
    os.replace(ready + ".tmp", ready)


def apply_restore(data_dir):
    """Called before the player reads its data. Returns when the restored backup was made, or None.
    If the PC stops halfway, the next start just does it again."""
    staged = os.path.join(data_dir, "restore")
    ready = os.path.join(staged, "ready.json")
    try:
        with open(ready, encoding="utf-8") as f:
            todo = json.load(f)
        names = set(todo["names"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    for name in names:
        source, target = os.path.join(staged, "files", *name.split("/")), os.path.join(data_dir, *name.split("/"))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copyfile(source, target + ".tmp")
        os.replace(target + ".tmp", target)
    # What wasn't there when the backup was made, such as a newer playlist. (Plugins, own themes and layouts stay; and
    # everything else after only settings.)
    for folder in ("library", "playlists") if todo.get("only") != "settings" else ():
        path = os.path.join(data_dir, folder)
        for file in os.listdir(path) if os.path.isdir(path) else ():
            if covered(f"{folder}/{file}") and f"{folder}/{file}" not in names:
                os.remove(os.path.join(path, file))
    os.remove(ready)
    shutil.rmtree(staged, ignore_errors=True)
    last_secrets[:] = [s for s in todo.get("secrets") or [] if isinstance(s, str) and covered_secret(s)
                       and not os.path.exists(os.path.join(data_dir, *s.split("/")))]
    return todo.get("made") or "?"


def covered_secret(name):
    parts = name.split("/")
    return len(parts) == 3 and parts[0] == "plugins" and parts[2].lower().endswith(SECRET) and \
        not any(p in ("", ".", "..") or re.search(r'[\\:*?"<>|\x00-\x1f]', p) for p in parts)


class Backups:
    """Used by the player. Writing and looking happen in the background."""

    def __init__(self, data_dir, version):
        self.data_dir, self.version = data_dir, version
        self.auto = True
        self.folder = DEFAULT_FOLDER
        self.busy = False
        self.error = ""
        self.items = []          # [(when, kind, path, about, size)], newest first
        self.looked = False      # has the folder been looked at?
        self._try_after = 0.0    # (monotonic) not before this
        self._lock = threading.Lock()

    @property
    def same_drive(self):
        drives = [os.path.splitdrive(os.path.abspath(p))[0].casefold() for p in (self.folder, self.data_dir)]
        return drives[0] == drives[1]

    def settings(self):
        return {"auto": self.auto, "folder": self.folder}

    def load_settings(self, saved):
        if isinstance(saved, dict):
            self.auto = bool(saved.get("auto", True))
            if isinstance(saved.get("folder"), str) and saved["folder"]:
                self.folder = saved["folder"]

    def change_folder(self, folder):
        self.folder = os.path.normpath(folder)
        self.error, self.items, self.looked, self._try_after = "", [], False, 0.0
        self.look()

    def due(self):
        """Is it time for an automatic backup? (Looks in the folder first.)"""
        if not self.auto or self.busy or time.monotonic() < self._try_after:
            return False
        if not self.looked:
            self.look()
            return False
        last = next((when for when, kind, *_ in self.items if kind == AUTO), None)
        if last is None:
            return True
        age = time.time() - time.mktime(time.strptime(last, "%Y-%m-%d %H.%M.%S"))
        return age >= EVERY or age < -EVERY          # (or the clock was wrong)

    def _look(self, folder):
        known = {item[2]: item for item in self.items}
        items = []
        for when, kind, path in find_backups(folder):
            try:
                items.append(known.get(path) or (when, kind, path, about_backup(path), os.path.getsize(path)))
            except OSError:
                pass
        if folder == self.folder:
            self.items, self.looked = items, True

    def _run(self, work):
        def run():
            with self._lock:
                try:
                    work()
                except BackupError as exc:
                    self.error, self._try_after = str(exc), time.monotonic() + AGAIN
                except Exception as exc:
                    self.error, self._try_after = f"Something went wrong: {exc}", time.monotonic() + AGAIN
                finally:
                    self.busy = False
        self.busy = True
        threading.Thread(target=run, daemon=True, name="backup").start()

    def look(self):
        folder = self.folder
        self._run(lambda: self._look(folder))

    def settings_file(self, path, about, plugins=True, playlists=False):
        """Settings only, to a file of the user's (for another computer). Raises BackupError."""
        with self._lock:
            try:
                files = settings_only(read_data(self.data_dir), playlists)
            except OSError as exc:
                raise BackupError(f"Your data couldn't be read ({exc.strerror}).") from exc
            if not plugins:
                files = {n: c for n, c in files.items() if not n.startswith("plugins/")}
            write_file(path, files, {"version": self.version, **about, "only": "settings", "secrets": secrets_in(self.data_dir) if plugins else []})

    def make(self, kind, about, wait=False):
        """Make a backup of what's on disk now (so save first). wait: don't return before it's done,
        and raise BackupError if it fails. (Reading is quick; it happens here, so the player can't
        be saving at the same time.)"""
        about, folder = {"version": self.version, **about}, self.folder
        try:
            files = read_data(self.data_dir)
            about["secrets"] = secrets_in(self.data_dir)       # (only their names: not what's in them)
        except OSError as exc:
            self.error, self._try_after = f"Your data couldn't be read ({exc.strerror}).", time.monotonic() + AGAIN
            if wait:
                raise BackupError(self.error) from exc
            return

        def work():
            write_backup(folder, kind, files, about)
            self.error = ""
            for _when, _kind, path in too_many(find_backups(folder)):
                try:
                    os.remove(path)
                except OSError:
                    pass
            self._look(folder)
        if wait:
            with self._lock:
                work()
        else:
            self._run(work)
