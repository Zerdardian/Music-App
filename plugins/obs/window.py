"""The overlay's pages in Settings, under Plugins › OBS overlay: Overlay (the link for OBS, and the choices),
Countdown, Queue and Big screen (the same for those), Scenes and Styles (see pages.py) and Styling (the user's own CSS or
SCSS for all of them)."""

import os
import tkinter as tk
import webbrowser
from tkinter import messagebox, ttk

from PIL import Image, ImageTk

from . import styling
from .league import CARDS, CHAMPIONS, EMBLEMS, EXAMPLES, LOOKS as LEAGUE_LOOKS, QUEUES
from .links import BIG as BIG_LOOKS, COUNTDOWN as COUNTDOWN_LOOKS, QUEUE as QUEUE_LOOKS, SONG as SONG_LOOKS, WORDS, write
from .pages import ScenesPage, StylesPage, SwitchesPage
from .variationpanel import VariationPanel
from .variations import has_css, sound_class

HERE = os.path.dirname(os.path.abspath(__file__))
PAGES = ("Overlay", "Countdown", "Queue", "Big screen", "Scenes", "Scene switches", "Styles", "Styling", "Docks")
OVERLAY, COUNTDOWN, QUEUE, BIG, SCENES, SWITCHES, STYLES, STYLING, DOCKS = range(9)
WIDTH = 570                     # of longer texts
SIZES = {"bar": (640, 140), "card": (300, 410), "words": (640, 100), "cassette": (290, 190), "record": (460, 144), "blocky": (410, 150),
         "departures": (382, 142), "strip": (1920, 42)}      # same as in overlay.html
# setting -> (label, {value: text})
CHOICES = {
    "side": ("Side of the screen", {"left": "Left", "right": "Right"}),
    "colors": ("Colours", {"cover": "From the album cover", "dark": "Dark", "light": "Light"}),
    "opacity": ("Background", {100: "Solid", 90: "Slightly see-through", 70: "See-through", 45: "Very see-through",
                               0: "None"}),
    "seconds": ("When to show it", {0: "All the time", 5: "5 seconds per song", 8: "8 seconds per song",
                                    10: "10 seconds per song", 15: "15 seconds per song", 30: "30 seconds per song"}),
}
SONG_FOR = {"opacity": ("bar", "card", "blocky", "departures", "strip"), "side": tuple(look for look in SONG_LOOKS if look != "strip")}
COUNTDOWN_SIZE = (480, 200)     # same as in countdown.html
COUNT_TEXTS = {"countdown_text": "Text", "countdown_end": "When it starts"}
SIGN_TEXTS = {"countdown_sign": "Label", "countdown_sign_break": "Label in a break"}       # (of the Banner)
COUNT_TICKS = {"countdown_bar": "Show how much is left (bar, ring, blocks)", "countdown_beat": "The last minute beats"}
COUNT_SIZES = {"thin": (1920, 60)}
LOOK_TILE = (148, 62)
ALWAYS = "Copy a link that's always like this"
COUNT_CHOICES = {
    "countdown_side": ("Place in the source", {"left": "Left", "center": "Middle", "right": "Right"}),
    "countdown_back": CHOICES["opacity"],
}
TICKS = {"progress": "Show how far the song is",
         "requester": "Show who requested the song (with the Twitch plugin)",
         "picture": "With their profile picture",
         "likes": "Show likes from chat (with the Twitch plugin)",
         "liker": "Say who liked it",
         "paused": "Also show it while the music is paused"}
QUEUE_WIDTH, QUEUE_SIZES = 400, {"line": (1000, 72), "ticker": (1920, 44), "next": (440, 160)}      # same as in queue.html
QUEUE_CHOICES = {
    "queue_order": ("Direction of the list", {"down": "From top to bottom", "up": "From bottom to top"}),
    "queue_songs": ("Songs", {n: str(n) for n in (1, 2, 3, 4, 5, 6, 8, 10)}),
    "queue_what": ("What to show", {"all": "Requests, then my music", "queued": "Only queued songs",
                                    "requests": "Only requests"}),
    "queue_side": CHOICES["side"],
    "queue_back": CHOICES["opacity"],
}
QUEUE_TICKS = {"queue_covers": "Show the covers",
               "queue_who": "Show who requested a song (with the Twitch plugin)",
               "queue_how": "Show how to request a song, while requests are open",
               "queue_open": "Stay while requests are open, even without songs",
               "queue_only": "Only show it while there are requests"}
QUEUE_TEXTS = {"queue_title": "Title", "queue_empty": "When it's empty"}
# Settings that only count for some looks.
QUEUE_FOR = {"queue_order": ("list",), "queue_side": ("list", "covers", "next", "line"),
             "queue_back": ("list", "covers", "next", "line", "ticker", "departures")}
# Moving bars (1.14.0) with the song and on the big screen
BARS_CHOICES = {
    "bars_look": ("Look", {"bars": "Bars", "mirrored": "Mirrored", "wave": "A wave line", "ring": "A ring around the cover"}),
    "bars_where": ("Where", {"under": "Under the song", "behind": "Behind the card"}),
    "bars_count": ("How many bars", {n: str(n) for n in (12, 16, 24, 32, 48, 64)}),
    "bars_motion": ("How they move", {"lively": "Lively", "smooth": "Smooth", "calm": "Calm"}),
    "bars_color": ("Colour", {"cover": "From the cover", "white": "White", "own": "My own colour"}),
}
BARS_TICKS = {"bars": "Moving bars with the song (Now playing)",
              "bars_fall": "They fall down when the music pauses"}
BARS_SIZE = (1920, 200)
BIG_SIZE = (1920, 1080)         # same as in big.html
BIG_BACKS = {"cover": "The cover, blurred", "color": "The colour of the cover", "dark": "Dark",
             "none": "None: see-through"}
BIG_TICKS = {"big_count": "Show the countdown (“Starting soon” or a break)",
             "big_album": "Show the album",
             "big_likes": "Show the likes from chat (with the Twitch plugin)",
             "big_bars": "Moving bars along the bottom (look: Overlay page)"}
BIG_NEXT = {"big_next_where": ("Where", {"right": "On the right", "bottom": "At the bottom"}),
            "big_next_songs": ("How many songs", {n: str(n) for n in (1, 2, 3, 4, 5)}),
            "big_next_what": ("Which songs", {"all": "Up next, then the list", "queued": "Only Up next", "requests": "Only requests"})}
BIG_NEXT_TICKS = {"big_next": "Show what comes next",
                  "big_next_who": "Who requested it, with ♥",
                  "big_next_how": "“!sr to request a song” while requests are open"}


class StyleEditor:
    """The editor for one of the stylings. setting: the one that turns it on; about: (the example with an overview
    of the parts, the page with the standard look)."""

    def __init__(self, plugin, page, win, style, setting, about, preview, example=False):
        self.plugin, self.win, self.style, self.setting, self.about = plugin, win, style, setting, about
        colors = self.colors = plugin.api.colors()
        top = ttk.Frame(page)
        top.pack(fill="x", pady=(0, 4))
        self.own_var = tk.BooleanVar(win, plugin.settings[setting])
        ttk.Checkbutton(top, text="Use my own styling (CSS or SCSS)", variable=self.own_var, takefocus=0,
                        command=lambda: plugin.change(**{setting: self.own_var.get()})).pack(side="left")
        ttk.Button(top, text="Preview", takefocus=0, command=preview).pack(side="right")
        self.insert_button = ttk.Button(top, text="Start from…", takefocus=0, command=self._insert_menu)
        self.insert_button.pack(side="right", padx=8)
        if example:
            self.example_var = tk.BooleanVar(win, plugin.settings["example"])
            ttk.Checkbutton(page, text="Show an example request in the preview (never in OBS)", variable=self.example_var,
                            takefocus=0, command=lambda: plugin.change(example=self.example_var.get())).pack(
                anchor="w", pady=(0, 10))
        else:
            ttk.Label(page, text="When there's nothing to show, the preview has an example.", style="Muted.TLabel").pack(
                anchor="w", pady=(2, 10))

        bottom = ttk.Frame(page)                # packed before the editor, so it stays visible
        bottom.pack(side="bottom", fill="x", pady=(10, 0))
        self.sass_button = ttk.Button(bottom, style="Accent.TButton", takefocus=0,
                                      command=self.style.add_sass)
        self.message = ttk.Label(bottom, wraplength=WIDTH, justify="left")
        self.message.pack(side="left", anchor="w")
        self.message.bind("<Button-1>", self._to_mistake)

        frame = tk.Frame(page, bg=colors["PANEL"])
        frame.pack(fill="both", expand=True)
        font = ("Consolas", 11)
        self.numbers = tk.Text(frame, width=4, bg=colors["PANEL"], fg=colors["MUTED"], relief="flat", font=font,
                               padx=6, pady=8, state="disabled", takefocus=0, cursor="arrow", borderwidth=0,
                               highlightthickness=0)
        self.numbers.pack(side="left", fill="y")
        self.numbers.tag_configure("right", justify="right")
        self.numbers.bind("<Button-1>", lambda e: "break")
        self.numbers.bind("<B1-Motion>", lambda e: "break")
        self.numbers.bind("<MouseWheel>", self._wheel)
        bar = ttk.Scrollbar(frame, orient="vertical", command=self._scroll)
        bar.pack(side="right", fill="y")
        self.editor = tk.Text(frame, wrap="none", undo=True, maxundo=500, width=20, height=5, bg=colors["PANEL"],
                              fg=colors["FG"], insertbackground=colors["FG"], selectbackground=colors["TRACK_BG"],
                              selectforeground=colors["FG"], relief="flat", font=font, padx=8, pady=8, borderwidth=0,
                              highlightthickness=0)
        self.editor.pack(side="left", fill="both", expand=True)

        def scrolled(first, last):
            bar.set(first, last)
            self.numbers.yview_moveto(first)
        self.editor.configure(yscrollcommand=scrolled)
        self.editor.tag_configure("comment", foreground=colors["MUTED"])
        self.editor.tag_configure("mistake", background="#7f2a2a", foreground="#ffffff")
        self.editor.tag_raise("sel")
        self.editor.insert("1.0", self.style.text)
        self.editor.edit_reset()
        self.editor.edit_modified(False)
        self.editor.bind("<<Modified>>", self._edited)
        self.editor.bind("<Tab>", self._tab)
        self.editor.bind("<Return>", self._new_line)
        self.editor.bind("<Control-a>", self._select_all)
        self._decorate()

    def _scroll(self, *args):
        self.editor.yview(*args)

    def _wheel(self, event):
        self.editor.yview_scroll(-1 if event.delta > 0 else 1, "units")
        return "break"

    def _edited(self, event=None):
        if self.editor.edit_modified():
            self.editor.edit_modified(False)        # (this sends the event once more)
            self.style.edit(self.editor.get("1.0", "end-1c"))
            self._decorate()

    def _decorate(self):
        """Line numbers, and comments in grey."""
        lines = int(self.editor.index("end-1c").split(".")[0])
        self.numbers.configure(state="normal")
        self.numbers.delete("1.0", "end")
        self.numbers.insert("1.0", "\n".join(str(n) for n in range(1, lines + 1)), "right")
        self.numbers.configure(state="disabled")
        self.numbers.yview_moveto(self.editor.yview()[0])
        self.editor.tag_remove("mistake", "1.0", "end")
        self.editor.tag_remove("comment", "1.0", "end")
        for start, end in styling.comments(self.editor.get("1.0", "end-1c")):
            self.editor.tag_add("comment", f"1.0+{start}c", f"1.0+{end}c")

    def _tab(self, event):
        self.editor.insert("insert", "  ")
        return "break"

    def _new_line(self, event):
        """Start the new line as far in as this one."""
        before = self.editor.get("insert linestart", "insert")
        space = before[:len(before) - len(before.lstrip())]
        if self.editor.tag_ranges("sel"):
            self.editor.delete("sel.first", "sel.last")
        self.editor.insert("insert", "\n" + space + ("  " if before.rstrip().endswith("{") else ""))
        self.editor.see("insert")
        return "break"

    def _select_all(self, event):
        self.editor.tag_add("sel", "1.0", "end-1c")
        return "break"

    def _insert_menu(self):
        colors = self.colors
        menu = tk.Menu(self.win, tearoff=0, bg=colors["PANEL"], fg=colors["FG"],
                       activebackground=colors["TRACK_BG"], activeforeground=colors["FG"])
        menu.add_command(label="A short example, with an overview of the parts",
                         command=lambda: self._replace(self.about[0]))
        menu.add_command(label="The complete standard styling", command=lambda: self._replace(styling.standard(self.about[1])))
        menu.add_separator()
        menu.add_command(label="Nothing (the standard look)", command=lambda: self._replace(""))
        button = self.insert_button
        menu.tk_popup(button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())

    def _replace(self, text):
        if self.editor.get("1.0", "end").strip() and not messagebox.askyesno(
                "Replace your styling", "Replace the styling that's in the editor now? You can undo it with Ctrl+Z.",
                parent=self.win):
            return
        self.editor.edit_separator()
        self.editor.replace("1.0", "end-1c", text)
        self.editor.edit_separator()
        self.editor.mark_set("insert", "1.0")
        self.editor.see("1.0")
        self.editor.focus_set()

    def put(self, text):
        """Another text, which can be undone with Ctrl+Z."""
        self.editor.edit_separator()
        self.editor.replace("1.0", "end-1c", text)
        self.editor.edit_separator()

    def add(self, text):
        """Put this at the end, and go there. It can be undone with Ctrl+Z."""
        now = self.editor.get("1.0", "end-1c")
        before = "" if not now.strip() else "\n\n" if not now.endswith("\n") else "\n"
        self.editor.edit_separator()
        line = int(self.editor.index("end-1c").split(".")[0]) + before.count("\n")
        self.editor.insert("end-1c", before + text)
        self.editor.edit_separator()
        self._go_to(line)

    def _go_to(self, line):
        self.editor.mark_set("insert", f"{line}.0")
        self.editor.see("end")
        self.editor.see(f"{line}.0")
        self.editor.focus_set()

    def go_to_class(self, name):
        """Go to the CSS for this class. Returns False if there isn't any."""
        text = self.editor.get("1.0", "end-1c")
        at = has_css(text, name)
        if at >= 0:
            self._go_to(text.count("\n", 0, at) + 1)
        return at >= 0

    def refresh(self):
        """Tell how the styling is doing."""
        style = self.style
        mistake, accent = style.mistake, False
        self.editor.tag_remove("mistake", "1.0", "end")
        if style.needs_sass or style.installing:
            text = style.install_error or ("This is SCSS. To use it, the player needs an extra module (libsass, free, "
                                           "less than 1 MB).")
            self.sass_button.configure(text="Installing…" if style.installing else "Add SCSS support")
            self.sass_button.state(["disabled" if style.installing else "!disabled"])
            self.sass_button.pack(side="right", padx=(12, 0), before=self.message)
            self.message.configure(wraplength=WIDTH - 180)
        else:
            self.sass_button.pack_forget()
            self.message.configure(wraplength=WIDTH)
            if mistake is not None:
                where = f"Line {mistake.line}: " if mistake.line else ""
                text = f"{where}{mistake}\nUntil it's fixed, the last styling that worked stays."
                if mistake.line:
                    self.editor.tag_add("mistake", f"{mistake.line}.0", f"{mistake.line}.end")
            elif not style.text.strip():
                text = "Type your CSS or SCSS here. It's saved by itself, and shows in OBS and the preview right away."
            else:
                text, accent = "●  In use" if self.plugin.settings[self.setting] else "Saved, but turned off", True
        self.message.configure(text=text, foreground=self.colors[
            "ACCENT" if accent and self.plugin.settings[self.setting] else "FG"])

    def _to_mistake(self, event=None):
        mistake = self.style.mistake
        if mistake is not None and mistake.line:
            self.editor.see(f"{mistake.line}.0")
            self.editor.mark_set("insert", f"{mistake.line}.0")
            self.editor.focus_set()

    def keep(self):
        """Settings is closed."""
        self.style.edit(self.editor.get("1.0", "end-1c"))


LATER = 150             # ms between making a group of pages and the next one, see OverlayWindow


class OverlayWindow:
    """The pages, made by Settings (see api.add_settings). The name is from when it was a window of its own."""
    last_page = OVERLAY
    last_style = "song"         # the one that was open on the Styling page

    def __init__(self, plugin, host):
        self.plugin = plugin
        self.host = host
        self.api = plugin.api
        self.colors = self.api.colors()
        self.win = host.win
        self.pages = host.frames
        self._typing = None
        self.style_boxes = []       # (part, a list of styles for it, their ids): on its page, and on the page Styles
        self.texts = {}             # setting -> what's in its box
        self.boxes, self.ticks = {}, {}     # setting -> its list or tick (on several pages)
        # The pages are made in three groups, the one that's shown first and the others right after it, a group at a time:
        # all at once took almost a second. Whatever needs a group that isn't there yet makes it first.
        self._groups = {"sources": ((OVERLAY, COUNTDOWN, QUEUE, BIG), self._make_sources), "looks": ((STYLING, STYLES), self._make_looks),
                        "scenes": ((SCENES, SWITCHES), self._make_scenes), "docks": ((DOCKS,), self._make_docks)}
        self._made, self._later = set(), None

    def _need(self, group):
        if group not in self._made:
            self._made.add(group)
            self._groups[group][1]()

    def _group_of(self, index):
        return next((name for name, (pages, _) in self._groups.items() if index in pages), "sources")

    def _make_rest(self):
        self._later = None
        left = [name for name in self._groups if name not in self._made]
        if left and self.win.winfo_exists():
            self._need(left[0])
            if len(left) > 1:
                self._later = self.win.after(LATER, self._make_rest)

    def _make_sources(self):
        self._build_overlay(self.pages[OVERLAY])
        self._build_countdown(self.pages[COUNTDOWN])
        self._build_queue(self.pages[QUEUE])
        self._build_big(self.pages[BIG])
        self.refresh()

    def _make_looks(self):
        self._build_styling(self.pages[STYLING])
        self.styles = StylesPage(self.plugin, self.pages[STYLES], self.win, lambda: self.show_page(STYLING), self)
        self.refresh_styling()

    def _make_scenes(self):
        self.scenes = ScenesPage(self.plugin, self.pages[SCENES], self.win)
        self.switches = SwitchesPage(self.plugin, self.pages[SWITCHES], self.win, lambda: self.show_page(SCENES))

    def _make_docks(self):
        """Panels inside OBS's own window that control the player (dock_music.html)."""
        page = self.pages[DOCKS]
        ttk.Label(page, style="Muted.TLabel", wraplength=WIDTH, justify="left",
                  text="Panels inside OBS itself, next to your scenes and sources, that control the player: you don't have to leave OBS "
                       "to skip a song.").pack(anchor="w")
        self.dock_links = {}
        for name, heading, text in (
                ("music", "MUSIC", "What plays, the buttons and the volume; Up next (drag to move, ✕ takes out); a playlist or a mood."),
                ("chat", "CHAT", "Your Twitch chat: reply, delete, timeout, on stream; send a message or an announcement; the ad that's "
                                 "coming and what's read aloud. Needs Stream helper 1.16.0."),
                ("helper", "STREAM HELPER", "Events (a shoutout for a raid, thank a sub or Bits, tick off a reward, an alert again) and "
                                            "Quick: buttons of your choice. Needs Stream helper 1.16.0."),
                ("sounds", "SOUND EFFECTS", "Your sounds as pads, by group (with their pictures); what plays, ■ Stop, and chat sounds "
                                            "on or off. Needs Sound effects 1.7.0."),
                ("requests", "SONG REQUESTS", "Open or close requests; the songs that wait, with who asked: ▶ play now, ✕ take out, "
                                              "⛔ block the song or the viewer."),
                ("break", "BREAK & COUNTDOWN", "“Starting soon…”, a break and the end of the music, as in the menu of the moon: start "
                                               "it, give it more time (or less), change the break's text, and “I'm back”. Needs Music "
                                               "Player 1.28.0."),
                ("polls", "POLLS & PREDICTIONS", "Start a saved poll or prediction, or a new one; the votes as they come in; stop it, close "
                                                 "it, say who won or give the points back; on or off in OBS. Needs Stream helper 1.17.0."),
                ("giveaway", "GIVEAWAY", "The giveaway with more room than the tab in the Stream helper dock: the rules for this one, "
                                         "everyone who joined (find a name), the winner and what they say in chat, the roll on stream "
                                         "again, and marking a prize as given. Needs Stream helper 1.17.0.")):
            self._heading(page, heading)
            ttk.Label(page, wraplength=WIDTH, justify="left", text=text).pack(anchor="w")
            self.dock_links[name] = self._link_row(page, lambda name=name: self._dock_link(name),
                                                   lambda name=name: webbrowser.open(self._dock_link(name)))
        var = self.ticks["dock_big"] = tk.BooleanVar(self.win, self.plugin.settings["dock_big"])
        ttk.Checkbutton(page, text="Bigger buttons", variable=var, takefocus=0,
                        command=lambda: (self.plugin.change(dock_big=var.get()), self._fill_docks())).pack(anchor="w", pady=(8, 0))
        self._heading(page, "IN OBS")
        ttk.Label(page, wraplength=WIDTH, justify="left",
                  text="1.  Copy a link above.\n2.  In OBS: Docks › Custom Browser Docks…\n3.  Type a name (such as Music), paste the link "
                       "next to it as its URL, and press Apply.\n4.  Drag the dock to where you want it. OBS remembers it: once is enough.").pack(anchor="w")
        ttk.Label(page, style="Muted.TLabel", wraplength=WIDTH, justify="left",
                  text="It uses the player's remote control, the same as the Stream Deck: Settings › Controls › “Allow Stream Deck control” "
                       "has to be on. Only this computer can reach it. While the player is closed, the dock says so, and comes back by "
                       "itself.").pack(anchor="w", pady=(10, 0))
        self._fill_docks()

    def _dock_link(self, name):
        return self.plugin.page + "dock/" + name + ("?big=1" if self.plugin.settings["dock_big"] else "")

    def _fill_docks(self):
        for name, box in self.dock_links.items():
            box.configure(state="normal")
            box.delete(0, "end")
            box.insert(0, self._dock_link(name))
            box.configure(state="readonly")

    def show_page(self, index):
        self.host.show(index)

    def shown(self, index):
        self._need(self._group_of(index))
        if self._later is None and len(self._made) < len(self._groups):
            self._later = self.win.after(LATER, self._make_rest)       # (first the page is drawn)
        OverlayWindow.last_page = index
        self.fill_styles()
        if index == SWITCHES:
            self.plugin.scenes.update(looking=True)

    # ------------------------------------------------------------ Overlay
    def _build_overlay(self, page):
        self._heading(page, "IN OBS", first=True)
        self.steps = ttk.Label(page, wraplength=WIDTH + 40, justify="left")
        self.steps.pack(anchor="w")
        self.link = self._link_row(page, lambda: self.plugin.link, self._preview)
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(8, 0))
        self._always_button(row, "song").pack(side="left")
        ttk.Label(row, style="Muted.TLabel", wraplength=410, justify="left",
                  text="Changes show in OBS right away. It hides by itself when the music stops or the player is closed.").pack(side="left", padx=10)
        self.problem = ttk.Label(page, wraplength=WIDTH, justify="left")

        self.look_heading = self._heading(page, "LOOK")
        self.song_looks = self._look_tiles(page, SONG_LOOKS, "song", lambda look: self._choose("layout", look))
        left, right = self._halves(page)
        self._style_row(left, "song", 26)
        for key, (label, values) in CHOICES.items():
            self._choice_row(left, key, label, values, 26)
        self._ticks(right, TICKS)
        self._build_bars(page)

    def _build_bars(self, page):
        """Moving bars: measured by the player from the music it plays, so they move with what you hear."""
        self._heading(page, "MOVING BARS")
        ttk.Label(page, style="Muted.TLabel", wraplength=WIDTH, justify="left",
                  text="Bars that move with the music, measured in the player from what it plays (never your microphone or game). "
                       "Your volume doesn't change them. This tick is for Now playing; the big screen has its own tick on its "
                       "page (on by default), and uses the look set here. The music is only measured while a source with "
                       "bars is watched; starting can make the music stop for a moment once.").pack(anchor="w")
        left, right = self._halves(page)
        self._ticks(left, {"bars": BARS_TICKS["bars"]})
        for key, (label, values) in BARS_CHOICES.items():
            self._choice_row(left, key, label, values, 22)
        row = ttk.Frame(left)
        row.pack(fill="x", pady=(0, 6))
        self.bars_swatch = tk.Label(row, width=3, bg=self.plugin.settings["bars_own"], relief="flat")
        self.bars_swatch.pack(side="right")
        ttk.Button(row, text="My own colour…", takefocus=0, command=self._bars_colour).pack(side="right", padx=8)
        self._ticks(right, {"bars_fall": BARS_TICKS["bars_fall"]})
        self._ticks(right, {"bars_alone": "Bars on their own, also as a source: /bars"})
        self.bars_steps = ttk.Label(right, style="Muted.TLabel", wraplength=WIDTH // 2 - 10, justify="left",
                                    text=f"For a Starting soon or break scene. A browser source with this link, Width {BARS_SIZE[0]} "
                                         f"and Height {BARS_SIZE[1]}; it has the look chosen here and fills the source.")
        self.bars_steps.pack(anchor="w", pady=(4, 0))
        self.bars_link = self._link_row(right, lambda: self.plugin.bars_link, lambda: self._preview(self.plugin.page + "bars"))

    def _bars_colour(self):
        from tkinter import colorchooser
        chosen = colorchooser.askcolor(self.plugin.settings["bars_own"], parent=self.win, title="The colour of the moving bars")[1]
        if chosen:
            self.plugin.change(bars_own=chosen, bars_color="own")
            self.bars_swatch.configure(bg=chosen)
            self.boxes["bars_color"].set(BARS_CHOICES["bars_color"][1]["own"])

    def _choose(self, setting, look):
        """A click on a picture of a look."""
        self.plugin.change(**{setting: look})
        self.refresh()

    def _refresh_look(self, tiles, setting, only):
        """Mark the chosen picture, and turn off what doesn't count for that look. Returns the look."""
        now = self.plugin.settings[setting]
        now = now if now in tiles else next(iter(tiles))
        self._mark(tiles, now)
        for key, looks in only.items():
            self.boxes[key].configure(state="readonly" if now in looks else "disabled")
        return now

    def _ticks(self, page, ticks):
        for key, label in ticks.items():
            var = self.ticks[key] = tk.BooleanVar(self.win, self.plugin.settings[key])
            ttk.Checkbutton(page, text=label, variable=var, takefocus=0,
                            command=lambda k=key: self._ticked(k)).pack(
                anchor="w", pady=(4, 0))

    def _ticked(self, key):
        self.plugin.change(**{key: self.ticks[key].get()})
        self.refresh()                  # (how high the queue is)

    def _link_row(self, page, link, preview):
        """The link for OBS, with Copy and Preview. Returns the box with the link."""
        colors = self.colors
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(10, 0))
        ttk.Button(row, text="Preview", takefocus=0, command=preview).pack(side="right")

        def copy():
            self.win.clipboard_clear()
            self.win.clipboard_append(link())
            button.configure(text="Copied")
            self.win.after(1500, lambda: button.configure(text="Copy"))
        button = ttk.Button(row, text="Copy", style="Accent.TButton", takefocus=0, command=copy)
        button.pack(side="right", padx=8)
        box = tk.Frame(row, bg=colors["PANEL"])
        box.pack(side="left", fill="x", expand=True)
        entry = tk.Entry(box, bg=colors["PANEL"], fg=colors["FG"], readonlybackground=colors["PANEL"],
                         selectbackground=colors["TRACK_BG"], selectforeground=colors["FG"],
                         relief="flat", font=("Segoe UI", 10))
        entry.pack(fill="x", expand=True, padx=8, pady=6)
        return entry

    def _choice_row(self, page, key, label, values, width=24):
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(0, 6))
        ttk.Label(row, text=label).pack(side="left")
        choice = ttk.Combobox(row, state="readonly", width=width, values=list(values.values()))
        choice.set(values.get(self.plugin.settings[key], self.plugin.settings[key]))
        choice.pack(side="right")
        choice.bind("<<ComboboxSelected>>", lambda e: self._chosen(key, values))
        self.boxes[key] = choice

    # A style of its own for one part, and a link that's always like this (see links.py).
    def _style_row(self, page, part, width=24):
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(0, 6))
        ttk.Label(row, text="Style").pack(side="left")
        self.style_box(row, part, width).pack(side="right")

    def style_box(self, row, part, width):
        """The list with a style for only this part."""
        box, ids = ttk.Combobox(row, state="readonly", width=width, postcommand=self.fill_styles), []

        def choose(event):
            self.plugin.change(**{part + "_style": ids[box.current()]})
            box.selection_clear()
            self.fill_styles()
            self._need("looks")
            self.variations.fill()
        box.bind("<<ComboboxSelected>>", choose)
        self.style_boxes.append((part, box, ids))
        self.fill_styles()
        return box

    def fill_styles(self):
        styles, settings = self.plugin.styles.all, self.plugin.settings
        names = [f"Same as the rest ({styles.get(settings['style'], 'Standard')})", *styles.values()]
        self.style_boxes = [one for one in self.style_boxes if one[1].winfo_exists()]
        for part, box, ids in self.style_boxes:
            ids[:] = ["", *styles]
            box.configure(values=names)
            now = settings[part + "_style"]
            box.current(ids.index(now) if now in ids else 0)

    def _always_button(self, row, part, **options):
        def copy():
            plugin = self.plugin
            style = plugin.style_of(part)
            page, link = {"song": ("", plugin.link), "countdown": ("countdown", plugin.count_link), "queue": ("queue", plugin.queue_link),
                          "big": ("big", plugin.big_link), "chat": ("chat", plugin.chat_link), "eventlist": ("eventlist", plugin.eventlist_link),
                          "alert": ("", plugin.alert_link), "events": ("", plugin.events_link), "leaguealerts": ("", plugin.league_alerts_link), "poll": ("poll", plugin.poll_link),
                          "credits": ("credits", plugin.credits_link), "league": ("league", plugin.league_link)}[part]
            look = plugin.server.states[page]["look"]
            # (Each alert has a look, side and size of its own.)
            words = {} if part in ("alert", "events", "leaguealerts") else {word: look[key] for word, (key, _) in WORDS[page].items()}
            self.win.clipboard_clear()
            self.win.clipboard_append(link + write(**{**words, "style": style[3:-5] if style.startswith("my:") else style}))
            button.configure(text="Copied")
            self.win.after(1500, lambda: button.winfo_exists() and button.configure(text=ALWAYS))
        button = ttk.Button(row, text=ALWAYS, takefocus=0, command=copy, **options)
        return button

    @staticmethod
    def _heading(parent, text, first=False):
        label = ttk.Label(parent, text=text, style="Section.TLabel")
        label.pack(anchor="w", pady=(0 if first else 18, 6))
        return label

    def refresh(self):
        if "sources" not in self._made:         # (made with it)
            return
        look = self._refresh_look(self.song_looks, "layout", SONG_FOR)
        self._refresh_look(self.big_looks, "big_look", {})
        width, height = SIZES[look]
        self.steps.configure(text="Under Sources, click + and choose Browser. Paste this link as the URL, and set "
                                  f"Width to {width} and Height to {height}. " + ("That's for a stream of 1920 pixels wide." if look == "strip" else
                                                                                  "For a bigger one, use double those numbers.") + " It doesn't matter "
                                  "whether you open OBS or the player first.")
        on = self.plugin.settings["bars"] or self.plugin.settings["big_bars"] or self.plugin.settings["bars_alone"]
        for key in BARS_CHOICES:
            self.boxes[key].configure(state="readonly" if on else "disabled")
        if on and self.plugin.settings["bars_look"] == "ring":
            self.boxes["bars_where"].configure(state="disabled")
        for box, link in ((self.link, self.plugin.link), (self.count_link, self.plugin.count_link),
                          (self.bars_link, self.plugin.bars_link),
                          (self.big_link, self.plugin.big_link), (self.queue_link, self.plugin.queue_link)):
            box.configure(state="normal")
            box.delete(0, "end")
            box.insert(0, link)
            box.configure(state="readonly")
        if hasattr(self, "dock_links"):         # (another port)
            self._fill_docks()
        self._refresh_queue()
        if self.plugin.server.running:
            self.problem.pack_forget()
        else:
            self.problem.configure(text=f"The overlay can't start: another program uses port "
                                        f"{self.plugin.settings['port']}. Trying again by itself…")
            self.problem.pack(anchor="w", pady=(8, 0), before=self.look_heading)

    def _chosen(self, key, values):
        box = self.boxes[key]
        self.plugin.change(**{key: list(values)[box.current()]})
        box.selection_clear()
        self.refresh()

    def _preview(self, page=None):
        webbrowser.open((page or self.plugin.page) + "?preview")

    # ------------------------------------------------------------ Countdown
    def _build_countdown(self, page):
        settings = self.plugin.settings
        self.count_var = tk.BooleanVar(self.win, settings["countdown"])
        ttk.Checkbutton(page, text="Show the countdown: to the start of my stream, or of a break", variable=self.count_var, takefocus=0,
                        command=lambda: self.plugin.change(countdown=self.count_var.get())).pack(anchor="w")
        ttk.Label(page, style="Muted.TLabel", wraplength=WIDTH + 40, justify="left",
                  text="Start it in the player: click the moon, then “Starting soon…” or “Break…”, which has a text of its own.").pack(
            anchor="w", pady=(4, 0))
        self._heading(page, "IN OBS")
        self.count_steps = ttk.Label(page, wraplength=WIDTH + 40, justify="left")
        self.count_steps.pack(anchor="w")
        self.count_link = self._link_row(page, lambda: self.plugin.count_link, lambda: self._preview(self.plugin.count_page))
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(8, 0))
        self._always_button(row, "countdown").pack(side="left")
        ttk.Label(row, style="Muted.TLabel", wraplength=410, justify="left",
                  text="For more than one countdown in OBS: that source keeps this look and style, whatever you choose here later.").pack(side="left", padx=10)

        self._heading(page, "LOOK")
        self.looks = self._look_tiles(page, COUNTDOWN_LOOKS, "count", self._choose_look)
        left, right = self._halves(page)
        self._style_row(left, "countdown", 26)
        for key, (label, values) in COUNT_CHOICES.items():
            self._choice_row(left, key, label, values, 26)
        for key, label in COUNT_TEXTS.items():
            self._text_row(right, key, label, 20)
        self._ticks(right, COUNT_TICKS)
        self.signs = []
        for half, (key, label) in zip((left, right), SIGN_TEXTS.items()):
            self.signs.append(ttk.Frame(half))
            self._text_row(self.signs[-1], key, label, 20)
        self.refresh_countdown()

    def _look_tiles(self, page, looks, pictures, choose):
        """A picture of each look, to click on. Returns {look: (its tile, its name)}."""
        c, tiles = self.colors, {}
        grid = tk.Frame(page, bg=c["BG"])
        grid.pack(anchor="w")
        for n, (look, name) in enumerate(looks.items()):
            tile = tk.Frame(grid, bg=c["PANEL"], highlightthickness=2, highlightbackground=c["PANEL"], cursor="hand2")
            tile.grid(row=n // 4, column=n % 4, padx=(0, 7), pady=(0, 7))
            with Image.open(os.path.join(HERE, "pictures", f"{pictures}-{look}.png")) as image:
                tile.image = ImageTk.PhotoImage(image.convert("RGB").resize(LOOK_TILE, Image.LANCZOS), master=self.win)
            picture = tk.Label(tile, image=tile.image, bd=0)
            picture.pack()
            title = tk.Label(tile, text=name, bg=c["PANEL"], font=("Segoe UI", 9), anchor="w")
            title.pack(fill="x", padx=6, pady=(1, 2))
            for part in (tile, picture, title):
                part.bind("<Button-1>", lambda e, look=look: choose(look))
            tiles[look] = tile, title
        return tiles

    def _mark(self, tiles, now):
        for look, (tile, title) in tiles.items():
            tile.configure(highlightbackground=self.colors["ACCENT" if look == now else "PANEL"])
            title.configure(fg=self.colors["ACCENT" if look == now else "FG"])

    @staticmethod
    def _halves(page):
        both = ttk.Frame(page)
        both.pack(fill="x", pady=(8, 0))
        left, right = ttk.Frame(both), ttk.Frame(both)
        for column, half in enumerate((left, right)):
            both.columnconfigure(column, weight=1, uniform="half")
            half.grid(row=0, column=column, sticky="new", padx=(0, 22) if not column else 0)
        return left, right

    def _choose_look(self, look):
        self.plugin.change(countdown_look=look)
        self.refresh_countdown()

    def refresh_countdown(self):
        """What's chosen on the page Countdown."""
        now = self.plugin.settings["countdown_look"]
        now = now if now in self.looks else "card"
        self._mark(self.looks, now)
        width, height = COUNT_SIZES.get(now, COUNTDOWN_SIZE)
        self.count_steps.configure(text="It's a source of its own. Under Sources, click + and choose Browser. Paste this link as the URL, and set Width to "
                                   f"{width} and Height to {height}. " + ("That's for a stream of 1920 pixels wide." if now == "thin" else
                                                                         "For a bigger one, use double those numbers."))
        for row in self.signs:
            row.pack(fill="x", pady=(6, 0)) if now == "banner" else row.pack_forget()

    def _text_row(self, page, key, label, width=28):
        """A text of the user that viewers see."""
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(0, 6))
        ttk.Label(row, text=label).pack(side="left")
        var = self.texts[key] = tk.StringVar(self.win, self.plugin.settings[key])
        box = tk.Frame(row, bg=self.colors["PANEL"])
        box.pack(side="right")
        tk.Entry(box, textvariable=var, width=width, bg=self.colors["PANEL"], fg=self.colors["FG"],
                 insertbackground=self.colors["FG"], relief="flat", font=("Segoe UI", 10)).pack(padx=8, pady=5)
        var.trace_add("write", lambda *a: self._typed())

    def _typed(self):
        if self._typing is not None:
            self.win.after_cancel(self._typing)
        self._typing = self.win.after(400, self._keep_texts)

    def _keep_texts(self):
        self._typing = None
        self.plugin.change(**{key: var.get().strip()[:80] for key, var in self.texts.items()})

    # ------------------------------------------------------------ Queue
    def _queue_size(self):
        """What the source needs, for the chosen look."""
        settings = self.plugin.settings
        look, songs = settings["queue_layout"], settings["queue_songs"]
        how = settings["queue_how"]
        found = {**QUEUE_SIZES, "covers": (max(440, 66 + 122 * songs), 250), "departures": (482, 100 + 25 * songs),
                 "mixtape": (350, 86 + 26 * max(4, songs) + (26 if how else 0)),
                 "blocky": (max(300, 40 + 50 * songs), 162 if how else 140)}.get(look)
        if found:
            return found
        height = 90 + settings["queue_songs"] * (58 if settings["queue_covers"] else 55) + (30 if settings["queue_how"] else 0)
        return QUEUE_WIDTH, -(-height // 10) * 10

    def _build_queue(self, page):
        ttk.Label(page, wraplength=WIDTH, justify="left",
                  text="The songs that come next, for viewers who like to know when their request plays.").pack(anchor="w")
        self._heading(page, "IN OBS")
        self.queue_steps = ttk.Label(page, wraplength=WIDTH, justify="left")
        self.queue_steps.pack(anchor="w")
        self.queue_link = self._link_row(page, lambda: self.plugin.queue_link, lambda: self._preview(self.plugin.queue_page))
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(8, 0))
        self._always_button(row, "queue").pack(side="left")
        ttk.Label(row, style="Muted.TLabel", wraplength=410, justify="left",
                  text="Queued songs are requests and what you put in Up next yourself, not what shuffle or your list plays after that.").pack(side="left", padx=10)
        self._heading(page, "LOOK")
        self.queue_looks = self._look_tiles(page, QUEUE_LOOKS, "queue", lambda look: self._choose("queue_layout", look))
        left, right = self._halves(page)
        self._style_row(left, "queue", 26)
        for key, (label, values) in QUEUE_CHOICES.items():
            self._choice_row(left, key, label, values, 26)
        for key, label in QUEUE_TEXTS.items():
            self._text_row(right, key, label, 22)
        self._ticks(right, QUEUE_TICKS)

    def _refresh_queue(self):
        """What's chosen on the page Queue."""
        now = self._refresh_look(self.queue_looks, "queue_layout", QUEUE_FOR)
        self.queue_steps.configure(text="It's a source of its own. Under Sources, click + and choose Browser. Paste this link as the URL, and set Width to "
                                        "%d and Height to %d. " % self._queue_size() +
                                        ("That's for a stream of 1920 pixels wide." if now == "ticker" else "For a bigger one, use double those numbers."))

    # ------------------------------------------------------------ Big screen
    def _build_big(self, page):
        width, height = BIG_SIZE
        ttk.Label(page, wraplength=WIDTH, justify="left",
                  text="The song with a large cover on a whole screen, for your “Starting soon” and break scenes. A countdown "
                       "that's on shows there too, so you don't need the other source in the same scene.").pack(anchor="w")
        self._heading(page, "IN OBS")
        ttk.Label(page, wraplength=WIDTH, justify="left",
                  text="Under Sources, click + and choose Browser. Paste this link as the URL, and set "
                       f"Width to {width} and Height to {height}.").pack(anchor="w")
        self.big_link = self._link_row(page, lambda: self.plugin.big_link, lambda: self._preview(self.plugin.big_page))
        self._always_button(page, "big").pack(anchor="w", pady=(8, 0))
        self._heading(page, "LOOK")
        self.big_looks = self._look_tiles(page, BIG_LOOKS, "big", lambda look: self._choose("big_look", look))
        left, right = self._halves(page)
        self._style_row(left, "big", 26)
        self._choice_row(left, "big_back", "Background", BIG_BACKS, 26)
        self._ticks(right, BIG_TICKS)
        ttk.Label(page, style="Muted.TLabel", wraplength=WIDTH, justify="left",
                  text="Choose “None” for your own picture or video behind it: put this source above it in OBS. Record player and Blocky "
                       "have a background of their own, and in Whole cover it's always the cover.").pack(
            anchor="w", pady=(12, 0))
        self._heading(page, "UP NEXT ON THE BIG SCREEN")
        left, right = self._halves(page)
        self._ticks(left, {"big_next": BIG_NEXT_TICKS["big_next"]})
        for key, (label, values) in BIG_NEXT.items():
            self._choice_row(left, key, label, values, 22)
        self._ticks(right, {key: text for key, text in BIG_NEXT_TICKS.items() if key != "big_next"})
        ttk.Label(right, style="Muted.TLabel", wraplength=WIDTH // 2 - 20, justify="left",
                  text="As the queue source does: also when no songs wait, as long as !sr takes songs.").pack(anchor="w", pady=(8, 0))
        ttk.Label(page, style="Muted.TLabel", wraplength=WIDTH, justify="left",
                  text="For one source only, put it in its link: …/big?next=right, next=bottom or next=off. The same for every look; "
                       "Departures shows it as more rows of its board.").pack(anchor="w", pady=(10, 0))

    # ------------------------------------------------------------ Styling
    def _build_styling(self, page):
        """An editor for each: the song, the countdown, the queue, the big screen and the alerts."""
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(0, 10))
        ttk.Label(row, text="Styling of").pack(side="left", padx=(0, 10))
        self.which = tk.StringVar(self.win, OverlayWindow.last_style)
        self.style_frames = {}
        parts = {"song": "The song", "countdown": "The countdown", "queue": "The queue", "big": "The big screen",
                 "alert": "The alerts of sounds", "events": "The alerts of the stream", "eventlist": "The events list", "chat": "The chat",
                 "poll": "Polls and predictions", "credits": "The credits", "league": "League of Legends",
                 "leaguealerts": "League alerts", "wall": "The emote wall", "goal": "Goals"}
        # (A list: they don't fit next to each other any more.)
        chooser = ttk.Combobox(row, state="readonly", width=26, values=list(parts.values()))
        chooser.pack(side="left")

        def chosen(event=None):
            chooser.selection_clear()
            self.which.set(list(parts)[chooser.current()])
            self._show_style()
        chooser.bind("<<ComboboxSelected>>", chosen)
        self.which.trace_add("write", lambda *a: chooser.current(list(parts).index(self.which.get())) if self.which.get() in parts else None)
        chooser.current(list(parts).index(self.which.get()) if self.which.get() in parts else 0)
        for key in parts:
            self.style_frames[key] = ttk.Frame(page)
        plugin, frames = self.plugin, self.style_frames
        left = ttk.Frame(frames["alert"])
        league = self._build_league(frames["league"])
        self.editors = {
            "song": StyleEditor(plugin, frames["song"], self.win, plugin.styling, "own_style",
                                (styling.OVERVIEW, "overlay.html"), self._preview, example=True),
            "countdown": StyleEditor(plugin, frames["countdown"], self.win, plugin.count_styling, "countdown_own_style",
                                     (styling.COUNTDOWN, "countdown.html"), lambda: self._preview(plugin.count_page)),
            "queue": StyleEditor(plugin, frames["queue"], self.win, plugin.queue_styling, "queue_own_style",
                                 (styling.QUEUE, "queue.html"), lambda: self._preview(plugin.queue_page)),
            "big": StyleEditor(plugin, frames["big"], self.win, plugin.big_styling, "big_own_style",
                               (styling.BIG, "big.html"), lambda: self._preview(plugin.big_page)),
            "alert": StyleEditor(plugin, left, self.win, plugin.alert_styling, "alert_own_style",
                                 (styling.ALERT, "alert.html"), lambda: self._preview(plugin.alerts.page)),
            "events": StyleEditor(plugin, frames["events"], self.win, plugin.events_styling, "events_own_style",
                                  (styling.EVENTS, "alert.html"), lambda: self._preview(plugin.events.page)),
            "leaguealerts": StyleEditor(plugin, frames["leaguealerts"], self.win, plugin.leaguealerts_styling, "leaguealerts_own_style",
                                        (styling.LEAGUEALERTS, "alert.html"), lambda: self._preview(plugin.league_alerts.page)),
            "eventlist": StyleEditor(plugin, frames["eventlist"], self.win, plugin.eventlist_styling, "eventlist_own_style",
                                     (styling.EVENTLIST, "queue.html"), lambda: self._preview(plugin.event_list.page)),
            "chat": StyleEditor(plugin, frames["chat"], self.win, plugin.chat_styling, "chat_own_style",
                                (styling.CHAT, "chat.html"), lambda: self._preview(plugin.chat_page)),
            "poll": StyleEditor(plugin, frames["poll"], self.win, plugin.poll_styling, "poll_own_style",
                                (styling.POLL, "poll.html"), lambda: self._preview(plugin.poll.page)),
            "credits": StyleEditor(plugin, frames["credits"], self.win, plugin.credits_styling, "credits_own_style",
                                   (styling.CREDITS, "credits.html"), lambda: self._preview(plugin.credits.page)),
            "league": StyleEditor(plugin, league, self.win, plugin.league_styling, "league_own_style",
                                  (styling.LEAGUE, "league.html"), lambda: self._preview(plugin.league.page)),
            "wall": StyleEditor(plugin, frames["wall"], self.win, plugin.wall_styling, "wall_own_style",
                                (styling.WALL, "wall.html"), lambda: self._preview(plugin.wall.page)),
            "goal": StyleEditor(plugin, frames["goal"], self.win, plugin.goal_styling, "goal_own_style",
                                (styling.GOAL, "goal.html"), lambda: self._preview(plugin.goals.page + "/1"))}
        self.variations = VariationPanel(plugin, frames["alert"], self.win, self.editors["alert"])
        left.pack(side="left", fill="both", expand=True)
        self._show_style()

    def _build_league(self, page):
        """The choices of the League source, and “Try it”, above its CSS. Returns the frame for the CSS."""
        plugin, settings = self.plugin, self.plugin.settings
        top = ttk.Frame(page)
        top.pack(fill="x", pady=(0, 10))
        left, right = ttk.Frame(top), ttk.Frame(top)
        left.pack(side="left", fill="x", expand=True, anchor="n")
        right.pack(side="left", fill="x", expand=True, anchor="n", padx=(28, 0))
        self._choice_row(left, "league_card", "Style", CARDS, 20)
        self._choice_row(left, "league_queue", "Queue", QUEUES, 20)
        self._choice_row(left, "league_emblems", "Emblems", EMBLEMS, 20)
        var = self.ticks["league_who"] = tk.BooleanVar(self.win, settings["league_who"])
        ttk.Checkbutton(left, text="My icon and Riot ID under the rank", variable=var, takefocus=0,
                        command=lambda: plugin.change(league_who=var.get())).pack(anchor="w", pady=(0, 6))
        self._choice_row(left, "league_champions", "Champions", CHAMPIONS, 20)
        self.league_told = ttk.Label(left, style="Muted.TLabel", wraplength=WIDTH // 2, justify="left")
        self.league_told.pack(anchor="w", pady=(2, 0))
        self._always_button(left, "league").pack(anchor="w", pady=(8, 0))
        ttk.Label(right, text="TRY IT (30 SECONDS, NO KEY NEEDED)", style="Section.TLabel").pack(anchor="w", pady=(0, 6))
        boxes = []
        for label, values in (("Rank", EXAMPLES), ("Show", list(LEAGUE_LOOKS.values()))):
            row = ttk.Frame(right)
            row.pack(fill="x", pady=(0, 6))
            ttk.Label(row, text=label).pack(side="left")
            box = ttk.Combobox(row, state="readonly", width=16, values=values)
            box.pack(side="right")
            box.bind("<<ComboboxSelected>>", lambda e, b=box: b.selection_clear())
            boxes.append(box)
        rank, show = boxes
        rank.current(EXAMPLES.index("Gold II"))
        show.current(0)
        buttons = ttk.Frame(right)
        buttons.pack(fill="x", pady=(4, 0))
        ttk.Button(buttons, text="Show it in OBS", style="Accent.TButton", takefocus=0,
                   command=lambda: plugin.league.try_it(rank.get(), list(LEAGUE_LOOKS)[show.current()])).pack(side="left")
        ttk.Button(buttons, text="Back to mine", takefocus=0, command=plugin.league.stop_trying).pack(side="left", padx=8)
        ttk.Label(right, style="Muted.TLabel", wraplength=WIDTH // 2, justify="left",
                  text="An example, in the source in OBS and the preview. Without a key of Riot or Stream helper.").pack(anchor="w", pady=(8, 0))
        self._league_note()
        below = ttk.Frame(page)
        below.pack(fill="both", expand=True)
        return below

    def _league_note(self):
        if not getattr(self, "league_told", None) or not self.league_told.winfo_exists():
            return
        status = self.plugin.league.pictures.status
        riot = self.plugin.settings["league_emblems"] == "riot"
        self.league_told.configure(text=(
            "Riot's emblems are downloaded from Riot's developer site the first time the source is used (about 8 MB) and kept on this PC. "
            "Champion pictures and profile icons come from Data Dragon. Nothing of Riot's is in the plugin. With Riot's pictures the source "
            "says “Not endorsed by Riot Games”, as Riot asks. ")
            + ({"getting": "Downloading Riot's emblems now…", "ready": "Riot's emblems are on this PC.",
                "failed": "Riot's emblems couldn't be downloaded: our own are shown. It's tried again later."}.get(status, "")
               if riot else "Our own emblems are shown."))
        self.win.after(2000, self._league_note)

    def _show_style(self):
        OverlayWindow.last_style = self.which.get()
        for key, frame in self.style_frames.items():
            frame.pack(fill="both", expand=True) if key == self.which.get() else frame.pack_forget()

    def edit_alert(self, name="", part="alert"):
        """The CSS of the alerts, for a sound with this name. (Also from the Sound effects plugin; part "events": Stream helper.)"""
        self._need("looks")
        self.which.set(part)
        self._show_style()
        editor, found = self.editors[part], sound_class(name)
        if name and not editor.go_to_class(found):
            editor.add(f"/* Only “{name.replace('*/', '')}” */\nbody.{found} #title {{\n  color: #ffd84a;\n}}\n")

    def refresh_styling(self):
        if "looks" not in self._made:
            return
        for editor in self.editors.values():
            editor.refresh()

    def refresh_scenes(self):
        if "scenes" not in self._made:
            return
        self.scenes.refresh()
        self.switches.refresh()

    def show_ticks(self):
        """“Use my own styling” was changed on the Styles page."""
        if "looks" not in self._made:
            return
        for editor in self.editors.values():
            editor.own_var.set(self.plugin.settings[editor.setting])
            editor.refresh()

    # ------------------------------------------------------------ Settings is closed
    def closed(self):
        if self._later is not None:
            self.win.after_cancel(self._later)
        for editor in getattr(self, "editors", {}).values():
            editor.keep()
        if self._typing is not None:
            self.win.after_cancel(self._typing)
            self._keep_texts()
        self.plugin.window = None
