"""The question before a plugin from someone else runs for the first time, or after its files changed."""

import os
import tkinter as tk
from tkinter import ttk

WIDTH = 430


def short(text, length=50):
    """A name from a plugin on one line: it can be anything."""
    text = " ".join("".join(c if c.isprintable() else " " for c in text).split())
    return text if len(text) <= length else text[:length - 1].rstrip() + "…"


class PluginQuestion:
    """done() is called when the user says yes."""

    def __init__(self, app, parent, info, done):
        self._done = done
        win = self.win = tk.Toplevel(parent, bg=app._palette["BG"])
        win.withdraw()
        win.title("Turn on a plugin")
        win.resizable(False, False)
        win.transient(parent)
        page = ttk.Frame(win, padding=(22, 18, 22, 18))
        page.pack(fill="both", expand=True)

        def line(text, style="TLabel", space=0, **options):
            ttk.Label(page, text=text, style=style, wraplength=WIDTH, justify="left", **options).pack(
                anchor="w", pady=(space, 0))
        line(f"Turn on “{short(info.name)}”?", font=("Segoe UI Semibold", 13))
        if info.changed:
            first = "The files of this plugin have changed since you turned it on."
        elif info.lookalike:
            first = "This isn't the plugin that comes with the player: its files are different."
        else:
            first = "This plugin doesn't come with the player."
        line(first, space=12)
        line(f"It says it's made by: {short(info.author)} (not checked)" if info.author.strip() else
             "It doesn't say who made it.", "Muted.TLabel", 2)
        line("A plugin can do anything you can do on this PC: read and delete your files, go online, and get to "
             "private data such as saved passwords and accounts you're logged in to.", space=14)
        line("Only turn it on if you trust where you got it.", space=8, font=("Segoe UI Semibold", 10))

        buttons = ttk.Frame(page)
        buttons.pack(fill="x", pady=(20, 0))
        ttk.Button(buttons, text="Open its folder", command=lambda: os.startfile(info.folder)).pack(side="left")
        self.yes_btn = ttk.Button(buttons, text="Turn on", command=self._yes)
        self.yes_btn.pack(side="right")
        self.no_btn = ttk.Button(buttons, text="Cancel", style="Accent.TButton", command=self.close)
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
        win.grab_set()
        self.no_btn.focus_set()     # Enter by accident does nothing

    def _yes(self):
        self.close()
        self._done()

    def close(self):
        self.win.destroy()
