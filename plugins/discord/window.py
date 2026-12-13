"""The Discord status window: if it's connected, what others see now, and the choices."""

import os
import time
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageTk

from .connection import CONNECTED, OFF, WRONG

WIDTH = 460
LOGO = 84
TICKS = {"artist": "Show the artist",
         "album": "Show the album",
         "progress": "Show how far the song is",
         "paused": "Also show it while the music is paused (for 10 minutes)"}
LISTS = {"title": "The song's title", "artist": "The artist", "name": "The player's name"}


def clock(seconds):
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


class StatusWindow:
    def __init__(self, plugin):
        self.plugin = plugin
        api = plugin.api
        self.colors = colors = api.colors()
        win = self.win = api.open_window("Discord status", "520x475")
        win.resizable(False, False)
        win.transient(api.root)
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda e: self.close())
        page = ttk.Frame(win, padding=(26, 18, 26, 18))
        page.pack(fill="both", expand=True)

        self.on = tk.BooleanVar(win, plugin.settings["on"])
        ttk.Checkbutton(page, text="Show what I'm listening to on Discord", variable=self.on, takefocus=0,
                        command=lambda: plugin.change(on=self.on.get())).pack(anchor="w")
        self.state = ttk.Label(page, wraplength=WIDTH, justify="left")
        self.state.pack(anchor="w", pady=(8, 0))

        self._heading(page, "WHAT OTHERS SEE NOW")
        card = tk.Frame(page, bg=colors["PANEL"], height=LOGO + 28)
        card.pack(fill="x")
        card.pack_propagate(False)
        with Image.open(os.path.join(api.plugin_dir, "logo.png")) as image:
            self.picture = ImageTk.PhotoImage(image.convert("RGB").resize((LOGO, LOGO), Image.LANCZOS), master=win)
        self.logo = tk.Label(card, image=self.picture, bg=colors["PANEL"], borderwidth=0)
        self.words = tk.Frame(card, bg=colors["PANEL"])
        self.lines = [tk.Label(self.words, bg=colors["PANEL"], fg=colors[color], anchor="w",
                               font=("Segoe UI", 10, weight)) for color, weight in
                      (("FG", "bold"), ("FG", "normal"), ("MUTED", "normal"), ("MUTED", "normal"))]
        self.nothing = tk.Label(card, bg=colors["PANEL"], fg=colors["MUTED"], font=("Segoe UI", 10))

        self._heading(page, "WHAT TO SHOW")
        self.ticks = {}
        for key, label in TICKS.items():
            var = self.ticks[key] = tk.BooleanVar(win, plugin.settings[key])
            ttk.Checkbutton(page, text=label, variable=var, takefocus=0,
                            command=lambda k=key: plugin.change(**{k: self.ticks[k].get()})).pack(
                anchor="w", pady=(0, 4))
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(6, 0))
        ttk.Label(row, text="In the list of people, after “Listening to”").pack(side="left")
        self.list = ttk.Combobox(row, state="readonly", width=16, values=list(LISTS.values()))
        self.list.set(LISTS.get(plugin.settings["list"], ""))
        self.list.pack(side="right")
        self.list.bind("<<ComboboxSelected>>", self._list_chosen)
        ttk.Label(page, style="Muted.TLabel", wraplength=WIDTH, justify="left",
                  text="Nothing on your profile? In Discord, look in the settings under Activity Privacy, and turn "
                       "on sharing your activity.").pack(anchor="w", pady=(16, 0))
        self.refresh()

    @staticmethod
    def _heading(parent, text):
        ttk.Label(parent, text=text, style="Section.TLabel").pack(anchor="w", pady=(18, 6))

    def _list_chosen(self, event=None):
        self.plugin.change(list=list(LISTS)[self.list.current()])
        self.list.selection_clear()

    def refresh(self):
        connection, activity = self.plugin.connection, self.plugin.activity
        accent = False
        if not connection.application:
            text = "This plugin isn't ready to use yet: it has no Discord application."
        elif connection.state == OFF:
            text = "Turned off."
        elif connection.state == CONNECTED:
            text, accent = "●  Connected" + (f" as {connection.user}" if connection.user else ""), True
        elif connection.state == WRONG:
            text = f"Discord refused the connection: {connection.problem}. Trying again in a minute."
        else:
            text = "Discord isn't open on this PC. It connects by itself when you open it."
        self.state.configure(text=text, foreground=self.colors["ACCENT" if accent else "FG"])

        if activity is None or not accent:
            self.logo.pack_forget()
            self.words.pack_forget()
            self.nothing.configure(text="Nothing")
            self.nothing.pack(expand=True)
            return
        self.nothing.pack_forget()
        if not self.logo.winfo_manager():
            self.logo.pack(side="left", padx=14, pady=14)
            self.words.pack(side="left", fill="x", expand=True, padx=(0, 14))
        times = activity.get("timestamps")
        texts = [activity["details"], activity.get("state"), activity["assets"].get("large_text")]
        if times:
            length = (times["end"] - times["start"]) / 1000
            texts.append(f"{clock(min(max(time.time() - times['start'] / 1000, 0), length))} / {clock(length)}")
        texts = [text for text in texts if text]
        for index, label in enumerate(self.lines):
            if index < len(texts):
                label.configure(text=texts[index])
                label.pack(fill="x")
            else:
                label.pack_forget()

    def lift(self):
        self.win.deiconify()
        self.win.lift()
        self.win.focus_set()

    def close(self):
        self.plugin.window = None
        self.win.destroy()
