"""Three of the pages in Settings: Scenes (what the music does at each scene in OBS), Scene switches (going to a scene by
itself) and Styles (a look to choose)."""

import os
import re
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from PIL import Image, ImageDraw, ImageFont, ImageTk

from . import scenes as S
from .styles import PARTS, READY, STYLE_OF, with_own

HERE = os.path.dirname(os.path.abspath(__file__))
OWN = ("own_style", "countdown_own_style", "queue_own_style", "big_own_style",      # settings
       "alert_own_style", "events_own_style", "eventlist_own_style", "chat_own_style", "poll_own_style", "credits_own_style", "league_own_style", "leaguealerts_own_style",
       "wall_own_style")
WIDTH = 570                     # of longer texts
VOLUMES = (None, 100, 90, 80, 70, 60, 50, 40, 30, 20, 10, 0)
FADES = {0: "None: to the very end", 3: "The last 3 seconds", 5: "The last 5 seconds", 8: "The last 8 seconds",
         12: "The last 12 seconds", 20: "The last 20 seconds"}
WAITS = {3: "3 seconds", 5: "5 seconds", 10: "10 seconds", 20: "20 seconds", 30: "30 seconds", 60: "1 minute"}
STATES = {"connecting": "Connecting…", "connected": "●  Connected to OBS",
          "waiting": "OBS isn't open, or its WebSocket server is off. It connects by itself.",
          "password": "OBS says the password is wrong. Copy it from OBS again.", "off": "Off"}
TILE = (148, 49)                # pixels of a picture on the Styles page


class Scroller(ttk.Frame):
    """A part of a page that can be higher than the page."""

    def __init__(self, parent, colors):
        super().__init__(parent)
        self.canvas = tk.Canvas(self, bg=colors["BG"], bd=0, highlightthickness=0, height=10)
        self.bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.bar.set, yscrollincrement=20)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inside = ttk.Frame(self.canvas)
        self._id = self.canvas.create_window(0, 0, anchor="nw", window=self.inside)
        self.inside.bind("<Configure>", lambda e: self._fit())
        self.canvas.bind("<Configure>", lambda e: self._fit())
        self.wheel(self.canvas)

    def _fit(self):
        self.canvas.itemconfigure(self._id, width=self.canvas.winfo_width())
        high = self.inside.winfo_reqheight()
        self.canvas.configure(scrollregion=(0, 0, 1, high))
        if (high > self.canvas.winfo_height() > 1) != bool(self.bar.winfo_manager()):
            if self.bar.winfo_manager():
                self.bar.pack_forget()
            else:
                self.bar.pack(side="right", fill="y", before=self.canvas)

    def _turn(self, event):
        if self.inside.winfo_reqheight() > self.canvas.winfo_height():
            self.canvas.yview_scroll(-3 if event.delta > 0 else 3, "units")
        return "break"

    def wheel(self, widget):
        """The mouse wheel also works over this, and what's in it."""
        widget.bind("<MouseWheel>", self._turn)
        for child in widget.winfo_children():
            self.wheel(child)


class ScenesPage:
    def __init__(self, plugin, page, win):
        self.plugin, self.scenes, self.api, self.win = plugin, plugin.scenes, plugin.api, win
        self.colors = plugin.api.colors()
        self._shown, self._boxes, self._marks = None, {}, {}
        settings = plugin.settings
        self.on = tk.BooleanVar(win, settings["scenes_on"])
        ttk.Checkbutton(page, text="Let the music follow my scenes in OBS", variable=self.on, takefocus=0,
                        command=self._turn).pack(anchor="w")
        self.status = ttk.Label(page, style="Muted.TLabel", wraplength=WIDTH)
        self.status.pack(anchor="w", padx=(22, 0), pady=(4, 8))

        bottom = ttk.Frame(page)            # packed before the scenes, so it stays visible
        bottom.pack(side="bottom", fill="x")
        for key, text in (("scenes_back", "Go back to the music from before when I leave a scene with its own list or song"),
                          ("scenes_live", "Only while I'm streaming")):
            self._tick(bottom, key, text)
        ttk.Label(bottom, text="CONNECTION", style="Section.TLabel").pack(anchor="w", pady=(14, 4))
        ttk.Label(bottom, style="Muted.TLabel", wraplength=WIDTH + 40, justify="left",
                  text="In OBS: Tools › WebSocket Server Settings. Tick “Enable WebSocket server”, click “Show Connect "
                       "Info”, and copy the password. The player only reads which scene is on and whether you're "
                       "streaming. It only starts or ends your stream if you chose that.").pack(anchor="w")
        row = ttk.Frame(bottom)
        row.pack(anchor="w", pady=(8, 0))
        self.password = tk.StringVar(win, plugin.scenes.password)
        self.port = tk.StringVar(win, str(settings["scenes_port"]))
        self._entry(row, self.password, 26, show="•").pack(side="left")
        ttk.Label(row, text="Port", style="Muted.TLabel").pack(side="left", padx=(12, 6))
        self._entry(row, self.port, 6).pack(side="left")
        ttk.Button(row, text="Connect", takefocus=0, command=self._connect).pack(side="left", padx=10)

        self.list = Scroller(page, self.colors)
        self.list.pack(fill="both", expand=True, pady=(0, 8))
        self.refresh()

    def _tick(self, parent, key, text):
        var = tk.BooleanVar(self.win, self.plugin.settings[key])

        def changed():
            self.plugin.change(**{key: var.get()})
            if key == "scenes_live":
                self.scenes.live_changed()
        ttk.Checkbutton(parent, text=text, variable=var, takefocus=0, command=changed).pack(anchor="w", pady=(3, 0))

    def _entry(self, parent, var, width, **more):
        c = self.colors
        box = tk.Frame(parent, bg=c["PANEL"])
        entry = tk.Entry(box, textvariable=var, width=width, bg=c["PANEL"], fg=c["FG"], insertbackground=c["FG"],
                         relief="flat", font=("Segoe UI", 10), **more)
        entry.pack(padx=8, pady=5)
        entry.bind("<Return>", lambda e: self._connect())
        return box

    def _turn(self):
        self.plugin.change(scenes_on=self.on.get())
        self.scenes.looking = False
        self._connect()

    def _connect(self):
        port = self.port.get().strip()
        port = int(port) if port.isdigit() and 0 < int(port) < 65536 else S.PORT
        self.port.set(str(port))
        if port != self.plugin.settings["scenes_port"]:
            self.plugin.change(scenes_port=port)
        self.scenes.connect(self.password.get().strip())

    # ------------------------------------------------------------ the scenes
    def refresh(self):
        scenes, settings = self.scenes, self.plugin.settings
        on = scenes.state == "connected"
        self.status.configure(text=STATES[scenes.state] if settings["scenes_on"] else
                              "Another list, or softer music, at each scene. Fill in the password of OBS below, and tick this.",
                              foreground=self.colors["ACCENT" if on else "MUTED"])
        names = list(scenes.names) or list(settings["scenes"])
        rows = {n: scenes.row(n) for n in names}        # (with the names: a list or a song can be gone meanwhile)
        about = (names, {n: (row, self._music(row), bool(row["song"] and self.api.song(row["song"]))) for n, row in rows.items()})
        if about == self._shown:
            self._mark()
            return
        before, self._shown = self._shown, about
        at = self.list.canvas.yview()[0]
        if before is not None and before[0] == names:       # only what's different: making them all takes a while
            for name in names:
                if before[1][name] != about[1][name]:
                    self._scene(name, rows[name])
        else:
            self._all(names)
        self._mark()
        self.list.update_idletasks()
        self.list.canvas.yview_moveto(at)

    def _all(self, names):
        for child in self.list.inside.winfo_children():
            child.destroy()
        self._boxes.clear()
        self._marks.clear()
        if names:
            head = ttk.Frame(self.list.inside)
            head.pack(fill="x", padx=(12, 10), pady=(0, 4))
            for text, width in (("VOLUME", 98), ("MUSIC", 232)):
                box = ttk.Frame(head, width=width, height=18)
                box.pack_propagate(False)
                box.pack(side="right", padx=(8, 0))
                ttk.Label(box, text=text, style="Section.TLabel").pack(anchor="w")
            ttk.Label(head, text="SCENE IN OBS", style="Section.TLabel").pack(anchor="w")
        for name in names:
            box = self._boxes[name] = tk.Frame(self.list.inside, bg=self.colors["PANEL"])
            box.pack(fill="x", pady=(0, 2))
            self._scene(name, self.scenes.row(name))

    def _mark(self):
        """Show which one is on now."""
        c = self.colors
        for name, (edge, title) in self._marks.items():
            now, row = name == self.scenes.now, self.scenes.row(name)
            quiet = row["music"] == S.LEAVE and row["volume"] is None
            edge.configure(bg=c["ACCENT" if now else "PANEL"])
            title.configure(text=name + ("  · now" if now else ""), fg=c["ACCENT" if now else "MUTED" if quiet else "FG"])

    def _scene(self, name, row):
        c, box = self.colors, self._boxes[name]
        for child in box.winfo_children():
            child.destroy()
        edge = tk.Frame(box, bg=c["PANEL"], width=3)
        edge.pack(side="left", fill="y")
        page = tk.Frame(box, bg=c["PANEL"])
        page.pack(side="left", fill="x", expand=True, padx=(9, 10), pady=5)
        line = tk.Frame(page, bg=c["PANEL"])
        line.pack(fill="x")
        self._button(line, "Leave it" if row["volume"] is None else f"{row['volume']}%", 98,
                     lambda b: self._volume_menu(b, name)).pack(side="right", padx=(8, 0))
        self._button(line, self._music(row), 232, lambda b: self._music_menu(b, name)).pack(side="right", padx=(8, 0))
        title = tk.Label(line, bg=c["PANEL"], anchor="w", font=("Segoe UI", 10))
        title.pack(side="left", fill="x")
        self._marks[name] = (edge, title)
        if row["music"] in (S.LAST, S.STOP):
            self._end(page, name, row)
        self.list.wheel(box)

    def _button(self, parent, text, width, menu):
        box = tk.Frame(parent, width=width, height=30, bg=self.colors["PANEL"])
        box.pack_propagate(False)
        button = ttk.Button(box, text=text + "  ▾", style="Eq.TButton", takefocus=0)
        button.configure(command=lambda: menu(button))
        button.pack(fill="both", expand=True)
        return box

    def _music(self, row):
        if row["music"] == S.LIST:
            name = self.api.list_name(row["list"])
            text = f"Play: {name}" if name else "A list that's gone"
            return text if len(text) < 30 else text[:28] + "…"
        return {S.LEAVE: "Leave it as it is", S.PAUSE: "Pause", S.LAST: "One last song, then stop",
                S.STOP: "Fade out and stop"}[row["music"]]

    def _menu(self, button, menu):
        button.menu = menu
        menu.tk_popup(button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())

    def _volume_menu(self, button, name):
        menu = tk.Menu(self.win, tearoff=0)
        for volume in VOLUMES:
            text = "Leave it" if volume is None else f"{volume}%" + (" (your own volume)" if volume == 100 else "")
            menu.add_command(label=text, command=lambda v=volume: self._change(name, volume=v))
        self._menu(button, menu)

    def _music_menu(self, button, name):
        menu = tk.Menu(self.win, tearoff=0)
        menu.add_command(label="Leave it as it is", command=lambda: self._change(name, music=S.LEAVE))
        lists = tk.Menu(menu, tearoff=0)
        self.api.list_menu(self.win, lambda chosen: self._change(name, music=S.LIST, list=chosen), lists)
        menu.add_cascade(label="Play", menu=lists)
        for kind, text in ((S.PAUSE, "Pause"), (S.LAST, "One last song, then stop"), (S.STOP, "Fade out and stop")):
            menu.add_command(label=text, command=lambda k=kind: self._change(name, music=k))
        self._menu(button, menu)

    def _change(self, name, **what):
        self.scenes.change(name, **what)
        self.refresh()

    def _end(self, page, name, row):
        """The last song, how it fades out, and ending the stream."""
        c = self.colors
        tk.Frame(page, bg=c["TRACK_BG"], height=1).pack(fill="x", pady=(6, 6))

        def line():
            frame = tk.Frame(page, bg=c["PANEL"])
            frame.pack(fill="x", pady=1)
            return frame

        def label(parent, text):
            return tk.Label(parent, text=text, bg=c["PANEL"], fg=c["MUTED"], font=("Segoe UI", 9))

        def choice(texts, key):
            """A menu under a button for one setting of this scene."""
            def show(button):
                menu = tk.Menu(self.win, tearoff=0)
                for value, text in texts.items():
                    menu.add_command(label=text, command=lambda v=value: self._change(name, **{key: v}))
                self._menu(button, menu)
            return show

        def song_menu(button):
            menu = tk.Menu(self.win, tearoff=0)
            menu.add_command(label="The song that's playing then", command=lambda: self._change(name, song=None))
            menu.add_command(label="Always this song…", command=pick)
            self._menu(button, menu)

        def pick():
            path = self.api.choose_song(self.win, "Choose your last song")
            if path:
                self._change(name, song=path)

        if row["music"] == S.LAST:
            song = self.api.song(row["song"]) if row["song"] else None
            title = "The song that's playing then" if row["song"] is None else \
                f"Always “{song['title']}”" if song else "A song that's gone"
            first, second = line(), line()
            self._button(first, title if len(title) < 44 else title[:42] + "…", 338, song_menu).pack(side="right")
            label(first, "The last song is").pack(side="left")
            self._button(second, FADES.get(row["fade"], f"{row['fade']} seconds"), 338,
                         choice(FADES, "fade")).pack(side="right")
            label(second, "Fade out").pack(side="left")
        third = line()
        if row["end"]:
            self._button(third, WAITS.get(row["wait"], f"{row['wait']} seconds"), 98, choice(WAITS, "wait")).pack(side="right")
            label(third, "after the music has stopped, wait").pack(side="right", padx=8)
        var = page.end = tk.BooleanVar(self.win, row["end"])
        tk.Checkbutton(third, text="Then also end my stream in OBS", variable=var, bg=c["PANEL"], fg=c["FG"],
                       activebackground=c["PANEL"], activeforeground=c["FG"], selectcolor=c["BG"], bd=0, highlightthickness=0,
                       font=("Segoe UI", 10), takefocus=0, padx=0,
                       command=lambda: self._change(name, end=var.get())).pack(side="left")


# ---------------------------------------------------------------- styles
def draw_mine(css, size):
    """About how a style of the user looks: its background and edge, with the standard shape."""
    text = css.get("song") or css.get("countdown") or ""
    blocks = " ".join(re.findall(r"#panel\s*\{([^}]*)\}", text))

    def found(what):
        """The colours in the last line about it that has any."""
        form = r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b|rgba?\((?:[\d.]+[\s,/]*){3,4}\)"
        lines = [re.findall(form, line) for line in re.findall(what + r"[^;}]*", blocks)]
        return [color(c) for c in next(filter(None, reversed(lines)), [])]

    def color(c):
        if c[0] == "#":
            return c if len(c) == 7 else "#" + "".join(ch * 2 for ch in c[1:])
        r, g, b, *a = [float(n) for n in re.findall(r"\d*\.?\d+", c)]
        a = min(1.0, a[0] if a else 1.0)        # see-through: mixed with what's behind it
        return "#%02x%02x%02x" % tuple(round(min(255, v) * a + w * (1 - a)) for v, w in zip((r, g, b), (102, 97, 93)))
    k = 2                               # drawn larger, so it's smooth
    w, h = size[0] * k, size[1] * k
    ramp = Image.linear_gradient("L").rotate(90)
    image = Image.composite(Image.new("RGB", (w, h), "#97724f"), Image.new("RGB", (w, h), "#35506b"), ramp.resize((w, h)))
    colors = found("background") or ["#2e1420"]
    edge = found("border")
    box = (round(w * .12), round(h * .12), round(w * .88), round(h * .88))
    radius = round(h * .12)
    mask = Image.new("L", (w, h))
    ImageDraw.Draw(mask).rounded_rectangle(box, radius, fill=255)
    panel = Image.new("RGB", (w, h), colors[0])
    if len(colors) > 1:
        panel = Image.composite(Image.new("RGB", (w, h), colors[-1]), panel, ramp.resize((w, h)))
    image.paste(panel, mask=mask)
    draw = ImageDraw.Draw(image)
    if edge:
        draw.rounded_rectangle(box, radius, outline=edge[0], width=3 * k)
    x, y, side = box[0] + 8 * k, box[1] + 8 * k, box[3] - box[1] - 16 * k
    draw.rounded_rectangle((x, y, x + side, y + side), 4 * k, fill="#5b74c9")
    x += side + 10 * k
    font = ImageFont.truetype("segoeuib.ttf", 15 * k)
    draw.text((x, y), "Song title", font=font, fill="white")
    draw.text((x, y + 20 * k), "Artist", font=font.font_variant(size=11 * k), fill="#dddddd")
    draw.rounded_rectangle((x, y + side - 6 * k, box[2] - 14 * k, y + side - 2 * k), 2 * k, fill="#a0a0a0")
    return image.resize(size, Image.LANCZOS)


class SwitchesPage:
    NONE = "Don't switch"
    ROWS = (("switch_soon", "When “Starting soon…” starts",
             "If the player also starts your stream, it never starts in another scene than this one."),
            ("switch_start", "When its countdown ends",
             "Such as the scene with your game. “Stop this” doesn't switch."),
            ("switch_break", "During a break",
             "“I'm back” goes back to the scene from before, unless you went to another one yourself."))

    def __init__(self, plugin, page, win, show_scenes):
        self.plugin, self.scenes = plugin, plugin.scenes
        self.colors = plugin.api.colors()
        ttk.Label(page, wraplength=WIDTH, justify="left",
                  text="The player can go to a scene in OBS by itself, so you can't forget it. It does that whether you're "
                       "live or not.").pack(anchor="w")
        self.status = ttk.Label(page, style="Muted.TLabel", wraplength=WIDTH)
        self.status.pack(anchor="w", pady=(10, 0))
        self.connect = ttk.Button(page, text="Connect with OBS…", takefocus=0, command=show_scenes)
        self.boxes, self._shown = {}, {}
        for key, label, about in self.ROWS:
            row = ttk.Frame(page)
            row.pack(fill="x", pady=(18, 0))
            ttk.Label(row, text=label).pack(side="left")
            box = self.boxes[key] = ttk.Combobox(row, state="readonly", width=30)
            box.pack(side="right")
            box.bind("<<ComboboxSelected>>", lambda e, k=key: self._chosen(k))
            ttk.Label(page, text=about, style="Muted.TLabel", wraplength=WIDTH, justify="left").pack(anchor="w", pady=(2, 0))
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(18, 0))
        ttk.Label(row, text="Mute this microphone").pack(side="left")
        self.mic = ttk.Combobox(row, state="readonly", width=30)
        self.mic.pack(side="right")
        self.mic.bind("<<ComboboxSelected>>", lambda e: self._chose_mic())
        ttk.Label(page, style="Muted.TLabel", wraplength=WIDTH, justify="left",
                  text="During “Starting soon…” and a break, and on again when they're over. If you muted it yourself already, it stays "
                       "muted.").pack(anchor="w", pady=(2, 0))
        ttk.Label(page, style="Muted.TLabel", wraplength=WIDTH, justify="left",
                  text="If the music follows your scenes too, it also does that after these switches. Only a break with its "
                       "own list keeps that list.").pack(anchor="w", pady=(24, 0))
        self._mics = None
        self.refresh()
        plugin.effects.look(lambda: self.mic.winfo_exists() and self.refresh())     # (which microphones there are)

    def _chose_mic(self):
        at = self.mic.current()
        self.plugin.change(mute_mic=self._mics[at - 1] if at > 0 else "")
        self.mic.selection_clear()
        self.refresh()

    def _chosen(self, key):
        at = self.boxes[key].current()
        self.plugin.switches.change(key, self._shown[key][0][at - 1] if at > 0 else "")
        self.boxes[key].selection_clear()
        self.refresh()

    def refresh(self):
        scenes = self.scenes
        ready = self.plugin.settings["scenes_on"] or bool(scenes.password)
        on = scenes.state == "connected"
        self.status.configure(text=STATES[scenes.state] if scenes.state != "off" else
                              "" if ready else "First connect with OBS, on the Scenes page.",
                              foreground=self.colors["ACCENT" if on else "MUTED"])
        if ready == bool(self.connect.winfo_manager()):
            self.connect.pack_forget() if ready else self.connect.pack(anchor="w", pady=(8, 0), after=self.status)
        for key, box in self.boxes.items():
            chosen = self.plugin.settings[key]
            names = list(scenes.names)
            gone = bool(chosen) and chosen not in names
            if gone:
                names.append(chosen)
            shown = (names, chosen, gone and on, ready)
            if self._shown.get(key) == shown:
                continue
            self._shown[key] = shown
            box.configure(values=[self.NONE] + [n + " (not in OBS)" if n == chosen and gone and on else n for n in names],
                          state="readonly" if ready else "disabled")
            box.current(names.index(chosen) + 1 if chosen else 0)
        chosen = self.plugin.settings["mute_mic"]
        mics = self.plugin.switches.mics()
        if chosen and chosen not in mics:
            mics.append(chosen)
        if self._mics != mics:
            self._mics = mics
            self.mic.configure(values=["Don't mute"] + mics)
        self.mic.configure(state="readonly" if ready else "disabled")
        self.mic.current(mics.index(chosen) + 1 if chosen else 0)


# The sources that can have a style of their own, see styles.STYLE_OF.
SOURCES = {"song": "The song", "countdown": "The countdown", "queue": "The queue", "big": "The big screen", "chat": "The chat",
           "alert": "Alerts of sounds", "events": "Alerts of the stream", "eventlist": "The events list",
           "poll": "Polls and predictions", "credits": "The credits",
           "leaguealerts": "League alerts", "goal": "Goals"}


class StylesPage:
    def __init__(self, plugin, page, win, show_styling, window):
        self.plugin, self.styles, self.win, self.show_styling, self.window = plugin, plugin.styles, win, show_styling, window
        self.colors = plugin.api.colors()
        self.tiles, self.pictures = {}, {}
        ttk.Label(page, style="Muted.TLabel", wraplength=WIDTH + 40, justify="left",
                  text="Click a style to use it for everything, or give a source one of its own under it. It shows in OBS right away. "
                       "Your own CSS on the Styling page always comes on top.").pack(anchor="w", pady=(0, 8))
        row = ttk.Frame(page)
        row.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Button(row, text="Save my CSS as a style…", style="Accent.TButton", takefocus=0, command=self._save).pack(
            side="left")
        ttk.Button(row, text="Add one from a file…", takefocus=0, command=self._open).pack(side="left", padx=8)
        self.note = ttk.Label(row, style="Muted.TLabel", text="Right-click one of yours for more", wraplength=230,
                              justify="left")
        self.note.pack(side="left", padx=4)
        self.list = Scroller(page, self.colors)
        self.list.pack(fill="both", expand=True)
        self._build()

    def _build(self):
        box = self.list.inside
        for child in box.winfo_children():
            child.destroy()
        self.tiles.clear()
        self._group(box, "FOR EVERYTHING", [(sid, name, about) for sid, (name, about, _css) in READY.items()])
        if self.styles.mine:
            self._group(box, "MY STYLES", [(sid, style["name"], style["made"]) for sid, style in self.styles.mine.items()])
        ttk.Label(box, text="OR ONE OF ITS OWN", style="Section.TLabel").pack(anchor="w", pady=(4, 6))
        for part, name in SOURCES.items():
            row = ttk.Frame(box)
            row.pack(fill="x", pady=(0, 5))
            ttk.Label(row, text=name, width=19).pack(side="left")
            self.window.style_box(row, part, 27).pack(side="left")
            if part != "goal":          # (each goal has a link of its own, in Stream helper)
                self.window._always_button(row, part).pack(side="right", padx=(12, 10))
        self.list.wheel(box)
        self.refresh()

    def _group(self, box, title, styles):
        ttk.Label(box, text=title, style="Section.TLabel").pack(anchor="w", pady=(4, 6))
        grid = ttk.Frame(box)
        grid.pack(anchor="w", pady=(0, 8))
        for i, (sid, name, about) in enumerate(styles):
            self._tile(grid, sid, name, about).grid(row=i // 4, column=i % 4, padx=(0, 6), pady=(0, 6))

    def _picture(self, sid):
        if sid in READY:
            with Image.open(os.path.join(HERE, "pictures", sid + ".png")) as image:
                return ImageTk.PhotoImage(image.convert("RGB").resize(TILE, Image.LANCZOS), master=self.win)
        return ImageTk.PhotoImage(draw_mine(self.styles.mine[sid]["css"], TILE), master=self.win)

    def _tile(self, parent, sid, name, about):
        c = self.colors
        tile = tk.Frame(parent, bg=c["PANEL"], highlightthickness=2, highlightbackground=c["PANEL"], cursor="hand2")
        self.pictures[sid] = self._picture(sid)
        picture = tk.Label(tile, image=self.pictures[sid], bd=0)
        picture.pack()
        text = tk.Frame(tile, bg=c["PANEL"])
        text.pack(fill="x", padx=6, pady=(1, 2))
        title = tk.Label(text, text=name if len(name) < 20 else name[:18] + "…", bg=c["PANEL"], fg=c["FG"],
                         font=("Segoe UI", 9))
        title.pack(side="left")
        for part in (tile, picture, text, title):
            part.bind("<Button-1>", lambda e: self._use(sid))
            if sid not in READY:
                part.bind("<Button-3>", lambda e: self._menu(e, sid))
        self.tiles[sid] = (tile, title)
        return tile

    def refresh(self):
        now = self.plugin.settings["style"]
        now = now if now in self.tiles else "standard"
        for sid, (tile, title) in self.tiles.items():
            tile.configure(highlightbackground=self.colors["ACCENT" if sid == now else "PANEL"])
            title.configure(fg=self.colors["ACCENT" if sid == now else "FG"])

    def _use(self, sid):
        self.plugin.change(style=sid)
        self.refresh()
        self.window.fill_styles()
        self.window.variations.fill()

    def _failed(self, what, exc):
        self.plugin.api.log(f"{what}: {exc!r}")
        messagebox.showerror("Styles", f"{what}: {exc}.", parent=self.win)

    def _ask_name(self, now=""):
        name = simpledialog.askstring("My style", "Name of this style:", initialvalue=now, parent=self.win)
        return " ".join(name.split())[:40] if name else ""

    def _save(self):
        """The CSS of the Styling page as a style. It's turned off there then (the text stays), as the style has it."""
        plugin = self.plugin
        source = {part: style.text for part, style in plugin.stylings.items() if style.text.strip()}
        if not source:
            messagebox.showinfo("My style", "There's nothing on the Styling page yet. Write some CSS there first, or start "
                                "from an example.", parent=self.win)
            self.show_styling()
            return
        name = self._ask_name()
        if not name:
            return
        css = {part: with_own(plugin.styles.css(plugin.style_of(part), part), style.css)
               for part, style in plugin.stylings.items()}
        try:
            sid = self.styles.keep(name, css, source, plugin.own_variations)
        except OSError as exc:
            self._failed("It can't be saved", exc)
            return
        plugin.change(style=sid, **dict.fromkeys(OWN, False), **dict.fromkeys(STYLE_OF, ""))
        plugin.window.show_ticks()
        self._build()
        self.note.configure(text="Saved. It's off on the Styling page now, as this style has it")

    def _open(self):
        path = filedialog.askopenfilename(parent=self.win, title="Add a style",
                                          filetypes=[("Style for the OBS overlay", "*.json")])
        if path:
            try:
                sid = self.styles.open(path)
            except (OSError, ValueError) as exc:
                self._failed("This file can't be used", exc)
                return
            self._build()
            self._use(sid)

    def _menu(self, event, sid):
        menu = self.tiles[sid][0].menu = tk.Menu(self.win, tearoff=0)
        menu.add_command(label="Use it", command=lambda: self._use(sid))
        menu.add_command(label="Put its CSS on the Styling page", command=lambda: self._edit(sid))
        menu.add_separator()
        menu.add_command(label="Rename…", command=lambda: self._rename(sid))
        menu.add_command(label="Save it as a file…", command=lambda: self._export(sid))
        menu.add_command(label="Delete", command=lambda: self._delete(sid))
        menu.tk_popup(event.x_root, event.y_root)

    def _edit(self, sid):
        """To change it: its CSS goes to the Styling page, on top of the standard look."""
        plugin, css = self.plugin, self.styles.mine[sid]["css"]
        if any(style.text.strip() and style.text != css.get(part, "") for part, style in plugin.stylings.items()) and \
                not messagebox.askyesno("My style", "Replace what's on the Styling page now? You can undo it there with "
                                        "Ctrl+Z.", parent=self.win):
            return
        mine = plugin.settings["variations"]
        known = {one["id"] for one in mine}
        variations = mine + [one for one in self.styles.variations(sid) if one["id"] not in known]
        for part in PARTS:
            plugin.window.editors[part].put(css.get(part, ""))
        plugin.change(style="standard", variations=variations, **dict.fromkeys(OWN, True), **dict.fromkeys(STYLE_OF, ""))
        plugin.window.show_ticks()
        plugin.window.variations.fill()
        self.refresh()
        self.show_styling()

    def _rename(self, sid):
        name = self._ask_name(self.styles.mine[sid]["name"])
        if name:
            try:
                self.styles.rename(sid, name)
            except OSError as exc:
                self._failed("It can't be renamed", exc)
            self._build()

    def _export(self, sid):
        path = filedialog.asksaveasfilename(parent=self.win, title="Save this style", defaultextension=".json",
                                            initialfile=sid[3:], filetypes=[("Style for the OBS overlay", "*.json")])
        if path:
            try:
                self.styles.export(sid, path)
            except OSError as exc:
                self._failed("It can't be saved there", exc)

    def _delete(self, sid):
        if not messagebox.askyesno("My style", f"Delete “{self.styles.mine[sid]['name']}”?", parent=self.win):
            return
        try:
            self.styles.delete(sid)
        except OSError as exc:
            self._failed("It can't be deleted", exc)
            return
        if self.plugin.settings["style"] == sid:
            self.plugin.change(style="standard")
            self.plugin.window.variations.fill()
        self._build()
