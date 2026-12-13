"""Files and folders dragged from Explorer (or another program) onto the player's window.

Windows calls the functions of a small COM object (IDropTarget) while something is dragged over the
window. That happens in the middle of Tk's own work, where Tk may not be used. So they only answer
whether it can be dropped, and put what happens in `events`, which the window looks at.
"""

import ctypes
import gc
import os
import queue
from ctypes import POINTER, WINFUNCTYPE, byref, c_long, c_longlong, c_ulong, c_ushort, c_void_p, c_wchar_p, wintypes

S_OK, E_NOINTERFACE, E_POINTER = 0, -2147467262, -2147467261
COPY, LINK = 1, 4               # what the mouse pointer shows: "copy" or "link"
CF_HDROP, DVASPECT_CONTENT, TYMED_HGLOBAL = 15, 1, 1
_UNKNOWN = bytes.fromhex("0000000000000000c000000000000046")
_DROP_TARGET = bytes.fromhex("2201000000000000c000000000000046")


class _Format(ctypes.Structure):
    _fields_ = [("format", c_ushort), ("device", c_void_p), ("aspect", c_ulong), ("index", c_long),
                ("medium", c_ulong)]


class _Medium(ctypes.Structure):
    _fields_ = [("medium", c_ulong), ("handle", c_void_p), ("owner", c_void_p)]


_GetData = WINFUNCTYPE(c_long, c_void_p, POINTER(_Format), POINTER(_Medium))

# The functions of IDropTarget, in their fixed order. (The position is one 8-byte value: x, then y.)
_TYPES = (
    WINFUNCTYPE(c_long, c_void_p, c_void_p, POINTER(c_void_p)),
    WINFUNCTYPE(c_ulong, c_void_p),
    WINFUNCTYPE(c_ulong, c_void_p),
    WINFUNCTYPE(c_long, c_void_p, c_void_p, c_ulong, c_longlong, POINTER(c_ulong)),
    WINFUNCTYPE(c_long, c_void_p, c_ulong, c_longlong, POINTER(c_ulong)),
    WINFUNCTYPE(c_long, c_void_p),
    WINFUNCTYPE(c_long, c_void_p, c_void_p, c_ulong, c_longlong, POINTER(c_ulong)),
)

_ole32 = ctypes.WinDLL("ole32")
_ole32.OleInitialize.argtypes = [c_void_p]
_ole32.RegisterDragDrop.argtypes = [wintypes.HWND, c_void_p]
_ole32.RevokeDragDrop.argtypes = [wintypes.HWND]
_ole32.ReleaseStgMedium.argtypes = [POINTER(_Medium)]
_ole32.ReleaseStgMedium.restype = None
for _f in (_ole32.OleInitialize, _ole32.RegisterDragDrop, _ole32.RevokeDragDrop):
    _f.restype = c_long
_shell32 = ctypes.WinDLL("shell32")
_shell32.DragQueryFileW.argtypes = [c_void_p, wintypes.UINT, c_wchar_p, wintypes.UINT]
_shell32.DragQueryFileW.restype = wintypes.UINT


def _point(value):
    return ctypes.c_int32(value & 0xFFFFFFFF).value, ctypes.c_int32((value >> 32) & 0xFFFFFFFF).value


def _paths(data):
    """The files and folders in what's being dragged (an IDataObject), or []."""
    if not data:
        return []
    table = ctypes.cast(data, POINTER(POINTER(c_void_p)))[0]
    wanted, medium = _Format(CF_HDROP, None, DVASPECT_CONTENT, -1, TYMED_HGLOBAL), _Medium()
    if _GetData(table[3])(data, byref(wanted), byref(medium)) != S_OK:
        return []               # a text, a picture from a website, …
    try:
        paths = []
        for i in range(_shell32.DragQueryFileW(medium.handle, 0xFFFFFFFF, None, 0)):
            text = ctypes.create_unicode_buffer(_shell32.DragQueryFileW(medium.handle, i, None, 0) + 1)
            _shell32.DragQueryFileW(medium.handle, i, text, len(text))
            paths.append(text.value)
        return paths
    finally:
        _ole32.ReleaseStgMedium(byref(medium))


def _quietly(function):
    """Nothing may go wrong out loud here. Python's clean-up also waits: it could touch Tk."""
    def call(*args):
        cleaning = gc.isenabled()
        gc.disable()
        try:
            return function(*args)
        except Exception:
            return S_OK
        finally:
            if cleaning:
                gc.enable()
    return call


class FileDrop:
    def __init__(self, hwnd, wanted):
        """wanted(path): can the player do something with this file or folder? Raises OSError if
        Windows doesn't allow dropping here."""
        self.events = queue.SimpleQueue()   # ("enter", paths), ("over", x, y), ("leave",), ("drop", paths, x, y)
        self.hwnd = hwnd
        self._wanted = wanted
        self._ok = False                    # can what's dragged now be dropped?
        functions = (self._query, lambda this: 1, lambda this: 1, self._enter, self._over, self._leave, self._drop)
        self._functions = [kind(_quietly(f)) for kind, f in zip(_TYPES, functions)]     # (kept alive)
        self._table = (c_void_p * 7)(*(ctypes.cast(f, c_void_p).value for f in self._functions))
        self._object = c_void_p(ctypes.addressof(self._table))
        self.pointer = ctypes.addressof(self._object)
        result = _ole32.OleInitialize(None)
        if result >= 0:
            result = _ole32.RegisterDragDrop(hwnd, self.pointer)
        if result < 0:
            raise OSError(f"files can't be dropped on the window ({result & 0xFFFFFFFF:#x})")

    def close(self):
        _ole32.RevokeDragDrop(self.hwnd)

    # ---------------------------------------------------------------- called by Windows
    def _query(self, this, iid, out):
        if not out:
            return E_POINTER
        if ctypes.string_at(iid, 16) in (_UNKNOWN, _DROP_TARGET):
            out[0] = this
            return S_OK
        out[0] = None
        return E_NOINTERFACE

    def _answer(self, effect):
        allowed = effect[0]
        effect[0] = (COPY if allowed & COPY else allowed & LINK) if self._ok else 0

    def _enter(self, this, data, keys, point, effect):
        self._ok = False
        try:
            paths = [p for p in map(os.path.normpath, _paths(data)) if self._wanted(p)]
            self._ok = bool(paths)
            if paths:
                self.events.put(("enter", paths))
                self.events.put(("over", *_point(point)))
        finally:
            self._answer(effect)
        return S_OK

    def _over(self, this, keys, point, effect):
        if self._ok:
            self.events.put(("over", *_point(point)))
        self._answer(effect)
        return S_OK

    def _leave(self, this):
        if self._ok:
            self.events.put(("leave",))
        self._ok = False
        return S_OK

    def _drop(self, this, data, keys, point, effect):
        try:
            paths = [p for p in map(os.path.normpath, _paths(data)) if self._wanted(p)] if self._ok else []
            self.events.put(("drop", paths, *_point(point)) if paths else ("leave",))
        finally:
            self._answer(effect)
            self._ok = False
        return S_OK
