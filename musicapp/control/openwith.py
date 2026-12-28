"""Music Player in Explorer's "Open with" for music files, also when another app stays the standard one.

Written in the user's own part of the registry (no admin needed): a ProgID with the command that starts the player
with the file, and for every format the player plays an entry under that format's OpenWithProgids. Windows then lists
the player under "Open with"; which app is the standard one stays the user's choice (Windows lets only the user set
that, in Settings › Apps › Default apps). Turning it off takes all of it out again.
"""

import os
import sys

try:
    import winreg
except ImportError:         # (not on Windows)
    winreg = None

from ..core.player import SUPPORTED_EXTENSIONS
from .autostart import SCRIPT

CLASSES = r"Software\Classes"
PROGID = "MusicPlayer.Song"
NAME = "Music Player"
ICON = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "icon.ico")
DEFAULT_APPS = "ms-settings:defaultapps"


def command():
    python = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return f'"{python if os.path.exists(python) else sys.executable}" "{SCRIPT}" "%1"'


def _key(*parts):
    return "\\".join((CLASSES,) + parts)


def _set(path, name, value, kind=None):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, path) as handle:
        winreg.SetValueEx(handle, name, 0, winreg.REG_SZ if kind is None else kind, value)


def _read(path, name=""):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as handle:
            return winreg.QueryValueEx(handle, name)[0]
    except OSError:
        return None


def _delete_tree(path):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_READ | winreg.KEY_WRITE) as handle:
            while True:
                try:
                    child = winreg.EnumKey(handle, 0)
                except OSError:
                    break
                _delete_tree(path + "\\" + child)
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)
    except FileNotFoundError:
        pass


def _tell_explorer():
    """Explorer reads the lists again (else it may take until the next sign-in)."""
    try:
        import ctypes
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)     # SHCNE_ASSOCCHANGED
    except (AttributeError, OSError):
        pass


def is_on():
    """Is the player in "Open with", with the command of this copy of the player?"""
    if winreg is None:
        return False
    return _read(_key(PROGID, "shell", "open", "command")) == command() and all(
        _read(_key(ext, "OpenWithProgids"), PROGID) is not None for ext in sorted(SUPPORTED_EXTENSIONS))


def turn_on():
    """Can raise OSError."""
    if winreg is None:
        return
    icon = f'"{ICON}",0'
    _set(_key(PROGID), "", "Music file")
    _set(_key(PROGID), "FriendlyTypeName", "Music file")
    _set(_key(PROGID, "DefaultIcon"), "", icon)
    _set(_key(PROGID, "Application"), "ApplicationName", NAME)
    _set(_key(PROGID, "Application"), "ApplicationIcon", icon)
    _set(_key(PROGID, "shell", "open"), "FriendlyAppName", NAME)
    _set(_key(PROGID, "shell", "open", "command"), "", command())
    for ext in sorted(SUPPORTED_EXTENSIONS):
        _set(_key(ext, "OpenWithProgids"), PROGID, b"", winreg.REG_NONE)
    _tell_explorer()


def turn_off():
    """Can raise OSError. Only takes out what turn_on() put in: other apps' entries stay."""
    if winreg is None:
        return
    for ext in sorted(SUPPORTED_EXTENSIONS):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _key(ext, "OpenWithProgids"), 0, winreg.KEY_SET_VALUE) as handle:
                winreg.DeleteValue(handle, PROGID)
        except FileNotFoundError:
            pass
    _delete_tree(_key(PROGID))
    _tell_explorer()


def repair(wanted):
    """At start: as the setting says, with the command of where the player is now (its folder may have moved)."""
    try:
        if wanted and not is_on():
            turn_on()
        elif not wanted and _read(_key(PROGID, "shell", "open", "command")) is not None:
            turn_off()
    except OSError:
        pass


def files_in(args):
    """The music files the player was started with (by "Open with", or files dropped on its shortcut)."""
    found = []
    for arg in args:
        if arg.startswith("-"):
            continue
        path = os.path.normpath(os.path.abspath(arg))
        if os.path.isfile(path) and os.path.splitext(path)[1].lower() in SUPPORTED_EXTENSIONS:
            found.append(path)
    return found
