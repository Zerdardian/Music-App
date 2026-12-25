"""A window that waits for an answer: only the window it's opened from waits with it.

Tk's grab_set makes every window of the player wait, also the ones that have nothing to do with it: with a few windows
open, one that waits somewhere behind the others makes all of them look as if the player hangs. On Windows the window it's
opened from is turned off instead (as Windows does for its own message boxes): a click there brings the one that waits to
the front, and every other window goes on as usual. Plugins use it too (with grab_set in older players).
"""

import sys
import tkinter as tk

_waiting = {}           # a window that's turned off -> how many windows wait over it


def wait_over(win, owner=None):
    """win waits for an answer over owner (by default the window it's transient for, or its master's window). Until win
    is closed, owner takes no clicks; the player's other windows do."""
    if owner is None:
        over = win.wm_transient()
        owner = win.nametowidget(str(over)) if over else win.master
    owner = owner.winfo_toplevel()
    if sys.platform != "win32" or owner is win:
        try:
            win.grab_set()
        except tk.TclError:
            pass
        return
    try:
        owner.wm_attributes("-disabled", True)
    except tk.TclError:
        return
    key = str(owner)
    _waiting[key] = _waiting.get(key, 0) + 1

    def back(event):
        if event.widget is not win:
            return
        _waiting[key] = _waiting.get(key, 1) - 1
        if _waiting[key] > 0:
            return
        _waiting.pop(key, None)
        try:                    # (before win is really gone, so Windows gives the turn back to owner)
            if owner.winfo_exists():
                owner.wm_attributes("-disabled", False)
        except tk.TclError:
            pass
    win.bind("<Destroy>", back, add="+")


def asking(widget):
    """Is a window of the player waiting for an answer (also one with a grab, such as a plugin's in an older way)?"""
    try:
        return bool(_waiting) or widget.grab_current() is not None
    except tk.TclError:
        return bool(_waiting)
