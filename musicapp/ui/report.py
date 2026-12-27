"""Report a problem (see core/report.py): what happened, about when, what it's about, and a zip on the desktop with the logs,
versions and settings (never anything secret). Nothing is sent: the user sends it, on GitHub or to whoever made the plugin.

Opened from Settings › About, the Tools menu, a plugin's own page in Settings (then it's about that plugin), and once
after a crash at the next start (AfterCrash)."""

import os
import subprocess
import threading
import time
import tkinter as tk
import webbrowser
from tkinter import ttk

from ..core import report as R
from . import fonts
from .modal import wait_over

PLAYER = "The player"
WIDTH = 560


def _when_text(when):
    """"Today, around 19:40" for a time; the choices for About when."""
    if not when:
        return "Just now"
    day = time.strftime("%Y-%m-%d", time.localtime(when))
    today = time.strftime("%Y-%m-%d")
    yesterday = time.strftime("%Y-%m-%d", time.localtime(time.time() - 86400))
    name = "Today" if day == today else "Yesterday" if day == yesterday else time.strftime("%d %b", time.localtime(when))
    return f"{name}, around {time.strftime('%H:%M', time.localtime(when))}"


class ReportWindow:
    def __init__(self, app, about=None, when=None):
        self.app = app
        c = self.colors = app._palette
        self.path = None                # the zip, once it's saved
        self._inside = None
        win = self.win = tk.Toplevel(app.root, bg=c["BG"])
        win.withdraw()
        win.title("Report a problem")
        win.resizable(False, False)
        win.transient(app.root)
        win.bind("<Escape>", lambda e: self.close())
        win.protocol("WM_DELETE_WINDOW", self.close)
        self.page = ttk.Frame(win, padding=(24, 18, 24, 18))
        self.page.pack(fill="both", expand=True)
        self._form(about, when)
        win.update_idletasks()
        root = app.root
        win.geometry(f"+{max(0, root.winfo_rootx() + (root.winfo_width() - win.winfo_reqwidth()) // 2)}"
                     f"+{max(0, root.winfo_rooty() + max(0, root.winfo_height() - win.winfo_reqheight()) // 4)}")
        win.deiconify()
        self.text.focus_set()

    # ------------------------------------------------------------ the form
    def _plugins(self):
        """[(id, name, version, on, author)] of every plugin that's there."""
        return [(info.id, info.name, info.version, info.running, info.author) for info in self.app.plugins.plugins.values()]

    def _form(self, about, when):
        page, c = self.page, self.colors
        ttk.Label(page, text="Report a problem", font=("Segoe UI Semibold", 14)).pack(anchor="w")
        ttk.Label(page, text="Makes one zip you can send with your report. Nothing is sent by itself.",
                  style="Muted.TLabel").pack(anchor="w", pady=(2, 12))
        ttk.Label(page, text="What happened?", font=fonts.LIST_BOLD).pack(anchor="w")
        self.text = tk.Text(page, width=60, height=4, wrap="word", bg=c["PANEL"], fg=c["FG"], insertbackground=c["FG"],
                            relief="flat", highlightthickness=1, highlightbackground=c["TRACK_BG"], font=fonts.LIST,
                            padx=8, pady=6)
        self.text.pack(fill="x", pady=(4, 10))
        row = ttk.Frame(page)
        row.pack(fill="x")
        left, right = ttk.Frame(row), ttk.Frame(row)
        left.pack(side="left", fill="x", expand=True)
        right.pack(side="left", fill="x", expand=True, padx=(16, 0))
        ttk.Label(left, text="About when", font=fonts.LIST_BOLD).pack(anchor="w")
        choices = [_when_text(when)] if when else []
        choices += [c for c in ("Just now", _when_text(time.time() - 3600), "Earlier today", "Yesterday", "Earlier")
                    if c not in choices]
        self.when = tk.StringVar(self.win, choices[0])
        ttk.Combobox(left, textvariable=self.when, values=choices, width=24).pack(anchor="w", pady=(4, 0))
        ttk.Label(right, text="It's about", font=fonts.LIST_BOLD).pack(anchor="w")
        names = [PLAYER] + sorted((p[1] for p in self._plugins()), key=str.casefold)
        info = self.app.plugins.plugins.get(about) if about else None
        self.about = tk.StringVar(self.win, info.name if info is not None else PLAYER)
        line = ttk.Frame(right)
        line.pack(anchor="w", pady=(4, 0))
        ttk.Combobox(line, textvariable=self.about, values=names, state="readonly", width=22).pack(side="left")
        ttk.Label(line, text="(the player or a plugin)", style="Muted.TLabel", font=fonts.SMALL).pack(side="left", padx=8)

        ttk.Label(page, text="In the zip", font=fonts.LIST_BOLD).pack(anchor="w", pady=(16, 4))
        days = ttk.Frame(page)
        days.pack(anchor="w")
        ttk.Label(days, text="✓", style="Accent.TLabel").pack(side="left", padx=(0, 8))
        ttk.Label(days, text="The logs of the last").pack(side="left")
        self.days = tk.IntVar(self.win, self.app.report_choices.days)
        ttk.Spinbox(days, from_=1, to=R.MOST_DAYS, textvariable=self.days, width=3, state="readonly").pack(side="left", padx=5)
        ttk.Label(days, text="days (player and plugins)").pack(side="left")
        for line in ("Versions: player, plugins, Windows", "Which plugins are on, and their settings"):
            one = ttk.Frame(page)
            one.pack(anchor="w", pady=(4, 0))
            ttk.Label(one, text="✓", style="Accent.TLabel").pack(side="left", padx=(0, 8))
            ttk.Label(one, text=line).pack(side="left")
        ttk.Label(page, text="Sensitive data, such as logins, keys, webhook links and the Riot key, is never included in these reports.", style="Muted.TLabel",
                  font=fonts.SMALL).pack(anchor="w", padx=(22, 0), pady=(2, 0))
        self.songs = tk.BooleanVar(self.win, False)
        ttk.Checkbutton(page, text="Song names in the logs", variable=self.songs,
                        command=self._songs_ticked).pack(anchor="w", pady=(10, 0))
        self.songs_note = ttk.Label(page, text="", style="Muted.TLabel", font=fonts.SMALL)
        self.songs_note.pack(anchor="w", padx=(22, 0))
        self._songs_ticked()
        buttons = ttk.Frame(page)
        buttons.pack(fill="x", pady=(18, 0))
        ttk.Button(buttons, text="Look inside…", command=self.look_inside).pack(side="left")
        self.save_btn = ttk.Button(buttons, text="Save the zip", style="Accent.TButton", command=self.save)
        self.save_btn.pack(side="right")
        ttk.Button(buttons, text="Cancel", command=self.close).pack(side="right", padx=8)

    def _songs_ticked(self):
        self.songs_note.configure(text="On: titles and file names stay in the logs." if self.songs.get()
                                  else "Off: they show as “a song”.")

    def _about_id(self):
        name = self.about.get()
        return next((p[0] for p in self._plugins() if p[1] == name), None)

    def _asked(self):
        """What the zip is made from, read here (the window and the library belong to this thread): a function that
        makes the files from it, for another thread."""
        from .. import __version__
        data_dir, text, when, about = self.app.data_dir, self.text.get("1.0", "end"), self.when.get(), self.about.get()
        days, plugins = int(self.days.get()), self._plugins()
        tags = None if self.songs.get() else list(self.app.meta.values())       # (a copy: the library can change meanwhile)

        def files():
            songs = None if tags is None else R.SongNames(tags)
            return R.contents(data_dir, text, when, about, days, __version__, plugins, songs)
        return files

    def _files(self):
        """What goes in the zip (takes a moment: run it on another thread, see _in_background)."""
        return self._asked()()

    def _in_background(self, then, busy_text):
        """The files on another thread, then then(files) here."""
        self.save_btn.state(["disabled"])
        self.save_btn.configure(text=busy_text)
        out = {}
        make = self._asked()

        def work():
            try:
                out.update(files=make())
            except Exception as exc:          # (said in the window instead of nothing happening)
                out.update(problem=exc)
        worker = threading.Thread(target=work, daemon=True)
        worker.start()

        def wait():
            if not self.win.winfo_exists():         # (closed meanwhile)
                return
            if worker.is_alive():
                self.win.after(100, wait)
                return
            self.save_btn.state(["!disabled"])
            self.save_btn.configure(text="Save the zip")
            if "files" in out:
                then(out["files"])
            elif "problem" in out:
                self.app._flash(f"The zip couldn't be made: {out['problem']}")
        wait()

    # ------------------------------------------------------------ buttons
    def look_inside(self):
        self._in_background(lambda files: LookInside(self, files), "Looking…")

    def save(self):
        self.app.report_choices.days = int(self.days.get())
        self.app.report_choices.save()

        def done(files):
            try:
                self.path = R.save(files, R.desktop())
            except OSError as exc:
                self.app._flash(f"The zip couldn't be saved: {exc.strerror or exc}")
                return
            self._saved(files)
        self._in_background(done, "Saving…")

    def _saved(self, files):
        self._typed = (self.text.get("1.0", "end"), self.when.get(), self.about.get(), R.versions(self._version(), None),
                       self._about_id())
        for child in self.page.winfo_children():
            child.destroy()
        page = self.page
        ttk.Label(page, text="✓ Saved on your desktop", style="Accent.TLabel", font=("Segoe UI Semibold", 13)).pack(anchor="w")
        size = os.path.getsize(self.path)
        ttk.Label(page, text=f"{os.path.basename(self.path)} · {max(1, round(size / 1024))} KB").pack(anchor="w", pady=(4, 10))
        ttk.Label(page, text="Now send it: on GitHub (you add the zip yourself), or to whoever made the plugin.",
                  wraplength=WIDTH).pack(anchor="w")
        buttons = ttk.Frame(page)
        buttons.pack(fill="x", pady=(14, 4))
        ttk.Button(buttons, text="Show in Explorer", command=self.show_in_explorer).pack(side="left")
        ttk.Button(buttons, text="Report on GitHub ↗", style="Accent.TButton", command=self.on_github).pack(side="left", padx=8)
        ttk.Button(buttons, text="Close", command=self.close).pack(side="right")
        ttk.Label(page, text="GitHub opens with what you typed already filled in.", style="Muted.TLabel",
                  font=fonts.SMALL).pack(anchor="w")

    def _version(self):
        from .. import __version__
        return __version__

    def show_in_explorer(self):
        subprocess.Popen(["explorer", "/select,", os.path.normpath(self.path)])

    def github_link(self):
        text, when, about, version_lines, pid = self._typed
        info = self.app.plugins.plugins.get(pid) if pid else None
        repository = None
        if info is not None:
            version_lines = version_lines + [f"{info.name} {info.version}"]
            repository = info.repository if info.repository.startswith("https://github.com/") else None
        return R.github_link(text, when, about, version_lines, repository)

    def on_github(self):
        webbrowser.open(self.github_link())

    def close(self):
        if self._inside is not None:
            try:
                self._inside.win.destroy()
            except tk.TclError:
                pass
        self.app.report_window = None
        self.win.destroy()

    def lift(self, about=None):
        if about and self.path is None:
            info = self.app.plugins.plugins.get(about)
            if info is not None:
                self.about.set(info.name)
        self.win.deiconify()
        self.win.lift()
        self.win.focus_set()


class LookInside:
    """What's in the zip: click a file to read it before saving."""

    def __init__(self, window, files):
        self.window, self.files = window, files
        c = window.colors
        if window._inside is not None:
            try:
                window._inside.win.destroy()
            except tk.TclError:
                pass
        window._inside = self
        win = self.win = tk.Toplevel(window.win, bg=c["BG"])
        win.title("What's in the zip")
        win.geometry("820x520")
        win.transient(window.win)
        win.bind("<Escape>", lambda e: win.destroy())
        left = tk.Frame(win, bg=c["BG"], padx=14, pady=12)
        left.pack(side="left", fill="y")
        self.rows = {}
        groups = {}
        for name in files:
            folder = name.rpartition("/")[0]
            groups.setdefault(folder, []).append(name)
        for folder, names in groups.items():
            if folder:
                # (no 📁 📄 here: Windows looks for a font for each emoji, which stops the window for a moment per line)
                tk.Label(left, text=f"{folder}/", bg=c["BG"], fg=c["FG"], font=fonts.LIST_BOLD, anchor="w").pack(fill="x", pady=(6, 0))
            for name in names:
                about = R.describe(name)
                label = tk.Label(left, text=("    " if folder else "") + f"{name.rpartition('/')[2]}" + (f" — {about}" if about else ""),
                                 bg=c["BG"], fg=c["FG"], font=fonts.LIST, anchor="w", cursor="hand2", padx=4)
                label.pack(fill="x")
                label.bind("<Button-1>", lambda e, n=name: self.show(n))
                self.rows[name] = label
        tk.Label(left, text="Click a file to read it before you save.", bg=c["BG"], fg=c["MUTED"],
                 font=fonts.SMALL).pack(anchor="w", pady=(12, 0))
        right = tk.Frame(win, bg=c["BG"], padx=(0), pady=12)
        right.pack(side="left", fill="both", expand=True, padx=(0, 12))
        self.view = tk.Text(right, wrap="none", bg=c["PANEL"], fg=c["FG"], relief="flat", font=("Consolas", 9), padx=8, pady=6)
        scroll = ttk.Scrollbar(right, orient="vertical", command=self.view.yview)
        self.view.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.view.pack(fill="both", expand=True)
        self.show(next(iter(files)))

    def show(self, name):
        c = self.window.colors
        for one, label in self.rows.items():
            label.configure(bg=c["TRACK_BG"] if one == name else c["BG"])
        self.view.configure(state="normal")
        self.view.delete("1.0", "end")
        self.view.insert("1.0", self.files[name])
        self.view.configure(state="disabled")
        self.shown = name


class AfterCrash:
    """Once at the next start: the player closed unexpectedly. Report it…, Not now, or Never ask."""

    def __init__(self, app, when):
        self.app, self.when = app, when
        c = app._palette
        win = self.win = tk.Toplevel(app.root, bg=c["BG"])
        win.withdraw()
        win.title("Music Player")
        win.resizable(False, False)
        win.transient(app.root)
        win.bind("<Escape>", lambda e: self.answer("later"))
        win.protocol("WM_DELETE_WINDOW", lambda: self.answer("later"))
        page = ttk.Frame(win, padding=(24, 18, 24, 16))
        page.pack(fill="both", expand=True)
        ttk.Label(page, text="The player closed unexpectedly last time.", font=("Segoe UI Semibold", 12)).pack(anchor="w")
        ttk.Label(page, text="Want to report it? It opens Report a problem, with the time filled in.",
                  style="Muted.TLabel").pack(anchor="w", pady=(6, 0))
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(16, 0))
        ttk.Button(row, text="Never ask", command=lambda: self.answer("never")).pack(side="left")
        ttk.Button(row, text="Report it…", style="Accent.TButton", command=lambda: self.answer("report")).pack(side="right")
        ttk.Button(row, text="Not now", command=lambda: self.answer("later")).pack(side="right", padx=8)
        win.update_idletasks()
        root = app.root
        win.geometry(f"+{max(0, root.winfo_rootx() + (root.winfo_width() - win.winfo_reqwidth()) // 2)}"
                     f"+{max(0, root.winfo_rooty() + max(0, root.winfo_height() - win.winfo_reqheight()) // 3)}")
        win.deiconify()
        wait_over(win, app.root)
        win.focus_set()

    def answer(self, what):
        self.win.destroy()
        self.app.crash_window = None
        if what == "never":
            self.app.report_choices.never_ask = True
            self.app.report_choices.save()
        elif what == "report":
            self.app.open_report(when=self.when)
