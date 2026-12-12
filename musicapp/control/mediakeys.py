"""Global media keys (Play/Pause, Next, Previous, Stop) on Windows.

Registers the keys as system-wide hotkeys, so they work while the app is in
the background. A small thread runs the Windows message loop and puts the
pressed key's name into a queue that the GUI polls (Tk must only be used from
its own thread).

If another program (e.g. Spotify) has already claimed a key, registering it
fails; `failed` lists those keys so the app can say so.
"""

import queue
import sys
import threading

KEYS = {                       # Windows virtual-key codes
    "play_pause": 0xB3,
    "next": 0xB0,
    "previous": 0xB1,
    "stop": 0xB2,
}
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
MOD_NOREPEAT = 0x4000


class MediaKeys:
    def __init__(self):
        self.events = queue.Queue()
        self.registered = []
        self.failed = []
        self._thread_id = None
        self._ready = threading.Event()
        self.available = sys.platform == "win32"
        self._thread = None
        if self.available:
            self._thread = threading.Thread(target=self._run, daemon=True, name="media-keys")
            self._thread.start()
            self._ready.wait(2)

    def _run(self):
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        self._thread_id = kernel32.GetCurrentThreadId()

        ids = {}
        for i, (name, vk) in enumerate(KEYS.items(), start=1):
            # Hotkeys must be registered from the thread that reads the messages.
            if user32.RegisterHotKey(None, i, MOD_NOREPEAT, vk):
                ids[i] = name
                self.registered.append(name)
            else:
                self.failed.append(name)
        self._ready.set()

        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY and msg.wParam in ids:
                self.events.put(ids[msg.wParam])
        for i in ids:
            user32.UnregisterHotKey(None, i)

    def poll(self):
        """Names of keys pressed since the last call."""
        pressed = []
        while True:
            try:
                pressed.append(self.events.get_nowait())
            except queue.Empty:
                return pressed

    def stop(self):
        """Release the keys so other programs can use them again."""
        if self.available and self._thread_id:
            import ctypes
            ctypes.windll.user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
            self._thread_id = None
            self._thread.join(timeout=1)  # wait until the keys are really released
