"""Starting soon: music for before a stream. Songs are picked that together last until the stream starts, with the
user's own last song at the end. Nothing here plays anything: the window's part is in app.py (see start_soon).
"""

import bisect
import random
import time

SHORT = 45                  # seconds; shorter songs (jingles) are only used if there's little else
FIT = 1.5                   # seconds; good enough: stop looking
LOOK = 0.12                 # seconds to look for songs that fit better
MOST = 600                  # songs to choose from at once (picked at random from more)
DRIFT = 5                   # seconds off from what was planned: the rest is picked again


def clock(seconds):
    """"4:05", or "1:04:05"."""
    seconds = max(0, int(seconds))
    hours, rest = divmod(seconds, 3600)
    return f"{hours}:{rest // 60:02d}:{rest % 60:02d}" if hours else f"{rest // 60}:{rest % 60:02d}"


def starts_at(text, now=None):
    """The moment someone means with "20:00" (or "20.00", "2000", "20"): the first time it's that late. None if it
    isn't a time."""
    digits = "".join(ch if ch.isdigit() else " " for ch in text).split()
    if len(digits) == 1 and len(digits[0]) in (3, 4):
        digits = [digits[0][:-2], digits[0][-2:]]
    if not digits or len(digits) > 2 or any(len(d) > 2 for d in digits):
        return None
    hour, minute = int(digits[0]), int(digits[1]) if len(digits) > 1 else 0
    if hour > 23 or minute > 59:
        return None
    now = time.time() if now is None else now
    day = time.localtime(now)
    found = time.mktime((day.tm_year, day.tm_mon, day.tm_mday, hour, minute, 0, 0, 0, -1))
    if found <= now:
        found = time.mktime((day.tm_year, day.tm_mon, day.tm_mday + 1, hour, minute, 0, 0, 0, -1))
    return found


def in_minutes(minutes, now=None):
    """That many minutes from now, on a whole minute."""
    now = time.time() if now is None else now
    return -(-(now + minutes * 60) // 60) * 60


def fill(songs, room, keep=(), first_not=None, rng=random):
    """Songs that together last about `room` seconds, as a list of paths. songs: [(path, seconds)]; keep: what was
    picked before: as many as possible of those stay; first_not: the song before these (not the same one again).
    With too few songs they're played more than once."""
    longest = room + 3
    usable = [s for s in songs if 1 <= s[1] <= longest]
    fine = [s for s in usable if s[1] >= SHORT]
    if sum(s[1] for s in fine) >= room * 1.5 or len(fine) >= 12:
        usable = fine
    if not usable or room < 5:
        return []
    size = dict(usable)
    kept = [p for p in keep if p in size]
    if len(usable) > MOST:
        usable = list({**dict(rng.sample(usable, MOST)), **{p: size[p] for p in kept}}.items())
    rounds = 1
    while sum(s[1] for s in usable) * rounds < room + max(s[1] for s in usable):
        rounds += 1
    stock = [(seconds, path, n) for n in range(rounds) for path, seconds in usable]

    def finish(chosen):
        """Make it fit better: with one more song, or another one instead of one of them."""
        used = set(chosen)
        left = sorted(s for s in stock if s not in used)
        gap = room - sum(s[0] for s in chosen)

        def nearest(seconds):
            at = bisect.bisect(left, (seconds,))
            return min(left[max(0, at - 1):at + 1], key=lambda s: abs(s[0] - seconds), default=None)
        best = (abs(gap), chosen)
        extra = nearest(gap)
        if extra is not None and abs(gap - extra[0]) < best[0]:
            best = (abs(gap - extra[0]), chosen + [extra])
        if best[0] > FIT:
            for i in reversed(range(len(chosen))):
                other = nearest(chosen[i][0] + gap)
                if other is not None and abs(chosen[i][0] + gap - other[0]) < best[0]:
                    best = (abs(chosen[i][0] + gap - other[0]), chosen[:i] + [other] + chosen[i + 1:])
        return best

    best = (room, [])
    if kept:
        chosen, counts = [], {}
        for path in kept:
            n = counts.get(path, 0)
            if n < rounds and sum(s[0] for s in chosen) + size[path] <= longest:
                chosen.append((size[path], path, n))
                counts[path] = n + 1
        best = finish(chosen)
    until, tries = time.perf_counter() + LOOK, 0
    while best[0] > (DRIFT - 1 if kept and best[1] else FIT) and (tries < 5 or time.perf_counter() < until):
        tries += 1
        order = stock[:]
        rng.shuffle(order)
        order.sort(key=lambda s: s[2])          # (each song once before any comes back)
        chosen, total = [], 0
        for song in order:
            if total + song[0] <= longest:
                chosen.append(song)
                total += song[0]
            elif tries % 2:
                break
        best = min(best, finish(chosen), key=lambda b: b[0])
    paths = [s[1] for s in best[1]]
    for i, path in enumerate(paths):            # not the same one twice in a row
        if path == (paths[i - 1] if i else first_not):
            swap = next((j for j in range(len(paths)) if abs(j - i) > 1 and paths[j] != path
                         and path not in paths[max(0, j - 1):j + 2]), None)
            if swap is not None:
                paths[i], paths[swap] = paths[swap], paths[i]
    return paths


class Soon:
    """A countdown that's running. The songs that are still to come are in `plan`."""

    def __init__(self, end, songs, last=None, then=None, overlap=None, name=""):
        """end: when the stream starts (time.time()); songs: {path: seconds} to choose from; last: (path, seconds)
        or None; then: the view to go on with, or None to stop; overlap(seconds of a song): how long it and the
        next one sound at the same time (crossfade)."""
        self.end, self.songs, self.last, self.then, self.name = end, dict(songs), last, then, name
        self.overlap = overlap or (lambda seconds: 0)
        self.plan = []
        self.off = 0.0          # how many seconds after `end` the music is over, as planned (before it: below 0)
        self.done = False       # the music for it is over
        self.began = time.time()
        self.played = []        # [(when it started, path)]
        if last is not None:
            self.songs.pop(last[0], None)

    @property
    def left(self):
        return max(0.0, self.end - time.time())

    def seconds(self, path):
        return self.last[1] if self.last is not None and path == self.last[0] else self.songs.get(path, 0)

    def over_at(self, free, plan=None):
        """When the music is over, if the songs of the plan start at `free`. Also [(start, path)]."""
        plan, starts = self.plan if plan is None else plan, []
        for i, path in enumerate(plan):
            starts.append((free, path))
            seconds = self.seconds(path)
            free += seconds - (self.overlap(seconds) if i < len(plan) - 1 else 0)
        return free, starts

    def pick(self, free, current=None, again=False):
        """Pick the songs from `free` (when the first one starts) on. current: what plays before them. again: other
        songs than now; otherwise as many as possible stay."""
        last = self.last
        room = self.end - free
        if last is not None and (last[1] > room + DRIFT or current == last[0] and room < last[1] + 60):
            last = None         # no time for it any more, or it plays already
        rest = [(p, s - self.overlap(s)) for p, s in self.songs.items() if p != current or len(self.songs) < 3]
        heard = {p for _start, p in self.played}
        new = [r for r in rest if r[0] not in heard]
        if len(new) >= 12:
            rest = new
        if last is not None:
            room -= last[1]
        elif self.songs:
            room -= self.overlap(60)        # (the one at the end plays to its end)
        keep = () if again else [p for p in self.plan if self.last is None or p != self.last[0]]
        self.plan = fill(rest, room, keep, current) + ([last[0]] if last is not None else [])
        self.off = self.over_at(free)[0] - self.end
