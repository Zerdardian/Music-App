"""The Twitch pages in Settings, under Plugins › Twitch."""

import time
import tkinter as tk
import webbrowser
from tkinter import messagebox, ttk

from . import texts
from .blocked import KINDS, named
from .cleanup import ACTIONS, WITHIN
from .history import day_name, result
from .played import AFTER
from .bitsong import HIGHEST, LOWEST
from .points import LONGEST_NAME, LONGEST_PROMPT, MOST_POINTS, REWARDS
from .standard import OF_COMMANDS, OF_REWARDS
from .texts import POINTS as POINTS_NAME
from .viewers import SAME, WHO

REWARD_WAITS = (0, 10, 30, 60, 120, 180, 300, 600, 900, 1200, 1800, 3600, 7200)     # seconds
PAGES = ("Requests", "Request history", "Connection", "Commands", "Request rules", "Who can request", "Blocked", "Questions", "Messages", "Channel points",
         "Power-ups (Bits)")
REQUESTS, HISTORY, CONNECTION, COMMANDS, RULES, VIEWERS, BLOCKED, QUESTIONS, MESSAGES, POINTS, BITS = range(11)
CONSOLE_URL = "https://dev.twitch.tv/console/apps/create"
APPS_URL = "https://dev.twitch.tv/console/apps"
RED, YELLOW = "#ff6b6b", "#f2c14e"
SECRET_STEPS = (
    "On Twitch's developer site, click Manage next to your app.",
    "Set Client Type to Confidential and click New Secret. Is Client Type greyed out? Register a new app the same "
    "way, but with Client Type: Confidential, and put its Client ID and secret on the first page after you log out.",
    "Paste the secret here and click Log in again. Twitch asks to let the player answer as a bot as well.")
WIDTH = 575                # of longer texts
COOLDOWNS = (0, 5, 10, 15, 30, 60)
PER_VIEWER = (1, 2, 3, 5, 10, 0)
SKIP_MODS = (1, 2, 3, 4, 5)
SKIP_VIEWERS = (0, 1, 2, 3, 4, 5, 7, 10, 15, 20, 30, 50)      # 0 = only mods can skip
LONGEST = (4, 5, 6, 8, 10, 15, 30, 0)      # minutes
ANNOUNCE = {"live": "Only while I'm live", "always": "Always", "off": "Off"}
PICK = ("Pick the best one", "Ask which one")
MORE_LINES = ("Pick one at random", "Send all of them")
LINKS = {"music": "Only music", "all": "Any video", "off": "Off"}
PLACES = ("At the end", "Before my own songs")
STEPS = (
    "Open Twitch's developer site and log in. Twitch may ask you to turn on two-factor login first.",
    "Register an application with these details:\n"
    "Name: anything that's still free, without “Twitch” in it\n"
    "OAuth Redirect URL: http://localhost\n"
    "Category: Chat Bot\n"
    "Client Type: Public",
    "Click Create, then Manage, and copy the Client ID. Paste it here and click Connect.",
)


def cooldown_text(seconds):
    for size, name in ((3600, "hour"), (60, "minute"), (1, "second")):
        if seconds and seconds % size == 0:
            return f"Cooldown: {seconds // size} {name}{'' if seconds == size else 's'}"
    return "No cooldown"


class TwitchWindow:
    """The pages, made by Settings (see api.add_settings). The name is from when it was a window of its own."""
    last_page = None

    def __init__(self, plugin, commands, host):
        self.plugin = plugin
        self.commands = commands
        self.host = host
        self.api = plugin.api
        self.colors = self.api.colors()
        self.win = host.win
        self.pages = host.frames
        self._build_requests(self.pages[REQUESTS])
        self._build_history(self.pages[HISTORY])
        self._build_connection(self.pages[CONNECTION])
        self._build_commands(self.pages[COMMANDS])
        self._build_rules(self.pages[RULES])
        self._build_viewers(self.pages[VIEWERS])
        self._build_blocked(self.pages[BLOCKED])
        self._build_questions(self.pages[QUESTIONS])
        self._build_messages(self.pages[MESSAGES])
        self._build_points(self.pages[POINTS])
        self._build_bits(self.pages[BITS])
        self.refresh()
        self.refresh_recent()
        self.refresh_requests()

    # ------------------------------------------------------------ pages
    @staticmethod
    def first_page(plugin):
        page = TwitchWindow.last_page
        return page if page is not None else REQUESTS if plugin.account.ready else CONNECTION

    def show_page(self, index):
        self.host.show(index)

    def shown(self, index):
        """Settings shows that page now."""
        TwitchWindow.last_page = index
        if index == MESSAGES:
            self.plugin.check_role()
            self.news_box.set(ANNOUNCE[self.plugin.settings["announce"]])

    def _entry(self, parent, width):
        colors = self.colors
        box = tk.Frame(parent, bg=colors["PANEL"])
        entry = tk.Entry(box, width=width, bg=colors["PANEL"], fg=colors["FG"], insertbackground=colors["FG"],
                         selectbackground=colors["TRACK_BG"], selectforeground=colors["FG"],
                         relief="flat", font=("Segoe UI", 10))
        entry.pack(fill="x", expand=True, padx=8, pady=5)
        return box, entry

    def _menu(self):
        colors = self.colors
        return tk.Menu(self.win, tearoff=False, bg=colors["PANEL"], fg=colors["FG"], activebackground=colors["TRACK_BG"],
                       activeforeground=colors["FG"], disabledforeground=colors["MUTED"])

    @staticmethod
    def _heading(parent, text, first=False):
        ttk.Label(parent, text=text, style="Section.TLabel").pack(anchor="w", pady=(0 if first else 18, 6))

    @staticmethod
    def _table(parent, columns, height, selectmode):
        """columns: [(id, heading, width, stretch)]"""
        frame = ttk.Frame(parent)
        frame.pack(fill="both", expand=True)
        tree = ttk.Treeview(frame, columns=[c[0] for c in columns[1:]], height=height, selectmode=selectmode)
        bar = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        tree.pack(side="left", fill="both", expand=True)
        for i, (name, heading, width, stretch) in enumerate(columns):
            column = name if i else "#0"
            tree.heading(column, text=heading, anchor="w")
            tree.column(column, width=width, minwidth=min(width, 60), stretch=stretch, anchor="w")
        return tree

    # ------------------------------------------------------------ Requests
    def _build_requests(self, page):
        top = ttk.Frame(page)
        top.pack(fill="x", pady=(0, 10))
        self.open_var = tk.BooleanVar(self.win, self.plugin.settings["requests"])
        ttk.Checkbutton(top, text="Take song requests", variable=self.open_var, takefocus=0,
                        command=self._on_open).pack(side="left")
        self.requests_label = ttk.Label(top, style="Muted.TLabel")
        self.requests_label.pack(side="right")
        self.auto_var = tk.BooleanVar(self.win, self.plugin.settings["auto_requests"])
        ttk.Checkbutton(page, text="Open them when my stream starts, and close them when it ends",
                        variable=self.auto_var, takefocus=0, command=self._on_auto).pack(anchor="w", pady=(0, 10))
        bottom = ttk.Frame(page, padding=(0, 12, 0, 0))
        bottom.pack(side="bottom", fill="x")
        ttk.Button(bottom, text="Remove", takefocus=0, command=self._remove_requests).pack(side="right")
        ttk.Label(bottom, style="Muted.TLabel", text="These songs are in Up next. You can change their order there."
                  ).pack(side="left")
        self.table = self._table(page, [("place", "PLACE", 65, False), ("title", "TITLE", 230, True),
                                        ("artist", "ARTIST", 150, True), ("user", "REQUESTED BY", 140, False),
                                        ("time", "TIME", 65, False)], 8, "extended")
        self.table.bind("<Delete>", lambda e: self._remove_requests())
        self.table.bind("<Button-3>", self._on_request_right_click)

    def refresh_requests(self):
        chosen = set(self.table.selection())
        self.table.delete(*self.table.get_children())
        places = {path: i for i, path in enumerate(self.api.up_next(), 1)}
        for request in self.plugin.requests.open:
            path = request["path"]
            self.table.insert("", "end", iid=path, text=places.get(path, "–"),
                              values=(request["title"], request["artist"],
                                      ("★ " if request.get("paid") else "") + request["user"], request["time"]))
        self.table.selection_set([p for p in self.table.get_children() if p in chosen])
        self._requests_text()

    def update_places(self):
        """The user's own songs in between can move the requests up or down."""
        places = {path: str(i) for i, path in enumerate(self.api.up_next(), 1)}
        for path in self.table.get_children():
            if str(self.table.item(path, "text")) != places.get(path, "–"):
                self.table.item(path, text=places.get(path, "–"))

    def _requests_text(self):
        count = len(self.plugin.requests.open)
        if self.plugin.state != "connected":
            text = "Not connected to Twitch"
        elif not self.plugin.settings["requests"]:
            text = "Closed: viewers are told that"
        else:
            text = f"{count} song{'' if count == 1 else 's'} waiting" if count else "No requests yet"
        self.requests_label.configure(text=text)

    def _on_open(self):
        self.plugin.take_requests(self.open_var.get())

    def _on_auto(self):
        self.plugin.change(auto_requests=self.auto_var.get())
        self.plugin._check_live()       # (the stream may be on already)

    def refresh_open(self):
        """(A mod can change it from chat.)"""
        self.open_var.set(self.plugin.settings["requests"])
        self._requests_text()

    def _on_request_right_click(self, event):
        row = self.table.identify_row(event.y)
        request = next((r for r in self.plugin.requests.open if r["path"] == row), None)
        if request is None:
            return
        if row not in self.table.selection():
            self.table.selection_set(row)
        menu = self._menu()
        menu.add_command(label="Remove", command=self._remove_requests)
        menu.add_separator()
        self.plugin.blocked.add_viewer_items(menu, request["user_id"], request["user"])
        menu.tk_popup(event.x_root, event.y_root)

    def _remove_requests(self):
        chosen = self.table.selection()
        if chosen:
            self.plugin.requests.remove(chosen)

    # ------------------------------------------------------------ Request history
    def _build_history(self, page):
        top = ttk.Frame(page)
        top.pack(fill="x", pady=(0, 10))
        ttk.Label(top, text="Search").pack(side="left", padx=(0, 12))
        self.history_label = ttk.Label(top, style="Muted.TLabel")
        self.history_label.pack(side="right", padx=(12, 0))
        box, self.history_entry = self._entry(top, 34)
        box.pack(side="left")
        self.history_entry.bind("<KeyRelease>", lambda e: self.refresh_history())
        bottom = ttk.Frame(page, padding=(0, 12, 0, 0))
        bottom.pack(side="bottom", fill="x")
        ttk.Button(bottom, text="Clear history…", takefocus=0, command=self._clear_history).pack(side="left")
        self.history_buttons = [
            ttk.Button(bottom, text="Add to playlist", takefocus=0, command=self._history_menu),
            ttk.Button(bottom, text="Add to Up next", takefocus=0, command=self._history_up_next)]
        for button, gap in zip(self.history_buttons, (0, 8)):
            button.pack(side="right", padx=(0, gap))
        table = self.history_table = self._table(page, [
            ("time", "TIME", 125, False), ("title", "TITLE", 130, True), ("artist", "ARTIST", 90, True),
            ("user", "REQUESTED BY", 100, True), ("result", "RESULT", 115, False)], 8, "extended")
        table.tag_configure("day", foreground=self.colors["MUTED"], font=("Segoe UI", 9, "bold"))
        table.tag_configure("gone", foreground=self.colors["MUTED"])
        table.bind("<<TreeviewSelect>>", lambda e: self._history_chosen())
        table.bind("<Button-1>", self._on_history_press)
        table.bind("<Button-3>", self._on_history_right_click)
        for event in ("<<TreeviewOpen>>", "<<TreeviewClose>>"):      # (a double click, or the arrow keys)
            table.bind(event, lambda e: self.win.after_idle(self._history_arrows))
        self._history_rows = {}             # row -> its request
        self._days_open = {}                # day -> open or closed, as the user left it
        self._history_search = ""
        self.refresh_history()

    def refresh_history(self):
        table, text = self.history_table, self.history_entry.get().strip()
        rows = table.get_children()
        chosen, top = set(table.selection()), table.yview()[0]
        if not self._history_search:        # (while searching, every day is open)
            self._days_open.update({row: bool(table.item(row, "open")) for row in rows})
        searched, self._history_search = self._history_search, text
        table.delete(*rows)
        self._history_rows = {}
        days, count = self.plugin.history.days(text), 0
        for i, (day, entries) in enumerate(days):
            row = f"day{day.isoformat()}"
            table.insert("", "end", iid=row, text=f"▾  {day_name(day).upper()}", tags=("day",),
                         open=bool(text) or self._days_open.get(row, i == 0),
                         values=(f"{len(entries)} song{'' if len(entries) == 1 else 's'}",))
            for entry in entries:
                song = f"{row}/{entry['asked']}"
                table.insert(row, "end", iid=song, text=time.strftime("%H:%M", time.localtime(entry["asked"])),
                             values=(entry["title"], entry["artist"], ("★ " if entry.get("paid") else "") + entry["user"],
                                     result(entry)), tags=() if self.api.song(entry["path"]) else ("gone",))
                self._history_rows[song] = entry
                count += 1
        self._history_arrows()
        table.selection_set([row for row in chosen if table.exists(row)])
        table.yview_moveto(0 if text != searched else top)
        self.history_label.configure(text=f"{count} request{'' if count == 1 else 's'}" if count else
                                     "Nothing found" if text else "No requests yet")
        self._history_chosen()

    def _history_arrows(self):
        """Is a day open or closed?"""
        table = self.history_table
        if table.winfo_exists():
            for row in table.get_children():
                table.item(row, text=("▾" if table.item(row, "open") else "▸") + table.item(row, "text")[1:])

    def _on_history_press(self, event):
        """The arrow of a day opens and closes it; next to it a click chooses the whole day."""
        table, row = self.history_table, self.history_table.identify_row(event.y)
        if event.x > 24 or row not in table.get_children():
            return None
        table.item(row, open=not table.item(row, "open"))
        self._history_arrows()
        return "break"

    def _on_history_right_click(self, event):
        row = self.history_table.identify_row(event.y)
        if not row:
            return
        if row not in self.history_table.selection():
            self.history_table.selection_set(row)
            self._history_chosen()              # (the event for this comes later)
        menu, entry = self._menu(), self._history_rows.get(row)
        menu.add_command(label="Add to Up next", command=self._history_up_next,
                         state="normal" if self._history_songs() else "disabled")
        if entry is not None and entry.get("user_id"):
            menu.add_separator()
            self.plugin.blocked.add_viewer_items(menu, entry["user_id"], entry["user"])
        menu.tk_popup(event.x_root, event.y_root)

    def _history_songs(self):
        """The songs that are chosen (with a day: all of them), the oldest first, if the player still has them."""
        chosen = set(self.history_table.selection())
        paths = [entry["path"] for row, entry in reversed(self._history_rows.items())
                 if chosen and (row in chosen or row.split("/")[0] in chosen)]
        return [path for path in dict.fromkeys(paths) if self.api.song(path)]

    def _history_chosen(self):
        state = "!disabled" if self._history_songs() else "disabled"
        for button in self.history_buttons:
            button.state([state])

    def _history_up_next(self):
        paths = self._history_songs()
        added = self.api.add_to_up_next(paths)
        self.history_label.configure(text=f"{added} added to Up next" if added else
                                     "That's in Up next already" if len(paths) == 1 else "Those are in Up next already")

    def _history_menu(self):
        """Which playlist? A new one gets the name of today."""
        button, menu = self.history_buttons[0], self._menu()
        names, today = self.api.playlists(), time.localtime()
        new = f"Requests {today.tm_mday} {time.strftime('%B', today)}"
        if new not in names:
            menu.add_command(label=f"New playlist “{new}”", command=lambda: self._to_playlist(new))
            if names:
                menu.add_separator()
        for name in names:
            menu.add_command(label=name, command=lambda n=name: self._to_playlist(n))
        menu.tk_popup(button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())

    def _to_playlist(self, name):
        there = self.api.get_playlist(name) or []
        new = [p for p in self._history_songs() if p not in there]
        if new:
            self.api.save_playlist(name, there + new)
        self.history_label.configure(text=f"{len(new)} added to “{name}”" if new else f"Already in “{name}”")

    def _clear_history(self):
        if self.plugin.history.entries and messagebox.askyesno(
                "Clear history", "Forget all requests in this list? Songs that are still waiting stay in it, and "
                "nothing happens to the songs themselves.", parent=self.win):
            self.plugin.history.clear()

    # ------------------------------------------------------------ Connection
    def _build_connection(self, page):
        # Only one of these three is shown, see refresh().
        self.setup = ttk.Frame(page)
        for i, text in enumerate(STEPS, 1):
            row = ttk.Frame(self.setup)
            row.pack(fill="x", pady=(0, 10))
            ttk.Label(row, text=f"{i}.", width=3).pack(side="left", anchor="n")
            ttk.Label(row, text=text, wraplength=WIDTH - 30, justify="left").pack(side="left", anchor="w")
        ttk.Button(self.setup, text="Open Twitch's developer site", takefocus=0,
                   command=lambda: webbrowser.open(CONSOLE_URL)).pack(anchor="w", pady=(2, 18))
        row = ttk.Frame(self.setup)
        row.pack(fill="x")
        ttk.Label(row, text="Client ID").pack(side="left", padx=(0, 12))
        self.connect_button = ttk.Button(row, text="Connect", style="Accent.TButton", takefocus=0,
                                         command=self._connect)
        self.connect_button.pack(side="right", padx=(8, 0))
        box, self.client_entry = self._entry(row, 36)
        box.pack(side="left", fill="x", expand=True)
        self.client_entry.insert(0, self.plugin.settings["client_id"])
        self.client_entry.bind("<Return>", lambda e: self._connect())
        row = ttk.Frame(self.setup)
        row.pack(fill="x", pady=(8, 0))
        ttk.Label(row, text="Client secret").pack(side="left", padx=(0, 12))
        box, self.setup_secret = self._entry(row, 36)
        self.setup_secret.configure(show="•")
        box.pack(side="left", fill="x", expand=True)
        self.setup_secret.bind("<Return>", lambda e: self._connect())
        ttk.Label(self.setup, style="Muted.TLabel", wraplength=WIDTH, justify="left",
                  text="Only if your app is Confidential: then the player answers in your own chat only during a "
                       "shared chat. Leave it empty otherwise.").pack(anchor="w", pady=(6, 0))
        self.login_label = ttk.Label(self.setup, wraplength=WIDTH, justify="left")
        self.login_label.pack(anchor="w", pady=(12, 0))
        ttk.Label(self.setup, style="Muted.TLabel", wraplength=WIDTH, justify="left",
                  text="You approve this on Twitch's own page, so the player never sees your password. It asks to "
                       "read chat, send messages and manage channel point rewards. The answers come from the account you approve it with, so "
                       "use your bot account there if you have one.").pack(anchor="w", pady=(12, 0))

        self.waiting = ttk.Frame(page)
        ttk.Label(self.waiting, wraplength=WIDTH, justify="left",
                  text="Check that Twitch shows this code, and approve it there:").pack(anchor="w")
        self.code_label = ttk.Label(self.waiting, font=("Consolas", 30, "bold"), foreground=self.colors["ACCENT"])
        self.code_label.pack(anchor="w", pady=(14, 14))
        row = ttk.Frame(self.waiting)
        row.pack(anchor="w")
        ttk.Button(row, text="Open Twitch again", takefocus=0, command=self.open_login_page).pack(side="left")
        self.copy_button = ttk.Button(row, text="Copy the link", takefocus=0, command=self._copy_link)
        self.copy_button.pack(side="left", padx=8)
        ttk.Button(row, text="Cancel", takefocus=0, command=self.plugin.cancel_login).pack(side="left")
        self.waiting_label = ttk.Label(self.waiting, style="Muted.TLabel", wraplength=WIDTH, justify="left")
        self.waiting_label.pack(anchor="w", pady=(16, 0))

        self.connected = ttk.Frame(page)
        self._heading(self.connected, "STATUS", first=True)
        row = ttk.Frame(self.connected)
        row.pack(fill="x")
        ttk.Button(row, text="Log out", takefocus=0, command=self._log_out).pack(side="right")
        self.toggle_button = ttk.Button(row, takefocus=0, command=self._toggle)
        self.toggle_button.pack(side="right", padx=8)
        self.status_label = ttk.Label(row, wraplength=400, justify="left")
        self.status_label.pack(side="left")
        self.account_label = ttk.Label(self.connected, style="Muted.TLabel")
        self.account_label.pack(anchor="w", pady=(4, 0))

        self.missing_row = ttk.Frame(self.connected)
        self.allow_button = ttk.Button(self.missing_row, text="Allow…", style="Accent.TButton", takefocus=0, command=self.plugin.allow)
        self.allow_button.pack(side="right", padx=(12, 0))
        self.missing_label = ttk.Label(self.missing_row, wraplength=WIDTH - 120, justify="left")
        self.missing_label.pack(side="left")

        self._heading(self.connected, "CHAT")
        row = ttk.Frame(self.connected)
        row.pack(fill="x")
        ttk.Label(row, text="Channel").pack(side="left", padx=(0, 12))
        box, self.channel_entry = self._entry(row, 26)
        box.pack(side="left")
        ttk.Button(row, text="Use", takefocus=0, command=self._use_channel).pack(side="left", padx=8)
        self.channel_entry.bind("<Return>", lambda e: self._use_channel())
        ttk.Label(self.connected, style="Muted.TLabel", wraplength=WIDTH, justify="left",
                  text="The chat to answer in. If you logged in with a bot account, put your own channel here."
                  ).pack(anchor="w", pady=(6, 0))

        self._build_shared(self.connected)

        self._heading(self.connected, "LAST COMMANDS")
        self.recent = self._table(self.connected, [("time", "TIME", 65, False), ("user", "VIEWER", 110, False),
                                                   ("typed", "TYPED", 170, True), ("answer", "ANSWER", 300, True)],
                                  5, "none")

    def _build_shared(self, page):
        self._heading(page, "SHARED CHAT")
        self.shared_label = ttk.Label(page, wraplength=WIDTH, justify="left")
        self.shared_label.pack(anchor="w")
        self.shared_info = ttk.Label(page, style="Muted.TLabel", wraplength=WIDTH, justify="left")
        self.shared_steps = ttk.Frame(page)
        for i, text in enumerate(SECRET_STEPS, 1):
            row = ttk.Frame(self.shared_steps)
            row.pack(fill="x", pady=(6, 0))
            ttk.Label(row, text=f"{i}.", width=3).pack(side="left", anchor="n")
            ttk.Label(row, text=text, wraplength=WIDTH - 30, justify="left").pack(side="left", anchor="w")
        self.secret_row = row = ttk.Frame(page)
        ttk.Label(row, text="Client secret").pack(side="left", padx=(0, 12))
        box, self.secret_entry = self._entry(row, 26)
        self.secret_entry.configure(show="•", disabledbackground=self.colors["PANEL"],
                                    disabledforeground=self.colors["MUTED"])
        box.pack(side="left")
        self.secret_entry.bind("<Return>", lambda e: self._use_secret())
        self.secret_button = ttk.Button(row, takefocus=0)
        self.secret_button.pack(side="left", padx=8)
        self.apps_button = ttk.Button(row, text="Open Twitch's developer site", takefocus=0,
                                      command=lambda: webbrowser.open(APPS_URL))
        self.shared_note = ttk.Label(page, style="Muted.TLabel", wraplength=WIDTH, justify="left")
        self.shared_note.pack(anchor="w", pady=(6, 0))
        self.shared_error = ttk.Label(page, wraplength=WIDTH, justify="left", foreground=RED)

    @staticmethod
    def _names(names):
        if not names:
            return "other channels"
        return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]

    def refresh_shared(self):
        plugin = self.plugin
        has, names = bool(plugin.account.secret), plugin.shared
        if names is None:
            self.shared_label.configure(text="Not in a shared chat right now.", foreground=self.colors["FG"])
        else:
            self.shared_label.configure(text=f"●  In a shared chat with {self._names(names)}",
                                        foreground=self.colors["ACCENT"] if has else YELLOW)
        if names is not None and has:
            info = "Answers and announcements stay in your own chat. Viewers in the other channels can't request songs."
        elif names is not None:
            where = f"{names[0]}'s chat" if len(names) == 1 else f"the chats of {self._names(names)}"
            info = (f"Twitch shows the player's answers in {where} too. To keep them in your own chat, fill in the "
                    "Client secret below.")
        elif not has:
            info = ("In a shared chat, Twitch shows the player's answers in the chat of every channel in it. To keep "
                    "them in your own chat, the player needs the Client secret of your app:")
        else:
            info = ""
        if info:
            self.shared_info.configure(text=info)
            self.shared_info.pack(anchor="w", pady=(4, 0), after=self.shared_label)
        else:
            self.shared_info.pack_forget()
        self.secret_row.pack(fill="x", pady=(12, 0), before=self.shared_note)
        if has:
            self.shared_steps.pack_forget()
        else:
            self.shared_steps.pack(fill="x", before=self.secret_row)

        entry = self.secret_entry
        if has:
            entry.configure(state="normal")
            entry.delete(0, "end")
            entry.insert(0, "•" * 20)
            entry.configure(state="disabled")
            self.secret_button.configure(text="Remove", style="TButton", command=self._remove_secret)
            self.apps_button.pack_forget()
        else:
            if str(entry.cget("state")) == "disabled":
                entry.configure(state="normal")
                entry.delete(0, "end")
            self.secret_button.configure(text="Log in again", style="Accent.TButton", command=self._use_secret)
            self.apps_button.pack(side="left")
        if has and not plugin.account.can_bot:
            note, color = "Twitch has to allow this once: until then, the player stays quiet during a shared chat.", YELLOW
        elif has:
            note, color = "✓ Set up: during a shared chat, the player answers in your own chat only. Outside of one, " \
                          "nothing changes.", self.colors["MUTED"]
        else:
            note, color = "The secret is kept on this PC, encrypted for your Windows account, just like your login.", \
                self.colors["MUTED"]
        self.shared_note.configure(text=note, foreground=color)
        if has and not plugin.account.can_bot:
            self.secret_button.configure(text="Allow…", style="Accent.TButton", command=lambda: self.plugin.allow(False))

        if plugin.secret_error:
            error = plugin.secret_error
        elif plugin.shared_problem and names is not None:
            error = (f"An answer wasn't sent: {plugin.shared_problem}\nWhile in a shared chat, the player stays quiet "
                     "rather than answering in every channel. Requests still work and still show in Up next.")
        else:
            error = ""
        if error:
            self.shared_error.configure(text=error)
            self.shared_error.pack(anchor="w", pady=(8, 0), after=self.shared_note)
        else:
            self.shared_error.pack_forget()

    def _use_secret(self):
        secret = self.secret_entry.get().strip()
        if not secret:
            self.plugin.secret_error = "Paste the Client secret first: a row of letters and numbers."
            self.refresh_shared()
            return
        self.plugin.use_secret(self.plugin.settings["client_id"], secret)

    def _remove_secret(self):
        if messagebox.askyesno("Remove the Client secret", "Forget the Client secret? In a shared chat, the "
                               "player's answers then go to every channel again. If your app on Twitch is still "
                               "Confidential, Twitch may ask you to log in again.", parent=self.win):
            self.plugin.remove_secret()

    def refresh(self):
        """Show how things are now."""
        plugin = self.plugin
        asking = plugin.state == "asking"
        if plugin.code and not plugin.allowing:
            shown = self.waiting
            self.waiting_label.configure(text=(
                "For another account, such as a bot: copy the link, and open it in a private browser window where "
                "you log in with that account.") if asking else (
                f"Approve this one as {plugin.settings['channel']}. If your browser is logged in with your bot "
                "account: copy the link, and open it in a private window."))
            self.code_label.configure(text=plugin.code[0])
            self.copy_button.configure(text="Copy the link")
        elif plugin.account.ready and not asking:
            shown = self.connected
        else:
            shown = self.setup
        for frame in (self.setup, self.waiting, self.connected):
            if frame is not shown:
                frame.pack_forget()
        shown.pack(fill="both", expand=True)

        self.connect_button.configure(text="Connecting…" if asking else "Connect")
        self.connect_button.state(["disabled" if asking else "!disabled"])
        ended = "Your Twitch login has ended. Click Connect to log in again." if plugin.state == "login" else ""
        self.login_label.configure(text=plugin.login_error or plugin.secret_error or ended)

        self._requests_text()
        self.refresh_shared()
        self.refresh_points()
        self.refresh_bits()
        missing = [what for what, _second in plugin.missing()]
        if missing or plugin.allowing:
            text = plugin.asking_text() or f"Twitch still has to allow {' and '.join(missing)}. You only say yes in your browser: " \
                                           "you don't need your keys for it."
            self.missing_label.configure(text=text + (f"\n{plugin.login_error}" if plugin.login_error else ""))
            self.allow_button.configure(text="Open it again" if plugin.allowing else "Allow…",
                                        command=plugin.open_code if plugin.allowing else plugin.allow)
            self.missing_row.pack(fill="x", pady=(14, 0), after=self.account_label)
        else:
            self.missing_row.pack_forget()
        self.refresh_messages()
        channel = plugin.settings["channel"] or plugin.account.name
        self.status_label.configure(text={
            "connected": f"●  Connected to {channel}'s chat",
            "connecting": "Connecting…",
            "leaving": "Logging out…",
            "waiting": "No connection with Twitch. Trying again by itself…",
            "error": plugin.detail}.get(plugin.state, "Not connected"),
            foreground=self.colors["ACCENT" if plugin.state == "connected" else "FG"])
        self.account_label.configure(text=f"Logged in as {plugin.account.name}")
        self.toggle_button.configure(text="Connect" if plugin.state in ("off", "error") else "Disconnect")
        if self.win.focus_get() is not self.channel_entry:
            self.channel_entry.delete(0, "end")
            self.channel_entry.insert(0, channel)

    def refresh_recent(self):
        self.recent.delete(*self.recent.get_children())
        for when, user, typed, answer in self.plugin.recent:
            self.recent.insert("", "end", text=when, values=(user, typed, answer))

    def _connect(self):
        client_id = self.client_entry.get().strip()
        secret = self.setup_secret.get().strip()
        if self.plugin.state == "asking":
            return
        if not (client_id.isascii() and client_id.isalnum()):
            self.plugin.login_error = ("That isn't a Client ID: it only has letters and numbers." if client_id else
                                       "Paste the Client ID first: a row of letters and numbers.")
            self.refresh()
            return
        if secret:
            self.plugin.use_secret(client_id, secret)
        else:
            self.plugin.log_in(client_id)

    def open_login_page(self):
        self.show_page(CONNECTION)          # it shows the code
        link = self.plugin.code[1] if self.plugin.code else ""
        if link.startswith("https://"):
            webbrowser.open(link)

    def _copy_link(self):
        if self.plugin.code:
            self.win.clipboard_clear()
            self.win.clipboard_append(self.plugin.code[1])
            self.copy_button.configure(text="Copied")

    def _toggle(self):
        if self.plugin.state == "leaving":
            return
        if self.plugin.state in ("off", "error"):
            self.plugin.change(connect=True)
            self.plugin.connect()
        else:
            self.plugin.change(connect=False)     # stays off the next time too
            self.plugin.disconnect()

    def _log_out(self):
        if messagebox.askyesno("Log out", "Log out of Twitch? The commands stop working until you connect again.",
                               parent=self.win):
            self.plugin.log_out()

    def _use_channel(self):
        # A link is fine too, like https://www.twitch.tv/name
        name = self.channel_entry.get().strip().rstrip("/").rpartition("/")[2].lstrip("@#").lower()
        self.win.focus_set()
        self.plugin.points.pause()          # (from the channel we leave)
        self.plugin.change(channel="" if name == self.plugin.account.name else name)
        if self.plugin.state == "off":
            self.refresh()
        else:
            self.plugin.connect()

    # ------------------------------------------------------------ Commands
    def _build_commands(self, page):
        self._heading(page, "IN CHAT", first=True)
        self.command_rows = {}
        for key, (_, about) in self.commands.items():
            on, name = self.plugin.command(key)
            row = ttk.Frame(page)
            row.pack(fill="x", pady=(0, 6))
            var = tk.BooleanVar(self.win, on)
            ttk.Checkbutton(row, variable=var, takefocus=0,
                            command=lambda k=key, v=var: self.plugin.change_command(k, on=v.get())).pack(side="left")
            box, entry = self._entry(row, 16)
            box.pack(side="left", padx=(4, 14))
            entry.insert(0, name)
            for event in ("<Return>", "<FocusOut>"):
                entry.bind(event, lambda e, k=key: self._rename(k))
            ttk.Label(row, text=about).pack(side="left")
            self.command_rows[key] = (var, entry)
        ttk.Label(page, style="Muted.TLabel", wraplength=WIDTH, justify="left",
                  text="Click a name to change it. If Streamer.bot or another bot has the same command, turn one "
                       "of them off, or viewers get two answers.").pack(anchor="w", pady=(6, 0))

        self.choices = {}
        ttk.Frame(page, height=8).pack()
        self._choice(page, "announce", "Tell chat when a new song starts", list(ANNOUNCE), list(ANNOUNCE.values()))

        self._heading(page, "AGAINST SPAM")
        self._choice(page, "cooldown", "Wait between two answers to the same command", COOLDOWNS,
                     [f"{n} seconds" if n else "Off" for n in COOLDOWNS])
        ttk.Label(page, style="Muted.TLabel", wraplength=WIDTH, justify="left",
                  text="For song requests, this counts for each viewer separately. You and your mods have no limits "
                       "and always get an answer. Your own skip always works right away.").pack(anchor="w", pady=(6, 0))

    # ------------------------------------------------------------ Request rules
    def _build_rules(self, page):
        self._heading(page, "SONG REQUESTS", first=True)
        self._choice(page, "pick", "If more songs fit a request", (True, False), PICK)
        ttk.Label(page, style="Muted.TLabel", wraplength=WIDTH, justify="left",
                  text="The best one is one of your favourites, or else what you play the most. Either way, viewers can "
                       f"choose another one from the answer by its number, such as {self.plugin.command('sr')[1]} 2."
                  ).pack(anchor="w", pady=(0, 8))
        self._choice(page, "links", "Links to YouTube, Spotify and SoundCloud", list(LINKS), list(LINKS.values()))
        ttk.Label(page, style="Muted.TLabel", wraplength=WIDTH, justify="left",
                  text="A song that isn't in your library yet is downloaded first. That needs the YouTube plugin, with "
                       "a download folder. “Only music” takes nothing but songs that are on YouTube Music."
                  ).pack(anchor="w", pady=(0, 8))
        self._choice(page, "tell_download", "Tell chat that a song is being downloaded", (True, False), ("Yes", "No"))
        self._choice(page, "longest", "Longest song", LONGEST, [f"{n} minutes" if n else "No limit" for n in LONGEST])
        self._choice(page, "repeat_after", "A song that was played can be requested again", list(AFTER), list(AFTER.values()))
        self._choice(page, "first", "Place in Up next", (False, True), PLACES)
        playlists = list(self.api.playlists())
        self._choice(page, "random_from", f"{self.plugin.command('sr')[1]} random, with nothing after it, picks from",
                     ["", *playlists], ["Earlier requests", *playlists])
        self._heading(page, "SKIPPING")
        self._choice(page, "skip_mods", "Mods needed to skip a song", SKIP_MODS, [str(n) for n in SKIP_MODS])
        self._choice(page, "skip_viewers", "Viewers needed to skip a song", SKIP_VIEWERS,
                     [str(n) if n else "0 (only mods)" for n in SKIP_VIEWERS])
        self._choice(page, "skipped", "If a song that was downloaded for a request is skipped", list(ACTIONS),
                     list(ACTIONS.values()), self._show_within)
        self._choice(page, "skipped_within", "Only if it's skipped within", list(WITHIN), list(WITHIN.values()))
        ttk.Label(page, style="Muted.TLabel", wraplength=WIDTH, justify="left",
                  text="It goes to the Recycle Bin, 10 seconds after the skip. Songs you had already always stay, and so "
                       "do your favourites and songs in a playlist. One that's taken out of the queue before it played is "
                       "deleted too, but not blocked.").pack(anchor="w")
        self._show_within()

    def _show_within(self):
        keeps = self.plugin.settings["skipped"] == "keep"
        self.choices["skipped_within"].configure(state="disabled" if keeps else "readonly")

    def _choice(self, page, setting, label, values, texts, then=None):
        """A line with a setting to choose from a list."""
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(0, 6))
        ttk.Label(row, text=label).pack(side="left")
        box = ttk.Combobox(row, state="readonly", width=21, values=texts)
        now = self.plugin.settings[setting]
        box.set(texts[values.index(now)] if now in values else now)
        box.pack(side="right")

        def chosen(event=None):
            self.plugin.change(**{setting: values[box.current()]})
            box.selection_clear()
            if then is not None:
                then()
        box.bind("<<ComboboxSelected>>", chosen)
        self.choices[setting] = box

    def _rename(self, key):
        entry = self.command_rows[key][1]
        name = "".join(entry.get().split())
        if name.strip("!"):
            if name[0].isalnum():
                name = "!" + name
            taken = {self.plugin.command(k)[1].casefold() for k in self.commands if k != key}
            if name != self.plugin.command(key)[1] and name.casefold() not in taken:
                self.plugin.change_command(key, name=name)
        entry.delete(0, "end")
        entry.insert(0, self.plugin.command(key)[1])

    # ------------------------------------------------------------ Who can request
    def _build_viewers(self, page):
        command = self.plugin.command("sr")[1]
        self._heading(page, f"WITH {command.upper()}", first=True)
        self._choice(page, "sr_who", f"Who can use {command}", list(WHO), list(WHO.values()))
        limits = [str(n) if n else "No limit" for n in PER_VIEWER]
        self._choice(page, "per_viewer", "Waiting songs per viewer", PER_VIEWER, limits)
        for setting, label in (("per_sub", "Waiting songs per subscriber"), ("per_vip", "Waiting songs per VIP")):
            self._choice(page, setting, label, (SAME, *PER_VIEWER), ["Same as other viewers", *limits])
        ttk.Label(page, style="Muted.TLabel", wraplength=WIDTH, justify="left",
                  text="Somebody who is more than one of these gets the highest number. You and your mods can always "
                       "request songs, without a limit.").pack(anchor="w", pady=(6, 0))
        page = self.points_who = ttk.Frame(page)
        page.pack(fill="x")
        self._heading(page, "WITH CHANNEL POINTS")
        self._choice(page, "points_who", "Who can request a song with channel points", list(WHO), list(WHO.values()))
        ttk.Label(page, style="Muted.TLabel", wraplength=WIDTH, justify="left",
                  text="Others get their points back. The numbers above don't count for requests with channel points."
                  ).pack(anchor="w", pady=(6, 0))

    # ------------------------------------------------------------ Blocked songs and viewers
    def _build_blocked(self, page):
        ttk.Label(page, style="Muted.TLabel", wraplength=WIDTH, justify="left",
                  text="Viewers can't request these, also not with a link or with channel points. To add a song, album "
                       "or artist, right-click it in the player and choose “Not for song requests”. An artist that "
                       "isn't in your library can be typed here.\n\nTo block a viewer, right-click one of their songs on the "
                       "page Requests or Request history, or in the Song requests block."
                  ).pack(anchor="w", pady=(0, 12))
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(0, 12))
        ttk.Label(row, text="Artist").pack(side="left", padx=(0, 12))
        ttk.Button(row, text="Block", takefocus=0, command=self._block_artist).pack(side="right", padx=(8, 0))
        box, self.artist_entry = self._entry(row, 40)
        box.pack(side="left", fill="x", expand=True)
        self.artist_entry.bind("<Return>", lambda e: self._block_artist())
        bottom = ttk.Frame(page, padding=(0, 12, 0, 0))
        bottom.pack(side="bottom", fill="x")
        ttk.Button(bottom, text="Allow again", takefocus=0, command=self._allow).pack(side="right")
        self.blocked_label = ttk.Label(bottom, style="Muted.TLabel")
        self.blocked_label.pack(side="left")
        self.blocked_list = self._table(page, [("name", "NAME", 340, True), ("album", "ALBUM", 190, True),
                                               ("kind", "BLOCKED", 90, False)], 8, "extended")
        self.blocked_list.bind("<Delete>", lambda e: self._allow())
        self.refresh_blocked()

    def refresh_blocked(self):
        self._blocked_rules = {}
        table = self.blocked_list
        table.delete(*table.get_children())
        for user_id, name in reversed(self.plugin.blocked.viewers):
            self._blocked_rules[table.insert("", "end", text=name, values=("", "Viewer"))] = ("viewer", user_id, name)
        for rule in reversed(self.plugin.blocked.rules):          # the newest one at the top
            row = table.insert("", "end", text=named(rule),
                               values=(rule[3] if rule[0] == "song" else "", KINDS[rule[0]]))
            self._blocked_rules[row] = rule
        self.blocked_label.configure(text="" if self._blocked_rules else "Nothing is blocked.")

    def _block_artist(self):
        name = " ".join(self.artist_entry.get().split())
        if name:
            self.plugin.blocked.change([["artist", name]], True)
            self.artist_entry.delete(0, "end")

    def _allow(self):
        chosen = [self._blocked_rules[row] for row in self.blocked_list.selection()]
        songs = [rule for rule in chosen if rule[0] != "viewer"]
        for _, user_id, name in (rule for rule in chosen if rule[0] == "viewer"):
            self.plugin.blocked.change_viewer(user_id, name, False)
        if songs:
            self.plugin.blocked.change(songs, False)

    # ------------------------------------------------------------ Questions
    def _build_questions(self, page):
        self.questions_var = tk.BooleanVar(self.win, self.plugin.questions()[0])
        ttk.Checkbutton(page, text="Answer when somebody asks which song is playing", variable=self.questions_var,
                        takefocus=0, command=lambda: self.plugin.change_questions(on=self.questions_var.get())
                        ).pack(anchor="w")
        ttk.Label(page, style="Muted.TLabel", wraplength=WIDTH, justify="left",
                  text="They get the same answer as with !song, but only while a song is playing. Small "
                       "differences don't matter: “whats” or “what is”, “he” or “you”, “track” or “song”."
                  ).pack(anchor="w", pady=(6, 0))

        self._heading(page, "TRY A MESSAGE, OR ADD YOUR OWN")
        row = ttk.Frame(page)
        row.pack(fill="x")
        self.add_question_button = ttk.Button(row, text="Add", takefocus=0, command=self._add_question)
        self.add_question_button.pack(side="right", padx=(8, 0))
        box, self.question_entry = self._entry(row, 40)
        box.pack(side="left", fill="x", expand=True)
        self.question_entry.bind("<KeyRelease>", lambda e: e.keysym != "Return" and self._try_question())
        self.question_entry.bind("<Return>", lambda e: self._add_question())
        self.question_label = ttk.Label(page, style="Muted.TLabel", wraplength=WIDTH, justify="left")
        self.question_label.pack(anchor="w", pady=(6, 0))

        self._heading(page, "QUESTIONS THAT GET AN ANSWER")
        bottom = ttk.Frame(page, padding=(0, 12, 0, 0))
        bottom.pack(side="bottom", fill="x")
        ttk.Button(bottom, text="Remove", takefocus=0, command=self._remove_questions).pack(side="right")
        self.standard_button = ttk.Button(bottom, text="Standard ones back", takefocus=0,
                                          command=self._standard_questions)
        self.question_list = self._table(page, [("text", "QUESTION", 420, True), ("kind", "", 120, False)], 8,
                                         "extended")
        self.question_list.bind("<Delete>", lambda e: self._remove_questions())
        self._show_questions()
        self._try_question()

    def _show_questions(self):
        _on, own, standard = self.plugin.questions()
        table = self.question_list
        table.delete(*table.get_children())
        for text in reversed(own):          # the newest one at the top
            table.insert("", "end", text=text, values=("Your own",))
        for text in standard:
            table.insert("", "end", text=text, values=("Standard",))
        if self.plugin.settings["questions"].get("without"):
            self.standard_button.pack(side="left")
        else:
            self.standard_button.pack_forget()

    def _try_question(self):
        text = self.question_entry.get().strip()
        known = bool(text) and self.plugin.is_question(text)
        self.add_question_button.state(["disabled" if known or not text else "!disabled"])
        self.question_label.configure(
            text="Type what a viewer could ask, to see if it gets an answer." if not text else
            "✓ This gets an answer already." if known else "This doesn't get an answer yet. Click Add to change that.",
            foreground=self.colors["ACCENT" if known else "MUTED"])

    def _add_question(self):
        text = self.question_entry.get()
        if self.plugin.is_question(text.strip()):
            return
        problem = self.plugin.add_question(text)
        if problem:
            self.question_label.configure(text=problem, foreground=self.colors["FG"])
            return
        self.question_entry.delete(0, "end")
        self._show_questions()
        self._try_question()
        self.question_label.configure(text=f"✓ Added: {' '.join(text.split())}", foreground=self.colors["ACCENT"])

    def _remove_questions(self):
        chosen = {str(self.question_list.item(row, "text")) for row in self.question_list.selection()}
        if chosen:
            self.plugin.remove_questions(chosen)
            self._show_questions()
            self._try_question()

    def _standard_questions(self):
        self.plugin.change_questions(without=[])
        self._show_questions()
        self._try_question()

    # ------------------------------------------------------------ Messages
    def _build_messages(self, page):
        # (Only here while another plugin has the page Commands.)
        before = self.choices["announce"]
        self.news_row = ttk.Frame(page)
        self._choice(self.news_row, "announce", "Tell chat when a new song starts", list(ANNOUNCE), list(ANNOUNCE.values()))
        self.news_box, self.choices["announce"] = self.choices["announce"], before
        self._first_row = ttk.Frame(page)
        self._first_row.pack(fill="x")
        self._choice(self._first_row, "send_as", "Send messages as", list(texts.WAYS), list(texts.WAYS.values()), self._new_way)
        self.color_row = ttk.Frame(page)
        self.color_row.pack(fill="x")
        self._choice(self.color_row, "announce_color", "Colour of announcements", list(texts.COLORS),
                     list(texts.COLORS.values()))
        self.announce_row = ttk.Frame(self.color_row)
        self.announce_label = ttk.Label(self.announce_row, wraplength=WIDTH - 130, justify="left")
        self.announce_label.pack(side="left")
        self.announce_button = ttk.Button(self.announce_row, text="Log in again", takefocus=0, command=self._messages_login)

        bottom = ttk.Frame(page, padding=(0, 12, 0, 0))
        bottom.pack(side="bottom", fill="x")
        box = tk.Frame(bottom, bg=self.colors["PANEL"])
        box.pack(fill="x")
        self.text_box = self._text(box, 4, "PANEL", "FG")
        self.text_box.tag_configure("line", lmargin2=16, spacing3=2)      # (where the next text starts)
        self.text_box.pack(fill="x", padx=8, pady=5)
        self.text_box.bind("<KeyRelease>", lambda e: self._typed())
        self.text_box.bind("<ButtonRelease-1>", lambda e: self._show_example())
        self.text_box.bind("<Tab>", lambda e: (self.way_box.focus_set(), "break")[1])
        self.text_box.bind("<FocusOut>", lambda e: self._keep_text())
        self.plugin.api.field_menu(self.text_box, lambda: self._words_of(self.editing), self._typed)
        self.words = self.plugin.api.field_list(bottom, [], lambda: self.text_box, 2, self._typed)
        self.lines_row = ttk.Frame(bottom)
        self.lines_row.pack(fill="x", pady=(6, 0))
        ttk.Label(self.lines_row, style="Muted.TLabel", text="Press Enter for another text: each line is one."
                  ).pack(side="left")
        self.lines_box = ttk.Combobox(self.lines_row, state="readonly", width=21, values=MORE_LINES)
        self.lines_box.bind("<<ComboboxSelected>>", self._on_lines)
        self.words_hint = ttk.Label(bottom, style="Muted.TLabel")
        self.words_hint.pack(anchor="w", pady=(6, 2))
        self.words.frame.pack(fill="x")
        self.example = self._text(bottom, 2, "BG", "FG")
        self.example.configure(state="disabled", cursor="arrow", takefocus=0)
        self.example.pack(fill="x", pady=(4, 8))
        row = ttk.Frame(bottom)
        row.pack(fill="x")
        self.way_label = ttk.Label(row, text="Send this one as")
        self.way_label.pack(side="left", padx=(0, 12))
        self.way_box = ttk.Combobox(row, state="readonly", width=21, values=("The same as the rest", *texts.WAYS.values()))
        self.way_box.pack(side="left")
        self.way_box.bind("<<ComboboxSelected>>", self._on_way)
        self.standard_text_button = ttk.Button(row, takefocus=0, command=self._standard_text)
        self.standard_text_button.pack(side="right")
        self.test_button = ttk.Button(row, text="Send a test", takefocus=0, command=self._test_text)
        self.test_button.pack(side="right", padx=8)
        self._testing = False               # just sent: not again right away

        holder = ttk.Frame(page, padding=(0, 6, 0, 0))
        holder.pack(fill="both", expand=True)
        table = self.texts = self._table(holder, [("when", "MESSAGE", 220, False), ("text", "TEXT", 290, True),
                                                  ("as", "SENT AS", 130, False)], 6, "browse")
        table.tag_configure("changed", foreground=self.colors["ACCENT"])
        table.tag_configure("group", foreground=self.colors["MUTED"], font=("Segoe UI", 9, "bold"))
        for group, entries in texts.GROUPS:
            table.insert("", "end", iid="." + group, text=group.upper(), open=True, tags=("group",))
            for key, *_ in entries:
                table.insert("." + group, "end", iid=key, text=texts.TEXTS[key].when)
        self.editing = None                 # the id of the text in the box
        self._keep_soon = None
        self._show_texts()
        table.bind("<<TreeviewSelect>>", lambda e: self._edit_text())
        self._hidden = set()                # texts that are with their command, in another plugin
        table.selection_set("added")
        table.see("added")
        self._edit_text()
        self.refresh_managed()

    def refresh_managed(self):
        """Another plugin has all commands, with their texts: or not any more."""
        managed, table = self.plugin.extras.managed, self.texts
        hidden = OF_COMMANDS | OF_REWARDS if managed else set()
        if managed:
            self.points_who.pack_forget()
            self.news_row.pack(fill="x", before=self._first_row)
        else:
            self.points_who.pack(fill="x")
            self.choices["points_who"].set(WHO[self.plugin.settings["points_who"]])
            if hasattr(self, "points_name"):    # (that page is made after this one)
                self._put_in(self.points_name, self.plugin.settings["points_name"] or POINTS_NAME)
            self.news_row.pack_forget()
            for key, (var, entry) in self.command_rows.items():
                on, name = self.plugin.command(key)
                var.set(on)
                entry.delete(0, "end")
                entry.insert(0, name)
            self.choices["announce"].set(ANNOUNCE[self.plugin.settings["announce"]])
        if hidden == self._hidden:
            return
        self._keep_text()
        self._hidden = hidden
        for n, (group, entries) in enumerate(texts.GROUPS):
            shown = [key for key, *_ in entries if key not in hidden]
            for key, *_ in entries:
                table.detach(key)
            for key in shown:
                table.move(key, "." + group, "end")
            table.detach("." + group)
            if shown:
                table.move("." + group, "", "end")
        first = "new_song" if managed else "added"
        table.selection_set(first)
        table.see(first)
        self._edit_text()

    def refresh_texts(self):
        """Some were changed somewhere else."""
        self._show_texts()
        if self.editing in texts.TEXTS and self._keep_soon is None and self._typed_text() != self.plugin.texts.text(self.editing):
            self.text_box.delete("1.0", "end")
            self.text_box.insert("1.0", self.plugin.texts.text(self.editing))
        self._show_example()

    def _group_keys(self, group):
        return [key for key, text in texts.TEXTS.items() if "." + text.group == group and key not in self._hidden]

    def _text(self, parent, height, background, color):
        colors = self.colors
        return tk.Text(parent, height=height, width=20, wrap="word", bg=colors[background], fg=colors[color],
                       insertbackground=colors["FG"], selectbackground=colors["TRACK_BG"], selectforeground=colors["FG"],
                       relief="flat", borderwidth=0, highlightthickness=0, font=("Segoe UI", 10))

    @staticmethod
    def _fill(box, *parts):
        box.configure(state="normal")
        box.delete("1.0", "end")
        for text, *tags in parts:
            box.insert("end", text, tags)
        box.configure(state="disabled")

    def refresh_messages(self):
        """Announcements: their colour, and what they still need."""
        plugin = self.plugin
        self._show_test()
        if not plugin.announces:
            self.color_row.pack_forget()
            return
        self.color_row.pack(fill="x", before=self.texts.master.master)
        allowed, name = plugin.account.can_announce, plugin.account.name
        color = "FG"
        if not allowed:
            text = plugin.asking_text() or "Twitch has to allow announcements once. Until then, they're sent as normal messages."
        elif plugin.announce_problem and plugin.role != "":
            text = f"The last one was sent as a normal message. {plugin.announce_problem}"
        elif plugin.role:
            text, color = "✓ " + (f"{name} is the streamer here" if plugin.role == "broadcaster" else
                                  f"{name} is a moderator of {plugin.settings['channel']}"), "ACCENT"
        elif plugin.role == "":
            text = f"{name} isn't a moderator of {plugin.settings['channel']}, so they're sent as normal messages. " \
                   f"Type /mod {name} in your own chat; the player sees it within a minute."
        elif plugin.state != "connected":
            text, color = "Connect to Twitch to see if announcements are allowed.", "MUTED"
        elif plugin.role_problem:
            text = f"Can't see if {name} is a moderator: {plugin.role_problem}"
        else:
            text, color = f"Checking if {name} is a moderator…", "MUTED"
        self.announce_label.configure(text=text, foreground=self.colors[color])
        self.announce_row.pack(fill="x", pady=(0, 6))
        if allowed or not plugin.account.ready:
            self.announce_button.pack_forget()
        else:
            self.announce_button.pack(side="right")

    def _messages_login(self):
        self.plugin.allow(False)

    def _new_way(self):
        self._show_texts()
        self._show_example()
        self.plugin.check_role()
        self.refresh_messages()

    def _show_texts(self):
        own = self.plugin.texts
        for key, text in texts.TEXTS.items():
            way = own.way(key)
            lines = own.lines(key)
            more = f"{'＋' if own.sends_all(key) else '⤮'} {len(lines)}   " if len(lines) > 1 else ""
            self.texts.item(key, values=(more + lines[0] or "(nothing)", "" if text.part else
                                         texts.WAYS[way or own.sent_as(key)] if way or key in texts.ON_ITS_OWN else "–"),
                            tags=("changed",) if own.changed(key) else ())

    def _edit_text(self):
        """Put the chosen text in the box."""
        chosen = self.texts.selection()
        chosen = chosen[0] if chosen else ""
        if chosen == self.editing:
            return
        self._keep_text()
        self.editing = chosen
        text = texts.TEXTS.get(chosen)
        self.text_box.configure(state="normal")
        self.text_box.delete("1.0", "end")
        if text is None:                    # a group
            self.text_box.configure(state="disabled")
            self.words_hint.configure(text="Choose a message to change it.")
            self.words.set([])
        else:
            self.text_box.insert("1.0", self.plugin.texts.text(chosen))
            self.words_hint.configure(text="These are filled in. Click one to add it, or type { in the text:")
            self.words.set(self._words_of(chosen))
        if text is None or text.part:
            self.way_label.pack_forget()
            self.way_box.pack_forget()
            self.lines_box.pack_forget()
        else:
            self.lines_box.pack(side="right")
            self.lines_box.current(1 if self.plugin.texts.sends_all(chosen) else 0)
            self.way_label.pack(side="left", padx=(0, 12))
            self.way_box.pack(side="left")
            self.way_box.current(("", *texts.WAYS).index(self.plugin.texts.way(chosen)))
        self._show_example()

    @staticmethod
    def _words_of(key):
        return [(name, texts.FIELDS[name]) for name in texts.TEXTS[key].fields] if key in texts.TEXTS else []

    def _typed_text(self):
        return self.text_box.get("1.0", "end-1c")

    def _typed(self):
        self._show_example()
        if self._keep_soon is not None:
            self.win.after_cancel(self._keep_soon)
        self._keep_soon = self.win.after(800, lambda: self._keep_text(tidy=False))

    def _line(self):
        """(the text where the cursor is, its number from 0, how many there are). Empty lines don't count."""
        lines = self._typed_text().split("\n")
        at = int(self.text_box.index("insert").split(".")[0]) - 1
        full = [i for i, line in enumerate(lines) if line.strip()]
        if not full:
            return "", 0, 0
        near = min(full, key=lambda i: (abs(i - at), i))
        return lines[near], full.index(near), len(full)

    def _on_lines(self, event=None):
        self._keep_text()
        self.plugin.texts.change(self.editing, sends_all=self.lines_box.current() == 1)
        self.lines_box.selection_clear()
        self._show_texts()
        self._show_example()

    def _show_example(self):
        key, own = self.editing, self.plugin.texts
        text = texts.TEXTS.get(key)
        keys = self._group_keys(key) if text is None else [key]
        self.standard_text_button.configure(text="Standard texts back" if text is None else "Standard text back")
        typed = self._typed_text()
        changed = any(own.changed(k) for k in keys) or text is not None and typed != own.text(key)
        self.standard_text_button.state(["!disabled" if changed else "disabled"])
        if text is None:
            self._show_test()
            self._fill(self.example)
            return
        self._show_test()
        self.text_box.tag_add("line", "1.0", "end")
        line, number, count = self._line()
        self.lines_box.state(["!disabled" if count > 1 else "disabled"])
        wrong = texts.unknown(key, typed)
        way = own.sent_as(key)
        if wrong:
            said = f"{{{wrong[0]}}} can't be used here: chat would see it just like that."
        elif not typed.strip():
            said = "Empty: this part is left out." if text.part else "Empty: nothing is sent."
        elif way == "none" and not text.part:
            said = "Nothing is sent."
        else:
            everything = own.sends_all(key)
            said = ("@Ann " if way == "mention" and not text.part and not (everything and number) else "") + \
                own.example(key, line)
            if everything and number >= texts.MOST_AT_ONCE:
                said = f"This one isn't sent: {texts.MOST_AT_ONCE} messages after each other is the most."
            self._fill(self.example, (f"In chat ({number + 1} of {count}):  " if count > 1 else "In chat:  ", "muted"),
                       (said,))
            self.example.tag_configure("muted", foreground=self.colors["MUTED"])
            return
        self._fill(self.example, (said,))

    def _show_test(self):
        key, plugin = self.editing, self.plugin
        text = texts.TEXTS.get(key)
        self.test_button.configure(text="✓ Sent" if self._testing else "Send a test")
        self.test_button.state(["disabled" if self._testing or plugin.state != "connected" or text is None or text.part
                                or not self._typed_text().strip() or plugin.texts.sent_as(key) == "none" else "!disabled"])

    def _test_text(self):
        """Say the example in the real chat."""
        self._keep_text()
        said = self.plugin.test(self.editing, self._line()[1])
        if not said:
            return
        self._fill(self.example, ("Sent:  ", "muted"), (said,))
        self._testing = True
        self._show_test()

        def again():
            self._testing = False
            if self.win.winfo_exists():
                self._show_test()
        self.win.after(2000, again)

    def test_failed(self, why):
        self._fill(self.example, (f"The test wasn't sent: {why}",))

    def _keep_text(self, tidy=True):
        """Save what's in the box. tidy: also show it the way it's saved (not while the user types)."""
        if self._keep_soon is not None:
            self.win.after_cancel(self._keep_soon)
            self._keep_soon = None
        key = self.editing
        if key not in texts.TEXTS or self._typed_text() == self.plugin.texts.text(key):
            return
        self.plugin.texts.change(key, self._typed_text())
        kept = self.plugin.texts.text(key)
        if tidy and kept != self._typed_text():
            number = self._line()[1]
            self.text_box.delete("1.0", "end")
            self.text_box.insert("1.0", kept)
            self.text_box.mark_set("insert", f"{number + 1}.end")
        self._show_texts()
        if tidy:
            self._show_example()

    def _on_way(self, event=None):
        self.plugin.texts.change(self.editing, way=("", *texts.WAYS)[self.way_box.current()])
        self.way_box.selection_clear()
        self._new_way()

    def _standard_text(self):
        key = self.editing
        keys = [key] if key in texts.TEXTS else self._group_keys(key)
        self.editing = None                 # (what's in the box isn't kept)
        self.plugin.texts.reset(keys)
        self._edit_text()
        self._new_way()

    # ------------------------------------------------------------ Channel points
    def _build_points(self, page):
        self._heading(page, "STATUS", first=True)
        self.points_label = ttk.Label(page, wraplength=WIDTH, justify="left")
        self.points_label.pack(anchor="w")
        self.points_button = ttk.Button(page, takefocus=0, command=self._points_login)
        self.rewards_heading = ttk.Label(page, text="REWARDS", style="Section.TLabel")
        self.rewards_heading.pack(anchor="w", pady=(18, 6))
        self.reward_rows = {}
        texts = {"song": "Requests a song. It goes to the front of Up next, after others with points. The limit "
                         "per viewer doesn't count, but the longest song does.",
                 "skip": "Skips the song that's playing right away, without votes."}
        for key in REWARDS:
            row = ttk.Frame(page)
            row.pack(fill="x")
            var = tk.BooleanVar(self.win)
            ttk.Checkbutton(row, variable=var, takefocus=0, command=lambda k=key: self._on_reward(k)).pack(side="left")
            box, name = self._entry(row, 34)
            box.pack(side="left", padx=(4, 14))
            box, cost = self._entry(row, 9)
            box.pack(side="left", padx=(0, 8))
            ttk.Label(row, text="points").pack(side="left")
            cooldown = ttk.Combobox(row, state="readonly", width=19)
            cooldown.pack(side="right")
            cooldown.bind("<<ComboboxSelected>>", lambda e, k=key: self._edit_cooldown(k))
            box, prompt = self._entry(page, 20)
            box.pack(fill="x", padx=(28, 0), pady=(6, 0))
            for entry in (name, cost, prompt):
                for event in ("<Return>", "<FocusOut>"):
                    entry.bind(event, lambda e, k=key: self._edit_reward(k))
            ttk.Label(page, text=texts[key], style="Muted.TLabel", wraplength=WIDTH - 28, justify="left").pack(
                anchor="w", padx=(28, 0), pady=(4, 12))
            self.reward_rows[key] = (var, name, cost, prompt, cooldown)
        ttk.Label(page, text="NAME", style="Section.TLabel").pack(anchor="w", pady=(6, 6))
        row = ttk.Frame(page)
        row.pack(fill="x")
        ttk.Label(row, text="My channel points are called").pack(side="left", padx=(0, 10))
        box, self.points_name = self._entry(row, 24)
        box.pack(side="left")
        self.points_name.insert(0, self.plugin.settings["points_name"] or POINTS_NAME)
        for event in ("<Return>", "<FocusOut>"):
            self.points_name.bind(event, lambda e: self._edit_points_name())
        ttk.Label(page, style="Muted.TLabel", wraplength=WIDTH, justify="left",
                  text="Type the same name as on Twitch, which doesn't share it with apps. On the Messages page, {points} "
                       "becomes this name, and {reward} the name of your reward.").pack(anchor="w", pady=(4, 12))
        ttk.Label(page, style="Muted.TLabel", wraplength=WIDTH, justify="left",
                  text="The line under a reward is what viewers read when they click it. During its cooldown, Twitch lets "
                       "nobody use it. If you change these on Twitch, they change here too.\n\n"
                       "The player makes these rewards on your channel when you tick them. They're paused while the "
                       "player is closed or not connected, and the song reward also while requests are closed: viewers "
                       "see them, but can't use them. Untick a reward to take it off your channel.\n\n"
                       "If a song can't be found or isn't allowed, or there's nothing to skip, viewers get their "
                       "points back by themselves. Channel points only work for Twitch Affiliates and Partners."
                  ).pack(anchor="w", pady=(6, 0))

    def refresh_points(self):
        points = self.plugin.points
        need, text = points.status()
        self.points_label.configure(text=text, foreground=self.colors["ACCENT" if text.startswith("●") else "FG"])
        if need in ("own", "permission"):
            self.points_button.configure(text="Allow…" if need == "permission" else
                                         f"Log in as {self.plugin.settings['channel']}")
            self.points_button.pack(anchor="w", pady=(10, 0), before=self.rewards_heading)
            if self.plugin.login_error:
                self.points_label.configure(text=f"{text}\n\n{self.plugin.login_error}")
        else:
            self.points_button.pack_forget()
        focus = self.win.focus_get()
        for key, (var, name, cost, prompt, cooldown) in self.reward_rows.items():
            reward = points.reward(key)
            var.set(reward["on"])
            for entry, value in ((name, reward["title"]), (cost, str(reward["cost"])), (prompt, reward["prompt"])):
                if entry is not focus and entry.get() != value:
                    entry.delete(0, "end")
                    entry.insert(0, value)
            cooldown.seconds = sorted({*REWARD_WAITS, reward["cooldown"]})         # (on Twitch it can be any number)
            cooldown.configure(values=[cooldown_text(s) for s in cooldown.seconds])
            cooldown.current(cooldown.seconds.index(reward["cooldown"]))

    def show_points(self):
        self.show_page(POINTS)

    def _points_login(self):
        second = self.plugin.own_account() is self.plugin.second
        if self.plugin.own_ready():
            self.plugin.allow(second)
        else:
            self.plugin.log_in(self.plugin.settings["client_id"], second)

    def _edit_points_name(self):
        name = " ".join(self.points_name.get().split())[:LONGEST_NAME]
        name = "" if name.casefold() == POINTS_NAME else name
        if name != self.plugin.settings["points_name"]:
            self.plugin.change(points_name=name)
            self._show_texts()
            self._show_example()
        if self.points_name.get() != (name or POINTS_NAME):
            self.points_name.delete(0, "end")
            self.points_name.insert(0, name or POINTS_NAME)

    def _on_reward(self, key):
        self._edit_reward(key)
        self.plugin.points.change(key, on=self.reward_rows[key][0].get())

    def _edit_reward(self, key):
        """Keep a new name, price or text, if it's one that Twitch accepts."""
        var, name, cost, prompt, _ = self.reward_rows[key]
        now, ticked = self.plugin.points.reward(key), var.get()
        title = " ".join(name.get().split())[:LONGEST_NAME] or now["title"]
        others = {self.plugin.points.reward(k)["title"].casefold() for k in REWARDS if k != key}
        if title.casefold() in others:
            title = now["title"]
        digits = "".join(c for c in cost.get() if c in "0123456789")
        price = min(int(digits[:9]), MOST_POINTS) if digits.strip("0") else now["cost"]
        about = " ".join(prompt.get().split())[:LONGEST_PROMPT]
        for entry, value in ((name, title), (cost, str(price)), (prompt, about)):
            if entry.get() != value:
                entry.delete(0, "end")
                entry.insert(0, value)
        if (title, price, about) != (now["title"], now["cost"], now["prompt"]):
            self.plugin.points.change(key, title=title, cost=price, prompt=about)
            var.set(ticked)

    def _edit_cooldown(self, key):
        self._edit_reward(key)
        box = self.reward_rows[key][4]
        box.selection_clear()
        seconds = box.seconds[box.current()]
        if seconds != self.plugin.points.reward(key)["cooldown"]:
            self.plugin.points.change(key, cooldown=seconds)

    # ------------------------------------------------------------ Power-ups (Bits)
    def _build_bits(self, page):
        self._heading(page, "STATUS", first=True)
        self.bits_label = ttk.Label(page, wraplength=WIDTH, justify="left")
        self.bits_label.pack(anchor="w")
        self.bits_button = ttk.Button(page, takefocus=0, command=self.plugin.extras.powerups.log_in)
        self.bits_heading = ttk.Label(page, text="REQUEST A SONG", style="Section.TLabel")
        self.bits_heading.pack(anchor="w", pady=(18, 6))
        row = ttk.Frame(page)
        row.pack(fill="x")
        self.bits_on = tk.BooleanVar(self.win)
        ttk.Checkbutton(row, variable=self.bits_on, takefocus=0, command=self._on_bits).pack(side="left")
        box, self.bits_name = self._entry(row, 34)
        box.pack(side="left", padx=(4, 14))
        box, self.bits_cost = self._entry(row, 9)
        box.pack(side="left", padx=(0, 8))
        ttk.Label(row, text="Bits").pack(side="left")
        self.bits_wait = ttk.Combobox(row, state="readonly", width=19)
        self.bits_wait.pack(side="right")
        self.bits_wait.bind("<<ComboboxSelected>>", lambda e: self._bits_cooldown())
        box, self.bits_prompt = self._entry(page, 20)
        box.pack(fill="x", padx=(28, 0), pady=(6, 0))
        for entry in (self.bits_name, self.bits_cost, self.bits_prompt):
            for event in ("<Return>", "<FocusOut>"):
                entry.bind(event, lambda e: self._edit_bits())
        ttk.Label(page, style="Muted.TLabel", wraplength=WIDTH - 28, justify="left",
                  text="The song goes to the front of Up next, after others that were paid for. The limit per viewer doesn't count, but "
                       "the longest song does. The line is what viewers read when they click it.").pack(
            anchor="w", padx=(28, 0), pady=(4, 12))
        self._heading(page, "BITS ARE REAL MONEY")
        ttk.Label(page, style="Muted.TLabel", wraplength=WIDTH, justify="left",
                  text=f"Twitch can't give Bits back. So if a song can't be found or isn't allowed, the viewer's next "
                       f"{self.plugin.command('sr')[1]} goes to the front instead, also in a later stream.\n\n"
                       "It's paused while requests are closed, and while the player is closed or not connected. It needs Twitch's Custom "
                       "Power-ups, which not every channel has. Other plugins, such as Sound effects, have a page of their own for "
                       "theirs.").pack(anchor="w")

    def refresh_bits(self):
        song, colors = self.plugin.bit_song, self.colors
        need, text = song.status()
        error = f"\n\n{self.plugin.login_error}" if need and self.plugin.login_error else ""
        self.bits_label.configure(text=text + error, foreground=colors["ACCENT" if text.startswith("●") else "FG"])
        if need:
            self.bits_button.configure(text={"permission": "Allow…", "connect": "Connect to Twitch"}.get(
                need, f"Log in as {self.plugin.settings['channel']}"))
            self.bits_button.pack(anchor="w", pady=(10, 0), before=self.bits_heading)
        else:
            self.bits_button.pack_forget()
        now, focus = song.now, self.win.focus_get()
        self.bits_on.set(now["on"])
        for entry, value in ((self.bits_name, now["title"]), (self.bits_cost, str(now["bits"])), (self.bits_prompt, now["prompt"])):
            if entry is not focus:
                self._put_in(entry, value)
        self.bits_wait.seconds = sorted({*REWARD_WAITS, now["cooldown"]})
        self.bits_wait.configure(values=[cooldown_text(s) for s in self.bits_wait.seconds])
        self.bits_wait.current(self.bits_wait.seconds.index(now["cooldown"]))

    @staticmethod
    def _put_in(entry, value):
        if entry.get() != value:
            entry.delete(0, "end")
            entry.insert(0, value)

    def _on_bits(self):
        on = self.bits_on.get()
        self._edit_bits()
        self.plugin.bit_song.change(on=on)
        self.refresh_bits()

    def _edit_bits(self):
        now = self.plugin.bit_song.now
        title = " ".join(self.bits_name.get().split())[:LONGEST_NAME] or now["title"]
        digits = "".join(c for c in self.bits_cost.get() if c in "0123456789")
        bits = max(LOWEST, min(int(digits[:9]), HIGHEST)) if digits.strip("0") else now["bits"]
        prompt = " ".join(self.bits_prompt.get().split())[:LONGEST_PROMPT] or now["prompt"]
        for entry, value in ((self.bits_name, title), (self.bits_cost, str(bits)), (self.bits_prompt, prompt)):
            self._put_in(entry, value)
        if (title, bits, prompt) != (now["title"], now["bits"], now["prompt"]):
            self.plugin.bit_song.change(title=title, bits=bits, prompt=prompt)

    def _bits_cooldown(self):
        self._edit_bits()
        self.bits_wait.selection_clear()
        self.plugin.bit_song.change(cooldown=self.bits_wait.seconds[self.bits_wait.current()])

    # ------------------------------------------------------------ Settings is closed
    def alive(self):
        """Are its pages still there? (Not when they were in those of another plugin that was turned off.)"""
        try:
            return all(page.winfo_exists() for page in self.pages)
        except tk.TclError:
            return False

    def closed(self):
        """(What's still being typed is kept.)"""
        if not self.plugin.extras.managed:      # (otherwise they were changed in that plugin's list, not here)
            for key in self.command_rows:
                self._rename(key)
            for key in self.reward_rows:
                self._edit_reward(key)
            self._edit_points_name()
            self._edit_bits()
        self._keep_text()
        self.plugin.window = None
