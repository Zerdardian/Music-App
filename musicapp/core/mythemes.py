"""The user's own themes: one .json file each, in data/themes. They join the standard ones in THEMES.

    {"name": "Ocean", "background": "#0f1b2a", "panel": "#16273b", "text": "#e6eef7",
     "softer_text": "#8ba0b8", "highlight": "#2a4360", "icons": "#c2d2e4", "accent": "#35b6e6"}

"accent" can be left out: then the accent colour that's chosen in Settings is used.
"""

import json
import os
import re

from .jsonfile import write_json
from .storage import playlist_filename as safe_name
from .themes import THEMES, contrast

# In the file -> role, name in the editor, where it's used
COLORS = {"background": ("BG", "Background", "Behind everything"),
          "panel": ("PANEL", "Lists", "The sidebar, the songs and buttons"),
          "text": ("FG", "Text", "Titles and other important text"),
          "softer_text": ("MUTED", "Softer text", "Artists, headings and explanations"),
          "highlight": ("TRACK_BG", "Highlight", "The selected song, and the song's line"),
          "icons": ("SOFT", "Icons", "The buttons at the top"),
          "accent": ("ACCENT", "Accent", "The play button and what's playing")}
OPTIONAL = ("accent",)
PREFIX = "my:"                  # of the names of these themes in THEMES and the settings


def color(text):
    """"#rrggbb" from what someone typed ("1DB954", "#fff"), or None."""
    text = text.strip().lstrip("#").lower() if isinstance(text, str) else ""
    if re.fullmatch("[0-9a-f]{3}", text):
        text = "".join(c * 2 for c in text)
    return "#" + text if re.fullmatch("[0-9a-f]{6}", text) else None


def is_dark(background):
    return contrast(background, "#ffffff") >= contrast(background, "#000000")


def make(name, colors, path):
    """A theme for THEMES. `colors`: role -> "#rrggbb"."""
    return {"name": name, "dark": is_dark(colors["BG"]), "file": path, **colors}


def _read(path):
    """Raises ValueError with something to tell the user."""
    try:
        with open(path, encoding="utf-8-sig") as f:
            content = json.load(f)
    except (OSError, ValueError):
        raise ValueError("it can't be read") from None
    if not isinstance(content, dict):
        raise ValueError("it isn't a theme")
    colors = {}
    for key, (role, _label, _use) in COLORS.items():
        value = color(content.get(key))
        if value is not None:
            colors[role] = value
        elif key not in OPTIONAL or content.get(key):
            raise ValueError(f"“{key}” should be a colour such as #1db954")
    name = content.get("name")
    name = " ".join(name.split())[:40] if isinstance(name, str) else ""
    return make(name or os.path.splitext(os.path.basename(path))[0], colors, path)


def load(folder):
    """Put the themes of this folder in THEMES. Returns the problems: [(file, what's wrong)]."""
    found, problems = {}, []
    try:
        files = sorted((f for f in os.listdir(folder) if f.lower().endswith(".json")), key=str.casefold)
    except OSError:
        files = []
    for file in files:
        try:
            found[PREFIX + file[:-5]] = _read(os.path.join(folder, file))
        except ValueError as exc:
            problems.append((file, str(exc)))
    for name in [n for n in THEMES if n.startswith(PREFIX) and n not in found]:
        del THEMES[name]
    THEMES.update(found)
    return problems


def new_file(folder, name):
    """A path for a new theme with this name."""
    base = file = safe_name(name)
    number = 2
    while os.path.exists(os.path.join(folder, file + ".json")):
        file = f"{base} {number}"
        number += 1
    return os.path.join(folder, file + ".json")


def save(theme):
    """Write a theme to its file. Returns False if that doesn't work."""
    content = {"name": theme["name"]}
    content.update({key: theme[role] for key, (role, _label, _use) in COLORS.items() if role in theme})
    try:
        return write_json(theme["file"], content) is not False
    except OSError:
        return False


def warnings(theme, accent):
    """What will be hard to see with these colours."""
    found = []

    def check(role, on, least, text):
        if min(contrast(accent if role == "ACCENT" else theme[role], theme[other]) for other in on) < least:
            found.append(text)
    check("FG", ("BG", "PANEL"), 4.5, "Text is hard to read on the background or the lists.")
    check("FG", ("TRACK_BG",), 3, "Text is hard to read on the highlight.")
    check("MUTED", ("BG", "PANEL"), 3, "Softer text is hard to read.")
    check("ACCENT", ("BG", "PANEL"), 2.5, "The accent is hard to see.")
    check("TRACK_BG", ("PANEL",), 1.12, "The highlight is hard to see on the lists.")
    check("SOFT", ("BG",), 2.5, "The icons are hard to see.")
    return found
