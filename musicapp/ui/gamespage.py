"""Settings › Games: music for a game (see gamemusic.py and core/games.py)."""

import json
import tkinter as tk
from tkinter import filedialog, ttk

from ..core import games as G
from .playlistfiles import _Dialog

COLORS = ("#d8507a", "#3f5fa0", "#c0a040", "#8a4bd8", "#3fa66b", "#3fa6a0", "#c8743c")
HOW = {"steam": "from Steam", "program": "its program", "twitch": "your Twitch category"}
WIDTH = 195                     # of the notes in the right column


class GamesPage:
    def __init__(self, settings, page):
        self.settings, self.app = settings, settings.app
        self.music = self.app.game_music
        columns = ttk.Frame(page)
        columns.pack(fill="both", expand=True)
        left = ttk.Frame(columns)
        left.pack(side="left", fill="both", expand=True, anchor="n")
        right = ttk.Frame(columns)
        right.pack(side="left", fill="y", anchor="n", padx=(22, 0))

        settings._section(left, "YOUR GAMES", first=True)
        self.rows = ttk.Frame(left)
        self.rows.pack(fill="x")
        ttk.Button(left, text="＋ Add a game (choose its program)…", command=self._add).pack(anchor="w", pady=(10, 4))
        ttk.Label(left, style="Muted.TLabel", wraplength=360, justify="left",
                  text="Games appear here by themselves the first time you play them. A soundtrack you have (from Steam or "
                       "your own folders) is chosen for its game by name; change it if it guessed wrong.").pack(anchor="w")

        rules = self.music.store.rules
        settings._section(right, "WHEN A GAME STARTS", first=True)
        self.on_var = tk.BooleanVar(page, rules["on"])
        ttk.Checkbutton(right, text="Play the music of the game", variable=self.on_var,
                        command=lambda: self._rule("on", self.on_var.get())).pack(anchor="w")
        self.if_box = self._choice(right, "If something is playing", G.IF_PLAYING, "if_playing")
        self.shuffle_var = tk.BooleanVar(page, rules["shuffle"])
        ttk.Checkbutton(right, text="Shuffled", variable=self.shuffle_var,
                        command=lambda: self._rule("shuffle", self.shuffle_var.get())).pack(anchor="w", pady=(6, 0))
        self.volume_box = self._choice(right, "Volume", G.VOLUME, "volume")
        settings._section(right, "WHEN THE GAME CLOSES")
        self.after_box = self._choice(right, "Then", G.AFTER, "after")
        settings._section(right, "NOW")
        self.now_label = ttk.Label(right, text="", wraplength=WIDTH, justify="left")
        self.now_label.pack(anchor="w")
        settings._section(right, "HOW IT KNOWS")
        ttk.Label(right, style="Muted.TLabel", wraplength=WIDTH, justify="left",
                  text="Steam tells which of its games runs. For other games the player looks every few seconds which "
                       "programs run. While you're live, your Twitch category counts too. Nothing is sent anywhere.\n\n"
                       "Up next (such as song requests) still goes first; the game's music comes after it. Starting soon, "
                       "Break and the end of a stream choose their own music. For League, Stream helper's music settings "
                       "decide.").pack(anchor="w")
        page.bind("<Map>", lambda e: self.refresh(), add="+")
        self.refresh()

    def _choice(self, parent, label, values, rule):
        ttk.Label(parent, text=label).pack(anchor="w", pady=(8, 2))
        box = ttk.Combobox(parent, state="readonly", width=27, values=[v for _, v in values])
        box.set(dict(values)[self.music.store.rules[rule]])
        box.pack(anchor="w")
        box.bind("<<ComboboxSelected>>", lambda e: self._rule(rule, next(k for k, v in values if v == box.get())))
        return box

    def _rule(self, name, value):
        self.music.store.set_rule(name, value)

    # ------------------------------------------------------------ the games
    def _choices(self, key, game):
        app = self.app
        found = self.music.soundtrack_of(game["name"])
        out = [("auto", f"Its soundtrack: {found[2]}" if found else "Its soundtrack (none found)")]
        if game["name"] in G.HELPER:
            out.append(("helper", "Stream helper decides"))
        out.append(("none", "Nothing"))
        music = game.get("music", "auto")
        if music.startswith("album:"):
            album = json.loads(music[6:])
            out.append((music, f"Album: {album[2]}"))
        out.append(("pick", "Another album…"))
        out += [(f"list:{n}", f"Playlist: {n}") for n in app.playlists]
        out += [(f"smart:{n}", f"Smart playlist: {n}") for n in app.smart]
        out += [(f"mood:{n}", f"Mood: {n}") for n in app.moods.names]
        return out

    def refresh(self):
        if not self.rows.winfo_exists():
            return
        for child in self.rows.winfo_children():
            child.destroy()
        store = self.music.store
        games = sorted(store.games.items(), key=lambda kv: -kv[1].get("first", 0))
        if not games:
            ttk.Label(self.rows, style="Muted.TLabel", text="No games yet: start one, or add its program below.").pack(anchor="w")
        palette = self.app._palette
        for i, (key, game) in enumerate(games):
            row = ttk.Frame(self.rows)
            row.pack(fill="x", pady=3)
            tk.Label(row, text=game["name"][:1].upper(), width=3, bg=COLORS[i % len(COLORS)], fg="#ffffff",
                     font=("Segoe UI Semibold", 11)).pack(side="left", ipady=4)
            text = ttk.Frame(row)
            text.pack(side="left", padx=(10, 0), fill="x", expand=True)
            name = game["name"] if len(game["name"]) <= 24 else game["name"][:23] + "…"
            ttk.Label(text, text=name, font=("Segoe UI Semibold", 10)).pack(anchor="w")
            ttk.Label(text, text=HOW.get(game.get("how"), ""), style="Muted.TLabel").pack(anchor="w")
            ttk.Button(row, text="✕", width=3, command=lambda k=key: self.music.remove(k)).pack(side="right", padx=(6, 0))
            choices = self._choices(key, game)
            box = ttk.Combobox(row, state="readonly", width=22, values=[v for _, v in choices])
            labels = dict(choices)
            box.set(labels.get(game.get("music", "auto"), labels["auto"]))
            box.pack(side="right")
            box.bind("<<ComboboxSelected>>", lambda e, k=key, b=box, c=choices: self._music_chosen(k, b, c))
        now = self.music.game
        if now is None:
            self.now_label.configure(text="No game runs now.")
        else:
            playing = self.music.playing
            self.now_label.configure(text=f"{now[1]} ({HOW.get(now[2], '')})" + (
                " · its music plays" if playing else " · the music stays as it is"))
        del palette

    def _music_chosen(self, key, box, choices):
        value = next(k for k, v in choices if v == box.get())
        if value == "pick":
            album = AlbumPicker(self.app, self.music.store.games[key]["name"]).ask()
            if album is None:
                self.refresh()
                return
            value = "album:" + json.dumps(list(album))
        self.music.set_music(key, value)

    def _add(self):
        path = filedialog.askopenfilename(parent=self.settings.win, title="The program of the game",
                                          filetypes=[("Programs", "*.exe")])
        if path:
            self.music.add_program(path)


class AlbumPicker(_Dialog):
    """Another album… : any album of the library, found by typing."""

    def __init__(self, app, game):
        super().__init__(app, f"The music of {game}")
        self.albums = sorted((k for k in app.album_rows if isinstance(k, tuple) and len(k) == 3), key=lambda k: (k[2].casefold(), k[1].casefold()))
        c = self.colors
        self.var = tk.StringVar(self.win, game)
        entry = tk.Entry(self.page, textvariable=self.var, width=48, bg=c["PANEL"], fg=c["FG"], insertbackground=c["FG"],
                         relief="flat", font=("Segoe UI", 10), highlightthickness=1, highlightbackground=c["TRACK_BG"],
                         highlightcolor=c["ACCENT"])
        entry.pack(fill="x", ipady=3)
        entry.focus_set()
        self.box = tk.Listbox(self.page, height=14, width=60, bg=c["PANEL"], fg=c["FG"], selectbackground=c["TRACK_BG"],
                              selectforeground=c["ACCENT"], borderwidth=0, highlightthickness=0, activestyle="none",
                              exportselection=False)
        self.box.pack(fill="both", expand=True, pady=(8, 0))
        self.box.bind("<Double-Button-1>", lambda e: self.done())
        self.var.trace_add("write", lambda *a: self._fill())
        self.buttons("Choose")
        self._fill()

    def _fill(self):
        words = G.simple(self.var.get()).split()
        self.shown = [k for k in self.albums if all(w in G.simple(f"{k[2]} {k[1]}") for w in words)][:300]
        if not self.shown and words:
            self.shown = [k for k in self.albums if any(w in G.simple(k[2]) for w in words)][:300]
        self.box.delete(0, "end")
        for key in self.shown:
            self.box.insert("end", f"  {key[2]}  ·  {key[1]}" if key[1] else f"  {key[2]}")
        if self.shown:
            self.box.selection_set(0)

    def done(self):
        chosen = self.box.curselection()
        if not chosen:
            return
        self.result = self.shown[chosen[0]]
        self.close_with_result()

    def close_with_result(self):
        result = self.result
        self.close()
        self.result = result
