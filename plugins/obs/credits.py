"""The credits at the end of a stream, for another plugin (Stream helper, see its credits.py): a source of its own in OBS (/credits,
1920 × 1080) with the songs of the stream and who followed, subbed, raided, … That plugin says what's in it; it rolls when the source
shows in OBS, or when that plugin says so (!credits, a key on the Stream Deck). credits.html is its page."""

import io
import os
import time

from .links import CREDITS

PICTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pictures")
WATCHING = 3.0                  # seconds: OBS asks a few times a second while the source is in a scene that's open
NAME = "Credits"
LOOK = {"look": "roll", "speed": "normal", "start": "shown", "title": "Thanks for watching!"}
SPEEDS = {"slow": "Slow", "normal": "Normal", "fast": "Fast"}
STARTS = {"shown": "When its source shows", "hand": "Only when I say so"}
COVER = 160                     # pixels
FIRST_COVER = 1_000_000_000     # (the numbers of these covers: apart from those of the queue)
MOST_SONGS = 300


class CreditsSource:
    looks_of, speeds, starts = CREDITS, SPEEDS, STARTS

    def __init__(self, plugin):
        self.plugin, self.api = plugin, plugin.api
        self.look, self.data, self.rolls = dict(LOOK), {"sections": [], "songs": []}, 0
        self._covers = {}               # path -> its number at the server, 0: none found
        self._number = FIRST_COVER
        self._looking = False

    @property
    def link(self):
        """For the source in OBS."""
        return self.plugin.credits_link

    @property
    def page(self):
        return self.plugin.page + "credits"

    @property
    def watched(self):
        return time.monotonic() - self.plugin.server.asked.get("credits", -1e9) < WATCHING

    @property
    def looks(self):
        """{look: (its name, the file with its picture)}, to choose from."""
        return {look: (name, os.path.join(PICTURES, f"credits-{look}.png")) for look, name in CREDITS.items()}

    @property
    def styles(self):
        """{id: name} of the styles it can have, "": as the rest."""
        return {"": "The one for all of them", **self.plugin.styles.all}

    @property
    def style(self):
        return self.plugin.settings["credits_style"]

    @style.setter
    def style(self, sid):
        self.plugin.change(credits_style=sid)

    def edit_css(self):
        self.plugin.edit_alert("", "credits")

    def set(self, data=None, look=None):
        """data: {"sections": [{"key" (follow, sub, gift, raid, bits, mods, chat), "name" (its heading), "items": [names, or
        such as "Bob (6 months)"]}], "songs": [{"path", "title", "artist", "for" (who requested it, or "")}]}. look: see LOOK."""
        if data is not None:
            self.data = {"sections": [{"key": str(s.get("key", "")), "name": str(s.get("name", ""))[:60],
                                       "items": [str(item)[:80] for item in s.get("items", [])][:500]}
                                      for s in data.get("sections", []) if s.get("items")],
                         "songs": [{key: str(song.get(key, ""))[:120] for key in ("path", "title", "artist", "for")}
                                   for song in data.get("songs", [])][-MOST_SONGS:]}
            self._find_covers()
        if look is not None:
            self.look = {**LOOK, **{key: value for key, value in look.items() if key in LOOK}}
            if self.look["look"] not in CREDITS:
                self.look["look"] = "roll"
        self.plugin.credits_changed()

    def roll(self):
        """Roll them now (from the start)."""
        self.rolls += 1
        self.plugin.credits_changed()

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

    # ------------------------------------------------------------ covers, for the look Song cards
    def _find_covers(self):
        """One at a time, in the background."""
        if self._looking:
            return
        path = next((song["path"] for song in self.data["songs"] if song["path"] and song["path"] not in self._covers), None)
        if path is None:
            return
        self._looking = True

        def work():
            image = self.api.cover(path, COVER)
            if image is None:
                return None
            file = io.BytesIO()
            image.convert("RGB").save(file, "JPEG", quality=86)
            return file.getvalue()

        def done(found, error):
            self._looking = False
            number = 0
            if found is not None:
                self._number += 1
                number = self._number
                self.plugin.server.covers[number] = found
            self._covers[path] = number
            if number:
                self.plugin.credits_changed()
            self._find_covers()
        self.api.run_in_background(work, done)

    def state(self):
        return {"on": bool(self.data["sections"] or self.data["songs"]), "look": self.look, "rolls": self.rolls,
                "sections": self.data["sections"],
                "songs": [{"title": s["title"], "artist": s["artist"], "for": s["for"], "cover": self._covers.get(s["path"], 0)}
                          for s in self.data["songs"]]}
