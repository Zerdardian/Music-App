"""The question before a plugin from someone else runs for the first time, or after its files changed."""

import os
import re
import tkinter as tk
from tkinter import ttk
from .modal import wait_over

WIDTH = 430


def short(text, length=50):
    """A name from a plugin on one line: it can be anything."""
    text = " ".join("".join(c if c.isprintable() else " " for c in text).split())
    return text if len(text) <= length else text[:length - 1].rstrip() + "…"


def _numbers(version):
    return tuple(int(n) for n in re.findall(r"\d+", version)[:4])


class PluginQuestion:
    """done() is called when the user says yes, and cancelled() when not.

    new: a plugin from a zip file (see PluginManager.unpack) that was just added. With `old`, the
    version the user has now, it's the question before that one is replaced. where, news: it comes from that page on
    GitHub, and this is new in it."""

    def __init__(self, app, parent, info, done, new=None, old=None, cancelled=None, where="", news=""):
        self._done, self._cancelled = done, cancelled
        win = self.win = tk.Toplevel(parent, bg=app._palette["BG"])
        win.withdraw()
        win.title("Turn on a plugin" if old is None else "Update a plugin")
        win.resizable(False, False)
        win.transient(parent)
        page = ttk.Frame(win, padding=(22, 18, 22, 18))
        page.pack(fill="both", expand=True)

        def line(text, style="TLabel", space=0, **options):
            ttk.Label(page, text=text, style=style, wraplength=WIDTH, justify="left", **options).pack(
                anchor="w", pady=(space, 0))
        older = old is not None and _numbers(info.version) < _numbers(old.version)
        line(f"{'Turn on' if old is None else 'Go back to an older' if older else 'Update'} “{short(info.name)}”?",
             font=("Segoe UI Semibold", 13))
        if old is not None:
            mine, its = (short(v, 20) or "without a number" for v in (old.version, info.version))
            first = f"You have version {mine}. This file has the same version, but other files." if mine == its else \
                f"You have version {mine}. Version {its} is on github.com/{where}." if where else \
                f"You have version {mine}. This file has version {its}" + (", which is older." if older else ".")
        elif new is not None:
            first = "It's added. This plugin doesn't come with the player."
        elif info.changed:
            first = "The files of this plugin have changed since you turned it on."
        elif info.lookalike:
            first = "This isn't the plugin that comes with the player: its files are different."
        else:
            first = "This plugin doesn't come with the player."
        line(first, space=12)
        line(f"It says it's made by: {short(info.author)} (not checked)" if info.author.strip() else
             "It doesn't say who made it.", "Muted.TLabel", 2)
        if news:
            line("What's new", space=14, font=("Segoe UI Semibold", 10))
            line("".join(c if c == "\n" or c.isprintable() else " " for c in news), space=2)
        if old is not None:
            line("Your settings for it stay. The old version goes to the Recycle Bin.", space=14)
        elif new is not None:
            line((f"Version {short(info.version, 20)} · " if info.version else "") + new.facts(), "Muted.TLabel", 2)
        line("A plugin can do anything you can do on this PC: read and delete your files, go online, and get to "
             "private data such as saved passwords and accounts you're logged in to.", space=14)
        line("Only turn it on if you trust where you got it." if old is None else
             "Only update it if you trust who made it." if where else "Only update it if you trust where you got this file.", space=8, font=("Segoe UI Semibold", 10))

        buttons = ttk.Frame(page)
        buttons.pack(fill="x", pady=(20, 0))
        if old is None:
            ttk.Button(buttons, text="Open its folder", command=lambda: os.startfile(info.folder)).pack(side="left")
        self.yes_btn = ttk.Button(buttons, text="Turn on" if old is None else "Go back" if older else "Update",
                                  command=self._yes)
        self.yes_btn.pack(side="right")
        self.no_btn = ttk.Button(buttons, text="Leave it off" if new is not None and old is None else "Cancel",
                                 style="Accent.TButton", command=self.close)
        self.no_btn.pack(side="right", padx=8)
        for button in (self.yes_btn, self.no_btn):
            button.bind("<Return>", lambda e: e.widget.invoke())
        win.bind("<Escape>", lambda e: self.close())
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width() - win.winfo_reqwidth()) // 2
        y = parent.winfo_rooty() + max(0, parent.winfo_height() - win.winfo_reqheight()) // 3
        win.geometry(f"+{x}+{y}")
        win.deiconify()
        wait_over(win, parent)
        self.no_btn.focus_set()     # Enter by accident does nothing

    def _yes(self):
        self.win.destroy()
        self._done()

    def close(self):
        self.win.destroy()
        if self._cancelled is not None:
            self._cancelled()
