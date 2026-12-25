# Music Player

This is a music player created and assisted with Claude.AI. I, myself wanted to try Claude as AI. I wanted to see what it is capable of as a Developer. Of course, vibecoded but I wanted a MP3 player that I can call my own and Use as my own.

This music player is for PC, currently only supported on Windows! It displays your downloaded Albums, Artists, you can create custom playlists and more. You can play almost all audio files without a problem (MP3, FLAC, OGG, Opus and WAV)!

You are able to create your own Plugins in the plugin folder if you are missing something for yourself! Future updates are on the way! And also mostly trying out Claude at its full potential as a rookie Developer.

For more information about Installing, look no further!

## Installing

1. Install [Python](https://www.python.org/downloads/). The player is made and tested with
   Python 3.15 on Windows 11.
2. Download this project (**Code › Download ZIP**) and unpack it where you want to keep it.
3. In that folder, run `python -m pip install -r requirements.txt`.
4. Open `Music Player.pyw`.

Add your music in **Settings › Library**. New versions show up in **Settings › Updates**.

Your library, playlists and settings are kept in the `data` folder. Updates don't touch it. I cannot touch them. They stay on your pc at all times, I have no interest to them in any way regardless!

## Plugins

Some ready made plugins are already here. You can turn them on in **Settings › Plugins**. What are they?

For streamers:
- **Twitch:** song requests from your chat. Also needs `websockets`.
- **OBS overlay:** shows the song that's playing on your stream.

To make your own, see [plugins/README.md](plugins/README.md).

Outside plugins:
These plugins are extentions of your Program and are programmed in house. You are able to create your own plugins as well, more info in the plugin folder!
- **Stream Helper:** The [Stream Helper](https://github.com/Zerdardian/Music-App-StreamHelper) is basicly an entire Twitch bot. Since you are already using Twitch with song requests and posting it in chat, you can now create other twitch command and others to assist your Journey.
More info: https://github.com/Zerdardian/Music-App-StreamHelper
- **SoundEffects:** You are now able to create [Sound effects](https://github.com/Zerdardian/Music-App-SoundEffects) Without leaving your player. Also functions with Twitch Rewards with the Stream Helper and Twitch Plugins!
More info: https://github.com/Zerdardian/Music-App-SoundEffects
- **Youtube:** Not required to explain here. You will know why :)
More info: https://github.com/Zerdardian/Music-App-Youtube

## Stream Deck

You are able to control it with a streamdeck (even with dials). The plugin is available in the [Streamdeck Folder](streamdeck/com.musicplayer.remote.streamDeckPlugin). You can also download it from inside the app as well!
Some plugins also include stream deck support as mentioned above! More info will be avalable on the plugin pages.

For all changes, see [CHANGELOG.md](CHANGELOG.md) for more information!

## License

[MIT](LICENSE): you may use, change and share it, as long as the license stays with it.
