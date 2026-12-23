"""What can be in a link for OBS, such as http://127.0.0.1:8767/countdown?look=ring&style=neon: then that source always looks like that, and
several can be there at once. Something that isn't in it, or that isn't known, follows the settings."""

import re
from urllib.parse import parse_qsl, urlencode

COUNTDOWN = {"card": "Card", "digits": "Big digits", "ring": "Ring", "flip": "Flip clock", "digital": "Digital", "blocky": "Blocky", "banner": "Banner",
             "thin": "Thin bar"}          # (each is a class of body in countdown.html)
QUEUE = {"list": "List", "covers": "Covers", "next": "Next song", "departures": "Departures", "blocky": "Blocky", "mixtape": "Mixtape",
         "line": "One line", "ticker": "Ticker"}      # (the same in queue.html)
SONG = {"bar": "Wide bar", "card": "Card", "words": "Only text", "cassette": "Cassette", "record": "Record", "blocky": "Blocky",
        "departures": "Departures", "strip": "Strip"}       # (in overlay.html)
BIG = {"side": "Side by side", "middle": "In the middle", "turntable": "Record player", "blocky": "Blocky", "departures": "Departures",
       "count": "Big countdown", "full": "Whole cover", "cassette": "Cassette"}         # (in big.html)
EVENTS = {"list": "List", "bubbles": "Bubbles", "blocky": "Blocky", "arrivals": "Arrivals", "receipt": "Receipt", "guestbook": "Guest book",
          "line": "One line", "ticker": "Ticker"}           # of the events list (in queue.html)
POLL = {"card": "Card", "bar": "One bar", "columns": "Columns", "blocky": "Blocky"}         # (in poll.html)
CREDITS = {"roll": "Roll", "cards": "Song cards", "ticker": "Ticker"}                       # (in credits.html)
SIDES = ("left", "right")
BACK = range(101)               # of the background, in %
# page -> {what's in the link: (what it is in "look" of its state, what it can be)}
WORDS = {"": {"look": ("layout", tuple(SONG)), "side": ("side", SIDES), "back": ("opacity", BACK)},
         "countdown": {"look": ("look", tuple(COUNTDOWN)), "side": ("side", ("left", "center", "right")), "back": ("back", BACK)},
         "queue": {"look": ("layout", tuple(QUEUE)), "order": ("order", ("down", "up")), "side": ("side", SIDES), "back": ("back", BACK)},
         "eventlist": {"look": ("layout", tuple(EVENTS)), "side": ("side", SIDES), "back": ("back", BACK)},
         "big": {"look": ("look", tuple(BIG)), "back": ("back", ("cover", "color", "dark", "none")), "next": ("next", ("right", "bottom", "off"))},
         "chat": {"look": ("look", ("clean", "bubbles", "panel", "blocky")), "new": ("new", ("bottom", "top"))},
         "chatone": {"look": ("look", ("clean", "bubbles", "panel", "blocky"))},
         "league": {"look": ("look", ("rank", "kda", "line")), "queue": ("queue", ("auto", "solo", "flex")),
                    "card": ("card", ("standard", "glass", "bare"))},
         "poll": {"look": ("look", tuple(POLL)), "side": ("side", ("left", "center", "right")), "back": ("back", BACK)},
         "alert": {"side": ("from", ("left", "right", "top", "bottom")), "size": ("size", ("large", "small"))}}
WORDS["events"] = WORDS["leaguealerts"] = WORDS["alert"]
WORDS["wall"] = {"look": ("how", ("float", "rain", "pile"))}
WORDS["credits"] = {"look": ("look", tuple(CREDITS)), "speed": ("speed", ("slow", "normal", "fast"))}


def plain(name):
    return re.sub(r"[\W_]", "", name.casefold())


def find(name, names):
    """The id that's meant with this name, in {id: name}, or None."""
    if name in names:
        return name
    return next((one for one, called in names.items() if plain(name) and plain(name) in (plain(one), plain(called))), None)


def read(query):
    """{word: value} of the part after the ? in a link."""
    return {word: value.strip()[:80] for word, value in parse_qsl(query, max_num_fields=20)}


def look(page, state, asked):
    """The state of a page (it isn't changed itself), for a source with this in its link."""
    found = {}
    for word, (key, values) in WORDS[page].items():
        value = asked.get(word, "").casefold()
        if values is BACK and value.isdecimal() and int(value[:4]) in BACK:
            found[key] = int(value)
        elif values is not BACK and value in values:
            found[key] = value
    if found and "look" in state:
        state = {**state, "look": {**state["look"], **found}}
    if page in ("alert", "events", "leaguealerts") and "look" in asked and state.get("on"):
        name = find(asked["look"], {one: one for one in state["variations"]})
        if name is not None:
            state = {**state, "variation": name, "base": state["variations"][name]}
    return state


def write(**words):
    """The part of a link with these."""
    return "?" + urlencode(words)
