"""The source for League of Legends, for another plugin (Stream helper, see its lolgame.py): a see-through source of its own (/league,
800 × 200) with the rank card, the KDA during a game, or one line. league.html is its page. That plugin decides what's in it and when
it's shown; how it looks is in the settings here (Styling › League of Legends): the card, the queue, the emblems (Riot's, downloaded
once, see riotpics.py; or our own), the profile icon and Riot ID, and the pictures of champions (from Data Dragon)."""

import os
import time

from .riotpics import RiotPictures

WATCHING = 3.0                  # seconds: OBS asks a few times a second while the source is in a scene that's open
LOOKS = {"rank": "Rank card", "kda": "KDA", "line": "One line"}
TIERS = ("iron", "bronze", "silver", "gold", "platinum", "emerald", "diamond", "master", "grandmaster", "challenger")
NO_DIVISION = ("master", "grandmaster", "challenger")
QUEUES = {"auto": "As I play", "solo": "Always Solo/Duo", "flex": "Always Flex"}
CARDS = {"standard": "Standard", "glass": "Glass", "bare": "Bare"}
EMBLEMS = {"riot": "Riot's (standard)", "own": "Our own"}
CHAMPIONS = {"dd": "From Data Dragon", "names": "Only their name"}
PICTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pictures")
TRYING = 30                     # seconds
# for “Try it”: one of each tier
EXAMPLES = [tier.capitalize() + ("" if tier in NO_DIVISION else " II") for tier in TIERS]


def tier_of(rank):
    tier = str(rank or "").split(" ")[0].casefold()
    return tier if tier in TIERS else ""


class LeagueSource:

    def __init__(self, plugin):
        self.plugin = plugin
        self.on, self.look, self.data = False, "rank", {}
        self.pictures = RiotPictures(plugin.api, plugin.league_changed)
        self.trying = None              # (until time.monotonic(), the rank, the look) of “Try it”

    @property
    def looks(self):
        """{look: (its name, a picture of it)}, for the page of Stream helper."""
        return {look: (name, os.path.join(PICTURES, f"league-{look}.png")) for look, name in LOOKS.items()}

    @property
    def link(self):
        """For the source in OBS."""
        return self.plugin.league_link

    @property
    def page(self):
        return self.plugin.page + "league"

    @property
    def watched(self):
        return time.monotonic() - self.plugin.server.asked.get("league", -1e9) < WATCHING

    def set(self, on, look=None, data=None):
        """on: False hides it. look: one of LOOKS. data: {"rank": "Gold II", "lp", "tier", "today": {"wins", "losses", "lp"} or None,
        "game": {"champion", "key" (its name in Data Dragon), "kda", "cs", "minutes", "seconds"} or None, "main": a champion, "main_key";
        since Stream helper 1.7.0 also "ranks": {"solo": {"rank", "lp", "tier", "today"}, "flex": …}, "queue": "solo" or "flex" (the one
        played now or the last time), "me": {"name": "Name #TAG", "icon": the number of the profile icon}}."""
        look = look if look in LOOKS else self.look
        data = dict(data) if data is not None else self.data
        if data.get("tier") not in TIERS:
            data["tier"] = ""
        if (bool(on), look, data) != (self.on, self.look, self.data):
            self.on, self.look, self.data = bool(on), look, data
            self.plugin.league_changed()

    # ------------------------------------------------------------ “Try it” (no key needed)
    def try_it(self, rank, look):
        self.trying = (time.monotonic() + TRYING, rank, look if look in LOOKS else "rank")
        self.plugin.league_changed()
        self.plugin.api.after(TRYING * 1000 + 100, self._tried)

    def stop_trying(self):
        if self.trying is not None:
            self.trying = None
            self.plugin.league_changed()

    def _tried(self):
        if self.trying is not None and time.monotonic() >= self.trying[0]:
            self.stop_trying()

    @staticmethod
    def _example(rank, look):
        today = {"wins": 3, "losses": 1, "lp": 38}
        one = {"rank": rank, "lp": 64, "tier": tier_of(rank), "today": today}
        return {"on": True, "look": {"look": look}, **one, "ranks": {"solo": one, "flex": {**one, "today": None}}, "queue": "solo",
                "game": {"champion": "Ahri", "key": "Ahri", "kda": "7 / 2 / 9", "cs": 182, "minutes": 24, "seconds": 10},
                "main": "Ahri", "main_key": "Ahri", "me": {"name": "PixelFox #EUW", "icon": 29}, "trying": True}

    # ------------------------------------------------------------ for the page
    def state(self):
        settings = self.plugin.settings
        if self.trying is not None and time.monotonic() < self.trying[0]:
            state = self._example(self.trying[1], self.trying[2])
        else:
            state = {"on": self.on, "look": {"look": self.look}, **self.data}
        riot = settings["league_emblems"] == "riot"
        if state["on"] or self.watched:
            self.pictures.want(emblems=riot)
        state["look"] = {**state["look"], "queue": settings["league_queue"], "card": settings["league_card"]}
        return {**state, "who": settings["league_who"], "emblems": "riot" if riot and self.pictures.status == "ready" else "own",
                "champions": settings["league_champions"], "dd": self.pictures.version}
