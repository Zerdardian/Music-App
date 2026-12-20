"""What happened on stream, as a list for another plugin (Stream helper): a source of its own in OBS (/events/list). It's the page of
the queue (queue.html) with other rows, so every style of the queue fits it too."""

import time

WATCHING = 3.0                  # seconds: OBS asks twice a second while the source is in a scene that's open


class EventList:
    def __init__(self, plugin):
        self.plugin = plugin
        self.rows, self.title, self.most = [], "Events", 5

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

    def set(self, rows, title="Events", most=5):
        """(OBS gets it with the next update.) rows: [{"id" (a number), "kind" (follow, sub, gift, raid, bits, reward, sound, …), "label" (such as RAID), "user", "text"}],
        the newest first; most: how many are shown (3 to 10)."""
        self.rows, self.title, self.most = list(rows), str(title), max(1, min(10, int(most)))

    def edit_css(self):
        self.plugin.edit_alert("", "eventlist")

    def state(self):
        rows = self.rows[:self.most]
        return {"on": bool(rows), "more": 0, "command": "", "songs": [
            {"id": row["id"], "title": str(row["user"]), "artist": str(row["text"]), "who": "", "cover": 0, "kind": str(row["kind"]),
             "label": str(row.get("label", ""))} for row in rows],
            "look": {"layout": "list", "order": "down", "songs": self.most, "side": "left", "back": 90, "title": self.title,
                     "covers": False, "who": False, "how": False}}
