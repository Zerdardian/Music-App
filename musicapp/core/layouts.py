"""How the main window is laid out: where the sidebar, the player, the cover and the play buttons are,
and what's hidden. A few come with the player; the user's own are .json files in data/layouts.

A layout has nothing to do with the colours (see themes.py): every one works with every theme.
"""

import json
import os
import re

from .jsonfile import write_json

SIDEBAR_WIDTH = (170, 360)      # least and most
COVER_SIZE = (40, 320)
LARGEST_FILE = 100_000          # bytes; a layout has about 500
BLOCK_SIZE = (60, 400)         # the height of a block from a plugin
SHARE, USUAL_SHARE = (10, 12000), 1000     # of the column's height, compared to the other blocks in it
SIDE_WIDTH = (160, 420)        # of the column next to the songs
PANEL_WIDTH = (300, 460)       # of the player's own column ("panel"): the cover is as wide as that
PANEL_EDGE = 22                 # room around the cover there
SLIM_COVER = (32, 64)          # in the slim player, on one line
ROW_HEIGHTS = (20, 80)
LARGE = 100                     # under the sidebar: a cover larger than this is above the title, not next to it

STANDARD = {"name": "Standard", "sidebar": "left", "sidebar_width": 210, "player": "bottom",
            "beside": False, "cover": "left", "cover_size": 96, "controls": "center", "hidden": [],
            "side_width": 240, "blocks": [], "panel_width": 380, "slim": False}
# player: "side" is under the sidebar, so the songs have the full height; "panel" is a column of its own on
# the other side of the songs, with a cover as wide as that column. beside: the line with the time and the
# buttons are next to the cover, not below it; slim: everything on one line (both only at the top or bottom).
# own_look: while this layout is in use, its own rows and text: {"row_height": pixels, "smaller_text": points}
# (see app.current_look). Changing them then changes them for this layout only.
PLACES = {"sidebar": ("left", "right"), "player": ("bottom", "top", "side", "panel"), "cover": ("left", "right"),
          "controls": ("left", "center", "right")}
# blocks: from plugins, [{"block": "plugin/block", "place": …, "size": its height}], from top to bottom. In
# the column next to the songs ("side", on the other side than the sidebar) they share the height: evenly,
# or as their "share" says.
BLOCK_PLACES = ("sidebar", "below", "side")
MOST_BLOCKS = 12
BLOCK = re.compile(r"[a-z0-9][a-z0-9_-]{0,40}/[a-z0-9][a-z0-9_-]{0,40}")
# What can be hidden. Not the list of songs, or there'd be no way to choose one. Not the player, its
# title, the line with the time and the play button either: then it's no player anymore.
HIDEABLE = {"sidebar": "Sidebar", "smart": "Smart lists", "search": "Search", "random": "Play random",
            "mini": "Mini player button", "settings": "Settings button", "cover": "Cover", "skip": "Previous and next",
            "stop": "Stop", "shuffle": "Shuffle", "repeat": "Repeat", "loop": "Endless loop",
            "sleep": "Sleep", "eq": "Equalizer",
            "volume": "Volume"}

DEFAULT = "standard"
PREFIX = "my:"
LAYOUTS = {DEFAULT: STANDARD,
           "right": {**STANDARD, "name": "Sidebar right", "sidebar": "right"},
           "top": {**STANDARD, "name": "Player on top", "player": "top"},
           "long": {**STANDARD, "name": "Long list", "player": "side", "sidebar_width": 220, "cover_size": 56},
           "cover": {**STANDARD, "name": "Cover and buttons", "beside": True, "cover_size": 164, "controls": "left"},
           "both": {**STANDARD, "name": "List and cover", "player": "side", "sidebar_width": 240,
                    "cover_size": 216},
           "next": {**STANDARD, "name": "Up next beside",
                    "blocks": [{"block": "player/next", "place": "side", "size": 182}]},
           "covers": {**STANDARD, "name": "Up next below", "player": "side", "sidebar_width": 220, "cover_size": 56,
                      "blocks": [{"block": "player/next", "place": "below", "size": 182}]},
           "bigcover": {**STANDARD, "name": "Big cover", "player": "panel", "sidebar_width": 200, "panel_width": 380},
           "compact": {**STANDARD, "name": "Compact", "sidebar_width": 170, "slim": True, "cover_size": 42,
                       "hidden": ["random", "mini", "stop", "eq"], "own_look": {"row_height": 26, "smaller_text": 1}}}


def slim(layout):
    """Is the player on one line?"""
    return layout.get("slim") is True and layout["player"] in ("bottom", "top")


def cover_limits(layout):
    """The least and most the cover can be here."""
    if layout["player"] == "panel":
        most = max(COVER_SIZE[0], layout.get("panel_width", STANDARD["panel_width"]) - 2 * PANEL_EDGE)
        return most, most                   # (as wide as the column)
    if slim(layout):
        return SLIM_COVER
    if layout["player"] == "side":
        return COVER_SIZE[0], min(COVER_SIZE[1], layout["sidebar_width"] - 24)
    return (110, 260) if layout["beside"] else (56, 200)


def cover_size(layout):
    least, most = cover_limits(layout)
    return max(least, min(most, layout["cover_size"]))


def large_cover(layout):
    """Is the cover above the title?"""
    return layout["player"] == "panel" or layout["player"] == "side" and cover_size(layout) > LARGE


def share_heights(height, shares):
    """How high the blocks in the column are, in pixels: each as its share says, but never very low."""
    least, heights = min(BLOCK_SIZE[0], height // len(shares)), {}
    left = dict(enumerate(shares))
    while left:
        room, total = height - sum(heights.values()), sum(left.values())
        low = [i for i, share in left.items() if room * share / total < least]
        if not low:                 # (rounded so that together they're exactly as high as the column)
            upto = done = 0
            for i, share in left.items():
                upto += share
                heights[i] = round(room * upto / total) - done
                done += heights[i]
            break
        for i in low:
            heights[i] = least
            del left[i]
    return [heights[i] for i in range(len(shares))]


def _size(value, limits, usual):
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value == value:
        return int(max(limits[0], min(limits[1], value)))
    return usual


def _clean_blocks(blocks):
    found = {}
    for block in blocks if isinstance(blocks, list) else []:
        name = block.get("block") if isinstance(block, dict) else None
        if isinstance(name, str) and BLOCK.fullmatch(name) and name not in found and len(found) < MOST_BLOCKS \
                and block.get("place") in BLOCK_PLACES:
            found[name] = {"block": name, "place": block["place"], "size": _size(block.get("size"), BLOCK_SIZE, 120)}
            share = _size(block.get("share"), SHARE, USUAL_SHARE)
            if share != USUAL_SHARE:
                found[name]["share"] = share
    return list(found.values())


def clean(content):
    """A complete layout from what's in a file: whatever is missing or wrong is as in the standard one."""
    layout = dict(STANDARD)
    for key, places in PLACES.items():
        if content.get(key) in places:
            layout[key] = content[key]
    for key, limits in (("sidebar_width", SIDEBAR_WIDTH), ("cover_size", COVER_SIZE), ("side_width", SIDE_WIDTH),
                        ("panel_width", PANEL_WIDTH)):
        layout[key] = _size(content.get(key), limits, STANDARD[key])
    layout["blocks"] = _clean_blocks(content.get("blocks"))
    layout["beside"] = content.get("beside") is True
    layout["slim"] = content.get("slim") is True
    own = content.get("own_look")
    if isinstance(own, dict):
        layout["own_look"] = {"row_height": _size(own.get("row_height"), ROW_HEIGHTS, 26),
                              "smaller_text": _size(own.get("smaller_text"), (0, 4), 0)}
    hidden = content.get("hidden")
    layout["hidden"] = [part for part in HIDEABLE if part in hidden] if isinstance(hidden, list) else []
    name = content.get("name")
    layout["name"] = " ".join(name.encode("utf-8", "ignore").decode().split())[:40] if isinstance(name, str) else ""
    return layout


def _read(path):
    """What's in a file with a layout. ValueError (with what's wrong) if that's nothing useful."""
    try:
        if os.path.getsize(path) > LARGEST_FILE:
            raise ValueError("it isn't a layout")
        with open(path, encoding="utf-8-sig") as f:
            text = f.read()
    except (OSError, UnicodeError):
        raise ValueError("it can't be read") from None
    try:
        content = json.loads(text)
    except (ValueError, RecursionError):
        raise ValueError("it can't be read") from None
    if not isinstance(content, dict):
        raise ValueError("it isn't a layout")
    return content


def read_shared(path):
    """A layout from a file someone chose, such as one from somebody else. ValueError if it isn't one."""
    content = _read(path)
    if not all(content.get(key) in places for key, places in PLACES.items()):
        raise ValueError("it isn't a layout")       # (a theme is also a .json file, for example)
    layout = clean(content)
    layout["name"] = layout["name"] or " ".join(os.path.splitext(os.path.basename(path))[0].split())[:40]
    return layout


def without_file(layout):
    """What goes in a file: everything but where that file is."""
    return {key: value for key, value in layout.items() if key != "file"}


def load(folder):
    """Put the user's layouts in LAYOUTS. Returns the problems: [(file, what's wrong)]."""
    found, problems = {}, []
    try:
        files = sorted((f for f in os.listdir(folder) if f.lower().endswith(".json")), key=str.casefold)
    except OSError:
        files = []
    for file in files:
        path = os.path.join(folder, file)
        try:
            layout = clean(_read(path))
        except ValueError as exc:
            problems.append((file, str(exc)))
            continue
        layout["name"] = layout["name"] or file[:-5]
        found[PREFIX + file[:-5]] = {**layout, "file": path}
    for name in [n for n in LAYOUTS if n.startswith(PREFIX) and n not in found]:
        del LAYOUTS[name]
    LAYOUTS.update(found)
    return problems


def save(layout, path=None):
    """Write a layout to its file (or to another one). Returns False if that doesn't work."""
    try:
        return write_json(path or layout["file"], without_file(layout)) is not False
    except OSError:
        return False
