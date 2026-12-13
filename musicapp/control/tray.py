"""The icon in the Windows system tray (the area by the clock).

The icon shows if the music is playing or paused (and the logo if neither); pointing at it shows
the song, and its menu (right-click) controls the player. Clicking it shows the window. The icon runs on its own
thread; menu clicks are queued and handled by the app on the window's thread
(see `commands`), the same way as Stream Deck commands.
"""

import queue
import threading

try:
    import pystray
    from PIL import Image, ImageDraw
except ImportError:   # pystray not installed: no tray icon
    pystray = None


PLAYING, PAUSED = "playing", "paused"
COLORS = {PLAYING: "#1db954", PAUSED: "#8b919d"}


def status_icon(status):
    """A circle with a play or pause sign. It fills the icon: it's only 16 pixels on most screens."""
    size = 256
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.ellipse((0, 0, size - 1, size - 1), fill=COLORS[status])
    if status == PLAYING:
        draw.polygon(((88, 56), (88, 200), (208, 128)), fill="white")
    else:
        draw.rectangle((72, 64, 111, 191), fill="white")
        draw.rectangle((144, 64, 183, 191), fill="white")
    return image.resize((64, 64), Image.LANCZOS)


class Tray:
    def __init__(self, icon_path):
        self.commands = queue.Queue()     # "show", "quit", "play_pause", "next", "previous", "favourite"
        self._icon_path = icon_path
        self._icon = None
        self._logo = None
        self._status = None               # what the icon shows: PLAYING, PAUSED or None (the logo)
        self._state = {"title": "Nothing playing", "playing": False, "loaded": False, "favourite": False}

    @staticmethod
    def available():
        return pystray is not None

    def start(self):
        """Show the icon. Returns False if that isn't possible here."""
        if pystray is None or self._icon is not None:
            return self._icon is not None
        try:
            image = Image.open(self._icon_path)
        except OSError:
            image = Image.new("RGBA", (64, 64), (29, 185, 84, 255))
        self._logo, self._status = image, None
        item, send = pystray.MenuItem, self._send
        menu = pystray.Menu(
            item(lambda i: self._state["title"], None, enabled=False),
            pystray.Menu.SEPARATOR,
            item(lambda i: "Pause" if self._state["playing"] else "Play", send("play_pause")),
            item("Next", send("next"), enabled=lambda i: self._state["loaded"]),
            item("Previous", send("previous"), enabled=lambda i: self._state["loaded"]),
            item(lambda i: "Remove from Favourites" if self._state["favourite"] else "Add to Favourites",
                 send("favourite"), enabled=lambda i: self._state["loaded"]),
            pystray.Menu.SEPARATOR,
            item("Show Music Player", send("show"), default=True),   # also: clicking the icon
            item("Quit", send("quit")),
        )
        self._icon = pystray.Icon("MusicPlayer", image, "Music Player", menu)
        threading.Thread(target=self._run, daemon=True).start()
        return True

    def _run(self):
        try:
            self._icon.run()
        except Exception:
            self._icon = None

    def _send(self, command):
        return lambda icon, item: self.commands.put(command)

    def show_status(self, status):
        """Change the icon: PLAYING, PAUSED, or None for the logo."""
        if self._icon is None or status == self._status:
            return
        try:
            self._icon.icon = status_icon(status) if status else self._logo
            self._status = status
        except Exception:
            pass                          # (tried again a moment later)

    def update(self, title, playing, loaded, favourite, tooltip):
        """What's playing, for the menu and the tooltip. Cheap when nothing changed."""
        state = {"title": title, "playing": playing, "loaded": loaded, "favourite": favourite}
        if self._icon is None or (state == self._state and getattr(self, "_tooltip", None) == tooltip):
            return
        self._state = state
        self._tooltip = tooltip
        try:
            self._icon.title = tooltip[:127]      # Windows' limit for tray tooltips
            self._icon.update_menu()
        except Exception:
            pass

    def notify(self, title, message):
        """A Windows notification from the tray icon."""
        if self._icon is None:
            return
        try:
            self._icon.notify(message or " ", title)
        except Exception:
            pass

    def poll(self):
        out = []
        while True:
            try:
                out.append(self.commands.get_nowait())
            except queue.Empty:
                return out

    @property
    def running(self):
        return self._icon is not None

    def stop(self):
        icon, self._icon = self._icon, None
        if icon is not None:
            try:
                icon.stop()
            except Exception:
                pass
