"""Audio engine: wraps pygame's mixer and keeps track of position, pause and volume."""

import collections
import os
import threading
import time

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import numpy as np
import pygame
from mutagen import File as MutagenFile

from .equalizer import BUFFER, Equalizer

SUPPORTED_EXTENSIONS = {".mp3", ".ogg", ".wav", ".flac", ".opus"}
CROSSFADE_CHOICES = (0, 2, 3, 4, 5, 6, 8, 10, 12)   # crossfade lengths offered, in seconds; 0 = off
SOFT_CHOICES = (0, 0.2, 0.3, 0.5, 1)   # fade lengths offered for play / pause / stop, in seconds; 0 = off
SOFT_STEP = 15   # ms between the volume steps of such a fade
GLIDE_STEP = 40           # ms; the same for a volume that changes slowly


def track_length(path):
    """Return the track length in seconds, or 0 if it can't be read."""
    try:
        audio = MutagenFile(path)
        if audio is not None and audio.info is not None:
            return float(audio.info.length)
    except Exception:
        pass
    return 0.0


def _first_int(value):
    """'3/12' -> 3, '2004-05-01' -> 2004, '' -> 0."""
    digits = ""
    for ch in str(value).strip():
        if ch.isdigit():
            digits += ch
        elif digits:
            break
    return int(digits) if digits else 0


# Raw (non-"easy") tag names, for formats like WAV whose tags mutagen can't
# map to simple names. ID3 frames come first, then MP4/M4A atoms.
_RAW_KEYS = {
    "title": ("TIT2", "\xa9nam"),
    "artist": ("TPE1", "\xa9ART"),
    "album": ("TALB", "\xa9alb"),
    "albumartist": ("TPE2", "aART"),
    "tracknumber": ("TRCK", "trkn"),
    "discnumber": ("TPOS", "disk"),
    "date": ("TDRC", "TYER", "\xa9day"),
    "genre": ("TCON", "\xa9gen"),
}


def _tag(tags, name):
    """Read one tag as text from either an 'easy' or a raw tag object."""
    if not tags:
        return ""
    keys = (name,) + _RAW_KEYS.get(name, ())
    for key in keys:
        try:
            value = tags.get(key)
        except Exception:
            value = None
        if value is None:
            continue
        if hasattr(value, "text"):          # ID3 frame
            value = value.text
        if isinstance(value, (list, tuple)):
            value = value[0] if value else ""
            if isinstance(value, tuple):    # MP4 trkn/disk: (3, 12)
                value = value[0]
        value = str(value).strip()
        if value:
            return value
    return ""


def read_metadata(path):
    """Read a file's tags once. Missing tags fall back to sensible defaults."""
    meta = {"title": "", "artist": "", "album": "", "albumartist": "",
            "tracknumber": 0, "discnumber": 0, "year": "", "genre": "", "length": 0.0}
    for easy in (True, False):
        try:
            audio = MutagenFile(path, easy=easy)
        except Exception:
            audio = None
        if audio is None:
            continue
        if audio.info is not None and not meta["length"]:
            meta["length"] = float(getattr(audio.info, "length", 0) or 0)
        tags = audio.tags
        for key in ("title", "artist", "album", "albumartist", "genre"):
            if not meta[key]:
                meta[key] = _tag(tags, key)
        for key in ("tracknumber", "discnumber"):
            if not meta[key]:
                meta[key] = _first_int(_tag(tags, key))
        if not meta["year"]:
            year = _first_int(_tag(tags, "date"))
            meta["year"] = str(year) if year else ""
        if meta["title"] and meta["artist"] and meta["album"]:
            break
    if not meta["title"]:
        meta["title"] = os.path.splitext(os.path.basename(path))[0]
    if not meta["artist"]:
        meta["artist"] = meta["albumartist"]
    return meta


FOLDER_COVER_NAMES = ("cover", "folder", "front", "album", "albumart")
IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp", ".bmp")


def read_embedded_cover(path):
    """Return the raw bytes of a song's embedded cover image, or None."""
    try:
        audio = MutagenFile(path)
    except Exception:
        return None
    if audio is None:
        return None

    # FLAC keeps pictures outside the tags.
    pictures = getattr(audio, "pictures", None)
    if pictures:
        front = [p for p in pictures if p.type == 3]  # 3 = front cover
        return (front or pictures)[0].data

    tags = audio.tags
    if not tags:
        return None
    try:
        # ID3 (MP3, WAV, AIFF): APIC frames.
        if hasattr(tags, "getall"):
            frames = tags.getall("APIC")
            if frames:
                front = [f for f in frames if f.type == 3]
                return (front or frames)[0].data
        # MP4 / M4A.
        if "covr" in tags and tags["covr"]:
            return bytes(tags["covr"][0])
        # Ogg Vorbis / Opus: base64-encoded FLAC picture blocks.
        blocks = tags.get("metadata_block_picture")
        if blocks:
            import base64
            from mutagen.flac import Picture
            return Picture(base64.b64decode(blocks[0])).data
    except Exception:
        pass
    return None


def find_folder_cover(path):
    """Look for cover.jpg / folder.png / etc. next to the song; return its path or None."""
    folder = os.path.dirname(path)
    try:
        names = os.listdir(folder)
    except OSError:
        return None
    images = [n for n in names if os.path.splitext(n)[1].lower() in IMAGE_EXTENSIONS]
    for wanted in FOLDER_COVER_NAMES:
        for name in images:
            if os.path.splitext(name)[0].lower() == wanted:
                return os.path.join(folder, name)
    return None


def track_title(path):
    """Return 'Artist - Title' from tags when available, else the file name."""
    meta = read_metadata(path)
    return f"{meta['artist']} - {meta['title']}" if meta["artist"] else meta["title"]


def output_devices():
    """Names of the audio outputs (speakers, headphones, ...) SDL can play on.

    Needs the mixer to be running (a Player does that when it's created)."""
    try:
        from pygame._sdl2.audio import get_audio_device_names
        return list(get_audio_device_names(False))  # False = outputs, not microphones
    except Exception:
        return []


class ReadAhead:
    """Reads songs that are about to start once, in the background, so they're in Windows' file cache. On a slow disk the
    first start of a song can take a quarter of a second (an MP3 is read through when it starts), and that's all on the
    app's thread; after this it takes a few ms. Reading a file doesn't hold up the app."""

    WHOLE = 64_000_000          # bytes: a file up to this is read whole, a bigger one only its start (PART)
    PART = 8_000_000
    KEEP = 600                  # seconds: a song read this recently isn't read again
    WAITING = 4                 # at most this many songs wait to be read: the newest ones

    def __init__(self):
        self._wanted = collections.deque()
        self._read = {}         # path -> when it was read
        self._lock = threading.Condition()
        self._thread = None

    def ask(self, path, urgent=False):
        """Read this song soon; urgent: it's starting now (before the others that wait)."""
        if not path:
            return
        with self._lock:
            if time.monotonic() - self._read.get(path, -self.KEEP) < self.KEEP:
                return
            if path in self._wanted:
                if not urgent:
                    return
                self._wanted.remove(path)
            self._wanted.appendleft(path) if urgent else self._wanted.append(path)
            while len(self._wanted) > self.WAITING:
                self._wanted.pop()
            if self._thread is None:
                self._thread = threading.Thread(target=self._work, daemon=True, name="read-ahead")
                self._thread.start()
            self._lock.notify()

    def _work(self):
        while True:
            with self._lock:
                while not self._wanted:
                    self._lock.wait()
                path = self._wanted.popleft()
            try:
                left = os.path.getsize(path)
                left = left if left <= self.WHOLE else self.PART
                with open(path, "rb") as f:
                    while left > 0:
                        piece = f.read(min(left, 1 << 20))
                        if not piece:
                            break
                        left -= len(piece)
            except OSError:
                pass
            with self._lock:
                self._read[path] = time.monotonic()
                if len(self._read) > 200:
                    for old in sorted(self._read, key=self._read.get)[:100]:
                        del self._read[old]


READ_AHEAD = ReadAhead()


class Player:
    """Plays one song at a time on pygame's music stream.

    Crossfade: the end of the old song (decoded beforehand into memory, see
    analysis.py) carries on on a sound channel and fades out, while the new
    song fades in on the music stream.
    Volume levelling: each song gets a gain on top of the volume slider.
    Soft start and stop: play and pause/stop fade the sound in and out over
    `soft` seconds. `paused` changes right away; the music itself is paused or
    stopped once it's silent (_settle() does that at once, for anything that
    can't wait). Skipping to another song while one plays works the same way:
    `current` changes right away, the old song fades out in half that time and
    then the new one is loaded and fades in.
    """

    def __init__(self, schedule=None):
        """schedule(ms, function): runs a function a bit later (Tk's root.after),
        needed for the soft start and stop."""
        self._schedule = schedule
        self.soft = 0.0          # seconds to fade over on play, pause and stop (0 = off)
        self._ramp = 1.0         # where that fade is now (a factor)
        self._ramp_to = 1.0      # where it's going
        self._ramp_time = 0.0    # when the last step was
        self._ramp_timer = False # a step is scheduled
        self._ramp_over = 0.0    # how many seconds a full fade takes
        self._pending = None     # "pause", "stop" or "load": what to do once it's silent
        self._next = None        # for "load": [path, start, gain] of the song skipped to
        self.on_error = None     # called with (path, exception) if that song can't be loaded
        self.device = None       # output device name; None = system default
        self.on_output_change = None    # called right before the output is closed and opened again
        self.equalizer = Equalizer()
        self.equalizer.loudness = lambda: self._effective_volume()
        self.loop_route = False  # the endless loop wants the equalizer's route (see looper.py)
        self._large_buffer = False
        self._init_mixer(None)
        self.current = None      # path of the loaded track
        self.length = 0.0        # seconds
        self.paused = False
        self._cued = False       # loaded by cue() but not started yet
        self._offset = 0.0       # seconds where playback last (re)started
        self._volume = 0.7
        self._gain = 1.0         # volume levelling for the current song (a factor)
        self._fade = 1.0         # sleep timer fading the music out (a factor)
        # More factors, which change slowly: "level" (a scene of the stream wants it softer) and "end" (the music
        # fades out, see MusicApp.ending). name -> [now, where to, how much in a second, what to do then]
        self._glides = {"level": [1.0, 1.0, 0.0, None], "end": [1.0, 1.0, 0.0, None], "cut": [1.0, 1.0, 0.0, None]}
        # A trimmed song (see trims.py): `length` is where it stops; cut_fade: seconds it fades in at a cut
        self.trimmed = False
        self.cut_fade = 0.0
        self._glide_time = 0.0
        self._glide_timer = False
        self._tail_at = 1.0      # those factors when the tail started
        self._tail = None        # channel playing the end of the previous song (crossfade)
        self._preview = None     # channel playing a piece of a song to listen to first (see play_preview)
        self._apply_volume()

    def _init_mixer(self, device):
        options = {"devicename": device} if device else {}
        wanted = self.equalizer.on or self.equalizer.metering or self.loop_route
        if wanted:
            options["buffer"] = BUFFER
        pygame.mixer.init(**options)
        self._large_buffer = wanted
        if wanted:
            self.equalizer.attach()
        pygame.mixer.set_reserved(2)   # channel 0: the fading-out end of a song; 1: a preview

    @property
    def audio_format(self):
        """(frequency, size, channels) the mixer plays in: crossfade audio must match it."""
        return pygame.mixer.get_init()

    # --- output device --------------------------------------------------
    def set_device(self, device):
        """Switch to another output device (None = system default).

        Whatever is playing carries on from the same spot. Returns True on
        success; if the device can't be opened, falls back to the default
        and returns False.
        """
        self._settle()
        resume = self.current is not None and (self.paused or pygame.mixer.music.get_busy())
        position, paused = self.position, self.paused

        self.stop_tail()
        self.stop_preview()
        self.drop_loop(route=False)
        pygame.mixer.music.stop()
        self.equalizer.detach()
        if self.on_output_change is not None:
            self.on_output_change()
        pygame.mixer.quit()
        ok = True
        try:
            self._init_mixer(device)
            self.device = device or None
        except pygame.error:
            self._init_mixer(None)
            self.device = None
            ok = False
        self._apply_volume()

        if self.current is not None:
            try:
                pygame.mixer.music.load(self.current)
                if self._cued:
                    pass  # still waiting for the first play: nothing to restart
                elif resume:
                    self._start_at(position)
                    if paused:
                        self._pause_music()
                        self.paused = True
            except pygame.error:
                self.current = None
        return ok

    def _pause_music(self):
        with self.equalizer.lock():
            pygame.mixer.music.pause()
            if self.looping:
                self.equalizer.looper.held = True

    def _unpause_music(self):
        with self.equalizer.lock():
            if self.looping:                    # (the stream stays paused: the loop plays)
                self.equalizer.looper.held = False
            else:
                pygame.mixer.music.unpause()

    # --- the endless loop (looper.py) -------------------------------------
    @property
    def looping(self):
        """Does the song play from memory now (the endless loop)?"""
        looper = self.equalizer.looper
        return looper is not None and looper.state == "on"

    @property
    def looper(self):
        return self.equalizer.looper

    def start_loop(self, pcm, start, end):
        """Loop the song that plays between start and end (seconds). pcm: the whole song in the mixer's format. Can open
        the output again the first time (with the larger buffer). Returns False if it can't be done."""
        from .looper import Looper
        if self.current is None or self._pending or self._cued:
            return False
        frequency, size, channels = self.audio_format
        samples = np.frombuffer(pcm, dtype=np.int16)
        samples = samples[:len(samples) // channels * channels].reshape(-1, channels)
        if not 0 <= start < end <= len(samples) / frequency:
            return False
        self.loop_route = True
        if not self.equalizer.attached:
            if not (self._large_buffer and self.equalizer.attach()):
                self.set_device(self.device)
            if not self.equalizer.attached:
                self.loop_route = False
                return False
        looper = Looper(samples, frequency, round(start * frequency), round(end * frequency), self._effective_volume)
        with self.equalizer.lock():
            looper.begin(self.position)
            looper.held = self.paused
            self.equalizer.looper = looper
        return True

    def loop_step(self):
        """(Often, from the app.) The spot was found: the stream pauses and the loop plays on from there."""
        looper = self.equalizer.looper
        if looper is not None and looper.state == "synced":
            with self.equalizer.lock():
                pygame.mixer.music.pause()
                looper.held = self.paused
                looper.take_over()

    def drop_loop(self, route=True):
        """No more loop (another song, stop, …). The stream isn't touched. route=False: keep the route (the output opens
        again)."""
        if self.equalizer.looper is not None:
            with self.equalizer.lock():
                self.equalizer.looper = None
        if not route:
            return
        if self.loop_route and not self.equalizer.on and not self.equalizer.metering and self._schedule is not None:
            self._schedule(500, self._equalizer_off)
        self.loop_route = False

    def set_equalizer(self, on, bands):
        """The equalizer on or off, and its bands (see equalizer.py). Turning it on the first time opens the output
        again with a larger buffer, so the sound is gone for a moment. Returns False if it can't be used here."""
        self.equalizer.set(on, bands)
        if on and not self.equalizer.attached:
            if not (self._large_buffer and self.equalizer.attach()):
                self.set_device(self.device)
            if not self.equalizer.attached:
                self.equalizer.set(False, bands)
                return False
        elif not on and self.equalizer.attached and self._schedule is not None:
            self._schedule(500, self._equalizer_off)        # (first it goes back to the plain sound)
        return True

    def _equalizer_off(self):
        if not self.equalizer.on and not self.equalizer.metering and not self.loop_route:
            self.equalizer.detach()

    def set_meter(self, on):
        """Measure the music for the moving bars (see Equalizer.levels), or stop. It goes through the equalizer's route,
        so turning it on the first time can open the output again with a larger buffer (the sound is gone for a moment).
        Returns False if it can't be used here."""
        self.equalizer.metering = bool(on)
        if on and not self.equalizer.attached:
            if not (self._large_buffer and self.equalizer.attach()):
                self.set_device(self.device)
            if not self.equalizer.attached:
                self.equalizer.metering = False
                return False
        elif not on and self.equalizer.attached and not self.equalizer.on and self._schedule is not None:
            self._schedule(500, self._equalizer_off)
        return True

    # --- playback -------------------------------------------------------
    def load_and_play(self, path, start=0.0, length=None, gain=None, fade_in=0.0, trimmed=False, cut_fade=0.0):
        """Play a song. gain: volume levelling factor (None = keep the current one).
        fade_in: seconds to fade in over; also keeps a crossfading song's end playing.
        trimmed: it stops at `length` (before the end of the file); cut_fade: it fades in at a cut."""
        self._trim(trimmed, cut_fade)
        if not fade_in and self._can_fade() and (self.is_playing or self._pending):
            # Skipping: the song that's playing fades out first.
            if not os.path.isfile(path):
                raise FileNotFoundError("The file isn't there any more.")
            READ_AHEAD.ask(path, urgent=True)       # (read while the other one fades out)
            self.length = length if length else track_length(path)
            self.current = path
            self.paused = self._cued = False
            self._next = [path, start, gain]
            self._pending = "load"
            self._fade_to(0.0, self.soft / 2)
            return
        # A soft start only out of silence: songs that follow each other (an
        # album without gaps) have to start at full volume.
        silent = self.current is None or self.paused
        self._settle()
        if not fade_in:
            self.stop_tail()
            if silent:
                fade_in = self.soft
        self.drop_loop()
        self._uncut()
        pygame.mixer.music.load(path)
        self.current = path
        self.length = length if length else track_length(path)
        self._cued = False
        if gain is not None:
            self._gain = gain
            self._apply_volume()
        self._start_at(start, int(fade_in * 1000))

    def cue(self, path, start=0.0, length=None, gain=None, trimmed=None, cut_fade=0.0):
        """Load a song and get it ready at `start` seconds, without playing.

        It counts as paused: toggle_pause() starts it from that spot. Used to
        resume the song from last time when the app starts.
        """
        if trimmed is not None:
            self._trim(trimmed, cut_fade)
        if self._pending == "load":
            self._pending = "stop"         # that song isn't needed any more
        self._settle()
        self.drop_loop()
        self._uncut()
        pygame.mixer.music.load(path)
        self.current = path
        self.length = length if length else track_length(path)
        if gain is not None:
            self._gain = gain
            self._apply_volume()
        self._offset = max(0.0, min(start, self.length or start))
        self.paused = True
        self._cued = True

    def _trim(self, trimmed, cut_fade):
        self.trimmed, self.cut_fade = bool(trimmed), cut_fade

    def _uncut(self):
        """(A new song starts: no fade of a cut any more. Not before: the song that goes may have faded out at its cut.)"""
        if self._glides["cut"][0] != 1.0 or self._glides["cut"][1] != 1.0:
            self.glide("cut", 1.0)

    def _start_at(self, seconds, fade_ms=0):
        if self.cut_fade and seconds > 0:       # (a cut: in softly)
            fade_ms = max(fade_ms, int(self.cut_fade * 1000))
        try:
            pygame.mixer.music.play(start=seconds, fade_ms=fade_ms)
            self._offset = seconds
        except pygame.error:
            # Some formats can't start mid-track; fall back to the beginning.
            pygame.mixer.music.play(fade_ms=fade_ms)
            self._offset = 0.0
        self.paused = False

    def toggle_pause(self, soft=True):
        """Pause or carry on. soft=False: at once, without the short fade."""
        if self.current is None:
            return
        soft = soft and self._can_fade()
        if self._pending == "load":
            if soft:                       # the new song will wait, or start after all
                self.paused = not self.paused
                return
            self._settle()
        if self._cued:                     # first play after cue(): start there
            self._cued = False
            self._start_at(self._offset, int(self.soft * 1000) if soft else 0)
            return
        if not self.paused:
            self.paused = True
            self._pending = "pause"
            if soft and pygame.mixer.music.get_busy():
                self._fade_to(0.0)
            else:
                self._settle()
            return
        self.paused = False
        if self._pending:                  # still fading out: just turn back
            self._pending = None
        else:
            if soft:
                self._set_ramp(0.0)
            self._unpause_music()
            if self._tail is not None:
                self._tail.unpause()
        if soft:
            self._fade_to(1.0)
        else:
            self._settle()

    def stop(self):
        audible = self.is_playing or self._pending is not None
        self.paused = False
        self._cued = False
        self._pending = "stop"
        if audible and self._can_fade():
            self._fade_to(0.0)
        else:
            self._settle()

    def _stop_now(self):
        self.drop_loop()
        self.stop_tail()
        pygame.mixer.music.stop()
        self.paused = False
        self._cued = False
        self._offset = 0.0

    def seek(self, seconds):
        if self.current is None:
            return
        seconds = max(0.0, min(seconds, self.length or seconds))
        if self._pending == "load":        # not started yet: just move the start point
            self._next[1] = seconds
            return
        self._settle()
        if self._cued:                     # not started yet: just move the start point
            self._offset = seconds
            return
        if self.looping:                   # (the song plays from memory)
            with self.equalizer.lock():
                self.equalizer.looper.seek(seconds)
            return
        if self.equalizer.looper is not None:
            self.drop_loop()
        was_paused = self.paused
        self._start_at(seconds)
        if was_paused:
            self._pause_music()
            self.paused = True

    def restart(self):
        """Play the current song from the start again."""
        if self.is_playing and self._can_fade() and os.path.isfile(self.current):
            self.load_and_play(self.current, length=self.length)
        else:
            self.seek(0)

    # --- soft start and stop --------------------------------------------
    def _can_fade(self):
        return self.soft > 0 and self._schedule is not None

    def _set_ramp(self, value):
        self._ramp = value
        self._apply_volume()
        if self._tail is not None:
            # With two values this sets the balance, which works on top of the
            # crossfade's own fade-out (that one keeps setting the plain volume).
            self._balance_tail()

    def _balance_tail(self):
        if self._tail is not None:
            value = min(1.0, self._ramp * self._slow() / self._tail_at) if self._tail_at else self._ramp
            self._tail.set_volume(value, value)

    # --- factors that change slowly ---------------------------------------
    def _slow(self):
        return self._glides["level"][0] * self._glides["end"][0] * self._glides["cut"][0]

    def glide(self, name, target, seconds=0.0, then=None):
        """Go to this factor ("level" or "end", 0 to 1) in so many seconds; then() once it's there. A new one takes
        the place of the one before, whose then() isn't called any more."""
        glide = self._glides[name]
        target = max(0.0, min(1.0, target))
        if not seconds or self._schedule is None:
            glide[:] = [target, target, 0.0, None]
            self._apply_volume()
            self._balance_tail()
            if then is not None:
                then()
            return
        glide[:] = [glide[0], target, max(0.05, abs(target - glide[0])) / seconds, then]
        if not self._glide_timer:
            self._glide_timer, self._glide_time = True, time.monotonic()
            self._schedule(GLIDE_STEP, self._glide_step)

    def _glide_step(self):
        self._glide_timer = False
        now = time.monotonic()
        passed, self._glide_time = min(now - self._glide_time, 0.1), now
        over = []
        for glide in self._glides.values():
            value, target, speed, then = glide
            if value != target:
                step = speed * passed
                glide[0] = min(target, value + step) if target > value else max(target, value - step)
            elif then is not None:          # (one step later: the last one is really heard)
                glide[3] = None
                over.append(then)
        self._apply_volume()
        self._balance_tail()
        for then in over:
            then()
        if not self._glide_timer and any(g[0] != g[1] or g[3] is not None for g in self._glides.values()):
            self._glide_timer = True
            self._schedule(GLIDE_STEP, self._glide_step)

    def _fade_to(self, target, seconds=None):
        self._ramp_to = target
        self._ramp_over = seconds or self.soft
        self._ramp_time = time.monotonic()
        if not self._ramp_timer:
            self._ramp_timer = True
            self._schedule(SOFT_STEP, self._ramp_step)

    def _ramp_step(self):
        self._ramp_timer = False
        if self._ramp == self._ramp_to:    # settled, or there was nothing to fade
            if self._pending:
                self._settle()
            return
        now = time.monotonic()
        passed = now - self._ramp_time
        # (If the app was busy for a moment, carry on from here instead of jumping. Not for the song that's left when
        # skipping: it goes on time, so the next one isn't kept waiting; a quicker drop is fine for a song that's going.)
        if not (self._pending == "load" and self._ramp_to < self._ramp):
            passed = min(passed, 0.04)
        step = passed / self._ramp_over
        self._ramp_time = now
        if self._ramp_to > self._ramp:
            self._set_ramp(min(self._ramp_to, self._ramp + step))
        else:
            self._set_ramp(max(self._ramp_to, self._ramp - step))
        if self._ramp != self._ramp_to or self._pending:
            # (Once silent, one more step, so the silence is really played
            # before the music is paused or stopped.)
            self._ramp_timer = True
            self._schedule(SOFT_STEP, self._ramp_step)

    def _settle(self):
        """End a soft start or stop right now: do the pause or stop it was
        waiting for, and go back to the normal volume."""
        pending, self._pending = self._pending, None
        paused = self.paused
        if pending == "pause":
            self._pause_music()
            if self._tail is not None:
                self._tail.pause()
        elif pending in ("stop", "load"):
            self._stop_now()
        self._ramp_to = 1.0
        if self._ramp != 1.0:
            self._set_ramp(1.0)
        if pending == "load":
            (path, start, gain), self._next = self._next, None
            try:
                if paused:
                    self.cue(path, start, self.length, gain)
                    return
                self.drop_loop()
                self._uncut()
                pygame.mixer.music.load(path)
                if gain is not None:
                    self._gain = gain
                    self._apply_volume()
                self._start_at(start, int(self.soft * 500))
            except Exception as exc:
                self.current = None
                if self.on_error is not None:
                    self.on_error(path, exc)

    # --- crossfade ------------------------------------------------------
    def fade_out_with(self, tail_start, pcm):
        """Hand the current song over to a sound channel for its last seconds:
        `pcm` is the song's audio from `tail_start` seconds to its end, in the
        mixer's format. It plays from the current spot and fades out to the end.
        The music stream is then free for the next song (load_and_play with
        fade_in). Returns False (nothing changed) if it can't be done."""
        self._settle()
        if self.looping:                   # (it ends by itself: a crossfade waits until the song really ends)
            return False
        frequency, size, channels = self.audio_format
        frame = abs(size) // 8 * channels
        skip = max(0, int((self.position - tail_start) * frequency)) * frame
        remaining = len(pcm) - skip
        if remaining < frequency * frame // 4:       # under a quarter second left: not worth it
            return False
        try:
            sound = pygame.mixer.Sound(buffer=bytes(memoryview(pcm)[skip:]))
            channel = pygame.mixer.Channel(0)
            channel.set_volume(self._effective_volume())
            channel.play(sound)
            self._tail_at = self._slow()
            channel.fadeout(int(remaining / frame / frequency * 1000))
        except pygame.error:
            return False
        pygame.mixer.music.stop()
        self._tail = channel
        return True

    def stop_tail(self):
        if self._tail is not None:
            try:
                self._tail.stop()
            except pygame.error:
                pass
            self._tail = None

    # --- a preview --------------------------------------------------------
    def play_preview(self, path, seconds=30):
        """Play a short sound file on a channel of its own, at the volume of the slider, at most `seconds` long.
        The song that's loaded isn't touched: pause it first. Raises pygame.error if the file can't be played."""
        self.stop_preview()
        sound = pygame.mixer.Sound(path)
        channel = pygame.mixer.Channel(1)
        channel.set_volume(self._volume)
        channel.play(sound, maxtime=int(seconds * 1000))
        self._preview = channel

    def play_clip(self, pcm):
        """A piece of sound in the mixer's format (the loop editor's jump), on the preview's channel, at the slider's volume."""
        self.stop_clip()
        try:
            channel = pygame.mixer.Channel(1)
            channel.set_volume(self._volume)
            channel.play(pygame.mixer.Sound(buffer=pcm))
            self._clip = channel
        except pygame.error:
            self._clip = None

    def stop_clip(self):
        clip, self._clip = getattr(self, "_clip", None), None
        if clip is not None:
            try:
                clip.stop()
            except pygame.error:
                pass

    def play_sound(self, path, volume):
        """A very short sound over the music, on the same output. volume: 0 to 1. Returns False if it can't be played."""
        try:
            sound = pygame.mixer.Sound(path)
            sound.set_volume(max(0.0, min(1.0, volume)))
            return sound.play(maxtime=5000) is not None
        except (pygame.error, OSError):
            return False

    def stop_preview(self):
        if self._preview is not None:
            try:
                self._preview.stop()
            except pygame.error:
                pass
            self._preview = None

    @property
    def previewing(self):
        """Is a preview playing?"""
        if self._preview is not None:
            try:
                if not self._preview.get_busy():
                    self._preview = None
            except pygame.error:            # the mixer was closed
                self._preview = None
        return self._preview is not None

    @property
    def crossfading(self):
        """True while the end of the previous song is still fading out."""
        if self._tail is not None and not self._tail.get_busy():
            self._tail = None
        return self._tail is not None

    def release(self):
        """Close the current file (so its tags can be rewritten) and return
        what restore() needs to carry on from the same spot."""
        self._settle()
        if self.current is None:
            return None
        state = (self.current, self.position, self.is_playing, self.length)
        pygame.mixer.music.stop()
        try:
            pygame.mixer.music.unload()
        except (AttributeError, pygame.error):
            pass
        return state

    def restore(self, state):
        """Reopen the file closed by release(), playing or paused as it was."""
        if state is None:
            return
        path, position, playing, length = state
        try:
            if playing:
                self.load_and_play(path, position, length)
            else:
                self.cue(path, position, length)
        except pygame.error:
            self.current = None

    # --- state ----------------------------------------------------------
    @property
    def position(self):
        """Current position in seconds."""
        if self._cued:
            return self._offset
        if self._pending == "stop":
            return 0.0
        if self._pending == "load":
            return self._next[1]
        if self.looping:
            return self.equalizer.looper.position
        ms = pygame.mixer.music.get_pos()
        if ms < 0:
            return self._offset
        return self._offset + ms / 1000.0

    @property
    def is_playing(self):
        if self._pending is not None:      # skipping counts as playing the new song
            return self._pending == "load" and not self.paused
        if self.looping:
            return not self.paused and not self.equalizer.looper.done
        return pygame.mixer.music.get_busy() and not self.paused

    def finished(self):
        """True when a track was playing and has reached its end (a trimmed one: where it's trimmed)."""
        if self.trimmed and self.current is not None and not self.paused and self._pending is None \
                and self.length and self.position >= self.length - 0.02:
            return True
        if self.looping:
            return self.current is not None and not self.paused and self._pending is None and self.equalizer.looper.done
        return self.current is not None and not self.paused and self._pending is None \
            and not pygame.mixer.music.get_busy()

    @property
    def volume(self):
        return self._volume

    @volume.setter
    def volume(self, value):
        self._volume = max(0.0, min(1.0, value))
        self._apply_volume()

    @property
    def gain(self):
        return self._gain

    @gain.setter
    def gain(self, value):
        if self._pending == "load":
            self._next[2] = value          # it's meant for the new song
            return
        self._gain = value
        self._apply_volume()

    @property
    def fade(self):
        return self._fade

    @fade.setter
    def fade(self, value):
        self._fade = max(0.0, min(1.0, value))
        self._apply_volume()

    def _effective_volume(self):
        # The slider sets the level; levelling turns songs up or down from there
        # (it can't go past full volume). The sleep timer's fade-out and the
        # soft start and stop come on top.
        return max(0.0, min(1.0, self._volume * self._gain)) * self._fade * self._ramp * self._slow()

    def _apply_volume(self):
        pygame.mixer.music.set_volume(self._effective_volume())
        if self._preview is not None:
            try:
                self._preview.set_volume(self._volume)
            except pygame.error:
                pass

    def quit(self):
        self.drop_loop()
        self.stop_tail()
        self.stop_preview()
        self.equalizer.detach()
        pygame.mixer.quit()
