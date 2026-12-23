"""Copying songs and playlists to a USB stick, an SD card or another folder (ui/copystick.py is the window).

The songs themselves are only read, never changed. A file on the stick, "Music Player.json", keeps what was copied there
(and how), so the next time only what is new or changed is copied, only files this copied are ever removed, and the
choices for that stick come back by themselves."""

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time

MARK = "Music Player.json"
KEEP = (".mp3", ".m4a", ".aac")                # what car radios and older players can play
QUALITIES = (320, 256, 192, 128)
FOLDERS = {"artist": "Artist › Album › song", "list": "A folder for each playlist", "flat": "All in one folder"}
FORMATS = {"fit": "Only change what can't play", "keep": "All as they are", "mp3": "Everything as MP3"}
QUIET = {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS} if sys.platform == "win32" else {}
_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]')     # not allowed in a name on a stick (FAT32 and exFAT)
LONGEST = 80


def has_ffmpeg():
    return shutil.which("ffmpeg") is not None


def safe(name, empty="Unknown"):
    """A name that works as a folder or file name on any stick."""
    name = " ".join(_BAD.sub(" ", str(name or "")).split()).strip(" .")
    return name[:LONGEST].rstrip(" .") or empty


# ------------------------------------------------------------------ drives
def drives():
    """Sticks and SD cards: [(root, label, free, total)]."""
    if sys.platform != "win32":
        return []
    import ctypes
    kernel = ctypes.windll.kernel32
    found, mask = [], kernel.GetLogicalDrives()
    for i in range(26):
        if not mask >> i & 1:
            continue
        root = f"{chr(65 + i)}:\\"
        if kernel.GetDriveTypeW(root) != 2:              # 2: removable
            continue
        label = ctypes.create_unicode_buffer(261)
        if not kernel.GetVolumeInformationW(root, label, 261, None, None, None, None, 0):
            continue                                      # a card reader without a card
        try:
            use = shutil.disk_usage(root)
        except OSError:
            continue
        found.append((root, label.value, use.free, use.total))
    return found


def gb(n):
    return f"{n / 1e9:.1f} GB" if n >= 1e8 else f"{max(1, round(n / 1e6))} MB"


# ------------------------------------------------------------------ the record on the stick
def read_mark(folder):
    try:
        with open(os.path.join(folder, MARK), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_mark(folder, data):
    path = os.path.join(folder, MARK)
    try:
        with open(path + ".new", "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(path + ".new", path)
    except OSError:
        pass


# ------------------------------------------------------------------ what goes where
def converts(path, how):
    ext = os.path.splitext(path)[1].lower()
    return how == "mp3" and ext != ".mp3" or how == "fit" and ext not in KEEP


def plan(lists, meta, how="fit", folders="artist"):
    """lists: [(name, [paths])]. Gives ({path on the stick (relative): source}, {list name: [relative paths]}).
    A song in two lists is copied once (with folders="list": once in each list's folder)."""
    files, by_list, taken = {}, {}, {}
    for name, songs in lists:
        rels = []
        for src in songs:
            m = meta.get(src) or {}
            key = (name if folders == "list" else "", src)
            if key in taken:
                rels.append(taken[key])
                continue
            ext = ".mp3" if converts(src, how) else os.path.splitext(src)[1].lower()
            title = safe(m.get("title") or os.path.splitext(os.path.basename(src))[0], "Song")
            artist = safe(m.get("albumartist") or m.get("artist"), "Unknown artist")
            number = m.get("tracknumber") or 0
            if folders == "artist":
                disc = m.get("discnumber") or 0
                lead = (f"{disc}-" if disc > 1 else "") + (f"{number:02d} " if number else "")
                base = os.path.join(artist, safe(m.get("album"), "Unknown album"), lead + title)
            else:
                plain = f"{safe(m.get('artist'), 'Unknown artist')} - {title}"
                base = os.path.join(safe(name, "Playlist"), plain) if folders == "list" else plain
            rel, n = base + ext, 2
            while rel.lower() in files and files[rel.lower()][1] != src:
                rel, n = f"{base} ({n}){ext}", n + 1
            files[rel.lower()] = (rel, src)
            taken[key] = rel
            rels.append(rel)
        by_list[name] = rels
    return {rel: src for rel, src in files.values()}, by_list


def size_of(src, how, quality, meta):
    if converts(src, how):
        return int((meta.get(src) or {}).get("length") or 240) * quality * 125
    try:
        return os.path.getsize(src)
    except OSError:
        return 0


def _stamp(src, how, quality):
    st = os.stat(src)
    return [src, st.st_size, int(st.st_mtime), f"mp3-{quality}" if converts(src, how) else "copy"]


# ------------------------------------------------------------------ the copying
class Job:
    """Copies in a thread of its own. progress(done, total, text) and finished(result) are called from that thread:
    the window passes them on to Tk."""

    def __init__(self, folder, lists, meta, choices, progress, finished):
        self.folder, self.lists, self.meta, self.choices = folder, lists, meta, dict(choices)
        self.progress, self.finished = progress, finished
        self.stopping = threading.Event()
        self.result = {"copied": 0, "made": 0, "skipped": 0, "removed": 0, "failed": [], "stopped": False}

    def start(self):
        threading.Thread(target=self._run, daemon=True, name="copy-to-stick").start()

    def stop(self):
        self.stopping.set()

    def _run(self):
        try:
            self._copy()
        except Exception as error:          # the stick was pulled out, or it is full
            self.result["failed"].append(("", str(error)))
        self.finished(self.result)

    def _copy(self):
        c, r = self.choices, self.result
        how, quality = c.get("format", "fit"), int(c.get("quality", 320))
        files, by_list = plan(self.lists, self.meta, how, c.get("folders", "artist"))
        mark = read_mark(self.folder)
        had = mark.get("files") if isinstance(mark.get("files"), dict) else {}
        kept = {rel: v for rel, v in had.items() if os.path.exists(os.path.join(self.folder, rel))}
        record = {"choices": c, "files": kept, "lists": mark.get("lists") or []}
        _write_mark(self.folder, record)
        total, last = len(files), 0
        for i, (rel, src) in enumerate(files.items()):
            if self.stopping.is_set():
                r["stopped"] = True
                break
            m = self.meta.get(src) or {}
            shown = f"{m.get('artist') or ''} – {m.get('title') or os.path.basename(src)}".strip(" –")
            self.progress(i, total, shown)
            try:
                stamp = _stamp(src, how, quality)
            except OSError:
                r["failed"].append((src, "not found"))
                continue
            if c.get("only_new", True) and kept.get(rel) == stamp:
                r["skipped"] += 1
                continue
            to = os.path.join(self.folder, rel)
            if os.path.exists(to) and rel not in kept:
                r["skipped"] += 1               # a file of the user's own: left alone
                continue
            os.makedirs(os.path.dirname(to) or self.folder, exist_ok=True)
            done = self._convert(src, to, quality) if stamp[3] != "copy" else self._plain_copy(src, to)
            if done is True:
                kept[rel] = stamp
                r["made" if stamp[3] != "copy" else "copied"] += 1
            else:
                r["failed"].append((src, done))
            if time.monotonic() - last > 5:
                _write_mark(self.folder, record)
                last = time.monotonic()
        if not r["stopped"]:
            written = self._playlists(by_list, files, record)
            if c.get("remove", False):
                self._remove(set(files), kept, set(written), record)
            record["lists"] = written
        _write_mark(self.folder, record)
        self.progress(total, total, "")

    def _plain_copy(self, src, to):
        try:
            shutil.copyfile(src, to + ".part")
            os.replace(to + ".part", to)
            return True
        except OSError as error:
            _gone(to + ".part")
            return error.strerror or "can't copy"

    def _convert(self, src, to, quality):
        """MP3 with ffmpeg; the cover goes along if there is one."""
        if not has_ffmpeg():
            return "needs ffmpeg"
        part = to + ".part.mp3"
        base = [shutil.which("ffmpeg"), "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", src]
        tail = ["-map_metadata", "0", "-c:a", "libmp3lame", "-b:a", f"{quality}k", "-id3v2_version", "3", part]
        for extra in (["-map", "0:a:0", "-map", "0:v:0?", "-c:v", "mjpeg", "-disposition:v", "attached_pic"], ["-map", "0:a:0", "-vn"]):
            if self.stopping.is_set():
                break
            try:
                done = subprocess.run(base + extra + tail, capture_output=True, timeout=600, **QUIET)
            except (OSError, subprocess.TimeoutExpired):
                continue
            if done.returncode == 0 and os.path.exists(part):
                try:
                    os.replace(part, to)
                    return True
                except OSError as error:
                    return error.strerror or "can't write"
        _gone(part)
        return "stopped" if self.stopping.is_set() else "ffmpeg couldn't read it"

    def _playlists(self, by_list, files, record):
        written = []
        if self.choices.get("playlists", "m3u") != "m3u":
            return written
        from .playlistfile import write
        for name, rels in by_list.items():
            here = [os.path.join(self.folder, rel) for rel in rels if rel in record["files"]]
            if not here:
                continue
            info = {os.path.join(self.folder, rel): self.meta.get(files[rel]) or {} for rel in rels if rel in files}
            file = safe(name, "Playlist") + ".m3u"
            try:
                write(os.path.join(self.folder, file), here, info, relative=True)
                written.append(file)
            except OSError:
                pass
        return written

    def _remove(self, wanted, kept, lists, record):
        """Only what this put there: songs of lists no longer chosen, and their playlist files."""
        for rel in [rel for rel in kept if rel not in wanted]:
            if self.stopping.is_set():
                return
            if _gone(os.path.join(self.folder, rel)):
                del kept[rel]
                self.result["removed"] += 1
                _empty_folders(self.folder, os.path.dirname(rel))
        for file in record.get("lists") or []:
            if file not in lists:
                _gone(os.path.join(self.folder, file))


def _gone(path):
    try:
        os.remove(path)
        return True
    except FileNotFoundError:
        return True
    except OSError:
        return False


def _empty_folders(root, rel):
    while rel:
        try:
            os.rmdir(os.path.join(root, rel))     # only when empty
        except OSError:
            return
        rel = os.path.dirname(rel)
