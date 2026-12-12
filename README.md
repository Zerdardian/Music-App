# Music Player

A music player for Windows, for the music on your own PC: albums, artists, playlists, smart lists,
listening stats and themes, with crossfade and volume levelling. It plays MP3, FLAC, OGG, Opus
and WAV.

## Installing

1. Install [Python](https://www.python.org/downloads/). The player is made and tested with
   Python 3.15 on Windows 11.
2. Download this project (**Code › Download ZIP**) and unpack it where you want to keep it.
3. In that folder, run `python -m pip install -r requirements.txt`.
4. Open `Music Player.pyw`.

Add your music in **Settings › Library**. New versions show up in **Settings › Updates**.

Your library, playlists and settings are kept in the `data` folder. Updates don't touch it.

## Plugins

Turn these on in **Settings › Plugins**:
- **YouTube downloader:** also needs `yt-dlp` and ffmpeg.
- **Twitch:** song requests from your chat. Also needs `websockets`.
- **OBS overlay:** shows the song that's playing on your stream.

To make your own, see [plugins/README.md](plugins/README.md).

## Stream Deck

`python streamdeck/install.py` installs the plugin for Elgato's Stream Deck. It restarts the
Stream Deck app.

What changed in each version is in [CHANGELOG.md](CHANGELOG.md).

## License

[MIT](LICENSE): you may use, change and share it, as long as the license stays with it.
