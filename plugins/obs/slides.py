"""The slideshow of screenshots, for another plugin (Stream helper, see its screenshots.py): a source of its own in OBS (/slides,
1920 × 1080) that shows them one after the other, with who took each one, during a break ("Break…" in the menu of the moon) and, if
that plugin wants it, while the credits roll. That plugin says which pictures; slides.html is its page."""

import os
import time

NAME = "Screenshots"
WATCHING = 3.0                  # seconds (see credits.py)
MOST = 200                      # pictures in it
KINDS = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".bmp": "image/bmp", ".webp": "image/webp"}


class SlidesSource:
    def __init__(self, plugin):
        self.plugin, self.api = plugin, plugin.api
        self.pictures = []              # [{"n" (its number at the server), "caption"}]
        self.seconds, self.on_break, self.with_credits = 6, True, False
        self._number = 0
        self._shown = None              # (is it on, the version) as the server has it

    @property
    def link(self):
        """For the source in OBS."""
        return self.plugin.slides_link

    @property
    def watched(self):
        return time.monotonic() - self.plugin.server.asked.get("slides", -1e9) < WATCHING

    def set(self, pictures=None, seconds=None, on_break=None, with_credits=None):
        """pictures: [{"path", "caption"}], the first is shown first; seconds: each one; on_break: during a break; with_credits: while
        the source Credits is seen."""
        if pictures is not None:
            files = {}
            self.pictures = []
            for one in pictures[:MOST]:
                path = str(one.get("path", ""))
                if os.path.splitext(path)[1].lower() not in KINDS:
                    continue
                self._number += 1
                files[self._number] = path
                self.pictures.append({"n": self._number, "caption": str(one.get("caption", ""))[:120]})
            self.plugin.server.slides = files
        if seconds is not None:
            self.seconds = max(2, min(int(seconds), 60))
        if on_break is not None:
            self.on_break = bool(on_break)
        if with_credits is not None:
            self.with_credits = bool(with_credits)
        self._shown = None
        self.step()

    @property
    def showing(self):
        if not self.pictures:
            return False
        return bool(self.on_break and self.api.on_break) or bool(self.with_credits and self.plugin.credits.watched)

    def step(self):
        """(Several times a second.) Tells the server when that changed."""
        now = (self.showing, self._number)
        if now != self._shown:
            self._shown = now
            self.plugin.server.states["slides"] = self.state()

    def state(self):
        return {"on": self.showing, "seconds": self.seconds, "pictures": self.pictures}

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
