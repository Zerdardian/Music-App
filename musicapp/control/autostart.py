"""Starting the player together with Windows.

Windows starts what's listed under "Run" in the user's own part of the registry. Task Manager (its
"Startup apps" page) can turn a program off without taking it off that list; it keeps that apart.
"""

import os
import sys
import time
import winreg

RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
NAME = "Music Player"
FLAG = "--with-windows"         # tells the player that Windows started it
SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                      "Music Player.pyw")
OFF, ON, BLOCKED = "off", "on", "blocked"       # blocked: turned off in Task Manager


def _command():
    python = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return f'"{python if os.path.exists(python) else sys.executable}" "{SCRIPT}" {FLAG}'


def _read(key, name=NAME):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
            return winreg.QueryValueEx(handle, name)[0]
    except OSError:
        return None


def _delete(key):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as handle:
            winreg.DeleteValue(handle, NAME)
    except FileNotFoundError:
        pass


def state():
    """Looked up each time, as it can also be changed in Windows itself."""
    command = _read(RUN)
    if not isinstance(command, str) or SCRIPT.lower() not in command.lower():
        return OFF                  # (or it's another copy of the player)
    mark = _read(APPROVED)
    return BLOCKED if isinstance(mark, bytes) and mark and mark[0] & 1 else ON


def turn_on():
    """Can raise OSError."""
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN) as handle:
        winreg.SetValueEx(handle, NAME, 0, winreg.REG_SZ, _command())
    _delete(APPROVED)


def turn_off():
    """Can raise OSError."""
    _delete(RUN)
    _delete(APPROVED)


def repair():
    """The player's folder was moved, or Python was: start it from where it is now."""
    command = _read(RUN)
    if not isinstance(command, str) or command == _command():
        return
    files = command.split('"')[1:4:2]
    if len(files) == 2 and not all(map(os.path.exists, files)):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN, 0, winreg.KEY_SET_VALUE) as handle:
                winreg.SetValueEx(handle, NAME, 0, winreg.REG_SZ, _command())
        except OSError:
            pass


def wait_for_output(device, hurry, seconds=60):
    """Right after Windows starts, the audio outputs may not all be there yet. Wait for this one
    (None: for any), until hurry() says someone is waiting for the player."""
    import pygame
    from ..core.player import output_devices
    end = time.monotonic() + seconds
    while True:
        try:
            pygame.mixer.init()
            there = device is None or device in output_devices()
            pygame.mixer.quit()         # (it only notices new ones when it starts again)
            if there:
                return True
        except pygame.error:
            pass
        if time.monotonic() > end or hurry():
            return False
        time.sleep(1)
