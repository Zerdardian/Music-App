"""The two small players: the mini player (a card that stays on top of other windows, while the full
player is hidden) and the pop-up that shows when the mouse is on the icon by the clock."""

import ctypes
import queue
import threading
import time
import tkinter as tk
from ctypes import wintypes
from tkinter import font as tkfont

from PIL import Image, ImageDraw, ImageTk

ICONS = "Segoe MDL2 Assets"         # Windows' own icons (Windows 10 and 11)
PREVIOUS, NEXT, VOLUME, MUTED_ICON, EXPAND, PIN, PINNED = "", "", "", "", "", "", ""
REFRESH = 200                       # ms
SNAP = 14                           # pixels from the edge of the screen where a dragged window sticks to it
MARGIN = 8
VOLUME_SECONDS = 1.5                # how long the volume shows after scrolling
SHOW_AFTER, HIDE_AFTER = 0.3, 0.4   # seconds, for the pop-up
PEEK_GRACE = 1.0                    # seconds the peeking mini player stays after the mouse has left it

_user32 = ctypes.WinDLL("user32")
_shell32 = ctypes.WinDLL("shell32")
_user32.MonitorFromPoint.argtypes, _user32.MonitorFromPoint.restype = (wintypes.POINT, wintypes.DWORD), wintypes.HMONITOR
_user32.WindowFromPoint.argtypes, _user32.WindowFromPoint.restype = (wintypes.POINT,), wintypes.HWND
_user32.GetAncestor.argtypes, _user32.GetAncestor.restype = (wintypes.HWND, wintypes.UINT), wintypes.HWND
_user32.GetWindowRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
_user32.GetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int)
_user32.SetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int, ctypes.c_long)


class _MonitorInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("screen", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD)]


def _sides(rect):
    return rect.left, rect.top, rect.right, rect.bottom


def work_area(x, y):
    """The part without the taskbar of the screen at (or nearest to) this place: left, top, right, bottom."""
    info = _MonitorInfo(size=ctypes.sizeof(_MonitorInfo))
    _user32.GetMonitorInfoW(wintypes.HMONITOR(_user32.MonitorFromPoint(wintypes.POINT(int(x), int(y)), 2)),
                            ctypes.byref(info))
    return _sides(info.work)


def mouse():
    point = wintypes.POINT()
    _user32.GetCursorPos(ctypes.byref(point))
    return point.x, point.y


def window_at(x, y):
    """The sides of the whole window (such as the taskbar) at this place, or None."""
    rect = wintypes.RECT()
    window = _user32.WindowFromPoint(wintypes.POINT(x, y))
    if not window or not _user32.GetWindowRect(_user32.GetAncestor(window, 2), ctypes.byref(rect)):
        return None
    return _sides(rect)


def clock(seconds):
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


class SmallPlayer:
    """What both have in common. The subclass says where everything goes."""

    WIDTH = HEIGHT = COVER = 0
    COVER_AT = (0, 0)
    LINE = (0, 0, 0, 0)             # left, right, top, height of the bar that shows how far the song is
    PLAY_AT, PLAY_SIZE = (0, 0), 30

    def __init__(self, app):
        self.app = app
        win = self.win = tk.Toplevel(app.root)
        win.withdraw()
        win.title("Music Player")
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        canvas = self.canvas = tk.Canvas(win, width=self.WIDTH, height=self.HEIGHT, highlightthickness=0, borderwidth=0)
        canvas.pack()
        self.fonts = {name: tkfont.Font(win, family=family, size=size) for name, family, size in (
            ("title", "Segoe UI Semibold", 11), ("text", "Segoe UI", 10), ("small", "Segoe UI", 8))}
        self.visible = False
        self.buttons = {}           # name -> (x, y, radius, command)
        self._under = None          # the button under the mouse
        self._pressed = None        # that was pressed: a button, "line", or ("move", x, y)
        self._drawn = None          # what was drawn, to see if something changed
        self._volume_until = 0.0    # the line shows the volume until then
        self._dragged = None        # where the line is dragged to (0 to 1)
        self._images = {}           # (kept, or Tk forgets them)
        self._cover = None          # (album, theme) of the cover in _images
        self._covers = queue.Queue()
        self._look_again = 0.0      # for a cover that wasn't found
        self._job = None
        canvas.bind("<Motion>", self._motion)
        canvas.bind("<Leave>", self._leave)
        canvas.bind("<ButtonPress-1>", self._press)
        canvas.bind("<B1-Motion>", self._drag)
        canvas.bind("<ButtonRelease-1>", self._release)
        win.bind("<MouseWheel>", lambda e: self.scroll_volume(5 if e.delta > 0 else -5))

    def show_at(self, x, y):
        self.win.geometry(f"{self.WIDTH}x{self.HEIGHT}+{int(x)}+{int(y)}")
        self.visible = True
        self._drawn = None
        self._volume_until = 0.0
        self.refresh()
        self.win.deiconify()
        self.win.update_idletasks()
        try:                        # round corners, on Windows 11
            ctypes.windll.dwmapi.DwmSetWindowAttribute(wintypes.HWND(int(self.win.frame(), 16)), 33,
                                                       ctypes.byref(ctypes.c_int(2)), 4)
        except (AttributeError, OSError, ValueError):
            pass
        self.win.lift()
        if self._job is None:
            self._job = self.win.after(REFRESH, self._loop)

    def hide(self):
        if self.visible:
            self.visible = False
            self._pressed = self._dragged = self._under = None
            self.win.withdraw()

    def close(self):
        self.visible = False
        self.win.destroy()

    def _loop(self):
        self._job = None
        if self.visible:
            self.refresh()
            self._job = self.win.after(REFRESH, self._loop)

    # ------------------------------------------------------------ drawing
    def refresh(self):
        app, player = self.app, self.app.player
        path = player.current if player.current in app.meta else None
        volume = self._shows_volume()
        self._take_cover(path)
        now = (path, player.is_playing, path in app.favourites, tuple(app._palette.values()), volume,
               self.extra(), player.volume == 0, path and tuple(app.meta[path][k] for k in ("title", "artist", "album")),
               self._cover)
        if now != self._drawn:
            self._drawn = now
            self.canvas.delete("all")
            self.canvas.configure(bg=app._palette["BG"])
            self.buttons = {}
            self.layout(path, app.meta.get(path))
        self._draw_line(volume)

    def extra(self):
        """More that changes how it looks."""
        return None

    def text(self, x, y, text, width, name="text", color="FG", anchor="w"):
        font = self.fonts[name]
        if font.measure(text) > width:
            while text and font.measure(text + "…") > width:
                text = text[:-1]
            text = text.rstrip() + "…"
        self.canvas.create_text(x, y, text=text, font=font, fill=self.app._palette[color], anchor=anchor)

    def button(self, name, x, y, icon, command, size=11, color="FG", radius=14, font=ICONS):
        palette = self.app._palette
        self.buttons[name] = (x, y, radius, command)
        self.canvas.create_oval(x - radius, y - radius, x + radius, y + radius, outline="", tags="back-" + name,
                                fill=palette["TRACK_BG"] if name == self._under else palette["BG"])
        self.canvas.create_text(x, y, text=icon, font=(font, size), fill=palette[color])

    def usual_buttons(self, heart, previous, next_, volume, path):
        """Each at its (x, y), and play at PLAY_AT."""
        app, palette = self.app, self.app._palette
        if path:
            liked = path in app.favourites
            self.button("heart", *heart, "" if liked else "", lambda: app.toggle_favourite([path]),
                        color="ACCENT" if liked else "FG")
        self.button("previous", *previous, PREVIOUS, app.previous)
        self.button("next", *next_, NEXT, app.next)
        self.button("volume", *volume, MUTED_ICON if app.player.volume == 0 else VOLUME, self._volume_clicked)
        x, y = self.PLAY_AT
        self.buttons["play"] = (x, y, self.PLAY_SIZE / 2, app.play_pause)
        self._images["play"] = ImageTk.PhotoImage(self._play_image(palette, app.player.is_playing), master=self.win)
        self.canvas.create_image(x, y, image=self._images["play"])

    def _play_image(self, palette, playing):
        """Drawn large and made smaller, for smooth edges."""
        size = self.PLAY_SIZE * 8
        image = Image.new("RGB", (size, size), palette["BG"])
        draw = ImageDraw.Draw(image)
        draw.ellipse((0, 0, size - 1, size - 1), fill=palette["ACCENT"])
        sign = palette["ON_ACCENT"]
        if playing:
            for left in (.34, .54):
                draw.rectangle((size * left, size * .31, size * (left + .12), size * .69), fill=sign)
        else:
            draw.polygon([(size * x, size * y) for x, y in ((.39, .28), (.39, .72), (.74, .5))], fill=sign)
        return image.resize((self.PLAY_SIZE, self.PLAY_SIZE), Image.LANCZOS)

    def draw_cover(self):
        self.canvas.create_image(*self.COVER_AT, anchor="nw", image=self._images["cover"])

    def _take_cover(self, path):
        """Show the cover of this song: read in the background, as it may be a large file."""
        app = self.app
        key = app.track_album.get(path)
        wanted = (key, app._palette["TRACK_BG"])
        while not self._covers.empty():
            found, image = self._covers.get()
            if found == wanted and image is not None:
                self._images["cover"] = ImageTk.PhotoImage(image, master=self.win)
                self._cover = (*wanted, "found")
        if self._cover == wanted and key is not None and time.monotonic() > self._look_again:
            self._cover = None              # (right after starting, the covers aren't known yet)
        if self._cover is None or self._cover[:2] != wanted:
            self._look_again = time.monotonic() + 5
            self._images["cover"] = app.covers.make_placeholder(self.COVER)
            self._cover = wanted
            if key is not None:
                def look():
                    try:
                        image = app.covers.album_image(key, self.COVER)
                    except Exception:       # (a damaged picture: the player shows its own)
                        image = None
                    self._covers.put((wanted, image))
                threading.Thread(target=look, daemon=True, name="mini-cover").start()

    def _draw_line(self, volume):
        canvas, player = self.canvas, self.app.player
        left, right, top, height = self.LINE
        length = player.length if player.current else 0
        done = player.volume if volume else min(player.position / length, 1) if length else 0
        if self._dragged is not None:
            done = self._dragged
        canvas.delete("line")
        palette = self.app._palette
        canvas.create_rectangle(left, top, right, top + height, fill=palette["TRACK_BG"], outline="", tags="line")
        if done > 0:
            canvas.create_rectangle(left, top, left + (right - left) * done, top + height, fill=palette["ACCENT"],
                                    outline="", tags="line")
        self.line_drawn(volume, length, done)

    def line_drawn(self, volume, length, done):
        pass

    # ------------------------------------------------------------ volume
    def _shows_volume(self):
        return time.monotonic() < self._volume_until

    def _volume_clicked(self):
        """The line becomes the volume; until it's clicked again, or the mouse leaves."""
        self._volume_until = 0.0 if self._shows_volume() else float("inf")
        self.refresh()

    def scroll_volume(self, amount):
        self.app.change_volume(amount)
        self._volume_until = max(self._volume_until, time.monotonic() + VOLUME_SECONDS)
        self.refresh()

    # ------------------------------------------------------------ the mouse
    def _button_at(self, x, y):
        for name, (bx, by, radius, _command) in self.buttons.items():
            if (x - bx) ** 2 + (y - by) ** 2 <= radius ** 2:
                return name
        return None

    def _on_line(self, x, y):
        left, right, top, height = self.LINE
        return left - 4 <= x <= right + 4 and top - 7 <= y <= top + height + 7

    def _motion(self, event):
        self._point_at(self._button_at(event.x, event.y))
        self.canvas.configure(cursor="hand2" if self._under or self._on_line(event.x, event.y) else "")

    def _point_at(self, name):
        palette = self.app._palette
        if name != self._under:
            for button, color in ((self._under, "BG"), (name, "TRACK_BG")):
                if button:
                    self.canvas.itemconfigure("back-" + button, fill=palette[color])
            self._under = name

    def _leave(self, event=None):
        if self._pressed is None:
            self._point_at(None)
            if self._volume_until == float("inf"):
                self._volume_until = 0.0

    def _press(self, event):
        name = self._button_at(event.x, event.y)
        if name:
            self._pressed = name
        elif self._on_line(event.x, event.y) and (self.app.player.length or self._shows_volume()):
            self._pressed = "line"
            self._drag(event)
        else:
            self._pressed = ("move", event.x_root - self.win.winfo_x(), event.y_root - self.win.winfo_y())

    def _drag(self, event):
        if self._pressed == "line":
            left, right = self.LINE[:2]
            self._dragged = max(0.0, min(1.0, (event.x - left) / (right - left)))
            if self._shows_volume():
                self._set_volume(self._dragged)
            self.refresh()
        elif isinstance(self._pressed, tuple):
            self.moved(event.x_root - self._pressed[1], event.y_root - self._pressed[2], event.x_root, event.y_root)

    def _set_volume(self, volume):
        self.app.player.volume = volume
        self.app.volume_var.set(volume * 100)

    def moved(self, x, y, mouse_x, mouse_y):
        """The window is dragged to this place."""

    def _release(self, event):
        pressed, self._pressed = self._pressed, None
        if pressed == "line":
            if not self._shows_volume() and self._dragged is not None:
                self.app.seek_fraction(self._dragged)
            self._dragged = None
        elif pressed in self.buttons and pressed == self._button_at(event.x, event.y):
            self.buttons[pressed][3]()
        if self.visible:
            self.refresh()


class MiniPlayer(SmallPlayer):
    """The card. Shown instead of the full player."""

    WIDTH, HEIGHT, COVER, COVER_AT = 340, 150, 84, (12, 12)
    LINE = (12, 328, 112, 4)
    PLAY_AT = (232, 87)

    def __init__(self, app):
        super().__init__(app)
        win = self.win
        win.protocol("WM_DELETE_WINDOW", app.show_window)
        for keys, action in (("<space>", app.play_pause), ("<Control-Right>", app.next), ("<Control-Left>", app.previous),
                             ("<Right>", lambda: app.seek_relative(5)), ("<Left>", lambda: app.seek_relative(-5)),
                             ("<Control-Up>", lambda: self.scroll_volume(5)),
                             ("<Control-Down>", lambda: self.scroll_volume(-5)),
                             ("<Control-l>", self._like), ("<Control-m>", app.show_window)):
            win.bind(keys, lambda e, a=action: a())
        self.canvas.bind("<Double-Button-1>", self._double)
        self.canvas.bind("<Button-3>", self._menu)
        self._in_taskbar = False
        self.peeking = False            # shown for a while by the Stream Deck key (see peek)
        self._peek_until = 0.0
        self._peek_job = None

    def _like(self):
        if self.app.player.current:
            self.app.toggle_favourite([self.app.player.current])

    def _place(self):
        """Where it goes: where it was left, always completely on a screen (the one it was on may be gone)."""
        place = self.app.mini_place
        left, top, right, bottom = work_area(0, 0)
        x, y = place.get("x"), place.get("y")
        if not (isinstance(x, int) and isinstance(y, int)):
            x, y = right - self.WIDTH - MARGIN, bottom - self.HEIGHT - MARGIN
        left, top, right, bottom = work_area(x + self.WIDTH // 2, y + self.HEIGHT // 2)
        return max(left, min(x, right - self.WIDTH)), max(top, min(y, bottom - self.HEIGHT))

    def show(self):
        self._stop_peek()
        x, y = self._place()
        self.win.attributes("-topmost", self.on_top)
        self.show_at(x, y)
        if not self._in_taskbar:
            # Windows leaves windows without a title bar out of the taskbar, unless told otherwise.
            self._in_taskbar = True
            window = int(self.win.frame(), 16)
            style = _user32.GetWindowLongW(window, -20)
            self.win.withdraw()
            _user32.SetWindowLongW(window, -20, style & ~0x80 | 0x40000)
            self.win.deiconify()
        self.win.focus_force()

    # ------------------------------------------------------------ peeking (the Stream Deck key)
    def peek(self, seconds):
        """Show it for a while, on top but without taking the keyboard from what you're doing, and
        hide it again then, unless the mouse is on it: it stays while you use it."""
        self.peeking = True
        self._peek_until = time.monotonic() + seconds
        self.win.attributes("-topmost", True)
        self.show_at(*self._place())
        if self._peek_job is None:
            self._peek_job = self.win.after(REFRESH, self._peek_step)

    def _peek_step(self):
        self._peek_job = None
        if not (self.peeking and self.visible):
            self.peeking = False
            return
        now, spot = time.monotonic(), mouse()
        x, y = self.win.winfo_x(), self.win.winfo_y()
        if x <= spot[0] < x + self.WIDTH and y <= spot[1] < y + self.HEIGHT or self._pressed is not None:
            self._peek_until = max(self._peek_until, now + PEEK_GRACE)
        if now >= self._peek_until:
            self.end_peek()
            return
        self._peek_job = self.win.after(REFRESH, self._peek_step)

    def end_peek(self):
        """Gone again (only when it was peeking: the mini player that's open as the player stays)."""
        if self.peeking:
            self._stop_peek()
            self.hide()

    def _stop_peek(self):
        self.peeking = False
        if self._peek_job is not None:
            self.win.after_cancel(self._peek_job)
            self._peek_job = None
        self.win.attributes("-topmost", self.on_top)

    def hide(self):
        if self.peeking:
            self._stop_peek()
        super().hide()

    @property
    def on_top(self):
        return self.app.mini_place.get("top", True) is not False

    def update_on_top(self):
        """The setting changed."""
        self.win.attributes("-topmost", self.on_top)

    @property
    def pinned(self):
        """It can't be dragged to another place."""
        return self.app.mini_place.get("pinned") is True

    def toggle_pinned(self):
        self.app.mini_place["pinned"] = not self.pinned
        self.app._save_state()
        self.refresh()

    def extra(self):
        return self.pinned

    def layout(self, path, song):
        self.draw_cover()
        self.text(110, 24, song["title"] if song else "Nothing playing", 168, "title")
        if song:
            self.text(110, 44, song["artist"] or "Unknown artist", 218, color="MUTED")
            self.text(110, 62, song["album"] or "", 218, color="MUTED")
        self.button("pin", 294, 20, PINNED if self.pinned else PIN, self.toggle_pinned, 9,
                    "ACCENT" if self.pinned else "MUTED", 12)
        self.button("full", 320, 20, EXPAND, self.app.show_window, 9, "MUTED", 12)
        self.usual_buttons((122, 87), (196, 87), (268, 87), (306, 87), path)

    def line_drawn(self, volume, length, done):
        canvas, color, font = self.canvas, self.app._palette["MUTED"], self.fonts["small"]
        position = done * length if self._dragged is not None else min(self.app.player.position, length)
        texts = ("Volume", f"{round(self.app.player.volume * 100)}%") if volume else (clock(position), clock(length))
        canvas.create_text(12, 133, text=texts[0], anchor="w", fill=color, font=font, tags="line")
        canvas.create_text(328, 133, text=texts[1], anchor="e", fill=color, font=font, tags="line")

    def moved(self, x, y, mouse_x, mouse_y):
        if self.pinned:
            return
        left, top, right, bottom = work_area(mouse_x, mouse_y)
        for edge in (left, right - self.WIDTH):
            if abs(x - edge) < SNAP:
                x = edge
        for edge in (top, bottom - self.HEIGHT):
            if abs(y - edge) < SNAP:
                y = edge
        self.win.geometry(f"+{x}+{y}")
        self.app.mini_place.update(x=x, y=y)        # (saved along with everything else)

    def _double(self, event):
        self._press(event)              # (two quick clicks on a button are just two clicks)
        if not self._button_at(event.x, event.y) and not self._on_line(event.x, event.y):
            self.app.show_window()

    def _menu(self, event):
        palette = self.app._palette
        menu = tk.Menu(self.win, tearoff=0, bg=palette["PANEL"], fg=palette["FG"], activebackground=palette["TRACK_BG"],
                       activeforeground=palette["FG"], selectcolor=palette["ACCENT"])
        menu.add_command(label="Show the full player", command=self.app.show_window)
        self._pin_var = tk.BooleanVar(self.win, self.pinned)
        menu.add_checkbutton(label="Pin in this place", variable=self._pin_var, command=self.toggle_pinned)
        menu.add_separator()
        menu.add_command(label="Quit", command=self.app.on_close)
        if self.peeking:
            self._peek_until = float("inf")     # (not gone while its menu is open)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            if self.peeking:
                self._peek_until = time.monotonic() + PEEK_GRACE


class TrayPopup(SmallPlayer):
    """The bar that shows while the mouse is on the icon by the clock (or on the bar itself)."""

    WIDTH, HEIGHT, COVER, COVER_AT = 460, 64, 48, (8, 6)
    LINE = (0, 460, 60, 4)
    PLAY_AT = (332, 30)

    def __init__(self, app):
        super().__init__(app)
        self._since = None          # when the mouse came to the icon
        self._spot = None           # where the mouse was then
        self._last = 0.0            # when it was last on the icon or the bar
        self._clicked = 0.0         # the last click on the icon that was seen

    def layout(self, path, song):
        self.draw_cover()
        self.text(66, 20, song["title"] if song else "Nothing playing", 172, "title")
        if song:
            self.text(66, 40, song["artist"] or "Unknown artist", 172, color="MUTED")
        self.usual_buttons((262, 30), (296, 30), (368, 30), (404, 30), path)
        self.button("full", 438, 30, EXPAND, self._full, 10)

    def _full(self):
        self.hide()
        self.app.show_window()

    def step(self, tray):
        """Called many times per second: is the mouse on the icon?"""
        now, spot = time.monotonic(), mouse()
        if tray.clicked != self._clicked:           # its menu opens, or the player
            self._clicked = tray.clicked
            self._since, self._spot = now, spot
            self.hide()
            self._wait = True
        icon = tray.place()
        on_icon = now - tray.pointed < 0.25 or self._since is not None and (
            icon[0] <= spot[0] < icon[2] and icon[1] <= spot[1] < icon[3] if icon
            else abs(spot[0] - self._spot[0]) < 12 and abs(spot[1] - self._spot[1]) < 12)
        if not on_icon:
            self._since, self._wait = None, False
        elif self._since is None:
            self._since, self._spot = now, spot
        if self.visible:
            x, y = self.win.winfo_x(), self.win.winfo_y()
            # (With some room around it, to get from the icon to the bar.)
            on_bar = x - 12 <= spot[0] < x + self.WIDTH + 12 and y - 12 <= spot[1] < y + self.HEIGHT + 24
            if on_icon or on_bar or self._pressed is not None:
                self._last = now
            elif now - self._last > HIDE_AFTER:
                self.hide()
        elif on_icon and not self._wait and now - self._since > SHOW_AFTER:
            self._last = now
            self.show_at(*self.best_place(icon or (*spot, *spot), window_at(*spot)))

    _wait = False                   # clicked: not again before the mouse has left

    def best_place(self, icon, bar):
        """Next to the taskbar (or the pop-up with the hidden icons), as close to the icon as possible."""
        left, top, right, bottom = work_area(icon[0], icon[1])
        x, y = (icon[0] + icon[2] - self.WIDTH) // 2, icon[1] - self.HEIGHT - MARGIN
        if bar is not None:
            if bar[3] - bar[1] > 2 * (bar[2] - bar[0]):         # a taskbar at the side
                x = bar[2] + MARGIN if bar[0] < (left + right) / 2 - self.WIDTH else bar[0] - self.WIDTH - MARGIN
                y = (icon[1] + icon[3] - self.HEIGHT) // 2
            elif bar[1] <= top:                                 # or at the top
                y = bar[3] + MARGIN
            else:
                y = bar[1] - self.HEIGHT - MARGIN
        return (max(left + MARGIN, min(x, right - self.WIDTH - MARGIN)),
                max(top + MARGIN, min(y, bottom - self.HEIGHT - MARGIN)))
