"""The Tools panel: the button next to Settings opens it on top of the window, with a tab for each tool of a
plugin (see PluginAPI.add_tool). Nothing underneath moves. A click outside it, Esc or ✕ closes it again.

The tools stay made while the panel is closed, so what you found or typed is still there when it opens
again. They're taken away when their plugin is turned off."""

import tkinter as tk
from tkinter import ttk

ICON = "⚒"
MARGIN = 12             # between the panel and the edges of the window
MIN_WIDTH = 520


class ToolHost:
    """What a plugin gets to make its tool with, see PluginAPI.add_tool()."""

    def __init__(self, panel, info, name, build):
        self._panel, self.info, self.name, self._build = panel, info, name, build
        self.frame = None       # made the first time the tool is shown
        self.made = None        # what the plugin's build() returned
        self.count = 0

    def show(self):
        """Open the panel on this tool."""
        self._panel.show(self.info.id)

    def set_count(self, n):
        """A number next to the tool's name and on the Tools button, such as running downloads. 0: none."""
        n = max(0, int(n or 0))
        if n != self.count:
            self.count = n
            self._panel.counts_changed()

    @property
    def shown(self):
        """Is the panel open on this tool?"""
        return self._panel.is_open and self._panel.current == self.info.id

    def call(self, name, *args):
        method = getattr(self.made, name, None)
        if callable(method) and self.info.running:
            self.info.api._manager.guard(self.info, method, *args)

    def destroy(self):
        self.call("closed")
        if self.frame is not None:
            self.frame.destroy()
            self.frame = None


class ToolsPanel:
    def __init__(self, app):
        self.app = app
        self.hosts = {}         # plugin id -> ToolHost, in the order of the tabs
        self.current = None     # the plugin id of the tool that's shown (or was, last time)
        self.is_open = False
        self.width = 0          # chosen by dragging the left edge; 0: the standard width
        self.frame = None
        self._tabs = {}         # plugin id -> (tab frame, label, line)
        self._drag = None

    # ------------------------------------------------------------ the tools
    def plugins_changed(self):
        """Plugins were turned on or off: the tabs, and the button next to Settings."""
        wanted = {info.id: (info, name, build) for info, name, build in self.app.plugins.tools()}
        for pid in [p for p in self.hosts if p not in wanted or self.hosts[p].info is not wanted[p][0]
                    or self.hosts[p]._build is not wanted[p][2]]:
            self.hosts.pop(pid).destroy()
        for pid, (info, name, build) in wanted.items():
            if pid not in self.hosts:
                self.hosts[pid] = ToolHost(self, info, name, build)
            else:
                self.hosts[pid].name = name
        if self.current not in self.hosts:
            self.current = next(iter(self.hosts), None)
        if not self.hosts:
            self.close()
        elif self.is_open:
            self._show_tool()
        self._fill_tabs()
        self.counts_changed()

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
                self._tabs[pid][1].configure(text=f"{host.name}  {host.count}" if host.count else host.name)
        self._update_scroll()

    # ------------------------------------------------------------ opening and closing
    def toggle(self):
        if self.is_open:
            self.close()
        else:
            self.show()

    def show(self, pid=None):
        """Open the panel, on this plugin's tool or else the one shown last time."""
        if not self.hosts:
            return
        if pid in self.hosts:
            self.current = pid
        if self.current not in self.hosts:
            self.current = next(iter(self.hosts))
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
            button.state(["pressed"] if self.is_open else ["!pressed"])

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
        close.pack(side="right", padx=(4, 6), pady=6, anchor="n")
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
        root.bind_all("<ButtonPress-1>", self._click_anywhere, add="+")
        root.bind_all("<Escape>", self._escape, add="+")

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
            if pid != self.current and host.frame is not None and host.frame.winfo_exists() and host.frame.winfo_manager():
                host.frame.pack_forget()
                host.call("hidden")
        host = self.hosts.get(self.current)
        if host is None or self.frame is None:
            return
        if host.frame is not None and not host.frame.winfo_exists():     # the plugin took it away itself
            host.frame = host.made = None
        if host.frame is None:
            host.frame = ttk.Frame(self.body)
            host.made = self.app.plugins.guard(host.info, host._build, host)
            if self.hosts.get(host.info.id) is not host:        # (its plugin stopped after an error)
                return
        if not host.frame.winfo_manager():
            host.frame.pack(fill="both", expand=True)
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
        return isinstance(widget, tk.Misc) and str(widget).startswith(str(self.frame))

    def _click_anywhere(self, event):
        """A click in the window outside the panel closes it. (Clicks in other windows, such as a dialog of a
        tool, or in menus, don't.)"""
        widget = event.widget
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
        if not self.is_open or not isinstance(event.widget, tk.Misc):
            return
        try:
            if event.widget.winfo_toplevel() is self.app.root:
                self.close()
        except (tk.TclError, KeyError):
            pass
