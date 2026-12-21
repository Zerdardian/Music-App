"""The chat, for another plugin (Stream helper): a source of its own in OBS (/chat), and one with a single message, large (/chat/one).
chat.html is the page of both. That plugin decides what's in it, and when it's shown."""

import time

WATCHING = 3.0                  # seconds: OBS asks a few times a second while the source is in a scene that's open
LOOKS = {"clean": "Clean", "bubbles": "Bubbles", "panel": "Panel", "blocky": "Blocky"}
LOOK = {"look": "clean", "new": "bottom", "zoom": 1, "emotes": 1}


class ChatBox:
    looks = LOOKS

    def __init__(self, plugin):
        self.plugin = plugin
        self.rows, self.cut, self.one, self.on, self.look = [], [], None, True, dict(LOOK)

    @property
    def link(self):
        """For the source in OBS."""
        return self.plugin.chat_link

    @property
    def one_link(self):
        return self.plugin.chatone_link

    @property
    def page(self):
        return self.plugin.page + "chat"

    @property
    def one_page(self):
        return self.plugin.page + "chat/one"

    def _asked(self, page):
        return time.monotonic() - self.plugin.server.asked.get(page, -1e9) < WATCHING

    @property
    def watched(self):
        return self._asked("chat")

    @property
    def one_watched(self):
        return self._asked("chatone")

    def set(self, rows, cut=(), on=True, one=None, look=None):
        """rows: the messages that are there now, the newest last: [{"id", "place" (another one: it moves to the end), "user", "color"
        ("#rrggbb"), "badges" (links to pictures), "parts" ([{"t": a text} or {"e": a link to a picture, "n": its name, "o": is it put over the
        one before?}]), "mark" ("" or the colour of a highlight), "big" (only emotes), "label" (a short text above it, for one: "Question"), "reply" (the message it answers: {"user", "text"}, 1.6.1)}]. cut: the ids of those that have to be gone right away; others
        that aren't there any more fade. on: False hides everything. one: a row for the source with one message, or None. look: see LOOK."""
        self.rows, self.cut, self.on, self.one = list(rows), list(cut), bool(on), one
        self.look = {**LOOK, **(look or {})}
        self.plugin.chat_changed()

    def edit_css(self):
        self.plugin.edit_alert("", "chat")

    def state(self):
        return {"on": self.on, "rows": self.rows, "cut": self.cut, "look": self.look}

    def one_state(self):
        return {"on": self.one is not None, "rows": [self.one] if self.one is not None else [], "cut": [], "look": self.look}
