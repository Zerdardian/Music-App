"""Example plugin: a starting point for new plugins (see ../README.md)."""

import os
import subprocess
import time
import tkinter as tk


def activate(api):
    api.add_sidebar_item("Example", lambda: open_window(api))
    api.add_song_menu_item("Show in Explorer", lambda paths: show_in_explorer(paths[0]))
    api.on("song_started", lambda song: remember(api, song))


def deactivate(api):
    api.log("turned off")       # windows, menu items and events are cleaned up by the app


def remember(api, song):
    """Keep the last 20 songs in the plugin's own settings file."""
    settings = api.load_settings({"played": []})
    played = [f"{time.strftime('%H:%M')}  {song['artist']} – {song['title']}"] + settings["played"]
    settings["played"] = played[:20]
    api.save_settings(settings)


def show_in_explorer(path):
    subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])


def open_window(api):
    colors = api.colors()
    win = api.open_window("Example plugin", "420x320")
    tk.Label(win, text="Example plugin", bg=colors["BG"], fg=colors["FG"],
             font=("Segoe UI", 14, "bold")).pack(anchor="w", padx=16, pady=(14, 4))
    song = api.current_song()
    now = f"Playing: {song['artist']} – {song['title']}" if song else "Nothing playing"
    tk.Label(win, text=now, bg=colors["BG"], fg=colors["MUTED"]).pack(anchor="w", padx=16)
    tk.Label(win, text="Songs played while this plugin was on:", bg=colors["BG"], fg=colors["FG"]
             ).pack(anchor="w", padx=16, pady=(12, 4))
    played = api.load_settings({"played": []})["played"]
    box = tk.Listbox(win, bg=colors["PANEL"], fg=colors["FG"], borderwidth=0, highlightthickness=0)
    box.pack(fill="both", expand=True, padx=16, pady=(0, 16))
    for line in played or ["(none yet)"]:
        box.insert("end", line)
