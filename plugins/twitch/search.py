"""Finding the song a viewer means in the library: "gorilaz feel good ink", "feel good
inc by gorillaz" and "feel good" all find Feel Good Inc.

Every word that was typed has to be in the title, the artist or the album (exactly, as the start
of a word, or with a typo): "mario kart main theme" finds the Main Theme of that game. The best is the song whose title is explained the most by those words.
"""

import difflib
import re
import unicodedata
from collections import defaultdict

# Words that may be missing from a song, like the "by" in "hurt by johnny cash".
_LOOSE = {"by", "the", "a", "an", "and", "of", "from", "feat", "ft", "featuring", "please", "pls", "plz", "play",
          "song", "official", "video", "audio", "lyrics", "lyric", "music", "hd", "x"}
_FEAT = re.compile(r"[(\[]?\s*\b(?:feat\.?|ft\.?|featuring)\s+([^)\]]*)[)\]]?", re.IGNORECASE)
_REMASTER = re.compile(r"\s*(?:[(\[][^)\]]*remaster[^)\]]*[)\]]|-\s+[^-]*\bremaster\w*\b.*$)", re.IGNORECASE)
ALBUM = 0.7              # how much a word counts that's only in the album's name
CLOSE = 0.06             # songs whose scores differ less than this are equally good


def words(text):
    text = unicodedata.normalize("NFKD", (text or "").casefold())
    text = "".join(c for c in text if not unicodedata.combining(c) and c not in "'’`´.")
    return re.findall(r"[^\W_]+", text)


class Found:
    """song: the song that was meant, or None. Then songs: what it could be (best first, may
    be empty), and artist: the name, if only an artist was typed."""

    def __init__(self, song=None, songs=(), artist=""):
        self.song, self.songs, self.artist = song, list(songs), artist


class Index:
    def __init__(self, songs):
        """songs: dicts with at least title and artist, and maybe album."""
        self.songs = songs
        self.titles, self.artists, self.albums = [], [], []       # per song: a set of words
        self.in_album = defaultdict(set)          # word -> numbers of the songs with it in the album's name
        self.places = defaultdict(set)            # word -> numbers of the songs it's in
        self.names = {}                           # an artist's words, joined -> the name
        for i, song in enumerate(songs):
            title = _REMASTER.sub("", song["title"] or "")
            guests = " ".join(_FEAT.findall(title))
            title = set(words(_FEAT.sub(" ", title))) or set(words(song["title"]))
            artist = set(words(f"{song['artist']} {guests}"))
            self.titles.append(title)
            self.artists.append(artist)
            for word in title | artist:
                self.places[word].add(i)
            self.albums.append(set(words(song.get("album"))))
            for word in self.albums[-1]:
                self.in_album[word].add(i)
            self.names.setdefault("".join(words(song["artist"])), song["artist"])
        self.by_length, self.album_lengths = defaultdict(list), defaultdict(list)
        for places, by_length in ((self.places, self.by_length), (self.in_album, self.album_lengths)):
            for word in places:
                by_length[len(word)].append(word)

    @staticmethod
    def _alike(word, places, by_length):
        """{word in the library: how alike (0-1)} for one typed word."""
        alike = {word: 1.0} if word in places else {}
        if len(word) >= 3 or not word.isascii():
            for length, others in by_length.items():
                if length > len(word):
                    for other in others:
                        if other.startswith(word):
                            alike[other] = 0.9
        if word not in places and len(word) >= 4 and not word.isdigit():
            near = [w for n in range(len(word) - 2, len(word) + 3) for w in by_length.get(n, ())]
            for other in difflib.get_close_matches(word, near, n=6, cutoff=0.75):
                alike.setdefault(other, 0.8 * difflib.SequenceMatcher(None, word, other).ratio())
        return alike

    def find(self, text, rank=None):
        """rank(song): of songs that fit equally well, the one with the lowest comes first."""
        typed = list(dict.fromkeys(words(text)))
        needed = [w for w in typed if w not in _LOOSE] or typed
        if not needed:
            return Found()
        alike = {w: self._alike(w, self.places, self.by_length) for w in typed}
        albums = {w: self._alike(w, self.in_album, self.album_lengths) for w in needed}
        # Someone may write a name in one word or in more: "daftpunk", "ac dc".
        for first, second in zip(typed, typed[1:]):
            if first + second in self.places:
                for word in (first, second):
                    alike[word].setdefault(first + second, 0.9)
        hits = defaultdict(int)
        for word in needed:
            for i in {i for other in alike[word] for i in self.places[other]} | \
                    {i for other in albums[word] for i in self.in_album[other]}:
                hits[i] += 1
        # All words, or all but one of a longer request.
        least = len(needed) - (1 if len(needed) >= 4 else 0)
        scored = []
        for i, count in hits.items():
            if count >= least:
                score = self._score(i, typed, needed, alike, albums)
                if score is not None:
                    scored.append((score, i))
        name = self.names.get("".join(typed))
        if not scored:
            return Found(artist=name or self._only_artist(hits, least))
        scored.sort(key=lambda s: (-s[0], len(self.songs[s[1]]["title"]), s[1]))
        best = scored[0][0]
        if name and len(self.titles[scored[0][1]]) > len(needed):
            return Found(artist=name)             # "queen" isn't a request for Dancing Queen
        close = [i for score, i in scored if score >= best - CLOSE]
        if rank is not None:
            close.sort(key=lambda i: rank(self.songs[i]))      # (the rest stays in order)
        # (Was a word only in the album's name? Then that's what tells the songs apart: all those games.)
        by_album = any(not any(other in self.titles[close[0]] or other in self.artists[close[0]] for other in alike[w])
                       for w in needed)
        chosen = []
        for i in close:
            if len(chosen) == 4:
                break
            if not any(self._same(i, other) and not (by_album and self.albums[i] != self.albums[other])
                       for other in chosen):
                chosen.append(i)
        if len(chosen) == 1:
            return Found(self.songs[chosen[0]])
        return Found(songs=[self.songs[i] for i in chosen])

    def matching(self, text):
        """For !sr random: the songs whose album (game) or artist has all these words, in the library's order."""
        typed = list(dict.fromkeys(words(text)))
        needed = [w for w in typed if w not in _LOOSE] or typed
        found = None
        for word in needed:
            alike = self._alike(word, self.places, self.by_length)
            in_album = self._alike(word, self.in_album, self.album_lengths)
            these = {i for other in in_album for i in self.in_album[other]} | \
                    {i for other in alike for i in self.places[other] if other in self.artists[i]}
            found = these if found is None else found & these
            if not found:
                return []
        return [self.songs[i] for i in sorted(found or ())]

    def _score(self, i, typed, needed, alike, albums):
        """How well song i fits, or None if nothing of its title was typed."""
        title, artist = self.titles[i], self.artists[i]
        explained, quality, in_artist = {}, 0, False
        for word in typed:
            in_title = [(v, w) for w, v in alike[word].items() if w in title]
            by = [v for w, v in alike[word].items() if w in artist]
            if in_title:
                value, other = max(in_title)
                explained[other] = max(value, explained.get(other, 0))
            if by and word in needed:
                in_artist = True
            if word in needed:
                value = max([v for v, _ in in_title] + by, default=0)
                quality += value or ALBUM * max((v for w, v in albums[word].items() if w in self.albums[i]), default=0)
        covered = sum(explained.values()) / len(title)
        if covered < 0.99 and not any(o in explained for w in needed for o in alike[w]):
            return None
        return 2 * quality / len(needed) + covered + (0.1 if in_artist else 0)

    def _only_artist(self, hits, least):
        """The artist, if the words are all from one artist's name."""
        names = {self.songs[i]["artist"] for i, count in hits.items() if count >= least}
        return names.pop() if len(names) == 1 else ""

    def _same(self, i, j):
        """The same song, for example on an album and on a collection."""
        return self.titles[i] == self.titles[j] and bool(self.artists[i] & self.artists[j])
