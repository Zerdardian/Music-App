"""Example plugin: a starting point for new plugins (see ../README.md)."""

import os
import subprocess
import time
import tkinter as tk


def activate(api):
    if hasattr(api, "add_settings"):    # the player is 1.18.3 or newer: a page in Settings › Plugins
        api.add_settings(["Example"], lambda host: build_page(api, host.frames[0]))
    else:
        api.add_sidebar_item("Example", lambda: open_window(api))
    api.add_song_menu_item("Show in Explorer", lambda paths: show_in_explorer(paths[0]))
    api.on("song_started", lambda song: remember(api, song))
    if hasattr(api, "add_block"):       # the player is 1.16.0 or newer
        api.add_block("clock", "Clock", lambda block: build_clock(api, block), place="side", height=96)


def deactivate(api):
    api.log("turned off")       # windows, menu items and events are cleaned up by the app


def remember(api, song):
    """Keep the last 20 songs in the plugin's own settings file."""
    settings = api.load_settings({"played": []})
    played = [f"{time.strftime('%H:%M')}  {song['artist']} – {song['title']}"] + settings["played"]
    settings["played"] = played[:20]
    api.save_settings(settings)


def build_clock(api, block):
    """A block in the player: the time, and the songs you played. This runs again each time the block
    gets another place, so everything it needs is made here."""
    colors, fonts = api.colors(), api.fonts()
    clock = tk.Label(block.frame, bg=block.bg, fg=colors["FG"], font=fonts["large"], anchor="w", bd=0, pady=0)
    clock.pack(fill="x")
    day = tk.Label(block.frame, bg=block.bg, fg=colors["MUTED"], font=fonts["small"], anchor="w", bd=0, pady=0)
    day.pack(fill="x")
    songs = None
    if block.place == "side":           # there it's high enough for a list
        songs = tk.Label(block.frame, bg=block.bg, fg=colors["FG"], font=fonts["small"], anchor="nw", justify="left",
                         padx=0)
        songs.pack(fill="both", expand=True, pady=(12, 0))

    def tick():
        now = time.localtime()
        clock.configure(text=time.strftime("%H:%M", now))
        day.configure(text=f"{time.strftime('%A', now)} {now.tm_mday} {time.strftime('%B', now)}")
        block.after(1000, tick)         # stops by itself when the block is gone

    def show_songs(_song=None):
        played = api.load_settings({"played": []})["played"]
        block.info(f"last song {played[0][:5]}" if played else "")
        if songs is not None:
            songs.configure(text="\n".join(played) or "The songs you play appear here.")

    tick()
    show_songs()
    block.on("song_started", show_songs)


def show_in_explorer(path):
    subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])


def build_page(api, page):
    """Its page in Settings. (Settings gives it the title, and the page is made each time Settings opens.)"""
    colors = api.colors()
    song = api.current_song()
    now = f"Playing: {song['artist']} – {song['title']}" if song else "Nothing playing"
    tk.Label(page, text=now, bg=colors["BG"], fg=colors["MUTED"]).pack(anchor="w")
    tk.Label(page, text="Songs played while this plugin was on:", bg=colors["BG"], fg=colors["FG"]
             ).pack(anchor="w", pady=(12, 4))
    played = api.load_settings({"played": []})["played"]
    box = tk.Listbox(page, bg=colors["PANEL"], fg=colors["FG"], borderwidth=0, highlightthickness=0)
    box.pack(fill="both", expand=True)
    for line in played or ["(none yet)"]:
        box.insert("end", line)


def open_window(api):
    """The same in a window of its own, for players before 1.18.3."""
    win = api.open_window("Example plugin", "420x320")
    page = tk.Frame(win, bg=api.colors()["BG"], padx=16, pady=14)
    page.pack(fill="both", expand=True)
    build_page(api, page)
