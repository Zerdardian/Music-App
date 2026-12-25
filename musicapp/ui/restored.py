"""Two small windows of backups (core/backup.py): after restoring, what to fill in again (logins, webhook links and keys are
never in a backup), and "Settings only, to a file"."""

import os
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from ..core import backup
from . import fonts
from .modal import wait_over


class FillInAgain:
    def __init__(self, app, missing):
        """missing: [(what it is, open it)]."""
        c = app._palette
        win = self.win = tk.Toplevel(app.root, bg=c["BG"])
        win.title("Restored · fill these in again")
        win.resizable(False, False)
        win.transient(app.root)
        win.bind("<Escape>", lambda e: win.destroy())
        page = ttk.Frame(win, padding=(22, 16, 22, 16))
        page.pack(fill="both", expand=True)
        ttk.Label(page, text="Fill these in again", font=("Segoe UI Semibold", 14)).pack(anchor="w")
        ttk.Label(page, text="Everything is back, except what's never in a backup: logins, webhook links and keys.",
                  style="Muted.TLabel", font=fonts.SMALL, wraplength=380, justify="left").pack(anchor="w", pady=(0, 10))
        for what, open_it in missing:
            row = tk.Frame(page, bg=c["PANEL"])
            row.pack(fill="x", pady=2)
            tk.Label(row, text=what, bg=c["PANEL"], fg=c["FG"], font=("Segoe UI", 10), anchor="w").pack(
                side="left", fill="x", expand=True, padx=10, pady=7)
            if open_it is not None:
                ttk.Button(row, text="Log in…" if "login" in what.lower() else "Fill in…",
                           command=lambda open_it=open_it: self._open(open_it)).pack(side="right", padx=8)
        ttk.Button(page, text="Later", style="Accent.TButton", command=win.destroy).pack(anchor="e", pady=(14, 0))

    def _open(self, open_it):
        try:
            open_it()
        except Exception as exc:            # (a plugin's own button)
            messagebox.showerror("Fill in again", f"That didn't open: {exc}", parent=self.win)


class SettingsOnly:
    def __init__(self, app, parent):
        self.app = app
        c = app._palette
        win = self.win = tk.Toplevel(parent, bg=c["BG"])
        win.title("Settings only, to a file")
        win.resizable(False, False)
        win.transient(parent)
        win.bind("<Escape>", lambda e: win.destroy())
        page = ttk.Frame(win, padding=(22, 16, 22, 16))
        page.pack(fill="both", expand=True)
        ttk.Label(page, text="One small file with your settings, for another computer:", wraplength=380,
                  justify="left").pack(anchor="w", pady=(0, 8))
        ttk.Label(page, text="✓  Player settings, themes, layouts (always)").pack(anchor="w", pady=(2, 4))
        self.plugins = tk.BooleanVar(win, True)
        ttk.Checkbutton(page, text="Plugin settings (commands, sounds, rewards…)", variable=self.plugins).pack(anchor="w", pady=2)
        self.playlists = tk.BooleanVar(win, False)
        ttk.Checkbutton(page, text="Playlists", variable=self.playlists).pack(anchor="w", pady=2)
        ttk.Label(page, text="No songs, no history, nothing confidential (logins, webhook links and keys). "
                             "Restore from a file… reads it, and then changes only these.",
                  style="Muted.TLabel", font=fonts.SMALL, wraplength=380, justify="left").pack(anchor="w", pady=(8, 0))
        buttons = ttk.Frame(page)
        buttons.pack(anchor="e", pady=(14, 0))
        ttk.Button(buttons, text="Cancel", command=win.destroy).pack(side="right", padx=(6, 0))
        ttk.Button(buttons, text="Save file…", style="Accent.TButton", command=self._save).pack(side="right")
        wait_over(win, parent)

    def _save(self):
        path = filedialog.asksaveasfilename(title="Save your settings", parent=self.win, defaultextension=".zip",
                                            initialfile=f"Music Player settings {time.strftime('%Y-%m-%d')}.zip",
                                            filetypes=[("Backups", "*.zip")])
        if not path:
            return
        app = self.app
        app._save_state()
        try:
            app.backups.settings_file(path, {"songs": 0, "playlists": len(app.playlists) if self.playlists.get() else 0},
                                      plugins=self.plugins.get(), playlists=self.playlists.get())
        except backup.BackupError as exc:
            messagebox.showerror("Settings only", str(exc), parent=self.win)
            return
        self.win.destroy()
        app._flash(f"Your settings are saved in {os.path.basename(path)}", 6000)
