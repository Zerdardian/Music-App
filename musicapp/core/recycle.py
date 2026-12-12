"""Move files to the Windows Recycle Bin (so they can be restored from there)."""

import os
import sys


def to_recycle_bin(paths):
    """Recycle files. Returns the paths that are gone afterwards (the others
    couldn't be moved: in use, no permission, ...)."""
    paths = [os.path.abspath(p) for p in paths if os.path.exists(p)]
    if not paths:
        return []
    if sys.platform != "win32":
        raise OSError("The Recycle Bin is only available on Windows")
    import ctypes
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT),
                    ("pFrom", wintypes.LPCWSTR), ("pTo", wintypes.LPCWSTR),
                    ("fFlags", ctypes.c_uint16), ("fAnyOperationsAborted", wintypes.BOOL),
                    ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]

    FO_DELETE = 3
    FOF_SILENT, FOF_NOCONFIRMATION, FOF_ALLOWUNDO, FOF_NOERRORUI = 0x4, 0x10, 0x40, 0x400
    done = []
    for start in range(0, len(paths), 200):        # in batches: one long list can fail as a whole
        batch = paths[start:start + 200]
        op = SHFILEOPSTRUCTW(wFunc=FO_DELETE, pFrom="\0".join(batch) + "\0\0",
                             fFlags=FOF_SILENT | FOF_NOCONFIRMATION | FOF_ALLOWUNDO | FOF_NOERRORUI)
        ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        done.extend(p for p in batch if not os.path.exists(p))
    return done
