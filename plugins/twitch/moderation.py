"""Moderating the channel, for other plugins such as Stream helper: a part of Channel (see channel.py, also for done(answer, problem)).

Only ever in the streamer's own channel, also during a shared chat: every question to Twitch names that channel. Nothing here decides by itself who that's for.
"""

import time

from .account import AUTOMOD_LEVEL, BANS, CHAT_MODES, HELD, MESSAGES, SHIELD, WARNINGS, TwitchError

LONGEST_TIMEOUT = 1_209_600             # seconds: 2 weeks
LONGEST_REASON = 500
AGAIN = 1                               # seconds, before trying it again if somebody else changes the same viewer right now


def modes(found):
    """How the chat is, from Twitch's settings: {"followers": for how many minutes they have to follow (None: everybody can chat),
    "subs", "emotes", "slow": seconds between messages (0: off)}."""
    return {"followers": int(found.get("follower_mode_duration") or 0) if found.get("follower_mode") else None,
            "subs": bool(found.get("subscriber_mode")), "emotes": bool(found.get("emote_mode")),
            "slow": int(found.get("slow_mode_wait_time") or 0) if found.get("slow_mode") else 0}


def as_twitch(values):
    """The other way round, for some of them."""
    sent = {}
    if "followers" in values:
        on = values["followers"] is not None
        sent.update(follower_mode=on, **({"follower_mode_duration": max(0, min(129600, int(values["followers"])))} if on else {}))
    if "slow" in values:
        on = bool(values["slow"])
        sent.update(slow_mode=on, **({"slow_mode_wait_time": max(3, min(120, int(values["slow"])))} if on else {}))
    if "subs" in values:
        sent["subscriber_mode"] = bool(values["subs"])
    if "emotes" in values:
        sent["emote_mode"] = bool(values["emotes"])
    return sent


class Moderation:
    """(A part of Channel.)"""

    def _moderate(self, method, path, need, done, query=None, body=None, fine=()):
        """One thing. fine: the errors that mean it's like that already. The answer: True."""
        def work(account, channel):
            asked = {"broadcaster_id": channel, "moderator_id": account.user_id, **(query or {})}
            for last in (False, True):
                try:
                    account.api(method, path, asked, body)
                    return True
                except TwitchError as exc:
                    if exc.status in fine:
                        return True
                    if exc.status != 409 or last:
                        raise
                time.sleep(AGAIN)
        self._ask(work, done, need)

    # ------------------------------------------------------------ about a viewer
    def delete(self, message_id, done):
        """(Twitch doesn't delete those of the streamer and the mods, or ones of more than 6 hours ago.)"""
        self._moderate("DELETE", "moderation/chat", MESSAGES, done, {"message_id": message_id}, fine=(404,))

    def warn(self, user_id, reason, done):
        """Twitch's own warning: they have to accept it before they can chat again."""
        self._moderate("POST", "moderation/warnings", WARNINGS, done, body={"data": {"user_id": user_id, "reason": reason[:LONGEST_REASON]}})

    def timeout(self, user_id, seconds, reason, done):
        seconds = max(1, min(LONGEST_TIMEOUT, int(seconds)))
        self._moderate("POST", "moderation/bans", BANS, done,
                       body={"data": {"user_id": user_id, "duration": seconds, "reason": reason[:LONGEST_REASON]}})

    def ban(self, user_id, reason, done):
        self._moderate("POST", "moderation/bans", BANS, done, body={"data": {"user_id": user_id, "reason": reason[:LONGEST_REASON]}})

    def unban(self, user_id, done):
        """Ends a timeout too. (Twitch says 400 if there's none, any more.)"""
        self._moderate("DELETE", "moderation/bans", BANS, done, {"user_id": user_id}, fine=(400,))

    def answer_held(self, message_id, allow, done):
        """A message that AutoMod held: let it through, or not."""
        def work(account, channel):
            account.api("POST", "moderation/automod/message", None, {"user_id": account.user_id, "msg_id": message_id, "action": "ALLOW" if allow else "DENY"})
            return True
        self._ask(work, done, HELD)

    # ------------------------------------------------------------ about the whole chat
    def clear_chat(self, done):
        self._moderate("DELETE", "moderation/chat", MESSAGES, done)

    @staticmethod
    def _where(account, channel):
        return {"broadcaster_id": channel, "moderator_id": account.user_id}

    def modes(self, done):
        """How the chat is now: see modes()."""
        self._ask(lambda account, channel: modes(account.api("GET", "chat/settings", self._where(account, channel))["data"][0]), done, CHAT_MODES)

    def change_modes(self, values, done):
        """values: some of modes(). The answer: {"before": how those were, "now": all of them}."""
        def work(account, channel):
            where = self._where(account, channel)
            before = modes(account.api("GET", "chat/settings", where)["data"][0])
            now = modes(account.api("PATCH", "chat/settings", where, as_twitch(values))["data"][0])
            return {"before": {name: before[name] for name in values}, "now": now}
        self._ask(work, done, CHAT_MODES)

    def shield(self, done):
        """Is Shield Mode on? True or False."""
        self._ask(lambda account, channel: bool(account.api("GET", "moderation/shield_mode", self._where(account, channel))["data"][0]["is_active"]),
                  done, SHIELD)

    def change_shield(self, on, done):
        """The answer: {"before", "now"}."""
        def work(account, channel):
            where = self._where(account, channel)
            before = bool(account.api("GET", "moderation/shield_mode", where)["data"][0]["is_active"])
            if before != on:
                account.api("PUT", "moderation/shield_mode", where, {"is_active": bool(on)})
            return {"before": before, "now": bool(on)}
        self._ask(work, done, SHIELD)

    def automod_level(self, done):
        """How strict AutoMod is: 0 to 4, or -1 if the streamer chose it for each subject apart."""
        def work(account, channel):
            now = account.api("GET", "moderation/automod/settings", self._where(account, channel))["data"][0]
            if now.get("overall_level") is not None:
                return int(now["overall_level"])
            return -1 if any(isinstance(value, int) and value for value in now.values()) else 0
        self._ask(work, done, AUTOMOD_LEVEL)

    def change_automod_level(self, level, done):
        def work(account, channel):
            account.api("PUT", "moderation/automod/settings", self._where(account, channel), {"overall_level": max(0, min(4, int(level)))})
            return level
        self._ask(work, done, AUTOMOD_LEVEL)
