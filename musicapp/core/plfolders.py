"""Folders for playlists in the sidebar. A folder can hold playlists, own smart playlists and other folders (Games › Nintendo).

Kept in the state file (with the playlists, so in backups too): {"folders": [{"id", "name", "parent", "open"}], "of": {key: id}}.
A key is "list:" or "smart:" and the name of the playlist. A playlist that's in no folder isn't in "of". The order of the
playlists themselves stays the order of the app's playlists (and smart playlists); folders keep the order they're made in.
"""

import itertools

LIST, SMART = "list:", "smart:"


class Folders:
    def __init__(self):
        self.folders = []           # [{"id", "name", "parent" (an id or ""), "open"}]
        self.of = {}                # key -> the id of its folder

    # ------------------------------------------------------------ saving
    def to_json(self):
        return {"folders": [dict(f) for f in self.folders], "of": dict(self.of)}

    def load(self, data):
        self.folders, self.of = [], {}
        if not isinstance(data, dict):
            return
        seen = set()
        for one in data.get("folders") or []:
            if isinstance(one, dict) and isinstance(one.get("id"), str) and one["id"] and one["id"] not in seen \
                    and isinstance(one.get("name"), str):
                seen.add(one["id"])
                self.folders.append({"id": one["id"], "name": one["name"], "parent": str(one.get("parent") or ""),
                                     "open": bool(one.get("open", True))})
        for folder in self.folders:                 # (a parent that's gone, or a circle: to the top)
            if folder["parent"] not in seen or self._circle(folder["id"], folder["parent"]):
                folder["parent"] = ""
        self.of = {k: v for k, v in (data.get("of") or {}).items()
                   if isinstance(k, str) and k.startswith((LIST, SMART)) and v in seen}

    def _circle(self, fid, parent):
        steps = 0
        while parent and steps < 1000:
            if parent == fid:
                return True
            parent = (self.get(parent) or {}).get("parent", "")
            steps += 1
        return steps >= 1000

    # ------------------------------------------------------------ reading
    def get(self, fid):
        return next((f for f in self.folders if f["id"] == fid), None)

    def children(self, fid):
        return [f for f in self.folders if f["parent"] == fid]

    def path(self, fid):
        """["Games", "Nintendo"]."""
        names, steps = [], 0
        folder = self.get(fid)
        while folder is not None and steps < 1000:
            names.insert(0, folder["name"])
            folder, steps = self.get(folder["parent"]), steps + 1
        return names

    def all_paths(self):
        """[(id, "Games › Nintendo")], in the order of the sidebar."""
        found = []

        def walk(parent):
            for folder in self.children(parent):
                found.append((folder["id"], " › ".join(self.path(folder["id"]))))
                walk(folder["id"])
        walk("")
        return found

    def inside(self, fid):
        """The ids of this folder and of all folders in it."""
        found, todo = [], [fid]
        while todo:
            one = todo.pop(0)
            if one not in found:
                found.append(one)
                todo += [f["id"] for f in self.children(one)]
        return found

    def keys_in(self, fid, playlists, smart):
        """The keys of the playlists in this folder and its folders, in sidebar order."""
        found = []

        def walk(parent):
            for folder in self.children(parent):
                walk(folder["id"])
            found.extend(LIST + n for n in playlists if self.of.get(LIST + n) == parent)
            found.extend(SMART + n for n in smart if self.of.get(SMART + n) == parent)
        walk(fid)
        return found

    def rows(self, playlists, smart):
        """The lines of the sidebar's playlists: [(kind, value, depth)], kind "folder" (value: its id), "list" or "smart" (the
        name). Folders first, then the playlists. Smart playlists only when they're in a folder (the others are in SMART LISTS);
        nothing inside a folder that's folded."""
        found = []

        def walk(parent, depth):
            for folder in self.children(parent):
                found.append(("folder", folder["id"], depth))
                if folder["open"]:
                    walk(folder["id"], depth + 1)
            found.extend(("list", n, depth) for n in playlists if self.of.get(LIST + n, "") == parent)
            if parent:
                found.extend(("smart", n, depth) for n in smart if self.of.get(SMART + n) == parent)
        walk("", 0)
        return found

    def loose_smart(self, smart):
        return [n for n in smart if SMART + n not in self.of]

    def count(self, fid, playlists, smart):
        return len(self.keys_in(fid, playlists, smart))

    # ------------------------------------------------------------ changing
    def add(self, name, parent=""):
        used = {f["id"] for f in self.folders}
        fid = next(f"f{n}" for n in itertools.count(1) if f"f{n}" not in used)
        self.folders.append({"id": fid, "name": name, "parent": parent if self.get(parent) else "", "open": True})
        return fid

    def rename(self, fid, name):
        folder = self.get(fid)
        if folder is not None:
            folder["name"] = name

    def remove(self, fid):
        """The folder goes; what's in it moves up a step (playlists are never removed)."""
        folder = self.get(fid)
        if folder is None:
            return
        up = folder["parent"]
        for child in self.children(fid):
            child["parent"] = up
        for key, where in list(self.of.items()):
            if where == fid:
                if up:
                    self.of[key] = up
                else:
                    del self.of[key]
        self.folders.remove(folder)

    def move(self, key, fid):
        """A playlist ("list:Name") into a folder ("" for out of any folder)."""
        if fid and self.get(fid) is not None:
            self.of[key] = fid
        else:
            self.of.pop(key, None)

    def move_folder(self, fid, parent):
        """A folder into another one ("": to the top). Not into itself or one of its own."""
        folder = self.get(fid)
        if folder is None or (parent and (self.get(parent) is None or parent in self.inside(fid))):
            return False
        folder["parent"] = parent
        return True

    def toggle(self, fid, open_=None):
        folder = self.get(fid)
        if folder is not None:
            folder["open"] = (not folder["open"]) if open_ is None else bool(open_)

    def renamed(self, key, new_key):
        if key in self.of:
            self.of[new_key] = self.of.pop(key)

    def gone(self, key):
        self.of.pop(key, None)
