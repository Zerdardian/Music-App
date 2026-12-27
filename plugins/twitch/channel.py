"""Things to do with the channel itself, for other plugins such as Stream helper: make a clip, change the title and the game, and
look up how old an account is and since when somebody follows, give a shoutout, and ask AutoMod about a text. Moderating is in
moderation.py, polls and predictions in polls.py. extras.py shares this as `channel`.

Every function asks Twitch in the background and calls done(answer, problem) on the app's thread. problem: "" (it worked), "permission"
(Twitch has to allow it first, see needs() of a guest), "offline" (the stream isn't live), "refused" or "failed".
"""

import time
from datetime import datetime, timezone as _tz

import base64
import json

from .account import ADS, AUTOMOD, CLIPS, COMMERCIAL, FOLLOWERS, SCHEDULE, SHOUTOUTS, SNOOZE, SUBS, TITLE, LoginNeeded, TwitchError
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


def _utc(moment_):
    return datetime.fromtimestamp(int(moment_), _tz.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def series(segment_id):
    """The weekly stream that a segment belongs to: Twitch's id of one week's stream holds that of the whole series."""
    try:
        text = segment_id + "=" * (-len(segment_id) % 4)
        found = json.loads(base64.b64decode(text.replace("-", "+").replace("_", "/")))
        return str(found.get("segmentID") or segment_id) if isinstance(found, dict) else segment_id
    except (ValueError, TypeError, UnicodeDecodeError):
        return segment_id


def _segment(one):
    category = one.get("category") or {}
    return {"id": one["id"], "series": series(one["id"]), "start": moment(one["start_time"]),
            "end": moment(one["end_time"]) if one.get("end_time") else None, "title": one.get("title") or "",
            "game": category.get("name") or "", "game_id": category.get("id") or "", "weekly": bool(one.get("is_recurring")),
            "canceled": bool(one.get("canceled_until"))}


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
        """{"title", "game", "game_id"} as they are now."""
        def work(account, channel):
            found = account.api("GET", "channels", {"broadcaster_id": channel})["data"][0]
            return {"title": found.get("title") or "", "game": found.get("game_name") or "", "game_id": found.get("game_id") or ""}
        self._ask(work, done)

    def live_now(self, done):
        """The stream now: {"live", "viewers", "stream_id", "began" (time.time(), 0: not known)}. No permission needed."""
        def work(account, channel):
            found = account.api("GET", "streams", {"user_id": channel})["data"]
            if not found:
                return {"live": False, "viewers": 0, "stream_id": "", "began": 0.0}
            one = found[0]
            try:
                began = moment(one["started_at"]) if one.get("started_at") else 0.0
            except ValueError:
                began = 0.0
            return {"live": True, "viewers": int(one.get("viewer_count") or 0), "stream_id": str(one.get("id") or ""), "began": began}
        self._ask(work, done)

    def vod(self, done, stream_id="", began=0.0):
        """The saved video (VOD) of a stream: {"id", "link", "title"} or None (VODs off, or Twitch hasn't got it). The one of this
        stream_id, or else the newest one that began at most 15 minutes before `began` (time.time()). No permission needed."""
        def work(account, channel):
            found = account.api("GET", "videos", {"user_id": channel, "type": "archive", "first": 5})["data"]
            match = next((one for one in found if stream_id and str(one.get("stream_id") or "") == str(stream_id)), None)
            if match is None and began:
                match = next((one for one in found if one.get("created_at") and moment(one["created_at"]) >= began - 900), None)
            if match is None:
                return None
            return {"id": str(match["id"]), "link": match.get("url") or f"https://www.twitch.tv/videos/{match['id']}", "title": match.get("title") or ""}
        self._ask(work, done)

    def clips(self, done, user_id="", days=30, featured=False, most=100):
        """Clips of a channel (user_id; "": this one), the most viewed first: [{"id" (for the player: clips.twitch.tv/embed?clip=id),
        "title", "by" (who made it), "by_id", "views", "seconds", "game_id", "made" (time.time()), "picture" (a link), "featured"}].
        days: only from the last so many days (0: all of them); featured: only those the streamer featured. No permission needed."""
        def work(account, channel):
            asked = {"broadcaster_id": user_id or channel, "first": max(1, min(100, most))}
            if days:
                asked["started_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - days * 86400))
            if featured:
                asked["is_featured"] = "true"
            found = account.api("GET", "clips", asked)["data"]
            return [{"id": one["id"], "title": one.get("title") or "", "by": one.get("creator_name") or "", "by_id": one.get("creator_id") or "",
                     "views": int(one.get("view_count") or 0), "seconds": float(one.get("duration") or 0), "game_id": one.get("game_id") or "",
                     "made": moment(one["created_at"]) if one.get("created_at") else 0.0, "picture": one.get("thumbnail_url") or "",
                     "featured": bool(one.get("is_featured"))} for one in found if one.get("id")]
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

    def followers(self, done):
        """How many follow the channel now: {"total"}. Needs FOLLOWERS."""
        def work(account, channel):
            return {"total": int(account.api("GET", "channels/followers", {"broadcaster_id": channel, "first": 1}).get("total") or 0)}
        self._ask(work, done, FOLLOWERS)

    def subs(self, done):
        """The subs of the channel now, as Twitch counts them: {"total", "points" (Tier 1 = 1, Tier 2 = 2, Tier 3 = 6), "own" (the tier of
        the streamer's own sub, which is in both, or 0)}. Needs SUBS."""
        def work(account, channel):
            found = account.api("GET", "subscriptions", {"broadcaster_id": channel, "first": 1})
            mine = account.api("GET", "subscriptions", {"broadcaster_id": channel, "user_id": channel}).get("data") or ()
            own = max(1, int(str(mine[0].get("tier") or "1000")[:1] or 1)) if mine else 0
            return {"total": int(found.get("total") or 0), "points": int(found.get("points") or 0), "own": own}
        self._ask(work, done, SUBS)

    def emotes(self, done):
        """The channel's own emotes: [{"id", "name", "type" ("subscriptions", "follower" or "bitstier"), "tier" (1 to 3 for subs, else 0),
        "moves" (animated)}]. Reading them needs no permission."""
        def work(account, channel):
            found = []
            for one in account.api("GET", "chat/emotes", {"broadcaster_id": channel}).get("data") or ():
                tier = str(one.get("tier") or "")
                found.append({"id": str(one["id"]), "name": str(one.get("name") or ""), "type": str(one.get("emote_type") or ""),
                              "tier": int(tier[:1]) if one.get("emote_type") == "subscriptions" and tier[:1].isdigit() else 0,
                              "moves": "animated" in (one.get("format") or ())})
            return found
        self._ask(work, done)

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

    # ------------------------------------------------------------ the stream schedule (Stream helper's page Schedule)
    def schedule(self, done):
        """The schedule on the channel, from now on: {"segments": [{"id", "series", "start", "end" (time.time(), end None), "title", "game",
        "game_id", "weekly", "canceled"}], "vacation": (start, end) or None}. Reading it needs no permission."""
        def work(account, channel):
            segments, vacation, after = [], None, ""
            for _ in range(8):                  # (25 at a time: 200 at most, plenty for some weeks)
                try:
                    answer = account.api("GET", "schedule", {"broadcaster_id": channel, "first": 25, **({"after": after} if after else {})})
                except TwitchError as exc:
                    if exc.status == 404:       # (no schedule yet, or nothing in it)
                        break
                    raise
                data = answer.get("data") or {}
                away = data.get("vacation")
                if away and away.get("start_time") and away.get("end_time"):
                    vacation = (moment(away["start_time"]), moment(away["end_time"]))
                segments += [_segment(one) for one in data.get("segments") or ()]
                after = (answer.get("pagination") or {}).get("cursor") or ""
                if not after:
                    break
            return {"segments": segments, "vacation": vacation}
        self._ask(work, done)

    def _change_schedule(self, method, path, query, body, done):
        def work(account, channel):
            try:
                found = account.api(method, path, {"broadcaster_id": channel, **query}, body)
            except TwitchError as exc:
                if exc.status in (400, 403, 404):
                    raise Problem(str(exc) or "refused") from None      # (Twitch says why: overlap, only for affiliates, …)
                raise
            segments = ((found or {}).get("data") or {}).get("segments") or []
            return _segment(segments[0]) if segments else True
        self._ask(work, done, SCHEDULE)

    def add_to_schedule(self, start, timezone, minutes, weekly, title, game_id, done):
        """A stream in the schedule. start: time.time(); timezone such as "Europe/Berlin"; minutes 30 to 1380. Only partners and
        affiliates can add one that isn't weekly. The answer: the segment, as schedule() gives them."""
        body = {"start_time": _utc(start), "timezone": timezone,
                "duration": max(30, min(1380, int(minutes))), "is_recurring": bool(weekly),
                **({"title": title[:LONGEST_TITLE]} if title else {}), **({"category_id": game_id} if game_id else {})}
        self._change_schedule("POST", "schedule/segment", {}, body, done)

    def change_in_schedule(self, segment_id, done, **values):
        """values: "duration", "title", "category_id" ("": none), "timezone", "is_canceled", "start_time" (only partners and affiliates,
        only one that isn't weekly). A change of a weekly one is for all its weeks, but is_canceled is for the next one."""
        self._change_schedule("PATCH", "schedule/segment", {"id": segment_id}, values, done)

    def remove_from_schedule(self, segment_id, done):
        """A weekly one goes with all its weeks."""
        self._change_schedule("DELETE", "schedule/segment", {"id": segment_id}, None, done)

    def vacation(self, start, end, timezone, done):
        """start and end: time.time(), or None: no vacation."""
        query = ({"is_vacation_enabled": "true", "vacation_start_time": _utc(start), "vacation_end_time": _utc(end), "timezone": timezone}
                 if start is not None else {"is_vacation_enabled": "false"})
        self._change_schedule("PATCH", "schedule/settings", query, None, done)

    def find_games(self, name, done):
        """Games and categories with a name like this: [{"id", "name"}], the closest first."""
        def work(account, channel):
            found = account.api("GET", "search/categories", {"query": name, "first": 10})["data"]
            typed = name.casefold()
            found.sort(key=lambda g: (g["name"].casefold() != typed, not g["name"].casefold().startswith(typed)))
            return [{"id": g["id"], "name": g["name"]} for g in found]
        self._ask(work, done)
