"""The player's own block: the songs in Up next, and what comes after them from the list that's playing. Below
the list of songs it's a row of covers; in the other places, or when it's too low for that, a list.

Everything is drawn on one canvas. (Not with bindings on the things in it: edit mode couldn't stop those.)"""

import queue
import threading
import tkinter as tk
from tkinter import font as tkfont

from PIL import Image, ImageDraw, ImageTk

from .blockscroll import ROOM, BlockScroll
from .fonts import LIST, SMALL

LOOK_AGAIN = 300            # milliseconds
COVER = 34                  # in the list
LEAST_COVER, MOST_COVER = 58, 220       # in the row of covers
COLUMN = 230                # pixels for a song in a low list below the songs: there are more next to each other
GAP = 12                    # between covers in a row
COMING = 50                 # songs of the list that's playing, at most
KEPT = 120                  # covers in memory
DRAG = 6                    # pixels the mouse has to move
LOGO = 12
POINTS = " with channel points"         # (how the Twitch plugin says it)


class NextBlock:
    def __init__(self, app, block):
        self.app, self.block = app, block
        self.cells = []         # what's drawn: {"path", "queued", "box": (x0, y0, x1, y1), "cover": box, "cross": box}
        self.row_of_covers = False
        self.scroll = None      # (made below)
        self._step = 60         # and at a time, with the mouse wheel
        self._mouse = None      # (x, y) on the canvas
        self._pressed = None    # (cell, x, y, the part of it)
        self._drag = None       # {"path", "before"} while a song is dragged
        self._shown = None      # what's drawn now
        self._pictures = {}     # (album, size, version) -> picture, or None
        self._photos = {}       # the same with how it looks -> PhotoImage
        self._logos = {}
        self._asked = set()
        self._wanted, self._read = queue.Queue(), queue.Queue()
        self._total = (None, "")
        canvas = self.canvas = tk.Canvas(block.frame, bg=block.bg, bd=0, highlightthickness=0, takefocus=0)
        canvas.next_block = self            # (songs can be dropped on it, see dragdrop.py)
        canvas.pack(fill="both", expand=True)
        self.scroll = BlockScroll(block.frame, self.draw)
        for event, call in (("<Motion>", self._move), ("<Leave>", self._leave), ("<Button-1>", self._press),
                            ("<B1-Motion>", self._dragged), ("<ButtonRelease-1>", self._release),
                            ("<Double-Button-1>", self._double), ("<MouseWheel>", self._wheel), ("<Button-3>", self._right_click),
                            ("<Configure>", lambda e: self.draw())):
            canvas.bind(event, call)
        try:
            canvas.bind("<TouchpadScroll>", self._touchpad)
        except tk.TclError:
            pass                        # Tk 8 doesn't have it
        canvas.bind("<Destroy>", lambda e: self._wanted.put(None))
        threading.Thread(target=self._read_covers, daemon=True, name="up-next-covers").start()
        self._look()

    @property
    def offset(self):
        """Pixels scrolled."""
        return self.scroll.offset

    @property
    def _most(self):
        return self.scroll.most

    def _look(self):
        """The songs, the size, the font and the theme can all change at any time."""
        self.draw()
        self.block.after(40 if self._asked else LOOK_AGAIN, self._look)

    # ------------------------------------------------------------ what's there
    def _info(self, songs):
        """"5 songs · 18 min", of those in Up next."""
        if self._total[0] != songs:
            minutes = max(1, round(sum(self.app.meta[p]["length"] or 0 for p in songs) / 60))
            time = f"{minutes // 60} h {minutes % 60} min" if minutes >= 60 else f"{minutes} min"
            self._total = (songs, f"{len(songs):,} song{'' if len(songs) == 1 else 's'} · {time}" if songs else "")
        return self._total[1]

    def _details(self):
        """What's shown of the songs that are visible. (The name of a thumbnail changes when the cover does.)"""
        app = self.app
        return [(m["title"], m["artist"], str(app.covers.thumb(app.track_album.get(cell["path"]))))
                for cell in self.cells if (m := app.meta.get(cell["path"]))]

    def draw(self):
        app, canvas = self.app, self.canvas
        if not self.block.open:
            return
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if width < 40 or height < 10:
            return                       # not on the screen yet
        self._take_covers()
        songs = [p for p in app.up_next if p in app.meta]
        coming, how = app.coming_up(COMING)
        rounds = app.round_progress() if how == "shuffle" and hasattr(app, "round_progress") else None
        fonts = [tkfont.nametofont(name, canvas) for name in (LIST, SMALL)]
        lines = [font.metrics("linespace") for font in fonts]
        asked = {p: app.plugins.requested(p) for p in songs} if app.plugins.enabled else {}

        def state():
            return (width, height, lines, fonts[0].actual("family"), songs, coming, how, app.source_name(),
                    dict(app._palette), asked, self.offset, self._pointed(), dict(self._drag or {}), self._details(), rounds)
        if state() == self._shown:
            return
        self._lines, self._colors, self._asked_for, self._round, self._over_box = lines, app._palette, asked, rounds, None
        self.block.info(self._info(songs))
        canvas.delete("all")
        canvas.configure(bg=self.block.bg)
        cover = min(MOST_COVER, height - sum(lines) - 5)
        self.row_of_covers = self.block.place == "below" and cover >= LEAST_COVER
        sideways, room = self.row_of_covers, (width, height)
        for _ in range(2):
            places, heading, size = self._arrange(songs, coming, *room, lines, cover)
            end = max((box[2 if sideways else 3] for _path, _queued, box in places), default=0)
            if heading is not None and not sideways:
                end = max(end, heading + self._heading_height(songs))
            self._step = 60 if sideways or self.block.place != "below" else size[0]
            left = self.scroll.fit(0, 0, width, height, end, self._step, sideways)
            if left == (height if sideways else width) or room != (width, height):
                break
            if sideways:                # the bar takes some room
                cover -= ROOM
                room = (width, left)
            else:
                room = (left, height)
        if sideways:
            height = room[1]
        else:
            width = room[0]
        aside, up = (self.offset, 0) if self.row_of_covers else (0, self.offset)
        self.cells = [{"path": path, "queued": queued, "box": (x0 - aside, y0 - up, x1 - aside, y1 - up)}
                      for path, queued, (x0, y0, x1, y1) in places
                      if x1 > aside and y1 > up and x0 - aside < width and y0 - up < height]
        over = self._at(self._mouse) if self._drag is None else None
        for cell in self.cells:
            (self._draw_tile if self.row_of_covers else self._draw_row)(cell, cell is over, size)
        self._draw_heading(heading, songs, coming, how, width)
        if self._drag is not None:
            self._draw_mark(width, height)
        canvas.configure(cursor="hand2" if over and self._part(over) else "")
        self._shown = state()

    def _arrange(self, songs, coming, width, height, lines, cover):
        """[(path, is it in Up next?, its place)], where the heading between the two goes (None: nowhere), and
        the size of a song: the cover, or (row height, is there room for one line only?)."""
        places = []
        if self.row_of_covers:
            x = 0
            for path in songs:
                places.append((path, True, (x, 0, x + cover, height)))
                x += cover + GAP
            line = x if songs else None
            if songs:
                x += 1 + GAP
            for path in coming:
                places.append((path, False, (x, 0, x + cover, height)))
                x += cover + GAP
            return places, line if len(places) > len(songs) else None, cover

        row = max(COVER, sum(lines)) + 6
        low = height < row
        if low:
            row = height
        columns = max(1, width // COLUMN) if self.block.place == "below" else 1
        if columns > 1:                 # (whole rows only)
            row = height // (height // row)
        wide = width // columns
        gap = GAP if columns > 1 else 0
        for i, path in enumerate(songs):
            x, y = i % columns * wide, i // columns * row
            places.append((path, True, (x, y, x + wide - gap, y + row)))
        top = -(-len(songs) // columns) * row
        heading = None
        if not low and columns == 1:
            heading, top = top, top + self._heading_height(songs)
        for i, path in enumerate(coming):
            x, y = i % columns * wide, top + i // columns * row
            places.append((path, False, (x, y, x + wide - gap, y + row)))
        return places, heading, (row, low)

    def _heading_height(self, songs):
        return self._lines[1] + (20 if songs else 8)

    # ------------------------------------------------------------ drawing
    def _text(self, x, y, text, width, color, font=LIST):
        self.canvas.create_text(x, y, anchor="nw", text=self.block.short(text, font, max(1, width)), fill=color, font=font)

    def _second(self, cell):
        """(text, logo, is it a name?): who asked for it, or the artist."""
        who, logo = self._asked_for.get(cell["path"], ("", None)) if cell["queued"] else ("", None)
        if not who:
            return self.app.meta[cell["path"]]["artist"], None, False
        return f"★ for {who.removesuffix(POINTS)}" if who.endswith(POINTS) else f"for {who}", logo, True

    def _draw_second(self, cell, x, y, width):
        text, logo, _name = self._second(cell)
        if logo is not None:
            photo = self._logos.get(id(logo))
            if photo is None:           # (with the logo itself: so its id stays in use)
                photo = self._logos[id(logo)] = (ImageTk.PhotoImage(
                    logo.resize((LOGO, LOGO), Image.Resampling.LANCZOS), master=self.canvas), logo)
            self.canvas.create_image(x, y + self._lines[1] // 2, anchor="w", image=photo[0])
            x, width = x + LOGO + 5, width - LOGO - 5
        self._text(x, y, text, width, self._colors["MUTED"], SMALL)

    def _draw_row(self, cell, over, size):
        (row, low), colors, lines = size, self._colors, self._lines
        x0, y0, x1, _y1 = cell["box"]
        meta = self.app.meta[cell["path"]]
        if over or cell["queued"] and self._drag is not None and self._drag["path"] == cell["path"]:
            self.canvas.create_rectangle(x0, y0, x1, y0 + row, fill=colors["TRACK_BG"], width=0)
        cross = min(26, row) if cell["queued"] else 0
        cell["cross"] = (x1 - cross, y0, x1, y0 + row) if cross else None
        cell["cover"] = None
        color, x = colors["FG" if cell["queued"] else "MUTED"], x0
        if low:
            text, _logo, name = self._second(cell)
            self._text(x, y0 + (row - lines[0]) // 2, meta["title"] + (f"{' ' if name else ' · '}{text}" if text else ""),
                       x1 - x - cross - 4, color)
        else:
            if x1 - x0 >= 150:          # (in a narrow sidebar the names need the room)
                top = y0 + (row - COVER) // 2
                cell["cover"] = (x, top, x + COVER, top + COVER)
                self._draw_cover(cell, x, top, COVER, over)
                x += COVER + 10
            top = y0 + (row - sum(lines)) // 2
            self._text(x, top, meta["title"], x1 - x - cross - 4, color)
            self._draw_second(cell, x, top + lines[0], x1 - x - cross - 4)
        if cross:
            self.canvas.create_text(x1 - cross // 2, y0 + row // 2, text="✕", font=SMALL,
                                    fill=colors["FG" if over else "MUTED"])

    def _draw_tile(self, cell, over, size):
        colors = self._colors
        x0, y0, x1, _y1 = cell["box"]
        cell["cover"], cell["cross"] = (x0, y0, x1, y0 + size), None
        dragged = cell["queued"] and self._drag is not None and self._drag["path"] == cell["path"]
        self._draw_cover(cell, x0, y0, size, over, dim=dragged)
        if over and cell["queued"]:
            cell["cross"] = (x1 - 28, y0 + 4, x1 - 4, y0 + 28)
            self.canvas.create_rectangle(*cell["cross"], fill=colors["PANEL"], width=0)
            self.canvas.create_text(x1 - 16, y0 + 16, text="✕", font=SMALL, fill=colors["FG"])
        self._text(x0, y0 + size + 4, self.app.meta[cell["path"]]["title"], size,
                   colors["FG" if cell["queued"] else "MUTED"], SMALL)
        self._draw_second(cell, x0, y0 + size + 4 + self._lines[1], size)

    def _draw_heading(self, at, songs, coming, how, width):
        """Between Up next and the songs after it. (In a row of covers there's only a line.)"""
        canvas, colors = self.canvas, self._colors
        if how == "wait":
            return
        nothing = "This song repeats" if how == "one" else "The music stops after this song" if how == "last" else \
            "No songs after this one"
        if self.row_of_covers:
            if at is not None:
                canvas.create_rectangle(at - self.offset, 0, at - self.offset + 1, canvas.winfo_height(),
                                        fill=colors["TRACK_BG"], width=0)
            elif not self.cells:
                self._text(0, 2, nothing, width, colors["MUTED"])
            return
        if at is None:
            if not self.cells:
                self._text(0, 0, nothing, width, colors["MUTED"])
            return
        at -= self.offset
        y = at + 2
        if songs:
            canvas.create_rectangle(0, at + 6, width, at + 7, fill=colors["TRACK_BG"], width=0)
            y = at + 14
        first, source = "Then" if songs else "Next", self.app.source_name()
        if how == "soon":               # (what waits in Up next plays after it)
            text = "Now first, until your stream starts" if songs else "Until your stream starts"
        elif how == "last":             # (what waits in Up next stays there)
            text = "Not now: the music stops after this song"
        elif how == "shuffle":
            text = f"{first}, shuffled from {source}"
            if self._round:             # (in rounds: how far, and a link to start over)
                done, total = self._round
                font = tkfont.nametofont(SMALL, canvas)
                link = "Start over"
                room = font.measure(link) + 10 if done else 0
                ways = [f"{text} · {done:,} of {total:,} played this round", f"{first}, shuffled · {done:,} of {total:,} played",
                        f"{done:,} of {total:,} played"]
                text = next((way for way in ways if font.measure(way) <= width - room), ways[-1])
                if done:
                    shown = self.block.short(text, SMALL, max(1, width - room))
                    self._text(0, y, shown, width - room, colors["MUTED"], SMALL)
                    x = font.measure(shown) + 10
                    canvas.create_text(x, y, anchor="nw", text=link, fill=colors["ACCENT"], font=SMALL)
                    self._over_box = (x, y, x + font.measure(link), y + self._lines[1])
                    return
        elif coming:
            text = f"{first}, from {source}"
        else:
            text = "Then the music stops" if songs and not how else nothing
        self._text(0, y, text, width, colors["MUTED"], SMALL)

    def _draw_mark(self, width, height):
        """Where the dragged song would go."""
        queued = [cell for cell in self.cells if cell["queued"]]
        before = self._drag["before"]
        cell = next((c for c in queued if c["path"] == before), None)
        if not queued:
            return
        x0, y0, x1, y1 = (cell or queued[-1])["box"]
        if self.row_of_covers:
            x = max(0, min(width - 2, (x0 if cell else x1 + GAP) - GAP // 2 - 1))
            box = (x, 0, x + 2, height)
        else:
            y = max(0, min(height - 2, (y0 if cell else y1) - 1))
            box = (x0, y, x1, y + 2)
        self.canvas.create_rectangle(*box, fill=self._colors["ACCENT"], width=0)

    # ------------------------------------------------------------ covers
    def _draw_cover(self, cell, x, y, size, over, dim=False):
        covers = self.app.covers
        album = self.app.track_album.get(cell["path"])
        picture = None
        if covers.has_cover(album):
            key = (album, size, str(covers.thumb(album)))
            if key in self._pictures:
                picture = self._pictures[key]
            elif key not in self._asked:
                self._asked.add(key)
                self._wanted.put(key)
        else:
            key = (None, size, covers.placeholder_colors)
        dim = (dim or not cell["queued"]) and not over
        look = (key, picture is None, over, dim, self.block.bg, covers.placeholder_colors)
        photo = self._photos.pop(look, None)
        if photo is None:
            picture = (picture or covers.picture_without(size)).convert("RGB")
            if over:                    # a play button on it
                picture = Image.blend(picture, Image.new("RGB", picture.size, "#000000"), 0.5)
                middle, r = size * 2, size * (0.96 if size < 60 else 0.64)
                button = Image.new("L", (size * 4, size * 4), 0)
                ImageDraw.Draw(button).polygon([(middle - r * 0.8, middle - r), (middle - r * 0.8, middle + r),
                                                (middle + r, middle)], fill=255)
                picture.paste("#ffffff", mask=button.resize(picture.size, Image.Resampling.LANCZOS))
            elif dim:
                picture = Image.blend(picture, Image.new("RGB", picture.size, self.block.bg), 0.45)
            photo = ImageTk.PhotoImage(picture, master=self.canvas)
            while len(self._photos) >= KEPT:
                del self._photos[next(iter(self._photos))]
        self._photos[look] = photo      # (at the end: the one that wasn't used for the longest goes first)
        self.canvas.create_image(x, y, anchor="nw", image=photo)

    def _read_covers(self):
        """On its own thread: covers come from the songs or their folders."""
        while (key := self._wanted.get()) is not None:
            try:
                picture = self.app.covers.album_image(key[0], key[1])
            except Exception:
                picture = None
            self._read.put((key, picture))

    def _take_covers(self):
        while True:
            try:
                key, picture = self._read.get_nowait()
            except queue.Empty:
                return
            self._asked.discard(key)
            while len(self._pictures) >= KEPT:
                del self._pictures[next(iter(self._pictures))]
            self._pictures[key] = picture
            self._shown = None

    # ------------------------------------------------------------ the mouse
    @staticmethod
    def _in(box, x, y):
        return box is not None and box[0] <= x < box[2] and box[1] <= y < box[3]

    def _at(self, point):
        return next((cell for cell in self.cells if self._in(cell["box"], *point)), None) if point else None

    def _part(self, cell):
        """Is the mouse on its cross or cover?"""
        return next((part for part in ("cross", "cover") if self._mouse and self._in(cell.get(part), *self._mouse)), None)

    def _pointed(self):
        """What the mouse is on: (box, part), to see if something has to be drawn again."""
        cell = self._at(self._mouse)
        return cell and (cell["box"], self._part(cell))

    def _move(self, event):
        self._mouse = (event.x, event.y)
        self.draw()

    def _leave(self, event):
        if self._drag is None:
            self._mouse = None
            self.draw()

    def _right_click(self, event):
        """Reshuffle (or shuffle on or off) for the songs that come after Up next."""
        self.app.shuffle_menu(event.x_root, event.y_root)

    def _press(self, event):
        if self._in(getattr(self, "_over_box", None), event.x, event.y):
            self.app.start_round_over()
            self._shown = None
            self.draw()
            return
        self._move(event)
        cell = self._at(self._mouse)
        self._pressed = (cell, event.x, event.y, self._part(cell)) if cell else None

    def _double(self, event):
        """On a name. (A cover needs one click only: the second isn't for the song that's in its place now.)"""
        self._move(event)
        cell = self._at(self._mouse)
        part = self._part(cell) if cell else None
        if part == "cross":             # taking out a few in a row
            self._press(event)
        elif cell and part is None:
            self._play(cell)
            self.draw()

    def _dragged(self, event):
        self._mouse = (event.x, event.y)
        if self._pressed is None:
            return
        cell, x, y, part = self._pressed
        if self._drag is None:
            if not cell["queued"] or part == "cross" or abs(event.x - x) + abs(event.y - y) < DRAG:
                return
            self._drag = {"path": cell["path"], "before": None}
            self._scroll_along()
        self._find_place()
        self.draw()

    def _find_place(self):
        """The song that the dragged one would go in front of (None: the end)."""
        x, y = self._mouse
        queued = [cell for cell in self.cells if cell["queued"]]
        for cell in queued:
            x0, y0, x1, y1 = cell["box"]
            if x < (x0 + x1) / 2 if self.row_of_covers else y < (y0 + y1) / 2 and x < x1:
                self._drag["before"] = cell["path"]
                return
        songs = [p for p in self.app.up_next if p in self.app.meta]
        after = songs.index(queued[-1]["path"]) + 1 if queued and queued[-1]["path"] in songs else len(songs)
        self._drag["before"] = songs[after] if after < len(songs) else None

    def _scroll_along(self):
        """While a song is held near the edge."""
        if self._drag is None:
            return
        at, end = (self._mouse[0], self.canvas.winfo_width()) if self.row_of_covers else \
            (self._mouse[1], self.canvas.winfo_height())
        step = -10 if at < 14 else 10 if at > end - 14 else 0
        if step and self._scroll(step):
            self.draw()
            self._find_place()
            self.draw()
        self.block.after(40, self._scroll_along)

    def _release(self, event):
        pressed, drag = self._pressed, self._drag
        self._pressed = self._drag = None
        self._mouse = (event.x, event.y)
        inside = self._in((0, 0, self.canvas.winfo_width(), self.canvas.winfo_height()), event.x, event.y)
        cell = self._at(self._mouse)
        if drag is not None:
            if inside:
                self.app.move_queued(drag["path"], drag["before"])
        elif pressed and pressed[3] and inside and cell and cell["path"] == pressed[0]["path"] \
                and self._part(cell) == pressed[3]:
            if pressed[3] == "cross":
                self.app.unqueue([cell["path"]])
            else:
                self._play(cell)
        if not inside:
            self._mouse = None
        self.draw()

    def _play(self, cell):
        if cell["queued"]:
            self.app.play_queued(cell["path"])
        else:
            self.app.play_path(cell["path"], self.app.queue_src)

    def _scroll(self, pixels):
        """Returns True if it moved."""
        return self.scroll.move(pixels)

    def _touchpad(self, event):
        if not self.scroll.touchpad(event) and self.block.place == "sidebar":
            self.app.side_scroll.touchpad(event)
        return "break"

    def _wheel(self, event):
        if self._scroll(-event.delta / 120 * self._step):
            self.draw()
        elif self.block.place == "sidebar":     # at its end: then the sidebar itself
            self.app.side_scroll.wheel(event)
        return "break"
