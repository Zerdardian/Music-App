# Changelog

What's new in each version, newest first. The plugins and the Stream Deck plugin have their own
version numbers, listed at the end.

Git was added at version 1.2.12. Everything before that was written down afterwards, and its code
wasn't kept.

## Music Player

### Not released yet

### 1.12.0 (2026-12-13)
- The player can start together with Windows: turn it on in Settings › Window. It can also stay
  hidden in the tray then. It waits for your audio output, so it doesn't start playing on another.

### 1.11.0 (2026-12-13)
- The icon by the clock shows if the music is playing or paused, and the logo when nothing is on.

### 1.10.0 (2026-12-13)
- Choose what the ✕ and minimise buttons do, in Settings › Window: hide in the tray, go to the
  taskbar, quit, or ask each time. They ask until you choose "Don't ask again".
- The icon by the clock has its own switch, separate from what ✕ does.
- A maximised window is still maximised when it comes back from the tray.

### 1.9.2 (2026-12-13)
- The plugins are below the playlists in the sidebar.

### 1.9.1 (2026-12-13)
- The sidebar scrolls when it has more plugins and playlists than fit: with the mouse wheel, a
  touchpad, or the slim bar next to it. It also scrolls when you drag songs to its top or bottom.

### 1.9.0 (2026-12-13)
- New plugin: Discord status, with the song you're listening to on your Discord profile. Turn it on
  in Settings › Plugins.

### 1.8.1 (2026-12-13)
- Fixed: empty files, for example from a download that broke off, were listed as songs.
- Fixed: a song that can't be played stopped the music with an error. It's skipped now.

### 1.8.0 (2026-12-13)
- A song that you have in two formats, such as a Steam soundtrack with both MP3 and FLAC, is shown
  only once: in the best quality. The other one is hidden, not deleted, and lends its title, artist
  and cover if the better one doesn't have them. Turn it off in Settings › Library.

### 1.7.0 (2026-12-13)
- Drag music files and folders from Explorer onto the player: onto a playlist, Favourites, Up next or
  "+ New", or anywhere else to add them to All music (or to the playlist that's open).

### 1.6.1 (2026-12-13)
- Up next shows a logo at songs that were requested, when a plugin takes requests. Point at it to
  see who requested the song.

### 1.6.0 (2026-12-13)
- Up next: buttons to shuffle it, save it as a playlist and clear it, and songs can be moved to the
  top with a right-click.
- Playlists, Favourites and the smart lists have "Play next" and "Add to queue" in the sidebar's
  right-click menu, like albums and artists already had.

### 1.5.0 (2026-12-13)
- The Stream Deck plugin comes with the player: install or update it in Settings › Controls. The
  Stream Deck app does the rest, so Python isn't needed for it anymore.

### 1.4.0 (2026-12-13)
- Backups: every day, and whenever you want, in Settings › Backup. They have your song list,
  playlists, favourites, history, stats and settings, and you can go back to any of them.

### 1.3.0 (2026-12-13)
- Updates: the player looks for a new version once a day, shows what's new, and installs it from
  Settings › Updates. If a new version doesn't start, the old one is put back.

### 1.2.12 (2026-12-12)
- Fixed: small leftover files from a Mac (`._Song.mp3`) were listed as songs. They're skipped now.
- Fixed: a file without playable music said "Out of memory". It now says what's really wrong.

### 1.2.11 (2026-12-12)
- Plugins can share information with each other (`api.share`, `api.shared`).

### 1.2.10 (2026-12-12)
- For plugins: covers, a colour from a cover, and how far the current song is.

### 1.2.9 (2026-12-12)
- For plugins: details of one song, and skipping to the next song.

### 1.2.8 (2026-12-12)
- For plugins: reading and changing Up next.

### 1.2.7 (2026-12-12)
- The short fade also works when skipping songs.

### 1.2.6 (2026-12-12)
- A short fade on play, pause and stop. Its length can be changed in Settings.

### 1.2.5 (2026-12-12)
- Errors go to one log file per day, separate for the player and the plugins.

### 1.2.1 to 1.2.4 (2026-12-12)
- For plugins: the names of artists and playlists, reading and saving playlists, and all songs with
  their details.

### 1.2.0 (2026-12-12)
- Folder watcher: new songs in your music folders show up by themselves, and deleted ones disappear.
- Plugins, turned on and off in Settings › Plugins, with an example plugin and a guide.
- Starting a newer version closes an older one that's still running, and takes over.
- Fixed: the space bar pressed the last clicked button instead of playing or pausing.

### 1.1.0 (2026-12-12)
- Listening stats.
- Themes and accent colours.

### 1.0.0 (2026-12-12)
The first version with a number. It had:
- All music, albums, artists, playlists and Up next, with search and drag and drop
- Favourites, smart lists, Recently added, Recently played and Most played
- Crossfade, volume levelling, shuffle, repeat, autoplay and a sleep timer
- Album covers, a song info editor and a duplicate finder
- Choice of audio output, media keys, the system tray and notifications
- Continuing with the last song where you left off
- Control from a Stream Deck

## Plugins

### Discord status
**1.0.0** (2026-12-13)
- Shows the title, artist and album on your Discord profile, with a bar for how far the song is.
- Says "Paused" while the music is paused, for 10 minutes at most.
- Connects by itself when Discord is open, without logging in.
- Choose what to show, and what's in the list of people after "Listening to".

### OBS overlay
**1.0.0** (2026-12-12)
- The link for OBS works whether OBS or the player is opened first.
- Fixed: after restarting the player, OBS could keep showing the old song.

**0.5.0** (2026-12-12)
- An example request in the preview, for styling.

**0.4.1** (2026-12-12)
- Fixed: the preview showed a requester when nobody had requested the song.

**0.4.0** (2026-12-12)
- The profile picture of who requested the song.

**0.3.0** (2026-12-12)
- Shows who requested the song on Twitch.

**0.2.0** (2026-12-12)
- Your own styling with CSS or SCSS.

**0.1.0** (2026-12-12)
- The song that's playing as a wide bar, a card or only text, with colours from the cover.

### Twitch
**1.0.3** (2026-12-13)
- Requested songs have the Twitch logo in Up next. Point at it to see who requested the song, and
  whether it was with channel points.

**1.0.2** (2026-12-12)
- Looks up the profile pictures of viewers who request songs, for the OBS overlay.

**1.0.1** (2026-12-12)
- Tells other plugins who requested the song that's playing.

**1.0.0** (2026-12-12)
- The commands `!song`, `!sr`, `!queue`, `!wrongsong` and `!skip`
- Requesting and skipping with channel points, with automatic refunds
- A chat message for each new song

### YouTube downloader
**1.0.0** (2026-12-12)
- Searches YouTube Music and YouTube, and downloads songs, albums and playlists as MP3 with details
  and cover.
- Recognises songs you already have.

### Example
**1.0.0** (2026-12-12)
- A small plugin to start from.

## Stream Deck plugin

### 1.3 (2026-12-13)
- The plugin is one file now (`com.musicplayer.remote.streamDeckPlugin`): double-click it to
  install it.

### 1.2 (2026-12-12)
- New actions: Next Album, Sleep Timer and Playlist Dial.

### 1.1 (2026-12-12)
- New action: Favourite.
- The playlist keys can also play Favourites and the smart lists.

### 1.0 (2026-12-11)
- Keys and dials to control the player, with the cover and song info.
