"""Start the music player without a console window.

Opened by the "Music Player" shortcut (which runs it with pythonw). Errors are
written to data/logs/app (one file per day). To see them in a console instead, run:
    python main.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from musicapp.app import main

main()
