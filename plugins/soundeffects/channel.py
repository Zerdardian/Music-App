"""The sounds on the user's Twitch channel: rewards for channel points, and commands in chat. The Twitch plugin does the
talking (see its extras.py); here is what they play, and when they're paused.

A reward is a dict in the settings: id, on, title, cost, cooldown (seconds), most (times per stream, 0: no limit), plays
("all", "group:" and its name, or "sound:" and its id), prompt (what viewers read with it; "": ours) and changed (it still
has to go to Twitch).
"""

import time
import uuid

LOOK = 1000                     # ms between looking if the Twitch plugin is (still) on, and if the rewards are paused
LONGEST_NAME = 45               # of a reward
MOST_POINTS = 1_000_000
ROLES = {"subs_vips": {"subscriber", "vip"}, "mods": set()}     # who can use commands; mods and the user always can
WHY = {"full": "Too many sounds are waiting right now.", "broken": "That sound can't be played right now.",
       "stopped": "The sounds were stopped.", "none": "There's no sound to play right now."}


def command(text):
    """A command as the user means it: one word with a ! in front, or ""."""
    word = "".join(text.split()).lstrip("!")[:30]
    return "!" + word.casefold() if word else ""


class Channel:
    def __init__(self, plugin):
        self.plugin, self.api = plugin, plugin.api
        self.twitch = None              # the Twitch plugin's Extras
        self._paused = None             # were the rewards paused, the last time we looked?
        self._answered = {}             # viewer -> when they last played a sound with a command
        self._look()

    # ------------------------------------------------------------ the rewards
    @property
    def list(self):
        return self.plugin.settings["rewards"]

    def get(self, rid):
        return next((r for r in self.list if r["id"] == rid), None)

    def of(self, sound):
        """The reward that plays just this sound, or None."""
        return next((r for r in self.list if r["plays"] == "sound:" + sound["id"]), None)

    def add(self, **values):
        title = self.free_title(values.pop("title", "") or "Random sound effect")
        reward = {"id": uuid.uuid4().hex[:8], "on": False, "title": title, "cost": 200, "cooldown": 30, "most": 0,
                  "plays": "all", "prompt": "", "changed": True, **values}
        self.list.append(reward)
        self._save({reward["id"]})
        return reward

    def change(self, reward, **values):
        if any(reward.get(k) != v for k, v in values.items()):
            reward.update(values, changed=True)
            self._save({reward["id"]})

    def remove(self, *rewards):
        self.plugin.settings["rewards"] = [r for r in self.list if r not in rewards]
        self._save()

    def _save(self, changed=()):
        self.plugin.save()
        if self.twitch is not None:
            self.twitch.sync(self.api.id, changed)
        self.plugin.rewards_changed()

    def taken(self, title, rid=""):
        """Is there another reward with this name? (Twitch wants them all to be different.)"""
        title = title.casefold()
        return any(r["title"].casefold() == title for r in self.list if r["id"] != rid) or \
            self.twitch is not None and title in self.twitch.reward_names(self.api.id)

    def free_title(self, title, rid=""):
        title = " ".join(title.split())[:LONGEST_NAME] or "Sound effect"
        name, n = title, 2
        while self.taken(name, rid):
            name, n = f"{title[:LONGEST_NAME - 4]} {n}", n + 1
        return name

    def plays(self, plays):
        """What "all", "group:…" or "sound:…" is, in words."""
        kind, _, what = plays.partition(":")
        if kind == "sound":
            sound = self.plugin.sounds.get(what)
            return sound["name"] if sound else "A sound that's gone"
        return f"Random: {what}" if kind == "group" else "Random: all sounds"

    def _prompt(self, reward):
        what = f"“{self.plays(reward['plays'])}”" if reward["plays"].startswith("sound:") else "a random sound"
        return f"Plays {what} on stream. If it can't be played, you get your points back."

    def group_renamed(self, old, new):
        theirs = [r for r in self.list if r["plays"] == "group:" + old]
        for reward in theirs:
            reward.update(plays="group:" + new, changed=True)
        if theirs:
            self._save({r["id"] for r in theirs})

    def group_gone(self, name):
        """Its rewards are turned off: they'd play something else than viewers think."""
        gone = [r for r in self.list if r["plays"] == "group:" + name]
        for reward in gone:
            reward.update(plays="all", on=False, changed=True)
        if gone:
            self._save({r["id"] for r in gone})

    def sound_gone(self, sound):
        gone = [r for r in self.list if r["plays"] == "sound:" + sound["id"]]
        if gone:
            self.remove(*gone)

    def _color(self, reward):
        kind, _, what = reward["plays"].partition(":")
        sounds = self.plugin.sounds
        if kind == "group":
            return next((g["color"] for g in sounds.groups if g["name"] == what), "")
        sound = sounds.get(what) if kind == "sound" else None
        return (sounds.color(sound) or "") if sound else ""

    # ------------------------------------------------------------ pausing them
    def why_paused(self):
        """Why viewers can't use the rewards now, or ""."""
        settings = self.plugin.settings
        if settings["points_live"] and (self.twitch is None or not self.twitch.live):
            return "you aren't streaming"
        if settings["points_break"] and self.api.starting_soon is not None:
            return "“Starting soon…” is on"
        if settings["points_break"] and self.api.on_break is not None:
            return "you're on a break"
        return ""

    def _look(self):
        twitch = self.api.shared("twitch", "extras")
        if twitch is not self.twitch:
            self.twitch = twitch
            self._paused = bool(self.why_paused())
            if twitch is not None:
                twitch.join(self.api.id, self)
            self.plugin.status_changed()
        else:
            self.look_again()
        self.api.after(LOOK, self._look)

    def look_again(self):
        """Do the rewards have to be paused, or opened again?"""
        paused = bool(self.why_paused())
        if paused != self._paused:
            self._paused = paused
            if self.twitch is not None and self.list:
                self.twitch.sync(self.api.id)
            self.plugin.status_changed()

    def status(self):
        """(what's needed, text) for the page: "plugin", "connect", "permission", "own" or ""."""
        if self.twitch is None:
            return "plugin", "This needs the Twitch plugin: turn it on in Settings › Plugins."
        need, text = self.twitch.status()
        if not need and not any(r["on"] for r in self.list):
            return "", "Off. Tick a reward to put it on your channel."
        why = self.why_paused()
        if not need and text.startswith("●") and why:
            return "", f"On your channel, but paused now: {why}."
        return need, text

    def problem(self, reward):
        return self.twitch.problem(self.api.id, reward["id"]) if self.twitch is not None and reward["on"] else ""

    # ------------------------------------------------------------ what the Twitch plugin asks and tells
    def rewards(self):
        closed = bool(self.why_paused())
        return {r["id"]: {"on": r["on"], "title": r["title"], "cost": r["cost"], "prompt": r["prompt"] or self._prompt(r),
                          "cooldown": r["cooldown"], "most": r["most"], "color": self._color(r), "closed": closed,
                          "changed": r["changed"]} for r in self.list}

    def reward_synced(self, rid, values):
        reward = self.get(rid)
        if reward is None:
            return
        if values.get("prompt") in ("", self._prompt(reward)):
            del values["prompt"]
        before = dict(reward)
        reward.update(values, changed=False)
        if reward != before:
            self.plugin.save()
        if values:
            self.plugin.rewards_changed()

    def status_changed(self):
        self.look_again()
        self.plugin.status_changed()

    def reward_used(self, rid, use):
        reward, answer = self.get(rid), use["answer"]
        if reward is None or use["blocked"] and self.plugin.settings["points_blocked"]:
            answer("" if reward is None else "You can't use that here.", False)
            return
        user, random = use["user"], not reward["plays"].startswith("sound:")
        self._play(reward["plays"], user, "points", lambda sound, why: answer(
            WHY[why] if why else self._said(sound, user) if random else "", not why))

    def _play(self, plays, user, source, then):
        """then(sound, "") once it plays, or then(None, why) if it doesn't."""
        kind, _, what = plays.partition(":")
        sounds, random = self.plugin.sounds, kind != "sound"
        sound = sounds.pick(what if kind == "group" else None) if random else sounds.get(what)
        if sound is None:
            then(None, "none")
            return
        self.plugin.line.play(sound, user, source, random, lambda why: then(sound, why))

    def _said(self, sound, user):
        """What's said in chat about a random one."""
        settings = self.plugin.settings
        return settings["say_text"].replace("{user}", user).replace("{sound}", sound["name"]) if settings["say"] else ""

    # ------------------------------------------------------------ commands in chat
    def commands(self):
        settings = self.plugin.settings
        own = [s["command"] for s in self.plugin.sounds.all if s.get("command")]
        return own + ([settings["chat_word"]] if settings["chat_random"] and settings["chat_word"] else [])

    def command_problem(self, word, sound=None):
        """Why this word can't be a command, or "". sound: the one it's for, None: for a random one."""
        if not word:
            return ""
        if self.twitch is not None and self.twitch.taken(word):
            return f"{word} is already a command of the Twitch plugin."
        for other in self.plugin.sounds.all:
            if other is not sound and other.get("command") == word:
                return f"{word} already plays “{other['name']}”."
        if sound is not None and word == self.plugin.settings["chat_word"]:
            return f"{word} is the command for a random sound."
        return ""

    def command_typed(self, word, rest, message):
        settings, sounds, mod = self.plugin.settings, self.plugin.sounds, message["mod"]
        who, word = settings["chat_who"], word.casefold()
        if not mod and (who in ROLES and not message["roles"] & ROLES[who] or
                        message["blocked"] and settings["points_blocked"]):
            return
        now, viewer = time.monotonic(), message["user_id"]
        if not mod and now - self._answered.get(viewer, -1e9) < settings["chat_wait"]:
            return
        if word == settings["chat_word"] and settings["chat_random"]:
            plays, sound = "all", None
            if rest and settings["chat_pick"]:
                sound = sounds.named(rest)
                if sound is None:
                    return
        else:
            sound = next((s for s in sounds.all if s.get("command") == word), None)
            if sound is None:
                return
        plays = "sound:" + sound["id"] if sound else "all"
        if len(self._answered) > 5000:
            self._answered.clear()
        self._answered[viewer] = now

        def done(played, why):
            if why:
                self._answered.pop(viewer, None)            # (they can try again)
            elif sound is None and settings["say"]:
                message["answer"](self._said(played, message["user"]), "message")
        self._play(plays, message["user"], "chat", done)

    def close(self):
        if self.twitch is not None:
            self.twitch.leave(self.api.id)
