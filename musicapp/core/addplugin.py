"""Adding a plugin from the zip file the user downloaded.

Nothing of the plugin runs here. The zip is unpacked next to the plugins folder first (in
data/adding), and only goes into the plugins folder when everything about it is right.
"""

import json
import os
import re
import shutil
import stat
import time
import zipfile
import zlib

TOO_BIG = 500_000_000       # bytes, unpacked
TOO_MANY = 10_000           # files
DEEPEST = 2                 # folders around plugin.json: GitHub's zips have one, and the plugin can be in a folder there
_DEVICE = re.compile(r"(con|prn|aux|nul|conin\$|conout\$|com[0-9¹²³]|lpt[0-9¹²³])\s*(\.|$)", re.IGNORECASE)
_SKIP = {"__pycache__", "__macosx", ".git"}


class AddError(Exception):
    """Why it can't be added: a title and one line about it, for the user."""

    def __init__(self, title, text):
        super().__init__(title)
        self.title, self.text = title, text


def _damaged():
    return AddError("The zip file is damaged", "Download it again.")


def _safe(part):
    """Can this be the name of a file or folder in Windows, and nothing else than that?"""
    return not (part in ("", ".", "..") or part[-1] in ". " or re.search(r'[\\/:*?"<>|\x00-\x1f]', part)
                or _DEVICE.match(part))


def _files(z):
    """{path as a tuple: ZipInfo} of everything in it."""
    found, seen = {}, set()
    for info in z.infolist():
        parts = tuple(info.filename.rstrip("/").split("/"))
        if not all(map(_safe, parts)) or stat.S_ISLNK(info.external_attr >> 16):
            raise AddError("This zip file isn't safe", "It wants to put files outside its own folder, or has names that "
                           "Windows can't use. Nothing was added.")
        if info.is_dir() or any(p.lower() in _SKIP for p in parts):
            continue
        key = tuple(p.lower() for p in parts)
        if key in seen:
            raise _damaged()        # (two files with one name: which one is it?)
        seen.add(key)
        found[parts] = info
    if any(key[:i] in seen for key in seen for i in range(1, len(key))):
        raise _damaged()            # a file and a folder with one name
    return found


def _plugin_folder(files):
    """Where in the zip the plugin is: the folder with plugin.json and plugin.py."""
    here = [parts[:-1] for parts in files if parts[-1] == "plugin.json" and len(parts) <= DEEPEST + 1]
    if not here:
        raise AddError("This isn't a plugin for Music Player", "There's no plugin.json in the zip file.")
    top = min(map(len, here))
    here = [folder for folder in here if len(folder) == top]
    if len(here) > 1:
        raise AddError("There's more than one plugin in it", "Unpack the zip file, and make a zip of each plugin's folder.")
    if here[0] + ("plugin.py",) not in files:
        raise AddError("This isn't a plugin for Music Player", "There's no plugin.py in the zip file.")
    return here[0]


def unpack(archive, folder):
    """Unpack the plugin in that zip into `folder` (which is emptied first).
    Returns (what's in its plugin.json, how many files, how many bytes). Raises AddError."""
    clean(folder)
    try:
        with zipfile.ZipFile(archive) as z:
            files = _files(z)
            root = _plugin_folder(files)
            files = {parts[len(root):]: info for parts, info in files.items() if parts[:len(root)] == root}
            size = sum(info.file_size for info in files.values())
            if size > TOO_BIG or len(files) > TOO_MANY:
                raise AddError("This zip file is too big", "A plugin can be 500 MB, with 10,000 files. Nothing was added.")
            if any(info.flag_bits & 1 for info in files.values()):
                raise AddError("There's a password on the zip file", "Unpack it yourself, and put its folder in the "
                               "plugins folder.")
            for parts, info in files.items():
                path = os.path.join(folder, *parts)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with z.open(info) as source, open(path, "xb") as target:    # (checks the size and the checksum)
                    shutil.copyfileobj(source, target)
        with open(os.path.join(folder, "plugin.json"), encoding="utf-8") as f:
            manifest = json.load(f)
        return manifest, len(files), size
    except AddError:
        clean(folder)
        raise
    except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError):
        clean(folder)
        raise _damaged() from None
    except (ValueError, RecursionError):            # plugin.json can't be read
        clean(folder)
        raise AddError("There's a mistake in this plugin", "Its plugin.json can't be read. Ask who made it.") from None
    except OSError as exc:
        clean(folder)
        raise AddError("It can't be unpacked", f"{exc.strerror or exc}. Nothing was added.") from None


def clean(folder):
    shutil.rmtree(folder, ignore_errors=True)


def move(source, target, seconds=4):
    """Rename a folder. A virus scanner can be busy with new files for a moment: wait for that."""
    until = time.monotonic() + seconds
    while True:
        try:
            os.rename(source, target)           # (never over something that's there already)
            return
        except PermissionError:
            if time.monotonic() > until:
                raise
            time.sleep(0.1)
        except OSError as exc:
            if getattr(exc, "winerror", None) != 17:    # 17: the plugins folder is on another drive
                raise
            shutil.copytree(source, target)
            clean(source)
            return
