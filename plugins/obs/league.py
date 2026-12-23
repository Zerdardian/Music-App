"""The source for League of Legends, for another plugin (Stream helper, see its lolgame.py): a see-through source of its own (/league,
800 × 200) with the rank card, the KDA during a game, or one line. league.html is its page. That plugin decides what's in it and when
it's shown; the rank is drawn with a shape of our own in the colour of the tier (no pictures of Riot)."""

import time

WATCHING = 3.0                  # seconds: OBS asks a few times a second while the source is in a scene that's open
LOOKS = {"rank": "Rank card", "kda": "KDA", "line": "One line"}
TIERS = ("iron", "bronze", "silver", "gold", "platinum", "emerald", "diamond", "master", "grandmaster", "challenger")


class LeagueSource:
    looks = LOOKS

    def __init__(self, plugin):
        self.plugin = plugin
        self.on, self.look, self.data = False, "rank", {}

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
        "game": {"champion", "kda", "cs", "minutes", "seconds"} or None, "main": a champion}."""
        look = look if look in LOOKS else self.look
        data = dict(data) if data is not None else self.data
        if data.get("tier") not in TIERS:
            data["tier"] = ""
        if (bool(on), look, data) != (self.on, self.look, self.data):
            self.on, self.look, self.data = bool(on), look, data
            self.plugin.league_changed()

    def state(self):
        return {"on": self.on, "look": {"look": self.look}, **self.data}
