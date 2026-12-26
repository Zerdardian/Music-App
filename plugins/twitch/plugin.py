"""Twitch plugin: answers commands in your Twitch chat.

    account.py  logging in, and asking Twitch's API things
    chat.py     the connection: reading and sending chat messages
    requests.py song requests: the rules, and who asked for what
    points.py   channel points: the rewards, and giving points back
    powerups.py Power-ups for Bits, for other plugins
    bitsong.py  a song request with Bits
    standard.py our own commands, for a plugin that has all commands in one list
    extras.py   rewards and commands of other plugins, such as Sound effects
    pictures.py the profile pictures of viewers who request songs
    logo.py     the Twitch logo, for requested songs in Up next
    search.py   finding the song a viewer means
    questions.py  questions such as "what song is this?", answered like !song
    block.py    the block with requests in the player's window
    window.py   the window: Requests, Connection, Commands, Questions and Channel points
"""

import queue
import time
import webbrowser
from tkinter import ttk
from collections import deque

from .account import ALERT_NEEDS, NEEDS, Account, LoginNeeded, Offline, TwitchError, WrongAccount
from .bitsong import BitSong
from .block import RequestsBlock
from .blocked import Blocked, about_song
from .chat import ALERTS, Chat
from .cleanup import Cleanup
from .extras import Extras
from .history import History
from .likes import Likes, count as like_count
from .played import Played
from .points import REWARDS, Points
from .questions import LONGEST as LONGEST_QUESTION, MOST as MOST_QUESTIONS, STANDARD, Questions, useful
from .requestdock import RequestDock
from .requests import Requests, named
from .texts import MOST_AT_ONCE, ON_ITS_OWN, TEXTS, Said, Texts, fill
from .viewers import SAME, Badges
from .window import PAGES, TwitchWindow

# The commands: id -> (standard name, what it does). Names and on/off can be changed.
PRIME_WAIT, PRIME_KEPT = 2500, 10    # ms that a sub waits for the notice in chat, and seconds that a notice waits for its sub
GIFT_WAIT, GIFT_MOST_WAIT = 2500, 6000  # ms that gifted subs wait for the notices of who got them (a big bundle: longer, at most this)
MOST_RECIPIENTS = 50                 # names kept of who got the subs of one gift
COMMANDS = {"song": ("!song", "Tells which song is playing"),
            "last": ("!last", "Tells which song played before this one"),
            "like": ("!like", "Likes the song that's playing (once for each viewer)"),
            "sr": ("!sr", "Requests a song:  !sr artist title, a link, or random"),
            "queue": ("!queue", "Tells which songs are up next"),
            "when": ("!when", "Tells viewers when their own song plays"),
            "wrongsong": ("!wrongsong", "Takes back the viewer's last request"),
            "skip": ("!skip", "Skips the song that's playing, or votes for it"),
            "requests": ("!requests", "For you and your mods: !requests on, or off")}
MODS = {"broadcaster", "moderator"}
PER_VIEWER = {"sr", "when", "wrongsong", "skip", "like"}     # for these, the waiting time counts for each viewer separately
QUEUE_SHOWN = 3          # songs in the answer to !queue
ANNOUNCE_AFTER = 4       # seconds a song has to play before chat hears about it
MOST_SENT = 480          # characters to compare with what comes back: Twitch cuts off a long message
CHECK_ROLE = 60          # seconds between checks whether announcements are allowed
HEARD = 10               # seconds a song has to play before it's the last song, if it's skipped
SKIP_AGAIN = 5           # seconds before !skip works again
DEFAULTS = {"client_id": "", "channel": "", "connect": True, "cooldown": 5, "commands": {},
            "requests": True,       # taking requests
            "auto_requests": False, # open requests when the stream starts, and close them when it ends
            "random_from": "",      # !sr random with nothing after it: "" (songs chat requested before) or a playlist
            "per_viewer": 2,        # waiting requests of one viewer; 0 = no limit
            "per_sub": SAME,        # for subscribers and VIPs, if that's more
            "per_vip": SAME,
            "sr_who": "all",        # who can use !sr, see viewers.WHO
            "points_who": "all",    # and who can request with channel points
            "repeat_after": 0,      # minutes before a song that was played can be requested again
            "pick": True,           # if more songs fit a request: take the best one (False: ask which one)
            "links": "music",       # links to YouTube and Spotify: "music" (only songs), "all" (any video) or "off"
            "tell_download": True,  # say in chat that the song from a link is being downloaded
            "longest": 8,           # minutes; 0 = no limit
            "skip_mods": 1,         # how many mods it takes to skip a song
            "skip_viewers": 1,      # and how many viewers; 0 = viewers can't skip
            "announce": "live",     # tell chat about each new song: "live" (only while streaming), "always" or "off"
            "shared_everywhere": False,     # during a shared chat: answers also in the other channels (else only in ours)
            "shared_commands": False,       # during a shared chat: viewers of the other channels can use the commands
            "questions": {},        # {"on", "own": the user's sentences, "without": the standard ones taken out}
            "texts": {},            # what the user changed in what's said in chat, see texts.py
            "send_as": "reply",     # how messages are sent: one of texts.WAYS
            "announce_color": "primary",
            "skipped": "keep",      # a song that was downloaded for a request and is skipped: see cleanup.ACTIONS
            "skipped_within": 60,   # only if it's skipped within this many seconds; 0 = always
            "blocked": [],          # what viewers can't request, see blocked.py
            "blocked_viewers": [],  # who can't request songs, see blocked.py
            "rewards": {},          # channel points, see points.py
            "extra_rewards": {},    # those of other plugins, see extras.py
            "extra_powerups": {},   # and their Power-ups, see powerups.py
            "bits_song": {},        # a song request with Bits, see bitsong.py
            "bits_owed": {},        # viewers who paid for one that didn't work out: their id -> how many
            "told_missing": [],     # which permissions the user heard about, see missing()
            "points_name": "",      # what they're called on this channel ("": channel points), for {points} in the texts
            "first": False}         # requests go before the user's own songs in Up next


class Twitch:
    """What stays while the plugin is on, also when its window is closed."""

    def __init__(self, api):
        self.api = api
        self.window = None
        self.account = Account(api.data_dir)
        self.settings = {**DEFAULTS, **api.load_settings({})}
        self.texts = Texts(self)
        self._said = deque(maxlen=60)           # what we sent: never answer ourselves
        self.announce_problem = ""              # why the last announcement was sent as a normal message
        self.role = None                        # of the account in the chat, see Chat.role(); None = not known yet
        self.role_problem = ""                  # why we couldn't find out
        self._tested = -1e9                     # when the user sent a test
        self._checking = None                   # the connection we're asking it for
        self._told_role = False
        self.second = Account(api.data_dir, "channel.dat", secret_from=self.account)    # the channel itself, if a bot does the chat
        self.chat = None
        self.second_chat = None                 # its connection, for channel points
        self.state, self.detail = "off", ""     # see chat.py; also "off" (not connected) and "asking" (a login)
        self.code = None                        # (code, link) while waiting for the approval
        self.login_error = ""
        self.allowing = False                   # waiting for more permissions, for the login we have
        self.shared = None                      # the other channels of a shared chat we're in; None: not in one
        self.shared_problem = ""                # why an answer wasn't sent during the shared chat
        self.secret_error = ""                  # Twitch doesn't accept the Client secret
        self._told_shared = False               # (the Windows notice about it: once for each shared chat)
        self.recent = deque(maxlen=50)          # (time, user, what they typed, the answer)
        self._login = 0                         # which login attempt counts
        self._subs, self._primes = [], {}       # subs that wait for a notice in chat, and notices: the viewer's id -> (when, is it Prime?)
        self._gifts, self._gift_notices = [], []        # gifted subs that wait for who got them, and notices: (when, the notice)
        self._skipped = -1e9                    # when a song was last skipped with !skip
        self._votes = {}                        # who wants to skip this song: viewer -> is it a mod?
        self._announced = None                  # the last song chat heard about
        self._now = self._last = None           # this song and the one before it, for !last: (song, who requested it)
        self._hardly_heard = None               # a song that was skipped right away
        api.on("song_started", self._song_started)
        api.on("song_skipped", self._song_skipped)
        self._answered = {}                     # (command id, viewer or "") -> when it was last answered
        self._questions = None                  # what to listen for, see questions.py
        self._events = queue.Queue()
        self.blocked = Blocked(self)
        self.history = History(self)
        self.likes = Likes(self)
        if hasattr(api, "add_rule_field"):          # (smart playlists: from player 1.19.1 on)
            api.add_rule_field("Requested on Twitch", self.history.requested)
            api.add_rule_field("Liked on Twitch", self.likes.liked)
        self.played = Played(self)
        self.badges = Badges(api)
        self.requests = Requests(self)
        self.cleanup = Cleanup(self)
        self.points = Points(self)
        self._points_on = self._bits_on = False # does the connection we have tell about channel points, and Bits?
        self.bit_song = BitSong(self)
        self._managed = False
        self._hosted = False                # our pages are in those of the plugin that manages the commands (see make_pages)
        self.extras = Extras(self)
        api.share("extras", self.extras)
        self._poll()
        self._tidy()
        self._watch_role()
        if self.account.ready and self.settings["connect"]:
            self.connect()

    # ------------------------------------------------------------ settings
    def change(self, **settings):
        self.settings.update(settings)
        self.api.save_settings(self.settings)

    def command(self, key):
        """(on, name) of a command."""
        saved = self.settings["commands"].get(key) or {}
        return saved.get("on", True), saved.get("name") or COMMANDS[key][0]

    def change_command(self, key, **values):
        self.change(commands={**self.settings["commands"],
                              key: {**(self.settings["commands"].get(key) or {}), **values}})
        if key == "sr":
            self.bit_song.look_again()

    def questions(self):
        """(on, the user's own sentences, the standard ones that are used)."""
        saved = self.settings["questions"]
        without = saved.get("without", [])
        return saved.get("on", True), saved.get("own", []), [text for text in STANDARD if text not in without]

    def change_questions(self, **values):
        self.change(questions={**self.settings["questions"], **values})
        self._questions = None

    def add_question(self, text):
        """Returns what's wrong with it, or ""."""
        text, own = " ".join(text.split())[:LONGEST_QUESTION], self.questions()[1]
        if not useful(text):
            return "Type a question first."
        if text.startswith("!"):
            return "That's a command. Those are on the Commands page."
        if len(own) >= MOST_QUESTIONS:
            return f"There can be {MOST_QUESTIONS} of your own."
        self.change_questions(own=[*own, text])
        return ""

    def remove_questions(self, texts):
        _on, own, standard = self.questions()
        self.change_questions(own=[text for text in own if text not in texts],
                              without=[text for text in STANDARD if text not in standard or text in texts])

    def is_question(self, text):
        """Does this chat message ask which song is playing?"""
        if self._questions is None:
            _on, own, standard = self.questions()
            self._questions = Questions([*own, *standard])
        return self._questions.asked(text, {self.settings["channel"].casefold(), self.account.name.casefold()} - {""})

    # ------------------------------------------------------------ connecting
    def own_account(self):
        """The login of the channel itself, for channel points."""
        channel = self.settings["channel"]
        return self.account if channel in ("", self.account.name) else self.second

    def own_ready(self):
        """Are we logged in with it?"""
        own = self.own_account()
        return own.ready and (own is self.account or own.name == self.settings["channel"])

    def use_secret(self, client_id, secret):
        """Check the Client secret with Twitch (in the background); if it's right, keep it and log in again, so
        Twitch can ask for the bot permission."""
        self.secret_error = ""
        self._login += 1
        attempt = self._login

        def done(_, error):
            if attempt != self._login:
                return
            if isinstance(error, Offline):
                self.secret_error = "Twitch can't be reached. Check your internet connection and try again."
            elif isinstance(error, TwitchError):
                self.secret_error = ("Twitch doesn't accept this secret. Copy it again with New Secret: Twitch shows "
                                     "it only once." if error.status in (400, 401, 403) else f"Twitch says: {error}")
            elif error is not None:
                self.secret_error = f"That didn't work: {error}"
            else:
                self.account.set_secret(secret)
                self.api.log("Client secret kept: answers stay in the own chat during a shared chat")
                self.log_in(client_id)
                return
            self._show()
        self.api.run_in_background(lambda: Account.app_login(client_id, secret), done)

    def remove_secret(self):
        self.account.set_secret("")
        self.secret_error = self.shared_problem = ""
        self.api.log("Client secret forgotten")
        self._show()

    def missing(self):
        """What Twitch still has to allow for what the user turned on: [(what, is it for the second login?)]."""
        own, found = self.own_account(), []
        second = own is self.second
        if self.own_ready():
            if self.points.wanted and not own.can_points:
                found.append(("channel points", second))
            if self.extras.powerups.wanted and not own.can_bits:
                found.append(("Power-ups with Bits", second))
            found += dict.fromkeys((NEEDS[scope], second) for scope in self.extras.needs() if not own.can(scope))
        if self.account.ready and self.announces and not self.account.can_announce:
            found.append(("announcements", False))
        if self.account.ready and self.account.secret and not self.account.can_bot:
            found.append(("answering in your own chat only", False))
        return found

    def allow(self, second=None):
        """Ask for what's missing, for a login we have: all of it at once, in the browser. The chat goes on meanwhile."""
        if second is None:
            second = any(is_second for _what, is_second in self.missing())
        self.log_in(self.settings["client_id"], second, more=(self.second if second else self.account).ready)

    def needs_changed(self):
        """Another plugin needs more permissions, or fewer."""
        if self.state == "connected":
            self._tell_missing()
        self._show()

    def asking_text(self):
        if not self.allowing:
            return ""
        code = f" It has to show this code: {self.code[0]}." if self.code else ""
        return f"Twitch is open in your browser: say yes there.{code}"

    def _tell_missing(self):
        """(Such as after an update. Once for each permission.)"""
        missing = [what for what, _second in self.missing()]
        new = [what for what in missing if what not in self.settings["told_missing"]]
        if missing != self.settings["told_missing"]:
            self.change(told_missing=missing)
        if new:
            self.api.notify("Twitch needs your permission", f"For {' and '.join(new)}. Open Twitch › Connection and click Allow: "
                                                            "you don't need your keys for it.")

    def log_in(self, client_id, second=False, more=False):
        """Get a code from Twitch and wait (in the background) until the user approved it.
        second: for the channel's own account, next to a bot that does the chat. more: see allow()."""
        self._login += 1
        attempt, account = self._login, self.second if second else self.account
        self.login_error, self.code, self.allowing = "", None, more
        if not second and not more:
            self.disconnect(show=False)
            self.change(client_id=client_id, connect=True)
            self.state = "asking"

        def work():
            return account.log_in(
                client_id, lambda code, link: self._events.put((attempt, "code", code, link)),
                lambda: attempt != self._login, self.settings["channel"] if second else account.name if more else "",
                announce=not second and (self.announces or more and account.can_announce),
                bits=account is self.own_account() and (account.can_bits or self.extras.powerups.wanted),
                more=[scope for scope in NEEDS if account is self.own_account() and (account.can(scope) or scope in self.extras.needs())])

        def done(approved, error):
            if attempt != self._login:
                return
            self.code, self.allowing = None, False
            if not second and not more:
                self.state = "off"
            if isinstance(error, WrongAccount):
                self.login_error = str(error)
            elif isinstance(error, Offline):
                self.login_error = "Twitch can't be reached. Check your internet connection and try again."
            elif isinstance(error, TwitchError) and ("public" in str(error).lower() or "secret" in str(error).lower()):
                self.login_error = str(error)
            elif isinstance(error, TwitchError) and "client" in str(error).lower():
                self.login_error = "Twitch doesn't know this Client ID. Check that you copied all of it."
            elif error is not None:
                self.login_error = f"Connecting didn't work: {error}"
            elif not approved:
                self.login_error = "The code wasn't approved, or it ran out. Try again."
            else:
                self.api.log("logged in")
                self.connect()
            self._show()
            self.extras.changed()
            if second and not more and self.window_alive() and not self.extras.powerups.asked:
                self.window.show_points()
        self.api.run_in_background(work, done)
        self._show()

    @property
    def announces(self):
        """Did the user choose announcements somewhere?"""
        return "announce" in (self.settings["send_as"], *(self.texts.way(key) for key in TEXTS))

    def check_role(self):
        """Find out in the background if the account may send announcements in this channel."""
        chat = self.chat
        if not self.announces or self.state != "connected" or not self.account.can_announce or self._checking is chat:
            return
        self._checking = chat

        def work():
            try:
                return chat.role(), ""
            except LoginNeeded:
                return None, "the Twitch login has ended."
            except (Offline, TwitchError) as exc:
                return None, str(exc)

        def done(found, error):
            if self._checking is chat:
                self._checking = None
            if chat is not self.chat:
                return                          # from a connection we've left
            role, self.role_problem = found if error is None else (None, str(error) or type(error).__name__)
            if role is not None:
                if role != self.role:
                    self.role, self.announce_problem = role, ""
                    self.api.log(f"announcements: {self.account.name} is {role or 'not a moderator'} in this channel")
                if role:
                    self._told_role = False
                elif not self._told_role:
                    self._told_role = True
                    if not self.window_alive():     # (that one shows it)
                        self.api.notify("Twitch announcements don't work",
                                        f"{self.account.name} isn't a moderator of your channel. They're sent as "
                                        "normal messages now.")
            if self.window_alive():
                self.window.refresh_messages()
        self.api.run_in_background(work, done)

    def _watch_role(self):
        self.check_role()                       # (somebody can become a moderator at any time, or stop being one)
        self.api.after(CHECK_ROLE * 1000, self._watch_role)

    def cancel_login(self):
        self._login += 1
        self.code, self.allowing = None, False
        if self.state == "asking":
            self.state = "off"
        self._show()

    def connect(self):
        self.disconnect(show=False, pause=False)
        self.role, self.role_problem, self.announce_problem = None, "", ""      # (can be another channel)
        self.shared, self.shared_problem, self._told_shared = None, "", False
        self._told_role = False
        self.state, self.detail = "connecting", ""
        own = self.own_account()
        points = self._points_on = self.points.wanted and self.own_ready() and own.can_points
        bits = self._bits_on = self.extras.powerups.wanted and self.own_ready() and own.can_bits
        alerts = self._alerts_on = self.alerts_possible()
        self.chat = Chat(self.account, self.settings["channel"], self._events,
                         points=points and own is self.account, bits=bits and own is self.account, alerts=alerts if own is self.account else ())
        self.chat.everywhere = self.settings["shared_everywhere"]
        self.chat.start()
        if (points or bits or alerts) and own is self.second:     # Twitch wants a connection for each account
            self.second_chat = Chat(own, "", self._events, chat=False, points=points, bits=bits, alerts=alerts)
            self.second_chat.start()
        self._show()

    def alerts_possible(self):
        """The kinds of alerts that other plugins want, and that Twitch allows."""
        if not self.own_ready():
            return ()
        own = self.own_account()
        return tuple(kind for kind in ALERTS if kind in self.extras.alerts_wanted() and all(own.can(scope) for scope in ALERT_NEEDS.get(kind, ())))

    def need_alerts(self):
        """Other alerts are wanted, or allowed now: connect again if that changes what we listen to."""
        if self.chat is not None and self.alerts_possible() != getattr(self, "_alerts_on", ()):
            self.connect()

    def need_points(self):
        """A reward or Power-up was turned on: connect again, now with channel points or Bits, if that's needed."""
        if self.chat is None or not self.own_ready():
            return
        own = self.own_account()
        if not self._points_on and self.points.wanted and own.can_points or \
                not self._bits_on and self.extras.powerups.wanted and own.can_bits:
            self.connect()

    @staticmethod
    def first_name(key):
        return COMMANDS[key][0]

    @staticmethod
    def per_viewer(key):
        """Is the wait of this command for each viewer separately?"""
        return key in PER_VIEWER

    def managed_changed(self):
        """Another plugin has all commands in its own list now, or not any more."""
        if self.extras.managed == self._managed:
            return
        self._managed = self.extras.managed
        self.api.hide_pages([PAGES.index(page) for page in ("Commands", "Channel points", "Power-ups (Bits)")] if self._managed else [])
        hosted = self._managed and bool(self.extras.manage("hosts_twitch", default=False))
        if hosted != self._hosted:
            self._hosted = hosted
            if self.window_alive():             # (they're in the pages of the other plugin, or in ours that go now)
                self.window.closed()
            self.window = None
            if hosted:
                self.api.add_settings(["Twitch"], self.make_moved, sidebar=True)
            else:
                self.api.add_settings(PAGES, self.make_pages, sidebar=True)
        self.extras.changed()
        if self.window_alive():
            self.window.refresh_managed()

    def texts_changed(self):
        if self.window_alive():
            self.window.refresh_texts()

    def open_settings(self, index):
        """One of our pages, where it is now."""
        if self._hosted:
            self.extras.manage("open_twitch_page", index)
        else:
            self.api.open_settings(index)

    def open_rules(self):
        self.open_settings(PAGES.index("Request rules"))

    def own_commands(self):
        return [self.command(key) for key in COMMANDS]

    def open_page(self, points=False):
        self.open_settings(PAGES.index("Connection" if self._managed else "Channel points") if points else TwitchWindow.first_page(self))

    def open_code(self):
        """Twitch's page for the code. (The code is in the link already.)"""
        if self.code and self.code[1].startswith("https://"):
            webbrowser.open(self.code[1])

    def open_connection(self):
        self.open_settings(PAGES.index("Connection"))

    def disconnect(self, show=True, pause=True):
        """pause: also pause the rewards (not if we connect again right away)."""
        if pause:
            self.points.pause()
            self.extras.powerups.pause()
        for chat in (self.chat, self.second_chat):
            if chat is not None:
                chat.stop()
        self.chat = self.second_chat = None
        self.shared, self.shared_problem = None, ""
        self.points.lost()
        self.extras.powerups.lost()
        self.state, self.detail, self.extras.live = "off", "", None
        if show:
            self._show()

    def log_out(self):
        pausing = [self.points.pause(), self.extras.powerups.pause()]     # (before its login is gone)
        accounts = [self.account, self.second]
        self.disconnect(show=False)

        def work():
            for thread in filter(None, pausing):
                thread.join()
            for revoke in [account.log_out() for account in accounts]:
                try:
                    revoke()
                except (Offline, TwitchError):
                    pass                        # it's forgotten here anyway
        # The logins are forgotten once the rewards are off the channel.
        self.state = "leaving"
        self._show()

        def done(_, error):
            self.state = "off"
            self._show()
        self.api.run_in_background(work, done)

    def _show(self):
        if self.window_alive():
            self.window.refresh()

    # ------------------------------------------------------------ what happens
    def _poll(self):
        while True:
            try:
                source, kind, *values = self._events.get_nowait()
            except queue.Empty:
                break
            if kind == "code":
                if source == self._login:
                    self.code = tuple(values)
                    self._show()
                    if self.allowing:
                        self.extras.changed()
                        self.open_code()
                    elif self.window_alive():
                        self.window.open_login_page()
            elif source is None or source not in (self.chat, self.second_chat):
                continue                 # from a connection we've left
            elif kind == "points_ready":
                self.points.connected()
            elif kind == "points_refused":
                self.points.refused(values[0])
            elif kind == "points":
                self.points.used(values[0])
            elif kind == "bits_ready":
                self.extras.powerups.connected()
            elif kind == "bits_refused":
                self.extras.powerups.refused(values[0])
            elif kind == "bits":
                self.extras.powerups.used(values[0])
            elif kind == "alert":
                self._alert(values[0])
            elif kind == "prime":
                self._prime_told(*values)
            elif kind == "gift_notice":
                self._gift_notice(*values)
            elif kind == "status" and source is self.second_chat:
                if values[0] in ("waiting", "login"):
                    self.points.lost()
                    self.extras.powerups.lost()
            elif kind == "status":
                self._new_status(*values)
            elif kind == "chat":
                self._chat_message(*values)
            elif kind == "seen":
                self.extras.seen(values[0], self._said_it(values[0]))
                if values[0].get("from") and values[0]["text"].startswith("!"):
                    # A viewer of another channel of a shared chat: an ordinary viewer here (their badges are of their own channel),
                    # and moderation never looks at it (see heard). If they may use that command: see shared_ok.
                    self._chat_message({**values[0], "roles": set(), "months": 0, "reward": "", "id": ""}, other=True)
            elif kind == "gone":
                self.extras.gone(values[0])
            elif kind == "announced":
                if values[0] and values[0] != self.announce_problem:
                    self.api.log(f"an announcement was sent as a normal message: {values[0]}")
                self.announce_problem = values[0]
                if values[0]:
                    self.check_role()
                if self.window_alive():
                    self.window.refresh_messages()
            elif kind == "stream":
                self.extras.is_live(values[0], told=True)
                self.stream_changed(values[0])
            elif kind == "log":
                self.api.log(values[0])
            elif kind == "shared":
                self._shared_changed(values[0])
            elif kind == "own_only":
                self._not_own_only(values[0])
            elif kind == "problem":
                self.api.log(f"a message wasn't sent: {values[0]}")
                self.note("", "", f"Not sent: {values[0]}")
                if self.window_alive() and time.monotonic() - self._tested < 10:
                    self.window.test_failed(values[0])
        self.api.after(100, self._poll)

    # ------------------------------------------------------------ is a sub with Prime?
    def _alert(self, about):
        """Only a notice in chat tells if a sub is with Prime, and it comes just before or after the alert: so wait for it, but not long."""
        if about["kind"] == "gift" and self.chat is not None and self.state == "connected":
            self._gifts.append(about)
            wait = GIFT_WAIT + min(GIFT_MOST_WAIT - GIFT_WAIT, about.get("number", 1) * 20)
            self.api.after(wait, lambda: self._gift_told(about))
            self._gift_maybe_done(about)
            return
        if about["kind"] != "sub" or about.get("gift"):
            self.extras.alert(about)
            return
        at, prime = self._primes.pop(about["user_id"], (-1e9, False))
        if time.monotonic() - at < PRIME_KEPT or self.chat is None or self.state != "connected":
            self.extras.alert({**about, "prime": prime if time.monotonic() - at < PRIME_KEPT else False})
            return
        self._subs.append(about)
        self.api.after(PRIME_WAIT, lambda: self._sub_told(about, False))

    def _sub_told(self, about, prime):
        waiting = [one for one in self._subs if one is not about]
        if len(waiting) < len(self._subs):
            self._subs = waiting
            self.extras.alert({**about, "prime": prime})

    # ------------------------------------------------------------ gifted subs: who got them?
    def _gift_notice(self, channel, notice):
        if channel != self.own_account().user_id:
            return
        now = time.monotonic()
        self._gift_notices = [one for one in self._gift_notices if now - one[0] < PRIME_KEPT][-1000:] + [(now, notice)]
        for about in list(self._gifts):
            self._gift_maybe_done(about)

    def _gift_found(self, about):
        """(how: "direct", "random" or "", who got them) as the notices tell so far."""
        giver = about.get("user_id") or ""
        mine = [one for _, one in self._gift_notices if one["giver"] == giver]
        whole = next((one for one in mine if "number" in one and one["number"] == about.get("number")), None)
        if whole is not None:           # (a gift to the chat: the notices of its subs have its id)
            got = [one["recipient"] for one in mine if "recipient" in one and one["community"] == whole["community"] and one["recipient"]]
            return ("random" if about.get("number", 1) == 1 else "", got)
        if about.get("number", 1) == 1:
            one = next((one for one in reversed(mine) if "recipient" in one and not one["community"]), None)
            if one is not None:
                return "direct", [one["recipient"]]
        return "", []

    def _gift_maybe_done(self, about):
        """Done as soon as it's known who got them all."""
        how, got = self._gift_found(about)
        if (how == "direct" or len(got) >= about.get("number", 1)) and got:
            self._gift_told(about)

    def _gift_told(self, about):
        if not any(one is about for one in self._gifts):     # (told already: it's the same gift, not one like it)
            return
        self._gifts = [one for one in self._gifts if one is not about]
        how, got = self._gift_found(about)
        found = {**about, "recipients": got[:MOST_RECIPIENTS]}
        if how:
            found["how"] = how
        if got and about.get("number", 1) == 1:
            found["recipient"] = got[0]
            found.setdefault("how", "random")
        self.extras.alert(found)

    def _prime_told(self, channel, viewer, prime):
        if channel != self.own_account().user_id:
            return
        about = next((one for one in self._subs if one["user_id"] == viewer), None)
        if about is not None:
            self._sub_told(about, prime)
        else:
            self._primes = {uid: one for uid, one in self._primes.items() if time.monotonic() - one[0] < PRIME_KEPT}
            self._primes[viewer] = (time.monotonic(), prime)

    def change_shared(self, name, on):
        """name: "everywhere" or "commands" (see the settings)."""
        self.change(**{"shared_" + name: bool(on)})
        if self.chat is not None:
            self.chat.everywhere = self.settings["shared_everywhere"]
        if self.window_alive():
            self.window.refresh_shared()

    def _shared_changed(self, names):
        self.shared = names
        if names is None:
            self.api.log("the shared chat ended")
            self.shared_problem, self._told_shared = "", False
        else:
            how = "answers stay in this chat" if self.account.secret else "Twitch shows the answers in every channel"
            self.api.log(f"in a shared chat with {', '.join(names) or 'other channels'}: {how}")
        if self.window_alive():
            self.window.refresh_shared()

    def _not_own_only(self, why):
        """An answer wasn't sent, as it couldn't go to this chat only."""
        self.api.log(f"an answer wasn't sent during the shared chat: {why}")
        self.note("", "", f"Not sent (shared chat): {why}")
        self.shared_problem = why
        if self.window_alive():
            self.window.refresh_shared()
        elif not self._told_shared:
            self._told_shared = True
            self.api.notify("Twitch answers aren't sent", "You're in a shared chat, and Twitch didn't allow the "
                            "player to answer in your own chat only. Open Twitch › Connection.")

    def _tidy(self):
        """The user can change Up next at any time: follow that."""
        self.requests.tidy()
        if self.window_alive():
            self.window.update_places()
        self.api.after(1000, self._tidy)

    def _song_skipped(self, song):
        """(This comes just before the next song starts.)"""
        self._hardly_heard = song["path"] if song["heard"] < HEARD else None

    def _song_started(self, song):
        self._votes.clear()
        before, skipped, self._hardly_heard = self._now, self._hardly_heard, None
        if before is not None and before[0]["path"] not in (song["path"], skipped):
            self._last = before
        self._now = song, ""
        self.api.after(0, self._who_requested)
        self.api.after(int(ANNOUNCE_AFTER * 1000), lambda: self._announce(song["path"]))

    def _who_requested(self):
        """(Not right when the song starts: then the requests don't know about it yet.)"""
        request = self.requests.current
        if request and request["path"] == self._now[0]["path"]:
            self._now = self._now[0], request["user"]

    def _announce(self, path):
        """Tell chat about a new song, unless it was skipped or paused already."""
        song, chat, when = self.api.current_song(), self.chat, self.settings["announce"]
        if song is None or song["path"] != path or not song["playing"] or path == self._announced \
                or when == "off" or self.state != "connected":
            return
        self._announced = path
        request = self.requests.current
        user = request["user"] if request and request["path"] == path else ""
        text = self.texts.say("new_song", song, requested=user and self.texts.part("new_song_requested", user=user))
        if when == "always":
            self.send(text)
            return

        def done(live, error):
            now = self.api.current_song()
            if live and chat is self.chat and now is not None and now["path"] == path:
                self.send(text)
        self.api.run_in_background(chat.is_live, done)

    def _new_status(self, state, text):
        if state == "connected":
            self.api.log("connected")
        elif state == "waiting":
            self.api.log(f"no connection: {text}")
        if state in ("waiting", "login", "error") and self.second_chat is None:
            self.points.lost()
            self.extras.powerups.lost()
        self.state, self.detail = state, text
        if state == "connected":
            self.check_role()
            self._tell_missing()
            self._check_live()
            self.extras.ask_live()
        self.extras.changed()
        if state in ("login", "error"):
            self.chat = None
            message = "Your login has ended. Connect again in the Twitch window." if state == "login" else text
            self.api.log(message)
            self.api.flash("Twitch: " + message)
            self.api.notify("Twitch isn't connected", message)
        self._show()

    def shared_ok(self, rule):
        """A command typed in another channel of a shared chat: may it be used? rule: what Stream helper says about it, or None."""
        return rule["may"] if rule is not None and "everywhere" in rule else self.settings["shared_commands"]

    def send(self, said, user="", reply_to=None, everywhere=None):
        """Say it in chat, the way that the user chose for this text. Returns what was said, or "".
        everywhere: during a shared chat, also in its other channels (True) or not (False); None: as chosen for all."""
        everywhere = getattr(said, "everywhere", None) if everywhere is None else everywhere
        way = getattr(said, "way", "") or self.texts.sent_as(getattr(said, "key", ""))
        text = fill(str(said), {"user": user or self.settings["channel"] or self.account.name})
        lines = [line for line in text.split("\n") if line.strip()]
        if not lines or way == "none" or self.chat is None:
            return ""
        if user and (way == "mention" or way == "reply" and not reply_to):
            lines[0] = f"@{user} {lines[0]}"
        for line in lines:
            self._said.append(line[:MOST_SENT])
            self.chat.send(line, reply_to if way == "reply" else None,
                           self.settings["announce_color"] if way == "announce" and self.role != "" else "", everywhere)
        return "  /  ".join(lines)

    def test(self, key, line):
        """Send an example of one of its texts (or of all, if it does that). Returns what was said ("": nothing)."""
        streamer = self.settings["channel"] or self.account.name
        lines = self.texts.lines(key)
        lines = lines[:MOST_AT_ONCE] if self.texts.sends_all(key) else [lines[min(line, len(lines) - 1)]]
        said = self.send(Said.made("\n".join(self.texts.example(key, text, streamer) for text in lines), key),
                         "" if key in ON_ITS_OWN else streamer)
        self._tested = time.monotonic()
        self.note("", "(a test)", said or "(nothing was said)")
        return said

    def note(self, user, typed, answer):
        self.recent.appendleft((time.strftime("%H:%M"), user, typed, answer))
        if self.window_alive():
            self.window.refresh_recent()

    def _command_named(self, word):
        """Which of our own commands this is, or None."""
        for key in COMMANDS:
            on, name = self.command(key)
            if on and word.casefold() == name.casefold():
                return key
        return None

    def _said_it(self, message):
        """Is this what the player said itself?"""
        return message["user_id"] == self.account.user_id and any(message["text"].endswith(said) for said in self._said)

    def _chat_message(self, message, other=False):
        """other: from another channel of a shared chat (it was seen already)."""
        if not other:
            self.badges.saw(message)
            self.extras.seen(message, self._said_it(message))
        typed = message["text"].split(None, 1)
        if not typed or message.get("reward") and message["reward"] in (self.points.reward(k)["id"] for k in self.points.keys()):
            return                              # (with channel points: see Points.used)
        if self._said_it(message):
            return                              # (a text can start with a command, or look like a question)
        if not other:
            self.extras.heard(message, bool(message["roles"] & MODS))
        if self.extras.silent:
            return
        typed[0] = self.extras.manage("main_word", typed[0].casefold(), default=typed[0])
        key = self._command_named(typed[0])
        if key is None:
            if self.extras.typed(typed[0], typed[1] if len(typed) > 1 else "", message, bool(message["roles"] & MODS)):
                return
            word = self.extras.keyword(message, bool(message["roles"] & MODS))
            if word:                            # (something that's said, instead of typing the command)
                typed, key = [word], self._command_named(word)
                if key is None:
                    self.extras.typed(word, "", message, bool(message["roles"] & MODS))
                    return
        if key is None:
            if other:
                return
            # A question only gets an answer while there's music: it could be about a game, for example.
            song = self.api.current_song()
            if song is None or not song["playing"] or not self.questions()[0] or not self.is_question(message["text"]):
                return
            key = "song"
        mod, rest = bool(message["roles"] & MODS), typed[1] if len(typed) > 1 else ""

        shared = []                             # (what Stream helper says about this command in a shared chat)

        def say(text, way="", everywhere=None):
            said = Said.made(text, "")
            said.way = way
            self.send(said, message["user"], message["id"], shared[0] if everywhere is None and shared else everywhere)
        about, name = self.extras.about_message(message, mod, say), self.command(key)[1]
        rule = self.extras.manage("rule", name.casefold(), about)
        if other and not self.shared_ok(rule):
            return
        if rule is not None and rule.get("everywhere") is not None:
            shared.append(rule["everywhere"])
        if not mod and (key == "requests" and rule is None or key == "skip" and not self.settings["skip_viewers"]):
            return
        if rule is not None and not rule["may"]:
            return
        # Mods and the streamer always get an answer; others not too soon after the last one.
        now = time.monotonic()
        wait, each = (rule["wait"], rule["each"]) if rule is not None else (self.settings["cooldown"], self.per_viewer(key))
        counts_for = (key, message["user_id"] if each else "")
        chooses = key == "sr" and len(typed) > 1 and self.requests.is_choice(typed[1], message["user_id"])
        if not mod and not chooses and now - self._answered.get(counts_for, -1e9) < wait:
            return
        if len(self._answered) > 500:
            self._answered.clear()
        self._answered[counts_for] = now

        def answer(text, ok=True):
            said = self.send(text, message["user"], message["id"], shared[0] if shared else None)
            self.note(message["user"], message["text"], said or "(nothing was said)")
            self.extras.did(key, name, rest, about, text)
        getattr(self, "do_" + key)(message, rest, answer)

    # ------------------------------------------------------------ commands
    def do_song(self, message, rest, answer):
        song = self.api.current_song()
        if song is None:
            answer(self.texts.say("nothing_playing"))
            return
        request = self.requests.current
        user = request["user"] if request and request["path"] == song["path"] else ""
        answer(self.texts.say("song_playing" if song["playing"] else "song_paused", song,
                              requested=user and self.texts.part("requested", user=user)))

    def do_last(self, message, rest, answer):
        # (If nothing is playing now, it's the song that just was.)
        song, user = (self._now if self.api.current_song() is None else self._last) or (None, "")
        song = song and (self.api.song(song["path"]) or song)       # (its title wasn't known yet if the player was starting)
        if not song or not song["title"]:
            answer(self.texts.say("no_last"))
            return
        answer(self.texts.say("last_song", song, requested=user and self.texts.part("requested", user=user)))

    def do_like(self, message, rest, answer):
        """The viewer likes the song that's playing. Not the user's own Favourites: chat can't change those."""
        song = self.api.current_song()
        if song is None:
            answer(self.texts.say("nothing_playing"))
            return
        new = self.likes.like(song["path"], message["user_id"],
                              message["user"], hidden=self.blocked.refuses_viewer(message["user_id"]))
        answer(self.texts.say("liked" if new else "liked_before", song,
                              likes=like_count(self.likes.count(song["path"]))))

    def do_when(self, message, rest, answer):
        answer(self.requests.when(message))

    def do_requests(self, message, rest, answer):
        """Without on or off, it only tells which of the two it is."""
        wanted = {"on": True, "open": True, "off": False, "close": False, "closed": False}.get(
            (rest.split() or [""])[0].casefold())
        if wanted is not None and wanted != self.settings["requests"]:
            self.take_requests(wanted)
            self.api.flash(f"{message['user']} {'opened' if wanted else 'closed'} song requests")
        answer(self.texts.say("requests_on", command=self.command("sr")[1]) if self.settings["requests"] else
               self.texts.say("requests_off"))

    def stream_changed(self, live):
        """The stream started (True) or ended: open or close requests, if the user wants that."""
        if not self.settings["auto_requests"]:
            return
        self.api.log(f"the stream {'started' if live else 'ended'}")
        if live != self.settings["requests"]:
            self.take_requests(live)
            self.api.flash(f"Song requests {'opened: the stream started' if live else 'closed: the stream ended'}")

    def _check_live(self):
        """Connected (again): the stream may have started or ended meanwhile, or before the player was opened."""
        chat = self.chat
        if not self.settings["auto_requests"] or chat is None:
            return

        def done(live, error):
            if error is None and chat is self.chat:
                self.stream_changed(live)
        self.api.run_in_background(chat.is_live, done)

    def take_requests(self, on):
        self.change(requests=on)
        self.points.sync()                      # its reward is paused while requests are closed
        self.bit_song.look_again()
        if self.window_alive():
            self.window.refresh_open()

    def do_sr(self, message, rest, answer):
        self.requests.ask(rest, *self.bit_song.use_owed(message, answer))

    def do_queue(self, message, rest, answer):
        waiting = self.api.up_next()
        if not waiting:
            on, name = self.command("sr")
            answer(self.texts.say("queue_empty", command=name) if on and self.settings["requests"] else
                   self.texts.say("queue_empty_closed"))
            return
        songs = [named(self.api.song(path)) for path in waiting[:QUEUE_SHOWN]]
        text = ", ".join(f"{i}. {s if len(s) <= 90 else s[:89] + '…'}" for i, s in enumerate(songs, 1))
        more = self.texts.part("queue_more", number=len(waiting) - QUEUE_SHOWN) if len(waiting) > QUEUE_SHOWN else ""
        # Their own songs further on:
        own = [str(i) for i, path in enumerate(waiting, 1) if i > QUEUE_SHOWN and any(
            r["path"] == path and r["user_id"] == message["user_id"] for r in self.requests.open)]
        yours = self.texts.part("queue_yours", numbers=" and ".join(own[:5])) if own else ""
        answer(self.texts.say("queue", songs=text, more=more, yours=yours))

    def do_wrongsong(self, message, rest, answer):
        answer(self.requests.take_back(message))

    def do_skip(self, message, rest, answer):
        song = self._to_skip(answer)
        if song is None:
            return
        who, mod = message["user_id"], bool(message["roles"] & MODS)
        again = who in self._votes
        self._votes[who] = mod
        mods, everyone = sum(self._votes.values()), len(self._votes)      # a mod is a viewer too
        need_mods, need_viewers = self.settings["skip_mods"], self.settings["skip_viewers"]
        if "broadcaster" not in message["roles"] and mods < need_mods \
                and not (need_viewers and everyone >= need_viewers):
            said = self.texts.say("votes_mods", song, votes=mods, needed=need_mods) if mod else \
                self.texts.say("votes", song, votes=everyone, needed=need_viewers)
            answer(Said.made(f"{self.texts.part('voted')} {said}", said.key) if again else said)
            return
        self.skip_now(answer)

    def _to_skip(self, answer):
        """The song that's playing, or None (and an answer) if it can't be skipped."""
        song = None
        if time.monotonic() - self._skipped < SKIP_AGAIN:     # two people with the same idea
            answer(self.texts.say("just_skipped"), False)
        else:
            song = self.api.current_song()
            held = self.api.shared("streamhelper", "held_song")      # (a song that welcomes raiders, say)
            if song is None:
                answer(self.texts.say("nothing_playing"), False)
            elif callable(held) and held() == song["path"]:
                answer(self.texts.say("held", song), False)
                song = None
        return song

    def skip_now(self, answer):
        song = self._to_skip(answer)
        if song is not None:
            self._skipped = time.monotonic()
            self._votes.clear()
            self.api.next_song()
            answer(self.texts.say("skipped", song))

    def skip_by_hand(self):
        """The button in the player: no waiting time, and nothing to say in chat."""
        if self.api.current_song() is not None:
            self._skipped = time.monotonic()
            self._votes.clear()
            self.api.next_song()

    def can_block(self):
        """The song that's playing, if it's a request."""
        song, request = self.api.current_song(), self.requests.current
        return song if song is not None and request is not None and request["path"] == song["path"] else None

    def skip_and_block(self):
        """The other button: nobody can request it again either."""
        song = self.can_block()
        if song is None:
            return
        rule = about_song(song)
        if self.requests.current.get("downloaded"):
            rule[3] = ""                        # (another link to it can have another album, or none)
        self.blocked.change([rule], True)
        self.skip_by_hand()
        self.api.flash(f"Skipped, and blocked for requests: “{song['title']}”")

    # ------------------------------------------------------------ the pages in Settings
    def open(self):
        self.open_settings(TwitchWindow.first_page(self))

    def window_alive(self):
        """Are our pages there? Those in another plugin's pages go when that plugin is turned off."""
        if self.window is not None and not self.window.alive():
            self.window = None
        return self.window is not None

    def make_pages(self, host):
        """Also for the plugin that manages the commands, with our pages among its own: host has frames (one for each of PAGES), win
        and show(index)."""
        if self.window_alive():
            self.window.closed()
        self.window = TwitchWindow(self, COMMANDS, host)
        return self.window

    def make_moved(self, host):
        """Our only page while our pages are in those of another plugin."""
        page, name = host.frames[0], "Stream helper"            # (the only plugin that manages the commands)
        ttk.Label(page, text=f"While {name} is on, all settings of Twitch are there: the connection, song requests and their messages.",
                  wraplength=560, justify="left").pack(anchor="w")
        ttk.Button(page, text=f"Open {name}", style="Accent.TButton", takefocus=0,
                   command=lambda: self.open_settings(TwitchWindow.first_page(self))).pack(anchor="w", pady=(14, 0))

    def close(self):
        self._login += 1
        self.disconnect(show=False)
        if self.window_alive():
            self.window.closed()


_plugin = None


def activate(api):
    global _plugin
    _plugin = Twitch(api)
    api.add_settings(PAGES, _plugin.make_pages, sidebar=True)
    connection = lambda: _plugin.open_settings(PAGES.index("Connection"))
    api.add_secret("login.dat", "Twitch login", connection)
    api.add_secret("channel.dat", "Twitch: your channel's login (with a bot)", connection)
    api.add_secret("secret.dat", "Twitch: the Client secret", connection)
    api.add_song_menu("Not for song requests", _plugin.blocked.menu)
    api.add_block("requests", "Song requests", lambda block: RequestsBlock(_plugin, block), place="side", height=200)
    dock = RequestDock(_plugin)              # the Song requests dock in OBS (requestdock.py)
    api.add_remote(dock.read, dock.act)


def deactivate(api):
    if _plugin is not None:
        _plugin.close()
