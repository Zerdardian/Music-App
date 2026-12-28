"""Where the app keeps its data: one small file per kind of data, in sub folders.

    data/
      settings/settings.json        volume, shuffle, repeat, output device, media keys, ...
      library/folders.json          the music folders (rescanned on every start)
      library/songs.json            the songs in All music, in display order
      library/metadata_cache.json   remembered tags, so starting up is fast (see library.MetaCache)
      library/cover_thumbs.json     the small album covers of the song list, for the same reason
      playlists/<name>.json         one file per playlist
      session/session.json          the last song and position, Up next, the last view
      backup/                       the old single-file save, kept after converting it
                                    (the user's backups are elsewhere, see backup.py)

Saving only writes the files whose contents changed, so the save that runs
every 30 seconds while music plays only touches the small session file.
"""

import json
import os
import re
import shutil

VERSION = 1

SETTINGS_KEYS = ("volume", "shuffle", "shuffle_how", "shuffle_unplayed_first", "repeat", "output_device", "autoplay",
                 "media_keys", "remote_control", "crossfade", "crossfade_albums", "soft_start_stop", "volume_levelling", "equalizer", "starting_soon", "break",
                 "tray", "tray_popup", "mini", "close_button", "minimise_button", "autostart_hidden", "autostart_wait", "autostart_told", "open_with", "open_how", "open_keep",
                 "notifications", "theme", "theme_accent", "layout", "font", "text_size", "row_height",
                 "albums", "album_covers", "artists", "album_sort", "artist_sort", "accent", "cover_accent", "plugins",
                 "trusted_plugins", "auto_plugins", "hidden_plugins", "plugins_in_sidebar", "tools_width", "tool_windows", "playlist_files", "rename_files", "layout_looks", "whole_artists", "watch_folders", "best_format", "check_updates", "backup", "playlist_folders")
SESSION_KEYS = ("now_playing", "up_next", "view")

_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)),
             *(f"lpt{i}" for i in range(1, 10))}


def playlist_filename(name):
    """A Windows-safe file name for a playlist (the real name is stored inside the file)."""
    base = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip().rstrip(".") or "playlist"
    if base.casefold() in _RESERVED:
        base += "_"
    return base[:100]


class Storage:
    def __init__(self, root, legacy_state=None, legacy_cache=None):
        self.root = root
        self.settings_file = os.path.join(root, "settings", "settings.json")
        self.folders_file = os.path.join(root, "library", "folders.json")
        self.songs_file = os.path.join(root, "library", "songs.json")
        self.cache_file = os.path.join(root, "library", "metadata_cache.json")
        self.thumbs_file = os.path.join(root, "library", "cover_thumbs.json")
        self.playlists_dir = os.path.join(root, "playlists")
        self.smart_file = os.path.join(root, "library", "smart_playlists.json")
        self.session_file = os.path.join(root, "session", "session.json")
        self.backup_dir = os.path.join(root, "backup")
        self.legacy_state = legacy_state
        self.legacy_cache = legacy_cache
        self._written = {}        # file -> what was last written (or read), to skip unchanged saves
        self._playlist_files = {}  # playlist name -> its file name
        self._saved_songs = None   # copy of the last saved song list (it's big: compare, don't re-encode)

    # ------------------------------------------------------------ loading
    def load(self):
        """Everything as one dict (the same keys the app used to save in playlist.json)."""
        self._migrate()
        data = {}
        settings = self._read(self.settings_file) or {}
        data.update({k: settings[k] for k in SETTINGS_KEYS if k in settings})
        folders = self._read(self.folders_file) or {}
        data["folders"] = list(folders.get("folders", []))
        songs = self._read(self.songs_file) or {}
        data["library"] = list(songs.get("songs", []))
        self._saved_songs = list(data["library"])
        session = self._read(self.session_file) or {}
        data.update({k: session[k] for k in SESSION_KEYS if k in session})
        data["playlists"] = self._load_playlists()
        smart = self._read(self.smart_file) or {}
        lists = smart.get("lists") if isinstance(smart, dict) else None
        data["smart_playlists"] = {e["name"]: e for e in lists if isinstance(e, dict) and isinstance(e.get("name"), str)} \
            if isinstance(lists, list) else {}
        return data

    def _load_playlists(self):
        found = []
        self._playlist_files = {}
        if os.path.isdir(self.playlists_dir):
            for entry in os.scandir(self.playlists_dir):
                if not entry.name.lower().endswith(".json"):
                    continue
                content = self._read(entry.path)
                if not isinstance(content, dict) or not isinstance(content.get("name"), str):
                    continue  # not one of ours: leave it alone
                name = content["name"]
                if name in self._playlist_files:
                    continue  # two files claim the same name: keep the first
                self._playlist_files[name] = entry.name
                found.append((content.get("position", 0), name.casefold(), name,
                              list(content.get("songs", []))))
        found.sort()
        return {name: songs for _, _, name, songs in found}

    def _read(self, path):
        """Parsed JSON, or None if the file is missing. A damaged file is set aside
        (renamed to .damaged) so it isn't overwritten without a trace."""
        try:
            with open(path, encoding="utf-8") as f:
                text = f.read()
        except OSError:
            return None
        try:
            content = json.loads(text)
        except ValueError:
            try:
                os.replace(path, path + ".damaged")
            except OSError:
                pass
            return None
        self._written[path] = text
        return content

    def _migrate(self):
        """Convert the old single save file (playlist.json + library_cache.json) once."""
        if os.path.exists(self.settings_file) or not self.legacy_state:
            return
        if not os.path.exists(self.legacy_state):
            return
        try:
            with open(self.legacy_state, encoding="utf-8") as f:
                old = json.load(f)
        except (OSError, ValueError):
            return
        if "library" not in old and "playlist" in old:
            old["library"] = old["playlist"]  # what very old versions called it
        self.save(old)
        os.makedirs(self.backup_dir, exist_ok=True)
        shutil.move(self.legacy_state, os.path.join(
            self.backup_dir, os.path.basename(self.legacy_state)))
        if self.legacy_cache and os.path.exists(self.legacy_cache) \
                and not os.path.exists(self.cache_file):
            shutil.move(self.legacy_cache, self.cache_file)

    # ------------------------------------------------------------ saving
    def save(self, data):
        """Write the parts of `data` that changed since the last save."""
        self._write(self.settings_file,
                    {"version": VERSION, **{k: data.get(k) for k in SETTINGS_KEYS if k in data}})
        if "folders" in data:
            self._write(self.folders_file, {"version": VERSION, "folders": data["folders"]})
        if "library" in data and data["library"] != self._saved_songs:
            if self._write(self.songs_file, {"version": VERSION, "songs": data["library"]}):
                self._saved_songs = list(data["library"])
        self._write(self.session_file,
                    {"version": VERSION, **{k: data.get(k) for k in SESSION_KEYS if k in data}})
        if "playlists" in data:
            self._save_playlists(data["playlists"])
        if "smart_playlists" in data:
            self._write(self.smart_file, {"version": VERSION, "lists": [
                {"name": name, **spec} for name, spec in data["smart_playlists"].items()]})

    def _save_playlists(self, playlists):
        used = {f.casefold() for n, f in self._playlist_files.items() if n in playlists}
        for position, (name, songs) in enumerate(playlists.items()):
            filename = self._playlist_files.get(name)
            if filename is None:
                base = playlist_filename(name)
                filename, n = base + ".json", 2
                while filename.casefold() in used:
                    filename, n = f"{base} ({n}).json", n + 1
                self._playlist_files[name] = filename
                used.add(filename.casefold())
            self._write(os.path.join(self.playlists_dir, filename),
                        {"version": VERSION, "name": name, "position": position, "songs": songs})
        # Deleted (or renamed) playlists: remove their old files.
        for name in [n for n in self._playlist_files if n not in playlists]:
            path = os.path.join(self.playlists_dir, self._playlist_files.pop(name))
            self._written.pop(path, None)
            try:
                os.remove(path)
            except OSError:
                pass

    def _write(self, path, content):
        text = json.dumps(content, indent=1, ensure_ascii=False)
        if self._written.get(path) == text:
            return True  # unchanged
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(tmp, path)  # all or nothing: a crash can't leave half a file
            self._written[path] = text
            return True
        except OSError:
            return False
