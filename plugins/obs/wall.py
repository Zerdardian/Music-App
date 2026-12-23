"""The emote wall, for another plugin (Stream helper): a see-through source of its own over the whole screen (/chat/wall), where the
emotes of chat float up, rain down or pile up. wall.html is its page. That plugin decides which emotes come, and when it's shown."""

import time

WATCHING = 3.0                  # seconds: OBS asks a few times a second while the source is in a scene that's open
HOWS = {"float": "Float up", "rain": "Rain", "pile": "Pile up"}
SIZES = {"mixed": "Different ones", "small": "Small", "medium": "Medium", "large": "Large"}
WHERE = {"all": "The whole screen", "left": "The left side", "right": "The right side", "bottom": "The lower half", "top": "The upper half"}
COMBO = {"bottomleft": "Bottom left", "bottomright": "Bottom right", "topleft": "Top left", "topright": "Top right", "middle": "In the middle"}
LOOK = {"how": "float", "size": "mixed", "stays": 6, "most": 40, "where": "all", "combo": "bottomleft",
        "only": ""}             # "combos": only those (in a scene where the other emotes don't show)
MOST = 60                       # at once, so the stream doesn't slow down
KEEP = 120                      # of the last ones, for the page to pick up


class EmoteWall:
    hows, sizes, where = HOWS, SIZES, WHERE

    def __init__(self, plugin):
        self.plugin = plugin
        self.on, self.look, self.thrown = True, dict(LOOK), []
        self._number = int(time.time() * 10) % 10 ** 9      # (so a page in OBS that stays open never sees the same one twice)

    @property
    def link(self):
        """For the source in OBS."""
        return self.plugin.wall_link

    @property
    def page(self):
        return self.plugin.chat_page + "/wall"

    @property
    def watched(self):
        return time.monotonic() - self.plugin.server.asked.get("wall", -1e9) < WATCHING

    def throw(self, emotes, burst=0, how="", combo="", within=0):
        """emotes: [{"e": a link to its picture, "n": its name}], each one comes over the screen once. burst: so many viewers used it:
        a combo, with ×burst. how: one of HOWS for these, "": as set. combo: a name for a combo that counts up: the next throw with it
        gives it its new number, and it ends by itself when nothing came for within seconds."""
        for one in list(emotes)[:MOST]:
            if not str(one.get("e", "")).startswith("https://"):
                continue
            self._number += 1
            self.thrown.append({"id": self._number, "e": one["e"], "n": str(one.get("n", ""))[:40],
                                **({"burst": int(burst)} if burst else {}), **({"how": how} if how in HOWS else {}),
                                **({"combo": str(combo)[:40], "within": max(2, min(60, int(within or 10)))} if burst and combo else {})})
        del self.thrown[:-KEEP]
        self.plugin.wall_changed()

    def set(self, on=True, look=None):
        """on: False hides it, and nothing new comes. look: see LOOK."""
        look = {**LOOK, **(look or {})}
        look["most"] = max(1, min(MOST, int(look["most"])))
        look["stays"] = max(2, min(30, int(look["stays"])))
        look["combo"] = look["combo"] if look["combo"] in COMBO else LOOK["combo"]
        if (bool(on), look) != (self.on, self.look):
            self.on, self.look = bool(on), look
            self.plugin.wall_changed()

    def state(self):
        return {"on": self.on, "look": self.look, "thrown": self.thrown, "last": self._number, "style": self.plugin.style_number("wall")}
