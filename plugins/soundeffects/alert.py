"""The alert on stream for a sound that plays. The OBS overlay plugin shows it, see its alerts.py; here is when, and what
it says."""

import os

KINDS = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}
BIGGEST = 8_000_000             # bytes of a picture
NORMAL, ROLLED, RARE = "for {user}", "{user} rolled the dice", "{user} got a rare one!"
LOOK = 1000                     # ms between looking if the OBS overlay plugin is (still) on


class Alert:
    def __init__(self, plugin):
        self.plugin, self.api = plugin, plugin.api
        self._last = None               # the alerts of the OBS plugin that know our look
        self._look()

    @property
    def obs(self):
        """The alerts of the OBS overlay plugin, or None while that's off or too old."""
        return self.api.shared("obs", "alerts")

    def _look(self):
        if self.obs is not self._last:
            self.changed()
            self.plugin.status_changed()
        self.api.after(LOOK, self._look)

    def changed(self):
        """Other choices, or another OBS plugin."""
        self._last = self.obs
        if self._last is not None:
            settings = self.plugin.settings
            self._last.set_look(settings["alert_size"], settings["alert_from"])

    def _wanted(self, source):
        choice = self.plugin.settings["alert_for"]
        return source == "points" or source == "chat" and choice != "points" or source == "you" and choice == "all"

    def show(self, item, seconds):
        """Show it for a sound that's about to play for this long. Returns (its number or 0, seconds to wait before the
        sound, as names roll by first)."""
        obs = self.obs
        if obs is None or not obs.watched or not self._wanted(item.source):
            return 0, 0
        return self._show(obs, item.sound, item.who, item.rolled, seconds)

    def example(self):
        """One without a sound, to find its place in OBS."""
        obs, sounds = self.obs, self.plugin.sounds
        if obs is not None:
            sound = sounds.pick() or {"id": "", "name": "Applause", "group": "", "often": "often"}
            self._show(obs, sound, "PixelFox", True, 4)

    def _show(self, obs, sound, who, rolled, seconds):
        settings, sounds = self.plugin.settings, self.plugin.sounds
        rare = rolled and sound["often"] == "rare" and settings["alert_gold"]
        text = sound.get("text") or (RARE if rare else ROLLED if rolled else NORMAL)
        if "{user}" in text and not (who and settings["alert_who"]):
            text = ""
        roll = []
        if rolled and settings["alert_roll"] and settings["alert_size"] != "small":
            roll = sounds.mixed([s["name"] for s in sounds.all if s is not sound])[:12]
        number = obs.show(sound["name"], text, who, "★" if rare else "⚄" if rolled else "♪", self._picture(sound),
                          sounds.color(sound) or "", max(seconds, settings["alert_least"]), roll, rare)
        return number, obs.roll if roll else 0

    def end(self, number):
        if number and self.obs is not None:
            self.obs.end(number)

    def _picture(self, sound):
        """(bytes, kind) of the picture that the user chose for a sound, or None."""
        file = sound.get("picture")
        try:
            if file:
                with open(os.path.join(self.api.data_dir, file), "rb") as f:
                    return f.read(BIGGEST + 1), KINDS[os.path.splitext(file)[1]]
        except (OSError, KeyError):
            pass
        return None
