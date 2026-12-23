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


class Alerts:
    size, roll = SIZE, ROLL

    def __init__(self, plugin, part="alert"):
        self.plugin, self.part = plugin, part
        self.send_to = None     # another one (of the other part) that shows these instead
        self._number = int(time.time())         # (OBS keeps the page open when the player restarts)
        self._alert = None
        self._until = self._began = 0.0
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
        return time.monotonic() - self.plugin.server.asked.get(self.part, -1e9) < WATCHING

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
    def show(self, title, text="", user="", icon="♪", picture=None, color="", seconds=3.0, roll=(), rare=False, variation="card",
             group="", bits=0, show_bits=True, kind="", card=None):
        """Show one, instead of the one that's there. text: the line under it, with {user} where their name goes;
        picture: (bytes, its kind, such as "image/png") instead of the icon; roll: names that roll by first; rare: gold, with
        sparks; variation: one of self.variations; group: of the sound, for the CSS; bits: how many
        Bits a viewer paid (it's purple then; show_bits: also say how many); kind: for the CSS too, such as "follow" or "raid";
        card: for the Spire card, {"orb" (its number), "plate" (such as "Sub"), "plus" (upgraded: a resub), "tint" (red, green, blue,
        purple or orange), "count" (how many: of gifts or Bits, for Blocky)}.
        Returns its number, for end()."""
        if self.send_to is not None:
            return self.send_to.show(title, text, user, icon, picture, color, seconds, roll, rare, variation, group, bits, show_bits, kind, card)
        self._number += 1
        now = time.monotonic()
        self._began, self._until = now, now + seconds + (ROLL if roll else 0)
        if picture is not None and len(picture[0]) > BIGGEST:
            picture = None
        self.plugin.server.pictures[self.part] = (self._number, picture)
        self._alert = {"id": self._number, "title": str(title), "text": str(text), "user": str(user), "icon": str(icon),
                       "picture": self._number if picture is not None else 0, "color": BITS if bits and not rare else color, "bits": int(bits) if show_bits else 0, "rare": bool(rare),
                       "variation": variation if variation in self.variations else self.base(variation), "base": self.base(variation),
                       "classes": list(filter(None, (kind or sound_class(title), group_class(group), "bits" if bits else ""))),
                       "roll": [str(name) for name in roll][:40],
                       "card": {key: (str(value)[:30] if key != "plus" else bool(value)) for key, value in (card or {}).items()
                                if key in ("orb", "plate", "plus", "tint", "count")}}
        self.refresh()
        return self._number

    def end(self, number):
        """Take it away, if it's still this one."""
        if self.send_to is not None:
            self.send_to.end(number)
        if self._alert is not None and self._alert["id"] == number:
            self._alert = None
            self.refresh()

    def refresh(self):
        now = time.monotonic()
        if self._alert is not None and now >= self._until:
            self._alert = None
        about = {} if self._alert is None else {**self._alert, "age": round(now - self._began, 2)}
        self.plugin.server.states[self.part] = {"on": self._alert is not None, "look": self.look, "colors": self.plugin.colors,
                                                "style": self.plugin.style_number(self.part),
                                              "variations": {one: self.base(one) for one in self.variations}, **about}
