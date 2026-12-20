"""Request a song with Bits: a Power-up (see powerups.py) that puts the song at the front of Up next, like the reward for
channel points does.

Bits can't be given back. So if a request doesn't work out, they aren't lost: the viewer's next !sr goes to the front. That's
why the Power-up is paused while requests are closed, and while !sr is off.

For Extras this is a guest, just like another plugin.
"""

OWNER, KEY = "twitch", "song"
LOWEST, HIGHEST = 10, 10_000
STANDARD = {"on": False, "title": "Request a song", "bits": 100, "cooldown": 0, "most": 0,
            "prompt": "Type the artist and title. Your song goes to the front of the line."}


class BitSong:
    def __init__(self, plugin):
        self.plugin = plugin
        self._busy = {}                         # viewer id -> how many of theirs are being looked up now

    # ------------------------------------------------------------ settings
    @property
    def now(self):
        return {**STANDARD, **self.plugin.settings["bits_song"]}

    def change(self, **values):
        self._keep(values, changed=True)
        self.plugin.extras.sync_bits(OWNER, (KEY,))

    def _keep(self, values, changed):
        self.plugin.change(bits_song={**self.now, **values, "changed": changed})

    def closed(self):
        """Why it's paused now, or ""."""
        if not self.plugin.settings["requests"]:
            return "song requests are closed"
        if self.plugin.extras.silent:
            return "everything is paused"
        on, name = self.plugin.command("sr")
        return "" if on else f"{name} is off on the Commands page, and it's needed if a request doesn't work out"

    def look_again(self):
        if self.now["on"]:
            self.plugin.extras.sync_bits(OWNER)

    def status(self):
        """(what's needed, text), see PowerUps.status()."""
        need, text = self.plugin.extras.bits_status()
        if need or text.startswith("Off"):
            return need, text
        if not self.now["on"]:
            return "", "Off. Tick it to put it on your channel."
        why = self.plugin.extras.bits_problem(OWNER, KEY)
        if why:
            return "", why
        if text.startswith("●") and self.closed():
            return "", f"On your channel, but paused now: {self.closed()}."
        return "", text

    # ------------------------------------------------------------ what Extras asks and tells
    def rewards(self):
        return {}

    def commands(self):
        return ()

    def status_changed(self):
        if self.plugin.window is not None:
            self.plugin.window.refresh_bits()

    def powerups(self):
        now = self.now
        if not now["on"] and f"{OWNER}:{KEY}" not in self.plugin.settings["extra_powerups"]:
            return {}                           # (it never was on the channel)
        return {KEY: {"on": now["on"], "title": now["title"], "bits": now["bits"], "cooldown": now["cooldown"], "asks": now["prompt"], "most": now["most"],
                      "closed": bool(self.closed()), "changed": now.get("changed", False)}}

    def powerup_synced(self, key, values):
        values = {("prompt" if k == "asks" else k): v for k, v in values.items()}
        if values or self.now.get("changed"):
            self._keep(values, changed=False)

    def powerup_used(self, key, use):
        plugin = self.plugin
        self._owe(use["user_id"], 1)            # (until it worked: also if the player closes meanwhile)
        finish = self._start(use["user_id"])

        def answer(text, ok=True):
            finish(ok)
            if ok:
                plugin.extras.reward_worked(OWNER, "reward:bits", use, text)
            else:
                text = text.then(plugin.texts.part("bits_kept", command=plugin.command("sr")[1]))
            said = plugin.send(text, use["user"]) or "(nothing was said)"
            plugin.note(use["user"], f"◆ {use['title']} ({use['bits']} Bits): {use['typed']}", said)
        plugin.requests.ask(use["typed"], {"id": None, "text": use["typed"], "user": use["user"], "user_id": use["user_id"],
                                           "roles": set(), "paid": True, "bits": True}, answer)

    # ------------------------------------------------------------ what viewers still have
    def _owe(self, user_id, more):
        owed = dict(self.plugin.settings["bits_owed"])
        owed[user_id] = owed.get(user_id, 0) + more
        self.plugin.change(bits_owed={who: n for who, n in owed.items() if n > 0})

    def _start(self, who):
        self._busy[who] = self._busy.get(who, 0) + 1

        def finish(ok):
            self._busy[who] -= 1
            if ok:
                self._owe(who, -1)
        return finish

    def use_owed(self, message, answer):
        """This viewer types !sr. If they paid before for a request that didn't work out, it's this one. Returns (message,
        answer) to go on with."""
        who = message["user_id"]
        if self.plugin.settings["bits_owed"].get(who, 0) <= self._busy.get(who, 0):
            return message, answer
        finish = self._start(who)

        def after(text, ok=True):
            finish(ok)
            answer(text, ok)
        return {**message, "paid": True, "bits": True}, after
