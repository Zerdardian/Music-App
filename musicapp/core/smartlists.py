"""Smart playlists of the user's own: rules that pick songs from the library, kept up to date.

A smart playlist is a dict (as saved):
    {"match": "all" | "any",
     "rules": [{"field": "genre", "op": "contains", "value": "Game"}, ...],
     "limit": {"on": True, "count": 50, "unit": "songs" | "minutes" | "hours"},
     "order": "most_played", ...,
     "picked": [...]}         # only for "at random" with a limit: the songs picked so far
"""

import os
import random
import re
import time

TEXT, NUMBER, DATE, YESNO, LIST, MOOD = "text", "number", "date", "yesno", "list", "mood"

# key: (label, group, kind)
FIELDS = {
    "title": ("Title", "SONG", TEXT),
    "artist": ("Artist", "SONG", TEXT),
    "album": ("Album", "SONG", TEXT),
    "albumartist": ("Album artist", "SONG", TEXT),
    "genre": ("Genre", "SONG", TEXT),
    "year": ("Year", "SONG", NUMBER),
    "length": ("Length", "SONG", NUMBER),
    "mood": ("Mood", "SONG", MOOD),
    "plays": ("Times played", "LISTENING", NUMBER),
    "last_played": ("Last played", "LISTENING", DATE),
    "added": ("Added to the library", "LISTENING", DATE),
    "favourite": ("Favourite", "LISTENING", YESNO),
    "folder": ("Folder", "FILE", TEXT),
    "format": ("Format", "FILE", TEXT),
    "playlist": ("In a playlist", "OTHER LISTS", LIST),
}
PLUGIN_PREFIX = "plugin:"       # fields plugins add: "plugin:<label>" (yes or no)
GROUPS = ("SONG", "LISTENING", "FILE", "OTHER LISTS")

OPS = {
    TEXT: (("contains", "contains"), ("not_contains", "doesn't contain"), ("is", "is"), ("is_not", "isn't"),
           ("starts", "starts with")),
    NUMBER: (("is", "is"), ("at_least", "at least"), ("at_most", "at most"), ("between", "between")),
    DATE: (("in_last", "in the last"), ("not_in_last", "not in the last"), ("never", "never")),
    YESNO: (("is", "is"), ("is_not", "isn't")),
    LIST: (("in", "is in"), ("not_in", "isn't in")),
    MOOD: (("is", "is"), ("is_not", "isn't")),
}
UNITS = (("days", "days", 86400), ("weeks", "weeks", 7 * 86400), ("months", "months", 30.44 * 86400),
         ("years", "years", 365.25 * 86400))
LIMIT_UNITS = (("songs", "songs"), ("minutes", "minutes"), ("hours", "hours"))
ORDERS = (("random", "at random"), ("most_played", "most played first"), ("least_played", "least played first"),
          ("recent", "last played first"), ("longest_ago", "longest ago played first"),
          ("newest", "newest added first"), ("oldest", "oldest added first"),
          ("album", "album and track order"))
SHORT_ORDERS = {"random": "picked at random", "most_played": "most played", "least_played": "least played",
                "recent": "last played", "longest_ago": "longest ago played", "newest": "newest added",
                "oldest": "oldest added", "album": "in album order"}


def kind_of(field):
    if field.startswith(PLUGIN_PREFIX):
        return YESNO
    return FIELDS.get(field, ("", "", TEXT))[2]


def label_of(field):
    if field.startswith(PLUGIN_PREFIX):
        return field[len(PLUGIN_PREFIX):]
    return FIELDS.get(field, (field,))[0]


def op_label(kind, op):
    return dict(OPS[kind]).get(op, op)


def new_rule(field="genre"):
    kind = kind_of(field)
    rule = {"field": field, "op": OPS[kind][0][0], "value": ""}
    if kind == DATE:
        rule.update(value="6", unit="months")
    return rule


def new_list():
    return {"match": "all", "rules": [new_rule()], "limit": {"on": False, "count": 50, "unit": "songs"},
            "order": "album"}


def clean(spec):
    """A smart playlist read from disk, made safe to use (anything odd is dropped or set to the default)."""
    spec = spec if isinstance(spec, dict) else {}
    out = new_list()
    out["match"] = "any" if spec.get("match") == "any" else "all"
    rules = []
    for rule in spec.get("rules") if isinstance(spec.get("rules"), list) else ():
        if not isinstance(rule, dict) or not isinstance(rule.get("field"), str):
            continue
        field = rule["field"]
        if field not in FIELDS and not field.startswith(PLUGIN_PREFIX):
            continue
        kind = kind_of(field)
        op = rule.get("op") if rule.get("op") in dict(OPS[kind]) else OPS[kind][0][0]
        r = {"field": field, "op": op, "value": str(rule.get("value", ""))}
        if kind == NUMBER and op == "between":
            r["value2"] = str(rule.get("value2", ""))
        if kind == DATE:
            r["unit"] = rule.get("unit") if rule.get("unit") in dict((u[0], 1) for u in UNITS) else "months"
        rules.append(r)
    out["rules"] = rules
    limit = spec.get("limit") if isinstance(spec.get("limit"), dict) else {}
    count = limit.get("count")
    out["limit"] = {"on": limit.get("on") is True,
                    "count": count if isinstance(count, int) and not isinstance(count, bool) and count > 0 else 50,
                    "unit": limit.get("unit") if limit.get("unit") in dict(LIMIT_UNITS) else "songs"}
    out["order"] = spec.get("order") if spec.get("order") in dict(ORDERS) else "album"
    picked = spec.get("picked")
    if isinstance(picked, list):
        out["picked"] = [p for p in picked if isinstance(p, str)]
    return out


def _number(text):
    """A number typed by the user; for lengths also "3:30" (minutes and seconds). None if it isn't one."""
    text = str(text).strip().replace(",", ".")
    if not text:
        return None
    if ":" in text:
        parts = text.split(":")
        try:
            value = 0.0
            for part in parts:
                value = value * 60 + float(part or 0)
            return value / 60             # in minutes
        except ValueError:
            return None
    try:
        return float(text)
    except ValueError:
        return None


def _year(text):
    match = re.search(r"\d{4}", str(text or ""))
    return int(match.group()) if match else None


class Context:
    """What the rules look at, besides the songs' details. Built once per refresh."""

    def __init__(self, meta, plays, last_heard, added, favourite, playlists, artist_names, plugin_fields=None,
                 now=None, album_by=None, moods=None):
        self.meta = meta
        self.moods = moods or (lambda path: ())         # path -> its moods (see moods.py)
        self.album_by = album_by or (lambda path: None)     # path -> who its album is by, to sort albums
        self.plays = plays                  # path -> times played
        self.last_heard = last_heard        # path -> epoch seconds, 0 = never
        self.added = added                  # path -> epoch seconds or None
        self.favourite = favourite          # path -> bool
        self.playlists = playlists          # name -> songs
        self.artist_names = artist_names    # path -> the artists' names, split
        self.plugin_fields = plugin_fields or {}     # label -> test(path)
        self.now = time.time() if now is None else now
        self._sets = {}

    def in_playlist(self, name, path):
        songs = self._sets.get(name)
        if songs is None:
            songs = self._sets[name] = set(self.playlists.get(name, ()))
        return path in songs


def _text_of(field, path, ctx):
    m = ctx.meta.get(path) or {}
    if field == "folder":
        return [os.path.dirname(path)]
    if field == "format":
        return [os.path.splitext(path)[1].lstrip(".")]
    if field == "artist":
        names = list(ctx.artist_names(path))
        whole = m.get("artist") or ""
        return [whole] + [n for n in names if n != whole]
    return [m.get(field) or ""]


def _text_test(op, values, wanted):
    wanted = wanted.casefold().strip()
    values = [v.casefold() for v in values]
    if op == "contains":
        return any(wanted in v for v in values)
    if op == "not_contains":
        return not any(wanted in v for v in values)
    if op == "is":
        return any(v == wanted for v in values)
    if op == "is_not":
        return not any(v == wanted for v in values)
    if op == "starts":
        return any(v.startswith(wanted) for v in values)
    return False


def matches(rule, path, ctx):
    field, op = rule["field"], rule["op"]
    kind = kind_of(field)
    if kind == TEXT:
        if field == "folder" and op in ("is", "is_not"):
            values = [os.path.normpath(v) for v in _text_of(field, path, ctx)]
            wanted = os.path.normpath(rule["value"]) if rule["value"].strip() else ""
            return _text_test(op, values, wanted)
        return _text_test(op, _text_of(field, path, ctx), rule["value"])
    if kind == NUMBER:
        m = ctx.meta.get(path) or {}
        if field == "year":
            have = _year(m.get("year"))
        elif field == "length":
            have = (m.get("length") or 0) / 60
        else:
            have = ctx.plays(path)
        a, b = _number(rule["value"]), _number(rule.get("value2", ""))
        if have is None or a is None:
            return False
        if field == "year" or field == "plays":
            have = round(have)
        if op == "is":
            return abs(have - a) < (0.5 / 60 if field == "length" else 0.5)
        if op == "at_least":
            return have >= a
        if op == "at_most":
            return have <= a
        if op == "between":
            if b is None:
                return False
            low, high = min(a, b), max(a, b)
            return low <= have <= high
        return False
    if kind == DATE:
        when = ctx.last_heard(path) if field == "last_played" else ctx.added(path)
        if op == "never":
            return not when
        amount = _number(rule["value"])
        if amount is None:
            return False
        seconds = amount * dict((u[0], u[2]) for u in UNITS).get(rule.get("unit"), 30.44 * 86400)
        recent = bool(when) and when >= ctx.now - seconds
        return recent if op == "in_last" else not recent
    if kind == YESNO:
        if field == "favourite":
            yes = ctx.favourite(path)
        else:
            test = ctx.plugin_fields.get(label_of(field))
            try:
                yes = bool(test(path)) if test else False
            except Exception:       # (a plugin's mistake shouldn't break the list)
                yes = False
        return yes if op == "is" else not yes
    if kind == LIST:
        inside = ctx.in_playlist(rule["value"], path)
        return inside if op == "in" else not inside
    if kind == MOOD:
        has = rule["value"] in ctx.moods(path)
        return has if op == "is" else not has
    return False


def _order_key(order, ctx):
    meta = ctx.meta
    if order == "most_played":
        return lambda p: (-ctx.plays(p), -ctx.last_heard(p))
    if order == "least_played":
        return lambda p: (ctx.plays(p), ctx.last_heard(p))
    if order == "recent":
        return lambda p: -ctx.last_heard(p)
    if order == "longest_ago":
        return lambda p: ctx.last_heard(p)
    if order == "newest":
        return lambda p: -(ctx.added(p) or 0)
    if order == "oldest":
        return lambda p: ctx.added(p) or float("inf")

    def album(p):
        m = meta.get(p) or {}
        return (ctx.album_by(p) or (m.get("albumartist") or m.get("artist") or "").casefold(), (m.get("album") or "").casefold(),
                m.get("discnumber") or 0, m.get("tracknumber") or 999, os.path.basename(p).casefold())
    return album


def songs(spec, library, ctx):
    """The songs of a smart playlist right now, in its order. For "at random" with a limit, the songs
    picked earlier stay as long as they still match; spec["picked"] is updated."""
    rules = spec["rules"]
    test = all if spec["match"] == "all" else any
    found = [p for p in library if rules and test(matches(r, p, ctx) for r in rules)] if rules else list(library)
    limit, order = spec["limit"], spec["order"]
    if order == "random":
        if not limit["on"]:
            found.sort(key=_order_key("album", ctx))
            return found
        still = set(found)
        kept = [p for p in spec.get("picked", ()) if p in still]
        rest = [p for p in found if p not in set(kept)]
        random.shuffle(rest)
        chosen = _cut(kept + rest, limit, ctx)
        spec["picked"] = list(chosen)
        return chosen
    spec.pop("picked", None)
    found.sort(key=_order_key(order, ctx))
    return _cut(found, limit, ctx) if limit["on"] else found


def _cut(paths, limit, ctx):
    if limit["unit"] == "songs":
        return paths[:limit["count"]]
    seconds = limit["count"] * (60 if limit["unit"] == "minutes" else 3600)
    out, total = [], 0
    for p in paths:
        length = (ctx.meta.get(p) or {}).get("length") or 0
        if out and total + length > seconds:
            break
        out.append(p)
        total += length
    return out


def describe(rule):
    """A rule as a short text: Genre contains “Game”."""
    field, op = rule["field"], rule["op"]
    kind = kind_of(field)
    name = label_of(field)
    words = op_label(kind, op)
    if kind == TEXT:
        return f"{name} {words} “{rule['value']}”"
    if kind == NUMBER:
        if op == "between":
            return f"{name} between {rule['value']} and {rule.get('value2', '')}"
        return f"{name} {words} {rule['value']}"
    if kind == DATE:
        if op == "never":
            return "Never played" if field == "last_played" else f"{name}: never"
        return f"{name} {words} {rule['value']} {rule.get('unit', 'months')}"
    if kind == YESNO:
        return name if op == "is" else f"Not: {name.lower() if field == 'favourite' else name}"
    if kind == LIST:
        return f"{words.capitalize()} “{rule['value']}”"
    if kind == MOOD:
        return f"Mood {words} {rule['value']}"
    return name


def describe_limit(spec):
    limit = spec["limit"]
    order = SHORT_ORDERS.get(spec["order"], "")
    if not limit["on"]:
        return "" if spec["order"] in ("album", "random") else order
    unit = limit["unit"] if limit["count"] != 1 else limit["unit"].rstrip("s")
    if limit["unit"] == "songs":
        return f"{limit['count']:,} {order}"
    return f"{limit['count']:,} {unit}, {order}"


def stat_kind(spec):
    """Which extra column a smart playlist shows: what it's ordered by."""
    return {"most_played": "plays", "least_played": "plays", "recent": "last", "longest_ago": "last",
            "newest": "added", "oldest": "added"}.get(spec["order"])
