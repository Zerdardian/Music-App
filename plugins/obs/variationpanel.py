"""Next to the CSS of the alerts on the Styling page: an example, and the variations, also for making one of your own."""

import tkinter as tk
import webbrowser
from tkinter import messagebox, ttk

from PIL import ImageTk
try:
    from musicapp.ui.modal import wait_over
except ImportError:             # (an older player)
    def wait_over(win, owner=None):
        win.grab_set()

from .variations import MOST, READY, css, new_id

WIDTH = 212
SOUNDS = [{"name": "Sad trombone", "group": "Jokes", "color": "#e0508a"}, {"name": "Applause", "group": "Crowd", "color": "#4caf7a"},
          {"name": "Level up", "group": "Games", "color": "#5b8dd6"}]         # without the Sound effects plugin


class VariationPanel:
    def __init__(self, plugin, parent, win, editor):
        self.plugin, self.alerts, self.win, self.editor = plugin, plugin.alerts, win, editor
        self.colors = plugin.api.colors()
        self.now = "card"
        self.rows = {}
        frame = ttk.Frame(parent, width=WIDTH)
        frame.pack(side="right", fill="y", padx=(12, 0))
        frame.pack_propagate(False)
        ttk.Label(frame, text="EXAMPLE", style="Section.TLabel").pack(anchor="w", pady=(0, 6))
        self.view = tk.Label(frame, bd=0, bg=self.colors["BG"])
        self.view.pack(anchor="w")
        self.sound = ttk.Combobox(frame, state="readonly", postcommand=self._fill_sounds)
        self.sound.pack(fill="x", pady=6)
        self.sound.bind("<<ComboboxSelected>>", lambda e: (self.sound.selection_clear(), self._draw()))
        row = ttk.Frame(frame)
        row.pack(fill="x")
        ttk.Button(row, text="Show in OBS", takefocus=0, command=self._show).pack(side="left")
        ttk.Button(row, text="Preview", takefocus=0, command=self._preview).pack(side="right")
        ttk.Label(frame, text="The drawing is without your CSS; these buttons are with it.", style="Muted.TLabel", wraplength=WIDTH,
                  justify="left").pack(anchor="w", pady=(6, 0))
        ttk.Label(frame, text="VARIATIONS", style="Section.TLabel").pack(anchor="w", pady=(14, 6))
        ttk.Button(frame, text="+ Own variation…", takefocus=0, command=self._new).pack(side="bottom", fill="x", pady=(8, 0))
        self.hint = ttk.Label(frame, text="Click one to see it, double-click to put its CSS in the editor.", style="Muted.TLabel",
                              wraplength=WIDTH, justify="left")
        self.hint.pack(side="bottom", anchor="w", pady=(6, 0))
        box = tk.Frame(frame, bg=self.colors["PANEL"])
        box.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(box, bg=self.colors["PANEL"], highlightthickness=0, borderwidth=0, width=10, height=10, yscrollincrement=1)
        self.canvas.pack(fill="both", expand=True)
        self.list = tk.Frame(self.canvas, bg=self.colors["PANEL"])
        self._inside = self.canvas.create_window(0, 0, anchor="nw", window=self.list)
        self.canvas.bind("<Configure>", lambda e: self._fit())
        self.list.bind("<Configure>", lambda e: self._fit())
        self._fill_sounds()
        self.fill()

    def _fit(self):
        self.canvas.itemconfigure(self._inside, width=self.canvas.winfo_width())
        self.canvas.configure(scrollregion=(0, 0, 1, max(self.list.winfo_reqheight(), self.canvas.winfo_height())))

    def _wheel(self, event):
        if self.list.winfo_reqheight() > self.canvas.winfo_height():
            self.canvas.yview_scroll(int(-event.delta / 120 * 40), "units")
        return "break"

    # ------------------------------------------------------------ the example
    def _fill_sounds(self):
        self._sounds = (self.alerts.examples() if self.alerts.examples is not None else ()) or SOUNDS
        self.sound.configure(values=[s["name"] for s in self._sounds])
        if self.sound.current() < 0 or self.sound.get() not in [s["name"] for s in self._sounds]:
            self.sound.current(0)

    @property
    def _one(self):
        name = self.sound.get()
        return next((s for s in self._sounds if s["name"] == name), self._sounds[0])

    def _draw(self):
        sound = self._one
        self._image = ImageTk.PhotoImage(self.alerts.picture((WIDTH, 68), self.now, title=sound["name"], color=sound["color"] or ""),
                                         master=self.win)
        self.view.configure(image=self._image)

    def _show(self):
        sound = self._one
        self.alerts.show(sound["name"], "for {user}", "PixelFox", color=sound["color"] or "", seconds=4, variation=self.now,
                         group=sound["group"])
        if not self.alerts.watched:
            self.hint.configure(text="OBS doesn't show the alerts now. Is the source in the scene that's open?")

    def _preview(self):
        sound = self._one
        webbrowser.open(self.alerts.preview([[self.now]] * 3, sound["name"], sound["group"], sound["color"]))

    # ------------------------------------------------------------ the list
    def fill(self):
        c = self.colors
        for child in self.list.winfo_children():
            child.destroy()
        self.rows.clear()
        for vid, name in self.alerts.variations.items():
            row = tk.Frame(self.list, bg=c["PANEL"], cursor="hand2")
            row.pack(fill="x")
            title = tk.Label(row, text=name if len(name) < 17 else name[:15] + "…", bg=c["PANEL"], fg=c["FG"], font=("Segoe UI", 10))
            title.pack(side="left", padx=(8, 4), pady=3)
            about = tk.Label(row, text="." + vid if len(vid) < 13 else "." + vid[:11] + "…", bg=c["PANEL"], fg=c["MUTED"], font=("Segoe UI", 9))
            about.pack(side="right", padx=(0, 8))
            for part in (row, title, about):
                part.bind("<Button-1>", lambda e, v=vid: self.choose(v))
                part.bind("<Double-Button-1>", lambda e, v=vid: self.put_css(v))
                part.bind("<Button-3>", lambda e, v=vid: self._menu(e, v))
                part.bind("<MouseWheel>", self._wheel)
            self.rows[vid] = (row, title, about)
        self.choose(self.now if self.now in self.rows else "card")

    def choose(self, vid):
        self.now, c = vid, self.colors
        for other, (row, title, about) in self.rows.items():
            back = c["TRACK_BG" if other == vid else "PANEL"]
            for part in (row, title, about):
                part.configure(bg=back)
            title.configure(fg=c["ACCENT" if other == vid else "FG"])
        self._draw()

    def _mine(self, vid):
        return next((one for one in self.plugin.settings["variations"] if one["id"] == vid), None)

    def _menu(self, event, vid):
        self.choose(vid)
        menu = self.list.menu = tk.Menu(self.win, tearoff=0)
        menu.add_command(label="Put its CSS in the editor", command=lambda: self.put_css(vid))
        menu.add_command(label=f"Copy body.{vid}", command=lambda: self._copy(f"body.{vid}"))
        if self._mine(vid):
            menu.add_separator()
            menu.add_command(label="Take it away…", command=lambda: self._remove(vid))
        menu.tk_popup(event.x_root, event.y_root)

    def _copy(self, text):
        self.win.clipboard_clear()
        self.win.clipboard_append(text)

    def put_css(self, vid):
        """Go to its CSS in the editor. If there isn't any yet, what it has of itself is put there, to change."""
        if not self.editor.go_to_class(vid):
            name = self.alerts.variations.get(vid, vid)
            self.editor.add(f"/* {'Your own variation' if vid not in READY else 'The variation'} “{name}” */\n" +
                            css(self.alerts.base(vid), vid))

    def _remove(self, vid):
        name = self._mine(vid)["name"]
        if messagebox.askyesno("Own variation", f"Take “{name}” away? Alerts that use it look like “{READY[self.alerts.base(vid)]}” then. Its "
                               "CSS stays in the editor: take that away yourself.", parent=self.win):
            self.plugin.change(variations=[one for one in self.plugin.settings["variations"] if one["id"] != vid])
            self.fill()

    def _new(self):
        if len(self.plugin.settings["variations"]) >= MOST:
            messagebox.showinfo("Own variation", f"You have {MOST} already: take one away first.", parent=self.win)
            return
        asked = NewVariation(self.win, self.colors, READY, self.alerts.base(self.now)).result
        if asked:
            self.add(*asked)

    def add(self, name, base):
        """Returns its id, or "" if the name can't be one."""
        vid = new_id(name, self.alerts.variations)
        if not vid:
            messagebox.showinfo("Own variation", "Give it a name with at least one letter.", parent=self.win)
            return ""
        self.plugin.change(variations=self.plugin.settings["variations"] + [{"id": vid, "name": " ".join(name.split())[:30], "base": base}])
        self.now = vid
        self.fill()
        self.put_css(vid)
        return vid


class NewVariation:
    """Asks for the name, and which one it starts from. result: (name, base) or None."""

    def __init__(self, parent, colors, bases, now):
        self.result = None
        win = self.win = tk.Toplevel(parent, bg=colors["BG"])
        win.withdraw()
        win.title("Own variation")
        win.resizable(False, False)
        win.transient(parent)
        page = ttk.Frame(win, padding=18)
        page.pack()
        ttk.Label(page, text="Its name:").grid(row=0, column=0, sticky="w", pady=(0, 8))
        self.name = tk.Entry(page, width=28, bg=colors["PANEL"], fg=colors["FG"], insertbackground=colors["FG"], relief="flat",
                             font=("Segoe UI", 10), highlightthickness=1, highlightbackground=colors["TRACK_BG"],
                             highlightcolor=colors["ACCENT"])
        self.name.grid(row=0, column=1, padx=(14, 0), pady=(0, 8), ipady=3)
        ttk.Label(page, text="Starts from:").grid(row=1, column=0, sticky="w")
        self.bases = list(bases)
        self.base = ttk.Combobox(page, state="readonly", width=30, values=list(bases.values()))
        self.base.current(self.bases.index(now))
        self.base.grid(row=1, column=1, padx=(14, 0), sticky="e")
        self.base.bind("<<ComboboxSelected>>", lambda e: self.base.selection_clear())
        ttk.Label(page, style="Muted.TLabel", wraplength=330, justify="left", text="It comes in like that one. Its CSS is put in the editor, for "
                  "you to change, and you can choose it everywhere after that.").grid(row=2, column=0, columnspan=2, sticky="w", pady=12)
        row = ttk.Frame(page)
        row.grid(row=3, column=0, columnspan=2, sticky="e")
        ttk.Button(row, text="Cancel", command=win.destroy).pack(side="left", padx=8)
        ttk.Button(row, text="Make it", style="Accent.TButton", command=self.done).pack(side="left")
        win.bind("<Return>", lambda e: self.done())
        win.bind("<Escape>", lambda e: win.destroy())
        win.update_idletasks()
        win.geometry(f"+{parent.winfo_rootx() + (parent.winfo_width() - win.winfo_reqwidth()) // 2}+{parent.winfo_rooty() + 120}")
        win.deiconify()
        wait_over(win, parent)
        self.name.focus_set()
        win.wait_window()

    def done(self):
        if self.name.get().strip():
            self.result = (self.name.get(), self.bases[self.base.current()])
            self.win.destroy()
        else:
            self.name.focus_set()
