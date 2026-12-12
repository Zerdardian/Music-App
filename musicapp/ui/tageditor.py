"""The "Edit song info" window: change tags and the cover of one or more songs."""

import io
import os
import tkinter as tk
from tkinter import filedialog, ttk

from PIL import Image, ImageTk

from ..core.tags import FIELDS, TagError, prepare_cover

LABELS = {"title": "Title", "artist": "Artist", "album": "Album", "albumartist": "Album artist",
          "tracknumber": "Track", "discnumber": "Disc", "year": "Year", "genre": "Genre"}
NUMBERS = ("tracknumber", "discnumber", "year")   # short fields that only take digits
COVER = 132


def _text(meta, field):
    value = meta.get(field, "")
    if field in ("tracknumber", "discnumber"):
        return str(value) if value else ""
    return str(value or "")


class TagEditor:
    def __init__(self, app, paths, colors):
        self.app = app
        self.paths = list(paths)
        self.bg, self.panel, self.fg, self.muted, self.accent, self.track_bg = colors
        self.cover = None          # None = keep, "remove", or (bytes, mime)
        self._photo = None

        win = self.win = tk.Toplevel(app.root, bg=self.bg)
        many = len(self.paths) > 1
        win.title(f"Edit info of {len(self.paths)} songs" if many else "Edit song info")
        win.transient(app.root)
        win.resizable(True, False)
        win.minsize(560, 0)
        win.bind("<Escape>", lambda e: self.win.destroy())
        win.bind("<Return>", lambda e: self.save())

        body = ttk.Frame(win, padding=(20, 18, 20, 6))
        body.pack(fill="both", expand=True)

        # ---- cover column
        left = ttk.Frame(body)
        left.grid(row=0, column=0, sticky="n", padx=(0, 18))
        self.cover_label = tk.Label(left, bg=self.panel, width=COVER, height=COVER, bd=0)
        self.cover_label.pack()
        self.cover_note = ttk.Label(left, text="", style="Muted.TLabel", wraplength=COVER,
                                    justify="center")
        self.cover_note.pack(pady=(4, 6))
        ttk.Button(left, text="Change cover…", command=self.pick_cover).pack(fill="x")
        ttk.Button(left, text="Remove cover", command=self.remove_cover).pack(fill="x", pady=(6, 0))

        # ---- fields
        form = ttk.Frame(body)
        form.grid(row=0, column=1, sticky="nsew")
        body.columnconfigure(1, weight=1)
        form.columnconfigure(1, weight=1)
        metas = [app.meta[p] for p in self.paths]
        self.vars, self.dirty, self.entries = {}, set(), {}
        row = 0
        for field in FIELDS:
            values = {_text(m, field) for m in metas}
            mixed = len(values) > 1
            var = tk.StringVar(value="" if mixed else values.pop())
            self.vars[field] = var
            ttk.Label(form, text=LABELS[field], style="Muted.TLabel").grid(
                row=row, column=0, sticky="w", pady=3, padx=(0, 12))
            box = tk.Frame(form, bg=self.panel, highlightthickness=1,
                           highlightbackground=self.track_bg, highlightcolor=self.accent)
            entry = tk.Entry(box, textvariable=var, bg=self.panel, fg=self.fg, relief="flat",
                             insertbackground=self.fg, font=("Segoe UI", 10),
                             width=8 if field in NUMBERS else 40)
            entry.pack(fill="x", padx=6, ipady=4)
            box.grid(row=row, column=1, sticky="w" if field in NUMBERS else "ew", pady=3)
            self.entries[field] = entry
            if mixed:
                self._placeholder(entry, var, "Keep different values"
                                  if field not in NUMBERS else "Keep")
            var.trace_add("write", lambda *a, f=field: self.dirty.add(f))
            row += 1
        self.error = ttk.Label(form, text="", foreground="#ff6b6b", background=self.bg)
        self.error.grid(row=row, column=0, columnspan=2, sticky="w", pady=(6, 0))

        # ---- bottom
        bottom = ttk.Frame(win, padding=(20, 8, 20, 18))
        bottom.pack(fill="x")
        where = self.paths[0] if not many else f"{len(self.paths)} files"
        ttk.Label(bottom, text=where, style="Muted.TLabel", wraplength=380).pack(side="left")
        ttk.Button(bottom, text="Save", style="Accent.TButton", command=self.save).pack(side="right")
        ttk.Button(bottom, text="Cancel", command=win.destroy).pack(side="right", padx=8)

        self._show_cover()
        win.update_idletasks()
        # Centre over the main window.
        x = app.root.winfo_rootx() + (app.root.winfo_width() - win.winfo_width()) // 2
        y = app.root.winfo_rooty() + (app.root.winfo_height() - win.winfo_height()) // 3
        win.geometry(f"+{max(0, x)}+{max(0, y)}")
        self.entries["title"].focus_set()
        self.entries["title"].select_range(0, "end")
        win.grab_set()

    def _placeholder(self, entry, var, text):
        """Grey hint shown while a mixed-value field is empty."""
        hint = tk.Label(entry.master, text=text, bg=self.panel, fg=self.muted,
                        font=("Segoe UI", 10, "italic"), cursor="xterm")
        hint.place(in_=entry, x=1, rely=0.5, anchor="w")
        hint.bind("<Button-1>", lambda e: entry.focus_set())
        var.trace_add("write", lambda *a: hint.place_forget() if var.get() else
                      hint.place(in_=entry, x=1, rely=0.5, anchor="w"))

    # ------------------------------------------------------------ cover
    def _show_cover(self):
        app = self.app
        image, note = None, ""
        if self.cover == "remove":
            note = "The picture will be removed from the file" + ("s" if len(self.paths) > 1 else "")
            if any(app.covers.folder_cover_of(p) for p in self.paths):
                note += " (a cover image in the folder is still used)"
        elif self.cover is not None:
            image = Image.open(io.BytesIO(self.cover[0]))
            note = "New cover (saved into the file" + ("s)" if len(self.paths) > 1 else ")")
        else:
            keys = {app.track_album[p] for p in self.paths}
            if len(keys) == 1:
                image = app.covers.album_image(keys.pop(), COVER)
                note = "" if image else "No cover"
            else:
                note = "Songs from different albums"
        if image is not None:
            image = image.convert("RGB")
            w, h = image.size
            side = min(w, h)
            image = image.crop(((w - side) // 2, (h - side) // 2, (w + side) // 2, (h + side) // 2))
            self._photo = ImageTk.PhotoImage(image.resize((COVER, COVER), Image.LANCZOS))
        else:
            self._photo = self.app.covers.make_placeholder(COVER)
        self.cover_label.configure(image=self._photo, width=COVER, height=COVER)
        self.cover_note.configure(text=note)

    def pick_cover(self):
        path = filedialog.askopenfilename(
            parent=self.win, title="Choose a cover picture",
            filetypes=[("Pictures", "*.jpg *.jpeg *.png *.webp *.bmp *.gif"), ("All files", "*.*")])
        if not path:
            return
        try:
            self.cover = prepare_cover(path)
        except TagError as exc:
            self.error.configure(text=str(exc))
            return
        self.error.configure(text="")
        self._show_cover()

    def remove_cover(self):
        self.cover = "remove"
        self._show_cover()

    # ------------------------------------------------------------ save
    def save(self):
        changes = {f: self.vars[f].get().strip() for f in FIELDS if f in self.dirty}
        for field in NUMBERS:
            value = changes.get(field, "")
            if value and not value.isdigit():
                self.error.configure(text=f"{LABELS[field]} must be a number (or empty).")
                self.entries[field].focus_set()
                return
            if field in changes and value:
                changes[field] = str(int(value))  # "07" -> "7"
        if not changes and self.cover is None:
            self.win.destroy()
            return
        self.win.configure(cursor="watch")
        self.win.update()
        failed = self.app.apply_tag_changes(self.paths, changes, self.cover)
        self.win.configure(cursor="")
        if failed:
            lines = [f"• {os.path.basename(p)}: {msg}" for p, msg in failed[:6]]
            if len(failed) > 6:
                lines.append(f"…and {len(failed) - 6} more")
            self.error.configure(text="Couldn't change:\n" + "\n".join(lines))
            return
        self.win.destroy()
