"""The icon in the Windows system tray (the area by the clock).

It shows what's playing when you point at it, and its menu (right-click)
controls the player. Clicking it shows the window. The icon runs on its own
thread; menu clicks are queued and handled by the app on the window's thread
(see `commands`), the same way as Stream Deck commands.
"""

import queue
import threading

try:
    import pystray
    from PIL import Image
except ImportError:   # pystray not installed: no tray icon
    pystray = None


class Tray:
    def __init__(self, icon_path):
        self.commands = queue.Queue()     # "show", "quit", "play_pause", "next", "previous", "favourite"
        self._icon_path = icon_path
        self._icon = None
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
