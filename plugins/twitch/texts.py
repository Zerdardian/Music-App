"""What the plugin says in chat. The user can change every text, and how it's sent.

A message can have more texts, each on a line of its own: one of them is picked at random, or they're all sent after
each other. In a text, {words in braces} are filled in. Empty texts aren't sent. Some texts are only a part of another one:
those have no way of sending of their own.
"""

import random
import re

FIELD = re.compile(r"\{(\w+)\}")
LONGEST = 400               # characters of a text (a chat message has 500 at most)
MOST = 30                   # texts for one message
MOST_AT_ONCE = 5            # that are sent after each other

# how a message is sent -> what it's called
WAYS = {"reply": "A reply", "message": "A normal message", "mention": "With @name in front",
        "announce": "An announcement", "none": "Not at all"}
COLORS = {"primary": "Channel colour", "blue": "Blue", "green": "Green", "orange": "Orange", "purple": "Purple"}
FIELDS = {
    "song": "title and artist", "title": "its title", "artist": "its artist", "album": "its album", "user": "the viewer",
    "place": "“First in the queue” or “Further in the queue”", "number": "a number", "numbers": "numbers",
    "requested": "“Who requested it”, if somebody did", "choices": "the other songs", "command": "the command to type",
    "songs": "the first songs", "more": "“And more”, if there are more", "yours": "“The viewer's own”, if there are any",
    "minutes": "minutes", "reason": "why", "who": "who can do it", "votes": "votes so far", "needed": "votes needed",
    "likes": "how many likes, such as “3 likes”", "points": "what your channel points are called",
    "reward": "the name of your reward"}
NAMES = ("points", "reward")        # these can be in every text, see Texts._names()
POINTS = "channel points"           # what they're called if the user typed nothing
SONG = ("song", "title", "artist", "album")
# An example of each, to show what a text looks like.
EXAMPLE = {"song": "Get Lucky by Daft Punk", "title": "Get Lucky", "artist": "Daft Punk", "album": "Random Access Memories",
           "user": "Ann", "number": "3", "numbers": "5 and 8", "minutes": "8", "votes": "2", "needed": "5",
           "command": "!sr", "who": "subscribers and VIPs", "reason": "This video is private.", "likes": "3 likes"}

PART = "part"
# (group, [(id, when it's sent, the text, the fields besides {user}, PART if it's a part of others)])
GROUPS = (
    ("Song", (
        ("song_playing", "The song that's playing", "Now playing: {song}{requested}", (*SONG, "requested")),
        ("song_paused", "The music is paused", "Paused: {song}{requested}", (*SONG, "requested")),
        ("nothing_playing", "Nothing is playing", "Nothing is playing right now.", ()),
        ("requested", "Who requested it", ", requested by {user}", (), PART),
        ("last_song", "The song before this one", "The last song was {song}{requested}.", (*SONG, "requested")),
        ("liked", "A viewer likes the song", "You like {song}! It has {likes} now.", (*SONG, "likes")),
        ("liked_before", "They liked it before", "You already like {song}. It has {likes}.", (*SONG, "likes")),
        ("no_last", "No song before this one", "No other song has played yet.", ()),
        ("new_song", "A new song starts", "Now playing: {song}{requested}", (*SONG, "requested")),
        ("new_song_requested", "Who requested the new song", ", requested by @{user}", (), PART))),
    ("Requests", (
        ("added", "Added to the queue", "Added {song}. {place}", (*SONG, "place", "number")),
        ("moved", "Moved up with channel points", "Moved up {song}. {place}", (*SONG, "place", "number")),
        ("changed", "Another song chosen", "Changed it to {song}. {place}", (*SONG, "place", "number")),
        ("place_first", "First in the queue", "It's up next!", (), PART),
        ("place_other", "Further in the queue", "It's number {number} in the queue.", ("number",), PART),
        ("other_songs", "Other songs that fit", "Not that one? {choices}.", ("choices",), PART),
        ("which_song", "Asks which song", "Which one? {choices}.", ("choices",)),
        ("choice", "One of those songs", "{command} for {song}", ("command", "song"), PART),
        ("downloading", "A song is downloaded first", "Downloading {song}. It's in the queue in a moment.",
         ("song", "title", "artist")))),
    ("Requests that don't work", (
        ("requests_on", "A mod opens requests", "Song requests are open. Type {command} and a song!", ("command",)),
        ("requests_off", "A mod closes requests", "Song requests are closed now.", ()),
        ("closed", "Requests are closed", "Song requests are closed right now.", ()),
        ("viewer_blocked", "The viewer is blocked", "You can't request songs here.", ()),
        ("not_allowed", "They can't use !sr", "Only {who} can request songs.", ("who",)),
        ("not_allowed_points", "They can't, with points", "Only {who} can request songs with {points}.", ("who",)),
        ("how", "Nothing was typed", "Type {command} and then the artist and title of a song.", ("command",)),
        ("how_points", "Nothing was typed, with points", "Type the artist and title of a song.", ()),
        ("not_found", "The song isn't found", "I can't find that song. Check the spelling, or try another one.", ()),
        ("only_artist", "Only an artist was typed", "Which song by {artist}? Type the title too.", ("artist",)),
        ("random_none", "Nothing to pick at random", "I can't find a song to pick at random right now.", ()),
        ("one_waiting", "One song at a time",
         "You already have a song waiting. You can request another one once it has played.", ()),
        ("more_waiting", "Too many songs waiting", "You already have {number} songs waiting. You can request another "
         "one once one of them has played.", ("number",)),
        ("in_queue", "It's in the queue already", "{song} is already waiting, at number {number}.", (*SONG, "number")),
        ("playing_now", "It's playing now", "{song} is playing right now!", SONG),
        ("played_lately", "It was played not long ago",
         "{song} was played not long ago. It can be requested again in {minutes} min.", (*SONG, "minutes")),
        ("too_long", "It's too long", "{song} is too long: {minutes} minutes at most.", (*SONG, "minutes")),
        ("blocked", "The song is blocked", "{song} can't be requested here.", SONG),
        ("gone", "The song is gone", "I can't find that song any more.", ()),
        ("busy", "Too many at once", "Too many requests at once. Try again in a moment.", ()),
        ("went_wrong", "Something went wrong", "Something went wrong with that request.", ()))),
    ("Links", (
        ("no_links", "Links are off", "Links don't work here. Type the artist and title of the song.", ()),
        ("other_link", "Another website", "Only links to a song on YouTube, Spotify or SoundCloud work here.", ()),
        ("link_not_one", "Not a link to a song", "That isn't a link to one song.", ()),
        ("link_whole", "An album or playlist", "That's a whole album or playlist. Send a link to one song.", ()),
        ("link_not_music", "It isn't music", "That isn't a song on YouTube Music.", ()),
        ("link_not_youtube", "From Spotify, not on YouTube", "That song isn't on YouTube.", ()),
        ("link_not_spotify", "Not found on Spotify", "I can't find that song on Spotify.", ()),
        ("link_live", "A live stream", "That's a live stream, or I can't see how long it is.", ()),
        ("link_failed", "Another problem", "That song can't be added. {reason}", ("reason",)),
        ("download_failed", "The download failed", "{song} couldn't be downloaded, so it isn't in the queue. {reason}",
         ("song", "title", "artist", "reason")),
        ("link_stopped", "The download was stopped", "The download was stopped.", ()))),
    ("Queue", (
        ("queue", "The songs in the queue", "Up next: {songs}{more}{yours}.", ("songs", "more", "yours")),
        ("queue_more", "And more", ", and {number} more", ("number",), PART),
        ("queue_yours", "The viewer's own", ". Yours: number {numbers}", ("numbers",), PART),
        ("when", "When their own song plays", "{song} plays in about {minutes} min. {place} {yours}",
         (*SONG, "minutes", "place", "number", "yours")),
        ("when_yours", "Their other songs", "Also yours: number {numbers}.", ("numbers",), PART),
        ("queue_empty", "The queue is empty", "No songs are waiting. Request one with {command}!", ("command",)),
        ("queue_empty_closed", "Empty, and requests are closed", "No songs are waiting.", ()))),
    ("Taking back", (
        ("removed", "A request is taken back", "Removed {song}.", ("song", "title", "artist")),
        ("removed_link", "A download is taken back", "Removed the song from your link.", ()),
        ("none_waiting", "There's nothing to take back", "You have no songs waiting.", ()),
        ("paid_stays", "Requested with points", "Songs you requested with {points} can't be taken back.", ()))),
    ("Skipping", (
        ("skipped", "The song is skipped", "Skipped {song}.", SONG),
        ("votes", "A viewer votes", "{votes} of {needed} votes to skip {song}.", (*SONG, "votes", "needed")),
        ("votes_mods", "A mod votes", "{votes} of {needed} mods to skip {song}.", (*SONG, "votes", "needed")),
        ("voted", "Voted before (comes first)", "You already voted.", (), PART),
        ("just_skipped", "Skipped just before", "That song was just skipped already.", ()),
        ("held", "It can't be skipped", "{song} welcomes the raiders: it can't be skipped.", SONG))),
    ("Channel points", (
        ("points_back", "Points given back (added)", "You got your {points} back.", (), PART),
        ("points_stuck", "Giving back didn't work (added)",
         "Giving your {points} back didn't work, please ask the streamer.", (), PART),
        ("bits_kept", "Paid with Bits, but it didn't work (added)", "Your Bits still count: your next {command} goes to the front.", ("command",), PART),
        ("reward_off", "The reward is off", "That reward is turned off.", ()),
        ("reward_late", "The player was closed", "The music player wasn't running when you used that.", ()))),
)


class Text:
    def __init__(self, key, group, when, standard, fields, part=""):
        self.key, self.group, self.when, self.standard, self.part = key, group, when, standard, bool(part)
        self.fields = (*fields, *(() if "user" in fields else ("user",)), *NAMES)


TEXTS = {entry[0]: Text(entry[0], group, *entry[1:]) for group, entries in GROUPS for entry in entries}
# How these are sent if the user chose nothing for them: nobody typed something to reply to.
ON_ITS_OWN = ("new_song",)


class Said(str):
    """A text for in chat that remembers which one it is. With more lines, each one is a message."""
    key = ""
    way = ""            # one of WAYS, if it isn't sent as the user chose for its key
    values = {}         # what was filled in

    @classmethod
    def made(cls, text, key):
        said = cls("\n".join(filter(None, (" ".join(line.split()) for line in text.split("\n")))))
        said.key = key
        return said

    def then(self, text):
        """With another text after it."""
        said = Said.made(f"{self} {text}", self.key)
        said.values = self.values
        return said


def unknown(key, text):
    """The {words} in a text that aren't filled in there."""
    return [name for name in dict.fromkeys(FIELD.findall(text)) if name not in TEXTS[key].fields]


def fill(text, values):
    # (On one line, also if a song has a strange title: a line is a message.)
    return FIELD.sub(lambda m: re.sub(r"\s+", " ", str(values[m[1]])) if m[1] in values else m[0], text)


class Texts:
    """The texts with the user's changes. (Those are in the plugin's settings: {id: {"text", "as", "all"}}.)"""

    def __init__(self, plugin):
        self.plugin = plugin
        self._last = {}             # id -> the line that was picked last time

    def _own(self, key):
        saved = self.plugin.settings["texts"]
        own = saved.get(key) if isinstance(saved, dict) else None
        return own if isinstance(own, dict) else {}

    def lines(self, key):
        return self.text(key).split("\n")

    def sends_all(self, key):
        """Are all its texts sent, instead of one of them?"""
        return self._own(key).get("all") is True and not TEXTS[key].part

    def _pick(self, key):
        """One of the texts, and not the same one twice in a row. (With only two they would just take turns.)"""
        lines = self.lines(key)
        others = [line for line in lines if line != self._last.get(key)]
        self._last[key] = random.choice(others if len(others) > 1 else lines)
        return self._last[key]

    def text(self, key):
        """All of it, with the texts on lines of their own."""
        own = self._own(key).get("text")
        return own if isinstance(own, str) else TEXTS[key].standard

    def way(self, key):
        """How this one is sent; "" if it's as all the others."""
        way = self._own(key).get("as")
        return way if way in WAYS else ""

    def sent_as(self, key):
        if key in TEXTS and self.way(key):
            return self.way(key)
        way = self.plugin.settings["send_as"]
        way = way if way in WAYS else "reply"
        return "message" if key in ON_ITS_OWN and way in ("reply", "mention") else way

    def changed(self, key):
        return bool(self._own(key))

    def change(self, key, text=None, way=None, sends_all=None):
        """What it's from now on (None: stays as it is, "" as a way: as all the others)."""
        own = dict(self._own(key))
        if text is not None:
            lines = [re.sub(r"\s+", " ", line)[:LONGEST] for line in text.split("\n") if line.strip()][:MOST]
            own["text"] = "\n".join(line if TEXTS[key].part else line.strip() for line in lines)
            # (A part can need a space before it.)
            if own["text"] == TEXTS[key].standard:
                del own["text"]
        if way is not None:
            own["as"] = way
            if not way:
                del own["as"]
        if sends_all is not None:
            own["all"] = sends_all
            if not sends_all:
                del own["all"]
        saved = self.plugin.settings["texts"]
        texts = {k: v for k, v in (saved if isinstance(saved, dict) else {}).items() if k != key}
        self.plugin.change(texts={**texts, **({key: own} if own else {})})

    def reset(self, keys):
        saved = self.plugin.settings["texts"]
        self.plugin.change(texts={k: v for k, v in (saved if isinstance(saved, dict) else {}).items() if k not in keys})

    def _names(self, key):
        """What can be in every text. (Twitch doesn't tell apps what a channel calls its points: the user types it.)"""
        reward = self.plugin.points.reward("skip" if TEXTS[key].group == "Skipping" else "song")
        return {"points": self.plugin.settings["points_name"] or POINTS, "reward": reward["title"]}

    def part(self, key, **values):
        return fill(self._pick(key), {**self._names(key), **values})

    def say(self, key, song=None, **values):
        """The text, ready to send."""
        if song is not None:
            values = {**song_values(song), **values}
        values = {**self._names(key), **values}
        lines = self.lines(key)[:MOST_AT_ONCE] if self.sends_all(key) else [self._pick(key)]
        said = Said.made("\n".join(fill(line, values) for line in lines), key)
        said.values = values
        return said

    def example(self, key, text, user="Ann"):
        """What one text looks like in chat. (With the first text of the parts in it, so it doesn't keep changing.)"""
        def part(key, **values):
            return fill(self.lines(key)[0], values)
        example = {**EXAMPLE, **self._names(key), "user": user}
        values = {**example, "place": part("place_other", **example),
                  "requested": part("new_song_requested" if key == "new_song" else "requested", **example),
                  "choices": ", ".join(part("choice", command=f"!sr {n}", song=song, user=user) for n, song in (
                      (2, "Get Lucky (Remix) by Daft Punk"), (3, "Get Lucky by Halestorm"))),
                  "songs": "1. Get Lucky by Daft Punk, 2. Hurt by Johnny Cash", "more": part("queue_more", **example),
                  "yours": part("when_yours" if key == "when" else "queue_yours", **example)}
        if key == "choice":
            values["command"] = "!sr 2"
        return " ".join(fill(text, {k: v for k, v in values.items() if k in TEXTS[key].fields}).split())


def song_values(song):
    title, artist = song["title"], song.get("artist") or ""
    return {"song": f"{title} by {artist}" if artist else title, "title": title, "artist": artist or "an unknown artist",
            "album": song.get("album") or ""}
