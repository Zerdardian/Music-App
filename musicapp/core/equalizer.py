"""The equalizer: seven bands over everything that's played, also the end of a song in a crossfade.

SDL_mixer (which pygame plays with) can hand every piece of sound to a function just before it goes to the speakers.
pygame doesn't offer that, so it's asked for here with ctypes, and numpy does the filtering. Two things to know:

- That function is Python code on the thread of the sound, so it can have to wait for the rest of the player. While
  the equalizer is on, the player therefore plays in larger pieces (BUFFER), and Python switches threads faster.
- SDL keeps its lock while the function runs. A pygame call that wants that lock while it keeps Python to itself
  (pause and unpause do) would wait for ever, and so would the sound. So those are done inside `with lock():`, which
  gets SDL's lock first, without holding up Python.
"""

import collections
import contextlib
import ctypes
import os
import sys
import time

import numpy as np
import pygame

BANDS = (60, 150, 400, 1000, 2400, 6000, 15000)     # Hz
MOST = 12                                           # dB, up or down
FLAT = (0,) * len(BANDS)
PRESETS = {"Flat": FLAT,
           "More bass": (5, 4, 1, 0, -1, 2, 3),
           "Clear voices": (-4, -2, 0, 3, 4, 2, 0),
           "Soft": (2, 1, 0, -1, -2, -4, -6),
           "Small speakers": (-6, 2, 4, 1, 1, 2, 3)}
BUFFER = 4096           # samples in a piece while it's on (93 ms)
SWITCH = 0.0005         # seconds before Python lets another thread have a go, while it's on (usually 0.005)
TAPS = 4096             # length of the filter: long enough to keep 60 and 150 Hz apart
POST = -2               # SDL_mixer: everything together, instead of one channel
CEILING = 0.98          # of the loudest there can be
RECOVER = 1.5           # dB per second: how fast the level comes back after it was turned down
METER = 48             # bands the meter measures (for the moving bars in OBS)
CHUNK = 1024            # samples: the meter has a new measure this often (23 ms)
WINDOW = 2048           # samples it looks at for one (so low notes can be told apart)
LOWEST, HIGHEST = 50, 16000     # Hz
QUIET, RANGE = -70, 62  # dB: a band this soft is 0, and this much louder is 1
_EFFECT = ctypes.CFUNCTYPE(None, ctypes.c_int, ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p)


def clean(bands):
    """Seven whole numbers of dB, or flat if it's something else."""
    if isinstance(bands, (list, tuple)) and len(bands) == len(BANDS) and \
            all(isinstance(b, (int, float)) and not isinstance(b, bool) and b == b for b in bands):
        return tuple(int(round(max(-MOST, min(MOST, b)))) for b in bands)
    return FLAT


def curve(bands, frequencies):
    """How many dB each of these frequencies goes up or down: smoothly from band to band, and level outside them."""
    at = np.log2(np.maximum(frequencies, 1.0))
    points = np.log2(np.array(BANDS, float))
    i = np.clip(np.searchsorted(points, at) - 1, 0, len(BANDS) - 2)
    part = np.clip((at - points[i]) / (points[i + 1] - points[i]), 0.0, 1.0)
    part = (1 - np.cos(np.pi * part)) / 2
    bands = np.array(bands, float)
    return bands[i] * (1 - part) + bands[i + 1] * part


def make_filter(bands, rate):
    """The filter for these bands, as TAPS numbers. Minimum phase: it doesn't hold up the sound, and there's no
    echo before a drum."""
    size = TAPS * 4
    log = curve(bands, np.fft.rfftfreq(size, 1 / rate)) * (np.log(10) / 20)
    cepstrum = np.fft.irfft(log, size)
    cepstrum[1:size // 2] *= 2
    cepstrum[size // 2 + 1:] = 0
    taps = np.fft.irfft(np.exp(np.fft.rfft(cepstrum)), size)[:TAPS]
    fade = TAPS // 4
    taps[-fade:] *= (1 + np.cos(np.linspace(0, np.pi, fade))) / 2
    return taps


class Filter:
    """A filter, ready to use on pieces of sound."""

    def __init__(self, taps):
        self.taps = taps
        self._spectra = {}              # size -> spectrum

    def use(self, samples, length):
        """The last `length` samples of these, filtered."""
        size = 1
        while size < len(samples):      # (the part that goes around the end isn't used)
            size *= 2
        if size not in self._spectra:
            self._spectra[size] = np.fft.rfft(self.taps, size)[:, None]
        out = np.fft.irfft(np.fft.rfft(samples, size, axis=0) * self._spectra[size], size, axis=0)
        return out[len(samples) - length:len(samples)]


class Equalizer:
    def __init__(self):
        self.on = False
        self.bands = FLAT
        self._effect = None             # what SDL calls (kept: it's gone for ctypes otherwise); None: not in use
        self._mixer = self._sdl = None
        self._device = 0                # SDL's number for the output that's open
        self._rate, self._channels = 44100, 2
        self._filter = None             # the Filter there has to be; None: leave the sound as it is
        self._was = None                # the one the last piece had
        self._before = None             # the last TAPS - 1 samples of before
        self._level = 1.0               # turned down this much now, so it doesn't crackle
        # The meter: how loud each part of the music is, for the moving bars (see levels). It's on as long as something wants it.
        self.metering = False
        self.loudness = lambda: 1.0     # how loud the music is turned now (the player's volume and the rest): measures don't depend on it
        self._measures = collections.deque(maxlen=64)   # (when it's heard, [METER levels 0..1])
        self._heard = None              # the last WINDOW samples (mono) for the meter
        self._bins = None               # for each band: (first, last) bin of the spectrum
        self.looper = None              # the endless loop playing the song from memory (looper.py), or None

    # ------------------------------------------------------------ in and out of the sound
    def _libraries(self):
        if self._mixer is None:
            folder = os.path.dirname(pygame.__file__)
            mixer = ctypes.CDLL(os.path.join(folder, "SDL2_mixer.dll"))
            sdl = ctypes.CDLL(os.path.join(folder, "SDL2.dll"))
            mixer.Mix_RegisterEffect.argtypes = [ctypes.c_int, _EFFECT, ctypes.c_void_p, ctypes.c_void_p]
            mixer.Mix_UnregisterEffect.argtypes = [ctypes.c_int, _EFFECT]
            for name in ("SDL_LockAudioDevice", "SDL_UnlockAudioDevice", "SDL_GetAudioDeviceStatus"):
                getattr(sdl, name).argtypes = [ctypes.c_uint32]
            self._mixer, self._sdl = mixer, sdl

    @property
    def attached(self):
        return self._effect is not None

    def attach(self):
        """Put it in the sound that's open now. Returns False if that can't be done here."""
        if self.attached:
            return True
        opened = pygame.mixer.get_init()
        if not opened or opened[1] != -16:
            return False
        try:
            self._libraries()
            # Without its lock it isn't safe (see above), so the output has to be found. (1 is never used here.)
            device = next((n for n in range(2, 17) if self._sdl.SDL_GetAudioDeviceStatus(n) == 1), None)
        except (OSError, AttributeError):
            return False
        if device is None:
            return False
        self._device = device
        if (self._rate, self._channels) != (opened[0], opened[2]):
            self._rate, self._channels = opened[0], opened[2]
            self._shape()
        self._was, self._before, self._level = None, None, 1.0
        self._heard, self._bins = None, None
        self._measures.clear()
        effect = _EFFECT(self._piece)
        if not self._mixer.Mix_RegisterEffect(POST, effect, None, None):
            return False
        self._effect = effect
        self._switch = sys.getswitchinterval()
        sys.setswitchinterval(SWITCH)
        return True

    def detach(self):
        """Out of the sound. Always before the mixer is closed."""
        if self.attached:
            self._mixer.Mix_UnregisterEffect(POST, self._effect)
            self._effect = None
            sys.setswitchinterval(self._switch)

    @contextlib.contextmanager
    def lock(self):
        """Around a pygame call that could wait for the sound (see above)."""
        device = self._device if self.attached else 0
        if device:
            self._sdl.SDL_LockAudioDevice(device)
        try:
            yield
        finally:
            if device:
                self._sdl.SDL_UnlockAudioDevice(device)

    # ------------------------------------------------------------ what it does
    def set(self, on, bands):
        """The sound goes over to it in one piece, without a click."""
        self.on, self.bands = on, clean(bands)
        self._shape()

    def _shape(self):
        self._filter = Filter(make_filter(self.bands, self._rate).astype(np.float32)) if self.on and any(self.bands) else None

    def _piece(self, _channel, stream, size, _data):
        """On the thread of the sound: one piece that's about to be played, changed in place."""
        try:
            raw = np.ctypeslib.as_array(ctypes.cast(stream, ctypes.POINTER(ctypes.c_int16)), (size // 2,))
            looper = self.looper
            if looper is not None:
                looper.fill(raw.reshape(-1, self._channels))
            if self.metering:
                self._measure(raw.reshape(-1, self._channels))
            self._process(raw.reshape(-1, self._channels))
        except Exception:
            pass                        # (then this piece is heard as it was)

    def _process(self, piece):
        now, was = self._filter, self._was
        length = len(piece)
        new = piece.astype(np.float32)
        if self._before is None:
            self._before = np.zeros((TAPS - 1, piece.shape[1]), np.float32)
        samples = np.concatenate((self._before, new))
        self._before = samples[-(TAPS - 1):]
        self._was = now
        if now is None and was is None and self._level == 1.0:
            return
        out = new if now is None else now.use(samples, length)
        if now is not was:
            part = np.linspace(0, 1, length, dtype=np.float32)[:, None]
            out = (new if was is None else was.use(samples, length)) * (1 - part) + out * part
        piece[:] = np.clip(self._levelled(out), -32768, 32767).astype(np.int16)

    # ------------------------------------------------------------ the meter
    def _measure(self, piece):
        """How loud the parts of this piece are, CHUNK samples at a time, kept with when they'll be heard."""
        try:
            turned = float(self.loudness())
        except Exception:
            turned = 1.0
        mono = piece.astype(np.float32).mean(axis=1) / 32768.0
        mono = mono / turned if turned > 0.02 else mono * 0
        if self._heard is None or len(self._heard) != WINDOW:
            self._heard = np.zeros(WINDOW, np.float32)
        if self._bins is None:
            width = self._rate / WINDOW
            edges = np.geomspace(LOWEST, min(HIGHEST, self._rate / 2 - width), METER + 1)
            first = np.maximum(1, np.floor(edges[:-1] / width)).astype(int)
            self._bins = (first, np.maximum(first + 1, np.floor(edges[1:] / width).astype(int)), np.hanning(WINDOW).astype(np.float32))
        first, last, window = self._bins
        start = time.monotonic() + len(piece) / self._rate     # (the piece before it is still being heard)
        for at in range(0, len(mono), CHUNK):
            self._heard = np.concatenate((self._heard, mono[at:at + CHUNK]))[-WINDOW:]
            spectrum = np.abs(np.fft.rfft(self._heard * window)) / (WINDOW / 4)
            loudest = np.array([spectrum[a:b].max() for a, b in zip(first, last)])
            db = 20 * np.log10(np.maximum(loudest, 1e-9))
            self._measures.append((start + at / self._rate, np.clip((db - QUIET) / RANGE, 0, 1).round(2).tolist()))

    def levels(self):
        """What's heard now: METER numbers from 0 (the lowest notes) to 1 (high), or None when nothing is measured."""
        if not (self.metering and self.attached):
            return None
        now = time.monotonic()
        found = None
        for when, levels in list(self._measures):
            if when <= now:
                found = (when, levels)
        if found is None or now - found[0] > 0.3:
            return None
        return found[1]

    def _levelled(self, out):
        """Turned down when it would get too loud (that crackles), and slowly back up after."""
        length = len(out)
        loud = np.abs(out).max(axis=1)
        before = self._level
        after = min(1.0, before * 10 ** (RECOVER * length / self._rate / 20))
        most = CEILING * 32767
        peak = float(loud.max())
        if peak * after <= most:
            self._level = after
            return out if before == after == 1.0 else out * np.linspace(before, after, length)[:, None]
        level = min(before, most / peak)
        # Down before the first part that's too loud (at least over a few samples, or that clicks).
        first = max(64, int(np.argmax(loud * before > most)))
        gain = np.full(length, level)
        gain[:first] = np.linspace(before, level, first) if first <= length else gain[:first]
        self._level = level
        return out * gain[:, None]
