"""The connection with a Twitch chat: reading messages (EventSub over a WebSocket) and sending them.

Two threads do the work; what happens is put in `events` as (this Chat, ...), for the app's thread:
    "status", state, text     state: "connecting", "connected", "waiting" (tries again by
                              itself), "login" (log in again) or "error"
    "chat", message           a dict, see _message()
    "seen", message           the same for what's only to be seen: from another channel of a shared chat, or an announcement
    "gone", what              messages were taken away: {"id"} (one of them), {"user_id"} (all of somebody), or {} (the whole chat)
    "problem", text           a message couldn't be sent
    "announced", text         an announcement was sent (text: ""), or why it became a normal message
    "points_ready"            from now on Twitch tells when channel points are used
    "points_refused", text    it doesn't
    "points", use             a reward was used: a dict from Twitch
    "bits_ready", "bits_refused" and "bits"    the same for Power-ups, with Bits
    "shared", names           a shared chat started or changed (names: of the other channels in it), or ended (None)
    "own_only", text          during a shared chat, a message couldn't be sent to this chat only (so it wasn't sent)

In a shared chat, Twitch shows what's sent with the user's login in every channel of it. With the Client secret, the
app's own login sends it instead, to this channel only. It never falls back to every channel.
"""

import json
import queue
import threading
import time
from collections import deque
from datetime import datetime

from websockets.exceptions import WebSocketException
from websockets.sync.client import connect

from . import polls
from .account import LoginNeeded, Offline, TwitchError

EVENTS_URL = "wss://eventsub.wss.twitch.tv/ws"
REWARD_USED = "channel.channel_points_custom_reward_redemption.add"
POWER_UP_USED = "channel.custom_power_up_redemption.add"
STREAM_ON, STREAM_OFF = "stream.online", "stream.offline"
# Alerts that another plugin can want (see alerts() in extras.py): kind -> [(type, version)]
ALERTS = {"follow": [("channel.follow", "2")], "sub": [("channel.subscribe", "1"), ("channel.subscription.message", "1")],
          "sub_end": [("channel.subscription.end", "1")],
          "gift": [("channel.subscription.gift", "1")], "raid": [("channel.raid", "1")], "bits": [("channel.cheer", "1")],
          "goal": [("channel.goal.end", "1")], "held": [("automod.message.hold", "2"), ("automod.message.update", "2")],
          "poll": [(f"channel.poll.{what}", "1") for what in ("begin", "progress", "end")],
          "prediction": [(f"channel.prediction.{what}", "1") for what in ("begin", "progress", "lock", "end")],
          "hype": [(f"channel.hype_train.{what}", "2") for what in ("begin", "progress", "end")],
          "moderate": [("channel.moderate", "2")]}
ALERT_OF = {kind: alert for alert, types in ALERTS.items() for kind, _ in types}
GONE = ("channel.chat.message_delete", "channel.chat.clear_user_messages", "channel.chat.clear")
NOTICE = "channel.chat.notification"
SHARED = ("channel.shared_chat.begin", "channel.shared_chat.update", "channel.shared_chat.end")
CHECK_SHARED = 60         # seconds between asking Twitch if there's a shared chat (it also tells, if it may)
KEEPALIVE = 30            # Twitch sends something at least this often (seconds)
CHECK_EVERY = 3600        # seconds between checks of the login
WAITS = (2, 5, 10, 30, 60)
LONGEST = 500             # characters in a chat message


class Problem(Exception):
    """Trying again won't help."""


def alert_of(kind, event):
    """What another plugin hears about one of ALERTS: {"kind" (of ALERTS), "user", "user_id", and what that kind has: "months",
    "tier" (1, 2 or 3), "prime" (a sub with Prime: put in by plugin.py), "gift" (this sub was a gift), "number" (of gifted subs, or raiders), "bits", "message", "goal"}. None: nothing.
    A sub that ended (not renewed): {"kind": "sub_end", "user", "user_id", "tier", "gift"}.
    AutoMod held a message: {"kind": "held", "id" (of the message), "text", "reason" (automod, blocked_term, blocked_link or unknown),
    "about" (AutoMod's subject), "level", "at" (time.time())}, and "answered" once somebody did: "approved" or "denied", with "by".
    A poll or prediction that starts, changes or ends: see polls.py. With "found": it was there already when we connected (or it's done)."""
    name = lambda prefix="user": event.get(f"{prefix}_name") or event.get(f"{prefix}_login") or ""
    tier = lambda: max(1, int(str(event.get("tier") or "1000")[:1] or 1))
    if kind == "channel.follow":
        return {"kind": "follow", "user": name(), "user_id": event.get("user_id") or ""}
    if kind == "channel.subscribe":
        return {"kind": "sub", "user": name(), "user_id": event.get("user_id") or "", "months": 1, "tier": tier(),
                "gift": bool(event.get("is_gift")), "message": ""}
    if kind == "channel.subscription.message":
        return {"kind": "sub", "user": name(), "user_id": event.get("user_id") or "", "months": int(event.get("cumulative_months") or 1),
                "tier": tier(), "gift": False, "message": (event.get("message") or {}).get("text") or ""}
    if kind == "channel.subscription.end":          # (a sub that wasn't renewed, or a gift that ran out)
        return {"kind": "sub_end", "user": name(), "user_id": event.get("user_id") or "", "tier": tier(), "gift": bool(event.get("is_gift"))}
    if kind == "channel.subscription.gift":
        anonymous = event.get("is_anonymous") or not name()
        return {"kind": "gift", "user": "" if anonymous else name(), "user_id": "" if anonymous else event.get("user_id") or "",
                "number": int(event.get("total") or 1), "tier": tier(), "total": int(event.get("cumulative_total") or 0)}
    if kind == "channel.raid":
        return {"kind": "raid", "user": name("from_broadcaster_user"), "user_id": event.get("from_broadcaster_user_id") or "",
                "number": int(event.get("viewers") or 0)}
    if kind == "channel.cheer":
        anonymous = event.get("is_anonymous") or not name()
        return {"kind": "bits", "user": "" if anonymous else name(), "user_id": "" if anonymous else event.get("user_id") or "",
                "bits": int(event.get("bits") or 0), "message": event.get("message") or ""}
    if kind == "channel.goal.end" and event.get("is_achieved"):
        return {"kind": "goal", "user": "", "user_id": "", "goal": event.get("description") or "", "type": event.get("type") or "",
                "number": int(event.get("target_amount") or 0)}
    if kind.startswith("channel.hype_train."):
        return hype_of(kind.rsplit(".", 1)[1], event)
    if kind.startswith(("channel.poll.", "channel.prediction.")):
        return polls.event(kind, event)
    if kind == "channel.moderate":
        return mod_of(event)
    if kind.startswith("automod.message."):
        why = event.get("automod") or {}
        try:
            at = datetime.fromisoformat(event["held_at"].replace("Z", "+00:00")).timestamp()
        except (KeyError, ValueError, AttributeError):
            at = time.time()
        return {"kind": "held", "user": name(), "user_id": event.get("user_id") or "", "id": event["message_id"],
                "text": (event.get("message") or {}).get("text") or "", "reason": event.get("reason") or "unknown",
                "about": why.get("category") or "", "level": int(why.get("level") or 0), "at": at,
                "answered": (event.get("status") or "").lower() if kind.endswith("update") else "", "by": name("moderator_user")}
    return None


def _moment(text):
    """time.time() of a time from Twitch, or 0."""
    try:
        return datetime.fromisoformat(str(text).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def mod_of(event):
    """What a mod (or the streamer, or AutoMod) did in the chat: {"kind": "moderate", "action" (Twitch's: ban, timeout, unban, untimeout,
    delete, warn, clear, slow, slowoff, followers, followersoff, emoteonly, emoteonlyoff, subscribers, subscribersoff, uniquechat,
    uniquechatoff, vip, unvip, mod, unmod, raid, unraid, add_blocked_term, remove_blocked_term, add_permitted_term,
    remove_permitted_term, approve_unban_request, deny_unban_request, and shared_chat_… for another channel of a shared chat),
    "by", "by_id" (who did it), "user", "user_id" (who it was about, or ""), "reason", "until" (time.time() when a timeout ends, or 0),
    "text" (a deleted message; an unban request's answer), "number" (minutes of followers-only, seconds of slow mode, raiders),
    "terms" (blocked or permitted words), "where" (the other channel of a shared chat, or "")}."""
    action = str(event.get("action") or "")
    about = event.get(action) or {}
    if not isinstance(about, dict):
        about = {}
    if action.endswith("_term"):
        about = event.get("automod_terms") or {}
    elif action.endswith("_unban_request"):
        about = event.get("unban_request") or {}
    name = lambda prefix: event.get(f"{prefix}_name") or event.get(f"{prefix}_login") or ""
    where = name("source_broadcaster_user") if event.get("source_broadcaster_user_id") not in (None, "", event.get("broadcaster_user_id")) else ""
    return {"kind": "moderate", "action": action, "by": name("moderator_user"), "by_id": event.get("moderator_user_id") or "",
            "user": about.get("user_name") or about.get("user_login") or "", "user_id": about.get("user_id") or "",
            "reason": about.get("reason") or "", "until": _moment(about["expires_at"]) if about.get("expires_at") else 0.0,
            "text": about.get("message_body") or about.get("moderator_message") or "",
            "number": int(about.get("follow_duration_minutes") or about.get("wait_time_seconds") or about.get("viewer_count") or 0),
            "terms": [str(term) for term in about.get("terms") or ()], "where": where}


def hype_of(stage, event):
    """A hype train: {"kind": "hype", "stage" ("begin", "progress" or "end"), "id", "level", "total" (its points), "progress" and
    "goal" (points in this level, and how many it needs; not at the end), "top": [{"user", "user_id", "type" ("bits", "subscription"
    or "other"), "total"}], "started", "until" (time.time() when it ends unless there's more; at the end: when it ended), "type"
    ("regular", "golden_kappa", "treasure", "mythic"), "shared" (the other channels' names, if it's a shared train), "best_level" and
    "best_total" (the channel's all-time high: only when it begins, 0 if Twitch doesn't say)}."""
    top = [{"user": one.get("user_name") or one.get("user_login") or "", "user_id": one.get("user_id") or "",
            "type": one.get("type") or "other", "total": int(one.get("total") or 0)} for one in event.get("top_contributions") or ()]
    shared = [one.get("broadcaster_user_name") or one.get("broadcaster_user_login") or "" for one in event.get("shared_train_participants") or ()
              if one.get("broadcaster_user_id") != event.get("broadcaster_user_id")] if event.get("is_shared_train") else []
    return {"kind": "hype", "stage": stage, "id": event.get("id") or "", "user": "", "user_id": "", "level": int(event.get("level") or 1),
            "total": int(event.get("total") or 0), "progress": int(event.get("progress") or 0), "goal": int(event.get("goal") or 0),
            "top": [one for one in top if one["user"]], "started": _moment(event.get("started_at")),
            "until": _moment(event.get("ended_at" if stage == "end" else "expires_at")), "type": event.get("type") or "regular",
            "shared": [name for name in shared if name], "best_level": int(event.get("all_time_high_level") or 0),
            "best_total": int(event.get("all_time_high_total") or 0)}


def prime_of(event):
    """(the channel's id, the viewer's id, is it with Prime?) of a notice in chat about a sub, or None. The alerts of Twitch don't tell that."""
    kind = event.get("notice_type")
    about = event.get(kind) if kind in ("sub", "resub") else None
    return (event.get("broadcaster_user_id"), event.get("chatter_user_id"), bool(about.get("is_prime"))) if about else None


def gift_of(event):
    """(the channel's id, {"giver": their id ("" anonymous), "community": the id of a gift to the chat ("" one they gave to somebody),
    "recipient", "recipient_id"} or for the whole of a gift to the chat {"giver", "community", "number"}) of a notice in chat about
    gifted subs, or None. The alert of Twitch doesn't say who got them."""
    kind = event.get("notice_type")
    giver = "" if event.get("chatter_is_anonymous") else event.get("chatter_user_id") or ""
    if kind == "sub_gift" and isinstance(event.get("sub_gift"), dict):
        one = event["sub_gift"]
        return event.get("broadcaster_user_id"), {"giver": giver, "community": one.get("community_gift_id") or "",
                                                 "recipient": one.get("recipient_user_name") or one.get("recipient_user_login") or "",
                                                 "recipient_id": one.get("recipient_user_id") or ""}
    if kind == "community_sub_gift" and isinstance(event.get("community_sub_gift"), dict):
        one = event["community_sub_gift"]
        return event.get("broadcaster_user_id"), {"giver": giver, "community": one.get("id") or "", "number": int(one.get("total") or 0)}
    return None


class Chat:
    def __init__(self, account, channel, events, chat=True, points=False, bits=False, alerts=()):
        """channel: the chat's name; "" = the logged-in account's own chat. chat, points, bits: what to
        listen to. (Channel points and Bits only for the account's own channel.) alerts: the kinds of ALERTS, also only there."""
        self._wants = (chat, points, bits)
        self.everywhere = False             # during a shared chat: answers go to every channel of it (the user chose that)
        self._alerts = tuple(alerts)
        self.account = account
        self.channel = channel
        self.events = events
        self._channel_id = None
        self._connected = False
        self._stop = threading.Event()
        self._outbox = queue.Queue()
        self._seen = deque(maxlen=200)      # Twitch can send an event twice
        self.shared = None                  # names of the other channels in a shared chat; None: not in one
        self._shared_check = 0.0            # when to ask Twitch again (0: right away)

    def start(self):
        for work in (self._run, self._send_all):
            threading.Thread(target=work, daemon=True, name="plugin-twitch").start()

    def stop(self):
        self._stop.set()

    def send(self, text, reply_to=None, color="", everywhere=None):
        """reply_to: the id of a message. color: make it an announcement (see texts.COLORS).
        everywhere: during a shared chat, also in the other channels (True) or not (False); None: as the user chose for all."""
        self._outbox.put((text, reply_to, color, everywhere))

    def is_live(self):
        """Is the channel streaming now? (Asks Twitch, so not for the app's thread.)"""
        return bool(self.account.api("GET", "streams", {"user_id": self._channel_id})["data"])

    def stream(self):
        """About the stream: {"live", "game", "began" (time.time(), 0: not known)}. Asks Twitch, as is_live does."""
        found = self.account.api("GET", "streams", {"user_id": self._channel_id})["data"]
        if found:
            try:
                began = datetime.fromisoformat(found[0]["started_at"].replace("Z", "+00:00")).timestamp()
            except (KeyError, ValueError, AttributeError):
                began = 0
            return {"live": True, "game": found[0].get("game_name") or "", "began": began}
        about = self.account.api("GET", "channels", {"broadcaster_id": self._channel_id})["data"]
        return {"live": False, "game": about and about[0].get("game_name") or "", "began": 0}

    def about(self, login):
        """Another channel: {"name", "link", "game" (what it streamed last), "game_id"}, or None if there's no such channel. Asks Twitch."""
        found = self.account.api("GET", "users", {"login": login})["data"]
        if not found:
            return None
        about = self.account.api("GET", "channels", {"broadcaster_id": found[0]["id"]})["data"]
        return {"name": found[0].get("display_name") or found[0]["login"], "link": "twitch.tv/" + found[0]["login"],
                "game": about and about[0].get("game_name") or "", "game_id": about and about[0].get("game_id") or ""}

    def role(self):
        """What the account is in this channel: "broadcaster", "moderator" or "" (neither). Needs the permissions for
        announcements, and asks Twitch."""
        if self._channel_id == self.account.user_id:
            return "broadcaster"
        asked = {"user_id": self.account.user_id, "first": 100}
        while True:
            answer = self.account.api("GET", "moderation/channels", asked)
            if any(channel["broadcaster_id"] == self._channel_id for channel in answer["data"]):
                return "moderator"
            after = (answer.get("pagination") or {}).get("cursor")
            if not after or not answer["data"]:
                return ""
            asked["after"] = after

    def _status(self, state, text=""):
        if not self._stop.is_set():
            self.events.put((self, "status", state, text))

    # ------------------------------------------------------------ reading
    def _run(self):
        tries = 0
        while not self._stop.is_set():
            self._connected = False
            self._status("connecting")
            try:
                self.account.check()
                self._find_channel()
                self._listen()
            except LoginNeeded:
                self._status("login")
                break
            except Problem as exc:
                self._status("error", str(exc))
                break
            except TwitchError as exc:
                if exc.status != 429:            # (that one means: too many at once)
                    self._status("error", f"Twitch says: {exc}")
                    break
                reason = str(exc)
            except (Offline, WebSocketException, OSError, EOFError) as exc:
                reason = str(exc) or type(exc).__name__
            except Exception as exc:             # an answer that's not what we expected
                reason = f"{type(exc).__name__}: {exc}"
            else:
                return                           # stopped
            if self._connected:
                tries = 0
            self._status("waiting", reason)
            self._stop.wait(WAITS[min(tries, len(WAITS) - 1)])
            tries += 1
        self._stop.set()                         # ends the sending thread too

    def _find_channel(self):
        if not self.channel or self.channel == self.account.name:
            self._channel_id = self.account.user_id
            return
        found = self.account.api("GET", "users", {"login": self.channel})["data"]
        if not found:
            raise Problem(f"There's no Twitch channel called “{self.channel}”.")
        self._channel_id = found[0]["id"]

    @staticmethod
    def _open(url):
        """Connect, and wait for Twitch's welcome: (connection, session)."""
        # (No pings of our own: Twitch hangs up on anything it doesn't expect. And __enter__,
        # because the connection is closed by hand: moving to another one swaps them.)
        ws = connect(url, open_timeout=15, close_timeout=2, ping_interval=None).__enter__()
        try:
            welcome = json.loads(ws.recv(timeout=15))
            if welcome["metadata"]["message_type"] != "session_welcome":
                raise Offline("Twitch didn't say hello")
            return ws, welcome["payload"]["session"]
        except BaseException:
            ws.close()
            raise

    def _listen(self):
        ws, session = self._open(f"{EVENTS_URL}?keepalive_timeout_seconds={KEEPALIVE}")
        try:
            chat, points, bits = self._wants
            if chat:
                try:
                    self._subscribe(session, "channel.chat.message", user_id=self.account.user_id)
                except TwitchError as exc:
                    if exc.status == 403:
                        raise Problem("Twitch doesn't let this account read that chat.") from None
                    raise
                for kind in (STREAM_ON, STREAM_OFF):     # (for opening and closing requests with the stream)
                    try:
                        self._subscribe(session, kind)
                    except TwitchError as exc:
                        self.events.put((self, "log", f"Twitch doesn't tell when the stream starts or ends: {exc}"))
                for kind in SHARED:                 # (it's asked now and then as well)
                    try:
                        self._subscribe(session, kind)
                    except TwitchError as exc:
                        self.events.put((self, "log", f"Twitch doesn't tell when a shared chat starts: {exc}"))
                        break
                for kind in (*GONE, NOTICE):        # (for those who show the chat)
                    try:
                        self._subscribe(session, kind, user_id=self.account.user_id)
                    except TwitchError as exc:
                        self.events.put((self, "log", f"Twitch doesn't tell about {kind}: {exc}"))
                self._shared_check = 0.0
            if points:
                self._subscribe_points(session)
            if bits:
                self._subscribe_bits(session)
            for alert in self._alerts:
                for kind, version in ALERTS[alert]:
                    try:
                        if kind == "channel.raid":
                            self._subscribe(session, kind, version, to_broadcaster_user_id=self._channel_id, broadcaster_user_id=None)
                        elif kind == "channel.follow" or alert in ("held", "moderate"):
                            self._subscribe(session, kind, version, moderator_user_id=self.account.user_id)
                        else:
                            self._subscribe(session, kind, version)
                    except TwitchError as exc:
                        self.events.put((self, "log", f"Twitch doesn't tell about {kind}: {exc}"))
                if alert in polls.PATHS:
                    self._find_poll(alert)
            self._connected = True
            self._status("connected")
            silence = (session.get("keepalive_timeout_seconds") or KEEPALIVE) + 10
            heard = checked = time.monotonic()
            while not self._stop.is_set():
                now = time.monotonic()
                if now - checked > CHECK_EVERY:
                    checked = now
                    try:
                        self.account.check()
                    except Offline:
                        pass                     # the next check will do
                try:
                    message = json.loads(ws.recv(timeout=0.5))
                except TimeoutError:
                    if time.monotonic() - heard > silence:
                        raise Offline("Twitch went quiet") from None
                    continue
                heard = time.monotonic()
                move_to = self._handle(message)
                if move_to:                      # Twitch moves us to another server
                    old = ws
                    ws, session = self._open(move_to)
                    self._finish(old)
                    heard = time.monotonic()
        finally:
            ws.close()

    def _find_poll(self, kind):
        """One that was started before we connected, or that ended while we weren't."""
        try:
            found = polls.newest(self.account, self._channel_id, kind)
        except (TwitchError, Offline, KeyError, TypeError) as exc:
            self.events.put((self, "log", f"looking for a {kind} didn't work: {exc}"))
            return
        if found:
            self.events.put((self, "alert", {**found, "found": True}))

    def _subscribe(self, session, kind, version="1", **condition):
        condition = {key: value for key, value in {"broadcaster_user_id": self._channel_id, **condition}.items() if value is not None}
        self.account.api("POST", "eventsub/subscriptions", body={
            "type": kind, "version": version, "condition": condition,
            "transport": {"method": "websocket", "session_id": session["id"]}})

    def _subscribe_points(self, session):
        try:
            self._subscribe(session, REWARD_USED)
        except TwitchError as exc:
            text = f"Twitch says: {exc}" if exc.status != 403 else \
                "Twitch doesn't allow it: channel points are only for Affiliates and Partners."
            self.events.put((self, "points_refused", text))
            if not self._wants[0] and not self._wants[2]:
                raise Problem(text) from None
        else:
            self.events.put((self, "points_ready"))

    def _subscribe_bits(self, session):
        try:
            self._subscribe(session, POWER_UP_USED)
        except TwitchError as exc:
            self.events.put((self, "bits_refused", "Your channel doesn't have Custom Power-ups (yet), Twitch says."
                             if exc.status == 403 else f"Twitch says: {exc}"))
        else:
            self.events.put((self, "bits_ready"))

    def _finish(self, old):
        """What still came in on the connection we're leaving."""
        try:
            while True:
                self._handle(json.loads(old.recv(timeout=0.2)))
        except (TimeoutError, WebSocketException, OSError, EOFError):
            pass
        old.close()

    def _handle(self, message):
        """One message of the connection. Returns the new address if Twitch asks us to move."""
        about, payload = message["metadata"], message.get("payload") or {}
        kind = about["message_type"]
        if kind == "session_reconnect":
            return payload["session"]["reconnect_url"]
        if kind == "revocation":
            if payload["subscription"].get("status") == "authorization_revoked":
                raise LoginNeeded()
            raise Problem("Twitch stopped sending this chat's messages.")
        if kind == "notification" and about["message_id"] not in self._seen:
            self._seen.append(about["message_id"])
            if about.get("subscription_type") == "channel.chat.message":
                source = payload["event"].get("source_broadcaster_user_id")
                if source and source != payload["event"]["broadcaster_user_id"] and self.shared is None:
                    self._shared_check = 0.0     # from another channel: a shared chat we didn't hear about
                chat = self._read(payload["event"])
                if not self._stop.is_set():
                    self.events.put((self, "seen" if chat["from"] else "chat", chat))
            elif about.get("subscription_type") in GONE and not self._stop.is_set():
                event = payload["event"]
                self.events.put((self, "gone", {"id": event["message_id"]} if event.get("message_id") else
                                 {"user_id": event["target_user_id"]} if event.get("target_user_id") else {}))
            elif about.get("subscription_type") == NOTICE:
                if payload["event"].get("notice_type") == "announcement" and not self._stop.is_set():
                    self.events.put((self, "seen", {**self._read(payload["event"]), "kind": "announcement"}))
                else:
                    plan = prime_of(payload["event"])
                    if plan is not None and not self._stop.is_set():
                        self.events.put((self, "prime", *plan))
                    gift = gift_of(payload["event"])
                    if gift is not None and not self._stop.is_set():
                        self.events.put((self, "gift_notice", *gift))
            elif about.get("subscription_type") in (STREAM_ON, STREAM_OFF) and not self._stop.is_set():
                self.events.put((self, "stream", about["subscription_type"] == STREAM_ON))
            elif about.get("subscription_type") == REWARD_USED and not self._stop.is_set():
                self.events.put((self, "points", payload["event"]))
            elif about.get("subscription_type") == POWER_UP_USED and not self._stop.is_set():
                self.events.put((self, "bits", payload["event"]))
            elif about.get("subscription_type") in ALERT_OF and not self._stop.is_set():
                alert = alert_of(about["subscription_type"], payload["event"])
                if alert is not None:
                    self.events.put((self, "alert", alert))
            elif about.get("subscription_type") in SHARED[:2]:
                event = payload["event"]
                self._set_shared([p.get("broadcaster_user_name") or p.get("broadcaster_user_login") or "?"
                                  for p in event.get("participants") or []
                                  if p.get("broadcaster_user_id") != self._channel_id])
            elif about.get("subscription_type") == SHARED[2]:
                self._set_shared(None)
        return None

    @classmethod
    def _message(cls, event):
        """What _read() gives, or None if it's from another channel (shared chat)."""
        message = cls._read(event)
        return None if message["from"] else message

    @staticmethod
    def _read(event):
        """id, text, user_id, user (the name as shown) and roles (a set of "broadcaster",
        "moderator", "vip", "subscriber", ...) and reward (its id, if this was typed with channel points), login (their name in small letters),
        emotes (how many), plain (the text without those) and months (that they're a sub; 0: not, or not known). And for showing it: color ("#rrggbb" or ""), badges ("set/version"),
        pieces ([{"type", "text"}], an emote also has "id" and "moves"), kind (text, channel_points_highlighted, …) and from (the name of
        the other channel, in a shared chat), reply (None, or the message it answers: {"id", "user", "text"}; then text and pieces are without
        the @name that Twitch puts in front)."""
        source = event.get("source_broadcaster_user_id")
        other = source and source != event["broadcaster_user_id"]
        badges = (event.get("source_badges") if other else event.get("badges")) or []
        roles = {b["set_id"] for b in badges}
        if "founder" in roles:
            roles.add("subscriber")
        if "lead_moderator" in roles:
            roles.add("moderator")
        # (Some chat add-ons put an invisible character at the end.)
        text = event["message"]["text"].replace("\U000e0000", "").strip()
        if text.startswith("\x01ACTION "):       # (/me)
            text = text[8:].rstrip("\x01").strip()
        pieces = event["message"].get("fragments") or []
        reply = event.get("reply") or None
        if reply:                               # (a reply starts with @their name: without it, "@name !show" is the command !show)
            for name in {reply.get("parent_user_name") or "", reply.get("parent_user_login") or ""} - {""}:
                if text.casefold().startswith("@" + name.casefold()):
                    text = text[len(name) + 1:].strip()
                    break
            if pieces and pieces[0].get("type") == "mention":
                pieces = [dict(piece) for piece in pieces[1:]]
                if pieces and pieces[0].get("type") == "text":
                    pieces[0]["text"] = (pieces[0].get("text") or "").lstrip()
                    if not pieces[0]["text"]:
                        pieces = pieces[1:]
            reply = {"id": reply.get("parent_message_id") or "", "user": reply.get("parent_user_name") or reply.get("parent_user_login") or "",
                     "text": (reply.get("parent_message_body") or "").replace("\U000e0000", "").strip()}
        return {"id": event["message_id"], "text": text, "user_id": event["chatter_user_id"],
                "login": event.get("chatter_user_login") or event["chatter_user_name"].casefold(),
                "emotes": sum(piece.get("type") == "emote" for piece in pieces),
                "plain": " ".join(piece.get("text") or "" for piece in pieces if piece.get("type") != "emote").strip() if pieces else text,
                "user": event["chatter_user_name"] or event["chatter_user_login"], "roles": roles,
                "months": next((int(b["info"]) for b in badges if b["set_id"] in ("subscriber", "founder") and str(b.get("info") or "").isdigit()), 0),
                "reward": event.get("channel_points_custom_reward_id") or "",
                "color": event.get("color") or "", "badges": [f"{b['set_id']}/{b.get('id', '')}" for b in badges],
                "pieces": [{"type": piece.get("type") or "text", "text": (piece.get("text") or "").replace("\U000e0000", ""),
                            **({"id": piece["emote"].get("id") or "", "moves": "animated" in (piece["emote"].get("format") or ())}
                               if piece.get("emote") else {})} for piece in pieces] or [{"type": "text", "text": text}],
                "kind": event.get("message_type") or "text",
                "from": (event.get("source_broadcaster_user_name") or event.get("source_broadcaster_user_login") or "another channel") if other else "",
                "reply": reply}

    # ------------------------------------------------------------ shared chat
    def _set_shared(self, names):
        if names is not None:
            names = sorted(set(names), key=str.lower)
        if names != self.shared:
            self.shared = names
            if not self._stop.is_set():
                self.events.put((self, "shared", names))

    def _ask_shared(self):
        """Ask Twitch if this chat is in a shared chat now."""
        self._shared_check = time.monotonic() + CHECK_SHARED
        try:
            found = self.account.api("GET", "shared_chat/session", {"broadcaster_id": self._channel_id})["data"]
            if not found:
                self._set_shared(None)
                return
            others = [p["broadcaster_id"] for p in found[0].get("participants") or []
                      if p.get("broadcaster_id") != self._channel_id]
            names = {}
            if others:
                users = self.account.api("GET", "users", [("id", i) for i in others[:100]])["data"]
                names = {u["id"]: u.get("display_name") or u.get("login") for u in users}
            self._set_shared([names.get(i, "?") for i in others])
        except (Offline, TwitchError, KeyError, IndexError, TypeError) as exc:
            self.events.put((self, "log", f"can't see if there's a shared chat: {exc}"))

    def _own_only(self, everywhere=None):
        """Send with the app's own login, to this chat only? "" = no (not in a shared chat, or no secret);
        otherwise "yes", or why it can't be done (then nothing is sent)."""
        if self.shared is None or not self.account.secret or (self.everywhere if everywhere is None else everywhere):
            return ""
        return "yes" if self.account.can_bot else "Log in again so Twitch can ask for the bot permission."

    def _send_own_only(self, method, path, query=None, body=None):
        """Send with the app's own login, to this chat only. Twitch's answer, or TwitchError / Offline."""
        try:
            return self.account.app_api(method, path, query, {**(body or {}), "for_source_only": True})
        except LoginNeeded:
            raise TwitchError(401, "the Client secret is missing") from None

    # ------------------------------------------------------------ sending
    def _announce(self, text, color, everywhere=None):
        """Returns False if that doesn't work: then it has to be sent as a normal message."""
        problem = ""
        own_only = self._own_only(everywhere)
        if own_only not in ("", "yes"):
            return False                        # (the normal message isn't sent either: see _send_all)
        if not self.account.can_announce:       # (without asking: Twitch would say that the login isn't right)
            problem = "Log in again to allow announcements."
        else:
            try:
                where = {"broadcaster_id": self._channel_id, "moderator_id": self.account.user_id}
                if own_only:
                    self._send_own_only("POST", "chat/announcements", where, {"message": text, "color": color})
                else:
                    self.account.api("POST", "chat/announcements", where, {"message": text, "color": color})
            except (TwitchError, LoginNeeded) as exc:
                problem = f"Twitch doesn't allow it. Is {self.account.name} a moderator of this channel?" \
                    if not isinstance(exc, TwitchError) or exc.status in (401, 403) else f"Twitch says: {exc}"
            except Exception as exc:
                problem = str(exc) or type(exc).__name__
        if not self._stop.is_set():
            self.events.put((self, "announced", problem))
        return not problem

    def _send_all(self):
        while not self._stop.is_set():
            if self._wants[0] and self._connected and self._channel_id and time.monotonic() > self._shared_check:
                self._ask_shared()
            try:
                text, reply_to, color, everywhere = self._outbox.get(timeout=0.5)
            except queue.Empty:
                continue
            if self._channel_id is None:
                continue
            if len(text) > LONGEST:
                text = text[:LONGEST - 1] + "…"
            if color and self._announce(text, color, everywhere):
                continue
            body = {"broadcaster_id": self._channel_id, "sender_id": self.account.user_id, "message": text}
            if reply_to:
                body["reply_parent_message_id"] = reply_to
            problem = None
            own_only = self._own_only(everywhere)
            if own_only not in ("", "yes"):
                self.events.put((self, "own_only", own_only))
                continue
            try:
                if own_only:
                    try:
                        sent = self._send_own_only("POST", "chat/messages", body=body)["data"][0]
                    except (TwitchError, Offline) as exc:
                        if not self._stop.is_set():
                            self.events.put((self, "own_only", f"Twitch says: {exc}" if isinstance(exc, TwitchError)
                                             else str(exc)))
                        continue
                else:
                    sent = self.account.api("POST", "chat/messages", body=body)["data"][0]
                if not sent.get("is_sent"):
                    problem = (sent.get("drop_reason") or {}).get("message") or "Twitch held it back"
            except LoginNeeded:
                self._status("login")
                self._stop.set()
                return
            except Exception as exc:
                problem = str(exc) or type(exc).__name__
            if problem and not self._stop.is_set():
                self.events.put((self, "problem", problem))
