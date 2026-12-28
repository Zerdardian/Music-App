"""Music Player in Explorer's "Open with" for music files, also when another app stays the standard one.

Written in the user's own part of the registry (no admin needed): a ProgID with the command that starts the player
with the file, and for every format the player plays an entry under that format's OpenWithProgids. Windows then lists
the player under "Open with"; which app is the standard one stays the user's choice (Windows lets only the user set
that, in Settings › Apps › Default apps). Turning it off takes all of it out again.

Explorer shows the icon of the program a command starts. That would be Python's, so the command starts a small launcher
of the player's own instead: "Music Player.exe" in data/openwith, with the player's icon and name. It's made on this PC
with the C# compiler that comes with Windows (.NET Framework 4), so no ready-made program is shipped; it only starts the
player with the files and quits. Made again when Python or the player's folder moved. Without the compiler, the command
starts Python itself (Python's icon then).
"""

import os
import subprocess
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
LAUNCHER = os.path.join(os.path.dirname(SCRIPT), "data", "openwith", "Music Player.exe")
LAUNCHER_VERSION = 1
NO_WINDOW = 0x08000000

SOURCE = """using System;
using System.Diagnostics;
using System.Reflection;
using System.Text;

[assembly: AssemblyTitle("Music Player")]
[assembly: AssemblyProduct("Music Player")]
[assembly: AssemblyDescription("Starts Music Player with the files it is given")]

static class Launcher {
    [STAThread]
    static void Main(string[] args) {
        StringBuilder line = new StringBuilder("\\"" + @"SCRIPT" + "\\"");
        foreach (string arg in args)
            line.Append(" \\"").Append(arg.Replace("\\"", "")).Append("\\"");
        ProcessStartInfo start = new ProcessStartInfo(@"PYTHON", line.ToString());
        start.UseShellExecute = false;
        Process.Start(start);
    }
}
"""


def _python():
    python = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return python if os.path.exists(python) else sys.executable


def _stamp():
    """What the launcher was made for: when that changes, it's made again."""
    try:
        icon = int(os.path.getmtime(ICON))
    except OSError:
        icon = 0
    return f"{LAUNCHER_VERSION}\n{_python()}\n{SCRIPT}\n{icon}"


def launcher_ready():
    """The launcher, if it's there and made for this Python and this player; else None."""
    try:
        with open(LAUNCHER + ".txt", encoding="utf-8") as f:
            made_for = f.read()
    except OSError:
        return None
    return LAUNCHER if made_for == _stamp() and os.path.isfile(LAUNCHER) else None


def _compiler():
    windows = os.environ.get("WINDIR", r"C:\Windows")
    for framework in ("Framework64", "Framework"):
        path = os.path.join(windows, "Microsoft.NET", framework, "v4.0.30319", "csc.exe")
        if os.path.isfile(path):
            return path
    return None


def make_launcher():
    """Make the launcher (a second or two). Returns its path, or None when it can't be made here."""
    if launcher_ready():
        return LAUNCHER
    csc = _compiler()
    if csc is None or not os.path.isfile(ICON):
        return None
    folder = os.path.dirname(LAUNCHER)
    source = os.path.join(folder, "launcher.cs")
    verbatim = lambda text: text.replace('"', '""')     # (inside @"…")
    try:
        os.makedirs(folder, exist_ok=True)
        with open(source, "w", encoding="utf-8") as f:
            f.write(SOURCE.replace("@\"SCRIPT\"", '@"' + verbatim(SCRIPT) + '"').replace("@\"PYTHON\"", '@"' + verbatim(_python()) + '"'))
        new = LAUNCHER + ".new"
        done = subprocess.run([csc, "/nologo", "/target:winexe", "/optimize", f"/win32icon:{ICON}", f"/out:{new}", source],
                              capture_output=True, timeout=120, creationflags=NO_WINDOW)
        if done.returncode != 0 or not os.path.isfile(new):
            return None
        os.replace(new, LAUNCHER)
        with open(LAUNCHER + ".txt", "w", encoding="utf-8") as f:
            f.write(_stamp())
        return LAUNCHER
    except (OSError, subprocess.SubprocessError):
        return None
    finally:
        try:
            os.remove(source)
        except OSError:
            pass


def command(exe=None):
    """What Explorer runs for a file: the launcher when there is one, else Python with the player."""
    exe = exe or launcher_ready()
    if exe:
        return f'"{exe}" "%1"'
    return f'"{_python()}" "{SCRIPT}" "%1"'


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
    exe = make_launcher()
    icon = f'"{exe}",0' if exe else f'"{ICON}",0'
    _set(_key(PROGID), "", "Music file")
    _set(_key(PROGID), "FriendlyTypeName", "Music file")
    _set(_key(PROGID, "DefaultIcon"), "", icon)
    _set(_key(PROGID, "Application"), "ApplicationName", NAME)
    _set(_key(PROGID, "Application"), "ApplicationIcon", icon)
    _set(_key(PROGID, "shell", "open"), "FriendlyAppName", NAME)
    _set(_key(PROGID, "shell", "open", "command"), "", command(exe))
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
        if wanted and (not is_on() or (launcher_ready() is None and _compiler() is not None)):
            turn_on()                       # (also to start the launcher instead of Python, once it can be made)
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
