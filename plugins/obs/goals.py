"""The goals of another plugin (Stream helper): followers, subs or Bits. Each goal is a source of its own in OBS (/goal/1, /goal/2, …),
never inside the alerts or another box. That plugin says what's in each one."""

import time

from .links import write

WATCHING = 3.0                  # seconds: OBS asks a few times a second while the source is in a scene that's open
LOOKS = {"bar": "Bar", "slim": "Slim", "counter": "Counter"}          # (each is a class of body in goal.html)
KINDS = ("follows", "subs", "bits")


class GoalSources:
    def __init__(self, plugin):
        self.plugin = plugin
        self.goals = {}             # its number -> what it shows (see set)

    @property
    def looks(self):
        return dict(LOOKS)

    @property
    def page(self):
        return self.plugin.page + "goal"

    def link(self, number, style=""):
        """For the source in OBS. style: the name of a style for only this goal ("": as the other sources)."""
        number = int(number)
        link = self.plugin.goal_link(number)
        return link + (write(style=style) if style else "")

    def watched(self, number):
        return time.monotonic() - self.plugin.server.asked.get(f"goal#{int(number)}", -1e9) < WATCHING

    def size(self, look):
        """(width, height) that its source in OBS needs (the same as in goal.html)."""
        return {"slim": (800, 110), "counter": (420, 170)}.get(look, (800, 170))

    @property
    def styles(self):
        """{id: name} of the styles it can have, "": as the rest."""
        return {"": "As my other sources", **self.plugin.styles.all}

    def style_name(self, sid):
        """What a style is called in a link."""
        return sid[3:-5] if sid.startswith("my:") else sid

    def add(self, number, name, look, done, style=""):
        """Put its source in the scene that's on in OBS now. done(problem), "" if it's there."""
        effects, (wide, high) = self.plugin.effects, self.size(look)

        def scene(ok, answer):
            if not ok:
                done(str(answer))
                return
            effects._ask("CreateInput", added, sceneName=answer["currentProgramSceneName"], inputName=name, inputKind="browser_source",
                         inputSettings={"url": self.link(number, style), "width": wide, "height": high}, sceneItemEnabled=True)

        def added(ok, answer):
            done("" if ok else f"there's a source called “{name}” already" if "exist" in str(answer) else str(answer))
        effects._ask("GetCurrentProgramScene", scene)

    def set(self, number, now):
        """now: {"kind" (follows, subs or bits), "text", "now", "target", "look" (one of LOOKS), "color" ("" for the standard one of its kind),
        "last" (who helped last, such as "+1 NightOwl", or ""), "changed" (a number that goes up with each change), "hide" (only shown for a
        while after a change), "reached" (True at the goal itself), "confetti", "on"}. None: the goal is gone."""
        number = int(number)
        if now is None:
            self.goals.pop(number, None)
        else:
            self.goals[number] = dict(now)
        self.plugin.goal_changed(number)

    def remove(self, number):
        self.set(number, None)

    def edit_css(self):
        self.plugin.edit_alert("", "goal")

    def state(self, number):
        now = self.goals.get(int(number))
        if now is None or not now.get("on", True):
            return {"on": False}
        kind = now.get("kind") if now.get("kind") in KINDS else "follows"
        return {"on": True, "number": int(number), "kind": kind, "text": str(now.get("text", "")), "now": int(now.get("now", 0)),
                "target": max(1, int(now.get("target", 1))), "look": now.get("look") if now.get("look") in LOOKS else "bar",
                "color": str(now.get("color") or ""), "last": str(now.get("last", "")), "changed": int(now.get("changed", 0)),
                "hide": bool(now.get("hide")), "reached": bool(now.get("reached")), "confetti": bool(now.get("confetti", True))}
