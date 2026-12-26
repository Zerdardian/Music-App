"""Rewards and commands of other plugins, such as a reward that plays a sound.

Twitch lets one app have one login, so other plugins don't connect themselves: they're a guest here. This plugin puts
their rewards on the channel, tells them when one is used or a command is typed, and gives points back.

A plugin gets this object with api.shared("twitch", "extras") (None while this plugin is off; a new one after it was
turned on again) and calls join(its id, guest). The guest has:
    rewards()                   {key: {"on", "title", "cost", "prompt", "cooldown" (seconds, 0: none), "most" (times per
                                stream, 0: no limit), "color" ("#rrggbb"), "closed" (paused now), "changed" (the user changed
                                it: put that on Twitch)}}; one that isn't in it any more is taken off the channel
    reward_synced(key, values)  it's on Twitch now. values: what's different there (title, cost, prompt, cooldown, most),
                                as the streamer can change it on Twitch too
                                Optional: "asks" (do viewers type something with it?) and "waits": it stays open on Twitch until
                                finish() is called, also if the player closes meanwhile. Keep use["id"] for that. (A use comes
                                by again after the player started, with "late")
    reward_used(key, use)       use: {"id", "user", "user_id", "blocked", "typed", "late", "answer"}; call answer(text, ok) once, also if it takes
                                a while. ok: False gives the points back; text can be ""
    commands()                  the words it listens to, such as "!coin"
    command_typed(word, rest, message)  message: {"user", "user_id", "roles", "mod", "blocked", "answer"}; answer(text) is
                                optional
    powerups()                  (optional) the same as rewards(), for Power-ups: with "bits" instead of "cost", and "asks" instead
                                of "prompt": what viewers have to type with it, "" for nothing ("asked": it can have had that before)
    powerup_synced(key, values) and powerup_used(key, use)     use: {"user", "user_id", "bits", "title", "typed", "answer"};
                                answer(text) says something in chat. Twitch can't give Bits back: always do something with it
    powerups_linked()           (optional) the ids of Power-ups that the streamer made on Twitch (see others_bits()) that it
                                wants to hear about, with linked_used(id, use)
    heard(message)              (optional) somebody said something in chat, also if it's a command: {"user", "user_id", "roles",
                                "mod", "blocked", "text", "id", "login", "emotes" (how many), "plain" (the text without those)}. Not
                                what this plugin said itself
    seen(message, ours)         (optional) every message in chat, to show it: also what this plugin said itself (ours), announcements, what was typed
                                with a reward, and from other channels in a shared chat ("from"). See _read() in chat.py for what's in it
    gone(what)                  (optional) messages were taken away: {"id"}, {"user_id"} (all of somebody), or {} (the whole chat)
    manages                     (optional) True: it has all commands in its own list, ours too, so our page Commands is hidden. Then it also
                                has these. A word is the name of a command, such as "!sr"; message as for command_typed:
        paused                  no command does anything now
        main_word(word)         the command that another name is for, or the same word
        rule(word, message)     None: as always, or {"may" (can they use it?), "wait" (seconds), "each" (is the wait for each
                                viewer?)}. Other guests get this in message["rule"]
        keyword(message)        (optional) somebody said something that's no command (message also has "text"). Returns the command that
                                it's for, or "": then it's as if they typed that, with nothing after it
        worked(word, rest, message, values)     it did what it does, so more can happen. values: what the answer had in it, such as
                                {"song", "album"}. Other guests call message["worked"](values) for this
                                All rewards are in its list too, so our pages about those are hidden as well:
        reward_worked(owner, key, use, values)  a reward of ours, or of another guest, did what it does. key is the one of
                                standard_rewards(). Other guests call reward_worked() of this object for this
    needs()                     (optional) which permissions it needs: some of NEEDS in account.py, for `channel` (see channel.py)
    alerts()                    (optional) the kinds of alerts that it wants to hear about: of ALERTS in chat.py (follow, sub, gift,
                                raid, bits, goal, and held: AutoMod held a message). Call alerts_changed() when that's different. Twitch has to allow some first: put
                                those of ALERT_NEEDS in needs() too
    alert(about)                (optional) one happened: see alert_of() in chat.py
    status_changed()            the status, or whether the channel is live, can be different now
Everything happens on the app's thread. Call sync(id, changed) when rewards() gives something else, and sync_bits(id, changed) for
powerups() and powerups_linked(). stream is what's known about the stream, and about(name, done) tells about another channel.
standard(), change_standard() and what comes after them are for the plugin that manages the commands. Another plugin with commands can
share an object with the same standard() and change_standard(), as Sound effects does.
"""

import re
import time
import traceback

from .account import NEEDS
from .bitsong import OWNER, STANDARD
from .channel import Channel
from .points import REWARDS as OURS
from .powerups import PowerUps
from .standard import DOES, REWARDS, RULES, SAME_AS, TEXTS_OF, WORKED
from .texts import FIELDS, TEXTS, WAYS, Said
from .viewers import WHO

KEPT = ("on", "title", "cost")          # what we keep of a reward of a plugin that isn't there
CHECK_LIVE = 120                        # seconds between asking Twitch if the channel is live, while a guest wants to know
LOGIN = re.compile(r"[a-z0-9_]{1,25}")
JUST_LIVE = 300                         # seconds after the start that Twitch can still say it isn't


class Extras:
    def __init__(self, plugin):
        self.plugin, self.api = plugin, plugin.api
        self.guests = {OWNER: plugin.bit_song}      # plugin id -> guest
        self.problems = {}              # "plugin:key" -> why that reward isn't on Twitch
        self.pictures = {}              # "plugin:key" (or "song", "skip") -> its picture on Twitch, see picture()
        self.live = None                # is the channel live? None: not known
        self.stream = {"game": "", "began": 0.0}        # what it's about, and since when it's live (time.time(), 0: it isn't)
        self._went_live = -1e9
        self.powerups = PowerUps(plugin, self)
        self.channel = Channel(plugin)  # clips, the title, the game, about viewers, and moderating
        self._look()

    # ------------------------------------------------------------ for the other plugins
    def join(self, owner, guest):
        self.guests[owner] = guest
        self.plugin.points.look_back(owner)
        self.plugin.points.sync()
        self.powerups.sync()
        self._tell(owner)
        self.plugin.managed_changed()
        if hasattr(guest, "needs"):
            self.plugin.needs_changed()
        if hasattr(guest, "alerts"):
            self.plugin.need_alerts()

    def leave(self, owner):
        """It's turned off: its rewards are paused, until it's back."""
        if self.guests.pop(owner, None) is not None:
            self.plugin.need_alerts()
            self.plugin.points.sync()
            self.powerups.sync()
            self.plugin.managed_changed()

    def sync(self, owner, changed=()):
        """rewards() gives something else. changed: the keys of those that the user changed."""
        self.plugin.points.sync({f"{owner}:{key}" for key in changed})

    def sync_bits(self, owner, changed=()):
        self.powerups.sync({f"{owner}:{key}" for key in changed})

    def picture(self, full):
        """A reward's picture on Twitch: {"image" (a link to its own, 56 × 56; "" if it has none), "standard" (Twitch's
        own, on "color"), "color" ("#rrggbb")}, or None while that isn't known (or for a Power-up: those have no picture). full:
        "plugin:key", or "song" / "skip" for this plugin's own. Twitch doesn't let an app send a picture: see rewards_page()."""
        found = self.pictures.get(full)
        return dict(found) if found else None

    def rewards_page(self):
        """Where the streamer changes the pictures of their rewards, on Twitch's website."""
        own = self.plugin.own_account()
        name = own.name if own.ready else self.plugin.settings["channel"]
        return f"https://dashboard.twitch.tv/u/{name}/viewer-rewards/channel-points/rewards" if name else \
            "https://dashboard.twitch.tv/viewer-rewards/channel-points/rewards"

    def look_again(self):
        """Ask Twitch again how the rewards are (their pictures too)."""
        self.plugin.points.sync()

    def bits_status(self):
        return self.powerups.status()

    def bits_problem(self, owner, key):
        return self.powerups.problems.get(f"{owner}:{key}", "")

    def bits_names(self, owner):
        """The names of the other Power-ups on the channel."""
        return {one["title"].casefold() for one in self.powerups.others} | {
            one["title"].casefold() for key, one in self.powerups.all().items() if key.partition(":")[0] != owner}

    def others_bits(self):
        """Those that the streamer made on Twitch: [{"id", "title", "bits", "on"}]."""
        return self.powerups.others

    def log_in_bits(self):
        """Ask Twitch for the permission for Power-ups, in the browser."""
        self.powerups.log_in()

    def allow(self):
        """The same for channel points."""
        self.plugin.allow(self.plugin.own_account() is self.plugin.second)

    def needs(self):
        """The permissions that the guests need."""
        wanted = {scope for owner in list(self.guests) if hasattr(self.guests[owner], "needs") for scope in self.call(owner, "needs", default=())}
        return [scope for scope in NEEDS if scope in wanted]

    def needs_changed(self):
        self.plugin.needs_changed()
        self.plugin.need_alerts()

    hype_trains = True          # (alert() tells about hype trains: see hype_of() in chat.py)
    mods_seen = True            # (alert() tells what mods do in the chat: see mod_of() in chat.py)
    sub_ends = True             # (alert() tells when a sub ends: "sub_end", see alert_of() in chat.py)

    def alerts_wanted(self):
        return {kind for owner in list(self.guests) if hasattr(self.guests[owner], "alerts") for kind in self.call(owner, "alerts", default=())}

    def alerts_changed(self):
        self.plugin.need_alerts()

    def alert(self, about):
        for owner in list(self.guests):
            if hasattr(self.guests[owner], "alert"):
                self.call(owner, "alert", dict(about))

    # ------------------------------------------------------------ for Stream helper: a shared chat, and the song in chat
    @property
    def shared(self):
        """The other channels of the shared chat we're in, or None."""
        return self.plugin.shared

    def shared_rule(self, name):
        """"everywhere": answers go to every channel of a shared chat; "commands": viewers of the others can use the commands."""
        return self.plugin.settings["shared_" + name]

    def change_shared_rule(self, name, on):
        self.plugin.change_shared(name, on)

    @property
    def announce(self):
        """Tell chat about each new song: "live", "always" or "off"."""
        return self.plugin.settings["announce"]

    def change_announce(self, how):
        self.plugin.change(announce=how)
        if self.plugin.window is not None:
            self.plugin.window.refresh()

    def can(self, scope):
        return self.plugin.own_ready() and self.plugin.own_account().can(scope)

    def missing(self):
        """What Twitch still has to allow for needs(): [text]. allowing: the text while it waits for that, or ""."""
        return list(dict.fromkeys(NEEDS[scope] for scope in self.needs() if not self.can(scope))) if self.plugin.account.ready else []

    @property
    def allowing(self):
        return self.plugin.asking_text()

    def ask_permission(self):
        """Ask for what's missing, in the browser."""
        plugin = self.plugin
        if plugin.allowing:
            plugin.open_code()
        elif plugin.own_ready():
            plugin.allow(plugin.own_account() is plugin.second)
        else:
            plugin.open_connection()

    def say(self, text, user, way="message", everywhere=None, reply_to=None):
        """way: "message", "mention" (@user before it) or "announce" (an ordinary message if that isn't allowed). Returns what was said.
        everywhere: during a shared chat, also in its other channels (True) or not (False); None: as the user chose.
        reply_to: the id of a message: it's a reply to that one (1.10.2)."""
        said = Said.made(text, "")
        said.way = "reply" if reply_to else way
        return self.plugin.send(said, user, reply_to, everywhere=everywhere)

    def type(self, text, reply_to="", announce=False):
        """Say what the user typed, so a command in it works too. reply_to: the id of a message. Returns False if that can't now."""
        chat, text = self.plugin.chat, " ".join(text.split())
        if chat is None or not self.connected() or not text:
            return False
        chat.send(text, reply_to or None, self.plugin.settings["announce_color"] if announce else "")
        return True

    @property
    def channel_id(self):
        """Twitch's id of the channel, or "" (not known yet)."""
        return str(getattr(self.plugin.chat, "_channel_id", None) or "")

    def reward_key(self, owner, twitch_id):
        """The key of the reward of this plugin with that id on Twitch, or ""."""
        return next((full.partition(":")[2] for full, kept in self._kept().items()
                     if full.startswith(owner + ":") and kept.get("id") == twitch_id), "") if twitch_id else ""

    def about(self, name, done):
        """Ask Twitch about another channel: done({"name", "link", "game"}), or done(None)."""
        chat, login = self.plugin.chat, name.strip().lstrip("@").lower()
        if chat is None or not LOGIN.fullmatch(login):
            self.api.after(0, lambda: done(None))
            return
        self.api.run_in_background(lambda: chat.about(login), lambda about, error: done(None if error is not None else about))

    def status(self):
        """(what's needed, text) for channel points, as on our own page: "connect", "permission", "own" or ""."""
        need, text = self.plugin.points.status(core=False)
        return need, text

    def problem(self, owner, key):
        return self.problems.get(f"{owner}:{key}", "")

    def connected(self):
        """Can it read the chat?"""
        return self.plugin.state == "connected"

    @property
    def streamer(self):
        """The name of the channel."""
        return self.plugin.settings["channel"] or self.plugin.account.name

    def points_name(self):
        return self.plugin.settings["points_name"]

    def taken(self, word):
        """Is this one of our own commands?"""
        commands = self.plugin.own_commands()
        return word.casefold() in (name.casefold() for on, name in commands if on)

    def taken_by(self, word, owner):
        """Which other plugin listens to this command: "twitch", its id, or ""."""
        if self.taken(word):
            return "twitch"
        return next((other for other in list(self.guests) if other != owner and word.casefold() in
                     (str(c).casefold() for c in self.call(other, "commands", default=()))), "")

    # ------------------------------------------------------------ for the plugin that manages the commands
    @property
    def manager(self):
        """The id of the plugin with all commands, or ""."""
        return next((owner for owner, guest in self.guests.items() if getattr(guest, "manages", False)), "")

    @property
    def managed(self):
        return bool(self.manager)

    def make_pages(self, host):
        """For the plugin that manages the commands, if it has hosts_twitch(): our pages, made among its own (see Twitch.make_pages).
        Returns them, with shown(index) and closed()."""
        return self.plugin.make_pages(host)

    def manage(self, name, *args, default=None):
        return self.call(self.manager, name, *args, default=default) if self.manager else default

    @property
    def silent(self):
        """Does no command do anything now?"""
        return bool(self.manager and getattr(self.guests[self.manager], "paused", False))

    def standard(self):
        """Our own commands: [{"key", "name", "first" (its standard name), "on", "about", "title", "who" (of WHO of that plugin: all or
        mods), "wait", "each"}]. whos: {value: text}, if change_standard() takes who. more: (a title, a text, a button, what that does)."""
        found = []
        for key, (about, title) in DOES.items():
            on, name = self.plugin.command(key)
            one = {"key": key, "name": name, "first": self.plugin.first_name(key), "on": on, "about": about, "title": title,
                   "who": "mods" if key == "requests" else "all", "wait": self.plugin.settings["cooldown"], "each": self.plugin.per_viewer(key)}
            if key == "sr":
                one.update(who=self.plugin.settings["sr_who"], whos=WHO)
            if key in RULES:
                one["more"] = ("RULES", RULES[key], "Request rules…", self.plugin.open_rules)
            found.append(one)
        return found

    def change_standard(self, key, **values):
        """on, name and (for !sr) who."""
        if "who" in values:
            self.plugin.change(sr_who=values.pop("who"))
        if values:
            self.plugin.change_command(key, **values)

    def text_groups(self, key):
        """The texts of a command: [(the name of the group, [(id, when it's said)])]."""
        return [(name, [(text, TEXTS[text].when) for text in them]) for name, them in TEXTS_OF[key]]

    def text(self, tid):
        """{"text" (more of them: each on a line of its own), "standard", "way" ("": as the rest), "all" (send all lines?), "part" (it's a
        part of others, so it isn't sent by itself)}"""
        texts = self.plugin.texts
        return {"text": texts.text(tid), "standard": TEXTS[tid].standard, "way": texts.way(tid), "all": texts.sends_all(tid),
                "part": TEXTS[tid].part}

    def change_text(self, tid, text, way, sends_all):
        self.plugin.texts.change(tid, text, way, sends_all)
        self.plugin.texts_changed()

    def text_words(self, tid):
        return [(name, FIELDS[name]) for name in TEXTS[tid].fields]

    @property
    def ways(self):
        return WAYS

    def example(self, tid, line, way="", user="Ann"):
        """What that text looks like in chat."""
        way = way or self.plugin.texts.sent_as(tid)
        return ("@Ann " if way == "mention" and not TEXTS[tid].part else "") + self.plugin.texts.example(tid, line, user)

    def test_text(self, tid, line, way=""):
        """Say an example in the real chat. Returns what was said, or ""."""
        said = Said.made(self.plugin.texts.example(tid, line, self.streamer), tid)
        said.way = way
        return self.plugin.send(said, self.streamer)

    def reward_names(self, owner, key=""):
        """The names of the other rewards that the player makes: Twitch wants them all to be different."""
        points = self.plugin.points
        return {points.reward(k)["title"].casefold() for k in points.keys() if k != f"{owner}:{key}"
                and k.partition(":")[0] != owner}

    def open_settings(self, points=False):
        self.plugin.open_page(points)

    # ------------------------------------------------------------ the rewards, for the plugin that manages them
    def standard_rewards(self):
        """Our own: [{"key", "name", "on", "price", "bits" (is it for Bits?), "cooldown", "most", "prompt", "about", "title", "problem",
        "same" (the command that has their other texts)}]. who, whos and more: as in standard()."""
        found = []
        for key, (about, title) in REWARDS.items():
            bits = key == "reward:bits"
            now = self.plugin.bit_song.now if bits else self.plugin.points.reward(key.partition(":")[2])
            one = {"key": key, "name": now["title"], "on": now["on"], "price": now["bits" if bits else "cost"], "bits": bits,
                   "cooldown": now["cooldown"], "most": now["most"] or 0, "prompt": now["prompt"], "about": about, "title": title,
                   "same": SAME_AS[key], "problem": self.bits_problem(OWNER, "song") if bits and now["on"] else ""}
            if key == "reward:song":
                one.update(who=self.plugin.settings["points_who"], whos=WHO)
            if key != "reward:skip":
                one["more"] = ("RULES", "The longest song, links and blocked songs are the same as for the command.", "Request rules…",
                               self.plugin.open_rules)
            found.append(one)
        return found

    def change_reward(self, key, **values):
        """on, name, price, cooldown, most, prompt and who."""
        if "who" in values:
            self.plugin.change(points_who=values.pop("who"))
        bits = key == "reward:bits"
        values = {{"name": "title", "price": "bits" if bits else "cost"}.get(k, k): v for k, v in values.items()}
        if bits and values:
            self.plugin.bit_song.change(**values)
        elif values:
            self.plugin.points.change(key.partition(":")[2], **values)

    def standard_reward(self, key):
        """What it is when it's new, as for change_reward()."""
        if key == "reward:bits":
            first = {**STANDARD}
            return {"name": first["title"], "price": first["bits"], "cooldown": 0, "most": 0, "prompt": first["prompt"]}
        name, cost, about, _ = OURS[key.partition(":")[2]]
        return {"name": name, "price": cost, "cooldown": 0, "most": 0, "prompt": about, **({"who": "all"} if key == "reward:song" else {})}

    def other_names(self, key, bits):
        """The names of the other rewards (or Power-ups), in small letters: Twitch wants them all to be different. key: one of
        standard_rewards(), or "plugin:key" for that of a guest."""
        key = {"reward:song": "song", "reward:skip": "skip", "reward:bits": OWNER + ":song"}.get(key, key)
        if bits:
            return {one["title"].casefold() for one in self.powerups.others} | {
                one["title"].casefold() for k, one in self.powerups.all().items() if k != key}
        points = self.plugin.points
        return {points.reward(k)["title"].casefold() for k in points.keys() if k != key}

    def reward_worked(self, owner, key, use, values):
        """values: {"song"} or {"sound"}, or a text of ours with those in it."""
        said = values if isinstance(values, dict) else getattr(values, "values", None) or {}
        known = {k: v for k, v in said.items() if k in ("song", "album", "sound")}
        self.plugin.points.after(use.get("id") or use.get("use"), lambda: self.manage("reward_worked", owner, key, use, known))

    def finish(self, owner, key, use, text="", ok=True):
        """A use of a reward that "waits" is done, or the points are given back. use: at least its "id", "user" and "typed"."""
        full = f"{owner}:{key}"
        kept = self._kept().get(full)
        if kept and kept.get("id"):
            said = Said.made(text, "")
            said.way = "message" if ok else ""
            self.plugin.points._finish(full, {"id": use["id"], "reward": {"id": kept["id"]}}, {"user": use["user"], "text": use["typed"]},
                                       said, ok)

    def set_points_name(self, name):
        name = " ".join(name.split())[:45]
        self.plugin.change(points_name="" if name.casefold() == "channel points" else name)
        self.plugin.texts_changed()

    def paused_changed(self):
        """silent is different: then the rewards are paused too, or not any more."""
        self.plugin.points.sync()
        self.powerups.sync()

    # ------------------------------------------------------------ for points.py and powerups.py
    def call(self, owner, name, *args, default=None):
        """A mistake in the other plugin doesn't stop this one."""
        guest = self.guests.get(owner)
        if guest is None:
            return default
        try:
            return getattr(guest, name)(*args)
        except Exception:
            self.api.log(f"the plugin {owner} went wrong at {name}:\n{traceback.format_exc()}")
            return default

    def _kept(self):
        return self.plugin.settings["extra_rewards"]

    def _keep(self, rewards):
        if rewards != self._kept():
            self.plugin.change(extra_rewards=rewards)

    def rewards(self):
        """{"plugin:key": the reward} of the plugins that are here, and of those that aren't (these are paused). "gone": it
        has to be taken off the channel."""
        found, kept = {}, self._kept()
        for owner in self.guests:
            theirs = self.call(owner, "rewards")
            if theirs is None:                  # (it went wrong: leave them as they are)
                continue
            for key, reward in theirs.items():
                full = f"{owner}:{key}"
                reward = {**reward, "closed": reward.get("closed", False) or self.silent}
                found[full] = {"prompt": "", "cooldown": 0, "most": 0, "color": "", "changed": False, "asks": None, "waits": False, **reward,
                               "id": kept.get(full, {}).get("id", ""), "paused": kept.get(full, {}).get("paused", False)}
            for full, reward in kept.items():
                if full.partition(":")[0] == owner and full not in found:
                    found[full] = {"prompt": "", "cooldown": 0, "most": 0, "color": "", "changed": False, "asks": None, "waits": False,
                                   **reward, "closed": True, "gone": True}
        for full, reward in kept.items():
            if full not in found:
                found[full] = {"prompt": "", "cooldown": 0, "most": 0, "color": "", "changed": False, "id": "", "paused": False,
                               "asks": None, "waits": False, "on": False, "title": "", "cost": 1, **reward, "closed": True, "away": True}
        return found

    def synced(self, full, reward, there, again):
        """A reward is on Twitch like this now. there: what Twitch says; again: it was changed here meanwhile."""
        owner, _, key = full.partition(":")
        self.problems.pop(full, None)
        if there is None:
            self._keep({k: v for k, v in self._kept().items() if k != full})
            return
        self._keep({**self._kept(), full: {"id": there["id"], "paused": there["paused"], **({"waits": True} if reward.get("waits") else {}),
                                           **{k: reward[k] if k == "on" or again else there[k] for k in KEPT}}})
        if not reward.get("away") and not again:
            self.call(owner, "reward_synced", key, {k: there[k] for k in ("title", "cost", "prompt", "cooldown", "most")
                                                     if there[k] != reward[k]})

    def paused(self, full):
        if full in self._kept():
            self._keep({**self._kept(), full: {**self._kept()[full], "paused": True}})

    def failed(self, full, text):
        self.problems[full] = text

    def used(self, full, message, answer):
        owner, _, key = full.partition(":")
        answered = []

        def once(text="", ok=True):
            if not answered:
                answered.append(ok)
                said = Said.made(text, "")
                said.way = "message" if ok else ""
                answer(said, ok)
        self.call(owner, "reward_used", key, {"user": message["user"], "user_id": message["user_id"], "typed": message["text"],
                                               "id": message.get("use", ""), "late": message.get("late", False),
                                               "blocked": self.plugin.blocked.refuses_viewer(message["user_id"]), "answer": once})

    def is_here(self, full):
        return full.partition(":")[0] in self.guests

    # ------------------------------------------------------------ for plugin.py
    def heard(self, message, mod):
        for owner, guest in list(self.guests.items()):
            if hasattr(guest, "heard"):
                self.call(owner, "heard", {**{k: message[k] for k in ("id", "user", "user_id", "login", "roles", "text", "emotes", "plain")}, "mod": mod, "reply": message.get("reply"),
                                           "blocked": self.plugin.blocked.refuses_viewer(message["user_id"])})

    def seen(self, message, ours=False):
        for owner in list(self.guests):
            if hasattr(self.guests[owner], "seen"):
                self.call(owner, "seen", message, ours)

    def gone(self, what):
        for owner in list(self.guests):
            if hasattr(self.guests[owner], "gone"):
                self.call(owner, "gone", what)

    def about_message(self, message, mod, answer):
        return {"id": message["id"], "user": message["user"], "user_id": message["user_id"], "roles": message["roles"], "mod": mod,
                "blocked": self.plugin.blocked.refuses_viewer(message["user_id"]), "answer": answer, "reply": message.get("reply"),
                "from": message.get("from") or ""}     # (from: another channel of a shared chat)

    def keyword(self, message, mod):
        """The command that's for what they said, or ""."""
        if not hasattr(self.guests.get(self.manager), "keyword"):
            return ""
        return self.manage("keyword", {**self.about_message(message, mod, lambda text, way="": None), "text": message["text"]}) or ""

    def did(self, key, name, rest, about, said):
        """One of our own commands answered this."""
        if getattr(said, "key", "") in WORKED[key]:
            self.manage("worked", name.casefold(), rest, about, {k: v for k, v in said.values.items() if k in ("song", "album")})

    def typed(self, word, rest, message, mod):
        """Is it a command of another plugin? Returns True if it is."""
        for owner in list(self.guests):
            if word.casefold() in (str(c).casefold() for c in self.call(owner, "commands", default=())):
                def answer(text, way="", everywhere=None):
                    said = Said.made(text, "")
                    said.way = way
                    said = self.plugin.send(said, message["user"], message["id"], everywhere)
                    self.plugin.note(message["user"], message["text"], said or "(nothing was said)")
                about = self.about_message(message, mod, answer)
                if owner != self.manager:
                    about["rule"] = self.manage("rule", word.casefold(), about)
                    about["worked"] = lambda values: self.manage("worked", word.casefold(), rest, about, values)
                    if about["from"] and not self.plugin.shared_ok(about["rule"]):
                        return True
                elif about["from"] and not self.call(owner, "knows_shared", default=False) and not self.plugin.shared_ok(None):
                    return True                 # (an older Stream helper doesn't look at where it's from)
                self.call(owner, "command_typed", word, rest, about)
                return True
        return False

    def _tell(self, owner):
        self.call(owner, "status_changed")

    def changed(self):
        for owner in list(self.guests):
            self._tell(owner)

    def is_live(self, live, told=False):
        """told: Twitch said that it starts or ends, right now."""
        if told and live:
            self._went_live = time.monotonic()
        elif live is False and not told and time.monotonic() - self._went_live < JUST_LIVE:
            return                              # (the list of live channels is a few minutes behind)
        if told and not live:
            self._went_live = -1e9
        if not live:
            self.stream["began"] = 0.0
        elif not self.stream["began"]:
            self.stream["began"] = time.time()
        if live != self.live:
            self.live = live
            self.changed()

    def ask_live(self):
        chat = self.plugin.chat
        if chat is None or self.plugin.state != "connected":
            return

        def done(about, error):
            if error is None and chat is self.plugin.chat:
                self.stream["game"] = about["game"]
                if about["began"]:
                    self.stream["began"] = about["began"]
                self.is_live(about["live"])
        self.api.run_in_background(chat.stream, done)

    def _look(self):
        if len(self.guests) > 1:                # (our own doesn't need it)
            self.ask_live()
        self.api.after(CHECK_LIVE * 1000 if self.live is not None else 20000, self._look)
