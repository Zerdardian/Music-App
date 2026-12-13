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
BLOCK_SIZE = (60, 400)         # the height of a block from a plugin
SIDE_WIDTH = (160, 420)        # of the column next to the songs
LARGE = 100                     # under the sidebar: a cover larger than this is above the title, not next to it

STANDARD = {"name": "Standard", "sidebar": "left", "sidebar_width": 210, "player": "bottom",
            "beside": False, "cover": "left", "cover_size": 96, "controls": "center", "hidden": [],
            "side_width": 240, "blocks": []}
# player: "side" is under the sidebar, so the songs have the full height. beside: the line with the time
# and the buttons are next to the cover, not below it (only when the player is at the top or bottom).
PLACES = {"sidebar": ("left", "right"), "player": ("bottom", "top", "side"), "cover": ("left", "right"),
          "controls": ("left", "center", "right")}
# blocks: from plugins, [{"block": "plugin/block", "place": …, "size": its height}], from top to bottom. In
# the column next to the songs ("side", on the other side than the sidebar) they share the height.
BLOCK_PLACES = ("sidebar", "below", "side")
MOST_BLOCKS = 12
BLOCK = re.compile(r"[a-z0-9][a-z0-9_-]{0,40}/[a-z0-9][a-z0-9_-]{0,40}")
# What can be hidden. Not the list of songs, or there'd be no way to choose one. Not the player, its
# title, the line with the time and the play button either: then it's no player anymore.
HIDEABLE = {"sidebar": "Sidebar", "smart": "Smart lists", "search": "Search", "random": "Play random",
            "mini": "Mini player button", "settings": "Settings button", "cover": "Cover", "skip": "Previous and next",
            "stop": "Stop", "shuffle": "Shuffle", "repeat": "Repeat", "sleep": "Sleep", "volume": "Volume"}

DEFAULT = "standard"
PREFIX = "my:"
LAYOUTS = {DEFAULT: STANDARD,
           "right": {**STANDARD, "name": "Sidebar right", "sidebar": "right"},
           "top": {**STANDARD, "name": "Player on top", "player": "top"},
           "long": {**STANDARD, "name": "Long list", "player": "side", "sidebar_width": 220, "cover_size": 56},
           "cover": {**STANDARD, "name": "Big cover", "beside": True, "cover_size": 164, "controls": "left"},
           "both": {**STANDARD, "name": "List and cover", "player": "side", "sidebar_width": 240,
                    "cover_size": 216}}


def cover_limits(layout):
    """The least and most the cover can be here."""
    if layout["player"] == "side":
        return COVER_SIZE[0], min(COVER_SIZE[1], layout["sidebar_width"] - 24)
    return (110, 260) if layout["beside"] else (56, 200)


def cover_size(layout):
    least, most = cover_limits(layout)
    return max(least, min(most, layout["cover_size"]))


def large_cover(layout):
    """Is the cover above the title?"""
    return layout["player"] == "side" and cover_size(layout) > LARGE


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
    return list(found.values())


def clean(content):
    """A complete layout from what's in a file: whatever is missing or wrong is as in the standard one."""
    layout = dict(STANDARD)
    for key, places in PLACES.items():
        if content.get(key) in places:
            layout[key] = content[key]
    for key, limits in (("sidebar_width", SIDEBAR_WIDTH), ("cover_size", COVER_SIZE), ("side_width", SIDE_WIDTH)):
        layout[key] = _size(content.get(key), limits, STANDARD[key])
    layout["blocks"] = _clean_blocks(content.get("blocks"))
    layout["beside"] = content.get("beside") is True
    hidden = content.get("hidden")
    layout["hidden"] = [part for part in HIDEABLE if part in hidden] if isinstance(hidden, list) else []
    name = content.get("name")
    layout["name"] = " ".join(name.split())[:40] if isinstance(name, str) else ""
    return layout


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
            with open(path, encoding="utf-8-sig") as f:
                content = json.load(f)
        except (OSError, ValueError):
            problems.append((file, "it can't be read"))
            continue
        if not isinstance(content, dict):
            problems.append((file, "it isn't a layout"))
            continue
        layout = clean(content)
        layout["name"] = layout["name"] or file[:-5]
        found[PREFIX + file[:-5]] = {**layout, "file": path}
    for name in [n for n in LAYOUTS if n.startswith(PREFIX) and n not in found]:
        del LAYOUTS[name]
    LAYOUTS.update(found)
    return problems


def save(layout):
    """Write a layout to its file. Returns False if that doesn't work."""
    try:
        return write_json(layout["file"], {k: v for k, v in layout.items() if k != "file"}) is not False
    except OSError:
        return False
