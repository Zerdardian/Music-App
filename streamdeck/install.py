"""Install (or update) the Music Player plugin into the Stream Deck app.

    python streamdeck/install.py            copy the plugin, then restart Stream Deck to load it
    python streamdeck/install.py --no-restart   only copy (restart Stream Deck yourself later)

Your keys and their settings are kept when you update the plugin.
"""

import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = "com.musicplayer.remote.sdPlugin"
SOURCE = os.path.join(HERE, PLUGIN)
PLUGINS_DIR = os.path.join(os.environ["APPDATA"], "Elgato", "StreamDeck", "Plugins")
EXE_CANDIDATES = [
    os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Elgato", "StreamDeck", "StreamDeck.exe"),
]


def stream_deck_running():
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq StreamDeck.exe", "/NH"],
                         capture_output=True, text=True).stdout
    return "StreamDeck.exe" in out


def main():
    restart = "--no-restart" not in sys.argv
    if not os.path.isdir(PLUGINS_DIR):
        sys.exit(f"Stream Deck's plugin folder wasn't found:\n  {PLUGINS_DIR}\nIs the Stream Deck app installed?")

    was_running = stream_deck_running()
    if restart and was_running:
        print("Closing Stream Deck…")
        subprocess.run(["taskkill", "/IM", "StreamDeck.exe", "/F"], capture_output=True)
        for _ in range(50):
            if not stream_deck_running():
                break
            time.sleep(0.1)
        time.sleep(0.5)  # let it release the plugin files

    target = os.path.join(PLUGINS_DIR, PLUGIN)
    if os.path.isdir(target):
        shutil.rmtree(target)
    shutil.copytree(SOURCE, target)
    print("Plugin copied to", target)

    if restart:
        exe = next((p for p in EXE_CANDIDATES if os.path.exists(p)), None)
        if exe:
            subprocess.Popen([exe], close_fds=True, creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
            print("Stream Deck started. Look for “Music Player” in the action list on the right.")
        else:
            print("Start the Stream Deck app to load the plugin.")
    elif was_running:
        print("Restart the Stream Deck app to load the new version.")


if __name__ == "__main__":
    main()
