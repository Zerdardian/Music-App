"""The variations of an alert: how it's put together and comes in. Eighteen are in alert.html (six of them made for gifted subs); the user can make their own, which start
as one of those, with CSS for the class of their name. The class of a variation is its id.

One of the user's is {"id", "name", "base"}. They're kept in the settings, as their CSS is on the Styling page; a style
that was saved from there has them too.
"""

import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
READY = {"card": "Card", "unlocked": "Unlocked", "bubble": "Speech bubble", "banner": "Banner", "letters": "Big letters",
         "line": "News line", "neon": "Neon", "popup": "Pop-up window", "stamp": "Stamp", "trading": "Trading card", "spire": "Spire card",
         "blocky": "Blocky", "giftbox": "Gift box", "rain": "Present rain", "raincorner": "Present rain, in a corner",
         "rainthird": "Present rain, lower third", "fromto": "From → To", "confetti": "Confetti cannon"}
# Names that mean something else in alert.html.
TAKEN = {*READY, "left", "right", "top", "bottom", "large", "small", "rolling", "rare", "shown", "still", "preview", "own", "one", "bits", "plus",
         "tint-red", "tint-green", "tint-blue", "tint-purple", "tint-orange",
         "joined", "toast", "challenge", "slot", "headline", "gem", "count"}
MOST = 30
# How a card is put together and comes in: not in the CSS to start from, as it's the same for all that are made from it.
SHAPE = ("position:", "display:", "max-width:", "min-width:", "opacity:", "transform:", "transition:", "overflow:", "flex:", "white-space:",
         "text-overflow:", "align-items:", "justify-content:")


def slug(text):
    """A name as it can be in a class: "Sad trombone!" -> "sad-trombone"."""
    return re.sub(r"[\W_]+", "-", str(text).casefold()).strip("-")[:40].strip("-")


def sound_class(name):
    return "sound-" + (slug(name) or "other")


def group_class(name):
    return "group-" + slug(name) if slug(name) else ""


def new_id(name, taken=()):
    """The id of a new variation with this name, or "" if it has no letter in it."""
    start = slug(name)
    if not re.search(r"[^\W\d_]", start):
        return ""
    if not start[0].isalpha() or start.startswith(("sound-", "group-")):
        start = "my-" + start
    found, n = start, 2
    while found in TAKEN or found in taken:
        found, n = f"{start}-{n}", n + 1
    return found


def clean(variations):
    """Those from a file or the settings, without what can't be right."""
    good = []
    for one in variations if isinstance(variations, list) else ():
        if isinstance(one, dict) and isinstance(one.get("id"), str) and isinstance(one.get("name"), str) and one.get("base") in READY:
            vid, name = one["id"], " ".join(one["name"].split())[:30]
            if name and vid == slug(vid) and vid and vid not in TAKEN and vid not in [g["id"] for g in good]:
                good.append({"id": vid, "name": name, "base": one["base"]})
    return good[:MOST]


def _parts():
    with open(os.path.join(HERE, "alert.html"), encoding="utf-8") as f:
        return f.read().split("/* parts */", 1)[1].split("/* small:", 1)[0]


def css(base, vid=None):
    """The CSS of a ready-made variation, to change; vid: for this one of the user instead."""
    text = re.sub(r"/\*.*?\*/", "", _parts(), flags=re.DOTALL)
    rules = re.findall(rf"^body\.{base}\b[^{{}}]*\{{[^{{}}]*\}}", text, re.MULTILINE)
    if base == "card":                      # (the others start from this one)
        rules = re.findall(r"^#(?:panel|picture|title|text)\s*\{[^{}]*\}", text, re.MULTILINE)
        rules = ["body.card " + rule for rule in rules]
    out = []
    for rule in rules:
        where, _, inside = rule.partition("{")
        where = re.sub(rf"\.{base}\b", "." + (vid or base), " ".join(where.split()))
        # (the ; of a line, not one inside brackets)
        lines = [" ".join(line.split()) for line in re.split(r";(?![^(]*\))", inside.rstrip("} \n")) if line.strip() and
                 not (base == "card" and line.strip().startswith(SHAPE))]
        out.append(where + " {\n" + "".join(f"  {line};\n" for line in lines) + "}")
    return "\n".join(out) + "\n"


def has_css(text, vid):
    """Is there something about this variation in the user's CSS? Returns where it is, or -1."""
    found = re.search(rf"\.{re.escape(vid)}(?![\w-])", re.sub(r"/\*.*?\*/", lambda m: " " * len(m.group()), text, flags=re.DOTALL))
    return text.rfind("\n", 0, found.start()) + 1 if found else -1
