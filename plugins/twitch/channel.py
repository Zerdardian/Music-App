"""Things to do with the channel itself, for other plugins such as Stream helper: make a clip, change the title and the game, and
look up how old an account is and since when somebody follows, give a shoutout, and ask AutoMod about a text. Moderating is in
moderation.py, polls and predictions in polls.py. extras.py shares this as `channel`.

Every function asks Twitch in the background and calls done(answer, problem) on the app's thread. problem: "" (it worked), "permission"
(Twitch has to allow it first, see needs() of a guest), "offline" (the stream isn't live), "refused" or "failed".
"""

import time
from datetime import datetime

from .account import ADS, AUTOMOD, CLIPS, COMMERCIAL, FOLLOWERS, SHOUTOUTS, SNOOZE, TITLE, LoginNeeded, TwitchError
from .moderation import Moderation
from .polls import Polls

LONGEST_TITLE = 140
CLIP_WAIT, CLIP_STEP = 45, 3            # seconds: how long Twitch can take to make one, and between looking if it's there


class Problem(Exception):
    """One of the problems above."""


def moment(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()


def when(value):
    """A time of the ad schedule: Twitch sends a number, or (as its documents say) a text such as 2024-03-01T12:00:00Z. 0: none."""
    if not value:
        return 0.0
    try:
        return float(value)
    except (TypeError, ValueError):
        try:
            return moment(str(value))
        except ValueError:
            return 0.0


class Channel(Moderation, Polls):
    def __init__(self, plugin):
        self.plugin, self.api = plugin, plugin.api

    def _ask(self, work, done, need=""):
        """work(account, id of the channel), in the background. need: a permission, so it has to be the login of the channel itself."""
        plugin, own = self.plugin, self.plugin.own_account()
        mine = plugin.own_ready()
        if need and not (mine and own.can(need)):
            self.api.after(0, lambda: done(None, "permission"))
            return
        account = own if mine else plugin.account
        channel = own.user_id if mine else getattr(plugin.chat, "_channel_id", None)
        if not account.ready or not channel:
            self.api.after(0, lambda: done(None, "failed"))
            return

        def over(answer, error):
            if error is None:
                done(answer, "")
                return
            if isinstance(error, Problem):
                problem = str(error)
            elif isinstance(error, LoginNeeded) or isinstance(error, TwitchError) and error.status == 401:
                problem = "permission"
            else:
                problem = "refused" if isinstance(error, TwitchError) and error.status in (400, 403) else "failed"
            self.api.log(f"asking Twitch didn't work: {error or type(error).__name__}")
            done(None, problem)
        self.api.run_in_background(lambda: work(account, channel), over)

    def clip(self, title, done, seconds=30):
        """A clip of the last seconds (5 to 60). The answer, once Twitch has made it: {"link", "title"}. title: "" for that of the stream."""
        def work(account, channel):
            asked = {"broadcaster_id": channel, **({"duration": max(5, min(60, seconds))} if seconds != 30 else {})}
            try:
                try:
                    made = account.api("POST", "clips", {**asked, **({"title": title[:LONGEST_TITLE]} if title else {})})
                except TwitchError as exc:
                    if exc.status != 400 or not title:
                        raise
                    made = account.api("POST", "clips", asked)      # (AutoMod can refuse a title)
            except TwitchError as exc:
                if exc.status == 404:
                    raise Problem("offline") from None
                raise
            clip, end = made["data"][0]["id"], time.monotonic() + CLIP_WAIT
            while time.monotonic() < end:
                time.sleep(CLIP_STEP)
                found = account.api("GET", "clips", {"id": clip})["data"]
                if found:
                    return {"link": found[0]["url"], "title": found[0].get("title") or ""}
            raise Problem("failed")
        self._ask(work, done, CLIPS)

    def badge_pictures(self, done):
        """The pictures of the badges in chat, also the channel's own: {"set/version": a link}."""
        def work(account, channel):
            found = {}
            for path, asked in (("chat/badges/global", {}), ("chat/badges", {"broadcaster_id": channel})):
                for group in account.api("GET", path, asked)["data"]:
                    for one in group["versions"]:
                        found[f"{group['set_id']}/{one['id']}"] = one.get("image_url_4x") or one.get("image_url_2x") or one["image_url_1x"]
            return found
        self._ask(work, done)

    def about(self, done):
        """{"title", "game"} as they are now."""
        def work(account, channel):
            found = account.api("GET", "channels", {"broadcaster_id": channel})["data"][0]
            return {"title": found.get("title") or "", "game": found.get("game_name") or ""}
        self._ask(work, done)

    def shoutout(self, user_id, done):
        """A shoutout for another channel (Twitch allows one each 2 minutes, and the same one each hour). The answer: True."""
        def work(account, channel):
            account.api("POST", "chat/shoutouts", {"from_broadcaster_id": channel, "to_broadcaster_id": user_id, "moderator_id": account.user_id})
            return True
        self._ask(work, done, SHOUTOUTS)

    def automod_allows(self, texts, done):
        """Would AutoMod let these texts through? The answer: [True or False] for each."""
        texts = [str(text)[:500] for text in texts]

        def work(account, channel):
            found = account.api("POST", "moderation/enforcements/status", {"broadcaster_id": channel},
                                {"data": [{"msg_id": str(n), "msg_text": text} for n, text in enumerate(texts)]})["data"]
            allowed = {one["msg_id"]: one["is_permitted"] for one in found}
            return [allowed.get(str(n), True) for n in range(len(texts))]
        self._ask(work, done, AUTOMOD)

    def change_title(self, title, done):
        """The answer: the new title."""
        title = title[:LONGEST_TITLE]

        def work(account, channel):
            account.api("PATCH", "channels", {"broadcaster_id": channel}, {"title": title})
            return title
        self._ask(work, done, TITLE)

    def change_game(self, name, done):
        """The answer: the name of the game (or category) that it's now, or "" if there's none like it."""
        def work(account, channel):
            found = account.api("GET", "games", {"name": name})["data"]
            if not found:
                found = account.api("GET", "search/categories", {"query": name, "first": 20})["data"]
                typed = name.casefold()
                found.sort(key=lambda g: (g["name"].casefold() != typed, not g["name"].casefold().startswith(typed)))
            if not found:
                return ""
            account.api("PATCH", "channels", {"broadcaster_id": channel}, {"game_id": found[0]["id"]})
            return found[0]["name"]

        def changed(game, problem):
            if game:
                self.plugin.extras.stream["game"] = game
            done(game, problem)
        self._ask(work, changed, TITLE)

    def viewer(self, name, done, follows=False, user_id=""):
        """About an account: {"id", "name", "made", "followed" (time.time(), or None), "own" (is it the streamer?), "picture" (a link, or "")}, or None if there's no such one. follows: is followed
        needed? Twitch has to allow that. user_id: instead of the name, if that's known."""
        login = name.strip().lstrip("@").lower()

        def work(account, channel):
            try:
                found = account.api("GET", "users", {"id": user_id} if user_id else {"login": login})["data"]
            except TwitchError as exc:
                if exc.status == 400:               # (it can't be a name)
                    return None
                raise
            if not found:
                return None
            followed = account.api("GET", "channels/followers", {"broadcaster_id": channel, "user_id": found[0]["id"]})["data"] if follows else ()
            return {"id": found[0]["id"], "name": found[0].get("display_name") or found[0]["login"], "made": moment(found[0]["created_at"]),
                    "followed": moment(followed[0]["followed_at"]) if followed else None, "own": found[0]["id"] == channel,
                    "picture": found[0].get("profile_image_url") or ""}
        self._ask(work, done, FOLLOWERS if follows else "")

    def ads(self, done):
        """The ad schedule: {"next" (time.time() of the next ad, 0: none planned), "seconds" (how long it is), "snoozes" (left),
        "snooze_back" (time.time() when there's another)}."""
        def work(account, channel):
            found = account.api("GET", "channels/ads", {"broadcaster_id": channel})["data"]
            about = found[0] if found else {}
            return {"next": when(about.get("next_ad_at")), "seconds": int(about.get("duration") or 0),
                    "snoozes": int(about.get("snooze_count") or 0), "snooze_back": when(about.get("snooze_refresh_at"))}
        self._ask(work, done, ADS)

    def snooze(self, done):
        """Push the next ad 5 minutes back. The answer as ads() gives it."""
        def work(account, channel):
            found = account.api("POST", "channels/ads/schedule/snooze", {"broadcaster_id": channel})["data"]
            about = found[0] if found else {}
            return {"next": when(about.get("next_ad_at")), "snoozes": int(about.get("snooze_count") or 0),
                    "snooze_back": when(about.get("snooze_refresh_at")), "seconds": 0}
        self._ask(work, done, SNOOZE)

    def run_ad(self, seconds, done):
        """An ad now, of 30 to 180 seconds. The answer: {"seconds" (how long it is), "again" (seconds until another can run)}."""
        seconds = max(30, min(180, int(seconds)))

        def work(account, channel):
            found = account.api("POST", "channels/commercial", body={"broadcaster_id": channel, "length": seconds})["data"]
            about = found[0] if found else {}
            return {"seconds": int(about.get("length") or seconds), "again": int(about.get("retry_after") or 0)}
        self._ask(work, done, COMMERCIAL)

    def marker(self, text, done):
        """A marker in the recording of the stream, to find this moment later (only while live). The answer: seconds into the stream."""
        def work(account, channel):
            body = {"user_id": channel, **({"description": str(text)[:140]} if text else {})}
            found = account.api("POST", "streams/markers", body=body)["data"]
            return int((found[0] if found else {}).get("position_seconds") or 0)
        self._ask(work, done, TITLE)
