"""Alerts in OBS for other plugins, such as a sound that a viewer played. They get this object with
api.shared("obs", "alerts") (None while this plugin is off), and decide what's shown and when. The alerts of Stream helper (follows,
subs, raids, …) have a source of their own: api.shared("obs", "events"), the same kind of object with part "events"; and its alerts of
League of Legends one more: api.shared("obs", "league_alerts"), part "leaguealerts" (at /league/alerts)."""

import time
from urllib.parse import quote

from .alertdraw import draw
from .variations import READY, group_class, sound_class

SIZE = (500, 160)               # same as in alert.html
ROLL = 1.4                      # seconds that names roll by before the alert shows the right one; same as in alert.html
WATCHING = 2.0                  # seconds: OBS asks for the page five times a second
BIGGEST = 8_000_000             # bytes of a picture
BITS = "#a970ff"                # the colour of one that was paid with Bits
MOVES = ("none", "fade", "grow", "shrink", "left", "right", "top", "bottom", "pop", "blur", "wipe", "spin")     # as in alert.html
KEEP = 30                       # pictures and videos of alerts that the server still has (the last ones)


def box_key(box):
    """How a box is known: "" for the first one (number 1), otherwise its number or name, as a short text."""
    box = str(box or "").strip().casefold()[:30]
    return "" if box in ("", "1") else box


class Alerts:
    size, roll = SIZE, ROLL

    def __init__(self, plugin, part="alert"):
        self.plugin, self.part = plugin, part
        self.send_to = None     # another one (of the other part) that shows these instead
        self._number = int(time.time())         # (OBS keeps the page open when the player restarts)
        self._lines = {}        # box (see box_key) -> [the alert, when it began, until when]: each box shows one at a time
        self._hype = None       # the bar of a hype train (only part "events"): see hype()
        self._hype_box = ""     # which box shows it (see box_key)
        self.look = {"size": "large", "from": "left"}
        self.examples = None    # a function of that plugin: [{"name", "group", "color"}], sounds that the Styling page can show

    @property
    def link(self):
        """For the source in OBS."""
        return {"alert": self.plugin.alert_link, "events": self.plugin.events_link}.get(self.part) or self.plugin.league_alerts_link

    @property
    def page(self):
        """The same for a browser; with ?preview it shows examples."""
        return self.plugin.page + ("league/alerts" if self.part == "leaguealerts" else self.part)

    @property
    def watched(self):
        """Is the source in a scene that's open now in OBS? (Otherwise nobody sees an alert.)"""
        if self.send_to is not None:
            return self.send_to.watched
        return self.box_watched("")

    def box_watched(self, box):
        """The same for one box (a source with ?box= in its link)."""
        if self.send_to is not None:
            return self.send_to.box_watched(box)
        box = self.plugin.server.box_of(self.part, box)
        return time.monotonic() - self.plugin.server.asked.get(self.part + ("#" + box if box else ""), -1e9) < WATCHING

    @property
    def open_boxes(self):
        """The boxes that are open in OBS now: their keys ("" is the first one)."""
        now, start = time.monotonic(), self.part + "#"
        found = [""] if self.box_watched("") else []
        return found + [key[len(start):] for key, at in list(self.plugin.server.asked.items())
                        if key.startswith(start) and now - at < WATCHING]

    def name_boxes(self, names):
        """{number (as text): name} of the boxes, so that a link may say ?box=name too."""
        self.plugin.server.box_names[self.part] = {box_key(number): str(name) for number, name in names.items()}

    def box_link(self, box):
        """The link for OBS of a box."""
        box = box_key(box)
        return self.link + (("&" if "?" in self.link else "?") + "box=" + quote(box) if box else "")

    def ready(self, number):
        """Has the source in OBS loaded the video of this alert, so it can play? (See show().)"""
        return number in self.plugin.server.ready

    def set_look(self, size, side):
        """size: "large" or "small"; side: where it comes from: "left", "right", "top" or "bottom"."""
        self.look = {"size": size, "from": side}
        self.refresh()

    # ------------------------------------------------------------ variations
    @property
    def variations(self):
        """{id: name} of those to choose from: the ready-made ones, and the user's own."""
        return {**READY, **{one["id"]: one["name"] for one in self.plugin.own_variations}}

    def base(self, variation):
        """The ready-made one that a variation is, or is made from. (One that's gone is a card.)"""
        return variation if variation in READY else next(
            (one["base"] for one in self.plugin.own_variations if one["id"] == variation), "card")

    @staticmethod
    def class_of(name, group=False):
        """What a sound (or its group) is called in the CSS."""
        return group_class(name) if group else sound_class(name)

    def edit_css(self, name=""):
        """Open the Styling page on the alerts, with CSS for this sound."""
        self.plugin.edit_alert(name, self.part)

    def picture(self, size, variation="card", **about):
        """About how one looks, as a PIL image of this size: see alertdraw.py."""
        return draw(size, self.base(variation), **about)

    def preview(self, looks=(), title="", group="", color=""):
        """The address with examples: looks: for a sound, a random one and a rare one, a list of variations each."""
        values = {"look": ",".join("+".join(look) for look in looks)} if looks else {}
        if title:
            values.update(title=title, color=color or "", classes=",".join(filter(None, (sound_class(title), group_class(group)))))
        return self.page + "?preview" + "".join(f"&{key}={quote(value, safe=',+')}" for key, value in values.items() if value)

    # ------------------------------------------------------------ showing one
    @staticmethod
    def show_takes():
        """What show() takes since 1.13.0, so a plugin knows it can send it (not to an older one)."""
        return ("gift", "hype_box")

    def show(self, title, text="", user="", icon="♪", picture=None, color="", seconds=3.0, roll=(), rare=False, variation="card",
             group="", bits=0, show_bits=True, kind="", card=None, video=None, only_video=False, box="", video_from=0.0,
             motion=None, fit="whole", clear=False, gift=None):
        """Show one, instead of the one that's there. text: the line under it, with {user} where their name goes;
        picture: (bytes, its kind, such as "image/png") instead of the icon; roll: names that roll by first; rare: gold, with
        sparks; variation: one of self.variations; group: of the sound, for the CSS; bits: how many
        Bits a viewer paid (it's purple then; show_bits: also say how many); kind: for the CSS too, such as "follow" or "raid";
        card: for the Spire card, {"orb" (its number), "plate" (such as "Sub"), "plus" (upgraded: a resub), "tint" (red, green, blue,
        purple or orange), "count" (how many: of gifts or Bits, for Blocky)};
        video: the path of an MP4 (without sound) that plays instead of the picture: ready(number) says when the source has it;
        only_video: show nothing but the video (True), or the video filling the whole source ("full"); video_from: seconds into it where it begins; motion: how one with a video comes in and goes,
        {"in", "out" (each one of MOVES), "time" (seconds)}, or None: as its variation does (it goes when its video ends); fit: "whole"
        (all of the video, the box has its shape) or "fill" (16:9, the edges cut off); clear: the video is see-through (a WebM
        with its green screen taken out: nothing is drawn behind it); box: which source shows it (see box_key), each box shows its own alerts.
        gift: of gifted subs, for the looks made for them: {"from" (who gave), "to" (who got one), "names" (who got them, at most 50),
        "number" (how many), "open" (Present rain: the presents open with the names)}.
        Returns its number, for end()."""
        if self.send_to is not None:
            return self.send_to.show(title, text, user, icon, picture, color, seconds, roll, rare, variation, group, bits, show_bits, kind, card,
                                     video, only_video, box, video_from, motion, fit, clear, gift=gift)
        self._number += 1
        now = time.monotonic()
        box = self.plugin.server.box_of(self.part, box)
        if picture is not None and len(picture[0]) > BIGGEST:
            picture = None
        media = self.plugin.server.media
        media[self._number] = {"picture": picture, "video": str(video) if video else None}
        for old in sorted(media)[:-KEEP]:
            media.pop(old, None)
            self.plugin.server.ready.discard(old)
        alert = {"id": self._number, "title": str(title), "text": str(text), "user": str(user), "icon": str(icon),
                       "picture": self._number if picture is not None else 0, "video": self._number if video else 0,
                       "only": bool(video and only_video), "full": bool(video and only_video == "full"), "clear": bool(video and clear),
                       "motion": {"in": str(motion.get("in", "fade")) if motion.get("in") in MOVES else "none",
                                  "out": str(motion.get("out", "fade")) if motion.get("out") in MOVES else "none",
                                  "time": round(min(5.0, max(0.05, float(motion.get("time") or .7))), 2)} if video and motion else None,
                       "fit": "fill" if fit == "fill" else "whole", "from": round(max(0.0, float(video_from or 0)), 3) if video else 0,
                       "color": BITS if bits and not rare else color, "bits": int(bits) if show_bits else 0, "rare": bool(rare),
                       "variation": variation if variation in self.variations else self.base(variation), "base": self.base(variation),
                       "classes": list(filter(None, (kind or sound_class(title), group_class(group), "bits" if bits else ""))),
                       "roll": [str(name) for name in roll][:40],
                       "card": {key: (str(value)[:30] if key != "plus" else bool(value)) for key, value in (card or {}).items()
                                if key in ("orb", "plate", "plus", "tint", "count")},
                       "gift": None if not gift else {"from": str(gift.get("from") or "")[:30], "to": str(gift.get("to") or "")[:30],
                                                      "names": [str(name)[:25] for name in gift.get("names") or () if name][:50],
                                                      "number": max(0, min(1000, int(gift.get("number") or 0))), "open": bool(gift.get("open"))}}
        self._lines[box] = [alert, now, now + seconds + (ROLL if roll else 0)]
        self.refresh()
        return self._number

    def end(self, number):
        """Take it away, if it's still this one."""
        if self.send_to is not None:
            self.send_to.end(number)
        for line in self._lines.values():
            if line[0] is not None and line[0]["id"] == number:
                line[0] = None
                self.refresh()

    def hype(self, bar, box=""):
        """The bar of a hype train at the top of this source (only the alerts of Stream helper, /events), or None: it slides away.
        bar: {"stage" ("run", or "end": what it reached), "level", "percent" (to the next level), "left" (seconds), "top" ([name, what
        they gave], at most two), "record" (the level to beat, 0: not shown), "shared" (a shared train), "where" ("top", "left" (top left),
        "right" or "bottom"), "shows" ("all": also the top two; "short": level and time), "title", "line" and "under" (at the end)}.
        A link with ?hype=off never shows it. box: which source shows it (see box_key): the first one, at first."""
        if bar is not None:
            bar = {"stage": "end" if bar.get("stage") == "end" else "run", "level": int(bar.get("level") or 1),
                   "percent": max(0, min(100, int(bar.get("percent") or 0))), "left": max(0, int(bar.get("left") or 0)),
                   "top": [[str(name)[:25], str(what)[:30]] for name, what in list(bar.get("top") or ())[:2]],
                   "record": int(bar.get("record") or 0), "shared": bool(bar.get("shared")),
                   "where": bar.get("where") if bar.get("where") in ("top", "left", "right", "bottom") else "top",
                   "shows": "short" if bar.get("shows") == "short" else "all", "title": str(bar.get("title") or "Hype train")[:30],
                   "line": str(bar.get("line") or "")[:80], "under": str(bar.get("under") or "")[:120]}
        box = self.plugin.server.box_of(self.part, box)
        if bar != self._hype or box != self._hype_box:
            self._hype, self._hype_box = bar, box
            self.refresh()

    def refresh(self):
        now = time.monotonic()
        base = {"look": self.look, "colors": self.plugin.colors, "style": self.plugin.style_number(self.part),
                "variations": {one: self.base(one) for one in self.variations}}
        states, own = self.plugin.server.states, self.part + "#"
        known = {key[len(own):] for key in states if key.startswith(own)}         # (also a box that only had the bar, so it goes there)
        for box in {"", self._hype_box, *self._lines, *known}:
            alert, began, until = self._lines.get(box) or (None, 0.0, 0.0)
            if alert is not None and now >= until:
                alert = self._lines[box][0] = None
            about = {} if alert is None else {**alert, "age": round(now - began, 2)}
            self.plugin.server.states[self.part + ("#" + box if box else "")] = {"on": alert is not None, **base, **about,
                                                                                 **({"hype": self._hype} if self._hype and box == self._hype_box else {})}
