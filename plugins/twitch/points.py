"""Channel points: two rewards on the user's channel, to request a song and to skip one.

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


def cooldown_of(found):
    """The cooldown in what Twitch says about a reward, in seconds."""
    setting = found.get("global_cooldown_setting") or {}
    return setting.get("global_cooldown_seconds", 0) if setting.get("is_enabled") else 0


def cooling(seconds):
    """The same for Twitch."""
    return {"is_global_cooldown_enabled": True, "global_cooldown_seconds": seconds} if seconds else \
        {"is_global_cooldown_enabled": False}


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
        self._seen = deque(maxlen=500)      # ids of uses that were handled

    # ------------------------------------------------------------ settings
    def reward(self, key):
        """prompt: the text that viewers see with it; cooldown: seconds until it can be used again, 0 for none (Twitch
        takes care of that)."""
        name, cost, about, _ = REWARDS[key]
        return {"on": False, "title": name, "cost": cost, "prompt": about, "cooldown": 0, "id": "", "paused": False, **self.plugin.settings["rewards"].get(key, {})}

    def _store(self, key, **values):
        self.plugin.change(rewards={**self.plugin.settings["rewards"], key: {**self.reward(key), **values}})

    @property
    def wanted(self):
        return any(self.reward(key)["on"] for key in REWARDS)

    def change(self, key, **values):
        """The user changed a reward: on, title, cost, prompt or cooldown."""
        before = self.wanted
        self._store(key, **values)
        if self.wanted and not before and self.plugin.chat is not None:
            self.plugin.connect()           # now with channel points
        else:
            self.sync({key})

    def status(self):
        """(what's needed, text): "" (nothing), "connect", "permission" or "own" (log in with
        the channel's own account)."""
        plugin = self.plugin
        account = plugin.own_account()
        if not plugin.account.ready:
            return "connect", "Connect to Twitch first, on the Connection page."
        if not plugin.own_ready():
            return "own", (f"You're logged in as {plugin.account.name}. For channel points, Twitch also needs "
                           f"the permission of {plugin.settings['channel']} itself.")
        if not account.can_points:
            return "permission", "Twitch needs one more permission for channel points. Log in once more to give it."
        if not self.wanted:
            return "", "Off. Tick a reward to put it on your channel."
        if self.problem:
            return "", self.problem
        return "", "●  On" if self.ready and not self._busy else \
            "Not connected to Twitch." if plugin.chat is None else "Connecting…"

    # ------------------------------------------------------------ the rewards on Twitch
    def _visible(self, key):
        return self.reward(key)["on"]

    def _closed(self, key):
        return key == "song" and not self.plugin.settings["requests"]

    def lost(self):
        """The connection is gone."""
        self.ready = False
        self._show()

    def connected(self):
        self.ready, self.problem, self._stopped = True, "", False
        self.sync()

    def refused(self, text):
        self.ready, self.problem = False, text
        self._show()

    def sync(self, push=()):
        """Make the rewards on Twitch like the settings. push: the rewards that the user changed
        here; for others, what was changed on Twitch itself is taken over."""
        if not self.ready:
            return
        if self._busy:
            self._again = (self._again or set()) | set(push)
            return
        self._busy, self._again = True, None
        account, push = self.plugin.own_account(), set(push)
        rewards = {key: {**self.reward(key), "visible": self._visible(key), "closed": self._closed(key)} for key in REWARDS}

        def work():
            channel = {"broadcaster_id": account.user_id}
            there = account.api("GET", PATH, {**channel, "only_manageable_rewards": "true"})["data"]
            result, uses = {}, []
            for key, reward in rewards.items():
                typing = REWARDS[key][3]
                found = next((r for r in there if r["id"] == reward["id"]), None) \
                    or next((r for r in there if r["title"].casefold() == reward["title"].casefold()), None)
                if found is None:
                    if not reward["visible"] or reward["closed"]:      # (a new one can't be paused right away)
                        continue
                    found = account.api("POST", PATH, channel, {
                        "title": reward["title"], "cost": reward["cost"], "prompt": reward["prompt"], "is_enabled": True,
                        "is_user_input_required": typing, **cooling(reward["cooldown"])})["data"][0]
                else:
                    change = {}
                    if key in push:
                        change = {k: reward[k] for k in ("title", "cost", "prompt") if found.get(k) != reward[k]}
                        if cooldown_of(found) != reward["cooldown"]:
                            change.update(cooling(reward["cooldown"]))
                    if found["is_enabled"] != reward["visible"]:
                        change["is_enabled"] = reward["visible"]
                    # (If the streamer paused it on Twitch, it stays that way.)
                    paused = found.get("is_paused", False)
                    theirs = paused and not reward["paused"] and not reward["closed"]
                    if paused != reward["closed"] and not theirs:
                        change["is_paused"] = reward["closed"]
                    if change:
                        found = account.api("PATCH", PATH, {**channel, "id": found["id"]}, change)["data"][0]
                result[key] = {"id": found["id"], "title": found["title"], "cost": found["cost"],
                               "prompt": found.get("prompt") or "", "cooldown": cooldown_of(found),
                               "paused": reward["closed"], "theirs": found.get("is_paused", False) and not reward["closed"]}
                # What was used while we weren't connected:
                for use in account.api("GET", PATH + "/redemptions", {
                        **channel, "reward_id": found["id"], "status": "UNFULFILLED", "first": 50})["data"]:
                    uses.append(use)
            return result, uses

        def done(answer, error):
            self._busy = False
            if error is None:
                self.problem = ""
                for key, values in answer[0].items():
                    (self._theirs.add if values.pop("theirs") else self._theirs.discard)(key)
                    values["paused"] = values["paused"] or self._stopped      # (stopped in the meantime)
                    if not (self._again and key in self._again):      # (changed again in the meantime)
                        self._store(key, **values)
                    else:
                        self._store(key, id=values["id"], paused=values["paused"])
                for use in answer[1]:
                    self.used(use)
            else:
                self._failed(error)
            if self._again is not None:
                self.sync(self._again)
            self._show()
        self.api.run_in_background(work, done)
        self._show()

    def _failed(self, error):
        text = str(error)
        if isinstance(error, LoginNeeded):
            self.problem = ""                # status() asks for a new login
        elif isinstance(error, Offline):
            self.problem = "Twitch can't be reached. Trying again by itself…"
            self.api.after(20000, self.sync)
        elif "DUPLICATE" in text.upper():
            self.problem = "Your channel already has another reward with that name. Choose a different one."
        elif isinstance(error, TwitchError) and error.status == 403:
            self.problem = "Twitch doesn't allow it: channel points are only for Affiliates and Partners."
        else:
            self.problem = f"Twitch says: {text}"
        self.api.log(f"channel points: {text or type(error).__name__}")

    def pause(self):
        """Pause the rewards, so nobody pays while the plugin isn't running. The next start opens them again.
        (Not a daemon thread: when the player closes, this still gets to finish.)"""
        account = self.plugin.own_account()
        keys = [key for key in REWARDS if self._visible(key) and self.reward(key)["id"] and key not in self._theirs]
        if not (self.ready and keys):
            return None
        self.ready, self._stopped = False, True
        ids = [self.reward(key)["id"] for key in keys]
        for key in keys:
            self._store(key, paused=True)        # (by us, so we also open them again)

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
        key = next((k for k in REWARDS if self.reward(k)["id"] == (use.get("reward") or {}).get("id")), None)
        if key is None or use["id"] in self._seen:
            return
        self._seen.append(use["id"])
        typed = (use.get("user_input") or "").replace("\U000e0000", "").strip()
        message = {"id": None, "text": typed, "user": use.get("user_name") or use.get("user_login") or "",
                   "user_id": use["user_id"], "roles": set(), "paid": True}

        def answer(text, ok=True):
            self._finish(key, use, message, text, ok)
        if not self.reward(key)["on"]:
            answer(self.plugin.texts.say("reward_off", reward=self.reward(key)["title"]), False)
        elif self._age(use) > LATE:
            answer(self.plugin.texts.say("reward_late", reward=self.reward(key)["title"]), False)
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

    def _finish(self, key, use, message, text, ok):
        """Mark it as done, or give the points back; then tell the viewer in chat."""
        account, reward = self.plugin.own_account(), use["reward"]["id"]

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
            said = text
            if not ok:
                said = said.then(self.plugin.texts.part("points_back" if error is None else "points_stuck",
                                                        reward=self.reward(key)["title"]))
            if error is not None:
                self.api.log(f"channel points: a use couldn't be {'finished' if ok else 'given back'}: {error}")
            said = self.plugin.send(said, message["user"]) or "(nothing was said)"
            typed = f": {message['text']}" if message["text"] else ""
            self.plugin.note(message["user"], f"★ {self.reward(key)['title']}{typed}", said)
        self.api.run_in_background(work, done)

    def _show(self):
        if self.plugin.window is not None:
            self.plugin.window.refresh_points()
