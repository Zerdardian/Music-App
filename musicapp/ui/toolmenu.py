"""The menu of the Tools button: every tool of the plugins, with its number. A click on one opens it, in the player or in its own window if it
has that; the button next to it moves it out of the player, or back in (see tools.py)."""

import tkinter as tk

OUT, BACK, ICONS = "\uE8A7", "\uE72B", ("Segoe MDL2 Assets", 10)
WIDTH = 250


class ToolMenu:
    def __init__(self, panel):
        self.panel, self.app = panel, panel.app
        self.frame = None
        self.rows = {}          # id of the tool -> (its row, [its parts])
        self.at = None          # the one that's lit up

    @property
    def is_open(self):
        return self.frame is not None

    def toggle(self):
        if self.is_open:
            self.close()
        else:
            self.open()

    def open(self):
        self.close()
        c, root = self.panel._colors(), self.app.root
        self.frame = tk.Frame(root, bg=c["PANEL"], highlightthickness=1, highlightbackground=c["TRACK_BG"], takefocus=1, pady=5)
        for pid, host in self.panel.hosts.items():
            self._row(pid, host)
        self._report_row(c)
        for key, does in (("<Down>", lambda e: self._step(1)), ("<Up>", lambda e: self._step(-1)), ("<Return>", lambda e: self._choose()),
                          ("<space>", lambda e: self._choose()), ("<Right>", lambda e: self._choose(move=True))):
            self.frame.bind(key, does)
        self._place()
        self.frame.focus_set()
        self.panel._mark_button()

    def close(self):
        if self.frame is not None:
            self.frame.destroy()
            self.frame, self.at = None, None
            self.rows.clear()
            self.panel._mark_button()

    def refresh(self):
        """Another number, or other tools."""
        if self.is_open:
            at = self.at
            self.open()
            if at in self.rows:
                self._light(at)

    def lift(self):
        """(It stays on top of the panel.)"""
        if self.is_open:
            self.frame.lift()

    def _place(self):
        """Under the button, as far to the right as it fits."""
        root, button = self.app.root, self.app.arranger.parts["tools"]
        root.update_idletasks()
        x = button.winfo_rootx() - root.winfo_rootx() + button.winfo_width() - WIDTH
        y = button.winfo_rooty() - root.winfo_rooty() + button.winfo_height() + 4
        high = self.frame.winfo_reqheight()
        self.frame.place(x=max(4, min(x, root.winfo_width() - WIDTH - 4)), y=max(4, min(y, root.winfo_height() - high - 4)), width=WIDTH)
        self.frame.lift()

    def _row(self, pid, host):
        c, outside = self.panel._colors(), self.panel.in_window(pid)
        row = tk.Frame(self.frame, bg=c["PANEL"], cursor="hand2")
        row.pack(fill="x", padx=5)
        move = tk.Label(row, text=BACK if outside else OUT, font=ICONS, bg=c["PANEL"], fg=c["ACCENT"] if outside else c["MUTED"], padx=11, pady=8)
        move.pack(side="right", fill="y")
        self.panel._tip(move, "Back in the player" if outside else "In its own window")
        count = tk.Label(row, text=str(host.count) if host.count else "", font=("Segoe UI", 10, "bold"), bg=c["PANEL"], fg=c["ACCENT"])
        count.pack(side="right", padx=(6, 4))
        name = tk.Label(row, text=host.name, font=("Segoe UI", 10), bg=c["PANEL"], fg=c["FG"], anchor="w", padx=11, pady=7)
        name.pack(side="left", fill="x", expand=True)
        for part in (row, count, name):
            part.bind("<ButtonRelease-1>", lambda e: self._choose(pid))
        move.bind("<ButtonRelease-1>", lambda e: self._choose(pid, move=True))
        row.bind("<Enter>", lambda e: self._light(pid))
        self.rows[pid] = row, (row, move, count, name)

    def _report_row(self, c):
        """At the bottom: Report a problem… (ui/report.py)."""
        if self.panel.hosts:
            tk.Frame(self.frame, bg=c["TRACK_BG"], height=1).pack(fill="x", padx=10, pady=4)
        row = tk.Label(self.frame, text="Report a problem…", font=("Segoe UI", 10), bg=c["PANEL"], fg=c["MUTED"], anchor="w",
                       padx=16, pady=7, cursor="hand2")
        row.pack(fill="x", padx=5)
        row.bind("<Enter>", lambda e: row.configure(bg=c["TRACK_BG"], fg=c["FG"]))
        row.bind("<Leave>", lambda e: row.configure(bg=c["PANEL"], fg=c["MUTED"]))
        row.bind("<ButtonRelease-1>", lambda e: (self.close(), self.app.open_report()))
        self.report_row = row

    def _light(self, pid):
        c = self.panel._colors()
        for one, (_row, parts) in self.rows.items():
            for part in parts:
                part.configure(bg=c["TRACK_BG" if one == pid else "PANEL"])
        self.at = pid

    def _step(self, by):
        ids = list(self.rows)
        if ids:
            self._light(ids[(ids.index(self.at) + by) % len(ids)] if self.at in ids else ids[0 if by > 0 else -1])
        return "break"

    def _choose(self, pid=None, move=False):
        """Open it, or move it to the other place and open it there."""
        pid = pid or self.at
        if pid not in self.panel.hosts:
            return "break"
        outside = self.panel.in_window(pid)
        self.close()
        if not move:
            self.panel.show(pid)
        elif outside:
            self.panel.to_panel(pid)
        else:
            self.panel.to_window(pid)
        return "break"
