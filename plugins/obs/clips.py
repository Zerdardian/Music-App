"""Clips of Twitch on stream, for another plugin (Stream helper: clips during a break, and a shoutout with a clip): a source of its own
in OBS (/clips, 1920 × 1080). Twitch only lets its own player play clips, and only on a page with an address: the source's link is a
file that moves OBS over to http://127.0.0.1 (as every source of this plugin), so that works. That plugin decides what plays and when;
clips.html is the page. The player can't hear when a clip ends: the other plugin goes by its length."""

import time

NAME = "Clips"
WATCHING = 3.0                  # seconds (see credits.py)
LOOKS = ("big", "corner", "wall")
CORNERS = ("bottom-right", "bottom-left", "top-right", "top-left")


class ClipsSource:
    def __init__(self, plugin):
        self.plugin, self.api = plugin, plugin.api
        self._number = 0
        self._state = {"on": False}

    @property
    def link(self):
        """For the source in OBS."""
        return self.plugin.clips_link

    @property
    def page(self):
        """The same for a browser; with ?preview it shows an example."""
        return self.plugin.page + "clips"

    @property
    def watched(self):
        """Is the source in a scene that's open now in OBS?"""
        return time.monotonic() - self.plugin.server.asked.get("clips", -1e9) < WATCHING

    def play(self, clip, look="big", corner="bottom-right", sound=True, label="", left=0, coming=(), shout=None):
        """Play a clip, instead of the one that plays. clip: {"id" (Twitch's), "title", "by" (who clipped it), "views"}; look: "big"
        (in the middle, its title and who clipped it under it), "corner" (small, in a corner of CORNERS) or "wall" (big, with the
        clips that come next under it); sound: with its sound; label: a line on top (such as "Be right back"), with left: seconds
        that count down after it (0: none); coming: [{"title", "picture"}] for the wall; shout: a shoutout, {"name", "text",
        "picture" (a link), "game"}: a card next to the clip (or only the card, when clip is None). Returns its number."""
        self._number += 1
        self._state = {
            "on": True, "n": self._number, "look": look if look in LOOKS else "big", "corner": corner if corner in CORNERS else CORNERS[0],
            "sound": bool(sound), "label": str(label)[:60], "left": max(0, int(left)), "at": time.time(),
            "clip": {"id": str(clip["id"])[:100], "title": str(clip.get("title", ""))[:100], "by": str(clip.get("by", ""))[:40],
                     "views": int(clip.get("views") or 0)} if clip else None,
            "coming": [{"title": str(one.get("title", ""))[:60], "picture": str(one.get("picture", ""))[:300]} for one in list(coming)[:6]
                       if str(one.get("picture", "")).startswith("https://")],
            "shout": {key: str((shout or {}).get(key, ""))[:120] for key in ("name", "text", "picture", "game")} if shout else None}
        self._send()
        return self._number

    def stop(self, number=None):
        """Take it away (if it's still that one)."""
        if number is None or self._state.get("n") == number:
            self._state = {"on": False, "n": self._state.get("n", 0)}
            self._send()

    @property
    def playing(self):
        return self._state.get("n", 0) if self._state.get("on") else 0

    def _send(self):
        self.plugin.server.states["clips"] = {**self._state, "colors": self.plugin.colors}

    def add(self, done):
        """Put the source in the scene that's on in OBS now. done(problem), "" if it's there."""
        effects = self.plugin.effects

        def scene(ok, answer):
            if not ok:
                done(str(answer))
                return
            effects._ask("CreateInput", added, sceneName=answer["currentProgramSceneName"], inputName=NAME, inputKind="browser_source",
                         inputSettings={"url": self.link, "width": 1920, "height": 1080}, sceneItemEnabled=True)

        def added(ok, answer):
            done("" if ok else f"there's a source called “{NAME}” already" if "exist" in str(answer) else str(answer))
        effects._ask("GetCurrentProgramScene", scene)
