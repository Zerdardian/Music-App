"""Who can request songs, and how many: by the badges viewers have in chat."""

WHO = {"all": "Everyone", "subs_vips": "Subscribers and VIPs", "subs": "Only subscribers", "vips": "Only VIPs",
       "mods": "Only mods"}
SAID = {"subs_vips": "subscribers and VIPs", "subs": "subscribers", "vips": "VIPs", "mods": "mods"}      # in chat
ROLES = {"subs_vips": {"subscriber", "vip"}, "subs": {"subscriber"}, "vips": {"vip"}, "mods": set()}
MODS = {"broadcaster", "moderator"}
SAME = -1                # the limit of subscribers or VIPs: the same as for other viewers
WAIT, TRIES = 300, 10    # milliseconds between looks for the badges of somebody who used a reward, and how many
MOST = 5000


def allowed(who, roles):
    return who not in ROLES or bool(roles & (ROLES[who] | MODS))


def most_waiting(settings, roles):
    """How many songs somebody with these roles can have waiting; None = no limit."""
    limits = [settings["per_viewer"]]
    for role, setting in (("subscriber", "per_sub"), ("vip", "per_vip")):
        if role in roles and settings[setting] != SAME:
            limits.append(settings[setting])
    return None if roles & MODS or 0 in limits else max(limits)


class Badges:
    """The roles of everybody who said something. A reward that's used doesn't tell them, but Twitch also shows what
    was typed with it in chat: at about the same time, so that can still have to come."""

    def __init__(self, api):
        self.api = api
        self._roles = {}

    def saw(self, message):
        if len(self._roles) > MOST:
            self._roles.clear()
        self._roles[message["user_id"]] = message["roles"]

    def find(self, user_id, then, tries=TRIES):
        """then(roles); an empty set if nothing is known."""
        roles = self._roles.get(user_id)
        if roles is None and tries:
            self.api.after(WAIT, lambda: self.find(user_id, then, tries - 1))
        else:
            then(roles or set())
