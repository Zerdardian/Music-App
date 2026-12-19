"""The password of OBS, kept in a file that Windows encrypts for this Windows user."""

import ctypes
import os
from ctypes import wintypes


class _Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]


def _crypt(function, data):
    buffer = ctypes.create_string_buffer(data, len(data))
    source, result = _Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))), _Blob()
    if not function(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)):    # 1 = no pop-ups
        raise OSError("Windows can't encrypt or decrypt this")
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        free = ctypes.windll.kernel32.LocalFree
        free.argtypes = [ctypes.c_void_p]
        free(ctypes.cast(result.data, ctypes.c_void_p))


def load(path):
    try:
        with open(path, "rb") as f:
            return _crypt(ctypes.windll.crypt32.CryptUnprotectData, f.read()).decode()
    except (OSError, ValueError):
        return ""


def save(path, text, log):
    """"" takes it away."""
    try:
        if not text:
            if os.path.exists(path):
                os.remove(path)
            return
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(_crypt(ctypes.windll.crypt32.CryptProtectData, text.encode()))
    except OSError as exc:
        log(f"can't save the password: {exc!r}")
