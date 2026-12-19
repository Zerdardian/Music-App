"""OBS overlay plugin: the song that's playing, as a browser source for OBS.

    server.py     gives OBS the page and what's playing
    overlay.html  the page: how it looks, and when it shows
    countdown.html  the same for the countdown to the start of the stream: a source of its own
    styling.py    the user's own CSS or SCSS
    window.py     the window: the link for OBS, the choices, and the styling
"""

import io
import os
import pathlib
import time

from .server import Server
from .styling import Styling, installed
from .window import PAGES, OverlayWindow

DEFAULTS = {"port": 8767,
            "layout": "bar",        # bar, card or words
            "side": "left",         # left or right
            "colors": "cover",      # cover, dark or light
            "opacity": 90,          # of the background, in %
            "seconds": 0,           # show for this long when a song starts; 0 = all the time
            "paused": False,        # also show while paused
            "progress": True,
            "requester": True,      # who requested the song (from the Twitch plugin)
            "picture": True,        # and their profile picture
            "example": False,       # an example request in the preview (never in OBS)
            "own_style": True,      # use the user's own styling (see styling.py)
            # The countdown to the start of the stream ("Starting soon" in the player)
            "countdown": False,
            "countdown_text": "Stream starts in",
            "countdown_end": "Starting now!",
            "countdown_side": "center",     # left, center or right
            "countdown_back": 90,           # like opacity
            "countdown_bar": True,
            "countdown_own_style": True}
OVER = 30                           # seconds that the text at the end shows
LOOK = ("layout", "side", "opacity", "seconds", "paused", "progress", "picture", "example")
DARK = {"text": "#ffffff", "soft": "#ffffffb8", "accent": "#1db954", "back": "18 20 26"}
LIGHT = {"text": "#15171c", "soft": "#15171cb8", "accent": "#12823b", "back": "248 248 250"}
COVER = 512                         # pixels
# OBS gets this small file instead of the page itself: if OBS is opened before the player, it tries a
# page only now and then (after a while, minutes apart), and this looks every second.
WAITING = """<!DOCTYPE html>
<meta charset="utf-8">
<title>%(title)s</title>
<script>
(async () => {
  for (;;) {
    try {
      await fetch("%(page)s", { mode: "no-cors", cache: "no-store" });
      location.replace("%(page)s");
      return;
    } catch { await new Promise(done => setTimeout(done, 1000)); }
  }
})();
</script>
"""


def from_cover(accent):
    """The colours for an overlay that suits a cover with this accent colour ("#rrggbb")."""
    rgb = [int(accent[i:i + 2], 16) for i in (1, 3, 5)]
    return {**DARK, "accent": accent, "back": " ".join(str(round(d + (c - d) * 0.22)) for c, d in zip(rgb, (12, 13, 18)))}


class Overlay:
    def __init__(self, api):
        self.api = api
        self.settings = {**DEFAULTS, **api.load_settings({})}
        self.window = None
        self.server = Server()
        self._song = None           # path of the song the state is about
        # These numbers go up with each change, so the page sees it. The page in OBS stays open when
        # the player restarts, so they never start from the same number again.
        start = int(time.time())
        self._number = start        # of the song
        self._picture = start       # of the profile picture
        self._style = start         # of the user's styling
        self._started = 0.0
        self._count_style = start   # of the styling of the countdown
        self._counted = None        # the last countdown: {"left", "end", "began"}
        self._cover = 0             # 0 = no cover (yet), else it goes up when there's a new one
        self._accent = None         # the cover's colour, if it has a clear one
        self.styling = Styling(api, self._styled)
        self.count_styling = Styling(api, self._styled, "countdown.scss")
        self._make_link()
        api.on("song_started", self._song_started)
        self._update()
        self._listen()
        self._tick()

    @property
    def page(self):
        return f"http://127.0.0.1:{self.settings['port']}/"

    @property
    def count_page(self):
        return self.page + "countdown"

    def _make_link(self):
        """The links for OBS: to the files that wait for the player, or else to the pages themselves."""
        self.link = self._link("overlay.html", self.page, "Now playing")
        self.count_link = self._link("countdown.html", self.count_page, "Countdown")

    def _link(self, file, page, title):
        path = os.path.join(self.api.data_dir, file)
        try:
            os.makedirs(self.api.data_dir, exist_ok=True)
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(WAITING % {"page": page, "title": title})
            return pathlib.Path(os.path.abspath(path)).as_uri()
        except (OSError, ValueError) as exc:
            self.api.log(f"can't make the file for OBS: {exc!r}")
            return page

    def change(self, **settings):
        self.settings.update(settings)
        self.api.save_settings(self.settings)
        if "port" in settings:
            self.server.stop()
            self.server.start(self.settings["port"])
            self._make_link()
        if "own_style" in settings or "countdown_own_style" in settings:
            self._styled()
        self._update()

    def _styled(self):
        for style in (self.styling, self.count_styling):
            if style.needs_sass and not style.installing and installed():       # (added for the other one)
                style.again()
        css = self.styling.css if self.settings["own_style"] else ""
        if css != self.server.style:
            self.server.style = css
            self._style += 1
        css = self.count_styling.css if self.settings["countdown_own_style"] else ""
        if css != self.server.countdown_style:
            self.server.countdown_style = css
            self._count_style += 1
        if self.window is not None:
            self.window.refresh_styling()

    def _listen(self):
        """Start the server; if the port is taken, try again now and then."""
        if not self.server.running:
            if not self.server.start(self.settings["port"]):
                self.api.log(f"port {self.settings['port']} is used by another program")
            if self.window is not None:
                self.window.refresh()
        self.api.after(10000, self._listen)

    # ------------------------------------------------------------ what's playing
    def _tick(self):
        self._update()
        self.api.after(200, self._tick)

    def _song_started(self, song):
        self._new_song(song["path"])        # also if it's the same song again

    def _new_song(self, path):
        self._song, self._started = path, time.monotonic()
        self._number += 1
        self._cover, self._accent = 0, None
        self.server.cover = (self._number, None)
        if path is not None:
            self._find_cover(self._number, path)

    def _find_cover(self, number, path, tries=3):
        def work():
            image = self.api.cover(path, COVER)
            if image is None:
                return None
            file = io.BytesIO()
            image.convert("RGB").save(file, "PNG")
            return file.getvalue(), self.api.cover_color(image)

        def done(found, error):
            if number != self._number:
                return
            if found is not None:
                self.server.cover = (number, found[0])
                self._accent = found[1]
                self._cover = number
                self._update()
            elif error is None and tries > 1:       # covers are still being looked up after starting
                self.api.after(3000, lambda: number == self._number and self._find_cover(number, path, tries - 1))
        self.api.run_in_background(work, done)

    def _update(self):
        song = self.api.current_song()
        path = song["path"] if song else None
        if path != self._song:
            self._new_song(path)
        choice = self.settings["colors"]
        colors = LIGHT if choice == "light" else DARK
        if choice == "cover" and self._accent:
            colors = from_cover(self._accent)
        state = {"song": song is not None, "id": self._number, "cover": self._cover, "colors": colors,
                 "style": self._style,
                 "look": {key: self.settings[key] for key in LOOK}}
        request = self.api.shared("twitch", "request", False)       # False: that plugin isn't on
        state["look"]["requester"] = self.settings["requester"] and request is not False
        if not request or request["path"] != path:
            request = {"user": "", "picture": None}
        if request["picture"] != self.server.picture:
            self.server.picture = request["picture"]
            self._picture += 1
        if song is not None:
            state.update(title=song["title"], artist=song["artist"], length=song["length"],
                         position=round(song["position"], 2), playing=song["playing"],
                         age=round(time.monotonic() - self._started, 1),
                         requester=request["user"],
                         picture=self._picture if request["picture"] else 0)
        self.server.state = state
        self._count(colors)

    def _count(self, colors):
        """What the countdown shows. After it, the other text for a while; nothing when it was stopped."""
        now, soon, last = time.time(), self.api.starting_soon, self._counted
        if soon is not None:
            self._counted = last = soon
        elif last is not None and (last["left"] > 1 or now - last["end"] > OVER):
            self._counted = last = None
        state = {"on": False, "style": self._count_style, "colors": colors,
                 "look": {key: self.settings["countdown_" + key] for key in ("text", "end", "side", "back", "bar")}}
        if last is not None:
            left = max(0.0, last["end"] - now)
            state.update(on=self.settings["countdown"], left=round(left, 2), over=left <= 0 and now - last["end"] <= OVER,
                         whole=round(last["end"] - last["began"], 2))
            if left <= 0 and now - last["end"] > OVER:
                state["on"] = False
        self.server.countdown = state

    # ------------------------------------------------------------ its pages in Settings
    def open(self):
        self.api.open_settings(OverlayWindow.last_page)

    def make_pages(self, host):
        self.window = OverlayWindow(self, host)
        return self.window

    def close(self):
        self.server.stop()
        if self.window is not None:
            self.window.closed()
        self.styling.save()
        self.count_styling.save()


_plugin = None


def activate(api):
    global _plugin
    _plugin = Overlay(api)
    api.add_settings(PAGES, _plugin.make_pages)


def deactivate(api):
    if _plugin is not None:
        _plugin.close()
