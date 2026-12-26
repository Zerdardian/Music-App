"""The endless loop while it plays (see loops.py for where a loop comes from).

The song is decoded into memory in the player's format (analysis.py). Then the player goes over to it, without a jump:
the piece of sound that's about to be heard is compared with the song in memory to find the exact sample it's at
(the music stream says that only to about a tenth of a second), and from there the player pauses the music stream
and this plays the song from memory instead, in the equalizer's route (equalizer.py), on the same thread as the
sound. At the end of the loop it jumps back to its start on the exact sample, so there's no gap or click. Everything
else that's heard (a sound effect, the end of the song before in a crossfade) still comes through: this is added to it.

The main thread only changes it inside Equalizer.lock(), so the sound's thread never sees it half changed.
"""

import time

import numpy as np

SEARCH = 0.4            # seconds around the guess where the exact spot is looked for
SURE = 0.9              # how alike (0..1) the sound and the song must be to trust the spot found
TRIES = 40              # pieces to try (silence can't be matched): then the guess is used
JUMP_FADE = 0.03        # seconds: a jump that isn't at the loop's end (the loop was turned on after it) crosses over


class Looper:
    def __init__(self, pcm, rate, start, end, gain):
        """pcm: the whole song as int16 (frames, channels); start, end: the loop in frames; gain(): how loud it's
        played now (the player's volume and the rest)."""
        self.pcm, self.rate = pcm, rate
        self.start, self.end = int(start), int(end)
        self.gain = gain
        self.state = "sync"         # sync: finding the spot; synced: found, the stream still plays; on: it plays
        self.guess = 0              # where the stream is, about (frames), when sync started
        self._tries = 0
        self.at = 0                 # the next frame to play (synced: where the stream is)
        self.looping = True         # jump at the end of the loop
        self.passes = 1             # this is the how-manieth time through the loop
        self.times = None           # loop this many times, then go on (None: forever)
        self.until = None           # loop until then (time.monotonic()), then go on
        self.fade_after = False     # after the last loop: fade out (instead of playing the song's own ending)
        self.fade = None            # [frames left, frames in all] while fading out
        self.held = False           # paused: nothing played, nothing moves on
        self.done = False           # the song is over
        self._cross = None          # [the old spot, frames of crossing left]

    @property
    def position(self):
        return self.at / self.rate

    # ------------------------------------------------------------ on the sound's thread
    def fill(self, piece):
        """A piece of sound (frames, channels) int16, changed in place."""
        n = len(piece)
        if self.state == "sync":
            self._sync(piece)
            return
        if self.state == "synced":
            self.at += n
            return
        if self.held or self.done:
            return
        out = np.zeros((n, self.pcm.shape[1]), np.float32)
        got = 0
        while got < n and not self.done:
            stop = self.end if self.looping and self.at < self.end else len(self.pcm)
            take = min(n - got, stop - self.at)
            if take > 0:
                out[got:got + take] = self.pcm[self.at:self.at + take]
                if self._cross is not None:
                    self._crossing(out, got, take)
                self.at += take
                got += take
            if self.at >= len(self.pcm):
                self.done = True
            elif self.looping and self.at >= self.end:
                if self._last_pass():           # no more: on into the song's own ending (or a fade)
                    self.finish(fade=self.fade_after)
                else:
                    self.at = self.start
                    self.passes += 1
        if self.fade is not None:
            left, total = self.fade
            curve = np.clip((left - np.arange(n)) / total, 0, 1).astype(np.float32)
            out *= curve[:, None]
            self.fade[0] = left - n
            if self.fade[0] <= 0:
                self.done = True
        mixed = piece.astype(np.float32) + out * self.gain()
        piece[:] = np.clip(mixed, -32768, 32767).astype(np.int16)

    def _sync(self, piece):
        """Find the exact frame this piece of the stream starts at."""
        self._tries += 1
        n = len(piece)
        heard = piece.astype(np.float32).mean(axis=1)
        energy = float(np.sqrt(np.mean(heard ** 2)))
        found = None
        if energy > 30:
            wide = int(SEARCH * self.rate)
            lo, hi = max(0, self.guess - wide), min(len(self.pcm) - n, self.guess + wide)
            if hi > lo:
                song = self.pcm[lo:hi + n].astype(np.float32).mean(axis=1)
                size = 1
                while size < len(song) + n:
                    size *= 2
                corr = np.fft.irfft(np.fft.rfft(song, size) * np.conj(np.fft.rfft(heard, size)), size)[:hi - lo + 1]
                windows = np.sqrt(np.maximum(np.convolve(song ** 2, np.ones(n, np.float32), "valid")[:hi - lo + 1], 1e-9))
                score = corr / (windows * np.sqrt(float(np.sum(heard ** 2))) + 1e-9)
                best = int(np.argmax(score))
                if score[best] >= SURE:
                    found = lo + best
        if found is None and self._tries >= TRIES:
            found = max(0, min(self.guess, len(self.pcm) - 1))
        if found is not None:
            self.at = found + n
            self.state = "synced"
        else:
            self.guess += n

    def _last_pass(self):
        """Was this the last time through the loop?"""
        return (self.times is not None and self.passes >= self.times) or \
               (self.until is not None and time.monotonic() >= self.until)

    def _crossing(self, out, got, take):
        old, left = self._cross
        k = min(take, left)
        total = int(JUMP_FADE * self.rate)
        part = ((left - np.arange(k)) / total).astype(np.float32)[:, None]
        ending = self.pcm[old:old + k].astype(np.float32)
        if len(ending) < k:
            ending = np.concatenate((ending, np.zeros((k - len(ending), self.pcm.shape[1]), np.float32)))
        out[got:got + k] = out[got:got + k] * (1 - part) + ending * part
        self._cross = [old + k, left - k] if left - k > 0 else None

    # ------------------------------------------------------------ from the main thread (in Equalizer.lock())
    def begin(self, guess_seconds):
        self.guess = int(guess_seconds * self.rate)
        self.state, self._tries = "sync", 0

    def take_over(self):
        """The stream is paused now: this plays. Past the loop's end already: back to its start with a short crossing."""
        self.state = "on"
        if self.looping and self.at >= self.end:
            self._cross = [self.at, int(JUMP_FADE * self.rate)]
            self.at = self.start
            self.passes += 1

    def seek(self, seconds):
        self.at = max(0, min(int(seconds * self.rate), len(self.pcm) - 1))
        self.done = False

    def finish(self, fade=False, seconds=6.0):
        """No more loops: the song goes on to its own end, or fades out (over `seconds`) and is over."""
        self.looping = False
        if fade and self.fade is None:
            frames = int(seconds * self.rate)
            self.fade = [frames, frames]
