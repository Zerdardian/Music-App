"""The user's own styling: CSS or SCSS on top of the overlay's standard look.

CSS goes to the overlay as it is. (Rules inside rules work too: OBS understands those.)
As soon as something is used that only SCSS has, such as $variables, @mixin or // comments,
it's translated with libsass. That's a separate module, installed when the user asks for it.
While there's a mistake in it, the overlay keeps the last styling that worked.
"""

import importlib.util
import os
import re
import subprocess
import sys

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
WAIT = 500                # ms after the last key before it's used
HERE = os.path.dirname(os.path.abspath(__file__))

_SKIP = r"/\*.*?(?:\*/|\Z)|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'|url\([^)\n]*\)"
_SCSS = re.compile(r"\$[\w-]|#\{|//|&[\w-]|"
                   r"@(?:mixin|include|extend|function|return|if|else|each|for|while|use|forward|debug|warn)\b")
# Newer CSS that libsass thinks is its own; in capitals it leaves these alone, and browsers don't mind.
_NEWER = re.compile(_SKIP + r"|//[^\n]*|\b(?:rgba?|hsla?)\((?=[^;{}]*?(?:/|var\())|(?<![\w-])(?:min|max)\(", re.DOTALL)
# Runs on its own, with a time limit: "@while true" would keep it busy forever.
_TRANSLATE = """
import sys, sass
try:
    css = sass.compile(string=sys.stdin.buffer.read().decode("utf-8"), output_style="expanded")
except sass.CompileError as exc:
    sys.stderr.buffer.write(str(exc).encode("utf-8"))
    sys.exit(3)
sys.stdout.buffer.write(css.encode("utf-8"))
"""

OVERVIEW = """/* This comes on top of the standard look. The parts:

   #panel     everything together, with the background
   #cover     the album cover
   #words     the box around the title, artist and progress bar
   #title     #artist
   #requester who requested the song (#requester b: the name)
   #avatar    their profile picture
   #likes     the heart with the number of likes from chat
   #liker     who liked it, for a few seconds (#liker b)
   .heart     the hearts that float up
   #bar       the progress bar
   #done      the part of it that has played

   #tape  #disc  #board  #tag        parts of only some looks: the
                                     cassette, the record, the station
                                     board and "Now playing"

   body.bar  .card  .words  .cassette  .record  .blocky
   .departures  .strip               the chosen look. Some need it in
                                     front: body.record #panel { … }
   body.right                        on the right side
   body.paused                       the music is paused
   body.shown                        the overlay is visible
                                     (opacity of #panel)

   var(--accent)  var(--text)  var(--soft)   the colours
   var(--cover)                      the cover, for a background
   1rem is 10 pixels, and grows along with the size in OBS */

#panel {
  border-radius: 3rem;
  border: .3rem solid var(--accent);
}
"""


COUNTDOWN = """/* This comes on top of the standard look. The parts:

   #panel     everything together, with the background
   #label     the text above the time
   #time      the time that's left. In the look Flip clock each digit
              is a .leaf, and in Digital a .seg
   #ring      the ring, with #track and #left (what's left)
   #sign      the label of the Banner
   #bar       the bar under it
   #done      the part of it that's over

   body.left  body.center  body.right   the chosen place
   body.card  .digits  .ring  .flip  .digital  .blocky  .banner  .thin
                                     the look. Some looks need it in
                                     front: body.ring #panel { … }
   body.beat                         the last minute, if it beats
   body.soon                         the last minute
   body.over                         the stream starts: #time has the
                                     other text, and #label is gone
   body.away                         a break
   body.shown                        it's visible (opacity of #panel)

   var(--accent)  var(--text)  var(--soft)   the colours
   1rem is 10 pixels, and grows along with the size in OBS */

#panel {
  border-radius: 3rem;
  border: .3rem solid var(--accent);
}

/* the last minute */
body.soon #time {
  color: var(--accent);
}
"""


QUEUE = """/* This comes on top of the standard look. The parts:

   #panel     everything together, with the background
   #head      #title, and #more ("+ 3 more")
   #songs     the songs. In each .song:
     .number  its place
     .cover   the album cover
     .words   .name (the title) and .who (who requested it, or
              the artist: that one is .who.artist)
   #how       how to request a song
   #none      what it says without songs: .text and .ask
   .place     an empty place (only in Covers)

   .song.asked                       it's a request
   .song.new                         a song that was just queued
   body.list  .covers  .next  .departures  .blocky  .mixtape
   .line  .ticker                    the chosen look
   body.empty                        requests are open, without songs
   body.up                           the list goes from bottom to top
   body.right                        it's on the right side
   body.shown                        it's visible (opacity of #panel)

   var(--accent)  var(--text)  var(--soft)   the colours
   1rem is 10 pixels, and grows along with the size in OBS */

.song.asked .name {
  color: var(--accent);
}
"""


EVENTLIST = """/* The list of what happened on stream, of Stream helper: a source of its own in OBS (/events/list). It looks like
   the queue, and this comes on top of that look. The parts:

   #panel     everything together, with the background
   #head      #title
   #songs     the rows. In each .song:
     .number  what it is, such as RAID
     .words   .name (who it was) and .who (what happened)

   .song.follow  .song.sub  .song.gift  .song.raid  .song.bits
   .song.reward  .song.sound  .song.command   the kind
   .song.event                       every row
   body.shown                        it's visible (opacity of #panel)
   body.list  .bubbles  .log (Blocky)  .arrivals  .receipt
   .guestbook  .line  .ticker        the chosen look

   var(--accent)  var(--text)  var(--soft)   the colours
   1rem is 10 pixels, and grows along with the size in OBS */

.song.raid .number {
  color: #ff8a5b;
}
"""


CHAT = """/* The chat of Stream helper: a source of its own in OBS (/chat), and one with a single message, large (/chat/one). This comes
   on top of the look you chose there. The parts:

   #chat      everything together (in the look Panel it's #panel, with #title)
   #rows      the messages. In each .msg:
     .by      .badge (a picture) and .user
     .text    what they said, with .emote for each emote

   .msg.mark                         it's highlighted
   .msg.big                          only emotes
   body.clean  body.bubbles  body.panel  body.blocky     the look
   body.down                         new ones come in at the top
   body.one                          the source with one message
   body.shown                        it's visible (opacity of #chat)

   var(--name)  the colour of who said it;  var(--mark)  that of the highlight
   var(--accent)  var(--text)  var(--soft)   the colours of the overlay
   1rem is 10 pixels, and grows along with the size in OBS */

body.clean .msg {
  font-weight: 600;
}
"""


POLL = """/* The polls and predictions of Stream helper: a source of its own in OBS (/poll). This comes on top of the look you chose
   there. The parts:

   #panel     everything together, with the background
   #head      #title (the question) and #time
   #answers   the answers. In each .answer:
     .name    what it is
     .part    how much of the votes, in %
     .many    how many points (a prediction with two answers)
     .fill    its bar
   #one       who won a prediction: #tell #winner #share #top

   .answer.win                       it won
   body.card  body.bar  body.columns  body.blocky     the look
   body.poll  body.prediction        what it is
   body.duel                         a prediction with two answers, in Card
   body.ended                        nobody can choose any more
   body.won                          who won is shown
   body.shown                        it's visible (opacity of #panel)

   var(--p)  how much of the votes, from 0 to 1;  var(--own)  the colour of an answer
   var(--accent)  var(--text)  var(--soft)   the colours
   1rem is 10 pixels, and grows along with the size in OBS */

.answer.win {
  outline: .2rem solid var(--accent);
}
"""


GOAL = """/* The goals of Stream helper: each is a source of its own in OBS (/goal/1, /goal/2, …). This comes on top of the look you
   chose there. The parts:

   #goal      everything together, with the background
   #track     the bar (#fill: how far it is)
   #icon  #text  #count (#now and #target)
   #last      who helped last, such as “+1 NightOwl”
   #reached   GOAL REACHED!  (#confetti: the pieces)

   body.goal                          always there
   body.follows  body.subs  body.bits   what it counts, so “.goal.subs” is only for goals of subs
   body.bar  body.slim  body.counter     the look
   body.reached                       the goal is reached
   body.shown                         it's visible

   var(--p)  how far, from 0 to 1;  var(--own)  its colour
   var(--accent)  var(--text)  var(--soft)   the colours
   1rem is 10 pixels, and grows along with the size in OBS */

.goal.subs #fill {
  /* a goal of subs only */
}
"""


BIG = """/* This comes on top of the standard look. The parts:

   #back      the background (#back div: the blurred cover)
   #panel     everything in front of it
   #cover     the album cover
   #words     everything next to it
   #count     the countdown: #label and #time
   #song      #title  #artist  #likes
   #bar       the progress bar (#done: what has played)
   #times     the times under it: #at and #length

   body.cover  body.color  body.dark  body.none
                                     the chosen background
   body.away                         a break
   body.over                         the stream starts
   body.paused                       the music is paused
   body.alone                        a countdown without a song

   var(--accent)  var(--text)  var(--soft)   the colours
   var(--cover)                      the cover, for a background
   1rem is 10 pixels on a screen of 1920 x 1080 */

#time {
  color: var(--accent);
}
"""


EVENTS = """/* The alerts of Stream helper: a source of their own in OBS (/events). This comes on top of the standard look. The parts:

   #panel     everything together, with the background
   #picture   the sign
   #title     the big line
   #text      the line under it (#text b: the viewer's name)
   #label     the small line above it, for some variations

   body.follow  body.sub  body.gift  body.raid  body.bits  body.goal
                                     the kind of alert
   body.card  body.unlocked  body.bubble  body.banner
   body.letters  body.line           the variation, or yours
   body.left  body.right  body.top  body.bottom
                                     where it comes from
   body.small                        the small one
   body.shown                        it's visible (opacity of #panel)

   var(--own)                        the colour of this alert
   var(--accent)  var(--text)  var(--soft)   the colours
   1rem is 10 pixels, and grows along with the size in OBS

   These change every variation at once: */

body {
  --fill: #1b1030e0;                 /* the background */
  --edge: .3rem solid var(--own);    /* the line around it */
  --round: 2.4rem;                   /* its corners */
  --ink: #fff;                       /* the letters */
}

/* Only raids */
body.raid #title {
  color: #ffd84a;
}
"""


ALERT = """/* This comes on top of the standard look. The parts:

   #panel     everything together, with the background
   #picture   the picture, or the sign (#picture.own: your picture)
   #title     the name of the sound
   #text      the line under it (#text b: the viewer's name)
   #label     "Sound unlocked" and "Just in"
   .spark     the sparks around a rare one

   body.card  body.unlocked  body.bubble  body.banner
   body.letters  body.line           the variation, or yours
   body.sound-sad-trombone           only this sound
   body.group-jokes                  every sound in this group
   body.left  body.right  body.top  body.bottom
                                     where it comes from
   body.small                        the small one
   body.rolling                      the names roll by, for a random one
   body.rare                         a rare one
   body.bits                         paid with Bits (#bits: how many, if that's shown)
   body.shown                        it's visible (opacity of #panel)

   var(--own)                        the colour of this alert
   var(--accent)  var(--text)  var(--soft)   the colours
   1rem is 10 pixels, and grows along with the size in OBS

   These change every variation at once: */

body {
  --fill: #1b1030e0;                 /* the background */
  --edge: .3rem solid var(--own);    /* the line around it */
  --round: 2.4rem;                   /* its corners */
  --ink: #fff;                       /* the letters */
}

/* Only one sound */
body.sound-sad-trombone #picture {
  animation: shake .5s infinite;
}
"""


def standard(page="overlay.html"):
    """The overlay's (or another page's) own CSS, as a starting point."""
    with open(os.path.join(HERE, page), encoding="utf-8") as f:
        page = f.read()
    return page.split("/* parts */", 1)[1].split("/* end of parts */", 1)[0].strip() + "\n"


def comments(text):
    """Where the comments are: [(start, end)]."""
    return [m.span() for m in re.finditer(_SKIP + r"|//[^\n]*", text, re.DOTALL) if m.group()[0] == "/"]


def is_scss(text):
    return bool(_SCSS.search(re.sub(_SKIP, " ", text, flags=re.DOTALL)))


def installed():
    importlib.invalidate_caches()
    return importlib.util.find_spec("sass") is not None


def install():
    result = subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check",
                             "--only-binary", ":all:", "libsass"], stdin=subprocess.DEVNULL, capture_output=True,
                            encoding="utf-8", errors="replace", timeout=300, creationflags=NO_WINDOW)
    if result.returncode or not installed():
        raise RuntimeError((result.stderr or result.stdout).strip()[-1500:])


class Mistake(Exception):
    """Something's wrong in the styling. line: where (from 1), or None."""

    def __init__(self, text, line=None):
        super().__init__(text)
        self.line = line


class SassNeeded(Exception):
    """It's SCSS, and libsass isn't installed."""


def _check_css(text):
    """Browsers skip mistakes in CSS without a word, so at least look at the { }."""
    if text.rfind("/*") > text.rfind("*/"):
        raise Mistake("A comment isn't closed: */ is missing.", text.count("\n", 0, text.rfind("/*")) + 1)
    code = re.sub(_SKIP, lambda m: re.sub(r"[^\n]", " ", m.group()), text, flags=re.DOTALL)
    still_open = []
    for match in re.finditer(r"[{}\n]", code):
        if match.group() == "{":
            still_open.append(match.start())
        elif match.group() == "}":
            if not still_open:
                raise Mistake("There's a } too many.", code.count("\n", 0, match.start()) + 1)
            still_open.pop()
    if still_open:
        raise Mistake("A } is missing for this {.", code.count("\n", 0, still_open[-1]) + 1)


def translate(text):
    """The CSS for what the user typed. Slow for SCSS, so for a background thread."""
    if not is_scss(text):
        _check_css(text)
        return text
    if not installed():
        raise SassNeeded()
    text = _NEWER.sub(lambda m: m.group().upper() if re.fullmatch(r"(?:rgba?|hsla?|min|max)\(", m.group())
                      else m.group(), text)
    try:
        result = subprocess.run([sys.executable, "-c", _TRANSLATE], input=text.encode("utf-8"), capture_output=True,
                                timeout=10, creationflags=NO_WINDOW, cwd=HERE)
    except subprocess.TimeoutExpired:
        raise Mistake("This takes too long. Is there a loop that never ends?") from None
    if result.returncode:
        said = result.stderr.decode("utf-8", "replace")
        line = re.search(r"on line (\d+)(?::\d+)? of stdin", said)
        raise Mistake(said.strip().split("\n")[0].removeprefix("Error: ") or "SCSS can't read this.",
                      int(line.group(1)) if line else None)
    return result.stdout.decode("utf-8").removeprefix('@charset "UTF-8";\n').removeprefix("﻿")


class Styling:
    def __init__(self, api, changed, file="style.scss"):
        """file: where the user's text is kept. changed(): called when the CSS for the overlay, or the message about it, is new."""
        self.api = api
        self.changed = changed
        self.css = ""            # what the overlay uses
        self.mistake = None      # a Mistake, or None
        self.needs_sass = False
        self.installing = False
        self.install_error = ""
        self._path = os.path.join(api.data_dir, file)
        self._round = 0          # goes up with each change, so only the last one counts
        self._unsaved = False
        try:
            with open(self._path, encoding="utf-8") as f:
                self.text = f.read()
        except (OSError, ValueError):
            self.text = ""
        self._use(self._round)

    def edit(self, text):
        """The user typed something: save and use it in a moment."""
        if text == self.text:
            return
        self.text, self._unsaved = text, True
        self._round += 1
        number = self._round
        self.api.after(WAIT, lambda: self._use(number))

    def save(self):
        if not self._unsaved:
            return
        self._unsaved = False
        try:
            os.makedirs(os.path.dirname(self._path), exist_ok=True)
            with open(self._path + ".tmp", "w", encoding="utf-8", newline="\n") as f:
                f.write(self.text)
            os.replace(self._path + ".tmp", self._path)
        except OSError as exc:
            self.api.log(f"can't save the styling: {exc!r}")

    def _use(self, number):
        if number != self._round:
            return               # there's a newer change
        self.save()
        text = self.text

        def work():
            try:
                return translate(text), None
            except (Mistake, SassNeeded) as exc:
                return None, exc

        def done(result, error):
            if number != self._round:
                return
            css, problem = result if error is None else (None, Mistake(f"Something went wrong: {error}"))
            self.needs_sass = isinstance(problem, SassNeeded)
            self.mistake = problem if isinstance(problem, Mistake) else None
            if css is not None:
                self.css = css
            self.changed()
        self.api.run_in_background(work, done)

    def again(self):
        self.needs_sass = False
        self._use(self._round)

    def add_sass(self):
        if self.installing:
            return
        self.installing, self.install_error = True, ""

        def done(_, error):
            self.installing = False
            if error is None:
                self.api.log("libsass installed")
            else:
                self.install_error = "Installing didn't work. Check your internet connection and try again."
            self._use(self._round)
            self.changed()
        self.api.run_in_background(install, done)
        self.changed()


CREDITS = """/* The credits of Stream helper: a source of its own in OBS (/credits, 1920 × 1080). This comes on top of the look you chose
   there. The parts:

   #roll  #rolling        Roll: everything that rolls up: h1 (the title), h2 (a heading), .item (a name or a song), small (for who)
   #cards #top #deck      Song cards: .card with .cover, b (the song) and span (its artist); .card.thanks at the end
   #ticker #line          Ticker: b (the title) and a span for each part

   body.roll  body.cards  body.ticker     the look
   body.shown                             while it rolls

   var(--head)  the colour of the headings;  var(--accent)  var(--text)  var(--soft)   the colours
   1rem is 10 pixels at 1080 high, and grows along with the size in OBS */

#rolling h2 {
  color: var(--accent);
}
"""


LEAGUE = """/* League of Legends, from Stream helper: a source of its own in OBS (/league, 800 × 200). This comes on top of the card you chose
   there. The parts:

   #rank        the rank card: #emblem (Riot's picture, or our own drawing), #queue (SOLO/DUO or FLEX), #rankname, #today, #me (#icon, #riotid)
   #kda         the KDA: #champ (a picture, or the name), #score, #more
   #line        one line: a span for each part, .tierword for the rank
   #endorsed    the line that Riot asks for when its pictures are shown

   body.rank  body.kda  body.line                     the look
   body.standard  body.glass  body.bare               the card
   body.solo  body.flex                               the queue that's shown
   body.iron … body.challenger                        the tier
   body.shown                                         while it's shown

   var(--tier)  the colour of the tier;  var(--accent)  var(--text)  var(--soft)   the colours
   1rem grows along with the height of the source */

#queue {
  letter-spacing: .1em;
}
"""


LEAGUEALERTS = """/* The alerts of League of Legends, from Stream helper: a source of their own in OBS (/league/alerts), such as a kill, a
   pentakill or Victory. This comes on top of the standard look. The parts:

   #panel     everything together, with the background
   #picture   the sign
   #title     the big line
   #text      the line under it (#text b: the name)
   #label     the small line above it, for some variations

   body.card  body.unlocked  body.bubble  body.banner
   body.letters  body.line           the variation, or yours
   body.left  body.right  body.top  body.bottom
                                     where it comes from
   body.small                        the small one
   body.shown                        it's visible (opacity of #panel)

   var(--own)                        the colour of this alert
   var(--accent)  var(--text)  var(--soft)   the colours
   1rem is 10 pixels, and grows along with the size in OBS */

body {
  --round: 2.4rem;                   /* its corners */
}
"""

WALL = """/* The emote wall, from Stream helper: a see-through source of its own over the whole screen (/chat/wall). The emotes of chat
   float, rain or pile up; when many use the same one, a combo shows. This comes on top of the standard look. The parts:

   .e              one emote that comes over the screen
   .combos         where the combos are: .bottomleft  .bottomright  .topleft  .topright
   .combo          one combo: img (the emote), .count (×14), .word (COMBO), .name, .bar (i: the time left to join)
   .combo.final    when it ends (“COMBO!”), just before it goes
   .combo.middle   a combo in the middle of the screen (“Where: In the middle”)

   var(--gold)  the colour of the combo
   1vh is 1% of the height of the source */

.combo {
  --gold: #f5c84b;
}
"""
