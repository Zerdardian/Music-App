"""Custom Power-ups: what viewers pay for with Bits, for other plugins such as Sound effects (see extras.py).

Like the rewards of points.py, the plugin makes them itself, and only the app that made one can change it. Two things are
different: Twitch has no way to give Bits back, so each use is told to the other plugin, however late; and the Power-ups that
the streamer made on Twitch can be used as well (those can't be changed from here).

They're paused on Twitch while the plugin isn't running, or while the other plugin says so. This needs the login of the
channel itself, with a permission of its own that's only asked for once somebody wants Power-ups.
"""

import threading
from collections import deque

from .account import LoginNeeded, Offline, TwitchError
from .points import at_most, cooldown_of, cooling, most_of, refused_words

PATH = "bits/custom_power_ups"
TOLD = ("title", "bits", "cooldown", "most", "asks")
KEPT = ("on", "title", "bits")          # what we keep of one, for while its plugin isn't there
NOT_HERE = "Twitch doesn't let the player make Power-ups on your channel (yet). You can make one on Twitch yourself, and choose its sound here."


class PowerUps:
    def __init__(self, plugin, extras):
        self.plugin, self.api, self.extras = plugin, plugin.api, extras
        self.ready = False              # Twitch tells us when one is used
        self.problem = ""
        self.problems = {}              # "plugin:key" -> why that one isn't on Twitch
        self.others = []                # those that the streamer made on Twitch: [{"id", "title", "bits", "on"}]
        self.asked = False              # the user wants to give the permission
        self._busy = False
        self._again = None
        self._push = set()
        self._stopped = False           # paused by pause()
        self._theirs = set()            # those that the streamer paused on Twitch
        self._seen = deque(maxlen=500)

    # ------------------------------------------------------------ what there is
    def _kept(self):
        return self.plugin.settings["extra_powerups"]

    def _keep(self, them):
        if them != self._kept():
            self.plugin.change(extra_powerups=them)

    def _asked_of(self, name):
        """{plugin id: its answer}, of the plugins that know about Power-ups."""
        guests = [owner for owner, guest in self.extras.guests.items() if hasattr(guest, name)]
        return {owner: self.extras.call(owner, name) for owner in guests}

    def all(self):
        """{"plugin:key": one}. "gone": it has to be taken off the channel."""
        found, kept = {}, self._kept()
        base = {"cooldown": 0, "most": 0, "color": "", "closed": False, "changed": False, "on": False, "title": "", "bits": 10,
                "asks": "", "asked": False}        # (asked: it can have had "asks" before)
        for owner, theirs in self._asked_of("powerups").items():
            if theirs is None:                  # (it went wrong: leave them as they are)
                continue
            for key, one in theirs.items():
                old = kept.get(f"{owner}:{key}", {})
                one = {**one, "closed": one.get("closed", False) or self.extras.silent}
                found[f"{owner}:{key}"] = {**base, **one, "id": old.get("id", ""), "paused": old.get("paused", False)}
            for full, one in kept.items():
                if full.partition(":")[0] == owner and full not in found:
                    found[full] = {**base, **one, "closed": True, "gone": True}
        for full, one in kept.items():
            if full not in found:
                found[full] = {**base, "id": "", "paused": False, **one, "closed": True, "away": True}
        return found

    @property
    def linked(self):
        """The ids of those made on Twitch that a plugin does something with."""
        return {one for theirs in self._asked_of("powerups_linked").values() for one in theirs or ()}

    @property
    def wanted(self):
        return self.asked or bool(self.linked) or any(one["on"] for one in self.all().values())

    def status(self):
        """(what's needed, text): "" (nothing), "connect", "own" or "permission"."""
        plugin, account = self.plugin, self.plugin.own_account()
        if not plugin.account.ready:
            return "connect", "Connect to Twitch first, in the settings of the Twitch plugin."
        if not plugin.own_ready():
            return "own", f"You're logged in as {plugin.account.name}. For Power-ups, Twitch also needs the permission of " \
                          f"{plugin.settings['channel']} itself."
        if not account.can_bits:
            return "permission", plugin.asking_text() or "Twitch has to allow Power-ups once. You don't need your keys for it."
        if not self.wanted:
            return "", "Off. Tick a Power-up to put it on your channel."
        if self.problem:
            return "", self.problem
        return "", "●  On your channel" if self.ready and not self._busy else \
            "Not connected to Twitch." if plugin.chat is None else "Connecting…"

    def log_in(self):
        """Ask for the permission."""
        self.asked = True
        plugin = self.plugin
        if plugin.own_ready():
            plugin.allow(plugin.own_account() is plugin.second)
            return
        plugin.open_connection()
        if plugin.account.ready:
            plugin.log_in(plugin.settings["client_id"], plugin.own_account() is plugin.second)

    # ------------------------------------------------------------ on Twitch
    def lost(self):
        self.ready = False

    def connected(self):
        self.ready, self.problem, self._stopped = True, "", False
        self.sync()

    def refused(self, text):
        self.ready, self.problem = False, text
        self.extras.changed()

    def sync(self, push=()):
        """Make them on Twitch like the plugins want. push: those that the user changed here; for others, what was changed on
        Twitch is taken over."""
        if not self.ready:
            self._push |= set(push)
            self.plugin.need_points()
            return
        if self._busy:
            self._again = (self._again or set()) | set(push)
            return
        self._busy, self._again = True, None
        account, push = self.plugin.own_account(), set(push) | self._push
        self._push = set()
        wanted = self.all()
        push |= {key for key, one in wanted.items() if one["changed"]}

        def work():
            channel = {"broadcaster_id": account.user_id}

            def found_there(**more):
                try:
                    return account.api("GET", PATH, {**channel, **more})["data"]
                except TwitchError as exc:
                    if exc.status == 404:       # (there are none)
                        return []
                    raise
            there, ours = found_there(), found_there(only_manageable_rewards="true")
            taken = {one["id"] for one in wanted.values() if one["id"]}

            def make(key, one):
                found = next((t for t in ours if t["id"] == one["id"]), None) or next(
                    (t for t in ours if t["title"].casefold() == one["title"].casefold() and t["id"] not in taken), None)
                if one.get("gone") or one.get("away") and found is None:
                    if found is not None:
                        account.api("DELETE", PATH, {**channel, "id": found["id"]})
                    return None
                if found is None:
                    if not one["on"]:
                        return None
                    # (A new one can't be paused right away, so it's hidden until it is.)
                    found = account.api("POST", PATH, channel, {
                        "title": one["title"], "bits": one["bits"], "is_enabled": not one["closed"], **cooling(one["cooldown"]),
                        **at_most(one["most"]), **({"background_color": one["color"].upper()} if one["color"] else {}),
                        **({"prompt": one["asks"], "is_user_input_required": True} if one["asks"] else {})})["data"][0]
                    taken.add(found["id"])
                    if one["closed"]:
                        found = account.api("PATCH", PATH, {**channel, "id": found["id"]},
                                            {"is_enabled": True, "is_paused": True})["data"][0]
                    return found
                change = {}
                if key in push:
                    change = {k: one[k] for k in ("title", "bits") if found.get(k) != one[k]}
                    if cooldown_of(found) != one["cooldown"]:
                        change.update(cooling(one["cooldown"]))
                    if most_of(found) != one["most"]:
                        change.update(at_most(one["most"]))
                    if one["asks"] and (found.get("prompt") or "") != one["asks"]:
                        change.update(prompt=one["asks"], is_user_input_required=True)
                    elif not one["asks"] and one["asked"] and found.get("is_user_input_required"):
                        change.update(prompt="", is_user_input_required=False)
                    if one["color"] and (found.get("background_color") or "").upper() != one["color"].upper():
                        change["background_color"] = one["color"].upper()
                if found["is_enabled"] != one["on"]:
                    change["is_enabled"] = one["on"]
                paused = found.get("is_paused", False)
                theirs = paused and not one["paused"] and not one["closed"]     # (paused on Twitch: it stays that way)
                if paused != one["closed"] and not theirs:
                    change["is_paused"] = one["closed"]
                if change:
                    found = account.api("PATCH", PATH, {**channel, "id": found["id"]}, change)["data"][0]
                return found

            result, wrong = {}, {}
            for key, one in wanted.items():
                try:
                    found = make(key, one)
                except TwitchError as exc:
                    if exc.status not in (400, 403):
                        raise
                    wrong[key] = exc            # (the others can still be right)
                    continue
                result[key] = found and {
                    "id": found["id"], "title": found["title"], "bits": found["bits"], "cooldown": cooldown_of(found),
                    "most": most_of(found), "asks": one["asks"] and (found.get("prompt") or one["asks"]), "paused": one["closed"], "theirs": found.get("is_paused", False) and not one["closed"]}
            mine = {t["id"] for t in ours}
            return result, wrong, [{"id": t["id"], "title": t["title"], "bits": t["bits"], "on": t.get("is_enabled", True)}
                                   for t in there if t["id"] not in mine]

        def done(answer, error):
            self._busy = False
            if error is None:
                self.problem = ""
                result, wrong, self.others = answer
                for key, there in result.items():
                    self._synced(key, wanted[key], there, bool(self._again and key in self._again))
                for key, exc in wrong.items():
                    self.problems[key] = self._why(exc)
                    self.api.log(f"Power-ups: {wanted[key]['title']}: {exc}")
            else:
                self._push |= push
                self._failed(error)
            if self._again is not None:
                self.sync(self._again)
            self.extras.changed()
        self.api.run_in_background(work, done)

    def _synced(self, full, one, there, again):
        owner, _, key = full.partition(":")
        self.problems.pop(full, None)
        if there is None:
            self._keep({k: v for k, v in self._kept().items() if k != full})
            return
        (self._theirs.add if there["theirs"] else self._theirs.discard)(full)
        self._keep({**self._kept(), full: {"id": there["id"], "paused": there["paused"] or self._stopped,
                                           **{k: one[k] if k == "on" or again else there[k] for k in KEPT}}})
        if not one.get("away") and not again:
            self.extras.call(owner, "powerup_synced", key, {k: there[k] for k in TOLD
                                                            if there[k] != one[k]})

    @staticmethod
    def _why(error):
        text = str(error)
        if error.status == 403:
            return NOT_HERE
        if "DUPLICATE" in text.upper() or "UNIQUE" in text.upper():
            return "Your channel already has another Power-up with that name. Choose a different one."
        if "AUTOMOD" in text.upper():
            return refused_words(text)
        if "TOO_MANY" in text.upper() or "EXCEEDS" in text.upper():
            return "Your channel has 50 Power-ups: that's the most Twitch allows."
        return f"Twitch says: {text}"

    def _failed(self, error):
        if isinstance(error, LoginNeeded):
            self.problem = ""                # status() asks for a new login
        elif isinstance(error, Offline):
            self.problem = "Twitch can't be reached. Trying again by itself…"
            self.api.after(20000, self.sync)
        elif isinstance(error, TwitchError):
            self.problem = "Your channel doesn't have Custom Power-ups (yet), Twitch says." if error.status == 403 else self._why(error)
        else:
            self.problem = f"That didn't work: {error}"
        self.api.log(f"Power-ups: {str(error) or type(error).__name__}")

    def pause(self):
        """Nobody can pay while the plugin isn't running. (Not a daemon thread: when the player closes, this still gets to
        finish.)"""
        account, them = self.plugin.own_account(), self.all()
        keys = [key for key, one in them.items() if one["on"] and one["id"] and key not in self._theirs]
        if not (self.ready and keys):
            return None
        self.ready, self._stopped = False, True
        self._keep({key: {**one, "paused": True} if key in keys else one for key, one in self._kept().items()})

        def work():
            for key in keys:
                for _attempt in (1, 2):         # (it's real money: try once more)
                    try:
                        account.api("PATCH", PATH, {"broadcaster_id": account.user_id, "id": them[key]["id"]},
                                    {"is_paused": True}, timeout=5)
                        break
                    except (Offline, LoginNeeded, TwitchError):
                        pass
        thread = threading.Thread(target=work, name="plugin-twitch-pause-bits")
        thread.start()
        return thread

    # ------------------------------------------------------------ one was used
    def used(self, use):
        about = use.get("custom_power_up") or {}
        if not about.get("id") or use["id"] in self._seen:
            return
        self._seen.append(use["id"])
        user = use.get("user_name") or use.get("user_login") or ""
        told = {"user": user, "user_id": use["user_id"], "bits": int(about.get("bits") or 0), "title": about.get("title") or "",
                "typed": (use.get("user_input") or "").replace("\U000e0000", "").strip(),
                "answer": lambda text: self._say(text, user, told)}
        full = next((key for key, one in self.all().items() if one["id"] == about["id"]), None)
        if full is not None:
            owner, _, key = full.partition(":")
            if self.extras.is_here(full):
                self.extras.call(owner, "powerup_used", key, told)
            else:
                self.api.log(f"Power-ups: {user} used “{told['title']}”, but its plugin is off")
            return
        for owner, theirs in self._asked_of("powerups_linked").items():
            if about["id"] in (theirs or ()):
                self.extras.call(owner, "linked_used", about["id"], told)

    def _say(self, text, user, told):
        said = self.extras.say(text, user) if text else ""
        self.plugin.note(user, f"◆ {told['title']} ({told['bits']} Bits)", said or "(nothing was said)")
