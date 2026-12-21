"""What happened on stream, as a list for another plugin (Stream helper): a source of its own in OBS (/events/list). It's the page of
the queue (queue.html) with other rows, so every style of the queue fits it too."""

import os
import time

from .links import EVENTS

PICTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pictures")
FRESH = 3                       # seconds: so long a row is new
WATCHING = 3.0                  # seconds: OBS asks twice a second while the source is in a scene that's open


class EventList:
    def __init__(self, plugin):
        self.plugin = plugin
        self.rows, self.title, self.most, self.look = [], "Events", 5, "list"
        self._fresh = {}                # id of a row -> when it came

    @property
    def link(self):
        """For the source in OBS."""
        return self.plugin.eventlist_link

    @property
    def page(self):
        return self.plugin.page + "events/list"

    @property
    def watched(self):
        return time.monotonic() - self.plugin.server.asked.get("eventlist", -1e9) < WATCHING

    @property
    def looks(self):
        """{look: (its name, the file with its picture)}, to choose from."""
        return {look: (name, os.path.join(PICTURES, f"events-{look}.png")) for look, name in EVENTS.items()}

    def size(self, look, most):
        """(width, height) that the source in OBS needs. (The same as in queue.html.)"""
        return {"bubbles": (400, 30 + 46 * most), "blocky": (420, 50 + 29 * most), "arrivals": (452, 100 + 25 * most), "receipt": (290, 150 + 24 * most),
                "guestbook": (350, 86 + 26 * max(4, most)), "line": (1000, 72), "ticker": (1920, 44)}.get(look, (400, 60 + 55 * most))

    def set(self, rows, title="Events", most=5, look="list"):
        """(OBS gets it with the next update.) rows: [{"id" (a number), "kind" (follow, sub, gift, raid, bits, reward, sound, …), "label" (such as RAID), "user", "text"}],
        the newest first; most: how many are shown (3 to 10); look: one of `looks`."""
        now = time.monotonic()
        self._fresh = {row["id"]: self._fresh.get(row["id"], now if self.rows else -FRESH) for row in rows}
        self.rows, self.title, self.most = list(rows), str(title), max(1, min(10, int(most)))
        self.look = look if look in EVENTS else "list"

    def edit_css(self):
        self.plugin.edit_alert("", "eventlist")

    def state(self):
        rows, now = self.rows[:self.most], time.monotonic()
        return {"on": bool(rows), "more": 0, "command": "", "songs": [
            {"id": row["id"], "title": str(row["user"]), "artist": str(row["text"]), "who": "", "cover": 0, "kind": str(row["kind"]),
             "label": str(row.get("label", "")), "fresh": now - self._fresh.get(row["id"], -FRESH) < FRESH} for row in rows],
            "look": {"layout": self.look, "order": "down", "songs": self.most, "side": "left", "back": 90, "title": self.title,
                     "covers": False, "who": False, "how": False}}
