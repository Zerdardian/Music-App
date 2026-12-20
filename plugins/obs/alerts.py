"""Alerts in OBS for other plugins, such as a sound that a viewer played. They get this object with
api.shared("obs", "alerts") (None while this plugin is off), and decide what's shown and when."""

import time

SIZE = (500, 160)               # same as in alert.html
ROLL = 1.4                      # seconds that names roll by before the alert shows the right one; same as in alert.html
WATCHING = 2.0                  # seconds: OBS asks for the page five times a second
BIGGEST = 8_000_000             # bytes of a picture


class Alerts:
    size, roll = SIZE, ROLL

    def __init__(self, plugin):
        self.plugin = plugin
        self._number = int(time.time())         # (OBS keeps the page open when the player restarts)
        self._alert = None
        self._until = self._began = 0.0
        self.look = {"size": "large", "from": "left"}

    @property
    def link(self):
        """For the source in OBS."""
        return self.plugin.alert_link

    @property
    def page(self):
        """The same for a browser; with ?preview it shows examples."""
        return self.plugin.page + "alert"

    @property
    def watched(self):
        """Is the source in a scene that's open now in OBS? (Otherwise nobody sees an alert.)"""
        return time.monotonic() - self.plugin.server.asked.get("alert", -1e9) < WATCHING

    def set_look(self, size, side):
        """size: "large" or "small"; side: where it comes from: "left", "right", "top" or "bottom"."""
        self.look = {"size": size, "from": side}
        self.refresh()

    def show(self, title, text="", user="", icon="♪", picture=None, color="", seconds=3.0, roll=(), rare=False):
        """Show one, instead of the one that's there. text: the line under it, with {user} where their name goes;
        picture: (bytes, its kind, such as "image/png") instead of the icon; roll: names that roll by first; rare: gold, with
        sparks. Returns its number, for end()."""
        self._number += 1
        now = time.monotonic()
        self._began, self._until = now, now + seconds + (ROLL if roll else 0)
        if picture is not None and len(picture[0]) > BIGGEST:
            picture = None
        self.plugin.server.alert_picture = (self._number, picture)
        self._alert = {"id": self._number, "title": str(title), "text": str(text), "user": str(user), "icon": str(icon),
                       "picture": self._number if picture is not None else 0, "color": color, "rare": bool(rare),
                       "roll": [str(name) for name in roll][:40]}
        self.refresh()
        return self._number

    def end(self, number):
        """Take it away, if it's still this one."""
        if self._alert is not None and self._alert["id"] == number:
            self._alert = None
            self.refresh()

    def refresh(self):
        now = time.monotonic()
        if self._alert is not None and now >= self._until:
            self._alert = None
        about = {} if self._alert is None else {**self._alert, "age": round(now - self._began, 2)}
        self.plugin.server.states["alert"] = {"on": self._alert is not None, "look": self.look, "colors": self.plugin.colors,
                                              "style": self.plugin.style_number("alert"), **about}
