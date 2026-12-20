"""Where a plugin comes from, and if its files are still the ones the user said yes to.

A plugin is recognised by a fingerprint of everything in its folder, not by its name: another
plugin can call itself "Twitch" too. musicapp/plugins.json has the fingerprints of the plugins that
come with the player. After changing one of those plugins, write that file again:

    python -m musicapp.core.trust
"""

import hashlib
import json
import os

from .jsonfile import load_json

LIST = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "plugins.json")
# Plugins that came with the player before: id -> fingerprints of all their versions from then. An update of the player
# leaves them where they are, and if the user had one on, it stays on.
MOVED_OUT = {"youtube": {
    "21f8de10fabbc4289034d4203c835734705dafcdc01d76cd6106ae04d260662a",
    "81886d917790ba8699d3b00d599cc9b33679babc8e0bdada8b9fe5d3971f3cfc",
    "6dcf78f31187e92973480e7953d5a71c5cd554d82ff8b676f1458e5423cd4e3e",
    "a43bd780aa04d5168abd68b9101b987614abebf8e1d745e8c142056c78a8cfc0",
    "bab4cc3cf9223ffba1df1d324d6261f80e3ac0f05a5e4eb9d6fab4a2a7895c22",
    "c085a88bc603a77ea3da3153e83856c5a860b2a48b8e8260f7d8951055400b9f",
    "0e27d11f5254585a7d2a7142f0199aeae03fb491a79dff10d6730853f804659c",
}}
_WINDOWS = ("desktop.ini", "thumbs.db")     # made by Explorer


def _files(folder):
    """Every file (path from the folder, with /). Without what Python saves in __pycache__: the
    player never runs that (see PluginManager)."""
    found, seen = [], set()
    for base, folders, files in os.walk(folder, followlinks=True, onerror=_stop):
        real = os.path.realpath(base)
        if real in seen:            # a link that goes around in circles
            folders.clear()
            continue
        seen.add(real)
        for file in files:
            saved = os.path.basename(base) == "__pycache__" and file.endswith(".pyc")
            if not saved and file.lower() not in _WINDOWS:
                found.append(os.path.relpath(os.path.join(base, file), folder).replace(os.sep, "/"))
    return found


def _stop(error):
    raise error


def fingerprint(folder, files=None):
    """The same text as long as nothing in the folder changes. None if it can't be read."""
    result = hashlib.sha256()
    try:
        for name in sorted(_files(folder) if files is None else files):
            with open(os.path.join(folder, *name.split("/")), "rb") as f:
                content = f.read()
            if b"\0" not in content:        # text: Git may have changed the line endings
                content = content.replace(b"\r\n", b"\n")
            result.update(hashlib.sha256(name.encode("utf-8", "surrogatepass")).digest())
            result.update(hashlib.sha256(content).digest())
    except OSError:
        return None
    return result.hexdigest()


def standard():
    """{id: fingerprint} of the plugins that come with this version of the player."""
    found = load_json(LIST, {})
    return found if isinstance(found, dict) else {}


def write_list(plugins_dir):
    """For the maker of the player: the fingerprints of the plugins that are in Git (or will be)."""
    import subprocess
    found = {}
    for name in sorted(os.listdir(plugins_dir)):
        folder = os.path.join(plugins_dir, name)
        if os.path.isfile(os.path.join(folder, "plugin.json")):
            names = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "-z"], cwd=folder, check=True,
                                   capture_output=True).stdout.decode("utf-8").split("\0")
            with open(os.path.join(folder, "plugin.json"), encoding="utf-8") as f:
                plugin = json.load(f)["id"]
            names = {n for n in names if n and os.path.isfile(os.path.join(folder, n))}
            if names:           # (else it's a downloaded one: .gitignore leaves those out)
                found[plugin] = fingerprint(folder, names)
    with open(LIST, "w", encoding="utf-8", newline="\n") as f:
        json.dump(found, f, indent=1)
        f.write("\n")
    return found


if __name__ == "__main__":
    for plugin, text in write_list(os.path.join(os.path.dirname(os.path.dirname(LIST)), "plugins")).items():
        print(plugin, text[:12])
