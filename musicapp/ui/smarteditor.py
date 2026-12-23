"""The window with the rules of a smart playlist (new, or to change one)."""

import copy
import tkinter as tk
from tkinter import messagebox, ttk

from ..core import smartlists as S
from . import fonts
from .playlistfiles import _Dialog

ROW_W = 150


def _entry(parent, app, width, text=""):
    c = app._palette
    var = tk.StringVar(parent, text)
    entry = tk.Entry(parent, textvariable=var, width=width, bg=c["PANEL"], fg=c["FG"], insertbackground=c["FG"],
                     relief="flat", font=("Segoe UI", 10), highlightthickness=1, highlightbackground=c["TRACK_BG"],
                     highlightcolor=c["ACCENT"])
    return entry, var


def _combo(parent, values, current, width):
    box = ttk.Combobox(parent, values=[v for _, v in values], state="readonly", width=width)
    labels = dict(values)
    box.set(labels.get(current, values[0][1] if values else ""))
    return box


def _key(values, label):
    return next((k for k, v in values if v == label), values[0][0] if values else "")


class SmartEditor(_Dialog):
    """Returns (name, spec), or None when cancelled.
    count(spec) -> (songs that match, songs in the playlist): for the line at the bottom."""

    def __init__(self, app, name=None, spec=None, count=None, taken=(), plugin_fields=()):
        super().__init__(app, "Edit smart playlist" if name else "New smart playlist")
        self.editing = name
        self.spec = copy.deepcopy(spec) if spec else S.new_list()
        self.count = count
        self.taken = set(taken) - {name}
        self.plugin_fields = list(plugin_fields)
        self._job = None
        page = self.page

        top = ttk.Frame(page)
        top.pack(fill="x")
        ttk.Label(top, text="Name", style="Muted.TLabel", width=7).pack(side="left")
        self.name_entry, self.name_var = _entry(top, app, 40, name or "")
        self.name_entry.pack(side="left", ipady=3)
        self.name_entry.focus_set()

        self.section("Rules")
        match_row = ttk.Frame(page)
        match_row.pack(fill="x", pady=(0, 6))
        ttk.Label(match_row, text="Songs that match").pack(side="left")
        self.match_values = (("all", "all"), ("any", "any"))
        self.match_box = _combo(match_row, self.match_values, self.spec["match"], 5)
        self.match_box.pack(side="left", padx=6)
        self.match_box.bind("<<ComboboxSelected>>", lambda e: self.changed())
        ttk.Label(match_row, text="of these rules:").pack(side="left")

        self.rules_frame = ttk.Frame(page)
        self.rules_frame.pack(fill="x")
        self.rows = []
        for rule in self.spec["rules"]:
            self._add_row(rule)
        self.add_button = ttk.Button(page, text="＋ Add rule", command=self.add_rule)
        self.add_button.pack(anchor="w", pady=(6, 0))

        self.section("How many")
        limit = self.spec["limit"]
        row = ttk.Frame(page)
        row.pack(fill="x")
        self.limit_var = tk.BooleanVar(self.win, limit["on"])
        ttk.Checkbutton(row, text="At most", variable=self.limit_var, command=self.changed).pack(side="left")
        self.count_entry, self.count_var = _entry(row, app, 6, str(limit["count"]))
        self.count_entry.pack(side="left", padx=(6, 6), ipady=3)
        self.count_var.trace_add("write", lambda *a: self.changed())
        self.unit_box = _combo(row, S.LIMIT_UNITS, limit["unit"], 8)
        self.unit_box.pack(side="left")
        self.unit_box.bind("<<ComboboxSelected>>", lambda e: self.changed())
        ttk.Label(row, text="picked by").pack(side="left", padx=8)
        self.order_box = _combo(row, S.ORDERS, self.spec["order"], 24)
        self.order_box.pack(side="left")
        self.order_box.bind("<<ComboboxSelected>>", lambda e: self.changed())
        ttk.Label(page, text="Without a limit, every song that matches is in it.", style="Muted.TLabel",
                  font=fonts.SMALL).pack(anchor="w", pady=(6, 0))

        c = app._palette
        box = tk.Frame(page, bg=c["PANEL"])
        box.pack(fill="x", pady=(14, 0))
        self.count_label = tk.Label(box, text="", bg=c["PANEL"], fg=c["FG"], font=("Segoe UI", 10), anchor="w")
        self.count_label.pack(side="left", padx=12, pady=9)
        tk.Label(box, text="It keeps itself up to date", bg=c["PANEL"], fg=c["MUTED"],
                 font=("Segoe UI", 9)).pack(side="right", padx=12)

        self.buttons("Save" if name else "Make it")
        self.win.unbind("<Return>")
        self.name_entry.bind("<Return>", lambda e: self.done())
        self.changed()

    # ------------------------------------------------------------ the rules
    def field_choices(self):
        out = [(k, v[0], v[1]) for k, v in S.FIELDS.items()]
        out += [(S.PLUGIN_PREFIX + label, label, "OTHER LISTS") for label in self.plugin_fields]
        return out

    def _add_row(self, rule):
        row = {"rule": dict(rule), "frame": ttk.Frame(self.rules_frame)}
        row["frame"].pack(fill="x", pady=3)
        self.rows.append(row)
        self._fill_row(row)

    def _fill_row(self, row):
        frame, rule = row["frame"], row["rule"]
        for child in frame.winfo_children():
            child.destroy()
        kind = S.kind_of(rule["field"])
        field_box = ttk.Combobox(frame, state="readonly", width=18, values=[S.label_of(rule["field"])])
        field_box.set(S.label_of(rule["field"]))
        field_box.pack(side="left")
        field_box.bind("<Button-1>", lambda e, r=row, b=field_box: self._field_menu(r, b))
        field_box.bind("<space>", lambda e, r=row, b=field_box: self._field_menu(r, b))
        row["field_box"] = field_box
        ops = S.OPS[kind]
        op_box = _combo(frame, ops, rule["op"], 16)
        op_box.pack(side="left", padx=8)
        row["op_box"] = op_box

        def op_changed(event=None, r=row, b=op_box, values=ops):
            r["rule"]["op"] = _key(values, b.get())
            self._fill_row(r)
            self.changed()
        op_box.bind("<<ComboboxSelected>>", op_changed)

        value = ttk.Frame(frame)
        value.pack(side="left")
        row["value2"] = row["unit"] = None
        if kind in (S.TEXT, S.NUMBER) or (kind == S.DATE and rule["op"] != "never"):
            entry, var = _entry(value, self.app, 18 if kind == S.TEXT else 7, rule.get("value", ""))
            entry.pack(side="left", ipady=3)
            var.trace_add("write", lambda *a, r=row, v=var: (r["rule"].__setitem__("value", v.get()), self.changed()))
            row["value"] = entry
            if kind == S.NUMBER and rule["op"] == "between":
                ttk.Label(value, text="and").pack(side="left", padx=6)
                entry2, var2 = _entry(value, self.app, 7, rule.get("value2", ""))
                entry2.pack(side="left", ipady=3)
                var2.trace_add("write", lambda *a, r=row, v=var2: (r["rule"].__setitem__("value2", v.get()),
                                                                     self.changed()))
                row["value2"] = entry2
            if kind == S.NUMBER and rule["field"] == "length":
                ttk.Label(value, text="minutes", style="Muted.TLabel").pack(side="left", padx=6)
            if kind == S.DATE:
                units = tuple((k, v) for k, v, _ in S.UNITS)
                unit_box = _combo(value, units, rule.get("unit", "months"), 8)
                unit_box.pack(side="left", padx=(6, 0))
                unit_box.bind("<<ComboboxSelected>>", lambda e, r=row, b=unit_box, u=units: (
                    r["rule"].__setitem__("unit", _key(u, b.get())), self.changed()))
                row["unit"] = unit_box
        elif kind == S.LIST:
            names = list(self.app.playlists)
            if rule.get("value") not in names:
                rule["value"] = names[0] if names else ""
            box = ttk.Combobox(value, state="readonly", width=22, values=names)
            box.set(rule["value"])
            box.pack(side="left")
            box.bind("<<ComboboxSelected>>", lambda e, r=row, b=box: (r["rule"].__setitem__("value", b.get()),
                                                                      self.changed()))
            row["value"] = box
        elif kind == S.MOOD:
            names = self.app.moods.names
            if rule.get("value") not in names:
                rule["value"] = names[0] if names else ""
            box = ttk.Combobox(value, state="readonly", width=16, values=names)
            box.set(rule["value"])
            box.pack(side="left")
            box.bind("<<ComboboxSelected>>", lambda e, r=row, b=box: (r["rule"].__setitem__("value", b.get()),
                                                                      self.changed()))
            row["value"] = box
        ttk.Button(frame, text="✕", width=3, command=lambda r=row: self.remove_rule(r)).pack(side="left", padx=(8, 0))

    def _field_menu(self, row, box):
        menu = tk.Menu(self.win, tearoff=False)
        choices = self.field_choices()
        for group in S.GROUPS:
            items = [c for c in choices if c[2] == group]
            if not items:
                continue
            menu.add_command(label=group, state="disabled")
            for key, label, _ in items:
                menu.add_command(label="    " + label, command=lambda k=key, r=row: self.set_field(r, k))
        self.field_menu = menu
        menu.tk_popup(box.winfo_rootx(), box.winfo_rooty() + box.winfo_height())
        return "break"

    def set_field(self, row, field):
        old = row["rule"]
        if field == old["field"]:
            return
        new = S.new_rule(field)
        if S.kind_of(field) == S.kind_of(old["field"]) and S.kind_of(field) not in (S.LIST, S.MOOD):
            new.update({k: v for k, v in old.items() if k != "field"})
        row["rule"] = new
        self._fill_row(row)
        self.changed()

    def add_rule(self):
        self._add_row(S.new_rule())
        self.changed()

    def remove_rule(self, row):
        row["frame"].destroy()
        self.rows.remove(row)
        self.changed()

    # ------------------------------------------------------------ the rest
    def current(self):
        spec = dict(self.spec)
        spec["match"] = _key(self.match_values, self.match_box.get())
        spec["rules"] = [dict(r["rule"]) for r in self.rows]
        try:
            count = max(1, int(self.count_var.get().strip()))
        except ValueError:
            count = self.spec["limit"]["count"]
        spec["limit"] = {"on": self.limit_var.get(), "count": count, "unit": _key(S.LIMIT_UNITS, self.unit_box.get())}
        spec["order"] = _key(S.ORDERS, self.order_box.get())
        return S.clean(spec)

    def changed(self):
        if self._job is not None:
            self.win.after_cancel(self._job)
        self._job = self.win.after(250, self._count)

    def _count(self):
        self._job = None
        if self.count is None or not self.win.winfo_exists():
            return
        matching, inside = self.count(self.current())
        text = f"{matching:,} song{'' if matching == 1 else 's'} match right now"
        if inside != matching:
            text += f" · {inside:,} {'is' if inside == 1 else 'are'} in the playlist"
        self.count_label.configure(text=text)
        self.matching = matching

    def done(self):
        name = self.name_var.get().strip()
        title = self.win.title()
        if not name:
            messagebox.showinfo(title, "Give the smart playlist a name.", parent=self.win)
            self.name_entry.focus_set()
            return
        if name in self.taken:
            messagebox.showinfo(title, f"There's already a playlist called “{name}”.", parent=self.win)
            self.name_entry.focus_set()
            return
        self.result = (name, self.current())
        self.close()


class SmartBar:
    """Above the songs of a smart playlist: its rules as tags, and “Edit rules”."""

    def __init__(self, parent, app, edit):
        self.app = app
        self.frame = ttk.Frame(parent, padding=(16, 8, 16, 0))
        c = app._palette
        self.box = tk.Frame(self.frame, bg=c["PANEL"])
        self.box.pack(fill="x")
        self.button = ttk.Button(self.box, text="Edit rules", style="Main.TButton", command=edit)
        self.button.pack(side="right", padx=8, pady=6)
        self.area = tk.Frame(self.box, bg=c["PANEL"], height=28)
        self.area.pack(side="left", fill="x", expand=True, padx=(10, 0), pady=6)
        self.area.bind("<Configure>", lambda e: self._flow())
        self.items = []
        self.texts = []

    def show(self, spec):
        texts = [("muted", ("All of:" if spec["match"] == "all" else "Any of:") if spec["rules"] else "Every song")]
        texts += [("chip", S.describe(rule)) for rule in spec["rules"]]
        extra = S.describe_limit(spec)
        if extra:
            texts.append(("muted", "· " + extra))
        if texts == self.texts and all(w.winfo_exists() for w in self.items):
            self._flow()
            return
        self.texts = texts
        for w in self.items:
            w.destroy()
        c = self.app._palette
        self.items = []
        for kind, text in texts:
            if kind == "chip":
                label = tk.Label(self.area, text=text, bg=c["TRACK_BG"], fg=c["FG"], font=fonts.SMALL, padx=9, pady=2)
            else:
                label = tk.Label(self.area, text=text, bg=c["PANEL"], fg=c["MUTED"], font=fonts.SMALL, pady=2)
            self.items.append(label)
        self._flow()

    def _flow(self):
        """Tags side by side, on the next line when they don't fit."""
        width = max(100, self.area.winfo_width())
        x = y = row = 0
        for label in self.items:
            w, h = label.winfo_reqwidth(), label.winfo_reqheight()
            if x and x + w > width:
                x, y = 0, y + row + 6
                row = 0
            label.place(x=x, y=y)
            x += w + 8
            row = max(row, h)
        height = y + row if self.items else 24
        if int(self.area.cget("height")) != height:
            self.area.configure(height=height)
