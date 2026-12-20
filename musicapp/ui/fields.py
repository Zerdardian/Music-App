"""The {words} that a text can have: a list that opens by itself when you type { in a box, and a list on the page.

Both take fields: [(name, what it is)], or a function that returns them. In the box, the list goes on filtering while you
type; ↑ and ↓ choose, Enter or Tab puts the word in, and Esc closes it.
"""

import re
import tkinter as tk

from . import fonts

OPEN = re.compile(r"\{([^{}\n]{0,20})$")         # a { before the cursor that isn't closed yet
REST = re.compile(r"[^{}\s]*\}")                 # what's left of a word that's changed in the middle
MOST = 12                                        # rows in the list by the cursor
FONT = ("Segoe UI", 10)


def _here(box):
    """The text of the line before and after the cursor."""
    if isinstance(box, tk.Text):
        return box.get("insert linestart", "insert"), box.get("insert", "insert lineend")
    at, text = box.index("insert"), box.get()
    return text[:at], text[at:]


def put(box, name):
    """Put {name} in a tk.Text or tk.Entry, where the cursor is. A word that's only half there becomes this one."""
    before, after = _here(box)
    started, rest = OPEN.search(before), None
    if started:
        rest = REST.match(after)
    back, on = len(started[0]) if started else 0, rest.end() if rest else 0
    word = "{%s}" % name
    if isinstance(box, tk.Text):
        if box.tag_ranges("sel") and not started:
            box.delete("sel.first", "sel.last")
        if back or on:
            box.delete(f"insert-{back}c", f"insert+{on}c")
        box.insert("insert", word)
        box.see("insert")
    else:
        if box.selection_present() and not started:
            box.delete("sel.first", "sel.last")
        at = box.index("insert")
        box.delete(at - back, at + on)
        box.insert(at - back, word)
        box.icursor(at - back + len(word))
        if box.index("insert") >= box.index("@%d" % box.winfo_width()):     # (it's past the edge)
            box.xview(max(0, box.index("insert") - 10))


class FieldMenu:
    """The list by the cursor. changed(): after it put a word in."""

    def __init__(self, box, fields, colors, changed=None):
        self.box, self.fields, self.colors, self.changed = box, fields, colors, changed
        self.window = None
        self._shown, self._rows, self._now, self._text = [], [], 0, None
        tag = f"FieldMenu{box}"
        box.bindtags((tag, *box.bindtags()))        # (before the box's own keys, such as Enter for another line)
        for key, does in (("<Up>", lambda: self._move(-1)), ("<Down>", lambda: self._move(1)), ("<Return>", self._take),
                          ("<KP_Enter>", self._take), ("<Tab>", self._take), ("<Escape>", self.close)):
            box.bind_class(tag, key, lambda e, does=does: self._key(does))
        box.bind_class(tag, "<KeyPress>", self._pressed)
        box.bind_class(tag, "<KeyRelease>", self._released)
        box.bind_class(tag, "<FocusOut>", lambda e: self.window is not None and self.window.after(120, self._left))
        for event in ("<ButtonPress>", "<MouseWheel>", "<Configure>", "<Unmap>"):
            box.bind_class(tag, event, lambda e: self.close())
        box.bind_class(tag, "<Destroy>", lambda e: self._gone(tag))

    def _gone(self, tag):
        self.close()
        for event in self.box.bind_class(tag):
            self.box.unbind_class(tag, event)

    def _left(self):
        """(A click on the list takes the focus from the box first, and the click itself comes after that.)"""
        if self.window is not None and self.box.focus_displayof() not in (self.box, self.window):
            self.close()

    def _key(self, does):
        if self.window is None:
            self._pressed()
            return None
        does()
        self._text = None
        return "break"

    def _pressed(self, event=None):
        if self._text is None:
            self._text = _here(self.box)

    def _released(self, event=None):
        before, self._text = self._text, None
        if before is None or before == _here(self.box):
            return
        started = OPEN.search(_here(self.box)[0])
        if started is None or str(self.box.cget("state")) != "normal":
            self.close()
            return
        typed = started[1].casefold()
        fields = [(n, about) for n, about in (self.fields() if callable(self.fields) else self.fields)]
        first = [f for f in fields if f[0].casefold().startswith(typed)]
        self._show((first + [f for f in fields if f not in first and typed in f[0].casefold()])[:MOST])

    def _show(self, fields):
        if not fields:
            self.close()
            return
        if fields == self._shown and self.window is not None:
            self._place()
            return
        c = self.colors() if callable(self.colors) else self.colors
        self.close()
        self._shown, self._now = fields, 0
        window = self.window = tk.Toplevel(self.box, bg=c["ACCENT"])
        window.withdraw()
        window.overrideredirect(True)
        window.attributes("-topmost", True)
        inside = tk.Frame(window, bg=c["PANEL"])
        inside.pack(padx=1, pady=1)
        inside.columnconfigure(1, weight=1)
        self._rows = []
        for i, (name, about) in enumerate(fields):
            row = [tk.Label(inside, text="{%s}" % name, fg=c["ACCENT"], font=FONT, anchor="w", padx=10, pady=3),
                   tk.Label(inside, text=about, fg=c["FG"], font=FONT, anchor="w", padx=10, pady=3)]
            for column, label in enumerate(row):
                label.grid(row=i, column=column, sticky="ew")
                label.bind("<Enter>", lambda e, i=i: self._mark(i))
                label.bind("<ButtonPress-1>", lambda e, i=i: (self._mark(i), self._take(), self.box.focus_force(), "break")[3])
            self._rows.append(row)
        tk.Label(inside, text="↑ ↓ to choose, Enter to put it in", bg=c["BG"], fg=c["MUTED"], font=fonts.TINY, anchor="w", padx=10,
                 pady=3).grid(row=len(fields), column=0, columnspan=2, sticky="ew")
        window.bind("<ButtonPress-1>", lambda e: self.box.focus_force())       # (next to the rows)
        window.bind("<FocusIn>", lambda e: self.box.focus_force())             # (Windows makes it the active one)
        self._c = c
        self._mark(0)
        window.update_idletasks()
        self._place()
        window.deiconify()

    def _place(self):
        """Under the cursor, or above it if the window ends there."""
        box, window = self.box, self.window
        if isinstance(box, tk.Text):
            at = box.bbox("insert-1c") or box.bbox("insert") or (0, 0, 0, box.winfo_height())
        else:
            at = box.bbox(max(0, box.index("insert") - 1)) or (0, 0, 0, box.winfo_height())
        x, top = box.winfo_rootx() + at[0], box.winfo_rooty() + at[1]
        main, width, height = box.winfo_toplevel(), window.winfo_reqwidth(), window.winfo_reqheight()
        y = top + at[3] + 4
        if y + height > main.winfo_rooty() + main.winfo_height() and top - height - 4 > main.winfo_rooty():
            y = top - height - 4
        x = max(main.winfo_rootx(), min(x, main.winfo_rootx() + main.winfo_width() - width - 4))
        window.geometry(f"+{x}+{y}")

    def _mark(self, index):
        self._now = index
        for i, row in enumerate(self._rows):
            for label in row:
                label.configure(bg=self._c["TRACK_BG" if i == index else "PANEL"])

    def _move(self, step):
        self._mark((self._now + step) % len(self._rows))

    def _take(self):
        name = self._shown[self._now][0]
        self.close()
        put(self.box, name)
        if self.changed is not None:
            self.changed()

    def close(self):
        if self.window is not None:
            self.window.destroy()
            self.window, self._shown = None, []


class FieldList:
    """The list on a page: each word with what it is, under each other. Click one to put it in a box.
    target(): that box, or None."""

    def __init__(self, parent, fields, colors, target, columns=1, changed=None):
        self.colors, self.target, self.columns, self.changed = colors, target, columns, changed
        self.frame = tk.Frame(parent, bg=self._c()["BG"])
        self.set(fields)

    def _c(self):
        return self.colors() if callable(self.colors) else self.colors

    def set(self, fields):
        """Other words, for another text."""
        c = self._c()
        for child in self.frame.winfo_children():
            child.destroy()
        rows = -(-len(fields) // self.columns)
        for column in range(self.columns):
            self.frame.columnconfigure(2 * column + 1, weight=1)
        for i, (name, about) in enumerate(fields):
            column, row = divmod(i, rows)
            word = tk.Label(self.frame, text="{%s}" % name, bg=c["BG"], fg=c["ACCENT"], font=FONT, anchor="w", cursor="hand2", padx=4, pady=1)
            says = tk.Label(self.frame, text=about, bg=c["BG"], fg=c["MUTED"], font=FONT, anchor="w", cursor="hand2", padx=8, pady=1)
            word.grid(row=row, column=2 * column, sticky="ew")
            says.grid(row=row, column=2 * column + 1, sticky="ew", padx=(0, 10))
            for label in (word, says):
                label.bind("<Enter>", lambda e, both=(word, says), c=c: [w.configure(bg=c["PANEL"]) for w in both])
                label.bind("<Leave>", lambda e, both=(word, says), c=c: [w.configure(bg=c["BG"]) for w in both])
                label.bind("<Button-1>", lambda e, n=name: self._put(n))

    def _put(self, name):
        box = self.target()
        if box is not None and str(box.cget("state")) == "normal":
            put(box, name)
            box.focus_set()
            if self.changed is not None:
                self.changed()
