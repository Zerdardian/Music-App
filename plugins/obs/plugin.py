"""OBS overlay plugin: the song that's playing, as a browser source for OBS.

    server.py     gives OBS the page and what's playing
    overlay.html  the page: how it looks, and when it shows
    links.py      what can be in a link for OBS: ?look=ring&style=neon
    countdown.html  the same for the countdown to the start of the stream, or a break: a source of its own
    big.html      the same for the big screen: the song and the countdown on a whole screen
    chat.html     the chat, and one message of it, large, for Stream helper; see chat.py
    wall.html     the emote wall of Stream helper: emotes of chat over the screen; see wall.py
    league.html   League of Legends for Stream helper: the rank card, the KDA or one line; see league.py
    queue.html    the same for the songs that come next; queue.py has what's in it
    slides.html   the same for a slideshow of the screenshots of Stream helper during a break; see slides.py
    clips.html    clips of Twitch for Stream helper (during a break, a shoutout); see clips.py
    alert.html    the same for alerts of other plugins, such as a sound; see alerts.py. variations.py has the ways it can look, and
                  alertdraw.py draws them for Settings
    styles.py     the styles to choose from
    styling.py    the user's own CSS or SCSS, on top of that
    scenes.py     the music follows the scenes in OBS; connection.py talks to OBS
    golive.py     “Starting soon…” can start the stream in OBS
    switching.py  going to another scene in OBS by itself
    window.py     the pages in Settings: the links for OBS, the choices, and the styling; pages.py has Scenes and Styles
"""

import io
import os
import pathlib
import time

from .alerts import Alerts
from .chat import ChatBox
from .wall import EmoteWall
from .league import LeagueSource
from .effects import Effects
from .golive import GoLive
from .eventlist import EventList
from .polls import PollBox
from .goals import GoalSources
from .credits import CreditsSource
from .slides import SlidesSource
from .clips import ClipsSource
from .queue import Queue
from .scenes import Scenes
from .server import Server
from .links import find
from .styles import PARTS, STYLE_OF, Styles, with_own
from .styling import Styling, installed
from .switching import Switches
from .variations import clean
from .window import PAGES, STYLING, OverlayWindow

DEFAULTS = {"port": 8767,
            "dock_big": False,      # the docks in OBS with bigger buttons (?big=1)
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
            "countdown_look": "card",       # see links.py
            "countdown_beat": True,         # in the last minute
            "countdown_sign": "Soon",       # on the Banner, and the same for a break
            "countdown_sign_break": "Break",
            "countdown_own_style": True,
            # Moving bars with the song (1.14.0), measured by the player (api.measure_music)
            "bars": False,          # in Now playing (the song source)
            "big_bars": True,       # along the bottom of the big screen (the look and the rest are shared)
            "bars_look": "bars",    # one of BARS
            "bars_where": "under",  # under the song, or behind it (a ring is always around the cover)
            "bars_count": 24,
            "bars_motion": "smooth",        # lively, smooth or calm
            "bars_color": "cover",  # cover (its accent colour), white, or own
            "bars_own": "#ff9a5b",  # that own colour
            "bars_fall": True,      # they fall down when the music pauses (else they stay as they were)
            "bars_alone": False,    # also the source /bars, on its own
            # Likes from chat (from the Twitch plugin)
            "likes": True,
            "liker": True,          # say who it was
            # The queue
            "queue_layout": "list",     # one of links.QUEUE
            "queue_order": "down",      # down, or up: the list starts at the bottom
            "queue_songs": 5,
            "queue_what": "all",        # all, queued: only Up next, or requests: only those
            "queue_side": "left",       # left or right
            "queue_back": 90,           # like opacity
            "queue_title": "Up next",
            "queue_covers": True,
            "queue_who": True,          # who requested it
            "queue_how": True,          # how to request a song
            "queue_only": False,        # only while there are requests
            "queue_open": True,         # it stays while viewers can request songs, also without songs
            "queue_empty": "No songs waiting yet",      # what it says then
            "queue_own_style": True,
            # The big screen
            "big_count": True, "big_album": True, "big_likes": True,
            "big_look": "side",     # one of links.BIG
            "big_back": "cover",    # cover (blurred), color (of the cover), dark or none
            "big_next": False,      # Up next on the big screen (1.8.0)
            "big_next_where": "right",      # right or bottom
            "big_next_songs": 3,
            "big_next_what": "all",         # as queue_what
            "big_next_who": True,
            "big_next_how": True,           # “!sr to request a song” while requests are open
            "big_own_style": True,
            "alert_own_style": True,    # (its choices are those of the plugin that shows it)
            "events_own_style": True,   # the same for the alerts of Stream helper (follows, subs, …)
            "leaguealerts_own_style": True,     # and for its alerts of League of Legends (/league/alerts)
            "eventlist_own_style": True,    # and for its list of what happened (/events/list)
            "chat_own_style": True,     # for the chat of Stream helper
            "poll_own_style": True,     # and for its polls and predictions
            "goal_own_style": True,     # and for its goals (/goal/1, …)
            "credits_own_style": True,  # and for its credits
            "wall_own_style": True,     # and for its emote wall (the combo)
            # The source for League of Legends (from Stream helper), see league.py
            "league_card": "standard",  # one of league.CARDS
            "league_queue": "auto",     # one of league.QUEUES
            "league_emblems": "riot",   # Riot's, or our own
            "league_who": True,         # the profile icon and Riot ID under the rank
            "league_champions": "dd",   # pictures from Data Dragon, or only the name
            "league_own_style": True,
            "variations": [],       # the user's own ones of an alert, see variations.py
            "style": "standard",    # for all of them, see styles.py
            **dict.fromkeys(STYLE_OF, ""),      # one for only the song, the countdown, …
            # The music follows the scenes in OBS, see scenes.py
            "soon_stream": "no",    # “Starting soon” also starts the stream: no, now or end, see golive.py
            "switch_soon": "", "switch_start": "", "switch_break": "",      # scenes to go to, see switching.py
            "mute_mic": "", "mic_muted": "",     # a microphone muted during “Starting soon…” and breaks; the one that we muted, see switching.py
            "scenes_on": False,
            "scenes_port": 4455,
            "scenes_live": False,   # only while streaming
            "scenes_back": True,    # go back to the music from before a scene with its own list
            "scenes": {},           # name -> what it does
            "undo": []}             # what effects.py still has to put back in OBS
# part of a style -> page of the server, and the setting that turns the user's own CSS on
PAGE_OF = {"song": "", "countdown": "countdown", "queue": "queue", "big": "big", "alert": "alert", "events": "events", "eventlist": "eventlist",
           "chat": "chat", "poll": "poll", "credits": "credits", "league": "league", "leaguealerts": "leaguealerts", "wall": "wall", "goal": "goal"}      # (the page with one message, "chatone", has the CSS of "chat")
OWN = {"song": "own_style", "countdown": "countdown_own_style", "queue": "queue_own_style", "big": "big_own_style",
       "alert": "alert_own_style", "events": "events_own_style",
       "eventlist": "eventlist_own_style", "chat": "chat_own_style", "poll": "poll_own_style",
       "credits": "credits_own_style", "league": "league_own_style", "leaguealerts": "leaguealerts_own_style",
       "wall": "wall_own_style", "goal": "goal_own_style"}
LOOKS_LIKE = {"events": "alert", "leaguealerts": "alert", "eventlist": "queue", "chat": "queue", "poll": "queue", "credits": "queue", "goal": "queue"}     # which part of a style those get
OVER = 30                           # seconds that the text at the end shows
LOOK = ("layout", "side", "opacity", "seconds", "paused", "progress", "picture", "example")
BARS = ("bars", "mirrored", "wave", "ring")
BARS_FOR = {"song": "bars", "big": "big_bars", "alone": "bars_alone"}     # which tick each place has
BARS_PAGE = {"song": "", "big": "big", "alone": "bars"}                   # and its page
BARS_WAIT = 10.0        # seconds: measuring stops this long after no source with bars is watched
DARK = {"text": "#ffffff", "soft": "#ffffffb8", "accent": "#1db954", "back": "18 20 26"}
LIGHT = {"text": "#15171c", "soft": "#15171cb8", "accent": "#12823b", "back": "248 248 250"}
COVER = 800                         # pixels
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
      location.replace("%(page)s" + location.search);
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
        self.settings["variations"] = clean(self.settings["variations"])
        self.window = None
        self.server = Server()
        self._song = None           # path of the song the state is about
        # These numbers go up with each change, so the page sees it. The page in OBS stays open when
        # the player restarts, so they never start from the same number again.
        start = int(time.time())
        self._number = start        # of the song
        self._picture = start       # of the profile picture
        self._styles = dict.fromkeys((*PARTS, "events", "eventlist", "chat", "poll", "credits", "league", "leaguealerts", "wall", "goal"), start)      # of the styling of each page
        self._started = 0.0
        self._counted = None        # the last countdown: {"left", "end", "began"}
        self._cover = 0             # 0 = no cover (yet), else it goes up when there's a new one
        self._accent = None         # the cover's colour, if it has a clear one
        self.styling = Styling(api, self._styled)
        self.count_styling = Styling(api, self._styled, "countdown.scss")
        self.big_styling = Styling(api, self._styled, "big.scss")
        self.queue_styling = Styling(api, self._styled, "queue.scss")
        self.alert_styling = Styling(api, self._styled, "alert.scss")
        self.events_styling = Styling(api, self._styled, "events.scss")
        self.leaguealerts_styling = Styling(api, self._styled, "leaguealerts.scss")
        self.eventlist_styling = Styling(api, self._styled, "eventlist.scss")
        self.chat_styling = Styling(api, self._styled, "chat.scss")
        self.poll_styling = Styling(api, self._styled, "poll.scss")
        self.credits_styling = Styling(api, self._styled, "credits.scss")
        self.league_styling = Styling(api, self._styled, "league.scss")
        self.wall_styling = Styling(api, self._styled, "wall.scss")
        self.goal_styling = Styling(api, self._styled, "goal.scss")
        self.queue = Queue(self)
        self.colors = DARK
        self.alerts = Alerts(self)
        self.events = Alerts(self, "events")
        self.league_alerts = Alerts(self, "leaguealerts")
        self.styles = Styles(api)
        self.server.style_for = self._style_for
        self.server.emblem = lambda tier: self.league.pictures.emblem(tier) if hasattr(self, "league") else None
        self._styled()
        self._make_link()
        api.share("alerts", self.alerts)
        api.share("events", self.events)
        api.share("league_alerts", self.league_alerts)
        self.event_list = EventList(self)
        self.chat = ChatBox(self)
        api.share("chat", self.chat)
        self.wall = EmoteWall(self)
        api.share("wall", self.wall)
        self.wall_changed()
        self.league = LeagueSource(self)
        api.share("league", self.league)
        self.league_changed()
        self.poll = PollBox(self)
        api.share("polls", self.poll)
        self.goals = GoalSources(self)
        api.share("goals", self.goals)
        self.credits = CreditsSource(self)
        api.share("credits", self.credits)
        self.slides = SlidesSource(self)
        api.share("slides", self.slides)
        self.clips = ClipsSource(self)
        api.share("clips", self.clips)
        api.share("event_list", self.event_list)
        api.on("song_started", self._song_started)
        self.effects = Effects(self)
        api.share("effects", self.effects)
        self.scenes = Scenes(self)
        self.switches = Switches(self)
        self.golive = GoLive(self)
        api.add_remote(read=self.remote_read)
        self.server.levels = api.music_levels if hasattr(api, "music_levels") else None
        self._measure()
        self._update()
        self._listen()
        self._tick()

    def remote_read(self, params):
        """For the Break & countdown dock (dock=break, see dock_break.html): what this plugin adds to a countdown or a break.
        clip: the clip that plays in the source Clips ({title, by}, or None); mic: the microphone muted for now ("" if none);
        golive: Starting soon starts the stream in OBS when it ends."""
        if params.get("dock") != "break":
            return {"ok": False, "error": "unknown dock"}
        state = self.clips._state
        clip = state.get("clip") if state.get("on") and not state.get("shout") else None
        return {"clip": clip and {"title": clip["title"], "by": clip["by"]}, "mic": self.settings["mic_muted"] or "",
                "golive": self.golive._plan == "end" and not self.scenes.streaming}

    @property
    def page(self):
        return f"http://127.0.0.1:{self.settings['port']}/"

    @property
    def count_page(self):
        return self.page + "countdown"

    @property
    def big_page(self):
        return self.page + "big"

    @property
    def queue_page(self):
        return self.page + "queue"

    @property
    def chat_page(self):
        return self.page + "chat"

    def _make_link(self):
        """The links for OBS: to the files that wait for the player, or else to the pages themselves."""
        self.link = self._link("overlay.html", self.page, "Now playing")
        self.count_link = self._link("countdown.html", self.count_page, "Countdown")
        self.big_link = self._link("big.html", self.big_page, "Big screen")
        self.queue_link = self._link("queue.html", self.queue_page, "Queue")
        self.alert_link = self._link("alert.html", self.page + "alert", "Alerts")
        self.events_link = self._link("events.html", self.page + "events", "Alerts of Stream helper")
        self.league_alerts_link = self._link("leaguealerts.html", self.page + "league/alerts", "League alerts of Stream helper")
        self.eventlist_link = self._link("eventlist.html", self.page + "events/list", "Events of Stream helper")
        self.chat_link = self._link("chat.html", self.chat_page, "Chat")
        self.chatone_link = self._link("chatone.html", self.chat_page + "/one", "One message of the chat")
        self.wall_link = self._link("wall.html", self.chat_page + "/wall", "Emote wall")
        self.league_link = self._link("league.html", self.page + "league", "League of Legends")
        self.poll_link = self._link("poll.html", self.page + "poll", "Polls and predictions")
        self.credits_link = self._link("credits.html", self.page + "credits", "Credits")
        self.slides_link = self._link("slides.html", self.page + "slides", "Screenshots")
        self.clips_link = self._link("clips.html", self.page + "clips", "Clips")
        self.bars_link = self._link("bars.html", self.page + "bars", "Moving bars")
        self._goal_links = {}

    def goal_link(self, number):
        """The link for the source of a goal of Stream helper."""
        if number not in self._goal_links:
            self._goal_links[number] = self._link(f"goal{number}.html", self.page + f"goal/{number}", f"Goal {number}")
        return self._goal_links[number]

    def style_of(self, part):
        """The style that this part has: one of its own, or the one for all of them."""
        style = self.settings.get(part + "_style")
        return style if style in self.styles.all else self.settings["style"]

    def _css(self, part, style):
        """The CSS of this style with the user's own on top."""
        own = self.stylings[part].css if self.settings[OWN[part]] else ""
        return with_own(self.styles.css(style, LOOKS_LIKE.get(part, part)), own)

    def _style_for(self, page, name):
        """(For the server's threads.) The CSS for a source with ?style= in its link, or None if there's no such style."""
        style = find(name, self.styles.all)
        part = "chat" if page == "chatone" else next(part for part, one in PAGE_OF.items() if one == page)
        return self._css(part, style) if style is not None else None

    def style_number(self, part):
        return self._styles[part]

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
        if {"bars", "big_bars", "bars_alone"} & set(settings):
            self._measure()
        if "port" in settings:
            self.server.stop()
            self.server.start(self.settings["port"])
            self._make_link()
        if {"style", *STYLE_OF, *OWN.values()} & set(settings):
            self._styled()
        self.queue.again()
        self._update()

    def bars_watched(self):
        """Is a source with moving bars watched now (OBS asked for it lately), or does a page get the levels?"""
        now, asked = time.monotonic(), self.server.asked
        return self.server.listening > 0 or any(
            self.settings[flag] and now - asked.get(BARS_PAGE[part], -1e9) < BARS_WAIT for part, flag in BARS_FOR.items())

    def _measure(self):
        """The player measures the music only while a source with moving bars is watched (turning it on can open its
        output again for a moment, so not all the time just because the big screen has them)."""
        if not hasattr(self.api, "measure_music"):
            return
        wanted = self.bars_watched()
        if wanted == getattr(self, "_measuring", None):
            return
        self._measuring = wanted
        if not self.api.measure_music(wanted) and wanted:
            self.api.log("moving bars: the music can't be measured with this output")

    def bars_look(self, colors, part="song"):
        """What a page needs for its moving bars ("song": Now playing, "big": the big screen, "alone": /bars), or None
        when it has none. The look, colour, number and the rest are the same everywhere."""
        if not self.settings[BARS_FOR[part]]:
            return None
        look = self.settings["bars_look"] if self.settings["bars_look"] in BARS else "bars"
        color = {"white": "#ffffff", "own": self.settings["bars_own"]}.get(self.settings["bars_color"], colors["accent"])
        return {"look": look, "where": "behind" if self.settings["bars_where"] == "behind" else "under",
                "count": max(12, min(64, int(self.settings["bars_count"]))), "motion": self.settings["bars_motion"],
                "fall": self.settings["bars_fall"], "color": color}

    @property
    def stylings(self):
        """The user's own CSS for each page."""
        return {"song": self.styling, "countdown": self.count_styling, "queue": self.queue_styling,
                "big": self.big_styling, "alert": self.alert_styling, "events": self.events_styling,
                "eventlist": self.eventlist_styling, "chat": self.chat_styling, "poll": self.poll_styling,
                "credits": self.credits_styling, "league": self.league_styling,
                "leaguealerts": self.leaguealerts_styling, "wall": self.wall_styling, "goal": self.goal_styling}

    @property
    def own_variations(self):
        """The variations of an alert that the user made, and those of the style in use."""
        mine = self.settings["variations"]
        known = {one["id"] for one in mine}
        return mine + [one for style in dict.fromkeys(self.style_of(part) for part in ("alert", "events", "leaguealerts"))
                       for one in self.styles.variations(style) if one["id"] not in known]

    def edit_alert(self, name="", part="alert"):
        """Open the CSS of the alerts (part "events": those of Stream helper), with something to start from for a sound with this name."""
        self.api.open_settings(STYLING)
        if self.window is not None:
            self.window.edit_alert(name, part)

    def _styled(self):
        if not hasattr(self, "styles"):         # (still starting)
            return
        for style in self.stylings.values():
            if style.needs_sass and not style.installing and installed():       # (added for another one)
                style.again()
        for part, page in PAGE_OF.items():
            css = self._css(part, self.style_of(part))
            if css != self.server.styles[page]:
                self.server.styles[page] = css
                if part == "chat":
                    self.server.styles["chatone"] = css
                self._styles[part] += 1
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
        self.scenes.step()
        self.golive.step()
        self.switches.step()
        self._update()
        if hasattr(self, "slides"):
            self.slides.step()
        self._ticks = getattr(self, "_ticks", 0) + 1
        if self._ticks % 5 == 0:            # (once a second: is a source with bars watched?)
            self._measure()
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
        self.colors = colors
        self.alerts.refresh()
        self.events.refresh()
        self.league_alerts.refresh()
        state = {"song": song is not None, "id": self._number, "cover": self._cover, "colors": colors,
                 "style": self._styles["song"],
                 "look": {key: self.settings[key] for key in LOOK}}
        state["look"]["bars"] = self.bars_look(colors)
        self.server.states["bars"] = {"colors": colors, "bars": self.bars_look(colors, "alone"), "song": song is not None,
                                      "playing": bool(song and song["playing"])}
        request = self.api.shared("twitch", "request", False)       # False: that plugin isn't on
        state["look"]["requester"] = self.settings["requester"] and request is not False
        if not request or request["path"] != path:
            request = {"user": "", "picture": None}
        if request["picture"] != self.server.picture:
            self.server.picture = request["picture"]
            self._picture += 1
        likes = self.api.shared("twitch", "likes") or {}
        if likes.get("path") != path or path is None:
            likes = {}
        if self.settings["likes"] and likes:
            state["likes"] = likes["count"]
            if likes["at"]:
                state.update(liked_ago=round(max(0.0, time.time() - likes["at"]), 1),
                             liker=likes["user"] if self.settings["liker"] else "")
        loop = self.api.loop_info() if hasattr(self.api, "loop_info") else None    # (an older player: none)
        if loop and loop["on"]:
            state["loop"] = loop["pass"]
        if song is not None:
            state.update(title=song["title"], artist=song["artist"], length=song["length"],
                         position=round(song["position"], 2), playing=song["playing"],
                         age=round(time.monotonic() - self._started, 1),
                         requester=request["user"],
                         picture=self._picture if request["picture"] else 0)
        self.server.states[""] = state
        count = self._count(colors)
        big = {key: state[key] for key in ("song", "id", "cover", "colors", "title", "artist", "length", "position", "playing")
               if key in state}
        self.server.states["big"] = {
            **big, "style": self._styles["big"], "album": song["album"] if song else "",
            "likes": likes.get("count", 0) if self.settings["big_likes"] else 0,
            "count": count if self.settings["big_count"] else None,
            "requester": request["user"] if self.settings["requester"] else "", "next": self.queue.next, "upnext": self.queue.big,
            "bars": self.bars_look(colors, "big"),
            "look": {"look": self.settings["big_look"], "album": self.settings["big_album"], "back": self.settings["big_back"],
                     "next": self.settings["big_next_where"] if self.settings["big_next"] else "off"}}

        self.chat_changed()
        self.poll_changed()
        self.goals_changed()
        self.credits_changed()
        self.league_changed()
        self.wall_changed()
        self.server.states["eventlist"] = {**self.event_list.state(), "style": self._styles["eventlist"], "colors": colors}
        self.server.states["queue"] = {
            **self.queue.state(), "style": self._styles["queue"], "colors": colors,
            "look": {key: self.settings["queue_" + key]
                     for key in ("layout", "order", "songs", "side", "back", "title", "covers", "who", "how", "empty")}}

    def chat_changed(self):
        same = {"style": self._styles["chat"], "colors": self.colors}
        self.server.states["chat"] = {**self.chat.state(), **same}
        self.server.states["chatone"] = {**self.chat.one_state(), **same}

    def wall_changed(self):
        self.server.states["wall"] = self.wall.state()

    def league_changed(self):
        if hasattr(self, "league"):
            self.server.states["league"] = {**self.league.state(), "style": self._styles["league"], "colors": self.colors}

    def credits_changed(self):
        if hasattr(self, "credits"):
            self.server.states["credits"] = {**self.credits.state(), "style": self._styles["credits"], "colors": self.colors}

    def poll_changed(self):
        self.server.states["poll"] = {**self.poll.state(), "style": self._styles["poll"], "colors": self.colors}

    def goal_changed(self, number):
        if not hasattr(self, "goals"):
            return
        key = f"goal#{number}"
        if number in self.goals.goals:
            self.server.states[key] = {**self.goals.state(number), "style": self._styles["goal"], "colors": self.colors}
        else:
            self.server.states.pop(key, None)

    def goals_changed(self):
        if hasattr(self, "goals"):
            self.server.states["goal"] = {"style": self._styles["goal"], "colors": self.colors, "on": False}
            for number in list(self.goals.goals):
                self.goal_changed(number)

    def _count(self, colors):
        """What the countdown shows: until the stream starts (after it, the other text for a while; nothing when it was
        stopped), or during a break (0:00 stays until the user is back). Returns it for the big screen, or None."""
        now, soon, last = time.time(), self.api.starting_soon, self._counted
        if soon is not None:
            self._counted = last = soon
        elif last is not None and (last["left"] > 1 or now - last["end"] > OVER):
            self._counted = last = None
        state = {"on": False, "style": self._styles["countdown"], "colors": colors,
                 "look": {key: self.settings["countdown_" + key] for key in ("text", "end", "side", "back", "bar", "look", "beat", "sign")}}
        if last is not None:
            left = max(0.0, last["end"] - now)
            state.update(on=self.settings["countdown"], left=round(left, 2), over=left <= 0 and now - last["end"] <= OVER,
                         whole=round(last["end"] - last["began"], 2))
            if left <= 0 and now - last["end"] > OVER:
                last, state["on"] = None, False
        away = self.api.on_break
        if away is not None and (last is None or state["over"]):
            last = away
            state.update(on=self.settings["countdown"], left=round(away["left"], 2), over=False, away=True,
                         whole=round(away["end"] - away["began"], 2), look={**state["look"], "text": away["text"], "sign": self.settings["countdown_sign_break"]})
        self.server.states["countdown"] = state
        if last is None:
            return None
        return {"left": state["left"], "over": state["over"], "away": state.get("away", False),
                "text": state["look"]["text"], "end": state["look"]["end"]}

    # ------------------------------------------------------------ its pages in Settings
    def open(self):
        self.api.open_settings(OverlayWindow.last_page)

    def make_pages(self, host):
        self.window = OverlayWindow(self, host)
        return self.window

    def close(self):
        if self.effects.connected and self.settings["undo"]:
            self.effects.put_back()          # (sent before the connection closes)
        self.scenes.close()
        self.server.stop()
        if self.window is not None:
            self.window.closed()
        for style in self.stylings.values():
            style.save()


_plugin = None


def activate(api):
    global _plugin
    _plugin = Overlay(api)
    api.add_settings(PAGES, _plugin.make_pages)
    api.add_secret("obs.dat", "OBS password (OBS overlay › Scenes)", lambda: api.open_settings(PAGES.index("Scenes")))


def deactivate(api):
    if _plugin is not None:
        _plugin.close()
