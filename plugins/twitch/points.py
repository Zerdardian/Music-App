"""Channel points: two rewards on the user's channel, to request a song and to skip one, and those of other plugins (see
extras.py; their key is "plugin:key").

Twitch only lets the app that made a reward give points back, so the plugin makes the rewards
itself, once the user turns them on. They're paused on Twitch while the plugin isn't running,
and the song reward also while requests are closed: viewers see it, but can't use it. (Not hidden:
Twitch shows a reward that comes back as a new one, each time.) Each use is marked as done, or given
back if it didn't work out.

This needs the login of the channel itself: the chat's login if that's the same account, or
else (with a bot in chat) a second one, see Twitch.own_account().
"""

import threading
import time
from collections import deque
from datetime import datetime, timezone

from .account import LoginNeeded, Offline, TwitchError

# id -> (name on Twitch, price, explanation for viewers, do they type something?)
REWARDS = {
    "song": ("Request a song", 500, "Type the artist and title. Your song goes to the front of the line. "
                                    "If it can't be played, you get your points back.", True),
    "skip": ("Skip this song", 1000, "Skips the song that's playing right now.", False),
}
PATH = "channel_points/custom_rewards"
LATE = 120               # seconds: uses from longer ago than this are given back
LONGEST_NAME = 45
LONGEST_PROMPT = 200
MOST_POINTS = 1_000_000
NO_ABOUT = "It's on your channel, but without a description: Twitch's AutoMod doesn't accept a word in it. Try other words."


def cooldown_of(found):
    """The cooldown in what Twitch says about a reward, in seconds."""
    setting = found.get("global_cooldown_setting") or {}
    return setting.get("global_cooldown_seconds", 0) if setting.get("is_enabled") else 0


def most_of(found):
    """How many times it can be used in one stream, in the same way; 0: no limit."""
    setting = found.get("max_per_stream_setting") or {}
    return setting.get("max_per_stream", 0) if setting.get("is_enabled") else 0


def at_most(times):
    return {"is_max_per_stream_enabled": True, "max_per_stream": times} if times else {"is_max_per_stream_enabled": False}


def cooling(seconds):
    """The same for Twitch."""
    return {"is_global_cooldown_enabled": True, "global_cooldown_seconds": seconds} if seconds else \
        {"is_global_cooldown_enabled": False}


def refused_words(text):
    """What to say if Twitch's AutoMod refused something."""
    what = "description" if "PROMPT" in text.upper() else "name" if "TITLE" in text.upper() else "name or the description"
    return f"Twitch's AutoMod doesn't accept a word in the {what}. Twitch doesn't say which one: try other words."


class Points:
    def __init__(self, plugin):
        self.plugin = plugin
        self.api = plugin.api
        self.ready = False       # Twitch tells us when a reward is used
        self.problem = ""
        self._busy = False
        self._again = None       # rewards to push in the next round, if one is needed
        self._stopped = False    # paused by pause()
        self._theirs = set()     # rewards that the streamer paused on Twitch
        self._push = set()       # changed here while there was no connection
        self._missed = True      # rewards can have been used while we weren't connected
        self._seen = deque(maxlen=500)      # ids of uses that were handled
        self._ending = {}        # the id of a use that's being finished -> what has to happen after that
        self._back = set()       # plugins that just came (back): what was used meanwhile is for them
        self._bare = {}          # rewards without a description, as AutoMod refused it: key -> that description

    # ------------------------------------------------------------ settings
    def keys(self):
        return [*REWARDS, *self.plugin.extras.rewards()]

    def reward(self, key):
        """prompt: the text that viewers see with it; cooldown: seconds until it can be used again, 0 for none (Twitch
        takes care of that)."""
        if key not in REWARDS:
            return self.plugin.extras.rewards()[key]
        name, cost, about, _ = REWARDS[key]
        return {"on": False, "title": name, "cost": cost, "prompt": about, "cooldown": 0, "most": None, "id": "", "paused": False, **self.plugin.settings["rewards"].get(key, {})}

    def _store(self, key, **values):
        self.plugin.change(rewards={**self.plugin.settings["rewards"], key: {**self.reward(key), **values}})

    @property
    def wanted(self):
        return self._core_wanted or any(r["on"] for r in self.plugin.extras.rewards().values())

    @property
    def _core_wanted(self):
        return any(self.reward(key)["on"] for key in REWARDS)

    def change(self, key, **values):
        """The user changed a reward: on, title, cost, prompt or cooldown."""
        before = self.wanted
        self._store(key, **values)
        if self.wanted and not before and self.plugin.chat is not None:
            self.plugin.connect()           # now with channel points
        else:
            self.sync({key})

    def status(self, core=True):
        """(what's needed, text): "" (nothing), "connect", "permission" or "own" (log in with
        the channel's own account). core: about our own two rewards, not those of other plugins."""
        plugin = self.plugin
        account = plugin.own_account()
        if not plugin.account.ready:
            return "connect", "Connect to Twitch first, on the Connection page."
        if not plugin.own_ready():
            return "own", (f"You're logged in as {plugin.account.name}. For channel points, Twitch also needs "
                           f"the permission of {plugin.settings['channel']} itself.")
        if not account.can_points:
            return "permission", plugin.asking_text() or "Twitch has to allow channel points once. You don't need your keys for it."
        if not (self._core_wanted if core else self.wanted):
            return "", "Off. Tick a reward to put it on your channel."
        if self.problem:
            return "", self.problem
        return "", "●  On" if self.ready and not self._busy else \
            "Not connected to Twitch." if plugin.chat is None else "Connecting…"

    # ------------------------------------------------------------ the rewards on Twitch
    def _visible(self, key):
        return self.reward(key)["on"]

    def _closed(self, key):
        if key in REWARDS:
            return self.plugin.extras.silent or key == "song" and not self.plugin.settings["requests"]
        return self.reward(key)["closed"]

    def lost(self):
        """The connection is gone."""
        self.ready = False
        self._show()

    def connected(self):
        self.ready, self.problem, self._stopped, self._missed = True, "", False, True
        self.sync()

    def refused(self, text):
        self.ready, self.problem = False, text
        self._show()

    def sync(self, push=()):
        """Make the rewards on Twitch like the settings. push: the rewards that the user changed
        here; for others, what was changed on Twitch itself is taken over."""
        if not self.ready:
            self._push |= set(push)
            self.plugin.need_points()
            return
        if self._busy:
            self._again = (self._again or set()) | set(push)
            return
        self._busy, self._again = True, None
        account, push, missed = self.plugin.own_account(), set(push) | self._push, self._missed
        back, self._back = self._back, set()
        self._push = set()
        bare = self._bare = dict(self._bare)
        rewards = {key: {**self.reward(key), "asks": REWARDS[key][3], "closed": self._closed(key)} for key in REWARDS}
        rewards.update(self.plugin.extras.rewards())
        for key, reward in rewards.items():
            reward["visible"] = reward["on"]
            if reward.get("changed"):
                push.add(key)

        def work():
            channel = {"broadcaster_id": account.user_id}
            there = account.api("GET", PATH, {**channel, "only_manageable_rewards": "true"})["data"]
            result, uses, wrong, taken = {}, [], {}, {r["id"] for r in rewards.values() if r["id"]}

            def send(method, key, query, values):
                """If AutoMod refuses the description, it's better to have the reward without one."""
                try:
                    found = account.api(method, PATH, query, values)["data"][0]
                except TwitchError as exc:
                    if "PROMPT_AUTOMOD" not in str(exc).upper() or not values.get("prompt"):
                        raise
                    found = account.api(method, PATH, query, {**values, "prompt": ""})["data"][0]
                    bare[key] = values["prompt"]
                else:
                    if "prompt" in values:
                        bare.pop(key, None)
                return found

            def make(key, reward):
                """Make one reward like the settings. Returns what Twitch has now, or None."""
                own = key in REWARDS
                found = next((r for r in there if r["id"] == reward["id"]), None) \
                    or next((r for r in there if r["title"].casefold() == reward["title"].casefold()
                             and r["id"] not in taken), None)
                if reward.get("gone") or reward.get("away") and found is None:
                    if found is not None:
                        account.api("DELETE", PATH, {**channel, "id": found["id"]})
                    return None
                more = {**(at_most(reward["most"]) if reward["most"] is not None else {}),
                        **({"background_color": reward["color"].upper()} if reward.get("color") else {})}
                if found is None:
                    if not reward["visible"] or own and reward["closed"]:
                        return None
                    # (A new one can't be paused right away. So one of another plugin is hidden until it is.)
                    found = send("POST", key, channel, {
                        "title": reward["title"], "cost": reward["cost"], "prompt": reward["prompt"],
                        "is_enabled": not reward["closed"], "is_user_input_required": bool(reward["asks"]),
                        **cooling(reward["cooldown"]), **more})
                    taken.add(found["id"])
                    if reward["closed"]:
                        found = account.api("PATCH", PATH, {**channel, "id": found["id"]},
                                            {"is_enabled": True, "is_paused": True})["data"][0]
                else:
                    change = {}
                    if key in push:
                        change = {k: reward[k] for k in ("title", "cost", "prompt") if found.get(k) != reward[k]
                                  and not (k == "prompt" and bare.get(key) == reward[k])}
                        if cooldown_of(found) != reward["cooldown"]:
                            change.update(cooling(reward["cooldown"]))
                        if not own and reward["asks"] is not None and bool(found.get("is_user_input_required")) != reward["asks"]:
                            change["is_user_input_required"] = reward["asks"]
                        if reward["most"] is not None and most_of(found) != reward["most"]:
                            change.update(at_most(reward["most"]))
                        if not own and reward["color"] and (found.get("background_color") or "").upper() != reward["color"].upper():
                            change["background_color"] = reward["color"].upper()
                    if found["is_enabled"] != reward["visible"]:
                        change["is_enabled"] = reward["visible"]
                    # (If the streamer paused it on Twitch, it stays that way.)
                    paused = found.get("is_paused", False)
                    theirs = paused and not reward["paused"] and not reward["closed"]
                    if paused != reward["closed"] and not theirs:
                        change["is_paused"] = reward["closed"]
                    if change:
                        found = send("PATCH", key, {**channel, "id": found["id"]}, change)
                return found

            for key, reward in rewards.items():
                try:
                    found = make(key, reward)
                except TwitchError as exc:
                    if exc.status != 400:
                        raise
                    wrong[key] = exc            # (such as a name that's used already: the others can still be right)
                    continue
                if found is None:
                    if key not in REWARDS:
                        result[key] = None
                    continue
                result[key] = {"id": found["id"], "title": found["title"], "cost": found["cost"],
                               "prompt": found.get("prompt") or bare.get(key, ""), "cooldown": cooldown_of(found), "most": most_of(found),
                               "paused": reward["closed"], "theirs": found.get("is_paused", False) and not reward["closed"],
                               "picture": {"image": (found.get("image") or {}).get("url_2x") or "",
                                           "standard": (found.get("default_image") or {}).get("url_2x") or "",
                                           "color": found.get("background_color") or ""}}
                if key not in REWARDS and not missed and key.partition(":")[0] not in back:
                    continue
                # What was used while we weren't connected:
                for use in account.api("GET", PATH + "/redemptions", {
                        **channel, "reward_id": found["id"], "status": "UNFULFILLED", "first": 50})["data"]:
                    uses.append(use)
            return result, uses, wrong

        def done(answer, error):
            self._busy = False
            if error is None:
                self.problem = ""
                self._missed = self._missed and not missed
                for key, values in answer[0].items():
                    again = bool(self._again and key in self._again)
                    if values is None:
                        if rewards[key].get("id") or rewards[key].get("gone") or rewards[key].get("away"):
                            self.plugin.extras.synced(key, rewards[key], None, again)
                        continue
                    (self._theirs.add if values.pop("theirs") else self._theirs.discard)(key)
                    self.plugin.extras.pictures[key] = values.pop("picture")
                    values["paused"] = values["paused"] or self._stopped      # (stopped in the meantime)
                    if key not in REWARDS:
                        self.plugin.extras.synced(key, rewards[key], values, again)
                        if key in bare:
                            self.plugin.extras.failed(key, NO_ABOUT)
                        continue
                    if key in bare:
                        self.problem = NO_ABOUT
                    if not again:                # (changed again in the meantime)
                        self._store(key, **values)
                    else:
                        self._store(key, id=values["id"], paused=values["paused"])
                for key, exc in answer[2].items():
                    if key in REWARDS:
                        self._failed(exc)
                    else:
                        self.plugin.extras.failed(key, self._why(exc))
                        self.api.log(f"channel points: {rewards[key]['title']}: {exc}")
                for use in answer[1]:
                    self.used(use)
            else:
                self._push |= push
                self._back |= back
                self._failed(error)
            if self._again is not None:
                self.sync(self._again)
            self._show()
            self.plugin.extras.changed()
        self.api.run_in_background(work, done)
        self._show()

    @staticmethod
    def _why(error):
        text = str(error)
        if "DUPLICATE" in text.upper():
            return "Your channel already has another reward with that name. Choose a different one."
        if "AUTOMOD" in text.upper():
            return refused_words(text)
        if "TOO_MANY" in text.upper() or "MAXIMUM" in text.upper():
            return "Your channel has 50 rewards: that's the most Twitch allows."
        return f"Twitch says: {text}"

    def _failed(self, error):
        text = str(error)
        if isinstance(error, LoginNeeded):
            self.problem = ""                # status() asks for a new login
        elif isinstance(error, Offline):
            self.problem = "Twitch can't be reached. Trying again by itself…"
            self.api.after(20000, self.sync)
        elif isinstance(error, TwitchError) and error.status == 403:
            self.problem = "Twitch doesn't allow it: channel points are only for Affiliates and Partners."
        else:
            self.problem = self._why(error)
        self.api.log(f"channel points: {text or type(error).__name__}")

    def look_back(self, owner):
        """This plugin is there (again): what was used meanwhile, and still waits, is for it."""
        self._back.add(owner)

    def pause(self):
        """Pause the rewards, so nobody pays while the plugin isn't running. The next start opens them again.
        (Not a daemon thread: when the player closes, this still gets to finish.)"""
        account = self.plugin.own_account()
        keys = [key for key in self.keys() if self._visible(key) and self.reward(key)["id"] and key not in self._theirs]
        if not (self.ready and keys):
            return None
        self.ready, self._stopped = False, True
        ids = [self.reward(key)["id"] for key in keys]
        for key in keys:
            if key in REWARDS:
                self._store(key, paused=True)    # (by us, so we also open them again)
            else:
                self.plugin.extras.paused(key)

        def work():
            for reward in ids:
                try:
                    account.api("PATCH", PATH, {"broadcaster_id": account.user_id, "id": reward},
                                {"is_paused": True}, timeout=5)
                except (Offline, LoginNeeded, TwitchError):
                    pass                     # what's used in the meantime is given back at the next start
        thread = threading.Thread(target=work, name="plugin-twitch-pause")
        thread.start()
        return thread

    # ------------------------------------------------------------ a reward was used
    def used(self, use):
        """use: the details from Twitch. The channel's other rewards come by here too."""
        about = (use.get("reward") or {}).get("id")
        key = next((k for k in self.keys() if self.reward(k)["id"] == about), None) if about else None
        if key is None or use["id"] in self._seen:
            return
        self._seen.append(use["id"])
        typed = (use.get("user_input") or "").replace("\U000e0000", "").strip()
        message = {"id": None, "text": typed, "user": use.get("user_name") or use.get("user_login") or "",
                   "user_id": use["user_id"], "roles": set(), "paid": True, "use": use["id"]}

        def answer(text, ok=True):
            self._finish(key, use, message, text, ok)
            if ok and key in REWARDS:
                self.plugin.extras.reward_worked("twitch", "reward:" + key, message, text)
        away = key not in REWARDS and not self.plugin.extras.is_here(key)
        if self.reward(key).get("waits"):       # (until the streamer says that it's done, also if the player closed meanwhile)
            if away:
                self._seen.remove(use["id"])    # (it comes by again once that plugin is there)
            else:
                self.plugin.extras.used(key, {**message, "late": self._age(use) > LATE}, answer)
            return
        if not self.reward(key)["on"] and not away:
            answer(self.plugin.texts.say("reward_off", reward=self.reward(key)["title"]), False)
        elif away or self._age(use) > LATE:
            answer(self.plugin.texts.say("reward_late", reward=self.reward(key)["title"]), False)
        elif key not in REWARDS:
            self.plugin.extras.used(key, message, answer)
        elif key == "song":
            def ask(roles):
                self.plugin.requests.ask(typed, {**message, "badges": roles}, answer)
            if self.plugin.settings["points_who"] == "all":
                ask(set())
            else:
                self.plugin.badges.find(message["user_id"], ask)
        else:
            self.plugin.skip_now(answer)

    @staticmethod
    def _age(use):
        try:
            return (datetime.now(timezone.utc) - datetime.fromisoformat(use["redeemed_at"])).total_seconds()
        except (KeyError, ValueError, TypeError):
            return 0

    def after(self, use_id, then):
        """Call then() once this use is finished and the viewer was told, or right away."""
        if use_id in self._ending:
            self._ending[use_id].append(then)
        else:
            then()

    def _finish(self, key, use, message, text, ok):
        """Mark it as done, or give the points back; then tell the viewer in chat."""
        account, reward, title = self.plugin.own_account(), use["reward"]["id"], self.reward(key)["title"]
        self._ending[use["id"]] = []

        def work():
            for wait in (2, 5, None):
                try:
                    return account.api("PATCH", PATH + "/redemptions", {
                        "broadcaster_id": account.user_id, "reward_id": reward, "id": use["id"]},
                        {"status": "FULFILLED" if ok else "CANCELED"})
                except Offline:
                    if wait is None:
                        raise
                    time.sleep(wait)

        def done(_, error):
            told(error)
            for then in self._ending.pop(use["id"], ()):
                then()

        def told(error):
            if isinstance(error, TwitchError) and error.status == 404:
                self.api.log("channel points: that use was finished on Twitch already")
                return
            said = text
            if not ok:
                said = said.then(self.plugin.texts.part("points_back" if error is None else "points_stuck",
                                                        reward=title))
            if error is not None:
                self.api.log(f"channel points: a use couldn't be {'finished' if ok else 'given back'}: {error}")
            said = self.plugin.send(said, message["user"]) or "(nothing was said)"
            typed = f": {message['text']}" if message["text"] else ""
            self.plugin.note(message["user"], f"★ {title}{typed}", said)
        self.api.run_in_background(work, done)

    def _show(self):
        if self.plugin.window is not None:
            self.plugin.window.refresh_points()
