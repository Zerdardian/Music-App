"""Logging in to Twitch, keeping that login valid, and asking Twitch's API things.

The login works with a code (Twitch's "device code flow"): the user approves the code on
Twitch's own page, so the player never sees a password. What comes back is kept in
login.dat, encrypted by Windows for this Windows user.
"""

import ctypes
import http.client
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from ctypes import wintypes

LOGIN_URL = "https://id.twitch.tv/oauth2"
API_URL = "https://api.twitch.tv/helix"
POINTS = "channel:manage:redemptions"         # channel points
# Only asked for if the user wants announcements: sending them, and seeing where this account is a moderator.
ANNOUNCE = ("moderator:manage:announcements", "user:read:moderated_channels")
SCOPES = f"user:read:chat user:write:chat {POINTS}"      # read chat, and send messages
# Only asked for if the user wants Power-ups, for Bits.
BITS = "channel:manage:power_ups"
# Only asked for if another plugin needs them (see needs() in extras.py), and what the user reads about them.
CLIPS, FOLLOWERS, TITLE = "clips:edit", "moderator:read:followers", "channel:manage:broadcast"
SUBS, CHEERS, GOALS = "channel:read:subscriptions", "bits:read", "channel:read:goals"
SHOUTOUTS, AUTOMOD = "moderator:manage:shoutouts", "moderation:read"
# (for moderating, see moderation.py)
BANS, MESSAGES, WARNINGS = "moderator:manage:banned_users", "moderator:manage:chat_messages", "moderator:manage:warnings"
HELD, AUTOMOD_LEVEL = "moderator:manage:automod", "moderator:manage:automod_settings"
CHAT_MODES, SHIELD = "moderator:manage:chat_settings", "moderator:manage:shield_mode"
POLLS, PREDICTIONS = "channel:manage:polls", "channel:manage:predictions"        # (see polls.py)
ADS, SNOOZE = "channel:read:ads", "channel:manage:ads"
COMMERCIAL = "channel:edit:commercial"
SCHEDULE = "channel:manage:schedule"
HYPE = "channel:read:hype_train"
# What mods do in the chat (channel.moderate 2, see mod_of in chat.py): Twitch wants all of these (or their manage: ones).
SEEING_MODS = ("moderator:read:blocked_terms", "moderator:read:chat_settings", "moderator:read:unban_requests", "moderator:read:banned_users",
               "moderator:read:chat_messages", "moderator:read:warnings", "moderator:read:moderators", "moderator:read:vips")
MODERATING = (BANS, MESSAGES, WARNINGS, HELD, AUTOMOD_LEVEL, CHAT_MODES, SHIELD)
NEEDS = {CLIPS: "clips", FOLLOWERS: "seeing since when somebody follows you", TITLE: "changing your title and game",
         SUBS: "seeing your subs", CHEERS: "seeing Bits in chat", GOALS: "seeing your goals", SHOUTOUTS: "shoutouts",
         AUTOMOD: "asking AutoMod about a name", POLLS: "polls", PREDICTIONS: "predictions", ADS: "seeing when ads come", SNOOZE: "snoozing ads", COMMERCIAL: "running an ad", SCHEDULE: "changing your schedule", HYPE: "seeing hype trains",
         **dict.fromkeys(MODERATING, "moderating your chat"), **dict.fromkeys(SEEING_MODS, "seeing what your mods do")}
ALERT_NEEDS = {"follow": (FOLLOWERS,), "sub": (SUBS,), "sub_end": (SUBS,), "gift": (SUBS,), "bits": (CHEERS,), "goal": (GOALS,), "held": (HELD,), "hype": (HYPE,),
               "poll": (POLLS,), "prediction": (PREDICTIONS,), "moderate": SEEING_MODS}    # (see ALERTS in chat.py)
# Only asked for with a Client secret: answering in the own chat only, during a shared chat (with the app's own login).
BOT = ("user:bot", "channel:bot")


class Offline(Exception):
    """Twitch can't be reached (right now)."""


class LoginNeeded(Exception):
    """There's no login, or Twitch doesn't accept it any more."""


class WrongAccount(Exception):
    """The code was approved with another account than the one that's needed."""


class TwitchError(Exception):
    """Twitch said no."""

    def __init__(self, status, message):
        super().__init__(message or f"error {status}")
        self.status = status


def request(method, url, form=None, body=None, headers=None, timeout=15):
    data, headers = None, dict(headers or {})
    if form is not None:
        data = urllib.parse.urlencode(form).encode()
    elif body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data, headers, method=method),
                                    timeout=timeout) as r:
            raw = r.read()
    except urllib.error.HTTPError as exc:
        try:
            message = str(json.loads(exc.read()).get("message") or "")
        except (OSError, ValueError, AttributeError, http.client.HTTPException):
            message = ""
        if exc.code >= 500:
            raise Offline(f"Twitch has a problem (error {exc.code})") from None
        raise TwitchError(exc.code, message) from None
    except (OSError, http.client.HTTPException) as exc:     # URLError and timeouts are OSErrors
        raise Offline(str(getattr(exc, "reason", exc))) from None
    try:
        return json.loads(raw) if raw else {}
    except ValueError:
        raise Offline("Twitch sent an unreadable answer") from None


# ---------------------------------------------------------------- Windows encryption
class _Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]


def _crypt(function, data):
    buffer = ctypes.create_string_buffer(data, len(data))
    source, result = _Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))), _Blob()
    if not function(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)):    # 1 = no pop-ups
        raise OSError("Windows can't encrypt or decrypt the login")
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        free = ctypes.windll.kernel32.LocalFree
        free.argtypes = [ctypes.c_void_p]
        free(ctypes.cast(result.data, ctypes.c_void_p))


def encrypt(data):
    return _crypt(ctypes.windll.crypt32.CryptProtectData, data)


def decrypt(data):
    return _crypt(ctypes.windll.crypt32.CryptUnprotectData, data)


# ---------------------------------------------------------------- the account
class Account:
    """The logged-in account. Safe to use from several threads."""

    def __init__(self, data_dir, file="login.dat", secret_from=None):
        """secret_from: the account whose Client secret this one uses too (it's the same app)."""
        self._secret_from = secret_from
        self._path = os.path.join(data_dir, file)
        self._lock = threading.RLock()
        self._login = {}         # client_id, access, refresh, user_id, name, scopes (a list)
        # The Client secret of the user's app (only for the account that does the chat), and the app's own login.
        self._secret_path = os.path.join(data_dir, "secret.dat") if file == "login.dat" else None
        self._secret, self._app = "", ("", 0.0)
        try:
            with open(self._secret_path, "rb") as f:
                self._secret = decrypt(f.read()).decode()
        except (OSError, TypeError, ValueError, AttributeError):
            pass
        try:
            with open(self._path, "rb") as f:
                saved = json.loads(decrypt(f.read()))
            if all(isinstance(saved.get(k), str) for k in ("client_id", "access", "refresh", "user_id", "name")):
                self._login = saved
        except (OSError, ValueError, AttributeError):
            pass                 # not there, or made by another Windows user: log in again

    @property
    def ready(self):
        return bool(self._login)

    @property
    def name(self):
        return self._login.get("name", "")

    @property
    def user_id(self):
        return self._login.get("user_id", "")

    @property
    def client_id(self):
        return self._login.get("client_id", "")

    @property
    def can_points(self):
        return POINTS in self._login.get("scopes", ())

    @property
    def can_bits(self):
        return BITS in self._login.get("scopes", ())

    def can(self, scope):
        return scope in self._login.get("scopes", ())

    @property
    def can_announce(self):
        return set(ANNOUNCE) <= set(self._login.get("scopes", ()))

    @property
    def secret(self):
        return self._secret_from.secret if self._secret_from is not None else self._secret

    @property
    def can_bot(self):
        """May the app's own login send for this account (in its own chat only, during a shared chat)?"""
        return "user:bot" in self._login.get("scopes", ())

    def set_secret(self, secret):
        """Keep the Client secret (encrypted, like the login), or forget it with ""."""
        with self._lock:
            self._secret, self._app = secret, ("", 0.0)
            if not self._secret_path:
                return
            if not secret:
                try:
                    os.remove(self._secret_path)
                except OSError:
                    pass
                return
            os.makedirs(os.path.dirname(self._secret_path), exist_ok=True)
            with open(self._secret_path + ".tmp", "wb") as f:
                f.write(encrypt(secret.encode()))
            os.replace(self._secret_path + ".tmp", self._secret_path)

    @staticmethod
    def app_login(client_id, secret):
        """The app's own login: (access token, until when). TwitchError if Twitch doesn't accept the secret."""
        token = request("POST", LOGIN_URL + "/token", {
            "client_id": client_id, "client_secret": secret, "grant_type": "client_credentials"})
        return token["access_token"], time.monotonic() + max(60, token.get("expires_in", 3600) - 300)

    def app_api(self, method, path, query=None, body=None, timeout=15):
        """Like api(), but with the app's own login (needs the secret)."""
        url = f"{API_URL}/{path}" + (f"?{urllib.parse.urlencode(query)}" if query else "")
        for attempt in (1, 2):
            with self._lock:
                if not self.secret or not self._login:
                    raise LoginNeeded()
                access, until = self._app
                if not access or time.monotonic() > until:
                    self._app = self.app_login(self._login["client_id"], self.secret)
                    access = self._app[0]
                client_id = self._login["client_id"]
            try:
                return request(method, url, body=body, timeout=timeout, headers={
                    "Authorization": f"Bearer {access}", "Client-Id": client_id})
            except TwitchError as exc:
                if exc.status != 401 or attempt == 2:
                    raise
                with self._lock:
                    self._app = ("", 0.0)

    def _keep(self, login):
        self._login = login
        os.makedirs(os.path.dirname(self._path), exist_ok=True)
        with open(self._path + ".tmp", "wb") as f:
            f.write(encrypt(json.dumps(login).encode()))
        os.replace(self._path + ".tmp", self._path)

    def _drop(self):
        self._login = {}
        try:
            os.remove(self._path)
        except OSError:
            pass

    def log_in(self, client_id, show_code, cancelled, must_be="", announce=False, bits=False, more=()):
        """Ask for a code, show_code(code, link), and wait until it's approved. True if it
        was; False when cancelled() or when the code ran out. must_be: the only account that's fine.
        announce: also ask if it may send announcements; bits: and if it may make Power-ups; more: of NEEDS."""
        scopes = " ".join((SCOPES, *(ANNOUNCE if announce else ()), *((BITS,) if bits else ()), *more, *(BOT if self.secret else ())))
        secret = {"client_secret": self.secret} if self.secret else {}
        code = request("POST", LOGIN_URL + "/device", {"client_id": client_id, "scopes": scopes})
        show_code(code["user_code"], code["verification_uri"])
        wait, end = max(1, code.get("interval", 5)), time.monotonic() + code.get("expires_in", 1800)
        while True:
            pause = time.monotonic() + wait
            while time.monotonic() < pause:
                if cancelled():
                    return False
                time.sleep(0.1)
            if time.monotonic() > end:
                return False
            try:
                token = request("POST", LOGIN_URL + "/token", {
                    "client_id": client_id, "scopes": scopes, "device_code": code["device_code"],
                    "grant_type": "urn:ietf:params:oauth:grant-type:device_code", **secret})
                break
            except Offline:
                continue
            except TwitchError as exc:
                reason = str(exc).lower().replace("_", " ")
                if "pending" in reason:
                    continue
                if "slow down" in reason:
                    wait += 5
                    continue
                if "invalid device code" in reason:      # refused or run out
                    return False
                if "secret" in reason:
                    raise TwitchError(exc.status, self._secret_problem()) from None
                raise
        # Renewing it once right away shows whether that will work later on.
        try:
            token = self._renewed(client_id, token["refresh_token"], self.secret)
        except TwitchError as exc:
            if "secret" in str(exc).lower():
                raise TwitchError(exc.status, self._secret_problem()) from None
            raise
        who = request("GET", LOGIN_URL + "/validate", headers={"Authorization": f"OAuth {token['access_token']}"})
        if cancelled():
            return False
        if must_be and who["login"] != must_be:
            raise WrongAccount(f"You approved it as {who['login']}, but it has to be {must_be}. Try again.")
        with self._lock:
            self._keep({"client_id": client_id, "access": token["access_token"], "refresh": token["refresh_token"],
                        "user_id": who["user_id"], "name": who["login"], "scopes": who.get("scopes") or []})
        return True

    def _secret_problem(self):
        if self.secret:
            return "Twitch doesn't accept the Client secret. Copy it again with New Secret on Twitch's developer site."
        return ("Your app on Twitch is Confidential: fill in its Client secret as well, or set its Client Type to "
                "Public on Twitch's developer site, and connect again.")

    @staticmethod
    def _renewed(client_id, refresh_token, secret=""):
        return request("POST", LOGIN_URL + "/token", {
            "client_id": client_id, "grant_type": "refresh_token", "refresh_token": refresh_token,
            **({"client_secret": secret} if secret else {})})

    def _renew(self, old):
        """A new access token in place of `old` (they last about 4 hours)."""
        with self._lock:
            if not self._login:
                raise LoginNeeded()
            if self._login["access"] != old:
                return               # another thread just did it
            try:
                token = self._renewed(self._login["client_id"], self._login["refresh"], self.secret)
            except TwitchError as exc:
                if exc.status in (400, 401):
                    self._drop()
                    raise LoginNeeded() from None
                raise
            # Each refresh token works only once, so save the new one right away.
            self._keep({**self._login, "access": token["access_token"], "refresh": token["refresh_token"]})

    def _with_token(self, ask):
        for attempt in (1, 2):
            with self._lock:
                access = self._login.get("access")
            if not access:
                raise LoginNeeded()
            try:
                return ask(access)
            except TwitchError as exc:
                if exc.status != 401:
                    raise
                if attempt == 2:
                    raise LoginNeeded() from None
                self._renew(access)

    def check(self):
        """Twitch wants the login checked when the app starts and every hour after."""
        who = self._with_token(lambda access: request(
            "GET", LOGIN_URL + "/validate", headers={"Authorization": f"OAuth {access}"}))
        with self._lock:
            # The account can be renamed, and older logins don't have the permissions listed.
            now = {"name": who.get("login") or self._login.get("name"), "scopes": who.get("scopes") or []}
            if self._login and {**self._login, **now} != self._login:
                self._keep({**self._login, **now})

    def api(self, method, path, query=None, body=None, timeout=15):
        url = f"{API_URL}/{path}" + (f"?{urllib.parse.urlencode(query)}" if query else "")
        return self._with_token(lambda access: request(method, url, body=body, timeout=timeout, headers={
            "Authorization": f"Bearer {access}", "Client-Id": self.client_id}))

    def log_out(self):
        """Forget the login here right away. Returns a function that also ends it at Twitch
        (slow, so for a background thread)."""
        with self._lock:
            login = dict(self._login)
            self._drop()
            self.set_secret("")         # (it belongs to the app of that login)

        def revoke():
            if login:
                request("POST", LOGIN_URL + "/revoke", {"client_id": login["client_id"], "token": login["access"]})
        return revoke
