"""Listening log, for the listening stats: every time a song was listened to,
when and for how long. Kept in data/library/listens.jsonl, one line each:

    [start (epoch seconds), path, seconds listened, plays counted (0 or 1)]

New lines are only appended, so saving stays quick however long the log gets.
"""

import datetime
import json
import os

MIN_SECONDS = 5     # shorter listens (a quick skip) aren't logged


class ListenLog:
    def __init__(self, path):
        self.path = path
        self.entries = []
        self.fresh = not os.path.exists(path)   # no log yet (first run with stats)
        try:
            with open(path, encoding="utf-8") as f:
                for line in f:
                    try:
                        entry = json.loads(line)
                    except ValueError:
                        continue            # a half-written last line after a crash
                    if (isinstance(entry, list) and len(entry) == 4 and isinstance(entry[1], str)
                            and all(isinstance(v, (int, float)) for v in (entry[0], entry[2], entry[3]))):
                        self.entries.append(entry)
        except OSError:
            pass
        self.entries.sort(key=lambda e: e[0])

    def add(self, start, path, seconds, plays):
        """Log one listen (skipped if it's only a few seconds and not a play)."""
        if seconds < MIN_SECONDS and not plays:
            return
        entry = [round(start), path, round(seconds), int(plays)]
        self.entries.append(entry)
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            self.fresh = False
        except OSError:
            pass

    def seed(self, entries):
        """Start the log from older data (the play counts kept before stats existed)."""
        self.entries = sorted(entries, key=lambda e: e[0]) + self.entries
        self._rewrite()

    def forget(self, paths):
        doomed = set(paths)
        before = len(self.entries)
        self.entries = [e for e in self.entries if e[1] not in doomed]
        if len(self.entries) != before:
            self._rewrite()

    def replace(self, mapping):
        """Songs that were merged (duplicates), or files that got another name: their listens move along."""
        changed = False
        for e in self.entries:
            if e[1] in mapping:
                e[1] = mapping[e[1]]
                changed = True
        if changed:
            self._rewrite()

    def clear(self):
        self.entries = []
        self._rewrite()

    def _rewrite(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                for entry in self.entries:
                    f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            os.replace(tmp, self.path)
            self.fresh = False
        except OSError:
            pass


# ------------------------------------------------------------------ periods
PERIODS = (("week", "Last 7 days"), ("month", "Last 30 days"), ("year", "Last 12 months"), ("all", "All time"))


def _month_start(year, month):
    while month < 1:
        year, month = year - 1, month + 12
    return datetime.datetime(year, month, 1)


def period_buckets(period, first_entry, now=None):
    """The chart's bars for a period: a list of (start, end, label, long label) in
    local time, oldest first. Days for the last 7/30 days, months otherwise."""
    now = now or datetime.datetime.now()
    today = datetime.datetime(now.year, now.month, now.day)
    buckets = []
    if period in ("week", "month"):
        days = 7 if period == "week" else 30
        for i in range(days - 1, -1, -1):
            start = today - datetime.timedelta(days=i)
            if i == 0:
                short = "Today"
            elif period == "week":
                short = start.strftime("%a")
            else:
                short = f"{start.day} {start.strftime('%b')}"
            long = "Today" if i == 0 else "Yesterday" if i == 1 else \
                f"{start.strftime('%A')} {start.day} {start.strftime('%b')}"
            buckets.append((start, start + datetime.timedelta(days=1), short, long))
        return buckets
    if period == "year":
        first = _month_start(now.year, now.month - 11)
    else:
        first_dt = datetime.datetime.fromtimestamp(first_entry) if first_entry else now
        first = _month_start(first_dt.year, first_dt.month)
        # At least 6 months, so a new log doesn't draw one fat bar.
        first = min(first, _month_start(now.year, now.month - 5))
    y, m = first.year, first.month
    while (y, m) <= (now.year, now.month):
        start = _month_start(y, m)
        end = _month_start(y, m + 1) if m < 12 else _month_start(y + 1, 1)
        short = start.strftime("%b") if m != 1 else start.strftime("%b ’%y")
        long = f"{start.strftime('%B')} {y}"
        buckets.append((start, end, short, long))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return buckets


def summarize(entries, period, artists_of, album_of, now=None):
    """Totals, chart buckets and top lists for a period.

    artists_of(path) -> artist keys of a song; album_of(path) -> its album key or None.
    Returns a dict: seconds, plays, buckets [(label, long label, seconds, plays)],
    songs / artists / albums: [(key, seconds, plays)] best first.
    """
    first_entry = entries[0][0] if entries else None
    buckets = period_buckets(period, first_entry, now)
    since = buckets[0][0].timestamp() if period != "all" else 0
    bars = [[0, 0] for _ in buckets]
    edges = [b[0].timestamp() for b in buckets]
    songs, artists, albums = {}, {}, {}
    seconds = plays = 0
    for start, path, secs, n in entries:
        if start < since:
            continue
        seconds += secs
        plays += n
        # Which bar: the last one starting at or before this listen.
        i = len(edges) - 1
        while i > 0 and edges[i] > start:
            i -= 1
        if edges[0] <= start:
            bars[i][0] += secs
            bars[i][1] += n
        for table, key in [(songs, path)] + [(artists, k) for k in artists_of(path)] + [(albums, album_of(path))]:
            if key is None:
                continue
            row = table.setdefault(key, [0, 0])
            row[0] += secs
            row[1] += n

    def ranked(table):
        return sorted(((k, s, n) for k, (s, n) in table.items()), key=lambda r: (-r[1], -r[2]))

    return {
        "seconds": seconds, "plays": plays,
        "buckets": [(b[2], b[3], s, n) for b, (s, n) in zip(buckets, bars)],
        "songs": ranked(songs), "artists": ranked(artists), "albums": ranked(albums),
    }


def fmt_duration(seconds):
    """1 h 05 min / 42 min / 35 s."""
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds} s"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} min"
    hours, minutes = divmod(minutes, 60)
    if hours < 100:
        return f"{hours} h {minutes:02d} min"
    return f"{hours:,} h"
