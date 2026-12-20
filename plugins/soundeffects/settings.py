"""The pages in Settings, under Plugins › Sound effects: Sound (the output, the music meanwhile, and the line), Channel
points, Chat commands and Alert in OBS."""

import os
import tkinter as tk
import webbrowser
from tkinter import ttk

import numpy as np

from .channel import LONGEST_NAME, MOST_POINTS, command
from .output import RATE, devices
from .slider import Slider

PAGES = ("Sound", "Channel points", "Chat commands", "Alert in OBS")
SOUND, POINTS, CHAT, ALERT = range(4)
WIDTH = 570                     # of longer texts
RED = "#ff6b6b"
SAME = "The same as the music"
MUSIC = {"same": "Stays as it is", "70": "Goes a little softer, to 70%", "40": "Goes softer, to 40%",
         "15": "Goes very soft, to 15%", "pause": "Pauses"}
MORE = {"turn": "Waits for its turn", "together": "Plays at the same time", "replace": "Stops the one that plays"}
MOST = {n: str(n) for n in (3, 5, 10, 20, 50)}
LONGEST = {5: "5 seconds", 10: "10 seconds", 15: "15 seconds", 30: "30 seconds", 60: "1 minute", 0: "No limit"}
COOLDOWNS = (0, 10, 30, 60, 120, 300, 600, 1800, 3600)
PER_STREAM = (0, 1, 3, 5, 10, 25, 50)
WHO = {"all": "Everyone", "subs_vips": "Subscribers, VIPs and mods", "mods": "Only mods and me"}
WAITS = {0: "Not at all", 10: "10 seconds", 30: "30 seconds", 60: "1 minute", 120: "2 minutes", 300: "5 minutes",
         900: "15 minutes", 3600: "1 hour"}
SIZES = {"large": "Large", "small": "Small, for a busy game"}
FROM = {"left": "The left", "right": "The right", "top": "The top", "bottom": "The bottom"}
LEAST = {2: "2 seconds", 3: "3 seconds", 5: "5 seconds", 8: "8 seconds", 12: "12 seconds"}
FOR = {"points": "Only channel points", "chat": "Channel points and chat", "all": "Also when I play one"}


def waiting(seconds):
    """A cooldown in words."""
    if not seconds:
        return "None"
    for size, name in ((3600, "hour"), (60, "minute")):
        if seconds % size == 0:
            return f"{seconds // size} {name}{'s' * (seconds != size)}"
    return f"{seconds} seconds"


def times(most):
    return "No limit" if not most else "Once" if most == 1 else f"{most} times"


def tone():
    """Two short, soft notes, to hear where the sounds play."""
    def note(frequency, seconds):
        at = np.arange(int(seconds * RATE)) / RATE
        return 0.25 * np.sin(2 * np.pi * frequency * at) * np.minimum(1, at / 0.01) * np.exp(-at * 7)
    sound = np.concatenate([note(660, 0.18), note(880, 0.5)]).astype(np.float32)
    return np.stack([sound, sound], axis=1)


class SettingsPages:
    def __init__(self, plugin, host):
        self.plugin, self.host, self.win = plugin, host, host.win
        self.colors = plugin.api.colors()
        self.rows = {}                  # reward id -> its RewardRow
        self._sound(host.frames[SOUND])
        self._points(host.frames[POINTS])
        self._chat(host.frames[CHAT])
        self._alert(host.frames[ALERT])
        self.refresh()

    def shown(self, index):
        self.refresh()

    def closed(self):
        for row in self.rows.values():
            row.keep()
        self._keep_texts()
        self.plugin.page = None

    # ------------------------------------------------------------ parts
    @staticmethod
    def _head(page, text, first=False):
        ttk.Label(page, text=text, style="Section.TLabel").pack(anchor="w", pady=(0 if first else 18, 6))

    @staticmethod
    def _note(page, text, top=0):
        label = ttk.Label(page, text=text, style="Muted.TLabel", wraplength=WIDTH, justify="left")
        label.pack(anchor="w", pady=(top, 0))
        return label

    @staticmethod
    def _row(page, text, top=0):
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(top, 8))
        ttk.Label(row, text=text).pack(side="left")
        return row

    def _choice(self, page, setting, label, choices):
        now = self.plugin.settings[setting]
        if now not in choices:
            choices = {**choices, now: str(now)}
        box = ttk.Combobox(self._row(page, label), state="readonly", width=32, values=list(choices.values()))
        box.set(choices[now])
        box.pack(side="right")

        def chosen(event):
            self.plugin.change(**{setting: list(choices)[box.current()]})
            box.selection_clear()
            self.refresh()
        box.bind("<<ComboboxSelected>>", chosen)

    def _tick(self, page, setting, text, left=0):
        var = tk.BooleanVar(self.win, self.plugin.settings[setting])

        def changed():
            self.plugin.change(**{setting: var.get()})
            self.refresh()
        tick = ttk.Checkbutton(page, text=text, variable=var, takefocus=0, command=changed)
        tick.pack(anchor="w", padx=(left, 0), pady=(0, 4))
        tick.var = var                  # (kept, or it has no tick)
        return tick

    def entry(self, parent, width):
        colors = self.colors
        return tk.Entry(parent, width=width, bg=colors["PANEL"], fg=colors["FG"], insertbackground=colors["FG"], relief="flat",
                        font=("Segoe UI", 10), highlightthickness=1, highlightbackground=colors["TRACK_BG"],
                        highlightcolor=colors["ACCENT"], readonlybackground=colors["PANEL"])

    def _keep_texts(self):
        text = " ".join(self.say.get().split())[:300]
        if text != self.plugin.settings["say_text"]:
            self.plugin.change(say_text=text)
        self._keep_word()

    # ------------------------------------------------------------ Sound
    def _sound(self, page):
        plugin = self.plugin
        self._head(page, "OUTPUT", first=True)
        self._note(page, "Give the sounds their own output, so you can set them apart from your music, in Wave Link or OBS "
                         "for example.")
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(8, 0))
        self.output = ttk.Combobox(row, state="readonly", width=48, postcommand=self._fill_outputs)
        self.output.pack(side="left")
        self.output.bind("<<ComboboxSelected>>", self._output_chosen)
        ttk.Button(row, text="Test", command=self._test).pack(side="left", padx=8)
        self.where = self._note(page, "")
        row = self._row(page, "Volume of all sounds", top=10)
        self.percent = ttk.Label(row, style="Muted.TLabel", width=6, anchor="e")
        self.percent.pack(side="right")
        self.volume = Slider(row, plugin.api, 1, plugin.settings["volume"], self._volume, plugin.save, 200)
        self.volume.pack(side="right")
        self._volume(plugin.settings["volume"])

        self._head(page, "MEANWHILE, THE MUSIC")
        self._choice(page, "music", "While a sound plays", MUSIC)
        self._head(page, "MORE THAN ONE")
        self._choice(page, "more", "A new one while a sound plays", MORE)
        self._choice(page, "most", "Most sounds that can wait", MOST)
        self._choice(page, "longest", "Longest sound (longer ones fade out)", LONGEST)
        self._head(page, "YOUR SOUNDS")
        self._tick(page, "break", "Stop the sounds when I start a “Break…”")
        self._note(page, "On a Stream Deck: the keys “Sound Effect” and “Stop Sounds”, and a Volume Dial can be for the sounds.",
                   top=4)
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(12, 0))
        ttk.Button(row, text="Open my sounds", style="Accent.TButton", command=self._open).pack(side="left")
        ttk.Button(row, text="Open their folder", command=lambda: os.startfile(plugin.api.data_dir)).pack(
            side="left", padx=8)
        self._fill_outputs()
        self._show_where()

    def _fill_outputs(self):
        now = self.plugin.settings["output"]
        self.names = [""] + devices()
        if now not in self.names:
            self.names.append(now)
        self.output.configure(values=[SAME] + [n if n != now or n in devices() else f"{n} (not there now)"
                                               for n in self.names[1:]])
        self.output.current(self.names.index(now))

    def _output_chosen(self, event):
        self.output.selection_clear()
        self.plugin.line.stop()
        self.plugin.change(output=self.names[self.output.current()])
        self._show_where()

    def _show_where(self):
        self.where.configure(text="Not there now: the sounds play where the music does, until it's back."
                             if self.plugin.settings["output"] and self.plugin.settings["output"] not in devices() else "")

    def _test(self):
        api, settings = self.plugin.api, self.plugin.settings
        self.plugin.output.play(tone(), 1, 0, settings["output"] or api.output, api.output)
        self._show_where()

    def _volume(self, value):
        self.plugin.settings["volume"] = self.plugin.output.volume = round(float(value), 2)
        self.percent.configure(text=f"{round(float(value) * 100)}%")

    def show_volume(self):
        """It was changed somewhere else."""
        self.volume.set(self.plugin.settings["volume"])
        self._volume(self.plugin.settings["volume"])

    def _open(self):
        self.plugin.api.open_tool()
        self.plugin.api.root.lift()

    # ------------------------------------------------------------ Channel points
    def _points(self, page):
        self._note(page, "Viewers play a sound with their channel points. The Twitch plugin puts these rewards on your channel, and "
                         "they're paused while the player is closed.")
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(10, 12))
        self.points_status = ttk.Label(row, wraplength=WIDTH - 150, justify="left")
        self.points_status.pack(side="left")
        self.points_button = ttk.Button(row, takefocus=0, command=self._open_twitch)

        bottom = ttk.Frame(page)            # (first, so it's always there: the rewards get what's left)
        bottom.pack(side="bottom", fill="x")
        row = ttk.Frame(bottom)
        row.pack(fill="x", pady=(8, 0))
        ttk.Button(row, text="Add a reward", takefocus=0, command=self._add_reward).pack(side="left")
        self.points_problem = ttk.Label(row, foreground=RED, wraplength=WIDTH - 130, justify="left")
        self.points_problem.pack(side="left", padx=10)
        self._head(bottom, "A RANDOM SOUND")
        row = ttk.Frame(bottom)
        row.pack(fill="x")
        self._tick(row, "say", "Say in chat what came out:").pack(side="left", pady=0)
        self.say = self.entry(row, 34)
        self.say.insert(0, self.plugin.settings["say_text"])
        self.say.pack(side="right", ipady=3)
        for event in ("<Return>", "<FocusOut>"):
            self.say.bind(event, lambda e: self._keep_texts())
        self._head(bottom, "POINTS BACK")
        self._note(bottom, "Can't a sound play? Then viewers get their points back by themselves: also when you press Stop before it "
                           "was their turn.")
        ttk.Frame(bottom, height=8).pack()
        self._tick(bottom, "points_live", "Pause the rewards while I'm not streaming")
        self._tick(bottom, "points_break", "Pause them during “Starting soon…” and “Break…”")
        self._tick(bottom, "points_blocked", "Not for viewers I've blocked in the Twitch plugin")

        self.list_heads = ttk.Frame(page)
        self.list_heads.pack(fill="x")
        middle = ttk.Frame(page)
        middle.pack(fill="both", expand=True)
        self.bar = ttk.Scrollbar(middle, orient="vertical")
        self.canvas = tk.Canvas(middle, bg=self.colors["BG"], highlightthickness=0, borderwidth=0, width=10, height=10,
                                yscrollincrement=1, yscrollcommand=self.bar.set)
        self.bar.configure(command=self.canvas.yview)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inside = ttk.Frame(self.canvas)
        self._inside = self.canvas.create_window(0, 0, anchor="nw", window=self.inside)
        for widget in (self.inside, self.canvas):
            widget.bind("<Configure>", lambda e: self._fit())
        self.canvas.bind("<MouseWheel>", self.wheel)
        self.no_rewards = ttk.Label(self.inside, style="Muted.TLabel", wraplength=WIDTH, justify="left",
                                    text="No rewards yet. Add one for a random sound, or give a sound a reward of its own in its "
                                         "settings (right-click its tile).")

    def _fit(self):
        high, room = self.inside.winfo_reqheight(), self.canvas.winfo_height()
        self.canvas.itemconfigure(self._inside, width=self.canvas.winfo_width())
        self.canvas.configure(scrollregion=(0, 0, 1, max(high, room)))
        if (high > room > 1) != bool(self.bar.winfo_manager()):
            if self.bar.winfo_manager():
                self.bar.pack_forget()
            else:
                self.bar.pack(side="right", fill="y", before=self.canvas)

    def wheel(self, event):
        if self.inside.winfo_reqheight() > self.canvas.winfo_height():
            self.canvas.yview_scroll(int(-event.delta / 120 * 40), "units")
        return "break"

    def _open_twitch(self):
        if self.plugin.channel.twitch is None:
            return
        need, _text = self.plugin.channel.status()
        self.plugin.channel.twitch.open_settings(points=need != "connect")

    def _add_reward(self):
        self.plugin.channel.add()
        self.win.after(50, lambda: self.canvas.winfo_exists() and self.canvas.yview_moveto(1))

    def _fill_rewards(self):
        channel = self.plugin.channel
        rewards = {r["id"]: r for r in channel.list}
        if list(rewards) != list(self.rows):
            for rid in [rid for rid in self.rows if rid not in rewards]:
                self.rows.pop(rid).frame.destroy()
            for rid, reward in rewards.items():
                if rid not in self.rows:
                    self.rows[rid] = RewardRow(self, reward)
            if rewards:
                self.no_rewards.pack_forget()
            if rewards and not self.list_heads.winfo_children():
                RewardRow.heads(self.list_heads)
        if not rewards:
            self.no_rewards.pack(anchor="w", pady=8)
            for child in self.list_heads.winfo_children():
                child.destroy()
        for row in self.rows.values():
            row.refresh()
        problem = next(filter(None, (channel.problem(r) and f"“{r['title']}”: {channel.problem(r)}" for r in channel.list)), "")
        self.points_problem.configure(text=problem)

    # ------------------------------------------------------------ Chat commands
    def _chat(self, page):
        settings = self.plugin.settings
        self._note(page, "Viewers can also play a sound for free, by typing a command in your chat.")
        self.chat_status = ttk.Label(page, wraplength=WIDTH, justify="left")
        self.chat_status.pack(anchor="w", pady=(8, 0))
        self._head(page, "A RANDOM SOUND")
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(0, 4))
        self._tick(row, "chat_random", "A random sound with the command").pack(side="left", pady=0)
        self.word = self.entry(row, 16)
        self.word.insert(0, settings["chat_word"])
        self.word.pack(side="left", padx=10, ipady=3)
        for event in ("<Return>", "<FocusOut>"):
            self.word.bind(event, lambda e: self._keep_word())
        self.pick_tick = self._tick(page, "chat_pick", "", 22)
        self.word_problem = ttk.Label(page, foreground=RED, wraplength=WIDTH, justify="left")
        self._head(page, "A SOUND OF YOUR CHOICE")
        self.own_words = self._note(page, "")
        self._head(page, "RULES")
        self._choice(page, "chat_who", "Who can use them", WHO)
        self._choice(page, "chat_wait", "A viewer waits before the next one", WAITS)
        self._note(page, "You and your mods never have to wait. With too many sounds in the line already, a command does nothing. "
                         "Blocked viewers can't use them either, if you ticked that for the rewards.", top=4)

    def _keep_word(self):
        word = command(self.word.get())
        wrong = self.plugin.channel.command_problem(word)
        if word and not wrong:
            if word != self.plugin.settings["chat_word"]:
                self.plugin.change(chat_word=word)
            if self.word.get() != word:
                self.word.delete(0, "end")
                self.word.insert(0, word)
        self._show_words(wrong)

    def _show_words(self, wrong=""):
        settings, word = self.plugin.settings, self.plugin.settings["chat_word"]
        self.pick_tick.configure(text=f"With a name after it, that sound: {word} " + (
            self.plugin.sounds.all[0]["name"].casefold()[:24] if self.plugin.sounds.all else "applause"))
        self.pick_tick.state(["!disabled" if settings["chat_random"] else "disabled"])
        if wrong:
            self.word_problem.configure(text=wrong)
            self.word_problem.pack(anchor="w", pady=(4, 0), after=self.pick_tick)
        else:
            self.word_problem.pack_forget()
        own = [(s["command"], s["name"]) for s in self.plugin.sounds.all if s.get("command")]
        more = f"   … and {len(own) - 12} more" if len(own) > 12 else ""
        text = "   ".join(f"{word} ({name})" for word, name in own[:12]) + more
        self.own_words.configure(text="Give a sound a command of its own in its settings: right-click its tile." + (
            f"\nNow: {text}" if own else ""))

    # ------------------------------------------------------------ Alert in OBS
    def _alert(self, page):
        self._note(page, "When a viewer plays a sound, your stream shows its name and who it was. It slides in when the sound starts, and "
                         "goes away when it ends.")
        self._head(page, "IN OBS")
        self.alert_steps = ttk.Label(page, wraplength=WIDTH, justify="left")
        self.alert_steps.pack(anchor="w")
        row = self.alert_row = ttk.Frame(page)
        row.pack(fill="x", pady=(10, 0))
        ttk.Button(row, text="Preview", takefocus=0, command=self._preview).pack(side="right")
        self.copy_button = ttk.Button(row, text="Copy", style="Accent.TButton", takefocus=0, command=self._copy)
        self.copy_button.pack(side="right", padx=8)
        self.alert_link = self.entry(row, 20)
        self.alert_link.pack(side="left", fill="x", expand=True, ipady=4)
        row = self.alert_test = ttk.Frame(page)
        row.pack(fill="x", pady=(8, 0))
        ttk.Button(row, text="Show one now", takefocus=0, command=self.plugin.alert.example).pack(side="left")
        ttk.Label(row, text="Without a sound, to find a good place for it in OBS.", style="Muted.TLabel").pack(side="left", padx=10)

        self._head(page, "LOOK")
        for setting, label, choices in (("alert_size", "Size", SIZES), ("alert_from", "Comes in from", FROM),
                                        ("alert_least", "Stays at least", LEAST), ("alert_for", "Show it for", FOR)):
            self._choice(page, setting, label, choices)
        self._tick(page, "alert_roll", "Let names roll by first for a random one (not with a small alert)")
        self._tick(page, "alert_gold", "Make rare ones gold")
        self._tick(page, "alert_who", "Show the name of the viewer")
        self._note(page, "A sound can have its own picture and text: right-click its tile › Settings. The alert has the style and the colours "
                         "of your song overlay, and its own CSS: Settings › OBS overlay › Styling › The alerts.", top=10)

    def _copy(self):
        obs = self.plugin.alert.obs
        if obs is not None:
            self.win.clipboard_clear()
            self.win.clipboard_append(obs.link)
            self.copy_button.configure(text="Copied")
            self.win.after(1500, lambda: self.copy_button.winfo_exists() and self.copy_button.configure(text="Copy"))

    def _preview(self):
        if self.plugin.alert.obs is not None:
            webbrowser.open(self.plugin.alert.obs.page + "?preview")

    def _show_link(self):
        obs = self.plugin.alert.obs
        link = obs.link if obs is not None else ""
        if obs is None:
            text = "This needs the OBS overlay plugin: turn it on in Settings › Plugins."
        else:
            text = "Under Sources, click + and choose Browser. Paste this link as the URL, and set Width to %d and Height to %d. For " \
                   "a bigger one, use double those numbers. Put it in every scene where you want to see the alerts." % obs.size
        self.alert_steps.configure(text=text)
        if self.alert_link.get() != link:
            self.alert_link.configure(state="normal")
            self.alert_link.delete(0, "end")
            self.alert_link.insert(0, link)
            self.alert_link.configure(state="readonly")
        for row in (self.alert_row, self.alert_test):
            for child in row.winfo_children():
                if isinstance(child, ttk.Button):
                    child.state(["!disabled" if obs is not None else "disabled"])

    # ------------------------------------------------------------ keeping up
    def refresh(self):
        channel = self.plugin.channel
        need, text = channel.status()
        self.points_status.configure(text=text, foreground=self.colors["ACCENT" if text.startswith("●") else "FG"])
        if need in ("connect", "permission", "own"):
            self.points_button.configure(text="Open Twitch")
            self.points_button.pack(side="left", padx=12)
        else:
            self.points_button.pack_forget()
        on = channel.twitch is not None and channel.twitch.connected()
        self.chat_status.configure(
            text="●  On: the Twitch plugin reads your chat" if on and channel.commands() else
            "Off. Turn one on below." if on else "This needs the Twitch plugin: turn it on in Settings › Plugins."
            if channel.twitch is None else "The Twitch plugin isn't connected to your chat now.",
            foreground=self.colors["ACCENT" if on and channel.commands() else "FG"])
        self._fill_rewards()
        self._show_words()
        self._show_link()


class RewardRow:
    """One reward on the Channel points page."""
    COLUMNS = (("REWARD", 170), ("POINTS", 62), ("PLAYS", 158), ("COOLDOWN", 102), ("PER STREAM", 88))

    @classmethod
    def heads(cls, parent):
        ttk.Frame(parent, width=26, height=1).pack(side="left")
        for text, width in cls.COLUMNS:
            box = ttk.Frame(parent, width=width, height=20)
            box.pack_propagate(False)
            box.pack(side="left", padx=(0, 6))
            ttk.Label(box, text=text, style="Section.TLabel").pack(side="left")

    def __init__(self, page, reward):
        self.page, self.plugin, self.reward = page, page.plugin, reward
        self._plays = []                # what's in the list: "all", "group:…" or "sound:…"
        row = self.frame = ttk.Frame(page.inside)
        row.pack(fill="x", pady=(0, 6))
        self.on = tk.BooleanVar(page.win, reward["on"])
        edge = ttk.Frame(row, width=26, height=28)
        edge.pack_propagate(False)
        edge.pack(side="left")
        ttk.Checkbutton(edge, variable=self.on, takefocus=0, command=self._turn).pack(side="left")
        widths = [width for _text, width in self.COLUMNS]

        def box(width):
            frame = ttk.Frame(row, width=width, height=28)
            frame.pack_propagate(False)
            frame.pack(side="left", padx=(0, 6))
            return frame
        self.title = page.entry(box(widths[0]), 10)
        self.cost = page.entry(box(widths[1]), 5)
        self.plays = ttk.Combobox(box(widths[2]), state="readonly", postcommand=self._fill_plays)
        self.cooldown = ttk.Combobox(box(widths[3]), state="readonly")
        self.most = ttk.Combobox(box(widths[4]), state="readonly")
        for widget in (self.title, self.cost, self.plays, self.cooldown, self.most):
            widget.pack(fill="both", expand=True)
            widget.bind("<MouseWheel>", page.wheel)
        for entry in (self.title, self.cost):
            for event in ("<Return>", "<FocusOut>"):
                entry.bind(event, lambda e: self.keep())
        for combo, chosen in ((self.plays, self._plays_chosen), (self.cooldown, self._cooldown_chosen),
                              (self.most, self._most_chosen)):
            combo.bind("<<ComboboxSelected>>", lambda e, f=chosen: (e.widget.selection_clear(), f()))
        away = tk.Label(row, text="✕", bg=page.colors["BG"], fg=page.colors["MUTED"], cursor="hand2", font=("Segoe UI", 10))
        away.pack(side="left", padx=4)
        away.bind("<Button-1>", lambda e: self.plugin.channel.remove(self.reward))

    def refresh(self):
        reward = self.reward = self.plugin.channel.get(self.reward["id"])
        self.on.set(reward["on"])
        focus = self.page.win.focus_get()
        for entry, value in ((self.title, reward["title"]), (self.cost, str(reward["cost"]))):
            if entry is not focus and entry.get() != value:
                entry.delete(0, "end")
                entry.insert(0, value)
        self._fill_plays()
        self.seconds = sorted({*COOLDOWNS, reward["cooldown"]})         # (on Twitch it can be any number)
        self.cooldown.configure(values=[waiting(s) for s in self.seconds])
        self.cooldown.current(self.seconds.index(reward["cooldown"]))
        self.times = sorted({*PER_STREAM, reward["most"]})
        self.most.configure(values=[times(n) for n in self.times])
        self.most.current(self.times.index(reward["most"]))

    def _fill_plays(self):
        sounds, channel, now = self.plugin.sounds, self.plugin.channel, self.reward["plays"]
        self._plays = ["all"] + ["group:" + g["name"] for g in sounds.groups] + \
            ["sound:" + s["id"] for s in sorted(sounds.all, key=lambda s: s["name"].casefold())]
        if now not in self._plays:
            self._plays.append(now)
        self.plays.configure(values=[channel.plays(p) for p in self._plays])
        self.plays.current(self._plays.index(now))

    def _turn(self):
        on = self.on.get()
        self.keep()
        self.plugin.channel.change(self.reward, on=on)

    def keep(self):
        """The name and the price, if Twitch accepts them."""
        reward, channel = self.reward, self.plugin.channel
        title = " ".join(self.title.get().split())[:LONGEST_NAME] or reward["title"]
        if title != reward["title"]:
            title = channel.free_title(title, reward["id"])
        digits = "".join(c for c in self.cost.get() if c in "0123456789")
        cost = min(int(digits[:9]), MOST_POINTS) if digits.strip("0") else reward["cost"]
        for entry, value in ((self.title, title), (self.cost, str(cost))):
            if entry.get() != value:
                entry.delete(0, "end")
                entry.insert(0, value)
        channel.change(reward, title=title, cost=cost)

    def _plays_chosen(self):
        plays = self._plays[self.plays.current()]
        self.keep()
        self.plugin.channel.change(self.reward, plays=plays)

    def _cooldown_chosen(self):
        self.plugin.channel.change(self.reward, cooldown=self.seconds[self.cooldown.current()])

    def _most_chosen(self):
        self.plugin.channel.change(self.reward, most=self.times[self.most.current()])
