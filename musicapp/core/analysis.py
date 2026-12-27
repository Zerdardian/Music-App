"""Audio analysis in a helper process: loudness for volume levelling, the
last seconds of a song for crossfades, and tempo, energy and the like for moods.

Decoding a song takes ~0.3 s of CPU and holds Python's lock the whole time,
which would make the window stutter, so it runs in a separate process
(python -m musicapp.core.analysis) at below-normal priority. The app talks to
it with `Analyzer`: requests go in, results come back on a queue it polls.

Loudness is measured like EBU R128 / ReplayGain 2 (K-weighted, gated), in LUFS.
"""

import os
import pickle
import queue
import struct
import subprocess
import sys
import threading
from collections import deque

LEVEL_FORMAT = (22050, -16, 1)   # loudness is measured on a small mono copy
MAX_LEVEL_SECONDS = 30 * 60      # longer files (DJ mixes, audiobooks) aren't measured
MAX_TAIL_SECONDS = 15 * 60       # nor crossfaded: the whole file is decoded into memory

MONO_CORRECTION = 3.6

TAIL, URGENT, BACKGROUND = 0, 1, 2   # request priorities, most important first


# ------------------------------------------------------------------ protocol
def _send(stream, message):
    data = pickle.dumps(message, protocol=pickle.HIGHEST_PROTOCOL)
    stream.write(struct.pack("<I", len(data)) + data)
    stream.flush()


def _read_exact(stream, n):
    chunks = []
    while n:
        chunk = stream.read(n)
        if not chunk:
            return None
        chunks.append(chunk)
        n -= len(chunk)
    return b"".join(chunks)


def _receive(stream):
    """The next message, or None when the other side has gone."""
    head = _read_exact(stream, 4)
    if head is None:
        return None
    data = _read_exact(stream, struct.unpack("<I", head)[0])
    return None if data is None else pickle.loads(data)


# ------------------------------------------------------------------ the app's side
class Analyzer:
    """Starts the helper process on first use and talks to it."""

    MAX_RESTARTS = 3

    def __init__(self):
        self._proc = None
        self._lock = threading.Lock()
        self._results = queue.Queue()
        self._restarts = 0

    def _ensure(self):
        if self._proc is not None and self._proc.poll() is None:
            return True
        if self._proc is not None:
            self._restarts += 1       # it stopped (crashed): try again, a few times
            self._proc = None
        if self._restarts > self.MAX_RESTARTS:
            return False
        package_parent = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        env = dict(os.environ, SDL_AUDIODRIVER="dummy", PYGAME_HIDE_SUPPORT_PROMPT="1",
                   PYTHONPATH=os.pathsep.join(filter(None, [package_parent, os.environ.get("PYTHONPATH")])))
        flags = 0
        if sys.platform == "win32":
            flags = 0x08000000 | 0x00004000   # no console window; below-normal priority
        try:
            stderr = sys.stderr if sys.stderr is not None and sys.stderr.fileno() >= 0 else subprocess.DEVNULL
        except (AttributeError, OSError, ValueError):
            stderr = subprocess.DEVNULL
        try:
            self._proc = subprocess.Popen(
                [sys.executable, "-m", "musicapp.core.analysis"], stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=stderr, env=env, cwd=package_parent, creationflags=flags)
        except OSError:
            self._restarts = self.MAX_RESTARTS + 1
            return False
        threading.Thread(target=self._read_results, args=(self._proc,), daemon=True).start()
        return True

    def _read_results(self, proc):
        while True:
            try:
                message = _receive(proc.stdout)
            except Exception:
                message = None
            if message is None:
                return
            self._results.put(message)

    def _request(self, message):
        with self._lock:
            if not self._ensure():
                return False
            try:
                _send(self._proc.stdin, message)
                return True
            except (OSError, ValueError):
                return False

    def measure(self, path, urgent=False):
        """Ask for a song's loudness; the answer is ("level", path, mtime, size, lufs)."""
        return self._request(("level", URGENT if urgent else BACKGROUND, path))

    def mood(self, path):
        """Ask for what a song's mood is guessed from; the answer is ("mood", path, mtime, size, features)
        (features: see mood_features; None if it couldn't be measured)."""
        return self._request(("mood", BACKGROUND, path))

    def tail(self, path, audio_format, seconds, end=None):
        """Ask for the last `seconds` of a song decoded in the player's format (up to `end` seconds: a trimmed
        song); the answer is ("tail", path, start_seconds, pcm bytes) (pcm None if it failed)."""
        return self._request(("tail", TAIL, path, tuple(audio_format), seconds, end))

    def quality(self, path):
        """Ask how good a song sounds (see better.py); the answer is ("quality", path, mtime, size, details)
        (details None if it couldn't be read)."""
        return self._request(("quality", BACKGROUND, path))

    def loop(self, path, urgent=False, again=False):
        """Ask where a song's endless loop is (see loops.py); the answer is ("loop", path, mtime, size, result).
        again: Listen again, more thorough (then result["again"] is True)."""
        return self._request(("loop", URGENT if urgent else BACKGROUND, path) + ((True,) if again else ()))

    def whole(self, path, audio_format):
        """Ask for the whole song in the player's format (for the endless loop); the answer is ("whole", path,
        audio_format, pcm bytes) (pcm None if it failed)."""
        return self._request(("whole", TAIL, path, tuple(audio_format)))

    def forget_background(self):
        """Drop background measurements that haven't started yet."""
        if self._proc is not None:
            self._request(("clear",))

    def results(self):
        out = []
        while True:
            try:
                out.append(self._results.get_nowait())
            except queue.Empty:
                return out

    def close(self):
        with self._lock:
            proc, self._proc = self._proc, None
        if proc is None:
            return
        try:
            _send(proc.stdin, ("quit",))
            proc.stdin.close()
            proc.wait(timeout=1.5)
        except Exception:
            pass
        if proc.poll() is None:
            proc.kill()


# ------------------------------------------------------------------ loudness
# K-weighting filters from ITU-R BS.1770 (coefficients for 48 kHz). Applied in
# the frequency domain: only their strength at each frequency matters here.
_SHELF = ((1.53512485958697, -2.69169618940638, 1.19839281085285), (1.0, -1.69065929318241, 0.73248077421585))
_HIGHPASS = ((1.0, -2.0, 1.0), (1.0, -1.99004745483398, 0.99007225036621))


def _k_weight(np, freqs):
    z = np.exp(-2j * np.pi * freqs / 48000.0)   # z^-1

    def response(b, a):
        return (b[0] + b[1] * z + b[2] * z * z) / (a[0] + a[1] * z + a[2] * z * z)

    return np.abs(response(*_SHELF) * response(*_HIGHPASS)) ** 2


def loudness(np, samples, rate):
    """Integrated loudness (LUFS) of mono float samples, or None if silent/too short."""
    block = int(0.4 * rate)
    count = len(samples) // block
    if count == 0:
        return None
    weight = _k_weight(np, np.fft.rfftfreq(block, 1.0 / rate))
    powers = []
    for start in range(0, count, 256):          # in chunks, to keep memory low
        blocks = samples[start * block:min(count, start + 256) * block].reshape(-1, block)
        spectrum = np.fft.rfft(blocks, axis=1)
        powers.append(2.0 * (np.abs(spectrum) ** 2 * weight).sum(axis=1) / block ** 2)
    power = np.concatenate(powers)
    # A mono copy has about half the power of the stereo original: +3 dB (a bit
    # more for wide stereo; +3.6 matched ffmpeg's EBU R128 meter best on test songs).
    level = -0.691 + MONO_CORRECTION + 10 * np.log10(np.maximum(power, 1e-12))
    gated = power[level > -70.0]                 # absolute gate: ignore silence
    if not len(gated):
        return None
    relative = -0.691 + MONO_CORRECTION + 10 * np.log10(gated.mean()) - 10.0
    gated = power[(level > -70.0) & (level > relative)]
    return round(float(-0.691 + MONO_CORRECTION + 10 * np.log10(gated.mean())), 2)


# ------------------------------------------------------------------ moods
MOOD_SECONDS = 90           # only the middle of a song is looked at
_MAJOR = (6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88)    # Krumhansl's key profiles
_MINOR = (6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17)


def _clip(value):
    return max(0.0, min(1.0, float(value)))


def mood_features(np, samples, rate):
    """{"bpm", "energy" 0-1, "bright" 0-1, "minor" -1 (major) … 1 (minor), "steady" 0-1} of mono float samples,
    or None if it's too short or silent."""
    most = MOOD_SECONDS * rate
    if len(samples) > most:
        start = (len(samples) - most) // 2
        samples = samples[start:start + most]
    size, hop = 2048, 512
    count = (len(samples) - size) // hop
    if count < 64:
        return None
    window = np.hanning(size).astype(np.float32)
    freqs = np.fft.rfftfreq(size, 1.0 / rate)
    pitch = np.full(len(freqs), -1)
    usable = (freqs >= 55) & (freqs <= 2000)
    pitch[usable] = np.round(12 * np.log2(freqs[usable] / 440.0)).astype(int) % 12
    chroma = np.zeros(12)
    flux, rms, centroid = [], [], []
    previous = None
    for first in range(0, count, 256):
        frames = np.stack([samples[(first + i) * hop:(first + i) * hop + size] for i in range(min(256, count - first))])
        rms.append(np.sqrt((frames ** 2).mean(axis=1) + 1e-12))
        spectrum = np.abs(np.fft.rfft(frames * window, axis=1)).astype(np.float32)
        total = spectrum.sum(axis=1) + 1e-9
        centroid.append((spectrum * freqs).sum(axis=1) / total)
        logs = np.log1p(spectrum * 10)
        joined = logs if previous is None else np.vstack([previous[None, :], logs])
        flux.append(np.maximum(np.diff(joined, axis=0), 0).sum(axis=1))
        previous = logs[-1]
        energy_by_bin = (spectrum ** 2).sum(axis=0)
        np.add.at(chroma, pitch[usable], energy_by_bin[usable])
    rms, centroid, flux = np.concatenate(rms), np.concatenate(centroid), np.concatenate(flux)
    loud = rms > rms.max() * 0.05
    if not loud.any() or rms.max() < 1e-4:
        return None
    level = 20 * np.log10(rms[loud])
    # Tempo: how the onsets repeat (autocorrelation), between 60 and 180 beats a minute.
    onset = flux - flux.mean()
    corr = np.correlate(onset, onset, mode="full")[len(onset) - 1:]
    fps = rate / hop
    lags = np.arange(int(fps * 60 / 180), int(fps * 60 / 60) + 1)
    weights = np.exp(-0.5 * (np.log2(60 * fps / lags / 120) / 1.0) ** 2)      # (a slight preference around 120)
    strength = corr[lags] * weights
    best = lags[int(np.argmax(strength))]
    bpm = round(60 * fps / best, 1)
    steady_beat = _clip(corr[best] / (corr[0] + 1e-9) * 2.5)
    # Major or minor: the key profile that fits the notes best.
    chroma = chroma / (chroma.sum() + 1e-12)
    fits = [(np.corrcoef(chroma, np.roll(profile, key))[0, 1], kind) for key in range(12)
            for profile, kind in ((np.array(_MAJOR), "major"), (np.array(_MINOR), "minor"))]
    best_major = max(f for f, kind in fits if kind == "major")
    best_minor = max(f for f, kind in fits if kind == "minor")
    minor = max(-1.0, min(1.0, (best_minor - best_major) * 3))
    return {"bpm": float(bpm),
            "energy": round(_clip((level.mean() + 32) / 24) * 0.7 + _clip(flux.mean() / (flux.max() + 1e-9) * 3) * 0.3, 3),
            "bright": round(_clip((np.median(centroid[loud]) - 700) / 2800), 3),
            "minor": round(float(minor), 3),
            "steady": round(steady_beat * 0.6 + _clip(1 - level.std() / 9) * 0.4, 3)}


# ------------------------------------------------------------------ the helper process
def _worker():
    import numpy as np
    import pygame

    protocol_out = sys.stdout.buffer
    sys.stdout = sys.stderr            # stray prints mustn't corrupt the results stream
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x00004000)
        except Exception:
            pass

    pending = (deque(), deque(), deque())       # by priority
    wake = threading.Condition()
    state = {"quit": False}

    def read_requests():
        while True:
            try:
                message = _receive(sys.stdin.buffer)
            except Exception:
                message = None
            with wake:
                if message is None or message[0] == "quit":
                    state["quit"] = True
                elif message[0] == "clear":
                    pending[BACKGROUND].clear()
                else:
                    pending[message[1]].append(message)
                wake.notify()
            if state["quit"]:
                return

    threading.Thread(target=read_requests, daemon=True).start()
    mixer_format = [None]

    def decode(path, audio_format):
        if mixer_format[0] != audio_format:
            if mixer_format[0] is not None:
                pygame.mixer.quit()
            frequency, size, channels = audio_format
            pygame.mixer.init(frequency=frequency, size=size, channels=channels)
            mixer_format[0] = audio_format
        return pygame.mixer.Sound(path)

    def measure(path):
        stat = os.stat(path)
        sound = decode(path, LEVEL_FORMAT)
        if sound.get_length() > MAX_LEVEL_SECONDS:
            return stat, None
        samples = np.frombuffer(sound.get_raw(), dtype=np.int16).astype(np.float32) / 32768.0
        del sound
        return stat, loudness(np, samples, LEVEL_FORMAT[0])

    def moods(path):
        stat = os.stat(path)
        sound = decode(path, LEVEL_FORMAT)
        if sound.get_length() > MAX_LEVEL_SECONDS:
            return stat, None
        samples = np.frombuffer(sound.get_raw(), dtype=np.int16).astype(np.float32) / 32768.0
        del sound
        return stat, mood_features(np, samples, LEVEL_FORMAT[0])

    def quality(path):
        from . import better
        stat = os.stat(path)
        return stat, better.measure(np, path, lambda: decode(path, better.FORMAT))

    def find_loop(path, again=False):
        from . import loops
        stat = os.stat(path)
        return stat, loops.measure(np, path, lambda: decode(path, loops.FORMAT), again)

    def whole(path, audio_format):
        sound = decode(path, audio_format)
        if sound.get_length() > MAX_TAIL_SECONDS:
            return None
        return sound.get_raw()

    def cut_tail(path, audio_format, seconds, end=None):
        sound = decode(path, audio_format)
        if sound.get_length() > MAX_TAIL_SECONDS:
            return None, None
        frequency, size, channels = audio_format
        frame = abs(size) // 8 * channels
        raw = sound.get_raw()
        frames = len(raw) // frame
        if end:
            frames = min(frames, int(end * frequency))
        start = max(0, frames - int(seconds * frequency))
        return start / frequency, raw[start * frame:frames * frame]

    while True:
        with wake:
            while not state["quit"] and not any(pending):
                wake.wait()
            if state["quit"]:
                break
            message = next(q for q in pending if q).popleft()
        kind, path = message[0], message[2]
        try:
            if kind == "level":
                stat, lufs = measure(path)
                result = ("level", path, stat.st_mtime, stat.st_size, lufs)
            elif kind == "mood":
                stat, features = moods(path)
                result = ("mood", path, stat.st_mtime, stat.st_size, features)
            elif kind == "loop":
                stat, found = find_loop(path, len(message) > 3 and bool(message[3]))
                result = ("loop", path, stat.st_mtime, stat.st_size, found)
            elif kind == "whole":
                result = ("whole", path, message[3], whole(path, message[3]))
            elif kind == "quality":
                stat, details = quality(path)
                result = ("quality", path, stat.st_mtime, stat.st_size, details)
            else:
                start, pcm = cut_tail(path, message[3], message[4], message[5] if len(message) > 5 else None)
                result = ("tail", path, start, pcm)
        except Exception:
            result = (kind, path, None, None, None) if kind in ("level", "mood", "quality", "loop") else \
                ("whole", path, message[3], None) if kind == "whole" else ("tail", path, None, None)
        try:
            _send(protocol_out, result)
        except (OSError, ValueError):
            break


if __name__ == "__main__":
    _worker()
