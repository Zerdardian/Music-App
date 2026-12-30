"""Tidy up folders (board 235): sorts a music folder without changing a single file.

The games folder (one named like "Video Games") gets one folder per game or series, A to Z:
- publisher folders (Nintendo, Ubisoft, "Other games", ...) are opened up: their games move up next to the others;
- games whose names start the same go into one series folder (Destiny 2 › Forsaken, Destiny 2 › The Witch Queen);
- game folders elsewhere in the music folder that belong to such a series move in (Donkey Kong Bananza next to
  Donkey Kong Country);
- folder names lose platforms, "gamerip", years, "(MP3)" and "Original Soundtrack".
Folders without any file are removed (to the Recycle Bin). Nothing else changes: other folders stay where they
are, file names stay, and folders that are left out (Youtube Music) and Steam's are never looked at.

plan() only works out what would happen; file_moves() turns the ticked moves into {old file: new file}.
"""

import os
import re
import unicodedata

GAMES_NAMES = ("video games", "videogames", "games", "game music", "game soundtracks", "game osts", "games music")
# Folders that hold games of several series: opened up
GROUPS = {"nintendo", "sega", "sony", "playstation", "xbox", "microsoft", "ubisoft", "riot games", "riot forge",
          "square enix", "capcom", "bandai namco", "namco", "konami", "ea", "electronic arts", "activision", "blizzard",
          "bethesda", "valve", "rare", "other games", "other", "others", "misc", "miscellaneous", "various",
          "indie", "indie games", "more games", "random games"}
# A series name of one word may not be one of these
GENERIC = {"the", "a", "an", "super", "new", "original", "official", "best", "greatest", "music", "sound", "sounds",
           "game", "games", "world", "star", "final", "legend", "dr", "mr", "my", "of", "and", "ost", "dark", "big",
           "little", "mega", "ultra", "hyper", "battle", "war", "total", "grand", "first", "last", "space", "mini",
           "complete", "soundtrack", "collection", "vol", "volume", "part", "disc", "ep", "remix", "remixes", "unofficial"}
PLATFORMS = {"ps1", "ps2", "ps3", "ps4", "ps5", "psx", "psp", "ps vita", "vita", "playstation", "switch", "wii", "wii u",
             "3ds", "ds", "nds", "gba", "gb", "gbc", "game boy", "n64", "gamecube", "gc", "nes", "snes", "famicom",
             "windows", "win", "pc", "macos", "mac", "linux", "steam", "xbox", "xbox 360", "xbox one", "xbox series x-s",
             "xbox series x", "xbox series s", "xbox series x/s", "android", "ios", "mobile", "online", "browser", "web",
             "saturn", "dreamcast", "genesis", "mega drive", "arcade", "stadia", "ouya", "flash", "dos", "amiga",
             "switch 2", "new 3ds", "2ds", "wiiware", "virtual console", "nintendo switch", "nintendo 3ds", "ps vr"}
PLATFORM_WORDS = {w for p in PLATFORMS for w in p.split()}
FORMATS = {"mp3", "flac", "wav", "ogg", "opus", "m4a", "aac", "320", "320kbps", "v0", "lossless", "24bit", "16bit"}
EXTRAS = {"gamerip", "game rip", "rip", "ost", "original soundtrack", "original game soundtrack", "soundtrack",
          "official soundtrack", "original score", "original game score", "complete soundtrack",
          "complete game soundtrack", "game soundtrack", "music", "sound collection", "original sound track"}
TRAILING = tuple(sorted((
    "original game soundtrack", "complete game soundtrack", "original soundtrack", "official soundtrack",
    "original game score", "original score", "game soundtrack", "complete soundtrack", "original sound track",
    "soundtrack", "ost", "sound collection", "video game soundtrack", "expanded video game soundtrack",
    "the complete soundtrack", "unofficial soundtrack", "gamerip soundtrack", "complete gamerip", "gamerip", "rip",
    "original video game soundtrack", "complete original soundtrack"), key=len, reverse=True))

MOVE, EMPTY = "move", "empty"

_PAREN = re.compile(r"\s*[(\[]([^()\[\]]*)[)\]]")
_YEAR = re.compile(r"^(19|20)\d\d$")
_SEPARATORS = " -–—:,_."


class Move:
    """One line of the window. kind MOVE: the folder src goes to dst (and the folders in it may get clean names);
    EMPTY: src goes to the Recycle Bin. group: what it's about ("series", "names", "empty", "open")."""

    def __init__(self, kind, src, dst=None, songs=0, group="names", note="", look=False, series=None, opened=None):
        self.kind, self.src, self.dst, self.songs = kind, src, dst, songs
        self.own_name = False                   # (the user gave it its name)
        self.group, self.note, self.look = group, note, look
        self.series = series        # the series folder's name, when it goes into one (can be changed)
        self.opened = opened        # the publisher folder it came out of
        self.on = True
        self.renames = {}           # folder in src -> its clean name (only those that change)

    def __repr__(self):
        return f"Move({self.kind}, {self.src!r} -> {self.dst!r}, {self.songs}, {self.group}, look={self.look})"


# ------------------------------------------------------------ names
# A word that starts what's left of a name after its series and keeps the name whole ("Kirby and the ...")
JOINS = {"and", "&", "vs", "vs.", "x", "or", "+", "plus", "with"}


def _fold(text):
    """For comparing: lower case, without accents."""
    text = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in text if not unicodedata.combining(ch)).casefold()


def _extra(inside):
    """Is "(...)" only platforms, years, formats and words like gamerip? Then it goes."""
    parts = [p.strip() for p in re.split(r"[,/&+]|\band\b", _fold(inside)) if p.strip()]
    if not parts:
        return True
    def gone(p):
        return (p in PLATFORMS or p in FORMATS or p in EXTRAS or _YEAR.match(p)
                or all(w in PLATFORM_WORDS or w in FORMATS or w in EXTRAS or _YEAR.match(w) for w in p.split()))
    return all(gone(p) for p in parts)


def clean(name):
    """A folder name without platforms, "gamerip", years, "(MP3)" and "Original Soundtrack"; "Legend of Zelda,
    The - ..." becomes "The Legend of Zelda - ...". The name itself when nothing would be left."""
    text = name
    for _ in range(4):                       # (one group at a time, from the end)
        found = [m for m in _PAREN.finditer(text) if _extra(m.group(1))]
        if not found:
            break
        for m in reversed(found):
            text = text[:m.start()] + text[m.end():]
    text = text.strip()
    while True:
        low = _fold(text)
        for tail in TRAILING:
            if low.endswith(" " + tail) and len(low) > len(tail) + 1:
                text = text[:len(text) - len(tail)].rstrip(_SEPARATORS + " ")
                break
        else:
            break
    text = re.sub(r"(?i)[\s\-–—:,]+(the|a|an)$", "", text).strip()
    if text != name.strip() and all(w in GENERIC or w in EXTRAS or w in FORMATS for w in words(text)):
        return name.strip().rstrip(". ") or name           # ("Original soundtrack" stays: "Original" says nothing)
    m = re.match(r"^(.+?), (The|A|An)(\b.*)$", text)
    if m:
        text = f"{m.group(2)} {m.group(1)}{m.group(3)}"
    text = re.sub(r"\s{2,}", " ", text).strip(" _")
    text = text.rstrip(". ")                 # (Windows: a folder name can't end with a dot or space)
    return text or name


def words(name):
    """The words of a name, for finding series: lower case, "Kirby's" -> "kirby"."""
    out = []
    for w in re.findall(r"[\w&'’]+", _fold(name)):
        w = w.replace("’", "'")
        if w.endswith("'s") and len(w) > 2:
            w = w[:-2]
        w = w.strip("'")
        if w:
            out.append(w)
    return out


def _prefix(lists):
    n = 0
    for column in zip(*lists):
        if len(set(column)) != 1:
            break
        n += 1
    return n


def _valid(tokens):
    if not tokens:
        return False
    if len(tokens) == 1:
        return tokens[0] not in GENERIC and tokens[0] not in PLATFORM_WORDS and len(tokens[0]) > 2
    return any(t not in GENERIC for t in tokens)


def _shown(name, count):
    """The first `count` words of name as written ("Kirby's Dream..." -> "Kirby")."""
    found = list(re.finditer(r"[\w&'’]+", name))
    if len(found) < count:
        return name
    end = found[count - 1].end()
    text = name[:end]
    if re.search(r"['’]s$", text) and len(found[count - 1].group()) > 2:
        text = text[:-2]
    return text.strip(_SEPARATORS + " ")


def rest_after(name, series):
    """The album's name inside its series folder: "Destiny 2 - Forsaken" in "Destiny 2" -> "Forsaken". The whole
    name when the rest would be one word without a dash ("Donkey Kong Bananza"), starts with "and" or a number
    ("Kirby and the Forgotten Land", "Paper Mario 2 ..."), or follows "'s"; "" when nothing is left."""
    count = len(words(series))
    found = list(re.finditer(r"[\w&'’]+", name))
    if len(found) < count or words(name)[:count] != words(series):
        return name
    if len(found) == count:
        return ""
    rest = name[found[count - 1].end():]
    if re.search(r"['’]s$", found[count - 1].group()) or re.match(r"^['’]s\b", rest):
        return name
    stripped = rest.lstrip(_SEPARATORS + " ")
    if not stripped:
        return ""
    dashed = bool(re.match(r"^\s*[-–—:]", rest))
    if not dashed and (stripped.split()[0].casefold() in JOINS or stripped[0].isdigit()):
        return name
    if all(w in GENERIC or w in EXTRAS for w in words(stripped)):
        return name                         # ("Persona 4 Original soundtrack": not just "Original soundtrack")
    if dashed or len(words(stripped)) >= 2:
        return stripped[0].upper() + stripped[1:] if stripped[0].islower() else stripped
    return name


# ------------------------------------------------------------ looking at the folder
class _Tree:
    """What's in each folder: songs right in it, songs in all of it, files in all of it."""

    def __init__(self, root, exts, skip):
        self.direct, self.songs, self.files, self.subdirs = {}, {}, {}, {}
        for folder, dirs, files in os.walk(root, topdown=True):
            dirs[:] = sorted(d for d in dirs if not skip(os.path.join(folder, d)))
            self.direct[folder] = sum(os.path.splitext(f)[1].lower() in exts for f in files)
            self.files[folder] = len(files)
            self.subdirs[folder] = [os.path.join(folder, d) for d in dirs]
        for folder in sorted(self.direct, key=lambda p: -p.count(os.sep)):
            self.songs[folder] = self.direct[folder] + sum(self.songs[d] for d in self.subdirs[folder])
            self.files[folder] += sum(self.files[d] for d in self.subdirs[folder])

    def children(self, folder):
        return self.subdirs.get(folder, [])


def find_games_folder(root, left_out=()):
    for name in sorted(os.listdir(root)) if os.path.isdir(root) else ():
        path = os.path.join(root, name)
        if os.path.isdir(path) and _fold(name) in GAMES_NAMES and not _is_out(path, left_out):
            return path
    return None


def _is_out(path, left_out):
    p = os.path.normcase(os.path.abspath(path))
    for out in left_out:
        o = os.path.normcase(os.path.abspath(out))
        if p == o or p.startswith(o.rstrip("\\/") + os.sep):
            return True
    return False


def plan(root, exts, left_out=(), games=None, remove_empty=True, is_steam=lambda p: False, series_names=None,
         own_names=None):
    """What tidying root would do: a list of Move (moves first, A to Z by where they go; then empty folders).
    games: the games folder (None: the one named like "Video Games", if there is one). series_names: {key: name}
    for series whose name was changed in the window (key: the guessed name, folded). own_names: {folder: name}
    the user gave a folder (Rename…): its new place gets that name."""
    exts = {e.lower() for e in exts}
    skip = lambda p: _is_out(p, left_out) or is_steam(p)
    tree = _Tree(root, exts, skip)
    if games is None:
        games = find_games_folder(root, left_out)
    if games is not None and (games not in tree.direct or skip(games)):
        games = None
    series_names = series_names or {}
    moves = []

    if games is not None:
        # The games: what's right in the games folder, with publisher folders opened up
        entries = []                        # (folder, opened from)
        def take(folder, opened=None):
            for child in tree.children(folder):
                if not tree.songs.get(child):
                    continue
                if _fold(os.path.basename(child)) in GROUPS and not tree.direct[child]:
                    take(child, opened or os.path.basename(child))
                else:
                    entries.append((child, opened))
        take(games)
        # Game folders elsewhere in the music folder (only when they turn out to belong to a series)
        strays = [c for c in tree.children(root) if c != games and tree.songs.get(c)
                  and _fold(os.path.basename(c)) not in GAMES_NAMES]

        names = {f: clean(os.path.basename(f)) for f, _ in entries}
        names.update({f: clean(os.path.basename(f)) for f in strays})
        tokens = {f: words(n) for f, n in names.items()}
        series = _find_series([f for f, _ in entries] + strays, tokens, names)
        entry_set = {f for f, _ in entries}
        opened_from = dict(entries)

        for folder in [f for f, _ in entries] + strays:
            s = series.get(folder)
            if folder not in entry_set:
                # a stray: only with a series that has a game from the games folder
                if s is None or not any(series.get(e) == s for e in entry_set):
                    continue
            name = names[folder]
            look, note = False, ""
            if s is not None:
                key, guessed = s
                shown = series_names.get(_fold(key), key)
                album = rest_after(name, key)
                dst = os.path.join(games, shown, album) if album else os.path.join(games, shown)
                members = [names[e] for e in series if series[e] == s and e != folder]
                if guessed:
                    look, note = True, "The series name was guessed"
                elif folder not in entry_set:
                    note = "Series with " + ", ".join(sorted(members)[:2])
                group = "series"
            else:
                dst = os.path.join(games, name)
                group = "open" if opened_from.get(folder) else "names"
            move = Move(MOVE, folder, dst, tree.songs[folder], group, note, look,
                        series=s[0] if s else None, opened=opened_from.get(folder))
            move.renames = _inner_names(tree, folder, name)
            own = (own_names or {}).get(folder)
            if own:
                move.dst = os.path.join(os.path.dirname(move.dst), own)
                move.own_name = True
            if os.path.normcase(dst) != os.path.normcase(folder) or move.renames:
                if folder not in entry_set and not note:
                    move.note = "Was outside " + os.path.basename(games)
                moves.append(move)

    if remove_empty:
        for folder in _empty_folders(tree, root):
            moves.append(Move(EMPTY, folder, None, 0, "empty", "No files in it"))
    moves.sort(key=lambda m: (m.kind != MOVE, _fold(m.dst or m.src)))
    return moves


def _find_series(folders, tokens, names):
    """{folder: (series name, guessed)} for games whose names start the same."""
    result = {}
    groups = {}
    for f in folders:
        if tokens[f]:
            groups.setdefault(tokens[f][0], []).append(f)

    def split(members, depth):
        if len(members) < 2:
            return
        n = _prefix([tokens[f] for f in members])
        while n > depth and tokens[members[0]][n - 1] in GENERIC:
            n -= 1                          # ("Dorfromantik Soundtrack Vol 1/2": the series is Dorfromantik)
        if _valid(tokens[members[0]][:n]) and n >= depth:
            key_tokens = tokens[members[0]][:n]
            shown = [_shown(names[f], n) for f in sorted(members, key=lambda f: (len(tokens[f]), names[f]))
                     if tokens[f] == tokens[members[0]][:n]] or \
                    [_shown(names[f], n) for f in sorted(members, key=lambda f: (len(tokens[f]), names[f]))]
            titled = [t for t in shown if all(w[:1].isupper() or w[:1].isdigit() or len(w) <= 3 for w in t.split())]
            key = (titled or shown)[0]
            exact = any(tokens[f] == key_tokens for f in members)
            guessed = n == 1 and not exact
            for f in members:
                result[f] = (key, guessed)
            return
        sub = {}
        for f in members:
            if len(tokens[f]) > depth:
                sub.setdefault(tokens[f][depth], []).append(f)
        for part in sub.values():
            split(part, depth + 1)

    for members in groups.values():
        split(members, 1)
    return result


def _inner_names(tree, folder, name):
    """Clean names for the folders inside a game's folder ({path: new name}, only those that change). The game's
    name at the start goes ("Genshin Impact - City of Winds" in "Genshin Impact" -> "City of Winds"); two folders
    that would get the same name keep theirs."""
    out = {}

    def walk(parent, parent_name):
        kids = tree.children(parent)
        new = {}
        for kid in kids:
            n = clean(os.path.basename(kid))
            rest = rest_after(n, parent_name)
            new[kid] = rest or n
        seen = {}
        for kid, n in new.items():
            seen.setdefault(_fold(n), []).append(kid)
        for kid, n in new.items():
            if len(seen[_fold(n)]) > 1:
                n = os.path.basename(kid)
            if n != os.path.basename(kid):
                out[kid] = n
            walk(kid, n)

    walk(folder, name)
    return out


def _empty_folders(tree, root):
    """Folders without a single file (also in their folders): the outermost ones."""
    found = []

    def walk(folder):
        for kid in tree.children(folder):
            if tree.files.get(kid, 1) == 0:
                found.append(kid)
            else:
                walk(kid)

    walk(root)
    return found


# ------------------------------------------------------------ the files
def file_moves(moves):
    """{old file: new file} for the ticked moves, every file in their folders (covers too). A name that's taken
    (by a file that stays, or one that moves there too) gets " (2)" before its extension."""
    out = {}
    taken = set()
    for move in moves:
        if not move.on or move.kind != MOVE:
            continue
        for folder, _dirs, files in os.walk(move.src):
            rel_parts = []
            p = folder
            while os.path.normcase(p) != os.path.normcase(move.src):
                rel_parts.append(move.renames.get(p, os.path.basename(p)))
                p = os.path.dirname(p)
            target_dir = os.path.join(move.dst, *reversed(rel_parts))
            for f in sorted(files):
                old = os.path.join(folder, f)
                new = os.path.join(target_dir, f)
                if os.path.normcase(old) == os.path.normcase(new):
                    continue
                stem, ext = os.path.splitext(f)
                n = 2
                while os.path.normcase(new) in taken or (os.path.exists(new) and not _same(old, new)):
                    new = os.path.join(target_dir, f"{stem} ({n}){ext}")
                    n += 1
                taken.add(os.path.normcase(new))
                out[old] = new
    return out


def _same(a, b):
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def empty_tree(folder):
    """Every folder in an empty folder (itself first), to make them again on undo."""
    out = []
    for path, dirs, _files in os.walk(folder):
        out.append(path)
    return out


def remove_empty_dirs(folders, stop=()):
    """Remove the folders that are empty now (after their files moved), deepest first; never the ones in stop."""
    stop = {os.path.normcase(os.path.abspath(s)) for s in stop}
    gone = []
    todo = set()
    for top in folders:
        for path, _dirs, _files in os.walk(top):
            todo.add(path)
    for path in sorted(todo, key=lambda p: -p.count(os.sep)):
        if os.path.normcase(os.path.abspath(path)) in stop:
            continue
        try:
            os.rmdir(path)              # (only works when it's empty)
            gone.append(path)
        except OSError:
            pass
    return gone


# ------------------------------------------------------------ doing it (in a thread) and undoing it
class Job:
    """One tidy-up (or its undo) running in a thread; the player looks at it from its tick (never the thread at
    the player). done/total: how far; result: set when it's finished."""

    def __init__(self, kind, total):
        self.kind, self.total, self.done, self.result = kind, total, 0, None


def do_moves(mapping, job=None):
    """Move the files ({old: new}), making the folders they need. Returns ({old: new} of the ones that moved, the
    folders that were made (outermost first), [(old, why not)])."""
    moved, made, failed = {}, [], []
    for old, new in mapping.items():
        try:
            folder = os.path.dirname(new)
            if not os.path.isdir(folder):
                missing = []
                while folder and not os.path.isdir(folder):
                    missing.append(folder)
                    folder = os.path.dirname(folder)
                os.makedirs(os.path.dirname(new), exist_ok=True)
                made += reversed(missing)
            if os.path.exists(new) and not _same(old, new):
                raise FileExistsError("another file already has that name")
            os.rename(old, new)
            moved[old] = new
        except OSError as exc:
            failed.append((old, exc.strerror or str(exc)))
        if job is not None:
            job.done += 1
    return moved, made, failed


def undo_moves(log, job=None):
    """Put back what a tidy-up did (its log, see save_log). Returns ({new: old} of the files that went back,
    [(path, why not)])."""
    back = {new: old for old, new in log.get("moved", {}).items()}
    for folder in log.get("removed", []) + [f for tree in log.get("emptied", []) for f in tree]:
        try:
            os.makedirs(folder, exist_ok=True)       # (folders that were empty, or emptied by the move)
        except OSError:
            pass
    went, failed = {}, []
    for new, old in back.items():
        try:
            if not os.path.exists(new):
                raise FileNotFoundError("it isn't there any more")
            if os.path.exists(old):
                raise FileExistsError("another file has its old name now")
            os.makedirs(os.path.dirname(old), exist_ok=True)
            os.rename(new, old)
            went[new] = old
        except OSError as exc:
            failed.append((new, exc.strerror or str(exc)))
        if job is not None:
            job.done += 1
    for folder in sorted(log.get("made", []), key=lambda p: -p.count(os.sep)):
        try:
            os.rmdir(folder)                         # (only when it's empty again)
        except OSError:
            pass
    return went, failed


def folders_with(folders, moved):
    """How many of these folders had a file that moved (quick, also with thousands of files)."""
    dirs = {os.path.normcase(os.path.dirname(old)) for old in moved}
    count = 0
    for folder in folders:
        f = os.path.normcase(folder)
        count += any(d == f or d.startswith(f + os.sep) for d in dirs)
    return count


def smart_lists_in(smart, folders):
    """The smart playlists with a Folder rule about one of these folders (that rule won't find the songs after
    the move)."""
    folders = [os.path.normcase(os.path.normpath(f)) for f in folders]
    out = []
    for name, spec in smart.items():
        rules = spec.get("rules") if isinstance(spec, dict) else None
        for rule in rules if isinstance(rules, list) else ():
            value = os.path.normcase(os.path.normpath(str(rule.get("value") or "").strip() or "."))
            if rule.get("field") == "folder" and value != "." and any(
                    f == value or f.startswith(value + os.sep) or value.startswith(f + os.sep) or
                    (rule.get("op") in ("contains", "starts", "not_contains") and value in f) for f in folders):
                out.append(name)
                break
    return out
