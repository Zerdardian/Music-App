"""A poll or a prediction of Twitch, for another plugin (Stream helper): a source of its own in OBS (/poll). That plugin says what's in it, and
when it's shown."""

import os
import time

from .links import POLL

PICTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pictures")
WATCHING = 3.0                  # seconds: OBS asks a few times a second while the source is in a scene that's open
NAME = "Polls and predictions"
LOOK = {"look": "card", "side": "left", "back": 90}


class PollBox:
    def __init__(self, plugin):
        self.plugin = plugin
        self.now, self.look = None, dict(LOOK)

    @property
    def link(self):
        """For the source in OBS."""
        return self.plugin.poll_link

    @property
    def page(self):
        return self.plugin.page + "poll"

    @property
    def watched(self):
        return time.monotonic() - self.plugin.server.asked.get("poll", -1e9) < WATCHING

    @property
    def looks(self):
        """{look: (its name, the file with its picture)}, to choose from."""
        return {look: (name, os.path.join(PICTURES, f"poll-{look}.png")) for look, name in POLL.items()}

    def size(self, look):
        """(width, height) that the source in OBS needs, for up to five answers. (The same as in poll.html.)"""
        return {"bar": (1000, 224), "columns": (990, 340), "blocky": (600, 477)}.get(look, (720, 412))

    @property
    def styles(self):
        """{id: name} of the styles it can have, "": as the rest."""
        return {"": "The one for all of them", **self.plugin.styles.all}

    @property
    def style(self):
        return self.plugin.settings["poll_style"]

    @style.setter
    def style(self, sid):
        self.plugin.change(poll_style=sid)

    def add(self, done):
        """Put the source in the scene that's on in OBS now. done(problem), "" if it's there. (See effects.py: the connection has to be there.)"""
        effects, (wide, high) = self.plugin.effects, self.size(self.look["look"])

        def scene(ok, answer):
            if not ok:
                done(str(answer))
                return
            effects._ask("CreateInput", added, sceneName=answer["currentProgramSceneName"], inputName=NAME, inputKind="browser_source",
                         inputSettings={"url": self.link, "width": wide, "height": high}, sceneItemEnabled=True)

        def added(ok, answer):
            done("" if ok else f"there's a source called “{NAME}” already" if "exist" in str(answer) else str(answer))
        effects._ask("GetCurrentProgramScene", scene)

    def set(self, now, look=None):
        """now: None (nothing is shown), or {"id", "kind" (poll or prediction), "title", "state" (open, closed: a prediction that waits for how it
        ends, over: a poll that's done, won or back: a prediction), "ends" (time.time(), for open), "answers": [{"title", "votes" (or points),
        "viewers"}], "wins" (the places of those that won), "top" (who won the most points), "secret" (don't show the votes while it's open)}.
        look: see LOOK."""
        self.now, self.look = now, {**LOOK, **(look or {})}
        self.plugin.poll_changed()

    def edit_css(self):
        self.plugin.edit_alert("", "poll")

    def state(self):
        now = self.now
        if now is None:
            return {"on": False, "look": self.look}
        return {"on": True, "id": now["id"], "kind": now["kind"], "title": now["title"], "state": now["state"],
                "left": round(max(0.0, now.get("ends", 0) - time.time()), 1), "wins": list(now.get("wins", ())), "top": now.get("top", ""),
                "secret": bool(now.get("secret")), "look": self.look,
                "answers": [{"title": one["title"], "votes": one["votes"], "viewers": one.get("viewers", 0)} for one in now["answers"]]}
