"""The window to make or change a theme. The whole player shows the colours while you pick them."""

import tkinter as tk
from tkinter import colorchooser, messagebox, ttk

from ..core import mythemes
from ..core.themes import ACCENTS, THEMES
from .modal import wait_over

WIDTH = 440


class ThemeEditor:
    def __init__(self, app, parent, theme_id, before):
        """`theme_id`: the theme in THEMES to change. `before`: the theme to go back to on Cancel."""
        self.app = app
        self.id = theme_id
        self.before = before
        self.old = THEMES.get(theme_id) if before == theme_id else None      # (None: it's a new one)
        self.theme = dict(THEMES[theme_id])
        self._job = None
        win = self.win = tk.Toplevel(parent, bg=app._palette["BG"])
        win.title("Change theme" if self.old else "New theme")
        win.resizable(False, False)
        win.transient(parent)
        page = ttk.Frame(win, padding=(22, 16, 22, 18))
        page.pack(fill="both", expand=True)
        page.columnconfigure(1, weight=1)

        ttk.Label(page, text="NAME", style="Section.TLabel").grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 6))
        self.name = tk.StringVar(win, self.theme["name"])
        self.name_entry = self._entry(page, self.name, 30)
        self.name_entry.grid(row=1, column=0, columnspan=3, sticky="ew", ipady=4)

        ttk.Label(page, text="COLOURS", style="Section.TLabel").grid(row=2, column=0, columnspan=3, sticky="w",
                                                                     pady=(18, 6))
        self.rows = {}                  # role -> (swatch, text variable, entry)
        for number, (role, label, use) in enumerate(mythemes.COLORS.values(), 3):
            swatch = tk.Canvas(page, width=38, height=26, highlightthickness=0, borderwidth=0, cursor="hand2")
            swatch.grid(row=number, column=0, padx=(0, 12), pady=4)
            swatch.bind("<Button-1>", lambda e, r=role: self._choose(r))
            names = ttk.Frame(page)
            names.grid(row=number, column=1, sticky="w")
            ttk.Label(names, text=label).pack(anchor="w")
            ttk.Label(names, text=use, style="Muted.TLabel", font=("Segoe UI", 8)).pack(anchor="w")
            text = tk.StringVar(win, self.theme.get(role, ""))
            entry = self._entry(page, text, 9)
            entry.grid(row=number, column=2, sticky="e", ipady=3)
            text.trace_add("write", lambda *a, r=role: self._typed(r))
            self.rows[role] = (swatch, text, entry)
        self.own_accent = tk.BooleanVar(win, "ACCENT" in self.theme)
        ttk.Checkbutton(page, text="This theme has its own accent", variable=self.own_accent, takefocus=0,
                        command=self._accent_switched).grid(row=number + 1, column=1, columnspan=2, sticky="w")
        self.message = ttk.Label(page, wraplength=WIDTH, justify="left")
        self.message.grid(row=number + 2, column=0, columnspan=3, sticky="w", pady=(14, 0))

        buttons = ttk.Frame(page)
        buttons.grid(row=number + 3, column=0, columnspan=3, sticky="ew", pady=(16, 0))
        self.save_btn = ttk.Button(buttons, text="Save", style="Accent.TButton", command=self.save)
        self.save_btn.pack(side="right")
        ttk.Button(buttons, text="Cancel", command=self.cancel).pack(side="right", padx=8)
        win.protocol("WM_DELETE_WINDOW", self.cancel)
        win.bind("<Escape>", lambda e: self.cancel())
        self._update()
        win.update_idletasks()
        # Next to the settings if there's room, so the player stays visible.
        x = parent.winfo_rootx() + (parent.winfo_width() - win.winfo_reqwidth()) // 2
        y = parent.winfo_rooty() + 20
        win.geometry(f"{WIDTH + 44}x{win.winfo_reqheight() + 34}+{max(0, x)}+{max(0, y)}")
        wait_over(win, parent)
        self.name_entry.focus_set()
        self.name_entry.select_range(0, "end")

    def _entry(self, parent, variable, width):
        pal = self.app._palette
        return tk.Entry(parent, textvariable=variable, width=width, bg=pal["PANEL"], fg=pal["FG"],
                        insertbackground=pal["FG"], relief="flat", font=("Segoe UI", 10), highlightthickness=1,
                        highlightbackground=pal["TRACK_BG"], highlightcolor=pal["ACCENT"])

    # ------------------------------------------------------------ colours
    def _typed(self, role):
        value = mythemes.color(self.rows[role][1].get())
        if value is not None and value != self.theme.get(role) and (role != "ACCENT" or self.own_accent.get()):
            self.theme[role] = value
            self._show_soon()
        self._update()

    def _choose(self, role):
        if role == "ACCENT" and not self.own_accent.get():
            self.own_accent.set(True)
            self._accent_switched()
        chosen = colorchooser.askcolor(self.theme[role], parent=self.win, title="Choose a colour")[1]
        if chosen:
            self.rows[role][1].set(chosen)

    def _accent_switched(self):
        if self.own_accent.get():
            self.theme["ACCENT"] = mythemes.color(self.rows["ACCENT"][1].get()) or self._accent()
            self.rows["ACCENT"][1].set(self.theme["ACCENT"])
        else:
            self.theme.pop("ACCENT", None)
        self._show_soon()
        self._update()

    def _accent(self):
        """The accent this theme has now: its own, or the one chosen in Settings."""
        choice = ACCENTS.get(self.app.accent_var.get()) or next(iter(ACCENTS.values()))
        return self.theme.get("ACCENT") or choice[1 if self.theme["dark"] else 2]

    def _show_soon(self):
        """Show it in the whole player, once typing stops for a moment."""
        self.theme["dark"] = mythemes.is_dark(self.theme["BG"])
        if self._job is not None:
            self.win.after_cancel(self._job)
        self._job = self.win.after(120, self._show)

    def _show(self):
        self._job = None
        THEMES[self.id] = dict(self.theme)
        self.app.theme_edited()
        self._update()

    def _update(self):
        """The squares, and what's wrong with the colours."""
        pal = self.app._palette
        wrong = []
        for (role, label, _use) in mythemes.COLORS.values():
            swatch, text, entry = self.rows[role]
            fits = mythemes.color(text.get()) is not None
            used = role != "ACCENT" or self.own_accent.get()
            swatch.delete("all")
            swatch.configure(bg=pal["BG"])
            swatch.create_rectangle(1, 1, 37, 25, outline=pal["MUTED"], fill=self._accent() if role == "ACCENT"
                                    else self.theme[role])
            entry.configure(state="normal" if used else "disabled", disabledbackground=pal["BG"],
                            disabledforeground=pal["MUTED"])
            if used and not fits:
                wrong.append(f"“{text.get()}” isn't a colour. Use a code such as #1db954, or click the square.")
        self.save_btn.state(["disabled"] if wrong else ["!disabled"])
        text = wrong or mythemes.warnings(self.theme, self._accent())
        if not text and self.app.cover_accent.get() and self.own_accent.get():
            text = ["The accent comes from the album cover now, as chosen in Settings."]
        self.message.configure(text="\n".join(text[:2]) or "Easy to read.")

    # ------------------------------------------------------------ done
    def save(self):
        name = " ".join(self.name.get().split())[:40]
        if not name:
            self.name_entry.focus_set()
            self.message.configure(text="Give the theme a name.")
            return
        self._stop()
        self.theme["name"] = name
        if self.old is None:            # the file gets the theme's name
            THEMES.pop(self.id, None)
            self.theme["file"] = mythemes.new_file(self.app.themes_dir, name)
        if not mythemes.save(self.theme):
            THEMES[self.id] = dict(self.theme)
            messagebox.showerror("Themes", "The theme couldn't be saved.", parent=self.win)
            return
        self.app.theme_saved(self.theme["file"])
        self.win.destroy()

    def cancel(self):
        self._stop()
        if self.old is None:
            THEMES.pop(self.id, None)
        else:
            THEMES[self.id] = self.old
        self.app.theme_saved(None, self.before)
        self.win.destroy()

    def _stop(self):
        if self._job is not None:
            self.win.after_cancel(self._job)
            self._job = None
