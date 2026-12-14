"""The block with song requests for the player's window: who asked for what, with a cross to take a request
out, a button to skip the song that's playing, and one that also blocks it."""

import tkinter as tk
from tkinter import font as tkfont

from PIL import ImageTk

COVER = 36
WIDTH = 230              # pixels for one request, below the list of songs (there they're next to each other)
MOST_COVERS = 80         # kept in memory
GAP = 6                  # between the buttons
LOOK_AGAIN = 400         # milliseconds


class RequestsBlock:
    def __init__(self, plugin, block):
        self.plugin, self.api, self.block = plugin, plugin.api, block
        self.rows = []           # the parts of each place for a request: see _make_row()
        self._covers = {}        # path -> PhotoImage, or None (it has no cover)
        self._asking = set()
        self._shown = None       # what's drawn now
        frame = block.frame
        self.view = tk.Frame(frame)      # with the rows
        self.scroll = block.scroll(self.draw)
        self.message = tk.Label(frame, font=self.api.fonts()["normal"], justify="left", anchor="nw", bd=0, padx=0, pady=0)
        self.skip, self.ban = (
            tk.Button(frame, text=text, font=self.api.fonts()["normal"], command=command, relief="flat", bd=0, padx=0,
                      highlightthickness=0, takefocus=0, cursor="hand2")
            for text, command in (("Skip this song", self._skip), ("Skip and block", self._ban)))
        self._look()

    def _look(self):
        """What's in Up next, the size, the font and the theme can all change at any time."""
        self.draw()
        self.block.after(LOOK_AGAIN, self._look)

    # ------------------------------------------------------------ what's there
    def _message(self):
        """What to say when nobody is waiting."""
        if self.plugin.state != "connected":
            return "Not connected to Twitch"
        return "No requests yet" if self.plugin.settings["requests"] else "Requests are closed"

    def draw(self):
        frame, colors = self.block.frame, self.api.colors()
        width, height = frame.winfo_width(), frame.winfo_height()
        if width < 40 or height < 10:
            return                       # not on the screen yet
        fonts = {name: tkfont.nametofont(font, frame) for name, font in self.api.fonts().items()}
        lines = fonts["normal"].metrics("linespace"), fonts["small"].metrics("linespace")
        requests = [(r["path"], r["title"], r["user"], bool(r.get("paid"))) for r in self.plugin.requests.open]
        # The buttons: at the bottom, or at the right below the list of songs. Not if it leaves no room.
        below = self.block.place == "below"
        row = max(COVER, sum(lines)) + 10
        low = height < row               # only room for one line
        if low:
            row = height
        needs = max(fonts["normal"].measure(b.cget("text")) for b in (self.skip, self.ban))
        button_h = min(lines[0] + 14, height)
        # Next to each other or above each other; only the first one if there's no room for both.
        if below:
            one_w = min(width, needs + 32)
            stacked = height >= 2 * button_h + GAP
            both = stacked or width >= 2 * one_w + GAP + 16 + WIDTH
        else:
            stacked = width < 2 * (needs + 12) + GAP
            both = not stacked or height >= 2 * button_h + GAP + 8 + row
            one_w = width if stacked or not both else (width - GAP) // 2
        button_w = 2 * one_w + GAP if both and not stacked and below else one_w if below else width
        buttons_h = 2 * button_h + GAP if both and stacked else button_h
        room_w, room_h = (width - button_w - 16, height) if below else (width, height - buttons_h - 8)
        button = below or room_h >= row
        if not button:
            room_w, room_h = width, height
        columns = max(1, room_w // WIDTH) if below else 1
        left = self.scroll.fit(0, 0, room_w, room_h, -(-len(requests) // columns) * row, row)
        if left != room_w and below:     # (the bar takes some room)
            columns = max(1, left // WIDTH)
            left = self.scroll.fit(0, 0, room_w, room_h, -(-len(requests) // columns) * row, row)
        offset = self.scroll.offset
        can_block = self.plugin.can_block() is not None
        first = offset // row * columns
        shown = requests[first:-(-(offset + room_h) // row) * columns]

        state = (width, height, lines, fonts["normal"].actual("family"), shown, len(requests), left, offset, can_block, self._message(),
                 self.block.bg, colors, {path: self._cover(path) for path, *_ in shown})
        if state == self._shown:
            return
        self._shown = state
        closed = not self.plugin.settings["requests"]
        self.block.info((f"{len(requests)} waiting" if requests else "") + (" · closed" if closed and requests else ""))
        if button:
            x, y = width - button_w, max(0, (height - buttons_h) // 2) if below else height - buttons_h
            for each in (self.skip, self.ban):
                each.configure(bg=colors["TRACK_BG"], fg=colors["FG"], activebackground=colors["MUTED"],
                               activeforeground=colors["FG"], disabledforeground=colors["MUTED"])
            self.ban.configure(state="normal" if can_block else "disabled", cursor="hand2" if can_block else "arrow")
            self.skip.place(x=x, y=y, width=one_w, height=button_h)
            if both:
                self.ban.place(x=x if stacked else width - one_w, y=y + button_h + GAP if stacked else y,
                               width=one_w, height=button_h)
        else:
            self.skip.place_forget()
        if not (button and both):
            self.ban.place_forget()

        self.view.configure(bg=self.block.bg)
        self.view.place(x=0, y=0, width=left, height=room_h)
        while len(self.rows) < len(shown):
            self.rows.append(self._make_row())
        cell = left // columns
        for i, parts in enumerate(self.rows):
            if i >= len(shown):
                parts["row"].place_forget()
                continue
            parts["row"].place(x=i % columns * cell, y=(first // columns + i // columns) * row - offset, width=cell - (16 if columns > 1 else 0), height=row)
            self._fill(parts, shown[i], cell - (16 if columns > 1 else 0), row, lines, low, colors)

        if requests:
            self.message.place_forget()
        else:
            self.message.configure(text=self._message(), bg=self.block.bg, fg=colors["MUTED"], wraplength=room_w)
            self.message.place(x=0, y=0 if low else 2, width=room_w)

    # ------------------------------------------------------------ one request
    def _make_row(self):
        fonts = self.api.fonts()
        row = tk.Frame(self.view)
        parts = {"row": row, "line": tk.Frame(row), "cover": tk.Label(row, bd=0, padx=0, pady=0),
                 "title": tk.Label(row, font=fonts["normal"], anchor="w", bd=0, padx=0, pady=0),
                 "user": tk.Label(row, font=fonts["small"], anchor="w", bd=0, padx=0, pady=0),
                 "remove": tk.Button(row, text="✕", font=fonts["small"], relief="flat", bd=0, padx=0, pady=0,
                                     highlightthickness=0, takefocus=0, cursor="hand2")}
        for name in ("row", "cover", "title", "user"):
            parts[name].bind("<Button-3>", lambda e: self._on_right_click(e, parts["path"]))
        return parts

    def _fill(self, parts, request, width, height, lines, low, colors):
        path, title, user, paid = request
        parts["path"] = path
        bg = self.block.bg
        parts["row"].configure(bg=bg)
        parts["line"].configure(bg=colors["TRACK_BG"])
        parts["line"].place(x=0, y=0, relwidth=1, height=1)
        x = 0
        if width >= 190 and not low:     # (in a narrow sidebar the names need the room)
            picture = self._covers.get(path)
            parts["cover"].configure(image=picture or "", bg=colors["TRACK_BG"])
            parts["cover"].place(x=0, y=(height - COVER) // 2, width=COVER, height=COVER)
            x = COVER + 10
        else:
            parts["cover"].place_forget()
        cross = min(26, height)
        room, top = width - x - cross - 4, (height - (lines[0] if low else sum(lines))) // 2
        if low:
            title = f"{title} for {user}"
            parts["user"].place_forget()
            parts["line"].place_forget()
        fonts = self.api.fonts()
        for name, text, color, y, line in (("title", title, colors["FG"], top, lines[0]),
                                           ("user", ("★ " if paid else "") + f"for {user}", colors["MUTED"], top + lines[0], lines[1])):
            if low and name == "user":
                continue
            parts[name].configure(text=self.block.short(text, fonts["normal" if name == "title" else "small"], room), bg=bg, fg=color)
            parts[name].place(x=x, y=y, width=room, height=line)
        parts["remove"].configure(bg=bg, fg=colors["MUTED"], activebackground=colors["TRACK_BG"],
                                  activeforeground=colors["FG"], command=lambda: self._remove(path))
        parts["remove"].place(x=width - cross, y=(height - cross) // 2, width=cross, height=cross)

    def _cover(self, path):
        """Is the cover there? If it isn't known yet, it's read in the background."""
        if path not in self._covers and path not in self._asking and self.api.song(path) is not None:
            self._asking.add(path)
            loading = self.api.loading      # (the album's cover may be in a song that isn't loaded yet)

            def done(image, error):
                self._asking.discard(path)
                if not self.block.open or image is None and loading:
                    return
                while len(self._covers) >= MOST_COVERS:
                    del self._covers[next(iter(self._covers))]
                self._covers[path] = image and ImageTk.PhotoImage(image.convert("RGB"), master=self.block.frame)
            self.api.run_in_background(lambda: self.api.cover(path, COVER), done)
        return self._covers.get(path) is not None

    def _on_right_click(self, event, path):
        request = next((r for r in self.plugin.requests.open if r["path"] == path), None)
        if request is not None:
            menu = tk.Menu(self.block.frame, tearoff=False)
            menu.add_command(label="Remove", command=lambda: self._remove(path))
            menu.add_separator()
            self.plugin.blocked.add_viewer_items(menu, request["user_id"], request["user"])
            menu.tk_popup(event.x_root, event.y_root)

    # ------------------------------------------------------------ the buttons
    def _remove(self, path):
        self.plugin.requests.remove([path])
        self.draw()

    def _skip(self):
        self.plugin.skip_by_hand()

    def _ban(self):
        self.plugin.skip_and_block()
        self.draw()
