"""Plays sounds on an output of their own, next to the player's music.

pygame has one output for everything, so this asks SDL (the library under pygame) for a second one. A
thread mixes the sounds in small pieces, and gives them to SDL a moment before they're heard: so a busy
window doesn't make them stutter. Everything with that output happens on this thread.
"""

import ctypes
import os
import threading
import time

import numpy as np
import pygame

RATE = 44100                    # of every sound here
AHEAD = 0.1                     # seconds that are given to SDL beforehand
IDLE = 5                        # seconds without a sound after which the output is closed
STOP = 0.04                     # seconds to fade out over when a sound is stopped: no click
_FLOAT = 0x8120                 # AUDIO_F32SYS


class _Spec(ctypes.Structure):
    _fields_ = [("freq", ctypes.c_int), ("format", ctypes.c_uint16), ("channels", ctypes.c_uint8),
                ("silence", ctypes.c_uint8), ("samples", ctypes.c_uint16), ("padding", ctypes.c_uint16),
                ("size", ctypes.c_uint32), ("callback", ctypes.c_void_p), ("userdata", ctypes.c_void_p)]


def _library(kind=ctypes.CDLL):
    sdl = kind(os.path.join(os.path.dirname(pygame.__file__), "SDL2.dll"))      # (the one pygame uses too)
    sdl.SDL_OpenAudioDevice.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.POINTER(_Spec), ctypes.POINTER(_Spec),
                                        ctypes.c_int]
    sdl.SDL_OpenAudioDevice.restype = sdl.SDL_GetQueuedAudioSize.restype = ctypes.c_uint32
    sdl.SDL_QueueAudio.argtypes = [ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32]
    sdl.SDL_PauseAudioDevice.argtypes = [ctypes.c_uint32, ctypes.c_int]
    for function in (sdl.SDL_GetQueuedAudioSize, sdl.SDL_GetAudioDeviceStatus, sdl.SDL_CloseAudioDevice):
        function.argtypes = [ctypes.c_uint32]
    sdl.SDL_GetError.restype = ctypes.c_char_p
    return sdl


def devices():
    """The names of the outputs of this PC."""
    try:
        from pygame._sdl2.audio import get_audio_device_names
        return list(get_audio_device_names(False))
    except Exception:
        return []


class Voice:
    """A sound that plays."""

    def __init__(self, data, gain, longest):
        """data: frames × 2 numbers from -1 to 1; longest: seconds after which it fades out (0: never)."""
        self._data, self._gain, self._at = data, gain, 0
        self._fade = RATE // 2                      # how many frames fading out takes…
        self._fade_at = len(data) + self._fade      # … and where that starts
        if longest and len(data) > longest * RATE:
            self._fade_at = int(longest * RATE) - self._fade
        self._heard_until = None                    # when the last piece that was mixed has been heard
        self.failed = False

    @property
    def length(self):
        """Seconds."""
        return min(len(self._data), self._fade_at + self._fade) / RATE

    @property
    def started(self):
        """Was its first piece given to the output?"""
        return self._at > 0

    @property
    def over(self):
        return self.failed or self._heard_until is not None and time.monotonic() >= self._heard_until

    @property
    def position(self):
        return max(0.0, min(self.length, self._at / RATE - AHEAD))

    def stop(self):
        self._fade, self._fade_at = int(STOP * RATE), min(self._fade_at, self._at)

    def _mix(self, block):
        """Add the next piece to the block. Returns False after the last one."""
        at, fade, fade_at = self._at, self._fade, self._fade_at
        piece = self._data[at:at + len(block)] * self._gain
        if at + len(piece) > fade_at:
            piece *= np.clip(1 - (np.arange(at, at + len(piece)) - fade_at) / fade, 0, 1)[:, None]
        block[:len(piece)] += piece
        self._at = at + len(block)
        return self._at < min(len(self._data), fade_at + fade)


class Output:
    def __init__(self, log):
        self._log = log
        self._sdl = _library()
        # For what's done all the time and takes no time: Python doesn't let another thread go first then.
        self._quick = _library(ctypes.PyDLL)
        self._voices = []
        self._wake = threading.Condition()
        self._thread = None
        self._closing = False
        self._let_go = False            # close the output: the player changes its own (see let_go)
        self._device = 0
        self._opening = threading.Lock()    # held while it's being opened
        self._wanted = (None, None)     # the output to use, and the one for when that's gone
        self._opened = None             # the one that's open now
        self.volume = 1.0
        self.gone = False               # the wanted output wasn't there the last time

    def play(self, data, gain, longest, device, instead):
        """Start a sound, and return its Voice. device: the name of the output, None for the standard one;
        instead: the one to use when that isn't there."""
        voice = Voice(data, gain, longest)
        with self._wake:
            self._wanted = (device, instead)
            self._voices.append(voice)
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, daemon=True, name="sound-effects")
                self._thread.start()
            self._wake.notify()
        return voice

    def stop(self):
        with self._wake:
            for voice in self._voices:
                voice.stop()

    def let_go(self):
        """The player is about to close its output, which ends all of SDL's audio: close this one first. (Its number
        could be the player's after that.) A sound that plays goes on once the player has its output again."""
        with self._wake:
            self._let_go = True
            self._wake.notify()
        with self._opening:         # (if it's being opened right now)
            pass
        until = time.monotonic() + 2
        while self._device and time.monotonic() < until:
            time.sleep(0.005)
        with self._wake:
            if not self._voices:
                self._let_go = False

    def close(self):
        with self._wake:
            self._closing = True
            self._wake.notify()
        if self._thread is not None:
            self._thread.join(2)

    # ------------------------------------------------------------ on its own thread
    def _run(self):
        try:
            while not self._closing:
                with self._wake:
                    if not self._voices:
                        woken = self._let_go or self._wake.wait(IDLE if self._device else None)
                        if not self._voices and (self._let_go or not woken):
                            self._shut()    # (nothing for a while, or the player changes its output)
                    starting = len(self._voices) > 0
                if starting and not self._closing:
                    self._play()
        except Exception as exc:
            self._log(f"the output stopped: {exc!r}")
            with self._wake:
                self._fail()
                self._thread = None
        finally:
            self._shut()

    def _play(self):
        """Until there's no sound left."""
        if not self._open():
            with self._wake:
                self._fail()
            return
        volume = self.volume
        while not self._closing:
            if self._let_go or self._quick.SDL_GetAudioDeviceStatus(self._device) == 0:     # (or it was unplugged)
                self._shut()
                if not self._open():
                    with self._wake:
                        self._fail()
                    return
            waiting = self._quick.SDL_GetQueuedAudioSize(self._device) / 8 / RATE
            size = int((AHEAD - waiting) * RATE)
            if size < RATE // 100:
                time.sleep(0.01)
                continue
            with self._wake:
                voices = list(self._voices)
            if not voices:
                return
            block = np.zeros((size, 2), np.float32)
            for voice in voices:
                if not voice._mix(block):
                    voice._heard_until = time.monotonic() + waiting + size / RATE
                    with self._wake:
                        self._voices.remove(voice)
            block *= np.linspace(volume, self.volume, size, dtype=np.float32)[:, None]
            volume = self.volume
            np.clip(block, -1, 1, out=block)
            self._quick.SDL_QueueAudio(self._device, block.ctypes.data, block.nbytes)

    def _fail(self):
        for voice in self._voices:
            voice.failed = True
        self._voices.clear()

    def _open(self):
        """Make sure the wanted output is open, or else the other one."""
        first, instead = self._wanted
        if self._device and not self._let_go and self._opened == first and self._sdl.SDL_GetAudioDeviceStatus(self._device):
            return True
        self._shut()
        while True:
            if self._let_go:
                time.sleep(0.2)                 # now the player closes its output…
                self._let_go = False
            until = time.monotonic() + 3
            while not pygame.mixer.get_init() and time.monotonic() < until and not self._closing:
                time.sleep(0.02)                # … and opens it again: without that, there's no audio at all
            with self._opening:
                if not self._let_go:
                    return self._open_one(first, instead)

    def _open_one(self, first, instead):
        for name in dict.fromkeys((first, instead, None)):      # (None: the standard output of Windows)
            wanted = _Spec(RATE, _FLOAT, 2, 0, 512, 0, 0, None, None)
            device = self._sdl.SDL_OpenAudioDevice(name.encode("utf-8") if name else None, 0, ctypes.byref(wanted),
                                                   ctypes.byref(_Spec()), 0)
            if device:
                self._sdl.SDL_PauseAudioDevice(device, 0)
                self._device, self._opened, self.gone = device, name, name != first
                return True
            self._log(f"can't play on {name or 'the standard output'}: "
                      + (self._sdl.SDL_GetError() or b"").decode("utf-8", "replace"))
        return False

    def _shut(self):
        if self._device:
            self._sdl.SDL_CloseAudioDevice(self._device)
            self._device = 0                    # (only now: let_go waits for this)
