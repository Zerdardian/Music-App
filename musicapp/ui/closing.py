"""What the window's ✕ and minimise buttons do: the user's choice, or a question each time."""

import tkinter as tk
from tkinter import ttk

ASK, TRAY, TASKBAR, MINI, QUIT = "ask", "tray", "taskbar", "mini", "quit"
CLOSE, MINIMISE = "close_button", "minimise_button"     # also the names in the settings
CHOICES = {CLOSE: {ASK: "Ask me each time",
                   TRAY: "Hide in the tray, keep playing",
                   TASKBAR: "Minimise to the taskbar",
                   MINI: "Show the mini player",
                   QUIT: "Quit the player"},
           MINIMISE: {ASK: "Ask me each time",
                      TASKBAR: "Minimise to the taskbar",
                      TRAY: "Hide in the tray",
                      MINI: "Show the mini player"}}
QUESTIONS = {CLOSE: ("Close Music Player?", "What should happen when you press ✕?"),
             MINIMISE: ("Minimise Music Player", "Where should the player go when you minimise it?")}
EXPLAIN = {TRAY: "The music keeps playing. Bring the window back with the icon by the clock.",
           TASKBAR: "The music keeps playing, with the player in the taskbar.",
           MINI: "The music keeps playing, with a small player on top of your other windows.",
           QUIT: "The music stops."}
WIDTH = 380


class ButtonQuestion:
    """The question. done(choice, remember) is called unless it's closed without choosing."""

    def __init__(self, app, button, choices, place, done):
        self.button = button
        self._done = done
        root = app.root
        win = self.win = tk.Toplevel(root, bg=app._palette["BG"])
        win.withdraw()
        title, question = QUESTIONS[button]
        win.title(title)
        win.resizable(False, False)
        if root.state() in ("normal", "zoomed"):
            win.transient(root)         # (it would be invisible along with a minimised window)
        page = ttk.Frame(win, padding=(20, 16, 20, 16))
        page.pack(fill="both", expand=True)
        ttk.Label(page, text=question, font=("Segoe UI Semibold", 11)).pack(anchor="w", pady=(0, 4))
        self.buttons = {}
        for choice in choices:
            first = not self.buttons
            self.buttons[choice] = ttk.Button(page, text=CHOICES[button][choice].split(",")[0],
                                              style="Accent.TButton" if first else "TButton",
                                              command=lambda c=choice: self._choose(c))
            self.buttons[choice].pack(fill="x", pady=(10, 2))
            ttk.Label(page, text=EXPLAIN[choice], style="Muted.TLabel", wraplength=WIDTH, justify="left").pack(
                anchor="w")
        self.remember = tk.BooleanVar(win, False)
        ttk.Checkbutton(page, text="Don't ask again", variable=self.remember).pack(anchor="w", pady=(16, 0))
        ttk.Label(page, text="You can always change this in Settings › Window.", style="Muted.TLabel").pack(
            anchor="w", padx=(22, 0))
        win.bind("<Escape>", lambda e: self.close())
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.update_idletasks()
        x, y, width, height = place     # of the main window
        win.geometry(f"+{x + (width - win.winfo_reqwidth()) // 2}+{y + max(0, height - win.winfo_reqheight()) // 3}")
        win.deiconify()
        self.lift()

    def _choose(self, choice):
        remember = self.remember.get()
        self.close()
        self._done(choice, remember)

    def lift(self):
        self.win.lift()
        self.win.focus_force()

    def close(self):
        self.win.destroy()

    @property
    def open(self):
        return bool(self.win.winfo_exists())
