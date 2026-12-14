"""Small helpers to read and safely write a JSON file."""

import json
import os
import time


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def replace(tmp, path):
    """Put the file tmp in the place of path. Windows refuses that while another program looks at the old file, such
    as a virus scanner, so it tries a few times."""
    for wait in (0.02, 0.05, 0.1, 0.2, None):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)


def write_json(path, content):
    """Write all or nothing: a crash can't leave half a file. Returns True on success."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(content, f, ensure_ascii=False, separators=(",", ":"))
        replace(tmp, path)
        return True
    except OSError:
        return False
