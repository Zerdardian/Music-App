"""Songs that viewers can't request, and viewers who can't request songs. The user chooses them in the right-click menu of a song, album or artist.

What's blocked is remembered by name, not by file: so it's also blocked if there are more copies of a song, if the
files move, or if somebody requests it with a link. The settings have a list of
    ["song", title, artist, album]    (without an album: whatever album it's on)    ["album", album, its artist]    ["artist", name]
Viewers are in a list of their own, by their Twitch id (a name can be changed): [id, name].
"""

KINDS = {"song": "Song", "album": "Album", "artist": "Artist"}
SIZES = {"song": 4, "album": 3, "artist": 2}
MOST_LOOKED_AT = 500     # songs to find the albums and artists of, for the menu
ALBUMS, ARTISTS = 3, 5   # shown in that menu


def same(text):
    return " ".join((text or "").casefold().split())


def about_song(song):
    return ["song", song["title"], song["artist"] or "", song.get("album") or ""]


def about_album(song):
    return ["album", song["album"], song.get("album_artist") or song["artist"] or ""]


def named(rule):
    """What it's called in the list."""
    if rule[0] == "artist":
        return rule[1]
    return f"{rule[1]} by {rule[2]}" if rule[2] else rule[1]


def _short(text):
    return text if len(text) <= 50 else text[:49].rstrip() + "…"


class Blocked:
    def __init__(self, plugin):
        self.plugin, self.api = plugin, plugin.api
        self._rules = self._artists = frozenset()     # to look things up in, also from another thread
        self._read()

    @property
    def rules(self):
        saved = self.plugin.settings["blocked"]
        return [r for r in saved if isinstance(r, list) and r and SIZES.get(r[0]) == len(r)
                and all(isinstance(t, str) for t in r)] if isinstance(saved, list) else []

    def _read(self):
        rules = self.rules
        self._rules = frozenset((r[0], *map(same, r[1:])) for r in rules)
        # (A name with a comma in it is seen as two artists: then the song has to have both.)
        self._artists = frozenset(frozenset(same(n) for n in self.api.artist_names(r[1]) or [r[1]])
                                  for r in rules if r[0] == "artist")

    def has(self, rule):
        return (rule[0], *map(same, rule[1:])) in self._rules

    def _blocks_song(self, song):
        rule = about_song(song)
        return self.has(rule) or self.has([*rule[:3], ""])       # (without an album: on all of them)

    def refuses(self, song):
        """Is this song blocked, or its album or an artist? song: a dict from the api, or with only a title and
        artist. Also fine in another thread."""
        if not self._rules:
            return False
        if self._blocks_song(song) or song.get("album") and self.has(about_album(song)):
            return True
        if not self._artists:
            return False
        names = {same(n) for field in ("artist", "album_artist") for n in self.api.artist_names(song.get(field) or "")}
        return any(artists <= names for artists in self._artists)

    def change(self, rules, on):
        """Block these, or allow them again."""
        wanted = {(r[0], *map(same, r[1:])) for r in rules}
        kept = [r for r in self.rules if (r[0], *map(same, r[1:])) not in wanted]
        if on:                                  # (each one once)
            kept += {(r[0], *map(same, r[1:])): list(r) for r in rules}.values()
        self.plugin.change(blocked=kept)
        self._read()
        if self.plugin.window is not None:
            self.plugin.window.refresh_blocked()

    # ------------------------------------------------------------ viewers
    @property
    def viewers(self):
        saved = self.plugin.settings["blocked_viewers"]
        return [v for v in saved if isinstance(v, list) and len(v) == 2 and all(isinstance(t, str) for t in v)
                ] if isinstance(saved, list) else []

    def refuses_viewer(self, user_id):
        return any(v[0] == user_id for v in self.viewers)

    def change_viewer(self, user_id, name, on):
        """This viewer can't request songs any more, or can again. What's waiting stays."""
        self.plugin.change(blocked_viewers=[v for v in self.viewers if v[0] != user_id] + ([[user_id, name]] if on else []))
        if self.plugin.window is not None:
            self.plugin.window.refresh_blocked()

    def add_viewer_items(self, menu, user_id, name):
        """For the right-click menu of a request."""
        short = _short(name)

        def change(on, remove=()):
            self.change_viewer(user_id, name, on)
            if remove:
                self.plugin.requests.remove(remove)
            self.api.flash(f"{short} can't request songs now" if on else f"{short} can request songs again")
        if self.refuses_viewer(user_id):
            menu.add_command(label=f"Let {short} request songs again", command=lambda: change(False))
            return
        menu.add_command(label=f"Block {short} from requesting songs", command=lambda: change(True))
        waiting = [r["path"] for r in self.plugin.requests.open if r["user_id"] == user_id]
        if waiting:
            what = "the song that's" if len(waiting) == 1 else f"the {len(waiting)} songs that are"
            menu.add_command(label=f"Block {short}, and take out {what} waiting", command=lambda: change(True, waiting))

    # ------------------------------------------------------------ the right-click menu
    def menu(self, paths, kind, name):
        """[(text, is it blocked?, what a click does)], see api.add_song_menu()."""
        if not self.plugin.account.ready and not self._rules:
            return []                           # (requests aren't used)
        items = []

        def add(text, rules, what, on=None, also=()):
            on = all(self.has(r) for r in rules) if on is None else on

            def click():
                self.change([*rules, *also] if on else rules, not on)
                self.api.flash(f"Viewers can request {what} again" if on else f"Viewers can't request {what} now")
            items.append((text, on, click))

        if kind == "artist":
            if name:
                add(f"Everything by “{_short(name)}”", [["artist", name]], f"“{_short(name)}”")
            return items
        songs = [s for s in map(self.api.song, paths) if s is not None]
        if not songs:
            return []
        if kind == "songs":
            one = len(songs) == 1
            add("This song" if one else f"These {len(songs)} songs", [about_song(s) for s in songs],
                f"“{_short(songs[0]['title'])}”" if one else f"these {len(songs)} songs",
                all(map(self._blocks_song, songs)), [[*about_song(s)[:3], ""] for s in songs])
        albums, artists = {}, {}
        for song in songs[:MOST_LOOKED_AT]:
            if song["album"]:
                rule = about_album(song)
                albums.setdefault(tuple(map(same, rule)), rule)
            for artist in self.api.artist_names(song["artist"]):
                artists.setdefault(same(artist), artist)
        for rule in list(albums.values())[:ALBUMS]:
            add(f"The album “{_short(rule[1])}”", [rule], f"“{_short(rule[1])}”")
        for artist in list(artists.values())[:ARTISTS]:
            add(f"Everything by “{_short(artist)}”", [["artist", artist]], f"“{_short(artist)}”")
        return items
