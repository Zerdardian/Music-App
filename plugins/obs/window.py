"""The overlay's window, with the pages in a sidebar: Overlay (the link for OBS, and the
choices) and Styling (the user's own CSS or SCSS)."""

import tkinter as tk
import webbrowser
from tkinter import messagebox, ttk

from . import styling

PAGES = ("Overlay", "Styling")
OVERLAY, STYLING = range(2)
WIDTH = 570                     # of longer texts
SIZES = {"bar": (640, 140), "card": (300, 410), "words": (640, 100)}      # same as in overlay.html
# setting -> (label, {value: text})
CHOICES = {
    "layout": ("Layout", {"bar": "Wide bar", "card": "Card, cover on top", "words": "Only text"}),
    "side": ("Side of the screen", {"left": "Left", "right": "Right"}),
    "colors": ("Colours", {"cover": "From the album cover", "dark": "Dark", "light": "Light"}),
    "opacity": ("Background", {100: "Solid", 90: "Slightly see-through", 70: "See-through", 45: "Very see-through",
                               0: "None"}),
    "seconds": ("When to show it", {0: "All the time", 5: "5 seconds per song", 8: "8 seconds per song",
                                    10: "10 seconds per song", 15: "15 seconds per song", 30: "30 seconds per song"}),
}
TICKS = {"progress": "Show how far the song is",
         "requester": "Show who requested the song (with the Twitch plugin)",
         "picture": "With their profile picture",
         "paused": "Also show it while the music is paused"}


class OverlayWindow:
    last_page = OVERLAY

    def __init__(self, plugin):
        self.plugin = plugin
        self.api = api = plugin.api
        self.colors = colors = api.colors()
        win = self.win = api.open_window("OBS overlay", "900x620")
        win.minsize(820, 550)
        win.transient(api.root)
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda e: self.close())

        side = ttk.Frame(win, style="Side.TFrame", width=190)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        ttk.Label(side, text="OBS OVERLAY", style="SideHead.TLabel", padding=(16, 18, 0, 6)).pack(anchor="w")
        self.nav = tk.Listbox(side, height=len(PAGES), bg=colors["PANEL"], fg=colors["FG"],
                              selectbackground=colors["TRACK_BG"], selectforeground=colors["ACCENT"],
                              activestyle="none", borderwidth=0, highlightthickness=0,
                              font=("Segoe UI", 10), exportselection=False)
        for name in PAGES:
            self.nav.insert("end", "  " + name)
        self.nav.pack(fill="x", padx=8)
        self.nav.bind("<<ListboxSelect>>", self._on_nav)

        right = ttk.Frame(win)
        right.pack(side="left", fill="both", expand=True)
        self.title_label = ttk.Label(right, text="", style="View.TLabel", padding=(26, 14, 0, 4))
        self.title_label.pack(anchor="w")
        holder = ttk.Frame(right, padding=(26, 6, 22, 18))
        holder.pack(fill="both", expand=True)
        self.pages = [ttk.Frame(holder) for _ in PAGES]
        self._build_overlay(self.pages[OVERLAY])
        self._build_styling(self.pages[STYLING])
        self.refresh()
        self.refresh_styling()
        self.show_page(OverlayWindow.last_page)

    def show_page(self, index):
        for page in self.pages:
            page.pack_forget()
        OverlayWindow.last_page = index
        self.pages[index].pack(fill="both", expand=True)
        self.title_label.configure(text=PAGES[index])
        self.nav.selection_clear(0, "end")
        self.nav.selection_set(index)

    def _on_nav(self, event=None):
        chosen = self.nav.curselection()
        if chosen:
            self.show_page(chosen[0])

    # ------------------------------------------------------------ Overlay
    def _build_overlay(self, page):
        colors = self.colors
        self._heading(page, "IN OBS", first=True)
        self.steps = ttk.Label(page, wraplength=WIDTH, justify="left")
        self.steps.pack(anchor="w")
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(10, 0))
        ttk.Button(row, text="Preview", takefocus=0, command=self._preview).pack(side="right")
        self.copy_button = ttk.Button(row, text="Copy", style="Accent.TButton", takefocus=0, command=self._copy)
        self.copy_button.pack(side="right", padx=8)
        box = tk.Frame(row, bg=colors["PANEL"])
        box.pack(side="left", fill="x", expand=True)
        self.link = tk.Entry(box, bg=colors["PANEL"], fg=colors["FG"], readonlybackground=colors["PANEL"],
                             selectbackground=colors["TRACK_BG"], selectforeground=colors["FG"],
                             relief="flat", font=("Segoe UI", 10))
        self.link.pack(fill="x", expand=True, padx=8, pady=6)
        self.problem = ttk.Label(page, wraplength=WIDTH, justify="left")

        self.look_heading = self._heading(page, "LOOK")
        self.boxes = {}
        for key, (label, values) in CHOICES.items():
            row = ttk.Frame(page)
            row.pack(fill="x", pady=(0, 6))
            ttk.Label(row, text=label).pack(side="left")
            choice = ttk.Combobox(row, state="readonly", width=24, values=list(values.values()))
            choice.set(values.get(self.plugin.settings[key], self.plugin.settings[key]))
            choice.pack(side="right")
            choice.bind("<<ComboboxSelected>>", lambda e, k=key: self._chosen(k))
            self.boxes[key] = choice
        self.ticks = {}
        for key, label in TICKS.items():
            var = self.ticks[key] = tk.BooleanVar(self.win, self.plugin.settings[key])
            ttk.Checkbutton(page, text=label, variable=var, takefocus=0,
                            command=lambda k=key: self.plugin.change(**{k: self.ticks[k].get()})).pack(
                anchor="w", pady=(4, 0))
        ttk.Label(page, style="Muted.TLabel", wraplength=WIDTH, justify="left",
                  text="Changes show in OBS right away. The overlay hides by itself when the music stops or the "
                       "player is closed.").pack(anchor="w", pady=(12, 0))

    @staticmethod
    def _heading(parent, text, first=False):
        label = ttk.Label(parent, text=text, style="Section.TLabel")
        label.pack(anchor="w", pady=(0 if first else 18, 6))
        return label

    def refresh(self):
        width, height = SIZES[self.plugin.settings["layout"]]
        self.steps.configure(text="Under Sources, click + and choose Browser. Paste this link as the URL, and set "
                                  f"Width to {width} and Height to {height}. For a bigger one, use double those numbers. It doesn't matter "
                                  "whether you open OBS or the player first.")
        self.link.configure(state="normal")
        self.link.delete(0, "end")
        self.link.insert(0, self.plugin.link)
        self.link.configure(state="readonly")
        if self.plugin.server.running:
            self.problem.pack_forget()
        else:
            self.problem.configure(text=f"The overlay can't start: another program uses port "
                                        f"{self.plugin.settings['port']}. Trying again by itself…")
            self.problem.pack(anchor="w", pady=(8, 0), before=self.look_heading)

    def _chosen(self, key):
        box = self.boxes[key]
        self.plugin.change(**{key: list(CHOICES[key][1])[box.current()]})
        box.selection_clear()
        self.refresh()

    def _copy(self):
        self.win.clipboard_clear()
        self.win.clipboard_append(self.plugin.link)
        self.copy_button.configure(text="Copied")
        self.win.after(1500, lambda: self.copy_button.configure(text="Copy"))

    def _preview(self):
        webbrowser.open(self.plugin.page + "?preview")

    # ------------------------------------------------------------ Styling
    def _build_styling(self, page):
        colors = self.colors
        top = ttk.Frame(page)
        top.pack(fill="x", pady=(0, 4))
        self.own_var = tk.BooleanVar(self.win, self.plugin.settings["own_style"])
        ttk.Checkbutton(top, text="Use my own styling (CSS or SCSS)", variable=self.own_var, takefocus=0,
                        command=lambda: self.plugin.change(own_style=self.own_var.get())).pack(side="left")
        ttk.Button(top, text="Preview", takefocus=0, command=self._preview).pack(side="right")
        self.insert_button = ttk.Button(top, text="Start from…", takefocus=0, command=self._insert_menu)
        self.insert_button.pack(side="right", padx=8)

        self.example_var = tk.BooleanVar(self.win, self.plugin.settings["example"])
        ttk.Checkbutton(page, text="Show an example request in the preview (never in OBS)", variable=self.example_var,
                        takefocus=0, command=lambda: self.plugin.change(example=self.example_var.get())).pack(
            anchor="w", pady=(0, 10))

        bottom = ttk.Frame(page)                # packed before the editor, so it stays visible
        bottom.pack(side="bottom", fill="x", pady=(10, 0))
        self.sass_button = ttk.Button(bottom, style="Accent.TButton", takefocus=0,
                                      command=self.plugin.styling.add_sass)
        self.message = ttk.Label(bottom, wraplength=WIDTH, justify="left")
        self.message.pack(side="left", anchor="w")
        self.message.bind("<Button-1>", self._to_mistake)

        frame = tk.Frame(page, bg=colors["PANEL"])
        frame.pack(fill="both", expand=True)
        font = ("Consolas", 11)
        self.numbers = tk.Text(frame, width=4, bg=colors["PANEL"], fg=colors["MUTED"], relief="flat", font=font,
                               padx=6, pady=8, state="disabled", takefocus=0, cursor="arrow", borderwidth=0,
                               highlightthickness=0)
        self.numbers.pack(side="left", fill="y")
        self.numbers.tag_configure("right", justify="right")
        self.numbers.bind("<Button-1>", lambda e: "break")
        self.numbers.bind("<B1-Motion>", lambda e: "break")
        self.numbers.bind("<MouseWheel>", self._wheel)
        bar = ttk.Scrollbar(frame, orient="vertical", command=self._scroll)
        bar.pack(side="right", fill="y")
        self.editor = tk.Text(frame, wrap="none", undo=True, maxundo=500, width=20, height=5, bg=colors["PANEL"],
                              fg=colors["FG"], insertbackground=colors["FG"], selectbackground=colors["TRACK_BG"],
                              selectforeground=colors["FG"], relief="flat", font=font, padx=8, pady=8, borderwidth=0,
                              highlightthickness=0)
        self.editor.pack(side="left", fill="both", expand=True)

        def scrolled(first, last):
            bar.set(first, last)
            self.numbers.yview_moveto(first)
        self.editor.configure(yscrollcommand=scrolled)
        self.editor.tag_configure("comment", foreground=colors["MUTED"])
        self.editor.tag_configure("mistake", background="#7f2a2a", foreground="#ffffff")
        self.editor.tag_raise("sel")
        self.editor.insert("1.0", self.plugin.styling.text)
        self.editor.edit_reset()
        self.editor.edit_modified(False)
        self.editor.bind("<<Modified>>", self._edited)
        self.editor.bind("<Tab>", self._tab)
        self.editor.bind("<Return>", self._new_line)
        self.editor.bind("<Control-a>", self._select_all)
        self._decorate()

    def _scroll(self, *args):
        self.editor.yview(*args)

    def _wheel(self, event):
        self.editor.yview_scroll(-1 if event.delta > 0 else 1, "units")
        return "break"

    def _edited(self, event=None):
        if self.editor.edit_modified():
            self.editor.edit_modified(False)        # (this sends the event once more)
            self.plugin.styling.edit(self.editor.get("1.0", "end-1c"))
            self._decorate()

    def _decorate(self):
        """Line numbers, and comments in grey."""
        lines = int(self.editor.index("end-1c").split(".")[0])
        self.numbers.configure(state="normal")
        self.numbers.delete("1.0", "end")
        self.numbers.insert("1.0", "\n".join(str(n) for n in range(1, lines + 1)), "right")
        self.numbers.configure(state="disabled")
        self.numbers.yview_moveto(self.editor.yview()[0])
        self.editor.tag_remove("mistake", "1.0", "end")
        self.editor.tag_remove("comment", "1.0", "end")
        for start, end in styling.comments(self.editor.get("1.0", "end-1c")):
            self.editor.tag_add("comment", f"1.0+{start}c", f"1.0+{end}c")

    def _tab(self, event):
        self.editor.insert("insert", "  ")
        return "break"

    def _new_line(self, event):
        """Start the new line as far in as this one."""
        before = self.editor.get("insert linestart", "insert")
        space = before[:len(before) - len(before.lstrip())]
        if self.editor.tag_ranges("sel"):
            self.editor.delete("sel.first", "sel.last")
        self.editor.insert("insert", "\n" + space + ("  " if before.rstrip().endswith("{") else ""))
        self.editor.see("insert")
        return "break"

    def _select_all(self, event):
        self.editor.tag_add("sel", "1.0", "end-1c")
        return "break"

    def _insert_menu(self):
        colors = self.colors
        menu = tk.Menu(self.win, tearoff=0, bg=colors["PANEL"], fg=colors["FG"],
                       activebackground=colors["TRACK_BG"], activeforeground=colors["FG"])
        menu.add_command(label="A short example, with an overview of the parts",
                         command=lambda: self._replace(styling.OVERVIEW))
        menu.add_command(label="The complete standard styling", command=lambda: self._replace(styling.standard()))
        menu.add_separator()
        menu.add_command(label="Nothing (the standard look)", command=lambda: self._replace(""))
        button = self.insert_button
        menu.tk_popup(button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())

    def _replace(self, text):
        if self.editor.get("1.0", "end").strip() and not messagebox.askyesno(
                "Replace your styling", "Replace the styling that's in the editor now? You can undo it with Ctrl+Z.",
                parent=self.win):
            return
        self.editor.edit_separator()
        self.editor.replace("1.0", "end-1c", text)
        self.editor.edit_separator()
        self.editor.mark_set("insert", "1.0")
        self.editor.see("1.0")
        self.editor.focus_set()

    def refresh_styling(self):
        """Tell how the styling is doing."""
        style = self.plugin.styling
        mistake, accent = style.mistake, False
        self.editor.tag_remove("mistake", "1.0", "end")
        if style.needs_sass or style.installing:
            text = style.install_error or ("This is SCSS. To use it, the player needs an extra module (libsass, free, "
                                           "less than 1 MB).")
            self.sass_button.configure(text="Installing…" if style.installing else "Add SCSS support")
            self.sass_button.state(["disabled" if style.installing else "!disabled"])
            self.sass_button.pack(side="right", padx=(12, 0), before=self.message)
            self.message.configure(wraplength=WIDTH - 180)
        else:
            self.sass_button.pack_forget()
            self.message.configure(wraplength=WIDTH)
            if mistake is not None:
                where = f"Line {mistake.line}: " if mistake.line else ""
                text = f"{where}{mistake}\nUntil it's fixed, the overlay keeps the last styling that worked."
                if mistake.line:
                    self.editor.tag_add("mistake", f"{mistake.line}.0", f"{mistake.line}.end")
            elif not style.text.strip():
                text = "Type your CSS or SCSS here. It's saved by itself, and shows in OBS and the preview right away."
            else:
                text, accent = "●  In use" if self.plugin.settings["own_style"] else "Saved, but turned off", True
        self.message.configure(text=text, foreground=self.colors[
            "ACCENT" if accent and self.plugin.settings["own_style"] else "FG"])

    def _to_mistake(self, event=None):
        mistake = self.plugin.styling.mistake
        if mistake is not None and mistake.line:
            self.editor.see(f"{mistake.line}.0")
            self.editor.mark_set("insert", f"{mistake.line}.0")
            self.editor.focus_set()

    # ------------------------------------------------------------ window
    def lift(self):
        self.win.deiconify()
        self.win.lift()
        self.win.focus_set()

    def close(self):
        self.plugin.styling.edit(self.editor.get("1.0", "end-1c"))
        self.plugin.window = None
        self.win.destroy()
