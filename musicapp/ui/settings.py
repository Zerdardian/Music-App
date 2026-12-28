"""The Settings window, opened with the gear button (or Ctrl+,).

Like the main window: categories in a sidebar on the left, the chosen one's
settings on the right.
"""

import os
import platform
import queue
import sys
import threading
import tkinter as tk
from importlib import metadata
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageDraw, ImageTk

from .. import __version__
from ..core import layouts
from ..core.themes import ACCENTS, THEMES, palette

from ..control import autostart, streamdeck
from ..control.filedrop import FileDrop
from ..control.openwith import DEFAULT_APPS
from ..control.remote import DEFAULT_PORT
from ..core.addplugin import AddError
from ..core.logs import errors_today
from ..core.pluginupdates import home
from . import fonts
from .closing import CHOICES, CLOSE, MINIMISE
from .pluginquestion import PluginQuestion, short
from .sidebar import ScrollingSide
from ..core.history import HEARD_SECONDS, PLAY_SECONDS
from ..core.player import CROSSFADE_CHOICES, SOFT_CHOICES, output_devices
from .modal import asking

DEFAULT_DEVICE = "System default"
UP_TO_DATE = "Everything's up to date"         # (the downloaded plugins)

# (id, sidebar label, page title)
PAGES = (
    ("library", "  ♫   Library", "Library"),
    ("playback", "  ▷   Playback", "Playback"),
    ("games", "  ◈   Games", "Games"),
    ("history", "  ◷   Listening history", "Listening history"),
    ("appearance", "  ◐   Appearance", "Appearance"),
    ("layout", "  ◫   Layout", "Layout"),
    ("window", "  ▭   Window", "Window"),
    ("controls", "  ☷   Controls", "Controls"),
    ("plugins", "  ⧉   Plugins", "Plugins"),
    ("backup", "  ⛁   Backup", "Backup"),
    ("updates", "  ⬆   Updates", "Updates"),
    ("about", "  ⓘ   About", "About"),
)
ASSETS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
SHORTCUTS = (
    ("Space", "Play / pause"), ("Ctrl+L", "Add to / remove from Favourites"),
    ("Ctrl+→  /  Ctrl+←", "Next / previous song"), ("Ctrl+F", "Search"),
    ("Ctrl+Shift+→", "Next album"), ("Ctrl+I", "Edit song details"),
    ("→  /  ←", "Skip 5 seconds forward / back"), ("Ctrl+O", "Add files"),
    ("Ctrl+↑  /  Ctrl+↓", "Volume up / down"), ("Ctrl+,", "Settings"),
    ("Ctrl+M", "Mini player, and back"), ("Delete", "Remove the selected songs"), ("Esc", "Close this window"),
)
TEXT_WIDTH = 500   # where long explanations wrap
WARNING = "#e5484d"
NOTICE = "#e0a030"
CARD_WIDTH, CARD_HEIGHT, CARD_GAP = 132, 96, 12         # a theme in the Appearance page
PLUGIN = "plugin/"       # a plugin's page: "plugin/<id>/<number>"
GROUP = " › "            # a page titled "Settings › General" is under "Settings", in the plugin's pages


class DropArea:
    """The dashed area that shows that a zip file can be dropped."""

    def __init__(self, page, app):
        self.shown, self._app, self._text = False, app, ""
        self.canvas = tk.Canvas(page, height=130, highlightthickness=0)
        self.canvas.bind("<Configure>", lambda e: self._draw())

    def show(self, text, before):
        self.shown, self._text = True, text
        self.canvas.pack(side="bottom", fill="x", before=before, pady=(10, 0))
        self._draw()

    def hide(self):
        self.shown = False
        self.canvas.pack_forget()

    def _draw(self):
        canvas, pal = self.canvas, self._app._palette
        width, height = canvas.winfo_width(), canvas.winfo_height()
        canvas.configure(bg=pal["PANEL"])
        canvas.delete("all")
        canvas.create_rectangle(2, 2, width - 3, height - 3, outline=pal["ACCENT"], width=2, dash=(6, 4))
        canvas.create_text(width // 2, height // 2, text=self._text, fill=pal["FG"], font=("Segoe UI Semibold", 11))


class SettingsHost:
    """What a plugin gets to make its pages in Settings with, see PluginAPI.add_settings()."""

    def __init__(self, settings, info, titles):
        self._settings, self.info = settings, info
        self.win = settings.win
        self.frames = [ttk.Frame(settings.holder) for _ in titles]
        self.made = None         # what the plugin's build() returned

    def show(self, index):
        self._settings.show_page(f"{PLUGIN}{self.info.id}/{index}")

    def call(self, name, *args):
        method = getattr(self.made, name, None)
        if callable(method) and self.info.running:
            self.info.api._manager.guard(self.info, method, *args)

    def destroy(self):
        self.call("closed")
        for frame in self.frames:
            frame.destroy()


def take_apart(win, budget=0.012):
    """Close a big window at once and remove its parts a few at a time: Tk needs over a second for the ~900 parts of Settings,
    and the player would stand still that long. Parts go before what holds them."""
    import time
    win.withdraw()
    def pieces(widget):
        found = []
        for child in widget.winfo_children():
            if child.winfo_children():
                found += pieces(child)
            found.append(child)
        return found
    left = pieces(win)
    def step():
        if not win.winfo_exists():
            return
        start = time.perf_counter()
        while left and time.perf_counter() - start < budget:
            widget = left.pop(0)
            try:
                widget.destroy()
            except tk.TclError:
                pass
        if left:
            win.after(1, step)
        else:
            win.destroy()
    win.after(20, step)


class SettingsWindow:
    last_page = "library"   # reopening Settings shows the page you were on

    def __init__(self, app, colors, page=None):
        self.app = app
        bg, panel, fg, muted, track_bg, accent = colors
        win = self.win = tk.Toplevel(app.root, bg=bg)
        win.title("Settings")
        win.geometry("900x720")
        win.minsize(850, 690)       # (for the pages of plugins too)
        win.bind("<Escape>", lambda e: self.close())
        win.protocol("WM_DELETE_WINDOW", self.close)

        # Sidebar with the categories.
        side = ttk.Frame(win, style="Side.TFrame", width=210)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        ttk.Label(side, text="SETTINGS", style="SideHead.TLabel",
                  padding=(16, 18, 0, 6)).pack(anchor="w")
        # A tree: the plugins' pages are under Plugins, and a plugin with more pages has them under its name.
        self._style_nav()
        self.nav = ttk.Treeview(side, style="Nav.Treeview", show="tree", selectmode="browse", takefocus=0)
        self.nav.column("#0", width=190)
        for page_id, label, _title in PAGES:
            self.nav.insert("", "end", iid=page_id, text=label.strip(), open=True)
        self.nav.pack(fill="both", expand=True, padx=(8, 0), pady=(0, 12))
        self.nav.bind("<<TreeviewSelect>>", self._on_nav)
        self.nav.bind("<Button-1>", self._on_nav_press)
        self.nav.bind("<<TreeviewOpen>>", lambda e: self.win.after_idle(self._one_open))
        self.nav.bind("<<TreeviewClose>>", lambda e: self.win.after_idle(self._nav_arrows))    # (also with the arrow keys)
        self._plugin_hosts = {}             # plugin id -> SettingsHost, once one of its pages was shown
        self._plugin_titles = {}            # plugin id -> (its name, the titles of its pages)
        self._nav_names = {}                # row -> its name, for a plugin or group with pages under it (see _nav_arrows)

        # The page area: a title, the chosen page, and Close at the bottom.
        right = ttk.Frame(win)
        right.pack(side="left", fill="both", expand=True)
        bottom = self.bottom = ttk.Frame(right, padding=(26, 10, 22, 18))
        bottom.pack(side="bottom", fill="x")
        ttk.Button(bottom, text="Close", command=self.close).pack(side="right")
        top = self._top = ttk.Frame(right, padding=(26, 0, 22, 0))
        top.pack(fill="x")
        self.path_label = ttk.Label(top, style="Muted.TLabel")     # Plugins › its name, above a plugin's page
        self.sidebar_var = tk.BooleanVar(win)
        self.sidebar_check = ttk.Checkbutton(top, text="Also in the sidebar of the player", variable=self.sidebar_var,
                                             takefocus=0, command=self._sidebar_chosen)
        self.report_btn = ttk.Button(top, text="Report a problem…", takefocus=0,          # (on a plugin's page: about it)
                                     command=lambda: self.app.open_report(about=self._plugin_page(self.page)[0]))
        self.title_label = ttk.Label(top, text="", style="View.TLabel", padding=(0, 14, 0, 4))
        self.title_label.pack(anchor="w", side="left")
        holder = self.holder = ttk.Frame(right, padding=(26, 6, 22, 0))
        holder.pack(fill="both", expand=True)
        # A page that is higher than the window scrolls (see _fit).
        self.page_bar = ttk.Scrollbar(holder, orient="vertical", command=self._bar_moved)
        self._page_top = 0
        win.bind("<MouseWheel>", self._page_wheel, add="+")
        win.after(400, self._fit_loop)

        self.pages = {}
        builders = {"library": self._build_library, "playback": self._build_playback,
                    "history": self._build_history, "window": self._build_window, "games": self._build_games,
                    "controls": self._build_controls, "about": self._build_about, "updates": self._build_updates, "backup": self._build_backup,
                    "appearance": self._build_appearance, "layout": self._build_layout, "plugins": self._build_plugins}
        self.zip_drop = None
        self._later = {}                    # pages that are made the first time they're shown (the Plugins page takes long)
        for page_id, _label, _title in PAGES:
            frame = ttk.Frame(holder)
            if page_id == "plugins":
                self._later[page_id] = lambda frame=frame: self._build_plugins(frame, panel, fg, track_bg)
            else:
                builders[page_id](frame, panel, fg, track_bg)
            self.pages[page_id] = frame
        self.page = None
        self._fill_plugin_nav()

        self.refresh()
        self.show_page(page or SettingsWindow.last_page)
        win.focus_set()

    # ------------------------------------------------------------ pages
    def show_page(self, page_id):
        if isinstance(page_id, str) and page_id.startswith(PLUGIN):
            pid, index = self._plugin_page(page_id)
            if self.app.plugins.page_hidden(pid, index) and pid in self._plugin_titles:
                index = next((n for n in range(len(self._plugin_titles[pid][1])) if not self.app.plugins.page_hidden(pid, n)), index)
            page_id = f"{PLUGIN}{pid}/{index}"
        frame = self._page_frame(page_id)
        if frame is None:
            page_id = "plugins" if isinstance(page_id, str) and page_id.startswith(PLUGIN) else PAGES[0][0]
            frame = self.pages[page_id]
        if page_id == self.page:
            self.nav.see(page_id)
            self._nav_arrows()
            return
        if self.page is not None:
            old = self._page_frame(self.page)
            if old is not None:
                old.pack_forget()
                old.place_forget()
        self.page_bar.place_forget()
        self._page_top = 0
        self.page = SettingsWindow.last_page = page_id
        if page_id == "plugins" and hasattr(self, "_adding"):      # (once its page is made: making it looks, too)
            self._look_for_plugins()
        plugin = page_id.startswith(PLUGIN)
        if plugin:
            pid, index = self._plugin_page(page_id)
            name, titles = self._plugin_titles[pid]
            group, _, title = titles[index].rpartition(GROUP)
            self.title_label.configure(text=title if len(titles) > 1 else name)
            self.path_label.configure(text=f"Plugins  ›  {name}" + (f"  ›  {group}" if group else ""))
            self.path_label.pack(anchor="w", side="top", pady=(12, 0), before=self.title_label)
            self.title_label.configure(padding=(0, 0, 0, 4))
            self.sidebar_var.set(self.app.plugins.shows_in_sidebar(self.app.plugins.plugins[pid]))
            self.sidebar_check.pack(side="right", anchor="s", pady=(0, 8))
            self.report_btn.pack(side="right", anchor="s", pady=(0, 4), padx=(0, 14))
            self.bottom.pack_forget()       # (a plugin's page has the whole height, as in its own window before)
            frame.pack(fill="both", expand=True, pady=(0, 18))
            self._fit()
        else:
            self.title_label.configure(text=dict((p[0], p[2]) for p in PAGES)[page_id], padding=(0, 14, 0, 4))
            self.path_label.pack_forget()
            self.sidebar_check.pack_forget()
            self.report_btn.pack_forget()
            if not self.bottom.winfo_manager():
                self.bottom.pack(side="bottom", fill="x", before=self._top)
            frame.pack(fill="both", expand=True)
            self._fit()
        if self.nav.selection() != (page_id,):
            self.nav.selection_set(page_id)
        for row in self.nav.get_children("plugins"):    # one plugin with more pages open at a time
            if not page_id.startswith(row + "/"):
                self.nav.item(row, open=False)
            for group in self.nav.get_children(row):    # and one group of its pages
                if self.nav.get_children(group) and self.nav.parent(page_id) != group:
                    self.nav.item(group, open=False)
        self.nav.see(page_id)               # (that opens a plugin with more pages)
        self._nav_arrows()
        if plugin:
            self._plugin_hosts[pid].call("shown", index)
        if page_id == "appearance":
            self._look_for_themes()
        elif page_id == "layout":
            self._look_for_layouts()

    def _on_nav(self, event=None):
        sel = self.nav.selection()
        if sel:
            row = sel[0]
            if self.nav.get_children(row) and row.startswith(PLUGIN):
                self.nav.item(row, open=True)           # (a plugin with more pages, or a group of them: its first one)
                if self.nav.get_children(self.nav.get_children(row)[0]):
                    self.nav.item(self.nav.get_children(row)[0], open=True)
                self._nav_arrows()
                while self.nav.get_children(row):
                    row = self.nav.get_children(row)[0]
            self.show_page(row)

    def _on_nav_press(self, event):
        """A plugin with more pages that's open closes again, without going anywhere."""
        row = self.nav.identify_row(event.y)
        if row.startswith(PLUGIN) and self.nav.get_children(row) and self.nav.item(row, "open"):
            self.nav.item(row, open=False)
            self._nav_arrows()
            return "break"
        return None

    def _one_open(self):
        """One plugin open at a time in the sidebar, and one group of its pages: opening one folds the others."""
        row = self.nav.focus()
        if row.startswith(PLUGIN) and self.nav.item(row, "open") and self.nav.get_children(row):
            for other in self.nav.get_children(self.nav.parent(row)):
                if other != row and self.nav.get_children(other):
                    self.nav.item(other, open=False)
        self._nav_arrows()

    def _nav_arrows(self):
        for row, name in self._nav_names.items():
            if self.nav.exists(row) and self.nav.get_children(row):
                self.nav.item(row, text=f"{'▾' if self.nav.item(row, 'open') else '▸'}  {name}")

    # ------------------------------------------------------------ the plugins' pages
    def _style_nav(self):
        pal = self.app._palette
        style = ttk.Style()
        style.layout("Nav.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        style.configure("Nav.Treeview", background=pal["PANEL"], fieldbackground=pal["PANEL"], foreground=pal["FG"],
                        borderwidth=0, rowheight=24, indent=16, font=("Segoe UI", 10))
        style.map("Nav.Treeview", background=[("selected", pal["TRACK_BG"])], foreground=[("selected", pal["ACCENT"])])

    @staticmethod
    def _plugin_page(page_id):
        """"plugin/<id>/<number>" -> (id, number). Without a number: the first page."""
        pid, _, index = page_id[len(PLUGIN):].partition("/")
        return pid, int(index) if index.isdigit() else 0

    # ------------------------------------------------------------ a page higher than the window scrolls
    def _fit(self):
        """Packed as before when the page fits; otherwise placed at its full height and moved by the scroll bar
        (the wheel works too). For every page: the player's own ones and plugins' pages."""
        page = self.page
        frame = self._page_frame(page) if isinstance(page, str) else None
        if frame is None or not frame.winfo_exists():
            return
        holder = self.holder
        room = holder.winfo_height() - 6 - 18
        need = frame.winfo_reqheight()
        if room < 50:
            return
        if need <= room:
            if frame.winfo_manager() == "place":
                frame.place_forget()
                self.page_bar.place_forget()
                self._page_top = 0
                frame.pack(fill="both", expand=True, pady=(0, 18) if page.startswith(PLUGIN) else 0)
            return
        if frame.winfo_manager() == "pack":
            frame.pack_forget()
        self._page_top = max(0, min(self._page_top, need - room))
        width = holder.winfo_width() - 26 - 22                # (placing starts inside the padding)
        frame.place(x=0, y=-self._page_top, width=max(50, width), height=need)
        self.page_bar.place(x=width + 6, y=0, width=12, height=room)
        self.page_bar.lift()
        self.page_bar.set(self._page_top / need, (self._page_top + room) / need)

    def _fit_loop(self):
        if self.win.winfo_exists():
            self._fit()
            self.win.after(400, self._fit_loop)

    def _scroll_page(self, to):
        if not self.page_bar.winfo_ismapped():
            return
        self._page_top = int(to)
        self._fit()

    def _bar_moved(self, how, amount, unit=None):
        frame = self._page_frame(self.page)
        need = frame.winfo_reqheight() if frame is not None else 1
        room = self.holder.winfo_height() - 24
        if how == "moveto":
            self._scroll_page(float(amount) * need)
        else:
            self._scroll_page(self._page_top + int(amount) * (room - 40 if unit == "pages" else 40))

    def _page_wheel(self, event):
        """The wheel over a high page, but not over a list or a text in it that scrolls by itself."""
        if not self.page_bar.winfo_ismapped():
            return
        widget = event.widget
        frame = self._page_frame(self.page)
        if not isinstance(widget, tk.Misc) or frame is None or not (str(widget) + ".").startswith(str(frame) + "."):
            return
        if widget.winfo_class() in ("Treeview", "Text", "Listbox", "TCombobox"):
            return
        if widget.winfo_class() == "Canvas" and widget.cget("yscrollcommand"):
            return
        self._scroll_page(self._page_top - event.delta / 120 * 48)

    def _page_frame(self, page_id):
        """The frame of a page; a plugin's pages are made the first time. None if there's no such page."""
        if not isinstance(page_id, str):
            return None
        if not page_id.startswith(PLUGIN):
            if page_id in self._later:
                self._later.pop(page_id)()
            return self.pages.get(page_id)
        pid, index = self._plugin_page(page_id)
        if pid not in self._plugin_titles or index >= len(self._plugin_titles[pid][1]):
            return None
        host = self._plugin_hosts.get(pid)
        if host is None:
            info = self.app.plugins.plugins[pid]
            host = self._plugin_hosts[pid] = SettingsHost(self, info, self._plugin_titles[pid][1])
            host.made = self.app.plugins.guard(info, info.api._settings["build"], host)
            if not info.running:            # (it stopped after an error)
                return None
        return host.frames[index]

    def _fill_plugin_nav(self):
        """The plugins that are on, with their pages, under Plugins."""
        nav, wanted = self.nav, {}
        for info, titles in self.app.plugins.settings_pages():
            wanted[info.id] = (info.name, titles)
        for pid in [p for p in self._plugin_hosts if p not in wanted or wanted[p] != self._plugin_titles.get(p)]:
            if self.page and self.page.startswith(f"{PLUGIN}{pid}/"):
                self.page = None
                self.show_page("plugins")
            host = self._plugin_hosts.pop(pid, None)       # (show_page above may have taken it away already)
            if host is not None:
                host.destroy()
        selected = self.nav.selection()
        nav.delete(*nav.get_children("plugins"))
        self._plugin_titles, self._nav_names = wanted, {}
        for pid, (name, titles) in wanted.items():
            top = f"{PLUGIN}{pid}/0" if len(titles) == 1 else f"{PLUGIN}{pid}"
            nav.insert("plugins", "end", iid=top, text=name, open=bool(self.page and self.page.startswith(f"{PLUGIN}{pid}/")))
            if len(titles) > 1:
                self._nav_names[top] = name
                for index, title in enumerate(titles):
                    if self.app.plugins.page_hidden(pid, index):
                        continue
                    group, _, title = title.rpartition(GROUP)
                    parent = top
                    if group:               # (pages of a group are under its name, which shows where the first one is)
                        parent = f"{PLUGIN}{pid}/{group}"
                        if not nav.exists(parent):
                            nav.insert(top, "end", iid=parent, text=group, open=self.page == f"{PLUGIN}{pid}/{index}")
                            self._nav_names[parent] = group
                        if self.page == f"{PLUGIN}{pid}/{index}":
                            nav.item(parent, open=True)
                    nav.insert(parent, "end", iid=f"{PLUGIN}{pid}/{index}", text=title)
        self._nav_arrows()
        if self.page and self.page.startswith(PLUGIN) and not nav.exists(self.page) and self._plugin_page(self.page)[0] in wanted:
            self.show_page(self.page)           # (it was hidden: the first one)
        if self.page and nav.exists(self.page) and selected != (self.page,):
            nav.selection_set(self.page)

    def _sidebar_chosen(self):
        if self.page and self.page.startswith(PLUGIN):
            self.app.plugins.show_in_sidebar(self._plugin_page(self.page)[0], self.sidebar_var.get())
            self.app._save_state()

    @staticmethod
    def _section(parent, title, first=False):
        ttk.Label(parent, text=title, style="Section.TLabel").pack(anchor="w", pady=(0 if first else 18, 6))

    @staticmethod
    def _hint(parent, text="", indent=True):
        label = ttk.Label(parent, text=text, style="Muted.TLabel", wraplength=TEXT_WIDTH, justify="left")
        label.pack(anchor="w", padx=(22, 0) if indent else 0)
        return label

    def _build_library(self, page, panel, fg, track_bg):
        self._section(page, "MUSIC FOLDERS", first=True)
        self._hint(page, "Your songs come from these folders. They're checked for new songs every time "
                         "the app starts.", indent=False)
        ttk.Checkbutton(page, text="Add new songs right away while the app is running",
                        variable=self.app.watch_var, command=self.app._save_state).pack(anchor="w", pady=(6, 0))
        self.best_check = ttk.Checkbutton(page, variable=self.app.best_var, command=self.app.toggle_best)
        self.best_check.pack(anchor="w", pady=(2, 0))
        frame = tk.Frame(page, bg=panel)
        frame.pack(fill="both", expand=True, pady=(8, 8))
        self.folder_box = tk.Listbox(frame, bg=panel, fg=fg, selectbackground=track_bg,
                                     selectforeground=fg, borderwidth=0, highlightthickness=0,
                                     activestyle="none", font=("Segoe UI", 10), height=5)
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.folder_box.yview)
        self.folder_box.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.folder_box.pack(side="left", fill="both", expand=True, padx=8, pady=6)
        self.folder_box.bind("<<ListboxSelect>>", lambda e: self._update_buttons())
        self.folder_box.bind("<Delete>", lambda e: self.remove_folder())

        row = ttk.Frame(page)
        row.pack(fill="x")
        ttk.Button(row, text="＋ Add folder", command=self.add_folder).pack(side="left")
        ttk.Button(row, text="＋ Add files", command=self.add_files).pack(side="left", padx=6)
        self.remove_btn = ttk.Button(row, text="Remove folder", command=self.remove_folder)
        self.remove_btn.pack(side="left")
        ttk.Button(row, text="Rescan", command=self.rescan).pack(side="right")

        self._section(page, "YOUR LIBRARY")
        row = ttk.Frame(page)
        row.pack(fill="x")
        self.count_label = ttk.Label(row, text="")
        self.count_label.pack(side="left")
        ttk.Button(row, text="Clear library…", command=self.clear_library).pack(side="right")
        ttk.Button(row, text="Find duplicates…", command=self.app.open_duplicates).pack(side="right", padx=6)
        ttk.Button(row, text="Check-up…", command=self.app.open_checkup).pack(side="right")
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(8, 0))
        self.removed_label = ttk.Label(row, text="", style="Muted.TLabel")
        self.removed_label.pack(side="left")
        self.restore_btn = ttk.Button(row, text="Bring them back", command=self.restore_removed)
        self.restore_btn.pack(side="right")

        self._section(page, "ARTIST NAMES")
        self._hint(page, "Names with a comma, a slash or “feat.” in them are split into more artists. These names are "
                         "never split. You can also right-click an artist or a song.", indent=False)
        frame = tk.Frame(page, bg=panel)
        frame.pack(fill="x", pady=(8, 8))
        self.whole_box = tk.Listbox(frame, bg=panel, fg=fg, selectbackground=track_bg, selectforeground=fg,
                                    borderwidth=0, highlightthickness=0, activestyle="none", font=("Segoe UI", 10),
                                    height=3, selectmode="extended")
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.whole_box.yview)
        self.whole_box.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.whole_box.pack(side="left", fill="both", expand=True, padx=8, pady=6)
        self.whole_box.bind("<<ListboxSelect>>", lambda e: self._whole_buttons())
        self.whole_box.bind("<Delete>", lambda e: self.split_again())
        row = ttk.Frame(page)
        row.pack(fill="x")
        self.split_btn = ttk.Button(row, text="Split again", command=self.split_again)
        self.split_btn.pack(side="right")
        ttk.Button(row, text="＋ Add", command=self.add_whole).pack(side="right", padx=6)
        box = tk.Frame(row, bg=panel)
        box.pack(side="left", fill="both", expand=True)
        self.whole_entry = tk.Entry(box, bg=panel, fg=fg, insertbackground=fg, selectbackground=track_bg,
                                    selectforeground=fg, relief="flat", font=("Segoe UI", 10))
        self.whole_entry.pack(fill="both", expand=True, padx=8, pady=4)
        self.whole_entry.bind("<Return>", lambda e: self.add_whole())
        self.refresh_whole()

    def _build_playback(self, page, panel, fg, track_bg):
        app = self.app
        self._section(page, "OUTPUT", first=True)
        row = ttk.Frame(page)
        row.pack(fill="x")
        ttk.Label(row, text="Audio output").pack(side="left")
        self.output_choice = tk.StringVar()
        self.output_combo = ttk.Combobox(row, textvariable=self.output_choice, state="readonly",
                                         width=40, postcommand=self._fill_outputs)
        self.output_combo.pack(side="right")
        self.output_combo.bind("<<ComboboxSelected>>", self._on_output)
        ttk.Checkbutton(page, text="Start playing when the app opens", variable=app.autoplay,
                        command=self._save_and_refresh).pack(anchor="w", pady=(10, 0))

        self._section(page, "CROSSFADE")
        row = ttk.Frame(page)
        row.pack(fill="x")
        ttk.Label(row, text="Crossfade between songs").pack(side="left")
        self.crossfade_choice = tk.StringVar()
        combo = ttk.Combobox(row, textvariable=self.crossfade_choice, state="readonly", width=14,
                             values=[self._fade_text(n) for n in CROSSFADE_CHOICES])
        combo.pack(side="right")
        combo.bind("<<ComboboxSelected>>", self._on_crossfade)
        self.crossfade_combo = combo
        self.albums_check = ttk.Checkbutton(
            page, text="Also crossfade between songs of the same album", variable=app.crossfade_albums,
            command=app._save_state)
        self.albums_check.pack(anchor="w", pady=(8, 0))
        self._hint(page, "Off: albums play as recorded, so songs that run into each other stay intact.")

        self._section(page, "PLAY, PAUSE, STOP AND SKIP")
        row = ttk.Frame(page)
        row.pack(fill="x")
        ttk.Label(row, text="Fade in and out").pack(side="left")
        self.soft_choice = tk.StringVar()
        self.soft_combo = ttk.Combobox(row, textvariable=self.soft_choice, state="readonly", width=14,
                                       values=[self._fade_text(n) for n in SOFT_CHOICES])
        self.soft_combo.pack(side="right")
        self.soft_combo.bind("<<ComboboxSelected>>", self._on_soft)
        self._hint(page, "The music starts, stops and skips to another song softly instead of all at once.")

        self._section(page, "SHUFFLE")
        ttk.Label(page, text="How shuffle picks").pack(anchor="w")
        self.shuffle_how = tk.StringVar(value=app.shuffle_how)
        for value, text, hint in (("rounds", "In rounds: every song of the list once before any comes again",
                                   "Each list keeps its own round, also after closing the player."),
                                  ("classic", "Any song each time (the classic shuffle)",
                                   "A song can come back before others had their turn.")):
            ttk.Radiobutton(page, text=text, variable=self.shuffle_how, value=value, takefocus=0,
                            command=lambda: (app.set_shuffle_how(self.shuffle_how.get()), self._rounds_shown())).pack(anchor="w", pady=(4, 0))
            self._hint(page, hint)
        self.unplayed_var = tk.BooleanVar(value=app.unplayed_first)
        self.unplayed_check = ttk.Checkbutton(page, text="Songs you've never played come first in a round", variable=self.unplayed_var,
                                              takefocus=0, command=lambda: app.set_unplayed_first(self.unplayed_var.get()))
        self.unplayed_check.pack(anchor="w", pady=(6, 0))
        self._hint(page, "Then the rest, still shuffled. Off: every song has the same chance.")
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(8, 0))
        self.rounds_btn = ttk.Button(row, text="Start every round over…", takefocus=0, command=self._all_rounds_over)
        self.rounds_btn.pack(side="left")
        self.rounds_label = ttk.Label(row, style="Muted.TLabel")
        self.rounds_label.pack(side="left", padx=(10, 0))
        self._rounds_shown()

        self._section(page, "VOLUME")
        self.levelling_var = tk.BooleanVar(value=app.levelling.get())
        ttk.Checkbutton(page, text="Volume levelling: play every song at a similar loudness",
                        variable=self.levelling_var, command=self._on_levelling).pack(anchor="w")
        self.levelling_label = self._hint(page)
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(8, 0))
        ttk.Label(row, text="Equalizer: more or less bass, voices and treble").pack(side="left")
        ttk.Button(row, text="Open…", command=app.open_equalizer).pack(side="right")

        self._section(page, "ENDLESS LOOP")
        loops = app.loops
        self.loop_vars = {}
        for key, text in (("background", "Find the loops of my songs in the background"),
                          ("game", "Loop by itself while “Music for a game” plays"),
                          ("show", "Show ∞ in the song list for songs with a loop")):
            var = self.loop_vars[key] = tk.BooleanVar(value=getattr(loops, key))
            ttk.Checkbutton(page, text=text, variable=var, command=lambda k=key: self._on_loop_choice(k)).pack(anchor="w", pady=(4, 0))
            if key == "background":
                self.loop_count_label = self._hint(page)
            elif key == "game":
                self._hint(page, "As if you pressed ∞ each time; skipping goes on to the next song.")
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(8, 0))
        ttk.Label(row, text="Loop at most").pack(side="left")
        from ..core.loops import MOST
        self.loop_most = tk.StringVar(value=MOST[loops.most])
        box = ttk.Combobox(row, textvariable=self.loop_most, state="readonly", width=28, values=list(MOST.values()))
        box.pack(side="right")
        box.bind("<<ComboboxSelected>>", lambda e: app.loops.set_choice(
            most=next(k for k, v in MOST.items() if v == self.loop_most.get())))
        self._hint(page, "∞ next to the play buttons turns it on (pressed again: how long, or off). Game music often has a "
                         "part made to repeat: the player finds it (or reads the file's loop tags) and plays it again and "
                         "again, without a gap. Reads only: songs and Steam files never change.")
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(8, 0))
        ttk.Label(row, text="Listen again to the songs without a loop").pack(side="left")
        self.again_btn = ttk.Button(row, text="Listen again", command=self._listen_again_all)
        self.again_btn.pack(side="right")
        self.again_label = self._hint(page, "More thorough, in the background after everything else. What it finds is "
                                            "“not sure”: listen to the jump in The loop… of a song. A song that has its loop "
                                            "only once (no second time in the file) can't be heard: set it in The loop….")
        self._loop_counts()

    def _rounds_shown(self):
        app = self.app
        lists = app.rounds.count()
        self.rounds_label.configure(text=f"rounds of {lists:,} list{'s' * (lists != 1)} are kept" if lists else "no rounds going")
        self.rounds_btn.state(["!disabled"] if lists else ["disabled"])
        self.unplayed_check.state(["!disabled"] if app.shuffle_how == "rounds" else ["disabled"])

    def _all_rounds_over(self):
        if messagebox.askyesno("Start every round over", "Every song of every list is new again in shuffle.", parent=self.win):
            self.app.rounds.start_all_over()
            self.app.rounds.save()
            self.app._plan.clear()
            self._rounds_shown()

    def _on_loop_choice(self, key):
        self.app.loops.set_choice(**{key: self.loop_vars[key].get()})
        if key == "background" and self.loop_vars[key].get():
            self.app._loop_todo = None
        if key == "show":
            self.app._rebuild_rows()

    def _loop_counts(self):
        looked, found = self.app.loops.counts(self.app.library)
        self.loop_count_label.configure(text=f"Reads only; songs and Steam files never change. {looked:,} songs looked at, "
                                             f"{found:,} loop{'s' * (found != 1)}.")
        left = self.app.again_left()
        if left:
            self.again_btn.state(["disabled"])
            self.again_btn.configure(text=f"Listening again… {left:,} left")
        else:
            todo = len(self.app.loops.again_todo(self.app.library))
            self.again_btn.state(["!disabled"] if todo else ["disabled"])
            self.again_btn.configure(text=f"Listen again ({todo:,})" if todo else "Listened again to all")

    def _listen_again_all(self):
        self.app.listen_again_all()
        self._loop_counts()

    def _build_games(self, page, panel, fg, track_bg):
        from .gamespage import GamesPage
        self.games_page = GamesPage(self, page)

    def _build_history(self, page, panel, fg, track_bg):
        self._section(page, "WHAT'S RECORDED", first=True)
        self._hint(page, f"A song shows up in Recently played after you've listened to it for "
                         f"{HEARD_SECONDS:.0f} seconds. It counts as a play for Most played once you've heard "
                         f"half of it (or {PLAY_SECONDS // 60:.0f} minutes of a long song), so skipped songs "
                         "don't count.", indent=False)
        self.history_label = ttk.Label(page, text="")
        self.history_label.pack(anchor="w", pady=(14, 0))

        self._section(page, "CLEAR")
        self._hint(page, "Forget everything: Recently played and Most played start over. "
                         "Single songs can be removed by right-clicking them in those lists.",
                   indent=False)
        self.clear_history_btn = ttk.Button(page, text="Clear listening history…", command=self.clear_history)
        self.clear_history_btn.pack(anchor="w", pady=(10, 0))

    def _build_window(self, page, panel, fg, track_bg):
        app = self.app
        self._section(page, "CLOSING AND MINIMISING", first=True)
        self.button_combos = {}
        for button, label in ((CLOSE, "When I press ✕"), (MINIMISE, "When I minimise")):
            row = ttk.Frame(page)
            row.pack(fill="x", pady=(0, 6))
            ttk.Label(row, text=label).pack(side="left")
            combo = self.button_combos[button] = ttk.Combobox(row, state="readonly", width=30)
            combo.pack(side="right")
            combo.bind("<<ComboboxSelected>>", lambda e, b=button: self._on_button_choice(b))
        self.buttons_hint = self._hint(page, indent=False)

        self._section(page, "MINI PLAYER")
        self.mini_top = tk.BooleanVar(self.win, app.mini_place.get("top", True) is not False)
        ttk.Checkbutton(page, text="Keep it on top of other windows", variable=self.mini_top,
                        command=lambda: app.set_mini_on_top(self.mini_top.get())).pack(anchor="w")

        self._section(page, "STARTING")
        self.autostart_var = tk.BooleanVar(self.win, False)
        ttk.Checkbutton(page, text="Start the player when Windows starts", variable=self.autostart_var,
                        command=self._toggle_autostart).pack(anchor="w")
        self.hidden_check = ttk.Checkbutton(page, text="Then stay hidden in the tray, without opening the window",
                                            variable=app.autostart_hidden, command=app._save_state)
        self.hidden_check.pack(anchor="w", padx=(22, 0), pady=(4, 0))
        self.wait_check = ttk.Checkbutton(page, text="Then wait with the music until I press play",
                                          variable=app.autostart_wait, command=self._save_and_refresh)
        self.wait_check.pack(anchor="w", padx=(22, 0), pady=(4, 0))
        self.autostart_hint = self._hint(page)

        self._section(page, "OPENING FILES")
        ttk.Checkbutton(page, text="Show Music Player in “Open with” for music files", variable=app.open_with,
                        command=lambda: app.set_open_with(app.open_with.get())).pack(anchor="w")
        self._hint(page, "Right-click a music file in Explorer › Open with. MP3, FLAC, OGG, Opus and WAV, the kinds the "
                         "player plays. The app you have as the standard one stays it. Only for you, no admin needed; "
                         "untick to take it out again.")
        ttk.Label(page, text="When I open a file while music plays").pack(anchor="w", pady=(10, 2))
        for value, text in (("now", "Play it now (what was playing goes on after it)"), ("next", "Put it in Up next")):
            ttk.Radiobutton(page, text=text, variable=app.open_how, value=value, takefocus=0,
                            command=app._save_state).pack(anchor="w", padx=(22, 0))
        ttk.Label(page, text="Opened files").pack(anchor="w", pady=(10, 2))
        for value, text in (("stay", "Stay where they are, not in the library (move or copy them in from the bar while they play)"),
                            ("ask", "Ask each time: play it only, or move it into the library")):
            ttk.Radiobutton(page, text=text, variable=app.open_keep, value=value, takefocus=0,
                            command=app._save_state).pack(anchor="w", padx=(22, 0))
        ttk.Button(page, text="Make it the standard app… ↗", takefocus=0,
                   command=lambda: os.startfile(DEFAULT_APPS)).pack(anchor="w", pady=(10, 0))
        self._hint(page, "Opens Windows' Default apps: Windows lets only you choose the standard app.", indent=False)

        self._section(page, "SYSTEM TRAY")
        ttk.Checkbutton(page, text="Show an icon by the clock",
                        variable=app.tray_var, command=self._toggle_tray).pack(anchor="w")
        self.popup_check = ttk.Checkbutton(page, text="Show a small player when I point at it", variable=app.popup_var,
                                           command=app._save_state)
        self.popup_check.pack(anchor="w", padx=(22, 0), pady=(4, 0))
        self.tray_hint = self._hint(page)

        self._section(page, "NOTIFICATIONS")
        self.notify_check = ttk.Checkbutton(page, text="Show a notification when a new song starts",
                                            variable=app.notify_var, command=app._save_state)
        self.notify_check.pack(anchor="w")
        self._hint(page, "Only while the player is hidden or in the background: not while you're using it.")

    # ------------------------------------------------------------ appearance
    def _build_appearance(self, page, panel, fg, track_bg):
        app = self.app
        self._section(page, "THEME", first=True)
        # All the themes in one picture that scrolls if there are more than two rows.
        row = ttk.Frame(page)
        row.pack(fill="x")
        self.theme_bar = ttk.Scrollbar(row, orient="vertical", style="Side.Vertical.TScrollbar")
        self.themes = tk.Canvas(row, width=CARD_WIDTH, height=CARD_HEIGHT, highlightthickness=0, borderwidth=0,
                                yscrollcommand=self.theme_bar.set)
        self.theme_bar.configure(command=self.themes.yview)
        self.themes.pack(side="left", fill="x", expand=True)
        self._theme_places = []         # (left, top, theme) of each in the picture
        self._theme_shown = None        # the theme that was scrolled to
        self.themes.bind("<Button-1>", self._on_theme_click)
        self.themes.bind("<Double-Button-1>", lambda e: self._theme_at(e) and self._change_theme())
        self.themes.bind("<Motion>", lambda e: self.themes.configure(cursor="hand2" if self._theme_at(e) else ""))
        self.themes.bind("<Configure>", lambda e: self._draw_themes())
        self.themes.bind("<MouseWheel>", lambda e: self.themes.yview_scroll(-1 if e.delta > 0 else 1, "units"))
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(6, 0))
        ttk.Button(row, text="＋ New theme", command=self._new_theme).pack(side="left")
        self.change_theme_btn = ttk.Button(row, text="Change…", command=self._change_theme)
        self.change_theme_btn.pack(side="left", padx=6)
        self.delete_theme_btn = ttk.Button(row, text="Delete", command=lambda: app.delete_theme(self.win))
        self.delete_theme_btn.pack(side="left")
        ttk.Button(row, text="Open themes folder", command=app.open_themes_folder).pack(side="right")
        self.theme_hint = self._hint(page, indent=False)
        self.theme_hint.pack_configure(pady=(6, 0))

        self._section(page, "ACCENT COLOUR")
        self.swatches = tk.Canvas(page, height=62, width=(len(ACCENTS) + 1) * 64, highlightthickness=0,
                                  borderwidth=0, cursor="hand2")
        self.swatches.pack(anchor="w")
        self.swatches.bind("<Button-1>", self._on_swatch_click)
        self.cover_check = ttk.Checkbutton(page, text="Match the album cover of the song that's playing",
                                           variable=app.cover_accent,
                                           command=lambda: app.set_theme(cover=app.cover_accent.get()))
        self.cover_check.pack(anchor="w", pady=(10, 0))
        self._hint(page, "Takes the cover's main colour, made light or dark enough to read well. "
                         "Covers without a clear colour (black and white, greys) use the accent above.")
        self._draw_appearance()
        self.win.bind("<FocusIn>", self._look_for_themes, add="+")      # back from the themes folder

    # ------------------------------------------------------------ layout
    def _build_layout(self, page, panel, fg, track_bg):
        app = self.app
        self._hint(page, "Where everything is in the player's window. It works together with every theme.",
                   indent=False)
        heading = ttk.Frame(page)
        heading.pack(fill="x")
        self._section(heading, "LAYOUT")
        ttk.Button(heading, text="Open folder", style="Tab.TButton", command=app.open_layouts_folder).place(
            relx=1, rely=1, y=-2, anchor="se")
        self.layout_list = ScrollingSide(page, app._palette["BG"], "TFrame")
        self.layout_cards = tk.Canvas(self.layout_list.page, highlightthickness=0, borderwidth=0, height=CARD_HEIGHT)
        self.layout_cards.pack(fill="x")
        self._layout_places = []
        self.layout_cards.bind("<Button-1>", self._on_layout_click)
        self.layout_cards.bind("<Configure>", lambda e: self._draw_layouts())
        self.layout_cards.bind("<Motion>", lambda e: self.layout_cards.configure(
            cursor="hand2" if self._layout_at(e) else ""))
        self.layout_list.bind_wheel()
        bottom = ttk.Frame(page)
        bottom.pack(side="bottom", fill="x")
        row = ttk.Frame(bottom)
        row.pack(fill="x", pady=(10, 0))
        ttk.Button(row, text="Edit layout…", style="Accent.TButton", command=app.edit_layout).pack(side="left")
        self.rename_layout_btn = ttk.Button(row, text="Rename…", command=self._rename_layout)
        self.rename_layout_btn.pack(side="left", padx=6)
        self.delete_layout_btn = ttk.Button(row, text="Delete", command=self._delete_layout)
        self.delete_layout_btn.pack(side="left")
        ttk.Button(row, text="Export…", command=lambda: app.export_layout(self.win)).pack(side="right")
        ttk.Button(row, text="Import…", command=self._import_layout).pack(side="right", padx=6)
        self.layout_hint = self._hint(bottom, indent=False)
        self.layout_hint.pack_configure(pady=(8, 0))

        self._section(bottom, "TEXT, ROWS, ALBUMS AND ARTISTS")
        rows = [ttk.Frame(bottom), ttk.Frame(bottom)]
        rows[0].pack(fill="x")
        rows[1].pack(fill="x", pady=(6, 0))
        self.look_combos = {}
        for row, key, text, width, values in (
                (rows[0], "font", "Font", 21, app.fonts.families()),
                (rows[0], "text_size", "Size", 4, list(fonts.SIZES)),
                (rows[0], "row_height", "Rows", 10, list(fonts.ROWS)),
                (rows[1], "albums", "Albums", 17, list(fonts.ALBUMS.values())),
                (rows[1], "artists", "Artists", 21, list(fonts.ARTISTS.values())),
                (rows[1], "album_covers", "Covers", 8, list(fonts.ALBUM_COVERS.values()))):
            ttk.Label(row, text=text).pack(side="left", padx=(0, 6))
            combo = self.look_combos[key] = ttk.Combobox(row, state="readonly", width=width, values=values)
            combo.pack(side="left", padx=(0, 14))
            combo.bind("<<ComboboxSelected>>", lambda e, k=key: self._on_look(k))
        self.look_btn = ttk.Button(rows[0], text="Standard", command=self._standard_look)
        self.look_hint = self._hint(bottom, indent=False)
        self.look_hint.pack_configure(pady=(8, 6))
        self._show_look()
        self.layout_list.pack(fill="both", expand=True)
        self.win.bind("<FocusIn>", self._look_for_layouts, add="+")

    def _show_look(self):
        look, standard = self.app.look, fonts.clean({})
        own = self.app.own_look() is not None
        name = layouts.LAYOUTS[self.app.layout_id]["name"]
        self.look_hint.configure(
            text=f"“{name}” has rows and a text size of its own: what you choose here for those is for "
                 f"“{name}” only. In a cover wall, point at a cover to see its name." if own else
                 "For the player's window, in every layout. In a cover wall, point at a cover to see its name.")
        names = {height: name for name, height in fonts.ROWS.items()}
        self.look_combos["font"].set(look["font"])
        self.look_combos["text_size"].set(look["text_size"])
        self.look_combos["row_height"].set(names.get(look["row_height"], f"{look['row_height']} pixels"))
        self.look_combos["albums"].set(fonts.ALBUMS[look["albums"]])
        self.look_combos["album_covers"].set(fonts.ALBUM_COVERS[look["album_covers"]])
        self.look_combos["artists"].set(fonts.ARTISTS[look["artists"]])
        if look == standard:
            self.look_btn.pack_forget()
        else:
            self.look_btn.pack(side="right")

    def _on_look(self, key):
        value = self.look_combos[key].get()
        self.look_combos[key].selection_clear()
        if key == "text_size":
            value = int(value)
        elif key == "row_height":
            value = fonts.ROWS[value]
        elif key != "font":
            names = {"albums": fonts.ALBUMS, "artists": fonts.ARTISTS}.get(key, fonts.ALBUM_COVERS)
            value = next(choice for choice, name in names.items() if name == value)
        self.app.set_look(**{key: value})
        self._show_look()

    def _standard_look(self):
        self.app.standard_look()
        self._show_look()

    def _look_for_layouts(self, event=None):
        if self.page == "layout" and (event is None or event.widget is self.win):
            self.app.find_layouts()
            self._draw_layouts()

    def _rename_layout(self):
        self.app.rename_layout()
        self._look_for_layouts()

    def _delete_layout(self):
        self.app.delete_layout(self.win)
        self._look_for_layouts()

    def _import_layout(self):
        self.app.import_layout(self.win)
        self._look_for_layouts()
        self.win.update_idletasks()         # (there can be a row more now)
        top = next((y for _x, y, name in self._layout_places if name == self.app.layout_id), 0)
        canvas = self.layout_list.canvas
        above = canvas.canvasy(0)
        if top < above:
            self.layout_list.scroll(top - above)
        elif top + CARD_HEIGHT > above + canvas.winfo_height():
            self.layout_list.scroll(top + CARD_HEIGHT - above - canvas.winfo_height())

    def _layout_at(self, event):
        return next((name for left, top, name in self._layout_places
                     if left <= event.x < left + CARD_WIDTH and top <= event.y < top + CARD_HEIGHT), None)

    def _on_layout_click(self, event):
        name = self._layout_at(event)
        if name:
            self.app.set_layout(name)
            self._draw_layouts()
            self._show_look()

    def _draw_layouts(self):
        """A small drawing of each layout, with the chosen one ringed."""
        app, box = self.app, self.layout_cards
        pal, current = app._palette, app.layout_id
        width = box.winfo_width()
        columns = max(1, (width + CARD_GAP) // (CARD_WIDTH + CARD_GAP)) if width > 1 else 3
        box.delete("all")
        rows = -(-len(layouts.LAYOUTS) // columns)
        box.configure(bg=pal["BG"], height=rows * (CARD_HEIGHT + 4))
        self._layout_places = []
        for i, (name, layout) in enumerate(layouts.LAYOUTS.items()):
            x, y = i % columns * (CARD_WIDTH + CARD_GAP), i // columns * (CARD_HEIGHT + 4)
            self._layout_places.append((x, y, name))
            chosen = name == current
            self._draw_layout(box, layout, x, y, pal)
            box.create_rectangle(x + 1, y + 1, x + 131, y + 71, width=2 if chosen else 1,
                                 outline=pal["ACCENT"] if chosen else pal["TRACK_BG"])
            label = ("✓ " if chosen else "") + layout["name"]
            box.create_text(x + 2, y + 84, text=label if len(label) <= 19 else label[:18].rstrip() + "…", anchor="w",
                            fill=pal["ACCENT"] if chosen else pal["FG"], font=("Segoe UI", 10))
        mine = "file" in layouts.LAYOUTS[current]
        for button in (self.rename_layout_btn, self.delete_layout_btn):
            button.state(["!disabled"] if mine else ["disabled"])
        off, gone = app.blocks_missing()
        if app.layout_problems:
            file, problem = app.layout_problems[0]
            text = f"{file} can't be used: {problem}."
        elif off:
            text = f"This layout also has blocks from {' and '.join(off)}. Turn {'it' if len(off) == 1 else 'them'} " \
                   "on in Settings › Plugins to see those."
        elif gone:
            text = f"This layout also has blocks from a plugin you don't have: {', '.join(gone)}."
        elif mine:
            text = "This is your own layout. Edit layout… changes it."
        else:
            text = "Edit layout… makes your own one, starting from the one that's chosen."
        self.layout_hint.configure(text=text)

    @staticmethod
    def _draw_layout(box, layout, x, y, pal):
        hidden = layout["hidden"]

        def block(x0, y0, x1, y1, color):
            box.create_rectangle(x + x0, y + y0, x + x1, y + y1, fill=pal[color], outline="")
        block(1, 1, 131, 71, "BG")
        under, panel, slim = layout["player"] == "side", layout["player"] == "panel", layouts.slim(layout)
        beside = layout["beside"] and not slim
        real = 0 if "cover" in hidden else layouts.cover_size(layout)
        wide = max(18, layout["sidebar_width"] * 31 // 210)
        left = layout["sidebar"] == "left"
        large = layouts.large_cover(layout) and real > 0
        # The player: where it is, and how large the cover in it
        if under:
            size = min(wide - 4, real * 31 // 210)
            x0, x1 = (3, 3 + wide) if left else (129 - wide, 129)
            body, player = (3, 69), (69 - (size + 18 if large else 24), 69)
            side_end = player[0] - 1
        elif panel:             # a column of its own, on the other side
            column = max(30, layout["panel_width"] * 31 // 210)
            x0, x1 = (129 - column, 129) if left else (3, 3 + column)
            size = column - 6 if real else 0
            body, player, side_end = (3, 69), (3, 69), 69
        elif slim:              # one line
            size = 6 if real else 0
            x0, x1 = 3, 129
            body, player = ((14, 69), (3, 12)) if layout["player"] == "top" else ((3, 58), (60, 69))
            side_end = body[1]
        else:
            size = min(22, real * 13 // 96)
            x0, x1 = 3, 129
            high = size + 3 if beside and size else 21
            body, player = ((5 + high, 69), (3, 3 + high)) if layout["player"] == "top" else \
                ((3, 67 - high), (69 - high, 69))
            side_end = body[1]
        side_x = 3 if left else 129 - wide
        sidebar = "sidebar" not in hidden
        if sidebar:
            block(side_x, body[0], side_x + wide, side_end, "PANEL")
            for line in range(3):
                if body[0] + 8 + line * 8 < side_end:
                    block(side_x + 4, body[0] + 6 + line * 8, side_x + wide - 5, body[0] + 8 + line * 8, "MUTED")
        taken = wide if sidebar or under else 0
        songs = (3 + taken, 129) if left else (3, 129 - taken)
        if panel:
            songs = (songs[0], x0 - 1) if left else (x1 + 1, songs[1])
        # The blocks from plugins: in the sidebar, in a column next to the songs, and below them
        blocks = {place: [b for b in layout["blocks"] if b["place"] == place] for place in layouts.BLOCK_PLACES}
        if sidebar and blocks["sidebar"] and side_end - body[0] > 40:
            block(side_x + 3, side_end - 13, side_x + wide - 4, side_end - 3, "TRACK_BG")
        songs_end = body[1]
        if blocks["side"]:
            column = max(20, layout["side_width"] * 31 // 240)
            start = songs[1] - column if left else songs[0]
            songs = (songs[0], start) if left else (start + column, songs[1])
            share = (body[1] - body[0] - 10) // len(blocks["side"])
            for number in range(len(blocks["side"])):
                top = body[0] + 9 + number * share
                block(start + 1, top, start + column - 3, top + share - 2, "TRACK_BG")
        for item in reversed(blocks["below"]):
            high = max(7, item["size"] * 10 // 100)
            if songs_end - high < body[0] + 18:
                break
            songs_end -= high
            block(songs[0] + 5, songs_end, songs[1] - 5, songs_end + high - 2, "TRACK_BG")
        for top in range(body[0] + 9, songs_end - 4, 9):
            block(songs[0] + 5, top, songs[1] - 5, top + 5, "PANEL")
        right = layout["cover"] == "right" and not large
        if size:
            cover_x = x1 - 2 - size if right else x0 + 2
            block(cover_x, player[0] + 1, cover_x + size, player[0] + 1 + size, "TRACK_BG")
        near = 0 if large or not size else size + 3
        text_x = x0 + 2 + (0 if right else near)
        text_y = player[0] + (size + 3 if large else 3)
        block(text_x, text_y, min(text_x + 34, x1 - 3 - (near if right else 0)), text_y + 2, "FG")
        start, end = (text_x, x1 - 2 - (near if right else 0)) if beside and not under else (x0 + 2, x1 - 2)
        middle = {"left": start + 12, "center": (x0 + x1) // 2, "right": end - 12}[layout["controls"]]
        if beside and not under and layout["controls"] == "center":
            middle = start + 12
        low = player[1] - 9
        if slim:                # the buttons on the same line, after the title
            middle, low = text_x + 46, player[0] + 1
        block(middle - 5, low, middle + 5, low + 7, "ACCENT")
        if "skip" not in hidden:
            block(middle - 12, low + 1, middle - 7, low + 6, "MUTED")
            block(middle + 7, low + 1, middle + 12, low + 6, "MUTED")

    def _look_for_themes(self, event=None):
        if self.page == "appearance" and (event is None or event.widget is self.win):
            self.app.find_themes()
            self._draw_appearance()

    def _new_theme(self):
        self.app.edit_theme(self.win, new=True)

    def _change_theme(self):
        if THEMES[self.app.theme_var.get()].get("file"):
            self.app.edit_theme(self.win)

    def _theme_at(self, event):
        x, y = event.x, self.themes.canvasy(event.y)
        return next((name for left, top, name in self._theme_places
                     if left <= x < left + CARD_WIDTH and top <= y < top + CARD_HEIGHT), None)

    def _on_theme_click(self, event):
        name = self._theme_at(event)
        if name:
            self.app.set_theme(theme=name)

    def _draw_themes(self):
        """The previews, with the chosen one ringed."""
        app, box = self.app, self.themes
        current, pal = app.theme_var.get(), app._palette
        width = box.winfo_width()
        columns = max(1, (width + CARD_GAP) // (CARD_WIDTH + CARD_GAP)) if width > 1 else 3
        rows = -(-len(THEMES) // columns)
        step = CARD_HEIGHT + 4
        box.delete("all")
        box.configure(bg=pal["BG"], height=min(rows, 2) * step, yscrollincrement=step // 4,
                      scrollregion=(0, 0, CARD_WIDTH, rows * step))
        if (rows > 2) != bool(self.theme_bar.winfo_manager()):
            if rows > 2:
                self.theme_bar.pack(side="right", fill="y", before=box)
            else:
                self.theme_bar.pack_forget()
        self._theme_places = []
        for i, (name, t) in enumerate(THEMES.items()):
            x, y = i % columns * (CARD_WIDTH + CARD_GAP), i // columns * step
            self._theme_places.append((x, y, name))
            p = palette(name, app.accent_var.get(), own=app.theme_accent.get() or name != current)
            chosen = name == current
            box.create_rectangle(x + 1, y + 1, x + 131, y + 71, fill=p["BG"], width=2 if chosen else 1,
                                 outline=pal["ACCENT"] if chosen else pal["TRACK_BG"])
            box.create_rectangle(x + 3, y + 3, x + 34, y + 69, fill=p["PANEL"], outline="")       # sidebar
            for line in range(3):                                                                 # rows of songs
                top = y + 14 + line * 16
                box.create_rectangle(x + 42, top, x + 120, top + 9, fill=p["PANEL"], outline="")
                box.create_rectangle(x + 46, top + 3, x + (80 if line else 92), top + 6, outline="",
                                     fill=p["MUTED"] if line else p["ACCENT"])
            box.create_oval(x + 8, y + 12, x + 18, y + 22, fill=p["ACCENT"], outline="")
            label = ("✓ " if chosen else "") + t["name"]
            box.create_text(x + 2, y + 84, text=label if len(label) <= 19 else label[:18].rstrip() + "…", anchor="w",
                            fill=pal["ACCENT"] if chosen else pal["FG"], font=("Segoe UI", 10))
            if chosen and self._theme_shown != name and width > 1:
                self._theme_shown = name
                if not box.canvasy(0) <= y <= box.canvasy(0) + step:
                    box.yview_moveto(y / (rows * step))

    def _draw_appearance(self):
        """Theme previews and accent swatches, with the chosen ones ringed."""
        app = self.app
        self._draw_themes()
        pal = app._palette
        theme = THEMES.get(app.theme_var.get(), THEMES["dark"])
        mine = bool(theme.get("file"))
        for button in (self.change_theme_btn, self.delete_theme_btn):
            button.state(["!disabled"] if mine else ["disabled"])
        if app.theme_problems:
            file, problem = app.theme_problems[0]
            text = f"{file} can't be used: {problem}."
        elif mine:
            text = "This is your own theme. To share it, give someone its file from the themes folder."
        else:
            text = "A new theme starts as a copy of the one that's chosen, with your own colours."
        self.theme_hint.configure(text=text)
        c = self.swatches
        c.delete("all")
        c.configure(bg=pal["BG"])
        own = theme.get("ACCENT")
        self._accent_names = [""] * bool(own) + list(ACCENTS)
        chosen = "" if own and app.theme_accent.get() else app.accent_var.get()
        for i, name in enumerate(self._accent_names):
            label, color = ("Theme's", own) if not name else (ACCENTS[name][0], ACCENTS[name][1 if theme["dark"] else 2])
            cx = 22 + i * 64
            if name == chosen:
                c.create_oval(cx - 19, 3, cx + 19, 41, outline=pal["FG"], width=2)
            c.create_oval(cx - 14, 8, cx + 14, 36, fill=color, outline="")
            c.create_text(cx, 52, text=label, fill=pal["FG"] if name == chosen else pal["MUTED"],
                          font=("Segoe UI", 9))
        self.cover_check.state(["!disabled"])

    def _on_swatch_click(self, event):
        i = int((event.x + 10) // 64)
        if 0 <= i < len(self._accent_names):
            self.app.set_theme(accent=self._accent_names[i])
            self._draw_appearance()

    # ------------------------------------------------------------ plugins
    def _build_plugins(self, page, panel, fg, track_bg):
        """Two tabs: the plugins that come with the player, and the ones the user put there."""
        paused = self.app.plugins.paused
        foot = ttk.Frame(page)
        foot.pack(side="bottom", fill="x")
        tk.Frame(foot, bg=track_bg, height=1).pack(fill="x", pady=(8, 10))
        ttk.Button(foot, text="Restart with plugins" if paused else "Restart without plugins",
                   command=lambda: self.app.restart(without_plugins=not paused)).pack(side="right", padx=(12, 0))
        hint = "The player was started without plugins. Untick, hide or remove the one that causes trouble: the " \
               "ones that are ticked run again the next time." if paused else \
               "Does a plugin break the player? Close it and hold Shift while it starts: then no plugin runs that time."
        self._hint(foot, hint, indent=False).configure(wraplength=TEXT_WIDTH - 150)

        tabs = ttk.Frame(page)
        tabs.pack(fill="x")
        tk.Frame(page, bg=track_bg, height=1).pack(fill="x", pady=(0, 12))
        self._dot = self._dot_image()
        self.plugin_tabs = {}               # comes with the player? -> (button, the line under it)
        for standard in (True, False):
            tab = ttk.Frame(tabs)
            tab.pack(side="left")
            button = ttk.Button(tab, command=lambda s=standard: self._show_plugins(s))
            button.pack()
            line = tk.Frame(tab, height=2)
            line.pack(fill="x")
            self.plugin_tabs[standard] = (button, line)

        top = self.downloaded_top = ttk.Frame(page)     # only above the downloaded ones
        self._hint(top, "Made by others and not checked. Only turn on plugins you trust: they can do anything "
                        "you can do on this PC.", indent=False)
        buttons = ttk.Frame(top)
        buttons.pack(anchor="w", pady=(10, 6))
        self.add_btn = ttk.Button(buttons, text="Add a plugin…", style="Accent.TButton", command=self._choose_plugin)
        self.add_btn.pack(side="left")
        ttk.Button(buttons, text="Open plugins folder", command=self.app.open_plugins_folder).pack(side="left", padx=8)
        self.look_btn_plugins = ttk.Button(buttons, text="Look for updates", command=self._look_for_plugin_updates)
        self.look_btn_plugins.pack(side="left", padx=(0, 8))
        self._looked = False                # did the user press that?
        self._tell_wrong = False            # (what goes wrong is only shown after the user asked for something)
        self.found_label = ttk.Label(buttons, style="Muted.TLabel")
        self.found_label.pack(side="left")
        self._hint(top, "Choose the zip file you downloaded, or drop it on this page.", indent=False)
        self.add_problem = tk.Frame(top, bg=panel)      # why the last one couldn't be added
        tk.Frame(self.add_problem, bg=NOTICE, width=3).pack(side="left", fill="y")
        self.problem_title = tk.Label(self.add_problem, bg=panel, fg=fg, font=("Segoe UI Semibold", 10), anchor="w")
        self.problem_title.pack(fill="x", padx=12, pady=(7, 0))
        self.problem_text = tk.Label(self.add_problem, bg=panel, fg=self.app._palette["MUTED"], font=("Segoe UI", 9),
                                     justify="left", anchor="w", wraplength=TEXT_WIDTH + 60)
        self.problem_text.pack(fill="x", padx=12, pady=(0, 8))
        ttk.Frame(top, height=14).pack(side="bottom")
        self.drop_area = DropArea(page, self.app)       # (only while a zip file is held over the page)
        self._updating = None               # see _add_plugin
        self._adding = None                 # the answer of the thread that unpacks one

        self.plugin_list = ScrollingSide(page, self.app._palette["BG"], "TFrame")
        self.plugin_list.pack(fill="both", expand=True)
        self.plugin_rows = self.plugin_list.page
        self._plugin_vars, self._auto_vars = {}, {}
        self._hidden_shown = False          # are the hidden plugins in the list too?
        # The first tab, unless only the other one has something to tell.
        self._show_plugins(self._needs_look(True) or not self._needs_look(False))
        self._listen_for_zips()

    @staticmethod
    def _dot_image():
        big = Image.new("RGBA", (48, 32))
        ImageDraw.Draw(big).ellipse((16, 0, 47, 31), fill=WARNING)      # (the left side is the space before it)
        return ImageTk.PhotoImage(big.resize((12, 8), Image.LANCZOS))

    def _plugins_in(self, standard):
        return [info for info in self.app.plugins.plugins.values() if info.standard == standard]

    def _needs_look(self, standard):
        """Is there a plugin in that tab that stopped, or that has other files now? (Not if it only
        can't be turned on: it may be one that isn't used.)"""
        return any(self._update_of(info) or not info.running and (info.error or info.changed) and info.id not in self.app.plugins.hidden
                   for info in self._plugins_in(standard))

    def _update_of(self, info):
        """The newer version that the user can install, or None. (Not one that's put in place by itself.)"""
        updates = self.app.plugin_updates
        found = updates.newer(info)
        return found if found and not found.needs and not updates.may_by_itself(info) else None

    def _look_for_plugin_updates(self):
        self._looked = self._tell_wrong = True
        self.app.plugin_updates.look()
        self.plugin_updates_changed()

    def plugin_updates_changed(self, ready=None):
        """The player looked for new versions of the downloaded plugins, or got one. ready: (id, zip file) of one that the
        user wanted."""
        if not hasattr(self, "plugin_rows"):
            return
        updates, plugins = self.app.plugin_updates, self.app.plugins.plugins
        newer = any(map(updates.newer, plugins.values()))
        if newer and self.found_label.cget("text") == UP_TO_DATE:
            self._tell_added("")
        self.look_btn_plugins.state(["disabled" if updates.looking else "!disabled"])
        if self._looked and not self._adding:
            if updates.looking:
                self._tell_added("Looking…")
            else:
                self._looked = False
                self._tell_added("" if newer or updates.wrong else UP_TO_DATE)
        self._fill_plugins()
        if ready is not None and ready[0] in plugins and not self._adding and not asking(self.win):
            self._add_plugin(ready[1], plugins[ready[0]])

    def _update_plugin(self, info):
        updates, self._tell_wrong = self.app.plugin_updates, True
        if updates.waiting(info):
            self._add_plugin(updates.file(info.id), info)
        else:
            updates.get(info, asked=True)
            self._fill_plugins()

    def _toggle_auto_plugin(self, info, var):
        self.app.plugin_updates.set_auto(info, var.get())
        self.app._save_state()
        self.win.after_idle(self._fill_plugins)

    def _show_plugins(self, standard):
        self._standard_shown = standard
        if standard:
            self.downloaded_top.pack_forget()
        else:
            if not self._adding:
                self._tell_added("")
            self.downloaded_top.pack(fill="x", before=self.plugin_list)
            self.app.look_for_plugin_updates()
        self._fill_plugins()
        self._look_for_plugins()
        self.plugin_list.canvas.yview_moveto(0)

    def _look_for_plugins(self):
        """A plugin's folder can be put there by hand, too: look when this page opens or the user comes back to it."""
        plugins = self.app.plugins
        if self._adding or plugins.in_folder() == plugins.seen:
            return
        before = set(plugins.plugins)
        new = [short(info.name, 24) for info in plugins.discover() if info.id not in before]
        if new:
            self._tell_added(f"New: {new[0]}" + (f" and {len(new) - 1} more" if len(new) > 1 else ""))
        self._fill_plugins()

    # ------------------------------------------------------------ adding a plugin
    def _listen_for_zips(self):
        self.win.bind("<FocusIn>", self._came_back, add="+")
        try:
            self.win.update_idletasks()
            # (Called in the middle of Tk's work: this may only look at Python's own things.)
            self.zip_drop = FileDrop(self.win.winfo_id(), lambda path: self.page == "plugins" and not self._adding
                                     and path.lower().endswith(".zip"))
            self.app.root.after(100, self._look_at_drops)
        except OSError as exc:
            print(f"A plugin can't be dropped in Settings: {exc}", file=sys.stderr)

    def _came_back(self, event):
        if event.widget is self.win and self.page == "plugins":
            self._look_for_plugins()

    def _look_at_drops(self):
        if self.zip_drop is None:       # (closed)
            return
        events = self.zip_drop.events
        while not events.empty():
            what, *rest = events.get()
            if asking(self.win):                # (a question is open)
                self.drop_area.hide()
            elif what == "enter":
                if self._standard_shown:
                    self._show_plugins(False)
                names = [os.path.basename(path) for path in rest[0]]
                self.drop_area.show(f"Drop to add “{short(names[0], 45)}”" if len(names) == 1 else
                                    "Drop one zip file at a time", self.plugin_list)
            elif what in ("leave", "drop"):
                self.drop_area.hide()
                if what == "drop" and len(rest[0]) == 1:
                    self.win.after(10, self._add_plugin, rest[0][0])    # (once the drop is done with)
        self.app.root.after(30 if self.drop_area.shown else 100, self._look_at_drops)

    def _tell_added(self, text, problem=None):
        self.found_label.configure(text=text)
        self.add_problem.pack_forget()
        if problem is not None:
            self.problem_title.configure(text=problem.title)
            self.problem_text.configure(text=problem.text)
            self.add_problem.pack(fill="x", pady=(10, 0), padx=(0, 8))

    def _choose_plugin(self):
        downloads = os.path.join(os.path.expanduser("~"), "Downloads")
        path = filedialog.askopenfilename(parent=self.win, title="Add a plugin", filetypes=[("Zip files", "*.zip")],
                                          initialdir=downloads if os.path.isdir(downloads) else None)
        if path:
            self._add_plugin(path)

    def _add_plugin(self, path, update=None):
        """Unpack it in the background, and go on with it in _plugin_ready(). update: the plugin this is a new version of, if
        it's from its page on GitHub."""
        if self._adding:
            return
        self._updating = update
        answer = self._adding = queue.Queue()
        self.add_btn.state(["disabled"])
        self._tell_added("One moment…")
        plugins = self.app.plugins

        def work():
            try:
                answer.put(plugins.unpack(path))
            except AddError as exc:
                answer.put(exc)
            except Exception as exc:
                plugins.log(f"adding {path}: {exc!r}")
                answer.put(AddError("It can't be added", f"Something went wrong: {exc}"))
        threading.Thread(target=work, daemon=True, name="add-plugin").start()
        self.app.root.after(50, self._plugin_ready)      # (not of this window: it can be closed)

    def _plugin_ready(self):
        if self._adding.empty():
            self.app.root.after(50, self._plugin_ready)      # (not of this window: it can be closed)
            return
        new, plugins, update = self._adding.get(), self.app.plugins, self._updating
        by_itself = update is not None and self.app.plugin_updates.may_by_itself(update)
        if update is not None:
            self.app.plugin_updates.forget(update.id)
            if not isinstance(new, AddError) and new.info.id != update.id:
                plugins.forget(new)
                new = AddError("This isn't the same plugin", f"There's another plugin on the page of {short(update.name, 30)} now.")
        if self.app.settings_window is not self:        # Settings was closed in the meantime
            if not isinstance(new, AddError):
                plugins.forget(new)
            return
        if isinstance(new, AddError):
            self._added(problem=new)
            return
        old = plugins.plugins.get(new.info.id)
        if old is None:
            self._put_plugin(new)
        elif plugins.same_files(old, new):
            plugins.forget(new)
            self._added(f"You already have this version of {short(old.name, 24)}")
        elif by_itself:                 # (the user said yes to those)
            self._put_plugin(new, old)
        else:
            found = self.app.plugin_updates.newer(old) if update is not None else None
            def no():
                plugins.forget(new)
                self._added()
            self.plugin_question = PluginQuestion(self.app, self.win, new.info, lambda: self._put_plugin(new, old),
                                                  new, old, no, home(old) if update is not None else "",
                                                  found.news if found else "")

    def _put_plugin(self, new, old=None):
        app = self.app
        try:
            info = app.plugins.add(new)
        except AddError as exc:
            self._added(problem=exc)
            return
        finally:
            app._save_state()
        done, problem = "Added" if old is None else "Updated", info.problem()
        self._added(f"{done}: {short(info.name, 30)}", AddError(
            "It needs something extra", f"It's {done.lower()}, but can't be turned on yet. {problem}") if problem else None)
        if old is None and not problem:
            self.plugin_question = PluginQuestion(app, self.win, info, self._yes_to(info), new)

    def _added(self, text="", problem=None):
        """Done, whether it worked or not."""
        self._adding = None
        self.add_btn.state(["!disabled"])
        self._show_plugins(False)
        self._tell_added(text, problem)

    def _draw_plugin_tabs(self):
        pal = self.app._palette
        for standard, (button, line) in self.plugin_tabs.items():
            on = standard == self._standard_shown
            button.configure(text=f"{'Comes with the player' if standard else 'Downloaded'}  ({len(self._plugins_in(standard))})",
                             style="TabOn.TButton" if on else "Tab.TButton", compound="right",
                             image=self._dot if self._needs_look(standard) else "")
            line.configure(bg=pal["ACCENT"] if on else pal["BG"])

    def _fill_plugins(self):
        self._draw_plugin_tabs()
        box = self.plugin_rows
        for child in box.winfo_children():
            child.destroy()
        plugins = self._plugins_in(self._standard_shown)
        if not plugins:
            text = "The plugins of the player aren't in the plugins folder." if self._standard_shown else \
                "No downloaded plugins yet.\nDo you have a zip file with a plugin? Press “Add a plugin…”."
            empty = tk.Frame(box, bg=self.app._palette["PANEL"])
            empty.pack(fill="x", padx=(0, 8))
            tk.Label(empty, text=text, bg=self.app._palette["PANEL"], fg=self.app._palette["MUTED"], font=("Segoe UI", 10),
                     wraplength=TEXT_WIDTH - 30, pady=20).pack(fill="x")
        hidden = [info for info in plugins if info.id in self.app.plugins.hidden]
        shown = [info for info in plugins if info not in hidden]
        for info in shown + (hidden if self._hidden_shown else []):
            self._plugin_row(box, info, info in hidden)
        if hidden:
            text = "Don't show hidden plugins" if self._hidden_shown else f"Show hidden plugins ({len(hidden)})"
            ttk.Button(box, text=text, style="Side.TButton", command=self._toggle_hidden).pack(anchor="w", pady=(4, 0))
        self.plugin_list.bind_wheel()

    def _plugin_row(self, box, info, hidden):
        pal = self.app._palette
        row = ttk.Frame(box)
        row.pack(fill="x", pady=(0, 10), padx=(0, 8))
        # One that comes with the player would be back after an update: that can only be hidden.
        buttons = ttk.Frame(row)
        buttons.pack(side="right", padx=(12, 0))
        ttk.Button(buttons, text="Show" if hidden else "Hide", style="Side.TButton", width=5,
                   command=lambda: self._hide_plugin(info, not hidden)).pack(side="left")
        if not info.standard:
            ttk.Button(buttons, text="Remove…", style="Side.TButton", width=10,
                       command=lambda: self._remove_plugin(info)).pack(side="left", padx=(6, 0))
        texts = ttk.Frame(row)
        texts.pack(side="left", fill="x", expand=True)
        width = TEXT_WIDTH - (85 if info.standard else 165)

        waits = self.app.plugins.paused and info.id in self.app.plugins.enabled
        var = self._plugin_vars[info.id] = tk.BooleanVar(value=info.running or waits)
        top = ttk.Frame(texts)
        top.pack(anchor="w")
        ttk.Checkbutton(top, text=short(info.name, 45), variable=var,
                        command=lambda: self._toggle_plugin(info, var)).pack(side="left")
        ttk.Label(top, text=short(info.version, 12), style="Muted.TLabel").pack(side="left", padx=(6, 0))
        if info.description.strip():
            self._hint(texts, info.description.strip()).configure(wraplength=width)

        def line(text, color):
            tk.Label(texts, text=text, bg=pal["BG"], fg=color, font=("Segoe UI", 9), padx=0, wraplength=width,
                     justify="left").pack(anchor="w", padx=(22, 0))
        if not info.standard:
            where = home(info)
            line(f"By {short(info.author)} (not checked)" if info.author.strip() else "It doesn't say who made it",
                 pal["MUTED"])
            if where:
                line(f"github.com/{short(where, 60)}", pal["MUTED"])
            if info.lookalike:
                line("Not the one that comes with the player", pal["FG"])
        if not info.standard and home(info):
            self._update_line(texts, info, line)
        if waits:
            line("Starts next time", pal["MUTED"])
        problem = not info.running and (info.error or info.problem() or (info.changed and "Its files have changed."))
        if problem:
            line(problem, WARNING)

    def _update_line(self, box, info, line):
        """Is there a newer version, and does it update by itself?"""
        app, pal = self.app, self.app._palette
        updates = app.plugin_updates
        found, wrong = updates.newer(info), updates.wrong.get(info.id)
        if info.id in updates.getting:
            line("Downloading the new version…", pal["MUTED"])
        elif found and found.needs:
            line(f"Version {short(found.version, 12)} is out. It needs Music Player {found.needs} or newer.", pal["FG"])
        elif found:
            row = ttk.Frame(box)
            row.pack(anchor="w", padx=(22, 0), pady=(4, 2))
            waits = updates.waiting(info)
            ttk.Button(row, text="Update now" if waits else f"Update to {short(found.version, 12)}", style="Accent.TButton",
                       command=lambda: self._update_plugin(info)).pack(side="left")
            if waits:
                ttk.Label(row, text=f"Version {short(found.version, 12)} is downloaded, for the next time the player starts.",
                          style="Muted.TLabel").pack(side="left", padx=10)
        if wrong and self._tell_wrong and info.id not in updates.getting:
            line(wrong, WARNING)
        var = self._auto_vars[info.id] = tk.BooleanVar(value=info.id in updates.auto)
        ttk.Checkbutton(box, text="Update by itself", variable=var, takefocus=0,
                        command=lambda: self._toggle_auto_plugin(info, var)).pack(anchor="w", padx=(18, 0))

    def _toggle_hidden(self):
        self._hidden_shown = not self._hidden_shown
        self.win.after_idle(self._fill_plugins)

    def _hide_plugin(self, info, hide):
        self.app.plugins.hide(info.id, hide)
        self.app._save_state()
        self.win.after_idle(self._fill_plugins)

    def _remove_plugin(self, info):
        if not messagebox.askyesno(
                "Remove a plugin", f"Remove “{short(info.name)}”?\n\nIt's turned off, and its folder goes to the Recycle "
                "Bin. Its settings stay, in case you put it back.", default="no", parent=self.win):
            return
        gone = self.app.plugins.remove(info.id)
        self.app._save_state()
        self.win.after_idle(self._fill_plugins)
        if not gone:
            messagebox.showerror("Remove a plugin", "It's turned off, but its folder couldn't be removed. Maybe a file in it "
                                 "is still in use: try again after restarting the player.", parent=self.win)

    def _toggle_plugin(self, info, var):
        app, on = self.app, var.get()
        if on and not info.problem() and not app.plugins.may_run(info) and info.fingerprint is not None:
            var.set(False)
            self.plugin_question = PluginQuestion(app, self.win, info, self._yes_to(info))
            return
        self._switch_plugin(info, on)

    def _yes_to(self, info):
        """What a yes to turning it on does."""
        files = info.fingerprint

        def yes():
            info.fingerprint = files        # what the question was about; start() looks again
            self.app.plugins.trust(info)
            self._switch_plugin(info, True)
        return yes

    def _switch_plugin(self, info, on):
        app = self.app
        app.plugins.set_enabled(info.id, on)
        app._save_state()
        self.win.after_idle(self._fill_plugins)    # not while its own tick box is still busy

    def plugins_changed(self):
        """A plugin started or stopped (also on its own, after an error)."""
        if hasattr(self, "plugin_rows"):
            self.win.after_idle(self._fill_plugins)
        self.win.after_idle(self._fill_plugin_nav)

    def theme_changed(self):
        """Called by the app after it recoloured everything."""
        self._style_nav()
        self._draw_layouts()
        self._draw_appearance()
        if hasattr(self, "plugin_tabs"):
            self._draw_plugin_tabs()

    def _save_and_refresh(self):
        self.app._save_state()
        self.refresh()

    def _toggle_autostart(self):
        self.app.set_autostart(self.autostart_var.get(), self.win)
        self.refresh()

    def _on_button_choice(self, button):
        combo = self.button_combos[button]
        self.app.set_button_choice(button, self.app.button_choices(button)[combo.current()])
        combo.selection_clear()

    def _toggle_tray(self):
        self.app._toggle_tray()
        self.refresh()

    def _build_controls(self, page, panel, fg, track_bg):
        app = self.app
        self._section(page, "KEYBOARD", first=True)
        ttk.Checkbutton(page, text="Use keyboard media keys (play/pause, next, previous)",
                        variable=app.media_var, command=app._toggle_media_keys).pack(anchor="w")
        self._hint(page, "They work anywhere in Windows, also when the player is in the background.")

        self._section(page, "STREAM DECK")
        ttk.Checkbutton(page, text="Allow Stream Deck control", variable=app.remote_var,
                        command=self._toggle_remote).pack(anchor="w")
        self.remote_hint = self._hint(page)
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(14, 0))
        self.deck_btn = ttk.Button(row, style="Accent.TButton", command=self._install_deck)
        self.deck_text = ttk.Label(row, wraplength=TEXT_WIDTH - 150, justify="left")
        self.deck_text.pack(side="left")
        self._deck_opened = False        # the plugin's file was just handed to the Stream Deck app
        self._update_deck()

    def _update_deck(self):
        """Runs while Settings is open: the plugin in the Stream Deck app, and the one that comes with the player."""
        if not self.deck_text.winfo_exists():         # (Settings was closed meanwhile)
            return
        here, new = streamdeck.installed(), streamdeck.included()
        can_install = new is not None and (here is None or here < new)
        if here is None:
            text = "The plugin isn't installed."
        elif can_install:
            text = f"Version {streamdeck.show(here)} of the plugin is installed. " \
                   f"Version {streamdeck.show(new)} is ready to install."
        else:
            text = f"Version {streamdeck.show(here)} of the plugin is installed."
        if new is None:
            text += " Its file is missing from the player's folder."
        elif can_install and not streamdeck.has_app():
            can_install = False
            text = "To use a Stream Deck, install Elgato's Stream Deck app first."
        elif can_install and self._deck_opened:
            text = "The Stream Deck app takes it from here." + (" Your keys stay as they are." if here else "")
        if not can_install:
            self._deck_opened = False
        self.deck_text.configure(text=text)
        self.deck_btn.configure(text="Install" if here is None else "Update")
        if can_install:
            self.deck_btn.pack(side="right", before=self.deck_text)
        else:
            self.deck_btn.pack_forget()
        self.win.after(1000, self._update_deck)

    def _install_deck(self):
        try:
            streamdeck.install()
            self._deck_opened = True
        except OSError as exc:
            messagebox.showerror("Can't open the plugin", str(exc), parent=self.win)

    def _build_backup(self, page, panel, fg, track_bg):
        app = self.app
        ttk.Checkbutton(page, text="Make a backup every day", variable=app.backup_var,
                        command=self._toggle_backup).pack(anchor="w")
        self._hint(page, "Your song list, playlists, favourites, history, stats, themes, settings and the settings of plugins. "
                         "Not the music files themselves, and nothing confidential: logins (Twitch), webhook links (Discord) "
                         "and keys (Riot) are left out, so a backup is safe to keep anywhere. After restoring, the player "
                         "lists what to fill in again.")
        self._section(page, "WHERE")
        row = ttk.Frame(page)
        row.pack(fill="x")
        ttk.Button(row, text="Open", command=self._open_backups).pack(side="right")
        ttk.Button(row, text="Change…", command=self._choose_backups).pack(side="right", padx=6)
        self.backup_folder = ttk.Label(row, wraplength=TEXT_WIDTH - 140, justify="left")
        self.backup_folder.pack(side="left")
        self.backup_hint = self._hint(page, indent=False)

        self._section(page, "YOUR BACKUPS")
        row = ttk.Frame(page)                    # (packed before the list, so it stays visible)
        row.pack(side="bottom", fill="x", pady=(8, 0))
        self.backup_btn = ttk.Button(row, text="Back up now", style="Accent.TButton", command=app.make_backup)
        self.backup_btn.pack(side="left")
        self.restore_backup_btn = ttk.Button(row, text="Restore…", command=self._restore_backup)
        self.restore_backup_btn.pack(side="left", padx=6)
        ttk.Button(row, text="Restore from a file…", command=self._restore_file).pack(side="left")
        ttk.Button(row, text="Settings only, to a file…", command=lambda: app.export_settings(self.win)).pack(side="left", padx=6)
        self.backup_text = ttk.Label(page, wraplength=TEXT_WIDTH, justify="left")
        self.backup_text.pack(side="bottom", anchor="w", pady=(8, 0))
        frame = tk.Frame(page, bg=panel)
        frame.pack(fill="both", expand=True)
        self.backup_box = tk.Listbox(frame, bg=panel, fg=fg, selectbackground=track_bg, selectforeground=fg,
                                     borderwidth=0, highlightthickness=0, activestyle="none",
                                     font=("Segoe UI", 10), height=5, exportselection=False)
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.backup_box.yview)
        self.backup_box.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.backup_box.pack(side="left", fill="both", expand=True, padx=8, pady=6)
        self.backup_box.bind("<<ListboxSelect>>", lambda e: self._backup_buttons())
        self._shown_backups, self._backup_paths = None, ()
        if not app.backups.busy:
            app.backups.look()
        self._update_backups()

    def _update_backups(self):
        """Runs while Settings is open: the list, and how making a backup is going."""
        from ..app import backup_day, plural
        b = self.app.backups
        now = (b.busy, b.error, b.folder, tuple(i[2] for i in b.items), b.looked)
        if now != self._shown_backups:
            self._shown_backups = now
            chosen = self._chosen_backup()
            self.backup_folder.configure(text=b.folder)
            self.backup_hint.configure(text="This is on the same drive as the player. If that drive fails, the backups "
                                            "are gone too, so another drive is safer." if b.same_drive else "")
            self.backup_box.delete(0, "end")
            items = list(b.items)
            self._backup_paths = tuple(item[2] for item in items)
            for when, kind, path, about, size in items:
                parts = [backup_day(when)]
                if about:
                    parts.append(f"{plural(about.get('songs', 0))}, {plural(about.get('playlists', 0), 'playlist')}")
                else:
                    parts.append("damaged")
                parts.append(f"{size / 1e6:.1f} MB")
                self.backup_box.insert("end", "   ·   ".join(parts) + (f"   ·   {kind}" if kind else ""))
                if path == chosen:
                    self.backup_box.selection_set("end")
            if b.error:
                text = b.error
            elif b.busy:
                text = "One moment…"
            elif not b.items:
                text = "There are no backups here yet."
            else:
                text = f"Last backup: {backup_day(b.items[0][0])}."
            self.backup_text.configure(text=text)
            self._backup_buttons()
        self.win.after(250, self._update_backups)

    def _chosen_backup(self):
        chosen = self.backup_box.curselection()
        return self._backup_paths[chosen[0]] if chosen else None

    def _backup_buttons(self):
        busy = self.app.backups.busy
        self.backup_btn.state(["disabled" if busy else "!disabled"])
        self.restore_backup_btn.state(["!disabled" if self.backup_box.curselection() and not busy else "disabled"])

    def _toggle_backup(self):
        self.app.backups.auto = self.app.backup_var.get()
        self.app._save_state()

    def _choose_backups(self):
        folder = filedialog.askdirectory(title="Where should the backups go?", parent=self.win)
        if folder:
            self.app.backups.change_folder(folder)
            self.app._save_state()

    def _open_backups(self):
        try:
            os.makedirs(self.app.backups.folder, exist_ok=True)
            os.startfile(self.app.backups.folder)
        except OSError as exc:
            messagebox.showerror("Can't open the folder", str(exc), parent=self.win)

    def _restore_backup(self):
        path = self._chosen_backup()
        if path:
            self.app.restore_backup(path, self.win)

    def _restore_file(self):
        path = filedialog.askopenfilename(title="Choose a backup", parent=self.win,
                                          filetypes=[("Backups", "*.zip")])
        if path:
            self.app.restore_backup(path, self.win)

    def _build_updates(self, page, panel, fg, track_bg):
        self.update_text = ttk.Label(page, wraplength=TEXT_WIDTH, justify="left")
        self.update_text.pack(anchor="w")
        row = ttk.Frame(page)
        row.pack(anchor="w", fill="x", pady=(10, 0))
        self.install_btn = ttk.Button(row, text="Update and restart", style="Accent.TButton",
                                      command=self.app.update_now)
        self.check_btn = ttk.Button(row, text="Check now", command=self.app.updater.check)
        self.check_btn.pack(side="left")
        self.updates_check = ttk.Checkbutton(page, text="Look for new versions of the player and downloaded plugins",
                                             variable=self.app.updates_var, command=self.app._save_state)
        self.updates_check.pack(anchor="w", pady=(14, 0))
        self._hint(page, "The player asks GitHub which versions there are. Nothing about you or your music is sent.")
        self.news_head = ttk.Label(page, text="WHAT'S NEW", style="Section.TLabel")
        self.news_box = tk.Text(page, wrap="word", bg=panel, fg=fg, relief="flat", font=("Segoe UI", 10), height=6,
                                padx=12, pady=10, borderwidth=0, highlightthickness=0, state="disabled", cursor="arrow")
        self.news_box.tag_configure("head", font=("Segoe UI Semibold", 10), spacing1=6, spacing3=2)
        self.news_box.tag_configure("line", lmargin2=14)
        self._shown_update = None
        self._update_updates()

    def _update_updates(self):
        """Runs while Settings is open: how the update is going."""
        up = self.app.updater
        now = (up.state, up.error, up.latest, up.news, up.progress)
        if now != self._shown_update:
            self._shown_update = now
            here = f"You have version {up.version}."
            if not up.set_up:
                text = f"{here} Updates aren't set up yet."
            elif up.state == "error":
                text = up.error
            elif up.state == "checking":
                text = f"{here} Looking for a new version…"
            elif up.state == "downloading":
                text = f"Downloading version {up.latest}… {up.progress / 1e6:.1f} MB"
            elif up.state in ("installing", "ready"):
                text = f"Getting version {up.latest} ready…"
            elif up.available:
                text = f"Version {up.latest} is out. {here}"
            elif up.state == "newest":
                text = f"{here} That's the newest one."
            else:
                text = here
            if up.workshop:
                text += "\nThis is the folder the player is made in, so updates are never installed here. " \
                        "Restart the player to use the latest changes."
            elif up.available and not up.busy:
                text += "\nThe music stops for a moment while the player restarts. Your library, playlists and " \
                        "settings stay as they are."
            self.update_text.configure(text=text)
            self.check_btn.state(["disabled" if up.busy or not up.set_up else "!disabled"])
            self.install_btn.state(["disabled" if up.busy else "!disabled"])
            if up.available and not up.workshop:
                self.install_btn.pack(side="left", padx=(0, 8), before=self.check_btn)
            else:
                self.install_btn.pack_forget()
            if up.available and up.news:
                self.news_head.pack(anchor="w", pady=(18, 6))
                self.news_box.pack(fill="both", expand=True)
            else:
                self.news_head.pack_forget()
                self.news_box.pack_forget()
            self.news_box.configure(state="normal")
            self.news_box.delete("1.0", "end")
            for line in up.news.replace("\n  ", " ").splitlines():      # (long lines are wrapped in the file)
                if line.strip():
                    head = not line.startswith("- ")
                    self.news_box.insert("end", (line if head else "•  " + line[2:]) + "\n", "head" if head else "line")
            self.news_box.configure(state="disabled")
            self.app.show_update()
        self.win.after(250, self._update_updates)

    def _build_about(self, page, panel, fg, track_bg):
        # The app's name, icon and version.
        head = ttk.Frame(page)
        head.pack(anchor="w", fill="x")
        try:
            from PIL import Image, ImageTk
            image = Image.open(os.path.join(ASSETS_DIR, "icon.png")).convert("RGBA").resize((64, 64), Image.LANCZOS)
            self._about_icon = ImageTk.PhotoImage(image)   # kept, or Tk forgets the picture
            ttk.Label(head, image=self._about_icon).pack(side="left", padx=(0, 14))
        except Exception:
            pass
        names = ttk.Frame(head)
        names.pack(side="left")
        ttk.Label(names, text="Music Player", style="View.TLabel").pack(anchor="w")
        ttk.Label(names, text=f"Version {__version__}", style="Muted.TLabel").pack(anchor="w")
        ttk.Label(page, text="A player for the music on your own PC: albums, artists, playlists, Favourites "
                             "and smart lists, listening stats and themes, with crossfade, volume levelling, "
                             "a sleep timer, and control from the keyboard, the system tray and the Stream Deck.",
                  wraplength=TEXT_WIDTH, justify="left").pack(anchor="w", pady=(12, 0))

        self._section(page, "KEYBOARD SHORTCUTS")
        grid = ttk.Frame(page)
        grid.pack(anchor="w")
        for i, (keys, action) in enumerate(SHORTCUTS):
            row, col = divmod(i, 2)
            ttk.Label(grid, text=keys, style="Muted.TLabel").grid(row=row, column=col * 2, sticky="w",
                                                                  padx=(0 if col == 0 else 24, 10), pady=1)
            ttk.Label(grid, text=action).grid(row=row, column=col * 2 + 1, sticky="w", pady=1)

        self._section(page, "DETAILS")
        details = ttk.Frame(page)
        details.pack(anchor="w", fill="x")
        for row, (label, value) in enumerate(self._details()):
            ttk.Label(details, text=label, style="Muted.TLabel").grid(row=row, column=0, sticky="w",
                                                                      padx=(0, 14), pady=1)
            ttk.Label(details, text=value).grid(row=row, column=1, sticky="w", pady=1)
        buttons = ttk.Frame(page)
        buttons.pack(anchor="w", pady=(12, 0))
        ttk.Button(buttons, text="Open data folder", command=self._open_data_folder).pack(side="left")
        ttk.Button(buttons, text="Open logs", command=self._open_logs).pack(side="left", padx=(8, 0))
        ttk.Button(buttons, text="Copy details", command=self._copy_details).pack(side="left", padx=8)
        ttk.Button(buttons, text="Report a problem…", command=self.app.open_report).pack(side="left")

    @staticmethod
    def _details():
        """(label, value) rows: versions of the app, its parts and the Stream Deck plugin."""
        def version(package):
            try:
                return metadata.version(package)
            except metadata.PackageNotFoundError:
                return "not installed"
        plugin = streamdeck.installed()
        try:
            import pygame
            sdl = ".".join(map(str, pygame.get_sdl_version()))
            audio = f"pygame-ce {pygame.version.ver} (SDL {sdl})"
        except Exception:
            audio = "pygame-ce " + version("pygame-ce")
        from ..app import app_log
        errors = errors_today(app_log())
        return (
            ("Music Player", __version__),
            ("Errors today", f"{errors} (see Open logs)" if errors else "None"),
            ("Stream Deck plugin", streamdeck.show(plugin) if plugin else "not installed"),
            ("Python", f"{platform.python_version()} ({platform.architecture()[0]})"),
            ("Audio", audio),
            ("Libraries", f"mutagen {version('mutagen')} · Pillow {version('pillow')} · "
                          f"numpy {version('numpy')} · pystray {version('pystray')}"),
            ("Windows", f"{platform.release()} (build {platform.version()})"),
        )

    def _open_data_folder(self):
        from .. import app as app_module
        try:
            os.startfile(app_module.DATA_DIR)
        except OSError as exc:
            messagebox.showerror("Can't open the folder", str(exc), parent=self.win)

    def _open_logs(self):
        """The logs folder: app (the player's errors) and plugins, with a file per day."""
        from .. import app as app_module
        folder = os.path.join(app_module.DATA_DIR, "logs")
        try:
            for part in ("app", "plugins"):
                os.makedirs(os.path.join(folder, part), exist_ok=True)
            os.startfile(folder)
        except OSError as exc:
            messagebox.showerror("Can't open the folder", str(exc), parent=self.win)

    def _copy_details(self):
        text = "\n".join(f"{label}: {value}" for label, value in self._details())
        self.win.clipboard_clear()
        self.win.clipboard_append(text)
        self.app._flash("Details copied")

    # ------------------------------------------------------------ updating
    # (artist names that are never split)
    def refresh_whole(self):
        names = sorted(self.app.whole_artists, key=str.casefold)
        if list(self.whole_box.get(0, "end")) != names:
            self.whole_box.delete(0, "end")
            self.whole_box.insert("end", *names)
        self._whole_buttons()

    def _whole_buttons(self):
        self.split_btn.state(["!disabled" if self.whole_box.curselection() else "disabled"])

    def add_whole(self):
        name = " ".join(self.whole_entry.get().split())
        if name:
            self.whole_entry.delete(0, "end")
            self.app.keep_whole(name)

    def split_again(self):
        chosen = {self.whole_box.get(i) for i in self.whole_box.curselection()}
        if chosen:
            self.app.set_whole_artists([n for n in self.app.whole_artists if n not in chosen])

    def refresh(self):
        """Show the current folders, counts, output device, history and remote status."""
        app = self.app
        selected = self.folder_box.curselection()
        self.folder_box.delete(0, "end")
        for folder in app.folders:
            self.folder_box.insert("end", "  " + folder)
        if selected and selected[0] < len(app.folders):
            self.folder_box.selection_set(selected[0])
        for key, var in self.loop_vars.items():          # (the endless loop: ∞'s menu changes these too)
            if var.get() != getattr(app.loops, key):
                var.set(getattr(app.loops, key))
        from ..core.loops import MOST
        self.loop_most.set(MOST[app.loops.most])
        self._loop_counts()
        count = len(app.library)
        self.count_label.configure(text=f"{count:,} song{'s' if count != 1 else ''} in your library")
        hidden = len(app.doubles)
        self.best_check.configure(text="Show a song only once if you have it in two formats, in the best quality"
                                       + (f" ({hidden:,} hidden)" if hidden else ""))
        removed = len(app.excluded)
        if removed:
            self.removed_label.configure(text=f"{removed:,} song{'s' if removed != 1 else ''} you removed "
                                              "from the library stay out of it, though they're in your folders.")
            self.restore_btn.pack(side="right")
        else:
            self.removed_label.configure(text="")
            self.restore_btn.pack_forget()
        self.output_choice.set(app.player.device or DEFAULT_DEVICE)
        if app.remote is not None:
            hint = f"The Stream Deck plugin and other programs on this PC can control the player (port {DEFAULT_PORT})."
        else:
            hint = "Off: the Stream Deck keys show “App closed”."
        self.remote_hint.configure(text=hint)
        if app.tray is not None:
            tray = ("It shows if the music is playing or paused. Click it to bring the window back, or right-click it "
                    "to play, pause, skip or quit.")
            hint = "Hidden in the tray? Click the icon by the clock, or just start the player again."
        else:
            tray = "Off: there are no notifications either."
            hint = "Hiding in the tray is only possible with the icon below turned on."
        self.tray_hint.configure(text=tray)
        self.buttons_hint.configure(text=hint)
        start = autostart.state()
        self.autostart_var.set(start == autostart.ON)
        self.hidden_check.state(["!disabled"] if start == autostart.ON and app.tray is not None else ["disabled"])
        self.wait_check.state(["!disabled"] if start == autostart.ON and app.autoplay.get() else ["disabled"])
        if start == autostart.BLOCKED:
            text = "Turned off in Windows itself (Task Manager › Startup apps). Tick it to turn it on again."
        elif start == autostart.ON and not app.autoplay.get():
            text = ("The music waits until you press play: “Start playing when the app opens” is off in "
                    "Settings › Playback.")
        elif start == autostart.ON and app.autostart_wait.get():
            text = "Your last song is ready, and continues where you left off when you press play."
        elif start == autostart.ON:
            text = "The music starts too, with your last song."
        else:
            text = ""
        self.autostart_hint.configure(text=text)
        for button, combo in self.button_combos.items():
            combo.configure(values=[CHOICES[button][c] for c in app.button_choices(button)])
            combo.set(CHOICES[button][app.button_choice(button)])
        self.popup_check.state(["!disabled"] if app.tray is not None else ["disabled"])
        self.notify_check.state(["!disabled"] if app.tray is not None else ["disabled"])
        self.crossfade_choice.set(self._fade_text(app.crossfade.get()))
        self.soft_choice.set(self._fade_text(app.player.soft))
        self.albums_check.state(["!disabled"] if app.crossfade.get() else ["disabled"])
        self.levelling_var.set(app.levelling.get())
        self.update_levelling()
        self._update_history()
        self._update_buttons()

    def update_levelling(self):
        """How far the background measuring is (called every few seconds while open)."""
        app = self.app
        if not app.levelling.get():
            text = "Off: songs play at the volume they were recorded at."
        else:
            done, total = app.levelling_progress()
            if total and done < total:
                text = (f"Measuring how loud your songs are: {done:,} of {total:,} done. "
                        "Runs in the background; songs not measured yet get a typical adjustment.")
            else:
                text = f"All {total:,} songs measured." if total else "Songs are measured when they're added."
        if self.levelling_label.cget("text") != text:
            self.levelling_label.configure(text=text)
        self._update_history()

    def _update_history(self):
        songs = self.app.history.songs
        heard = sum(1 for e in songs.values() if e[1])
        plays = sum(e[0] for e in songs.values())
        if songs:
            text = (f"{heard:,} song{'s' if heard != 1 else ''} heard · "
                    f"{plays:,} play{'s' if plays != 1 else ''} counted")
        else:
            text = "Nothing recorded yet."
        if self.history_label.cget("text") != text:
            self.history_label.configure(text=text)
        self.clear_history_btn.state(["!disabled"] if songs else ["disabled"])

    def _update_buttons(self):
        self.remove_btn.state(["!disabled"] if self.folder_box.curselection() else ["disabled"])

    def lift(self, page=None):
        self.refresh()
        if page:
            self.show_page(page)
        self.win.deiconify()
        self.win.lift()
        self.win.focus_set()

    def close(self):
        if self.app.theme_editor is not None:
            self.app.theme_editor.cancel()
        for host in list(self._plugin_hosts.values()):
            host.call("closed")
        if self.zip_drop is not None:
            self.zip_drop.close()
            self.zip_drop = None
        self.app.settings_window = None
        take_apart(self.win)


    # ------------------------------------------------------------ library
    def add_folder(self):
        self.app.add_folder(parent=self.win)
        self.refresh()

    def add_files(self):
        self.app.add_files(parent=self.win)

    def remove_folder(self):
        sel = self.folder_box.curselection()
        if not sel:
            return
        folder = self.app.folders[sel[0]]
        if not messagebox.askyesno(
                "Remove folder", f"Stop using this folder?\n\n{folder}\n\n"
                "Its songs leave your library. The files themselves aren't deleted.",
                parent=self.win):
            return
        self.app.remove_folder(folder)
        self.refresh()

    def rescan(self):
        self.app.rescan_folders()

    def restore_removed(self):
        count = len(self.app.excluded)
        if messagebox.askyesno("Bring removed songs back",
                               f"Add the {count:,} song{'s' if count != 1 else ''} you removed back to your library?",
                               parent=self.win):
            self.app.restore_removed()
            self.refresh()

    def clear_library(self):
        if not self.app.library and not self.app.folders:
            return
        if messagebox.askyesno(
                "Clear library", "Remove all songs and music folders from the app?\n\n"
                "Your playlists are kept, and no files are deleted.", parent=self.win):
            self.app.clear_library()
            self.refresh()

    # ------------------------------------------------------------ playback
    def _fill_outputs(self):
        """Read the devices when the list opens, so newly plugged-in ones show up."""
        self.output_combo.configure(values=[DEFAULT_DEVICE] + output_devices())

    def _on_output(self, event=None):
        choice = self.output_choice.get()
        self.app.set_output(None if choice == DEFAULT_DEVICE else choice, parent=self.win)
        self.output_combo.selection_clear()
        self.refresh()

    @staticmethod
    def _fade_text(seconds):
        if not seconds:
            return "Off"
        return "1 second" if seconds == 1 else f"{seconds} seconds"

    def _on_crossfade(self, event=None):
        text = self.crossfade_choice.get()
        self.app.set_crossfade(0 if text == "Off" else int(text.split()[0]))
        self.crossfade_combo.selection_clear()
        self.refresh()

    def _on_soft(self, event=None):
        self.app.set_soft(SOFT_CHOICES[self.soft_combo.current()])
        self.soft_combo.selection_clear()

    def _on_levelling(self):
        self.app.set_levelling(self.levelling_var.get())
        self.refresh()

    # ------------------------------------------------------------ history
    def clear_history(self):
        self.app.clear_history(parent=self.win)
        self.refresh()

    # ------------------------------------------------------------ controls
    def _toggle_remote(self):
        self.app._toggle_remote()
        self.refresh()
