"""The Tools panel: the button next to Settings has a menu with each tool of a plugin (toolmenu.py), and opens it in a panel on top
of the window, with a tab for each (see PluginAPI.add_tool). Nothing underneath moves. A click outside it, Esc or ✕ closes it again.

The tools stay made while the panel is closed, so what you found or typed is still there when it opens
again. They're taken away when their plugin is turned off.

A tool can also be in a window of its own, which the user chooses for each tool. It's moved there as it is:
everything of a tool is in a ToolShell, which Windows can show as a window, or the panel as a part of it."""

import re
import sys
import tkinter as tk
from tkinter import ttk

from ..core.themes import THEMES, set_title_bar
from .toolmenu import ToolMenu
from .modal import asking

ICON = "⚒"
OUT, OUT_FONT = "\uE8A7", ("Segoe MDL2 Assets", 11)     # the button that gives a tool its own window
SMALLEST = (460, 340)
MARGIN = 12             # between the panel and the edges of the window
MIN_WIDTH = 520


class ToolShell(tk.Frame, tk.Wm):
    """What a tool is in. (Wm: what windows can do. Only of use after wm_manage.)"""


class ToolHost:
    """What a plugin gets to make its tool with, see PluginAPI.add_tool()."""

    def __init__(self, panel, info, name, build, pid):
        self.shell = None       # what the frame is in
        self.bar = None         # the row at the top of its own window
        self.outside = False    # is the shell a window now? (also while that's hidden)
        self.drop = None        # files from Explorer on that window
        self._panel, self.info, self.name, self._build, self.pid = panel, info, name, build, pid
        self.frame = None       # made the first time the tool is shown
        self.made = None        # what the plugin's build() returned
        self.count = 0

    def show(self):
        """Open the panel on this tool."""
        self._panel.show(self.pid)

    def set_count(self, n):
        """A number next to the tool's name and on the Tools button, such as running downloads. 0: none."""
        n = max(0, int(n or 0))
        if n != self.count:
            self.count = n
            self._panel.counts_changed()

    @property
    def shown(self):
        """Is it on screen, in the panel or in its own window?"""
        if self.outside:
            try:
                return self.shell.wm_state() in ("normal", "zoomed")
            except tk.TclError:         # (moving out of the panel: not a window of its own yet)
                return False
        return self._panel.is_open and self._panel.current == self.pid

    def call(self, name, *args):
        method = getattr(self.made, name, None)
        if callable(method) and self.info.running:
            self.info.api._manager.guard(self.info, method, *args)

    def destroy(self):
        self.call("closed")
        if self.drop is not None:
            self.drop.close()
            self.drop = None
        if self.shell is not None:
            self.shell.destroy()
            self.shell = self.frame = None
        self.outside = False


class ToolsPanel:
    def __init__(self, app):
        self.app = app
        self.hosts = {}         # id of the tool (see tool_id() in plugins.py) -> ToolHost, in the order of the tabs
        self.current = None     # the id of the tool that's shown (or was, last time)
        self.is_open = False
        self.width = 0          # chosen by dragging the left edge; 0: the standard width
        self.frame = None
        self._tabs = {}         # its id -> (tab frame, label, line)
        self._drag = None
        # its id -> {"window": does the user want it in its own window?, "open": is that open?, "at": its place}
        self.windows = {}
        self.menu = ToolMenu(self)
        app.root.bind_all("<ButtonPress-1>", self._click_anywhere, add="+")
        app.root.bind_all("<Escape>", self._escape, add="+")
        self._starting = True   # until the windows of last time are open again, see windows_back()

    # ------------------------------------------------------------ the tools
    def plugins_changed(self):
        """Plugins were turned on or off: the tabs, and the button next to Settings."""
        wanted = {pid: (info, name, build) for info, name, build, pid in self.app.plugins.tools()}
        for pid in [p for p in self.hosts if p not in wanted or self.hosts[p].info is not wanted[p][0]
                    or self.hosts[p]._build is not wanted[p][2]]:
            self.hosts.pop(pid).destroy()
        for pid, (info, name, build) in wanted.items():
            if pid not in self.hosts:
                self.hosts[pid] = ToolHost(self, info, name, build, pid)
            else:
                self.hosts[pid].name = name
        if self.current not in self._inside_ones():
            self.current = next(iter(self._inside_ones()), None)
        if self.current is None:
            self.close()
        elif self.is_open:
            self._show_tool()
        self._fill_tabs()
        self.counts_changed()
        if not self._starting:
            self._open_windows()

    def host(self, pid):
        return self.hosts.get(pid)

    def takes_files(self, x, y):
        """The host of the tool at that place of the screen, if files can be dropped on it; otherwise None."""
        host, frame = self.hosts.get(self.current), self.frame
        if not self.is_open or host is None or not callable(getattr(host.made, "drop_files", None)):
            return None
        x, y = x - frame.winfo_rootx(), y - frame.winfo_rooty()
        return host if 0 <= x < frame.winfo_width() and 0 <= y < frame.winfo_height() else None

    def counts_changed(self):
        total = sum(h.count for h in self.hosts.values())
        button = self.app.arranger.parts.get("tools")
        if button is not None:
            button.configure(text=f"{ICON} {total}" if total else ICON, width=0 if total else 2)
        for pid, host in self.hosts.items():
            if pid in self._tabs:
                self._tabs[pid][1].configure(text=(f"{host.name}  {host.count}" if host.count else host.name)
                                             + ("  ↗" if self.in_window(pid) else ""))
            if host.outside:
                host.shell.wm_title(f"{host.name} ({host.count})" if host.count else host.name)
        self._update_scroll()
        self.menu.refresh()

    # ------------------------------------------------------------ opening and closing
    def toggle(self):
        """The button: a menu with the tools. (With only one there's nothing to choose.)"""
        if len(self.hosts) > 1:
            self.menu.toggle()
        elif self.is_open:
            self.close()
        else:
            self.show()

    def show(self, pid=None):
        """Open the panel, on this plugin's tool or else the one shown last time. Or the tool's own window."""
        if not self.hosts:
            return
        inside = self._inside_ones()
        if pid in self.hosts and pid not in inside or not inside:
            self.open_window(pid if pid in self.hosts else next(iter(self.hosts)))
            return
        if pid in inside:
            self.current = pid
        if self.current not in inside:
            self.current = inside[0]
        if self.frame is None:
            self._build()
            self._fill_tabs()
        first = not self.is_open
        self.is_open = True
        self._place()
        self._show_tool()
        if first:
            self.frame.focus_set()
        self._mark_button()

    def close(self):
        if not self.is_open:
            return
        self.is_open = False
        self.frame.place_forget()
        host = self.hosts.get(self.current)
        if host is not None:
            host.call("hidden")
        self._mark_button()
        try:
            self.app.tree.focus_set()
        except tk.TclError:
            pass

    def _mark_button(self):
        button = self.app.arranger.parts.get("tools")
        if button is not None:
            button.state(["pressed"] if self.is_open or self.menu.is_open else ["!pressed"])

    # ------------------------------------------------------------ the panel
    def _colors(self):
        return self.app._palette

    def _build(self):
        c, root = self._colors(), self.app.root
        self.frame = frame = tk.Frame(root, bg=c["BG"], highlightthickness=1, highlightbackground=c["TRACK_BG"],
                                      takefocus=1)
        grip = tk.Frame(frame, width=6, bg=c["PANEL"], cursor="sb_h_double_arrow")
        grip.pack(side="left", fill="y")
        grip.bind("<ButtonPress-1>", self._grip_press)
        grip.bind("<B1-Motion>", self._grip_move)
        grip.bind("<ButtonRelease-1>", self._grip_release)
        inner = tk.Frame(frame, bg=c["BG"])
        inner.pack(side="left", fill="both", expand=True)

        top = tk.Frame(inner, bg=c["PANEL"])
        top.pack(fill="x")
        close = ttk.Button(top, text="✕", style="Gear.TButton", cursor="hand2", width=2, takefocus=0,
                           command=self.close)
        close.pack(side="right", padx=(0, 6), pady=6, anchor="n")
        out = ttk.Button(top, text=OUT, style="Out.Gear.TButton", cursor="hand2", width=2, takefocus=0,
                         command=lambda: self.to_window(self.current))
        out.pack(side="right", padx=(4, 0), pady=6, anchor="n", fill="y")
        self._tip(out, "In its own window")
        strip = tk.Frame(top, bg=c["PANEL"])
        strip.pack(side="left", fill="x", expand=True, padx=(10, 0))
        self.canvas = tk.Canvas(strip, height=36, bg=c["PANEL"], highlightthickness=0, borderwidth=0)
        self.canvas.pack(fill="x", pady=(6, 0))
        self.tab_row = tk.Frame(self.canvas, bg=c["PANEL"])
        self.canvas.create_window(0, 0, window=self.tab_row, anchor="nw")
        self.tab_row.bind("<Configure>", lambda e: self._update_scroll())
        self.canvas.bind("<Configure>", lambda e: self._update_scroll())
        self.bar = ttk.Scrollbar(strip, orient="horizontal", style="Side.Horizontal.TScrollbar",
                                 command=self.canvas.xview)
        self.canvas.configure(xscrollcommand=self.bar.set)
        for widget in (self.canvas, self.tab_row):
            widget.bind("<Shift-MouseWheel>", self._wheel)
            widget.bind("<MouseWheel>", self._wheel)
        tk.Frame(inner, bg=c["TRACK_BG"], height=1).pack(fill="x")
        self.body = ttk.Frame(inner, padding=(14, 12, 14, 12))
        self.body.pack(fill="both", expand=True)

        root.bind("<Configure>", self._root_moved, add="+")

    def _fill_tabs(self):
        if self.frame is None:
            return
        c = self._colors()
        for tab, _label, _line in self._tabs.values():
            tab.destroy()
        self._tabs.clear()
        for pid, host in self.hosts.items():
            tab = tk.Frame(self.tab_row, bg=c["PANEL"], cursor="hand2")
            tab.pack(side="left", padx=(0, 18))
            label = tk.Label(tab, text=host.name, bg=c["PANEL"], fg=c["MUTED"], font=("Segoe UI", 10, "bold"),
                             padx=2, pady=4)
            label.pack()
            line = tk.Frame(tab, height=2, bg=c["PANEL"])
            line.pack(fill="x")
            for widget in (tab, label, line):
                widget.bind("<Button-1>", lambda e, p=pid: self.show(p))
                widget.bind("<Button-3>", lambda e, p=pid: self._tab_menu(e, p))
                widget.bind("<Shift-MouseWheel>", self._wheel)
                widget.bind("<MouseWheel>", self._wheel)
            self._tabs[pid] = (tab, label, line)
        self._mark_tabs()
        self.counts_changed()

    def _mark_tabs(self):
        c = self._colors()
        for pid, (_tab, label, line) in self._tabs.items():
            on = pid == self.current
            label.configure(fg=c["FG"] if on else c["MUTED"])
            line.configure(bg=c["ACCENT"] if on else c["PANEL"])

    def _show_tool(self):
        """Show the current tool in the panel; make it the first time."""
        for pid, host in self.hosts.items():
            if pid != self.current and not host.outside and host.shell is not None and host.shell.winfo_manager():
                host.shell.pack_forget()
                host.call("hidden")
        host = self.hosts.get(self.current)
        if host is None or self.frame is None or not self._make(host):
            return
        if not host.shell.winfo_manager():
            host.shell.pack(in_=self.body, fill="both", expand=True)
        host.shell.lift()               # (the panel may have come on top of it)
        self.menu.lift()
        self._mark_tabs()
        self._see_tab(self.current)
        host.call("shown")

    # ------------------------------------------------------------ the row of tabs
    def _update_scroll(self):
        """A scroll bar under the tabs only when they don't fit."""
        if self.frame is None:
            return
        self.canvas.configure(scrollregion=(0, 0, self.tab_row.winfo_reqwidth(), 36))
        fits = self.tab_row.winfo_reqwidth() <= self.canvas.winfo_width()
        if fits and self.bar.winfo_manager():
            self.bar.pack_forget()
            self.canvas.xview_moveto(0)
        elif not fits and not self.bar.winfo_manager():
            self.bar.pack(fill="x", pady=(0, 2))

    def _wheel(self, event):
        if self.tab_row.winfo_reqwidth() > self.canvas.winfo_width():
            self.canvas.xview_scroll(-1 if event.delta > 0 else 1, "units")
        return "break"

    def _make(self, host):
        """Make the tool, the first time it's shown. False if that went wrong."""
        if host.frame is not None and not host.frame.winfo_exists():     # the plugin took it away itself
            host.frame = host.made = None
        if host.shell is None:
            host.shell = ToolShell(self.app.root, bg=self._colors()["BG"])
            for event in ("<Map>", "<Unmap>"):      # (its own window is minimised, or comes back)
                host.shell.bind(event, lambda e, h=host: e.widget is h.shell and h.outside
                                and h.call("shown" if h.shown else "hidden"))
            host.shell.bind("<Configure>", lambda e, h=host: e.widget is h.shell and self._window_moved(h))
        if host.frame is None:
            host.frame = ttk.Frame(host.shell)
            host.frame.pack(side="bottom", fill="both", expand=True)
            host.made = self.app.plugins.guard(host.info, host._build, host)
        return self.hosts.get(host.pid) is host         # (else its plugin stopped after an error)

    # ------------------------------------------------------------ windows of their own
    def in_window(self, pid):
        """Does the user want this tool in its own window?"""
        return bool(self.windows.get(pid, {}).get("window"))

    def _inside_ones(self):
        return [pid for pid in self.hosts if not self.in_window(pid)]

    def load_windows(self, saved):
        self.windows = {}
        for pid, window in saved.items() if isinstance(saved, dict) else ():
            if isinstance(window, dict):
                at = window.get("at")
                self.windows[pid] = {"window": window.get("window") is True, "open": window.get("open") is True,
                                     "at": at if isinstance(at, str) and re.fullmatch(r"\d+x\d+\+-?\d+\+-?\d+", at) else ""}

    def windows_back(self, open_them=True):
        """The player has started: open the windows again that were open the last time."""
        if not open_them:
            for window in self.windows.values():
                window["open"] = False
        self._starting = False
        self._open_windows()

    def _open_windows(self):
        for pid, host in list(self.hosts.items()):
            if self.in_window(pid) and self.windows[pid]["open"] and not host.outside:
                self.open_window(pid, focus=False)

    def to_window(self, pid):
        """Move a tool out of the panel, into its own window."""
        host = self.hosts.get(pid)
        if host is None:
            return
        if self.is_open and self.current == pid:
            self.windows.setdefault(pid, {}).setdefault("at", "")
            if not self.windows[pid]["at"]:     # the first time: as large as it was here, a bit away from the panel
                self.windows[pid]["at"] = "{}x{}+{}+{}".format(
                    self.frame.winfo_width(), max(440, self.frame.winfo_height()), self.frame.winfo_rootx() - 40,
                    self.frame.winfo_rooty() + 30)
        self.windows[pid] = {"at": "", **self.windows.get(pid, {}), "window": True, "open": True}
        if pid == self.current:
            self.close()
            self.current = next(iter(self._inside_ones()), None)
        if host.shell is not None and host.shell.winfo_manager() == "pack":
            host.shell.pack_forget()
        self.open_window(pid)
        self._fill_tabs()
        self.app._save_state()

    def to_panel(self, pid):
        """And back."""
        host = self.hosts.get(pid)
        if host is None:
            return
        self.windows[pid] = {**self.windows.get(pid, {"at": ""}), "window": False, "open": False}
        if host.outside:
            host.outside = False
            if host.drop is not None:
                host.drop.close()
                host.drop = None
            host.bar.destroy()
            host.bar = None
            self.app.root.tk.call("wm", "forget", host.shell)
        self._fill_tabs()
        self.app._save_state()
        self.show(pid)

    def open_window(self, pid, focus=True):
        """Show the window of a tool that has its own."""
        host = self.hosts.get(pid)
        if host is None or not self._make(host):
            return
        shell = host.shell
        if not host.outside:
            host.outside = True
            c = self._colors()
            host.bar = bar = tk.Frame(shell, bg=c["PANEL"])
            bar.pack(side="top", fill="x", before=host.frame)
            ttk.Button(bar, text="Back in the player", style="Side.TButton", takefocus=0, cursor="hand2",
                       command=lambda: self.to_panel(pid)).pack(side="right", padx=6, pady=3)
            shell.configure(bg=c["BG"])
            host.frame.pack_configure(padx=14, pady=12)
            self.app.root.tk.call("wm", "manage", shell)
            shell.wm_title(host.name)
            shell.wm_minsize(*SMALLEST)
            shell.wm_geometry(self._on_a_screen(self.windows[pid].get("at", "")))
            shell.wm_protocol("WM_DELETE_WINDOW", lambda: self.close_window(pid))
            self.dark_bars([shell])
            self._take_drops(host)
            self.counts_changed()
        self.windows[pid]["open"] = True
        if shell.wm_state() not in ("normal", "zoomed"):
            shell.wm_deiconify()
        if focus:
            shell.lift()
            shell.focus_force()

    def close_window(self, pid):
        """Its ✕: the tool stays made, and goes on with what it does. It opens again from the Tools button."""
        host = self.hosts[pid]
        self._window_moved(host)
        self.windows[pid]["open"] = False
        host.shell.wm_withdraw()
        self.app._save_state()

    def _window_moved(self, host):
        window = self.windows.get(host.pid)
        if host.outside and window is not None and host.shell.wm_state() == "normal":
            window["at"] = host.shell.wm_geometry()

    def _on_a_screen(self, at):
        """That place, or the nearest one where the window can be seen: a screen may be gone."""
        width, height, x, y = map(int, re.findall(r"-?\d+", at.replace("+-", "+ -"))) if at else (
            760, 560, self.app.root.winfo_rootx() + 80, self.app.root.winfo_rooty() + 60)
        if sys.platform == "win32":
            from .mini import work_area
            left, top, right, bottom = work_area(x + width // 2, y + 20)
            width, height = min(width, right - left), min(height, bottom - top)
            x, y = max(left, min(x, right - width)), max(top, min(y, bottom - height))
        return f"{width}x{height}+{x}+{y}"

    def dark_bars(self, shells=None):
        """Their title bars, dark or light like the theme."""
        dark = THEMES.get(self.app.theme_var.get(), {"dark": True})["dark"]
        for shell in [h.shell for h in self.hosts.values() if h.outside] if shells is None else shells:
            set_title_bar(shell, dark)

    def _take_drops(self, host):
        """Files from Explorer on its window, if the tool does something with them."""
        if sys.platform != "win32" or not callable(getattr(host.made, "drop_files", None)):
            return
        from ..control.filedrop import FileDrop
        try:
            host.shell.update_idletasks()
            host.drop = FileDrop(host.shell.winfo_id(), self.app._can_drop)
        except OSError as exc:
            print(f"Files can't be dropped on {host.name}: {exc}", file=sys.stderr)
            return
        drop = host.drop

        def look():
            if host.drop is not drop:       # (it's back in the panel, or gone)
                return
            while not drop.events.empty():
                event = drop.events.get()
                if event[0] == "drop" and not asking(host.shell):
                    host.call("drop_files", event[1])
            self.app.root.after(100, look)
        look()

    def _tab_menu(self, event, pid):
        menu = tk.Menu(self.app.root, tearoff=False)
        if self.in_window(pid):
            menu.add_command(label="Open its window", command=lambda: self.open_window(pid))
            menu.add_command(label="Back in the player", command=lambda: self.to_panel(pid))
        else:
            menu.add_command(label="Open in its own window", command=lambda: self.to_window(pid))
        menu.tk_popup(event.x_root, event.y_root)

    def _tip(self, button, text):
        """A few words under a button while the mouse is on it."""
        tip = tk.Label(self.app.root, text=text, font=("Segoe UI", 9), padx=8, pady=3)

        def show(event):
            c = self._colors()
            tip.configure(bg=c["TRACK_BG"], fg=c["FG"])
            root = self.app.root
            tip.place(x=button.winfo_rootx() - root.winfo_rootx() + button.winfo_width(),
                      y=button.winfo_rooty() - root.winfo_rooty() + button.winfo_height() + 4, anchor="ne")
            tip.lift()
        button.bind("<Enter>", show, add="+")
        for event in ("<Leave>", "<ButtonPress-1>", "<Unmap>"):
            button.bind(event, lambda e: tip.winfo_exists() and tip.place_forget(), add="+")
        button.bind("<Destroy>", lambda e: tip.destroy(), add="+")

    def _see_tab(self, pid):
        if pid not in self._tabs or self.tab_row.winfo_reqwidth() <= self.canvas.winfo_width():
            return
        self.frame.update_idletasks()
        tab, total = self._tabs[pid][0], max(1, self.tab_row.winfo_reqwidth())
        first, last = self.canvas.xview()
        left, right = tab.winfo_x() / total, (tab.winfo_x() + tab.winfo_width()) / total
        if left < first:
            self.canvas.xview_moveto(left)
        elif right > last:
            self.canvas.xview_moveto(max(0.0, right - (last - first)))

    # ------------------------------------------------------------ where it is
    def _area(self):
        """(left, top, right, bottom) in the window that the panel may cover: below the row with the Settings
        button, above the player (when that's below everything), and not over the sidebar."""
        root, parts = self.app.root, self.app.arranger.parts
        root.update_idletasks()
        rx, ry = root.winfo_rootx(), root.winfo_rooty()
        head, body = parts["head"], parts["body"]
        top = head.winfo_rooty() - ry + head.winfo_height() + 4
        bottom = body.winfo_rooty() - ry + body.winfo_height() - MARGIN
        main = parts["main"]
        left = main.winfo_rootx() - rx if main.winfo_ismapped() else 0
        return left, top, root.winfo_width() - MARGIN, bottom

    def _standard_width(self, room):
        return max(MIN_WIDTH, min(860, int(room * 0.8)))

    def _place(self):
        if not self.is_open or self.frame is None:
            return
        left, top, right, bottom = self._area()
        room = right - left
        width = self.width or self._standard_width(room)
        width = max(min(MIN_WIDTH, room), min(width, room))
        self.frame.place(x=right - width, y=top, width=width, height=max(120, bottom - top))
        self.frame.lift()
        host = self.hosts.get(self.current)
        if host is not None and host.shell is not None and not host.outside:
            host.shell.lift()
        self.menu.lift()

    def _root_moved(self, event):
        if event.widget is self.app.root and self.is_open:
            self._place()

    def _grip_press(self, event):
        self._drag = (event.x_root, self.frame.winfo_width())

    def _grip_move(self, event):
        if self._drag is None:
            return
        x, width = self._drag
        left, _top, right, _bottom = self._area()
        self.width = max(min(MIN_WIDTH, right - left), min(right - left, width + x - event.x_root))
        self._place()

    def _grip_release(self, event):
        if self._drag is not None:
            self._drag = None
            self.app._save_state()

    # ------------------------------------------------------------ closing by itself
    def _inside(self, widget):
        places = [str(self.frame), *([str(self.menu.frame)] if self.menu.is_open else [])] + [str(h.shell) for h in self.hosts.values() if h.shell is not None]
        return isinstance(widget, tk.Misc) and any(str(widget) == p or str(widget).startswith(p + ".") for p in places)

    def _click_anywhere(self, event):
        """A click outside the menu closes it, and a click in the window outside the panel closes that. (Clicks in other windows, such as a dialog of a
        tool, or in menus, don't.)"""
        widget = event.widget
        if self.menu.is_open and widget is not self.app.arranger.parts.get("tools") and not str(widget).startswith(str(self.menu.frame)):
            self.menu.close()
        if not self.is_open or not isinstance(widget, tk.Misc):
            return
        try:
            if widget.winfo_toplevel() is not self.app.root:
                return
        except (tk.TclError, KeyError):
            return
        if self._inside(widget) or widget is self.app.arranger.parts.get("tools"):
            return
        self.close()

    def _escape(self, event):
        if self.menu.is_open:
            self.menu.close()
            return
        if not self.is_open or not isinstance(event.widget, tk.Misc):
            return
        try:
            if event.widget.winfo_toplevel() is self.app.root:
                self.close()
        except (tk.TclError, KeyError):
            pass
