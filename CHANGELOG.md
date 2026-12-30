# Changelog

What's new, newest first. Changes of the same day are together: the heading has the newest version
of that day, and the number after a change is the version it came in. The plugins and the
Stream Deck plugin have their own version numbers, listed at the end.

Git was added at version 1.2.12. Everything before that was written down afterwards, and its code
wasn't kept.

## Music Player

### 1.31.0 (2026-12-30)
- Right-click a song › Show in Explorer: its folder opens with the file selected. Click the title of the playing song (or
  press Ctrl+G) to go to it in the list it plays from. The mouse's back button and Alt+← go back to the page you were on
  before, like in a browser (the last 50; pages that are gone are skipped). - 1.31.0
- Tidy up folders… (right-click All music): sorts a music folder of your own. The games folder (like “Video Games”) gets one
  folder per game or series, A–Z: publisher folders (Nintendo, Ubisoft, Other games, …) are opened up, games whose names start
  the same go into one series folder (Destiny 2 › Forsaken, The Witch Queen), and game folders elsewhere that belong to such a
  series move in. Folder names lose platforms, “gamerip”, years, “(MP3)” and “Original Soundtrack”; folders without a single
  file go to the Recycle Bin. Every move is listed first, ticked, with what to look at (a guessed series name, which you can
  change); nothing moves before you press Tidy up. Song files, their names and tags stay as they are; covers and other files go
  along with their folder. Playlists, Favourites, stats, the history, Up next, hidden doubles, removed songs and plugins follow,
  and the song that plays goes on. Steam's soundtrack folder is never tidied, and the YouTube plugin's download folder and
  folders you leave out are never touched. Undo puts everything back, also after closing the player. - 1.31.0
- Tidy up folders: Rename… on every row (and right-click) gives a folder your own name, kept for next time; what you
  untick stays unticked next time; Tick all · Untick all for what the filter and the search show; Find a game… searches the
  list; right-click a row for Show in Explorer, Rename… and Tick/Untick; Show in Explorer after a tidy-up opens the games
  folder. The library check-up has a new line, Folders to tidy up, with what a tidy-up would move now. - 1.31.0
- Thousands of files moving or disappearing at once in a music folder no longer make the player stall while it works
  out which songs are gone. - 1.31.0
- Stream Deck plugin 1.11.0: three new keys. Stop. Endless Loop turns ∞ on or off (green while on, “Game” when Music for a
  game loops, and the loop count while a song loops). Mini Player shows the mini player for a few seconds (8, or what you set
  on the key), on top but without taking the keyboard from your game; it stays while the mouse is on it, and a second press
  hides it at once. While the mini player is open as your player, it just comes forward. The local control server has
  `loop` and `mini?seconds=` for them, and the state says whether the loop is on and if the mini player shows. - 1.30.0

### 1.29.3 (2026-12-28)
- Open with… Music Player: right-click a music file in Explorer › Open with (MP3, FLAC, OGG, Opus and WAV), also when another
  app stays the standard one. Only for your Windows account, no admin; Settings › Window › Opening files has the tick (on), play
  it now or put it in Up next while music plays, files stay where they are or ask each time, and Make it the standard app… (Windows'
  Default apps). The player that's open gets the file; several files play in name order, then your music goes on. An opened file
  isn't added to the library and isn't changed: not in All music, playlists, smart lists, Favourites, the history or the stats.
  A file that's in your library plays from there. While it plays, a bar says where it is, with Move into library… (into your own
  music folder, never Steam's, in a folder from its tags or one you choose; it keeps playing), Copy into library and Show in
  Explorer. When the library has it already (the very same file, also under another name, or the same song in another file;
  remixes and live versions are other songs), the bar says so, with Play the one you have, Replace the one you have… (it goes
  into that one's folder; playlists, Up next, Favourites and plays go over, the old file to the Recycle Bin if ticked) and
  Remove this file… (to the Recycle Bin). The bar goes across the whole window in every layout (also with the player in a
  column of its own or under the sidebar), and its text and buttons go onto more lines when there's little room. In Open with it has the player's own
  icon and name: a small launcher, made on your PC with the C# compiler that comes with Windows, in data/openwith (it only starts
  the player with the file). Restarting the player while an opened file plays goes on with the song from before it. - 1.29.3
- Settings: every page that's higher than the window scrolls, with a scroll bar and the wheel (before, only plugins' pages did;
  the end of Playback, such as Endless loop, and of Window couldn't be reached). - 1.29.3
- Stream Deck plugin 1.10.2: the time on the Now Playing Dial and key keeps up with the song: every second shows when it
  starts, without lagging behind or jumping two at once. - 1.29.2

### 1.29.1 (2026-12-27)
- Stream Deck plugin 1.10.1: the dials and keys no longer get stuck on the old song. After a skip they show the new song at
  once, the time and progress keep moving, and they never stop updating after a while or after the player restarts. The
  player sends a cover only for the song it was asked for, so fast skipping shows no wrong cover. - 1.29.1
- Shuffle in rounds: every song of the list plays once before any comes again, then a new round starts (not with the
  songs that ended the last one). A song counts once it started, also when skipped or played by hand. Each list (All music,
  a playlist, smart list, album, artist, series, folder, mood) keeps its own round, also after closing the player, in
  data/library/shuffle_rounds.json (in backups). Up next shows how far the round is, with Start over; the ⤮ right-click menu
  too. Settings › Playback › Shuffle: in rounds (the standard) or any song each time (the classic shuffle, which leaves the
  rounds as they are), songs you've never played first in a round, and Start every round over. - 1.29.0
- /request on Discord, with the new outside plugin Discord bot 1.0.0 and Twitch 1.15.0: a song request from your Discord server
  follows the same rules as !sr (open or closed, blocked songs, played lately), with limits per Discord role; it's marked
  “(Discord)” in Up next and the history. - 1.29.0
- Settings no longer runs into an error when a plugin changes its pages while one of them is shown (such as the Discord bot
  taking Stream helper's Discord pages). - 1.29.0

### 1.28.0 (2026-12-26)
- A Break & countdown dock inside OBS, with OBS overlay 1.14.0: “Starting soon…” (10 to 30 minutes or at a time, with its music),
  a break (its minutes, its text and its music) and the end of the music (one last song, fade out now), as in the menu of the moon.
  While it runs: the time left, −1 / +1 / +5 minutes, the songs with when each one starts, Start now, Change… and Stop this; a break's
  text can be changed while it runs, and I'm back ends it. With clips: the clip that plays and ⏭ for the next one. - 1.28.0
- A Polls & predictions dock inside OBS (OBS overlay 1.14.0 with Stream helper 1.17.0): start a saved one or a new one, follow the
  votes, end it, say who won or give the points back. - 1.28.0
- A Giveaway dock inside OBS (OBS overlay 1.14.0 with Stream helper 1.17.0): the giveaway with more room, its own rules this time,
  find a name, the winner's answer in chat, the roll on stream again and mark a prize as given. - 1.28.0
- Goals in Stream helper 1.17.0 (with OBS overlay 1.14.0 and Twitch 1.14.0), on a page of their own: as many as you like for
  followers, subs (or sub points) and Bits, each one its own source in OBS. A goal of subs keeps its own count, also when a sub
  ends and isn't renewed. Reached: gold and confetti at the goal itself, a sound and a chat text if you like. - 1.28.0
- Moving bars in OBS (OBS overlay 1.14.0): the player measures the music it plays (through the equalizer's route, also when the
  equalizer is off), so bars can move with it; the volume doesn't change them. For plugins: measure_music() and music_levels(). - 1.28.0
- Better versions: songs that sound poorer than they could (an MP3 under 192 kbps, a file that says 320 kbps but was made from a
  poorer one, mono, or cut off), and where a better one is: another copy in your library first, then YouTube Music (with the
  YouTube plugin 1.5.0, only when that's really better), else links to look for it in a shop. “Use this one” puts the better one
  in its place everywhere (playlists in the same spot, Favourites, plays, moods, Twitch likes); the old file only goes to the
  Recycle Bin when you tick that. “This one is fine” is remembered. The Steam soundtracks are left out. Opened from the menu of
  All music, the library check-up, or right-click a song › Find a better version…; it looks in the background, a song or two at
  a time, once it was opened. - 1.28.0
- Report a problem: one zip on your desktop with what's needed to find a problem: what you typed, about when, what it's
  about, the logs of the last days (3, up to 14), the versions and which plugins are on, with their settings. Sensitive
  data, such as logins, keys, webhook links and the Riot key, is never included in these reports. Song names are left out
  unless you tick them (they show as “a song”; your Windows name as %USERPROFILE%). Look inside… shows every file first. Nothing is sent: Report on GitHub opens a new report
  with your text filled in (a plugin's own page, if it has one), and you add the zip. In Settings › About, the Tools menu and
  each plugin's page. After the player closed unexpectedly, it asks once at the next start (Not now / Never ask). - 1.28.0
- Endless loop: ∞ next to shuffle and repeat. On, the song that plays loops its loop part without a gap (from the file's loop tags,
  else found by listening; when the player isn't sure: “No loop found”, never a guess). Pressed again: loop forever, 2 times or
  10 minutes and then go on, The loop of this song…, fade out after the last loop, or Off. The loop of a song (also right-click ›
  The loop…): its waveform with the two marks to drag, ±10 ms, Listen to the jump, other loops found, No loop in this song. Songs
  with a loop show ∞ in the list; while it loops, ∞ says which loop it is. Settings › Playback › Endless loop: find the loops in the
  background, loop by itself while “Music for a game” plays, ∞ in the list, loop at most. A song request waits for the loop to end
  (then it fades out); a crossfade waits until the song really ends. Kept in data/library/loops.json; songs never change. For
  plugins: loop_info() and the event "loop_changed". - 1.28.0
- A tidier row under the play buttons: shuffle, repeat, ∞ and the volume, with ⋯ for the rest (sleep, the equalizer and every
  button that comes later). ⋯ shows each button with what it's at: a click does what the button does, ▸ opens its own menu, and
  the volume can be dragged there. A dot on ⋯ while a button in it is on, and a button that's on also shows in the row while it's
  on. Which buttons show… (from ⋯, or right-click the row): tick them and drag ⋮⋮ to change the order, the same in every layout;
  where a layout has too little room, the last ones go in ⋯ (never the volume, which keeps about its old length). A new button
  goes in ⋯ until you tick it. Keys, right-click menus, the
  Stream Deck and Edit layout work as before; ∞ can now be hidden in Edit layout too. - 1.28.0
- Trim a song (right-click › Trim…): play only part of it. Starts at / Stops at (drag the marks or type a time; After the
  talking and Where the silence starts put them there for you), a part in the middle to skip, ▶ From the start / Around the end /
  Around the skip to listen first, a short fade at each cut (or not), Back to the whole song. More songs at once: the same start
  and end for all. The file never changes (kept in data/library/trims.json). It works everywhere the song plays: the list shows ✂
  and how long it plays, the time bar ends where it stops, a crossfade starts before that, and the endless loop plays inside the
  trimmed part. The library check-up finds songs with a long silence at the end (often a hidden track after it) or at the start
  (measured with the loops), and Trim them… opens each one in turn with the marks already on the silence. - 1.28.0
- The remote control has moments, soon-start, soon-more, soon-now, soon-stop, soon-change, break-start, break-more, break-text,
  break-stop and ending (see control/moments.py). - 1.28.0
- Report a problem no longer stops the player for a moment while it makes the zip: song names are taken out in small pieces with
  room for the player in between (the same result), a long line in a log no longer takes long, and Look inside… opens at once
  (Windows looked for an emoji font for each file in it). - 1.28.0
- The endless loop finds more loops: music repeats its bars and phrases too, often more alike than the loop itself, so many
  more lengths are looked at (the longest part that repeats first), the start is where the sound is really the same, and a
  second time that drifts a few milliseconds (a rip recorded while the game played) is fine. Listen again (in The loop…, the
  menu of a song and of ∞ when none was found, and for all songs without a loop in Settings › Playback › Endless loop)
  looks more thorough, also for loops from 4 seconds; what it finds is “not sure”: listen to the jump. A song that has its
  loop only once in the file can't be heard: set it yourself in The loop…. - 1.28.0

### 1.27.0 (2026-12-26)
- A Music dock inside OBS, with OBS overlay 1.13.0 (its page Docks): what plays, the buttons, the volume, Up next (drag to move,
  ✕ to take out) and a playlist or mood to play, in OBS's own window (Docks › Custom Browser Docks). - 1.27.0
- A Chat dock inside OBS too (OBS overlay 1.13.0 with Stream helper 1.16.0): your Twitch chat to read, reply to, delete,
  time out and put on stream, a message or announcement to send, and the ad, what's read aloud and the message on stream on top. - 1.27.0
- A Stream helper dock inside OBS (OBS overlay 1.13.0 with Stream helper 1.16.0), with its tab Events: a shoutout for a raid,
  thank a sub or Bits in chat, tick off a reward, an alert again; Quick, buttons of your own choice; and Giveaway. - 1.27.0
- A Sound effects dock (with Sound effects 1.7.0) and a Song requests dock (with Twitch 1.13.0) inside OBS. Plugins can play a song
  that waits in Up next now (api.play_up_next). - 1.27.0
- The remote control (Stream Deck) has up-next, up-next-remove, up-next-move, moods and play-mood. - 1.27.0
- New alert looks for gifted subs (OBS overlay 1.13.0): Gift box (a present opens, who got it comes out), Present rain (full
  screen, in a corner or as a lower third; the number counts up, and full screen can open the presents with who got them), From → To
  and Confetti cannon. In a gift alert, Card, Banner, Neon, Blocky, Trading card, Stamp, Pop-up window, Speech bubble and Unlocked
  show a present that opens. - 1.27.0
- Present rain: one present for each gifted sub (at most 200), falling over a longer time for more; in a corner the text is in front. - 1.27.0
- Present rain with names: ten at a time land and open, stay a moment and fall away for the next ten (up to 50 names). - 1.27.0
- The bar of a hype train can show in another box of Stream helper's alert source (?box=2), with Stream helper 1.16.0. - 1.27.0

### 1.26.0 (2026-12-25)
- “Ready to go live?” in Stream helper 1.13.0 can see, with OBS overlay 1.12.0, which of its sources OBS has open, the scene
  that's on, and whether a microphone is muted. - 1.26.0
- Backups no longer have anything confidential in them: logins (Twitch, OBS), webhook links (Discord) and keys (Riot) are left
  out, also from older backups when they're restored. A backup only notes which there were, so after restoring on a computer
  that doesn't have them, a short list says what to fill in again, each with a button to its page. - 1.26.0
- Settings › Backup › “Settings only, to a file…”: one small file with your settings, themes and layouts, and if you like the
  settings of plugins and your playlists, to bring your setup to another computer. “Restore from a file…” reads it and then
  changes only those (your library and history stay). - 1.26.0
- Plugins can name their confidential files (api.add_secret, see plugins/README.md). - 1.26.0
- Folders for playlists: right-click a playlist › Move to folder › New folder…, or drag playlists onto a folder (also folders
  in folders, and your own smart lists). Click the arrow to fold a folder away, double-click a folder to play everything in
  it. Dragging a playlist onto another sorts it there; dragging it below the list takes it out of its folder. - 1.26.0
- A hype train in Stream helper 1.14.0, with Twitch 1.12.0 and OBS overlay 1.12.0: alerts, chat texts, a bar in OBS and your record.
- Clips of Twitch on stream, with Stream helper 1.14.0: your own clips during a break and Starting soon, and !so showing the other
  streamer with one of their clips. OBS overlay 1.12.0 has a new source for them, “Clips”. - 1.26.0
- A moderator log on Discord in Stream helper 1.14.0, with Twitch 1.12.0: changes to commands, and what Stream helper and your
  mods do in the chat. - 1.26.0

### 1.25.0 (2026-12-25)
- More from OBS in commands, rewards and alerts, with OBS overlay 1.11.0 and Stream helper 1.11.0: a screenshot of the stream
  (kept, with who took it), a picture that changes (also to the screenshot just taken), a source that moves to another spot
  and back, and a filter that gets stronger or weaker step by step. If can ask whether a source is muted and whether OBS
  records. The Stream Deck gets keys for a screenshot and the virtual camera. - 1.25.0
- A slideshow of the screenshots of your stream in OBS during a break (a source of its own, made by OBS overlay). - 1.25.0
- Settings no longer writes an error in the log when it's asked for a page of a plugin that isn't there. - 1.25.0

### 1.24.1 (2026-12-25)
- Skipping is quicker (Next and Previous, also from the Stream Deck): the new song plays about 0.3 s after the press, where it
  could take up to 0.9 s. The song that's left fades out on time, also while the player is busy showing the new one, and songs
  are read from the disk ahead of time (the one that comes next, and the one you skip to while the other fades out), so they
  start at once, also from a slow disk. The fade itself stays as set in Settings. - 1.24.1
- A window that waits for an answer (such as editing tags, a theme, or a plugin's windows) only makes the window it was
  opened from wait: every other window of the player goes on taking clicks. Before, it made all of them wait, so with a few
  windows open the player could look as if it hung. A click on the window that waits brings its question to the front. - 1.24.1
- Moving a tool into a window of its own no longer writes an error in the log at that moment. - 1.24.1

### 1.24.0 (2026-12-24)
- Green screens for sound effects: with Sound effects 1.4.0, OBS overlay 1.10.0 plays a see-through video in an alert, with
  nothing behind it, so only what stood in front of the green screen shows over your game. - 1.24.0

### 1.23.0 (2026-12-24)
- Sound effects with a video: with Sound effects 1.3.0, OBS overlay 1.9.0 plays the video of a sound in its alert, in the place of
  the picture or on its own (“Only the video”). The sound waits until OBS has loaded the video, so they start together. - 1.23.0
- More than one alert box: a link for OBS with ?box=2 (or the box's name, such as ?box=videos) is a source of its own, with its own
  alerts. Sound effects chooses which box shows a sound. - 1.23.0
- Your stream schedule on Twitch, in Stream helper 1.8.0 (with Twitch 1.11.0). - 1.23.0

### 1.22.0 (2026-12-24)
- Reshuffle: right-click the shuffle button, or the songs that come next in the Up next block, for other songs of the
  list in shuffle. What's in Up next (queued and requested songs) stays as it is. - 1.22.0
- Settings: one plugin is open at a time in the sidebar. Opening one folds the others, also with the arrow or the keys.
  With Stream helper 1.7.0, its 29 pages in the sidebar are 9, with tabs. - 1.22.0
- Up next on the big screen: OBS overlay 1.8.0 shows the songs that come next on the big screen, in a column on the right or
  a strip at the bottom, with who requested them and “!sr to request a song” while requests are open. In every look;
  ?next=right, bottom or off in the link. - 1.22.0
- Song requests take a link to SoundCloud too, with the YouTube plugin 1.4.0 (Twitch 1.10.3). - 1.22.0
- League of Legends on stream: with Stream helper 1.5.0, OBS overlay 1.8.0 has a source with your rank, or your KDA during a
  game. - 1.22.0
- Moods: Library › Moods has a tile for each mood (Calm, Chill, Happy, Hype, Epic, Sad, Dark, Focus). Click one for its
  songs, ▶ plays them shuffled. The player guesses one or two moods for each song, from tempo, energy and brightness
  (measured in the background, when the player is idle) and from words in the title and album, such as “Boss” or
  “Lullaby”. Right-click songs › Mood sets them yourself, and that always wins. Edit moods… renames them, gives them
  another colour or order, and adds your own. Also a rule for smart playlists: “Mood is Chill”. Nothing changes in your
  files. - 1.22.0
- Music for a game: when a game starts, its music plays (Settings › Games). Steam tells which of its games runs; other games
  by their program, which you add once; while you're live, your Twitch category counts too. Its soundtrack is found by
  name (or choose another album, a playlist, a smart playlist or a mood). Switches after this song or right away, shuffled
  if you like, at a volume of its own; when the game closes, the music goes back to what played before. Up next (song
  requests) still goes first, Starting soon and Break keep their own music, and League is left to Stream helper. Undo under
  the message. Nothing is sent anywhere. - 1.22.0
- Starting soon can be started from the Stream Deck (the key Starting Soon of Stream helper's Stream Deck plugin), with what
  you chose last. - 1.22.0
- Plugins can play a song with a fade and read the songs of a playlist (for the raid song and the credits of Stream helper
  1.7.0). - 1.22.0
- Copy to a USB stick or phone (right-click a playlist, Favourites, All music or songs): choose lists, a stick or SD card
  (they show up by themselves) or another folder, folders Artist › Album › song, playlists as .m3u files, and MP3 of what car
  radios and older players can't play (with ffmpeg). Next time only what's new or changed is copied, and it can remove what's
  no longer in the lists: only songs it put there itself. It remembers the choices for each stick. Your songs and Steam
  soundtracks are only read. - 1.22.0
- A page of a plugin in Settings that is higher than the window scrolls now (with the wheel or its scroll bar), such as Stream
  helper's League of Legends, Read aloud and Moderation. - 1.22.0

### 1.21.8 (2026-12-24)
- An emote wall for your stream: OBS overlay 1.7.0 has a source of its own for it (/chat/wall), over your whole screen. Stream
  helper 1.4.0 sends the emotes of chat there: they float up, rain down or pile up, and a burst when many viewers use the same
  one. - 1.21.8
- Twitch 1.10.2 can answer as a reply to a message for another plugin, such as the welcome of Stream helper for a first-time
  chatter. - 1.21.8
- The music softer while you talk: OBS overlay 1.7.0 can tell another plugin how loud a microphone in OBS is, so
  Stream helper 1.4.0 can lower the music while you talk (Settings › Microphone). The player never opens the microphone. - 1.21.8
- Fixed: closing Settings right after opening it could leave an error in the log (about the Stream Deck line). - 1.21.8
- Fixed: turning Stream helper off stopped Twitch 1.10.0 with an error (“invalid command name …”). Twitch 1.10.1 keeps
  running and gets its own pages back. - 1.21.7
- Stream Deck plugin 1.8.1: the key Plugin Action finds the actions of Stream helper again. - 1.21.7

### 1.21.6 (2026-12-23)
- Settings: a plugin can put its pages in groups, one level deeper in the sidebar, such as Stream helper › Settings › General.
  Only one group is open at a time. - 1.21.6
- While Stream helper 1.3.0 is on, the pages of Twitch 1.10.0 are there: the connection under Settings, and song requests,
  their rules, questions and messages under Songs. Twitch itself keeps one page that leads there. - 1.21.6
- During Stream Together (a shared chat), the bot's answers can also be seen in the other chats, and viewers of the other chats
  can use your commands: two settings in Stream helper 1.2.0, through Twitch 1.9.0 (it comes with the player). Stream helper
  can also choose this for each command. - 1.21.5
- Twitch tells when its next ad comes: Stream helper 1.2.0 can warn you and your chat, and snooze it. - 1.21.5
- Stream Deck plugin 1.8: three new keys, Plugin Action (such as a Stream helper command), Skip What Is Read and Pause
  Everything. - 1.21.5

### 1.21.4 (2026-12-21)
- The pages of OBS overlay 1.6.2 in Settings open faster. - 1.21.4
- Settings opens about twice as fast: the Plugins page is only made when you open it. - 1.21.3
- The buttons of the player under the sidebar are four equal tiles that fill the row, a bit lower than before: none is cut off any
  more when the sidebar is narrow. - 1.21.2
- Fixed: Settings stayed on top of the player's window. Now you can switch between them, and Settings has its own place in the
  taskbar. - 1.21.2
- Fixed: closing Settings made the player stand still for more than a second. It's gone right away now. - 1.21.2
- A reply in chat comes with the message it answers, in the Chat of Stream helper and on stream. Needs Twitch 1.8.1 and OBS
  overlay 1.6.1 (both come with the player). - 1.21.2
- Mute your microphone during “Starting soon…” and a break: OBS overlay 1.6.1. - 1.21.2
- Texts with words in {braces}: type { and a list opens with everything you can use there, and what it is. Keep typing to make
  it shorter, choose with ↑ and ↓, and press Enter. Works for Twitch messages, the texts of Sound effects 1.1.0 and the new
  names when you rename files. - 1.21.1
- Alerts on your stream come in six variations: a card, an unlocked achievement, a speech bubble, a banner, big letters
  or a news line. You can make your own with CSS too. See OBS overlay 1.6.0; Sound effects 1.1.0 lets you choose one. - 1.21.1
- Four more styles for everything in OBS: Comic, Handheld, Sunset and Cozy. - 1.21.1
- Viewers can play a sound with Bits too, next to channel points: Twitch calls these Custom Power-ups. Needs Twitch 1.8.0 (it
  comes with the player) and Sound effects 1.1.0. - 1.21.1
- Backups have the styles for OBS that you saved yourself. - 1.21.1
- A plugin can have more than one tool in the Tools panel. - 1.21.1
- The Tools button opens a menu with all your tools and their numbers. Click one to open it, or the button next to it to give it a window
  of its own, or to put it back in the player. With one tool it opens right away, as before. - 1.21.1
- Plugins can change the volume, and play a short sound such as a ding over the music. - 1.21.1
- A new plugin to download: Stream helper 1.0.0. Your own commands in chat, timers, rewards, alerts, moderation, polls and predictions, in the same
  lists as every command and reward of Twitch and Sound effects. They can do things in OBS too, such as shaking your camera. https://github.com/Zerdardian/Music-App-StreamHelper - 1.21.1
- A new plugin to download: Sound effects. Your own short sounds on tiles in the Tools panel, next to the music. Viewers can
  play them too, with channel points or a command in chat, and your stream shows an alert with who it was.
  https://github.com/Zerdardian/Music-App-SoundEffects - 1.20.0
- Tools in a window of their own: the new button next to ✕ in the Tools panel, or right-click a tool's tab. Choose it
  for each tool. Its place and size are remembered, on another screen too, and a window that was open comes back the
  next time. “Back in the player” puts it in the panel again. What you typed or found stays. - 1.20.0
- Add a plugin: Settings › Plugins › Downloaded › “Add a plugin…”, for a plugin you downloaded as a zip file. You can
  also drop the file on that page. It's off until you say yes, and if it can't be added, the player tells you why:
  it isn't a plugin, it isn't safe, it needs a newer player, … - 1.20.0
- Add a newer version of a plugin you have the same way. The player shows which version you have and which one is in the
  file. Your settings stay, and the old version goes to the Recycle Bin. - 1.20.0
- Updates for downloaded plugins: the player looks at a plugin's page on GitHub for a newer version, and shows what's new
  with a button to update. Tick “Update by itself” under a plugin, and its new versions are downloaded in the background
  and put in place the next time the player starts, so nothing stops in the middle of your stream. - 1.20.0
- A plugin's folder that you put in the plugins folder yourself is found when you open that page, so “Look for new
  plugins” is gone. - 1.20.0
- Music files and folders from Explorer can be dropped on a tool that uses them, such as Sound effects. - 1.20.0
- When two plugins make the music softer at the same time (a scene in OBS and a sound), they no longer undo each
  other. - 1.20.0
- The YouTube plugin doesn't come with the player any more: it's a plugin to download now. If you have it, it stays, and it
  stays on, with your settings, and the player still finds its new versions:
  https://github.com/Zerdardian/Music-App-Youtube - 1.20.0
- Plugins can be used from a Stream Deck: the new keys for sound effects work this way. - 1.20.0
- Fixed: a plugin with a mistake in its list of modules could stop the player from starting. - 1.20.0
- Plugins can see what plays next: the songs in Up next, and then those of the list that's playing. The OBS overlay
  uses this to show your queue. - 1.19.17
- Plugins can add a choice to “Starting soon…”. The OBS overlay uses this to start your stream. - 1.19.17
- “Starting soon…” and “Break…” keep everything you choose in them, such as the list, the last song, the time and the
  text, also when you close the window without starting. - 1.19.17
- Fixed: when the last song of “Starting soon…” ended a second or more after the start of your stream, the player
  could go on with your normal music, instead of stopping or playing the list you chose. - 1.19.17

### 1.19.16 (2026-12-19)
- Break: the moon › “Break…”, for when you're away from your stream for a moment. Choose how long, the text your
  viewers see in OBS, and whether the music goes on or a list plays meanwhile. Click the moon for more minutes or
  “I'm back”: then your own music goes on where it was. After its time it stays at 0:00 until you're back. - 1.19.16
- Plugins can let the music follow what happens somewhere else: play a list and go back to the same spot after it,
  make it softer, or stop it after one last song that fades out. The player shows “Last song” with the time that's
  left, and Next, Stop or another song calls it off. The OBS overlay uses this for your scenes. - 1.19.16
- Plugins can show a few words about the song that's playing, such as “♥ 3 likes from chat”. - 1.19.16

### 1.19.15 (2026-12-19)
- Library check-up: right-click All music, or Settings › Library. It looks for songs that can't be played, songs
  without an artist, album, track number or year, albums without a cover, songs you have twice, and albums whose
  name is spelled two ways. “Show” puts those songs in a list, where you can select and edit them. It only looks:
  nothing changes until you choose something, and Steam's files are never changed. - 1.19.15
- Game series: a new place under Artists, with the albums of one series together: “Mario Kart 8” and “Paper Mario”
  are both Super Mario. The player guesses it from the album names. Open a series to see its albums, or play all of
  it. Nothing changes in your files. - 1.19.15
- A wrong guess? Right-click the album › Series. Your choice always wins over the guess. “Edit series…” changes the
  name and the words it looks for, and you can hide a series or make your own. - 1.19.15
- Equalizer: the button with the sliders next to the volume, or Settings › Playback. Choose More bass, Clear voices,
  Soft or Small speakers, or drag the seven sliders and save your own. It's for everything you play, and you hear a
  change right away. When the music would get too loud, it's turned down a little so it doesn't crackle. Off until you
  turn it on. - 1.19.15
- Fixed: an album with a different artist for every song was shown as many albums of one song. Songs in the same
  folder with the same album name are one album now, by “Various artists” or by who made most of it; CD1 and CD2
  count as one folder. Two albums that only share their name stay apart, and nothing changes in your files. - 1.19.15
- Starting soon: the moon (the sleep timer) › “Starting soon…”. Say when your stream starts and where the music comes
  from, and the player picks songs that end at that moment. Choose a last song if you like, and whether the music stops
  then or goes on with a list. - 1.19.15
- While it runs, the moon shows the songs with the time each one starts. Skip a song or pause, and it picks other songs
  so it's still on time; “5 min later” moves the start. Songs in Up next, such as song requests, wait until the stream
  starts. - 1.19.15
- Plugins can see how long it is until the stream starts. - 1.19.15

### 1.19.14 (2026-12-15)
- Plugins can play a short piece of a song for you to listen to first, on the player's output and at its
  volume. The music pauses meanwhile and goes on after; pressing Play stops the piece. - 1.19.14
- Plugins can put an item in the menu of an album only, not in that of songs. - 1.19.14

### 1.19.13 (2026-12-15)
- Two new layouts in Settings › Layout. “Big cover”: the player gets a column of its own on the other
  side of the songs, with the cover as wide as that column. In Edit layout you can drag the column wider
  or narrower, and the cover grows along. The player can also be dragged there in your own layouts.
  - 1.19.13
- “Compact”, for a small window next to a game or OBS: the player on one line under everything, a
  narrow sidebar, lower rows and smaller text. Play random, Stop and the mini player button are hidden.
  The window can be as small as 700 × 440. - 1.19.13
- Compact has rows and a text size of its own: what you choose in Settings › Layout while Compact is in
  use is for Compact only, and your own come back with another layout. - 1.19.13
- The layout that was called “Big cover” is now called “Cover and buttons”: it's still the same.
  - 1.19.13
- Artists can be a cover wall too: Settings › Layout › Artists, “Cover wall”. Square pictures right
  against each other; point at one for the name and a play button. - 1.19.13
- Or “Cover wall, four covers”: an artist with four or more albums shows their four biggest albums in
  one square. - 1.19.13
- An artist's page starts with their picture, name, numbers and a few lines about them (More shows the
  whole text), Play, Shuffle and Edit info…, and their albums as a row of covers. In a lower window it
  leaves out the albums, and in a low one it's smaller. - 1.19.13
- Edit artist info… (also when you right-click an artist): a picture of your own or one of their album
  covers, the name as it's shown (the tags stay as they are), and a text about them. It's kept in the
  player's data and in backups, never in the music files. - 1.19.13

### 1.19.12 (2026-12-15)
- Rename files from their song info: right-click › “Rename files…” (Ctrl+R). Type the new name with the
  song info in braces, such as “{track} - {title}”, or click Track, Title, Artist… to add it, and choose
  “Track as” 1, 01 or 001. A preview shows the new name of every file before anything happens. - 1.19.12
- Only the name changes: the folder, the file type and what's in the file stay. A file without a title,
  or whose new name another file has, stays as it is; Steam's soundtrack files are left out. Characters
  Windows doesn't allow are left out, and “/” and “:” become “-”. - 1.19.12
- Playlists, smart playlists, Favourites, play counts and stats, Up next, the song that's playing, hidden
  doubles and loudness move along with the file. “Undo” under the message puts the old names back. The
  player remembers the last name you used. - 1.19.12
- For makers of plugins: the event `"songs_moved"` tells which files got another name. - 1.19.12

### 1.19.11 (2026-12-15)
- Your own smart playlists can be chosen for the Playlist and Random keys of the Stream Deck too, and
  the playlist dial shows them with “Favourites and smart lists”. Update the Stream Deck plugin in
  Settings › Controls for their names and ✦ on the keys. - 1.19.11

### 1.19.1 (2026-12-15)
- Smart playlists of your own: songs that match rules you choose, such as “Genre contains Game, played
  at least 3 times, but not in the last 6 months”. Make one with “＋ New” › “New smart playlist…”. They're
  under SMART LISTS, with a ✦ in front. - 1.19.1
- A rule can look at the title, artist, album, album artist, genre, year, length, times played, last
  played, when a song was added, Favourites, the folder, the format, or a playlist. Songs match all of
  the rules, or any of them. While you set the rules, you see how many songs match. - 1.19.1
- Keep it short with “At most”: a number of songs, minutes or hours, picked at random, most played,
  newest added and more. Songs picked at random stay until they no longer match. - 1.19.1
- They keep themselves up to date, but the list you're playing from doesn't change under the music.
  The rules are shown above the songs, with “Edit rules”. Right-click one to edit, rename, copy it as a
  normal playlist, save it as a playlist file, or delete it. - 1.19.1
- The playlist dial of the Stream Deck shows them too. - 1.19.1
- For makers of plugins: `add_rule_field()` adds something the rules can look at. - 1.19.1
- “Fill in from the file name” in Edit song info: “…\Wii Party (Wii) (gamerip) (2010)\001 - Theme Song.mp3”
  gives track 1, the title “Theme Song”, the album “Wii Party” and the year 2010. What it filled in is
  marked, with Undo, and nothing is saved until you press Save. Tick it to keep what's in brackets in
  the album. A “Disc 2” or “CD2” folder gives the disc. - 1.19.1
- With more songs selected, it shows what it found first: the album, year and (if you tick it) album
  artist from the folder, and the track and title of each song from its file name. Fill in a whole
  album in one go. Steam's soundtrack files are left as they are. - 1.19.1
- Saving the info of more songs no longer freezes the player for a moment: it shows “Saving 5 of 12…”
  with a bar while it works through them. - 1.19.1

### 1.19.0 (2026-12-15)
- Playlist files (.m3u and .m3u8), which most players use. “＋ New” next to PLAYLISTS has a menu now:
  a new playlist, “Import playlist file…”, or “Save all playlists as files…” into a folder you choose.
  Right-click a playlist › “Save as playlist file…” saves one. - 1.19.0
- Before importing, you see how many of the songs are in your library: at the place the file says,
  or found by their title, artist or file name when they had moved. Songs that aren't found are
  listed and left out. When there's a playlist with that name already, keep both, replace it, or add
  the songs that aren't in it yet. - 1.19.0
- When saving, choose full paths or paths from the file's own folder (for copying music and file
  together), and whether title, artist and length go in too. Files are saved as .m3u8, and your
  choices are kept for next time. - 1.19.0
- Drag a playlist file onto the player to import it, or onto a playlist in the sidebar to add its
  songs there. - 1.19.0
- Only the playlist file is written: the songs themselves are only looked at. - 1.19.0

### 1.18.3 (2026-12-15)
- The settings of plugins are in Settings now, under Plugins, like a tree: click a plugin to see its
  page, or click Twitch to open its pages. The sidebar of the player only keeps Twitch, which you use
  during a stream. Tick "Also in the sidebar of the player" on a plugin's page to change that. - 1.18.3
- A Tools button next to Settings opens the tools of plugins, such as YouTube and Missing covers, in a
  panel on top of the window: nothing underneath moves. Each tool has a tab; a click outside the panel,
  Esc or ✕ closes it, and what you were doing is still there when you open it again. Drag its left edge
  to make it wider. The number on the button is how many songs are still being downloaded. - 1.18.3
- Artist names with a slash are split too: “Daft Punk/Pharrell Williams” is listed under both. Names
  that should stay whole, such as AC/DC or Earth, Wind & Fire, are in a list in Settings › Library. Add
  one there, or right-click an artist, an album or a song › Don't split “…”. What's in brackets stays
  with the name before it, as in “ACE (TOMOri Kudo / CHiCO)”. - 1.18.3
- For makers of plugins: `add_settings()` puts pages of your plugin in Settings, and `open_settings()`
  opens them. `add_tool()` puts a tool in the Tools panel, and `open_tool()` opens it. See the plugins
  README. - 1.18.3

### 1.18.2 (2026-12-15)
- New versions of the Twitch and YouTube plugins, see below. - 1.18.2
- Fixed: a double click on a plugin in the sidebar could open another plugin too. - 1.18.2

### 1.18.1 (2026-12-14)
- The block Up next has a scroll bar when there are more songs than fit: at the side of the list, or
  below the row of covers. - 1.18.1
- For makers of plugins: `add_song_menu()` adds a menu of its own to the right-click menu of songs, albums
  and artists, `artist_names()` splits the artists of a song, and songs have their `album_artist`. The event
  `song_skipped` tells when the user skips a song, and `recycle_songs()` moves songs to the Recycle
  Bin. - 1.18.1
- Fixed: a change of a setting could get lost if another program, such as a virus scanner, was just
  looking at that file. - 1.18.1
- The Twitch and YouTube plugins have a block for your own layout: the song requests with a button to
  skip, and the downloads with how far they are. Put them in the player's window with Settings ›
  Layout › Edit layout. - 1.18.0
- A block with Up next: what's waiting, who asked for it on Twitch, and what comes after it. Click a
  cover to play that song, ✕ to take it out, or drag a song to change the order. You can also drop
  songs on it. Beside the songs it's a list, below them a row of covers. - 1.18.0
- Shuffle chooses its songs further ahead, so Up next can show up to 50 of them. The same song
  doesn't come back as soon anymore either. - 1.18.0
- Two new layouts with that block: Up next beside and Up next below. - 1.18.0
- Edit layout: blocks next to the songs can have their own height, by dragging the edge between them,
  and the player can be made higher or lower by dragging its edge. - 1.18.0
- Share your own layout: Export… in Settings › Layout saves it as a file, and Import… adds one from
  somebody else. If a layout has blocks from a plugin that's off or that you don't have, it says
  so. - 1.18.0
- For makers of plugins: `short()` in a block cuts a text off at the width there is, `scroll()` gives
  a block a scroll bar, and there's whether a song is a favourite and how often it was played. - 1.18.0
- The song from last time is ready as soon as the window is there, also in a large library: it doesn't
  wait for the other songs anymore. Press next or previous while those are still loading, and it
  happens as soon as the player knows which song that is. - 1.17.3
- A large library loads faster when the player opens on Albums or Artists. - 1.17.3
- Settings › Plugins has two tabs: the plugins that come with the player, and the ones you downloaded.
  The player looks at the files of a plugin, so a changed copy of one of its own is with the
  downloaded ones. A red dot on a tab means that a plugin stopped, or that its files have
  changed. - 1.17.2
- Every plugin of the player is explained in one short line, and “Look for new plugins” says what it
  found. - 1.17.2

### 1.17.1 (2026-12-13)
- Sort the albums by artist, from A to Z or by release date, and the artists by name or by how many
  albums you have of them. Click the same button again for the other way around. - 1.17.1
- Missing covers, a new plugin: it shows the albums without a cover and looks for one at MusicBrainz,
  Deezer and Apple Music. You choose the picture, and it's saved in the songs or in their folder. You
  can also use a picture of your own. Turn it on in Settings › Plugins. - 1.17.0
- Right-click a song or album without a cover, and “Find a cover…” looks for it (with the plugin
  on). - 1.17.0
- The sleep timer shows how long is left, next to the moon. Not in the layouts with the player under
  the sidebar: there's no room for it. - 1.17.0
- Layouts: choose where everything is in the player's window, in Settings › Layout. There are six:
  Standard, Sidebar right, Player on top, Long list (the player under the sidebar, so the songs have
  the full height), Big cover, and List and cover. They work with every theme. - 1.16.0
- Make your own layout with “Edit layout…”: drag blocks to another place, change their size, and hide
  what you don't use. If the settings button is hidden, Shift shows it for a moment. Your own layouts
  are in the backups, and each one is a small file you can share. - 1.16.0
- Choose the font, the text size and the height of the rows, at the bottom of Settings › Layout. - 1.16.0
- Albums can be a cover wall: only the pictures, close together, with the name of the one you point
  at. The covers can be small, normal or large, with or without names. - 1.16.0
- Plugins can put blocks in the player's window: in the sidebar, below the songs or next to them. You
  choose which ones and where, in “Edit layout…”. The example plugin has a clock to try it
  with. - 1.16.0
- New buttons in the player, with clear pictures and a slim volume bar. - 1.16.0
- If a plugin breaks the player: hold Shift while the player starts, and no plugin runs that time. Or
  use “Restart without plugins” in Settings › Plugins. Which ones are on is remembered. - 1.15.3
- The menu of the icon by the clock has Settings. - 1.15.3
- Plugins you don't need can be hidden in Settings › Plugins, such as the example. Plugins from
  someone else can also be removed: they go to the Recycle Bin. - 1.15.2
- The player asks before a plugin from someone else runs for the first time, and tells what a plugin
  can do. It asks again when the plugin's files have changed. - 1.15.1
- Settings › Plugins shows if a plugin comes with the player or from someone else. It looks at the
  files, so a plugin can't pretend with its name. - 1.15.1
- The list in Settings › Plugins scrolls, so the last plugins can be reached too. - 1.15.1
- Simple themes: make your own themes with your own colours in Settings › Appearance. A new theme
  starts as a copy of the one that's chosen, the whole player shows the colours while you pick them,
  and you're told when something becomes hard to read. A theme can have its own accent colour. - 1.15.0
- Your own themes can be changed and deleted, and are in the backups. Each one is a small file in the
  themes folder, so you can share it, or add one from someone else. - 1.15.0
- Mini player: the pin keeps it in its place, so it can't be dragged by accident. If it stays on top
  of other windows is now a choice in Settings › Window. - 1.14.1
- Mini player: a small card with the cover, the song and the buttons, on top of your other windows.
  Open it with the new button at the top, Ctrl+M or the icon by the clock, or choose it for ✕ or
  minimise in Settings › Window. - 1.14.0
- Point at the icon by the clock for a small bar with the song and the buttons. Turn it off in
  Settings › Window. - 1.14.0
- When the player starts together with Windows, the music can wait until you press play: see
  Settings › Window. - 1.13.0
- The player can start together with Windows: turn it on in Settings › Window. It can also stay
  hidden in the tray then. It waits for your audio output, so it doesn't start playing on
  another. - 1.12.0
- The icon by the clock shows if the music is playing or paused, and the logo when nothing is
  on. - 1.11.0
- Choose what the ✕ and minimise buttons do, in Settings › Window: hide in the tray, go to the
  taskbar, quit, or ask each time. They ask until you choose "Don't ask again". - 1.10.0
- The icon by the clock has its own switch, separate from what ✕ does. - 1.10.0
- A maximised window is still maximised when it comes back from the tray. - 1.10.0
- The plugins are below the playlists in the sidebar. - 1.9.2
- The sidebar scrolls when it has more plugins and playlists than fit: with the mouse wheel, a
  touchpad, or the slim bar next to it. It also scrolls when you drag songs to its top or
  bottom. - 1.9.1
- New plugin: Discord status, with the song you're listening to on your Discord profile. Turn it on
  in Settings › Plugins. - 1.9.0
- Fixed: empty files, for example from a download that broke off, were listed as songs. - 1.8.1
- Fixed: a song that can't be played stopped the music with an error. It's skipped now. - 1.8.1
- A song that you have in two formats, such as a Steam soundtrack with both MP3 and FLAC, is shown
  only once: in the best quality. The other one is hidden, not deleted, and lends its title, artist
  and cover if the better one doesn't have them. Turn it off in Settings › Library. - 1.8.0
- Drag music files and folders from Explorer onto the player: onto a playlist, Favourites, Up next
  or "+ New", or anywhere else to add them to All music (or to the playlist that's open). - 1.7.0
- Up next shows a logo at songs that were requested, when a plugin takes requests. Point at it to
  see who requested the song. - 1.6.1
- Up next: buttons to shuffle it, save it as a playlist and clear it, and songs can be moved to the
  top with a right-click. - 1.6.0
- Playlists, Favourites and the smart lists have "Play next" and "Add to queue" in the sidebar's
  right-click menu, like albums and artists already had. - 1.6.0
- The Stream Deck plugin comes with the player: install or update it in Settings › Controls. The
  Stream Deck app does the rest, so Python isn't needed for it anymore. - 1.5.0
- Backups: every day, and whenever you want, in Settings › Backup. They have your song list,
  playlists, favourites, history, stats and settings, and you can go back to any of them. - 1.4.0
- Updates: the player looks for a new version once a day, shows what's new, and installs it from
  Settings › Updates. If a new version doesn't start, the old one is put back. - 1.3.0

### 1.2.12 (2026-12-12)
- Fixed: small leftover files from a Mac (`._Song.mp3`) were listed as songs. They're skipped
  now. - 1.2.12
- Fixed: a file without playable music said "Out of memory". It now says what's really
  wrong. - 1.2.12
- Plugins can share information with each other (`api.share`, `api.shared`). - 1.2.11
- For plugins: covers, a colour from a cover, and how far the current song is. - 1.2.10
- For plugins: details of one song, and skipping to the next song. - 1.2.9
- For plugins: reading and changing Up next. - 1.2.8
- The short fade also works when skipping songs. - 1.2.7
- A short fade on play, pause and stop. Its length can be changed in Settings. - 1.2.6
- Errors go to one log file per day, separate for the player and the plugins. - 1.2.5
- For plugins: the names of artists and playlists, reading and saving playlists, and all songs with
  their details. - 1.2.4
- Folder watcher: new songs in your music folders show up by themselves, and deleted ones
  disappear. - 1.2.0
- Plugins, turned on and off in Settings › Plugins, with an example plugin and a guide. - 1.2.0
- Starting a newer version closes an older one that's still running, and takes over. - 1.2.0
- Fixed: the space bar pressed the last clicked button instead of playing or pausing. - 1.2.0
- Listening stats. - 1.1.0
- Themes and accent colours. - 1.1.0
- All music, albums, artists, playlists and Up next, with search and drag and drop - 1.0.0
- Favourites, smart lists, Recently added, Recently played and Most played - 1.0.0
- Crossfade, volume levelling, shuffle, repeat, autoplay and a sleep timer - 1.0.0
- Album covers, a song info editor and a duplicate finder - 1.0.0
- Choice of audio output, media keys, the system tray and notifications - 1.0.0
- Continuing with the last song where you left off - 1.0.0
- Control from a Stream Deck - 1.0.0

## Plugins

### Discord status
**1.2.0** (2026-12-19)
- Shows the album's cover on your profile instead of the logo, if you turn that on: Settings › Plugins › Discord
  status › “Show the album's cover”. Discord only shows pictures from the internet, so the album's name and artist are
  looked up at Apple Music, Deezer and MusicBrainz. It only uses a cover when it's sure; otherwise the logo shows.

**1.1.0** (2026-12-15)
- Its settings are in Settings › Plugins › Discord status, instead of the sidebar.

**1.0.0** (2026-12-13)
- Shows the title, artist and album on your Discord profile, with a bar for how far the song is.
- Says "Paused" while the music is paused, for 10 minutes at most.
- Connects by itself when Discord is open, without logging in.
- Choose what to show, and what's in the list of people after "Listening to".

### Sound effects
A plugin to download, with a changelog of its own: https://github.com/Zerdardian/Music-App-SoundEffects

### OBS overlay
**1.14.0** (2026-12-26)
- A source for each goal of Stream helper 1.17.0 (/goal/1, /goal/2, …): Bar, Slim or Counter, in the goal's own colour; gold
  with confetti and GOAL REACHED! at the goal itself; who helped last for a moment; hidden while nothing changes, if chosen. Its own
  CSS on the Styling page (Goals: body.goal, with .follows, .subs or .bits), and a style of its own on the Styles page.
- Moving bars with the song (needs Music Player 1.28.0): Settings › Plugins › OBS overlay › Overlay › Moving bars. Bars, Mirrored, a
  wave line or a ring around the cover; under the song or behind it; 12 to 64 bars; lively, smooth or calm; the colour of the cover,
  white or your own. They fall when the music pauses (or stay). Also on the big screen, along the bottom, and on their own as the
  source /bars (for a Starting soon or break scene). Your own CSS: .bars, with --bars (and --bars-top for a second colour). Off at first.
- Now playing shows ∞ and which loop it is while the song loops (needs Music Player 1.28.0, its Endless loop).
- The big screen has moving bars along the bottom by default, with a tick of its own on its page (Moving bars along the bottom);
  Now playing keeps its own tick, off at first. Both use the look set on the Overlay page. The player only measures the music
  while a source with bars is watched in OBS (or a preview of one is open), and stops ten seconds after.
- The Break & countdown dock (/dock/break, needs Music Player 1.28.0): Starting soon, a break and the end of the music inside OBS, with
  the clip that plays (⏭ next clip, with Stream helper), whether the microphone is muted for it, and whether the stream starts in OBS
  when the countdown ends. Narrow: only the time, +1 / +5 and the main button.
- The Polls & predictions dock (/dock/polls, needs Stream helper 1.17.0): tabs Poll and Prediction, the saved ones with Start, a new
  one (2 to 5 answers, or 10 for a prediction), the votes live, Stop now / Throw it away…, Close it now / It won / Give the points
  back…, the last one with Again, and In OBS on or off.
- The Giveaway dock (/dock/giveaway, needs Stream helper 1.17.0): open one with this time's rules (who, when joining closes), who
  joined with Find a name and ✕, Close joining / Draw a winner / Done / Stop…, the winner with the time to answer and their chat since,
  They answered ✓ / Draw again, The roll on stream again, and the last giveaways with Mark as given.

**1.13.0** (2026-12-26)
- A new page Docks: the Music dock, a panel inside OBS (Docks › Custom Browser Docks, at /dock/music) that controls the player:
  what plays with its cover, previous, play or pause, next, favourite, shuffle, the volume, Up next (drag to move, ✕ to take out),
  and a playlist or mood to play. “Bigger buttons” (?big=1). It uses the player's remote control (needs Music Player 1.27.0).
- The Chat dock (/dock/chat, needs Stream helper 1.16.0): the chat as in Stream helper's tool Chat; point at a message to reply,
  delete it, give a timeout (10 seconds to 1 day) or put it on stream; send a message or an announcement (Enter sends); Show ▾ for
  what's in it. On top: an ad that's coming (Snooze), what's read aloud (Skip, Stop all) and the message on stream (Take it off).
- The Stream helper dock (/dock/helper, needs Stream helper 1.16.0), tab Events: Stream helper's events, newest first, with All,
  Follows, Subs, Bits, Raids and Rewards; Shoutout for a raid, Thank for a sub, gift or Bits (your own text: “Thank text…”), Done ✓
  to tick off a reward, and ↻ for its alert again. The page Docks is shorter, one line for each dock.
- In the Stream helper dock, Show ▾ hides kinds of events (such as Sounds, or Subs and gifts) in the dock only; the page Events
  keeps them all.
- The Stream helper dock's tab Quick: buttons of your choice (Change…: ↑ ↓ ✕ and “+ Add a button…”), from an ad (0:30 to 3:00),
  Snooze, Marker, Shield mode, Pause everything, Chat in OBS, the credits, song requests and more, your commands, and a reward or
  timer to turn on or off (green while it's on). Big buttons, at least 2 in a row; a reward of Sound effects shows the picture of its
  sound (Sound effects 1.7.0), grey while it's off.
- The Stream helper dock's tab Giveaway (needs Stream helper 1.16.0): type a prize and open a giveaway; while it runs, who
  joined with their chances (✕ takes one out), how long it's open, Close joining, Draw a winner, They answered ✓, Draw again,
  Done and Stop… (nobody wins).
- The Sound effects dock (/dock/sounds, needs Sound effects 1.7.0): your sounds as big pads in the colour of their group (with the
  sound's picture when it has one), chips for each group, what plays and how far, ■ Stop, and “Chat sounds: on/off” (whether viewers
  can play sounds).
- The Song requests dock (/dock/requests, needs Twitch 1.13.0): “Requests: open/closed”, the song that plays for a viewer and those
  that wait, with ▶ play now, ✕ take out and ⛔ block the song or the viewer.

**1.12.0** (2026-12-25)
- The OBS password is named as something to fill in again after restoring a backup on another computer (it's never in a backup).
- For “Ready to go live?” of Stream helper 1.13.0: which of its sources OBS has open now (with their names, also the boxes of
  alerts), the scene that's on, and whether a microphone is muted.
- For the hype train of Stream helper 1.14.0: a bar at the top of Stream helper's alert source (/events) while a train runs (level,
  how far to the next one, the time left, the top two and the record), then what it reached. ?hype=off in a link never shows it;
  #hype (.hype) in Styling › Events for your own CSS; /events?preview&hype shows an example.
- A new source “Clips” (1920 × 1080), for Stream helper 1.14.0: clips of Twitch, played by Twitch's own player, big in the middle,
  small in a corner or with the clips that come next under it, and a card for a shoutout. Its link in OBS opens the page at the
  player's address (Twitch only plays clips there). /clips?preview shows an example, /clips?preview&shout with a shoutout card.

**1.11.0** (2026-12-25)
- New for Stream helper 1.11.0: a screenshot of the scene that's on or of a source (saved where the plugin asks), a picture that
  changes (an image source), a source that moves (glides or jumps) to another spot and size, and a filter's number that slides
  to another value; each goes back by itself after a while, and is put back after a restart, like the others. It can add a
  hidden source to the scene that's on (for the ready-made reward “Say cheese!”), and turns the virtual camera on or off.
- It knows whether OBS records and whether the virtual camera is on, and asks OBS whether sources are muted when asked.
- Screenshots: a slideshow source (link …/slides, 1920 × 1080, see-through) shows the screenshots of the stream, each with who
  took it, during “Break…” and, if chosen, while the credits roll. “Add to OBS” puts it in your scene.

**1.10.1** (2026-12-25)
- “Make a variation” only makes the window it's opened from wait, not every window of the player.

**1.10.0** (2026-12-24)
- A see-through video in an alert (a WebM whose green screen is taken out, made by Sound effects 1.4.0): no black box or shadow
  behind it, in every variation, “Only the video” and “filling the source”.

**1.9.0** (2026-12-24)
- Alerts can play a video (an MP4 without sound) instead of their picture, in every variation, or only the video, big in the middle
  of the source. The page tells the player when the video is loaded. An alert with a video goes as soon as its video ends. It comes in
  and goes its own way, as Sound effects says: at once, fade, zoom (from small or big), slide (from each side), pop, blur, wipe or
  spin, quick, normal or slow. The whole video shows, in its own shape (also a tall one from a phone), or it fills the box. “Only the video, filling the source”
  uses all of the source's width and height, with nothing around it.
- Boxes: /alert?box=2 (or ?box=name) shows the alerts of that box only, so two alerts can be on screen at once. The source without
  ?box= is box 1, as before. For Sound effects 1.3.0.

**1.8.0** (2026-12-24)
- Emote wall: a combo shows in a corner now (bottom left as standard; bottom right, top left, top right, or in the middle as
  before), as a card with the emote, ×14 COMBO, its name and a bar with the time left to join. With Stream helper 1.7.0 it
  counts up while more viewers join, and ends with “COMBO!” when nobody joined for a while. Two combos at once stack. In a scene where Stream helper shows no
  emotes, combos still show (without the other emotes); while the source is hidden, a combo goes on counting unseen.
- The emote wall has its own styling (Settings › OBS › Styling › The emote wall), such as the colour of the combo.
- Every source reloads itself in OBS when the player has a newer version of it (the song, countdown, queue, big screen,
  alerts, events list, chat, polls, credits, League and the emote wall), so an update shows without refreshing the source
  by hand.
- Credits: a source of its own (/credits, 1920 × 1080, see-through) for Stream helper 1.7.0, with who followed, subscribed,
  raided, cheered, modded and chatted, and the songs of the stream. Three looks (a roll like a film, cards, a ticker along the
  bottom; ?look=roll, cards or ticker) and its own styling. It rolls when the source is shown.
- Settings › OBS › Styling chooses the source from a list now (the row of choices didn't fit any more).
- League ranks: the League source shows Riot's own emblems of the ranks. They are downloaded once from Riot's developer site
  (only the ten emblems are read from Riot's zip, about 8 MB) and kept on this PC; nothing of Riot's is in the plugin. If that
  fails, or if you choose them, our own emblems are shown: a hexagon that gets more parts with each tier. Champions and your
  profile icon come from Data Dragon. With Riot's pictures the source says “Not endorsed by Riot Games”, as Riot asks.
- League ranks: one queue at a time. “As I play” shows Solo/Duo or Flex, whichever you're playing now (Riot says which), or
  the queue of your last ranked game; a normal game or ARAM keeps the last one. Or always Solo/Duo, or always Flex.
  ?queue=solo or flex in the link. Needs Stream helper 1.7.0.
- League ranks: your profile icon and Riot ID under the rank (a tick turns it off).
- The League source has pictures of its three looks, for the page League in OBS of Stream helper.
- League alerts: a source of their own (/league/alerts, 1920 × 1080, see-through) for the alerts of League of Legends of
  Stream helper 1.7.0, such as a kill, a pentakill or Victory: its own place, size and style (Styling › League alerts). While
  it isn't in a scene, they show in the alerts source of Sound effects, as before.
- Settings › OBS › Styling › League of Legends: three cards (Standard, Glass, Bare; ?card= in the link), the queue, the
  emblems, champion pictures or only their name, your own CSS like every other source, and Try it: an example rank in OBS
  for 30 seconds, without a key.
- Settings › OBS › Styling no longer goes wrong when it's opened before the page Overlay.
- Up next on the big screen (Big screen › Up next on the big screen): a column on the right or a strip at the bottom, with
  covers, who requested a song and how to request one. Departures shows it as more rows of its board. ?next=right, bottom or off.
- League of Legends: a source of its own (/league, 800 × 200, see-through) for Stream helper 1.5.0: your rank in a hexagon of
  our own in the colour of the tier, with the wins, losses and LP of today; or your champion and KDA during a game; or one line
  with all of it. ?look=rank, kda or line.

**1.7.0** (2026-12-24)
- The emote wall of Stream helper: a source of its own (/chat/wall, 1920 × 1080, see-through), where emotes of chat float up,
  rain down or pile up, and a burst comes large with how many used it. ?look=rain (or float, pile) in its link chooses for that
  source. Never more than 60 at once.
- How loud a microphone in OBS is, about 20 times a second, for another plugin (such as auto-duck of Stream helper): only
  asked from OBS while a plugin listens. A mute or unmute in OBS is seen at once.

**1.6.2** (2026-12-21)
- Its pages in Settings open more than twice as fast: the one you open first, and the others right after it.

**1.6.1** (2026-12-21)
- Mute a microphone during “Starting soon…” and a break, and turn it on again when they're over: Settings › OBS overlay ›
  Switches, “Mute this microphone”. If you had muted it yourself already, it stays muted.
- The chat on stream shows the message that a reply answers, small, above it.

**1.6.0** (2026-12-21)
- A second source just for alerts of your stream, such as follows, subs and raids: http://127.0.0.1:8767/events. It has its own
  place, size, side and CSS (Styling › Events, with body.follow, body.sub, body.raid …), apart from the alerts of Sound effects.
  Stream helper uses it.
- Alerts are always in the middle of their source; the side you choose is where they come in from.
- Five more variations for alerts: Neon (glowing letters that flicker on), Pop-up window (an old computer window with OK), Stamp
  (slams down like a rubber stamp), Trading card (turns around, with the picture big) and Spire card (a card in the spirit of a
  deck-building game: drawn from a deck, it turns over and lands with a glow, with the viewer's picture, a number in its orb and its
  kind on a plate; red, green, blue, purple or orange). In your own CSS: body.neon, body.popup, body.stamp, body.trading, body.spire.
- One more: Blocky, in the spirit of a block game, with a free pixel font (Pixelify Sans) and pixel drawings of our own. It picks its
  shape by itself: a yellow line for a follow (“Ann joined the game”), a toast for a sub, gift or goal, a purple one for a raid and
  for gifts from 10 and Bits from 1000, a slot with a gem for Bits, and a big title for a sound. Profile pictures become 8 × 8 blocks.
  In your own CSS: body.blocky with .joined, .toast, .challenge, .slot or .headline.
- The countdown has eight looks: Card (the one from before), Big digits, Ring, Flip clock, Digital, Blocky, Banner and Thin bar (for
  along the edge of your screen: 1920 × 60). In the last minute it beats and gets redder, which you can turn off.
  In your own CSS: body.digits, .ring, .flip, .digital, .blocky, .banner and .thin.
- The queue has eight looks: List and One line (the ones from before), Covers, Next song, Departures (a board like at a station, whose
  letters turn over), Blocky, Mixtape and Ticker (along the edge of your screen: 1920 × 44).
  In your own CSS: body.list, .line, .covers, .next, .departures, .blocky, .mixtape and .ticker.
- The queue stays on your stream while viewers can request songs, also when none are waiting: then it says how to be the first. You can
  write that text yourself (body.empty in your own CSS), or turn it off.
- Every look of the queue says how to request a song while requests are open, not only List.
- Covers always shows all its places: the empty ones are dashed, with their number, so it keeps its width with one song too.
- The song has eight looks: Wide bar, Card and Only text (the ones from before), Cassette (its reels turn with the song), Record, Blocky,
  Departures and Strip (along the edge of your screen: 1920 × 42). Choose one from the pictures in Settings › Plugins › OBS overlay › Overlay.
  In your own CSS: body.cassette, .record, .blocky, .departures and .strip.
- The big screen has eight looks too: Side by side (the one from before), In the middle, Record player (its arm moves along with the song),
  Blocky, Departures (with the songs that come next), Big countdown, Whole cover and Cassette.
  In your own CSS: body.middle, .turntable, .blocky, .departures, .count, .full and .cassette.
- Every source can have a style of its own, or the one for all of them: the song, the countdown, the queue, the big screen, the chat, both
  kinds of alerts and the events list. They're together on the page Styles.
- A look in the link, so you can have more than one of the same source: ?look=ring&style=neon. “Copy a link that's always like this” makes
  one for you. Every source knows style; also the song (look, side, back), the countdown (look, side, back), the
  queue (look, order, side, back), the big screen (look, back), the alerts (look, side, size), the events list (look, side, back) and
  the chat (look, new). What isn't in the link follows the settings.
- Your chat, with Stream helper 1.0.0: http://127.0.0.1:8767/chat in four looks (Clean, Bubbles, Panel and Blocky), and one message, large,
  at http://127.0.0.1:8767/chat/one. It follows your style, and has its own CSS (Styling › Chat).
- Polls and predictions, with Stream helper 1.0.0: http://127.0.0.1:8767/poll in four looks (Card, One bar, Columns and Blocky). It's only
  there while there's one, and shows who won. It has its own style and CSS (Styling › Polls); ?look= (card, bar, columns or blocky),
  ?side= and ?style= work too.
- A question of a viewer can be that large message, with “Question” above it (.label in your own CSS).
- Another plugin can toggle a source in OBS: shown becomes hidden, and hidden becomes shown.
- And a list of what happened on stream, at http://127.0.0.1:8767/events/list: the last 3, 5 or 10 follows, subs, raids and
  so on. It has eight looks: List, Bubbles, Blocky, Arrivals, Receipt, Guest book, One line and Ticker. Every style fits it, and it has its
  own CSS too (Styling › Events list).
- Alerts have six variations, each with its own way to come in: Card (the one from before), Unlocked, Speech bubble,
  Banner, Big letters and News line. They use the same source in OBS, and go with every style, size and side.
  Sound effects 1.1.0 lets you choose one for each kind of sound, or a different one each time.
- Your own variations: Styling › The alerts › Own variation. Give it a name and choose which one it starts from; its CSS is
  put in the editor for you to change. They go along when you save your CSS as a style, or share it.
- The CSS of an alert can be for one sound (body.sound-sad-trombone), a group (body.group-jokes) or a variation
  (body.banner). The page has an example, and buttons to show it in OBS or in your browser.
- Four more styles: Comic, Handheld, Sunset and Cozy, for the song, the countdown, the queue, the big screen and the alerts.
- An alert for something that's paid with Bits shows how many it was. In your own CSS: body.bits and #bits.
- Other plugins can do things in OBS, such as Stream helper: show a source or a video, turn a filter on, go to a scene, change a
  text, mute a microphone, save a replay or put a marker in the recording. Also six effects that need nothing in OBS: Shake, Zoom in,
  Upside down, Black and white, Spin and Very small. After a while everything goes back as it was by itself, also if OBS or the
  player closed in between: then it's put back the next time OBS is there.

**1.5.0** (2026-12-20)
- Alerts: a source of its own in OBS, for other plugins. Sound effects uses it to show which sound plays and who it was
  for. It has the style and colours of your overlay, and you can change it with your own CSS: Styling › The alerts.

**1.4.0** (2026-12-20)
- Queue: the songs that come next, as a source of its own in OBS. Requests come first, with who requested them (with
  the Twitch plugin), and then your own music. A new request slides in and lights up, and a song that starts leaves.
  The same goes for a song you put in Up next yourself.
- As a list or in one line, with 1 to 10 songs, on the left or the right. The list can also start at the bottom and
  go up, for a corner at the bottom of your stream. Show only queued songs (requests and what you
  put in Up next yourself) or only requests to keep the rest of your music a surprise, or show it only while there
  are requests.
- While viewers can request songs, it says how: “Request a song: !sr and its name”. That line slides away
  when requests close, and comes back when they open.
- The styles work for the queue too, and it has its own CSS on the Styling page. Needs Music Player 1.19.17.
- “Starting soon…” can start your stream in OBS: right away, so your viewers see the countdown, or when the countdown
  ends. It counts down first, with a button to stop it, and tells you if OBS didn't start it. It uses the connection
  with OBS from the Scenes page, but the music doesn't have to follow your scenes for it.
- Scene switches: the player can go to a scene in OBS when “Starting soon…” starts, when its countdown ends, and during
  a break; “I'm back” goes back to the scene from before. If the player also starts your stream, it only does that in
  the scene you chose. Off until you choose a scene: Settings › Plugins › OBS overlay › Scene switches.

**1.3.0** (2026-12-19)
- Scenes: the music follows your scenes in OBS. For each scene choose a list, a pause, one last song or fading out,
  and how loud the music is. When you leave a scene with its own list, your music goes on where it was.
- The end of your stream: the last song is the one that's playing or always the same one, and it fades out. If you
  tick it, the player also ends your stream in OBS after that; it counts down first, with a button to stop it. Going
  to another scene calls it off, and it never happens when you stop the music yourself.
- For this it connects to OBS on this PC with the password from OBS (Tools › WebSocket Server Settings), which is
  kept encrypted. Off until you turn it on: Settings › Plugins › OBS overlay › Scenes.
- Big screen: a source for a whole screen, with a large cover on a blurred background, and the countdown in it. It
  has its own link and its own CSS.
- The countdown also shows a break of the player, with its own text.
- Likes from chat: hearts float up when a viewer uses `!like`, with who it was, and the number stays next to the
  song. Nothing shows until someone likes the song. Needs the Twitch plugin 1.5.0.
- Styles: Glass, Minimal, Retro game, Neon and Record, for the song, the countdown and the big screen together. Save
  your own CSS as a style, and share it as a file. Your own CSS still comes on top.
- Needs Music Player 1.19.16.

**1.2.0** (2026-12-19)
- A countdown until your stream starts, for the player's “Starting soon…”: the time, a text above it, and “Starting now!”
  at the end. It's empty when nothing is counting. It's a source of its own, with its own link. Off until you turn it on:
  Settings › Plugins › OBS overlay › Countdown.
- Change its texts, side, background and bar there, or write your own CSS for it on the Styling page. That's kept apart
  from the styling of the song.
- Needs Music Player 1.19.15.

**1.1.0** (2026-12-15)
- Its settings are in Settings › Plugins › OBS overlay, instead of a window of its own.

**1.0.0** (2026-12-12)
- The link for OBS works whether OBS or the player is opened first. - 1.0.0
- Fixed: after restarting the player, OBS could keep showing the old song. - 1.0.0
- An example request in the preview, for styling. - 0.5.0
- Fixed: the preview showed a requester when nobody had requested the song. - 0.4.1
- The profile picture of who requested the song. - 0.4.0
- Shows who requested the song on Twitch. - 0.3.0
- Your own styling with CSS or SCSS. - 0.2.0
- The song that's playing as a wide bar, a card or only text, with colours from the cover. - 0.1.0

### Twitch
**1.15.0** (2026-12-27)
- For /request of the plugin Discord bot 1.0.0: a request from Discord, with the rules of !sr, except who may (the bot decides) and
  the limits, which are those of the person's roles on Discord (songs in Up next at once, minutes between, longest song).
  No Twitch picture is looked up for them.
- For the buttons under /request on Discord: the other songs that fit (discord_choices) and taking one request back out of Up next
  (discord_take_back). On Discord the “Not that one? !sr 2 …” text isn't added any more; in Twitch chat it stays as it was.
- For the live message of Stream helper 1.19.0: how many watch now (channel.live_now()) and the saved video of a stream
  (channel.vod()). Neither needs a new permission.

**1.14.0** (2026-12-26)
- For the goals of Stream helper 1.17.0: a sub that ends and isn't renewed (a new alert, "sub_end"; the permission to see subs is
  enough), and how many follow you and your subs and sub points as Twitch counts them (channel.followers() and channel.subs()).
- For the patch notes of Stream helper 1.18.0: the channel's own emotes, for subs (with their tier), followers and Bits
  (channel.emotes(); no permission needed).

**1.13.0** (2026-12-26)
- For the Song requests dock of OBS overlay 1.13.0 (needs Music Player 1.27.0): whether requests are open (and open or close them),
  the song that plays for a viewer, and the requests that wait, in the order of Up next, with who asked and how (!sr, points or
  Bits). ▶ plays one now, ✕ takes it out, ⛔ blocks the song, or the viewer (and takes out their songs).
- Who got gifted subs, for the gift alerts of Stream helper 1.16.0: a sub given to one viewer they picked, one at random, or
  the names of all who got a bundle (from the notices in chat, waited for 2½ to 6 seconds; without them the alert comes as
  before). Also the giver's total of gifted subs. No new permission needed.

**1.12.0** (2026-12-25)
- Hype trains, for Stream helper 1.14.0: when one begins, goes on and ends (with the top helpers, the time left and your channel's
  all-time high). Twitch asks for one more permission (“seeing hype trains”) when it's turned on.
- The pictures of rewards (their own or Twitch's standard one, and the colour), for Stream helper 1.14.0 and Sound effects 1.5.3,
  with the page on Twitch where you change them (Twitch doesn't let a program send a picture).
- Clips of a channel (yours or another's: the most viewed, from the last days, or featured), and the game another channel
  played last, for the clips of Stream helper 1.14.0. No new permission needed.
- What mods do in your chat (bans, timeouts, deleted messages, warnings, chat modes, VIPs and mods, blocked words, unban
  requests: with who did it), for the moderator log of Stream helper 1.14.0. Twitch asks for one more permission (“seeing what
  your mods do”) when it's turned on.

**1.11.1** (2026-12-25)
- The login and the Client secret are named as something to fill in again after restoring a backup on another computer (they're
  never in a backup).

**1.11.0** (2026-12-24)
- For the schedule of Stream helper 1.8.0: reading your stream schedule, and adding, changing, skipping and removing streams and a
  vacation in it (Twitch asks for permission the first time you change it).

**1.10.3** (2026-12-24)
- !skip can't skip the song Stream helper plays for raiders while it is held for them.
- !sr takes a link to a song on SoundCloud too (needs the YouTube plugin 1.4.0): “Links to YouTube, Spotify and SoundCloud”.
- For the Stream Deck plugin of Stream helper 1.6.0: a stream marker, and running an ad (Twitch asks for permission the first time).

**1.10.2** (2026-12-24)
- Another plugin can say something as a reply to a message (Stream helper's welcome for a first-time chatter).

**1.10.1** (2026-12-24)
- Fixed: turning Stream helper off while our pages were among its pages stopped this plugin with an error.

**1.10.0** (2026-12-23)
- While Stream helper (1.3.0 or newer) is on, our pages are among its pages: Connection under its Settings, and Requests, History,
  Request rules, Who can request, Blocked, Questions and Messages under its Songs. Here there's one page that leads there.
  Turn Stream helper off and all pages are back here, with the same settings.
- Each command of Stream helper can choose for itself if its answers are seen in the other chats of a shared chat, and if
  viewers there can use it.

**1.9.0** (2026-12-23)
- During a shared chat, answers can go to every chat of it (a setting; still off at first: then they stay in your own chat), and
  viewers of the other channels can use the commands (another setting, off at first). They're ordinary viewers here: their mods
  aren't mods in your chat, and moderation never looks at their messages.
- Other plugins can ask when the next ad comes, and snooze it (Twitch asks you to allow that the next time you log in).
- Other plugins can turn “Tell chat when a new song starts” on and off, such as !nowplaying of Stream helper.

**1.8.1** (2026-12-21)
- Other plugins can choose how long a clip is, from 5 to 60 seconds.
- A reply in chat no longer starts with the @name of who it answers, so “@name !show” is the command !show. Other plugins also get
  the message it answers.

**1.8.0** (2026-12-21)
- Other plugins can moderate your chat through this one, such as Stream helper 1.0.0: AutoMod's held messages, timeouts, warnings,
  the modes of your chat and Shield. Nothing happens until you allow it once, and never in the other channels of a shared chat.
- Other plugins can show your chat: the colours and badges of names, for how many months somebody is a sub, emotes, and what was deleted. Stream helper uses this.
- Other plugins hear if a sub is with Prime.
- Polls and predictions, for other plugins: start and end them, and hear about them, also about one that was started on Twitch itself or that
  was busy before the player was open. Twitch asks you to allow this once. They're only for Affiliates and Partners.
- Other plugins can hear about follows, subs, gifted subs, raids, Bits and reached goals, give a shoutout, and ask whether
  AutoMod lets a name through. Twitch asks you to allow this once, only for what's used. Stream helper uses it for its alerts.
- Power-ups with Bits, for other plugins: Sound effects 1.1.0 uses this for viewers who play a sound with Bits. They're Twitch's
  Custom Power-ups, which not every channel has. Twitch has to allow this once, and the plugin only asks if you use them.
- Power-ups are paused when the player closes or the plugin turns off, as Bits can't be given back.
- Request a song with Bits, on the new page Power-ups (Bits): it goes to the front of Up next. If the song can't be found or
  isn't allowed, the viewer's next !sr goes to the front instead. It's paused while requests are closed. Off until you tick it.
- When Twitch has to allow something new, click “Allow…” and say yes in your browser. You don't need your keys again, and your chat
  stays connected meanwhile. The Connection page shows everything that's still needed, and asks for it all at once.
- If Twitch's AutoMod doesn't accept the description of a reward, the reward is made without one, and the page says so. It also
  says when it was the name.
- Other plugins can hear what's said in chat, know which game you stream and since when, and look up another channel. The new
  plugin Stream helper uses this for its commands and timers.
- Other plugins can make clips, change the title and game, and see since when somebody follows. Twitch asks you to allow this once, only
  if a plugin needs it.
- With Stream helper, all commands and rewards, and their texts, are in its lists, so the pages Commands, Channel points and
  Power-ups (Bits) are hidden here. Messages then only has the texts for “Tell chat when a new song starts”. Turn Stream helper off,
  and everything is back here.

**1.7.1** (2026-12-20)
- Messages: the {words} you can use are a list now, each with what it is, instead of all after each other. Type { in a text,
  and the list opens there too.

**1.7.0** (2026-12-20)
- Other plugins can have rewards for channel points and commands in chat. Sound effects uses this for your sounds; you
  only log in once, here.
- Fixed: a change to a reward that you made without a connection could be undone by what was still on Twitch. One reward
  that Twitch refuses, such as a name that's used already, no longer stops the others.

**1.6.0** (2026-12-21)
- Who requested the songs that are waiting shows in the queue of the OBS overlay 1.4.0. The name of a viewer you
  blocked is never shown.
- Two more words for your messages: {points} is what your channel points are called, which you type on the Channel
  points page, and {reward} is the name of your reward. The standard messages about points use your name for them too.
- Channel points: change the text that viewers read with a reward, and give it a cooldown, which Twitch takes care of.
  What you change on Twitch itself is taken over.

**1.5.0** (2026-12-19)
- The likes of the song that's playing show in the player, and in OBS with the OBS overlay 1.3.0. The name of a
  viewer you blocked is never shown. Needs Music Player 1.19.16 for that.

**1.4.1** (2026-12-19)
- `!when` counts the time until your stream starts, while the player's “Starting soon…” is on: requests wait for that.

**1.4.0** (2026-12-15)
- `!like`: a viewer likes the song that's playing, once for each song, and chat hears how many likes it
  has. It isn't your own Favourites: chat can't change those. The command and its texts can be changed on
  the Commands and Messages pages.
- A smart playlist rule “Liked on Twitch”, for the songs chat liked. Likes follow renamed files.

**1.3.2** (2026-12-15)
- Requests and the Request history follow songs whose file was renamed (player 1.19.12).

**1.3.1** (2026-12-15)
- Smart playlists (player 1.19.1) can have the rule “Requested on Twitch”: songs that are in the Request
  history.
- Shared chat: Twitch shows the player's answers in every channel of a shared chat. Fill in the Client secret
  of your app (Connection › SHARED CHAT) and log in again, and during a shared chat the answers and
  announcements stay in your own chat. The page shows when you're in a shared chat, and with whom.
- If that doesn't work during a shared chat, the player stays quiet rather than answering in every channel,
  and tells you why. Outside of a shared chat, nothing changes.

**1.3.0** (2026-12-15)
- Its pages are in Settings › Plugins › Twitch. Twitch in the sidebar opens them there.
- `!sr random` picks a random song: `!sr random kirby` one of a game, an album or an artist, and `!sr random`
  alone one of the songs chat requested before (or of a playlist you choose on the page Request rules).
- Song requests can open by themselves when your stream starts, and close when it ends: tick it on the page
  Requests.

**1.2.1** (2026-12-15)
- A list of everything that was requested, on the new Request history page: who asked, when, and whether it
  was played, skipped or taken out. Search in it, and put songs, or a whole day, in Up next or in a playlist.
  It starts with this version, keeps the last 3000 requests, and is only on your own computer.
- “Skip and block” in the Song requests block, next to “Skip this song”: it skips the request that's
  playing, and nobody can request that song again. It's on the Blocked page, to allow it again.
- Block a viewer: right-click one of their songs on the Requests or Request history page, or in the Song
  requests block. They're told that they can't request songs, and points they used are given back.
  The page Blocked songs is now called Blocked, and has the viewers too.
- New commands: `!last` tells which song played before this one, and `!when` tells viewers when their own
  song plays. With `!requests on` and `!requests off`, you and your mods open and close song requests from
  chat. Turn them off or give them another name on the Commands page.
- The channel points rewards are paused while the player is closed, instead of hidden, and the song reward
  also while requests are closed. Viewers still see them but can't use them, and Twitch doesn't show them
  as new every time.

**1.2.0** (2026-12-14)
- Change everything that's said in chat, on the new Messages page. Words like `{song}` and `{user}` are
  filled in, and an example shows what it looks like. An empty text isn't sent.
- A message can have more than one text: press Enter and type another. One of them is picked at random, or
  they're all sent after each other.
- Choose how messages are sent: as a reply, as a normal message, with @name in front, as an
  announcement in a colour, or not at all. For everything at once, or for one message. Announcements
  need a new login, and the account that answers has to be the streamer or a moderator. The player checks
  that in the background and shows it on the page; until then they're sent as normal messages.
- “Send a test” on that page says an example in your real chat, without a request.
- Blocked songs: right-click a song, album or artist and choose “Not for song requests”, and viewers can't
  request it anymore, also not with a link or with channel points. They're together on a new page, where
  you can also block an artist that isn't in your library. Needs Music Player 1.18.1.
- Songs that were downloaded for a request and then skipped can be deleted again, or deleted and blocked.
  Choose that on the Request rules page, and how soon it has to be skipped, such as within a minute. They
  go to the Recycle Bin. Songs you had already, favourites and songs in a playlist always stay.
  One that's taken out of the queue before it played is deleted too.
- Who can request: a new page to choose who can use `!sr`, and who can request a song with channel points:
  everyone, subscribers, VIPs or only mods. Subscribers and VIPs can have more songs waiting than others.
- A song that was played can't be requested again for a while, from 15 minutes to 8 hours. Choose that on
  the Request rules page.
- If a song from a link can't be downloaded, chat hears that it isn't in the queue, and why.
- Fixed: a request with channel points that started with `!sr` counted twice.
- Fixed: the explanations didn't fit in the smallest window.
- `!sr` also finds songs by the name of the game or album, such as `!sr mario kart rainbow road`.

**1.1.0** (2026-12-14)
- A block for your own layout: the requests that are waiting with who asked for them, ✕ to remove one,
  and “Skip this song”. A long list scrolls. Needs Music Player 1.18.0.
- Viewers can also just ask which song is playing, such as “what song is this?” or “what is he
  playing?”. They get the same answer as with !song, while a song is playing. On the new Questions page
  you can try a message, add your own questions, remove some, or turn it off.
- If more songs fit a request, it picks the best one instead of only asking: one of your favourites,
  or else what you play the most. The answer names the others, and the viewer can choose one of those
  by its number, such as `!sr 2`. You can also let it ask first, on the Request rules page.
- `!sr` also takes links to a song on YouTube or Spotify. If you have the song, it goes in Up next right
  away. Otherwise the YouTube plugin downloads it first. Choose on the Request rules page whether
  that's only for music, for any video, or off, and whether chat is told that a song is being
  downloaded.
- A page Request rules in the window, with the settings for requests and skipping.
- Fixed: a song requested with channel points could get the name of someone who asked for it before,
  if you had taken that request out of Up next.

**1.0.3** (2026-12-13)
- Requested songs have the Twitch logo in Up next. Point at it to see who requested the song, and
  whether it was with channel points.

**1.0.2** (2026-12-12)
- Looks up the profile pictures of viewers who request songs, for the OBS overlay. - 1.0.2
- Tells other plugins who requested the song that's playing. - 1.0.1
- The commands `!song`, `!sr`, `!queue`, `!wrongsong` and `!skip` - 1.0.0
- Requesting and skipping with channel points, with automatic refunds - 1.0.0
- A chat message for each new song - 1.0.0

### YouTube downloader
Since 1.3.1 (2026-12-20) it doesn't come with the player any more, and has a changelog of its own:
https://github.com/Zerdardian/Music-App-Youtube

**1.3.0** (2026-12-15)
- Follow a playlist: tick “Follow this playlist” under a YouTube playlist on the Find page. Songs that are
  added to it later download by themselves, also into the player's playlist. Followed playlists are
  checked every 6 hours while the player runs, and are on the new Followed page, with Check now and
  Stop following. A song you have already is taken from your library; a song that's taken off the
  playlist on YouTube stays in yours.
- Cut out parts that aren't the song: Settings › Plugins › YouTube. With SponsorBlock (parts that other
  people marked), talking, intros, outros and sponsors are cut out of music videos. Off until you turn
  it on; Downloads says how much was cut out.
- Right-click an album › “Find the rest on YouTube…”: the album on YouTube Music, with only the songs you
  don't have yet ticked. They get the album's name and artist, so they join it, and go into the same
  folder.
- Right-click a song › “Find on YouTube…”: a search for its artist and title.
- Listen first: ▶ Listen next to a song on the Find page plays 30 seconds of it (from 1:00, earlier in a
  short song) without downloading it. Your music pauses meanwhile. ■ Stop, Esc or closing the panel
  stops it.
- Needs Music Player 1.19.14.

**1.2.0** (2026-12-15)
- Its settings, such as the folder for downloads and updating yt-dlp, are in Settings › Plugins ›
  YouTube.
- Find and Downloads are a tool in the player's Tools panel now, instead of a window of their own.

**1.1.2** (2026-12-15)
- Songs that viewers request go before the rest of the list, so they don't wait for a big playlist.
- Fixed: if a viewer took back a request for a song you were downloading yourself, your download stopped
  too.

**1.1.1** (2026-12-14)
- The Twitch plugin can say in your own words why a requested link doesn't work.

**1.1.0** (2026-12-14)
- A block for your own layout: every download with a bar, how many are done, and “Try again” when one
  failed. A long list scrolls. Needs Music Player 1.18.0.
- Downloads songs that viewers request with a link to YouTube or Spotify, together with the Twitch
  plugin.

**1.0.0** (2026-12-12)
- Searches YouTube Music and YouTube, and downloads songs, albums and playlists as MP3 with details
  and cover.
- Recognises songs you already have.

### Artist info
**1.0.1** (2026-12-25)
- Its window only makes the window it's opened from wait, not every window of the player.

**1.0.0** (2026-12-15)
- Looks up pictures of an artist at Deezer and Wikipedia, and a text about them at Last.fm (with a
  Last.fm key of your own), from “Look up online…” in the player's Artist info window.
- The tool “Artists without info” goes through the artists without a picture or text, the most songs
  first.

### Missing covers
**1.1.0** (2026-12-15)
- It's a tool in the player's Tools panel now, instead of a window of its own.

**1.0.0** (2026-12-13)
- Finds covers online for the albums that have none, and saves the one you choose in the songs or in
  their folder. Songs with a picture keep it, and what was just saved can be undone.
- Leaves songs from Steam alone.

### Example
**1.2.0** (2026-12-15)
- Shows how to put a page in Settings.

**1.1.0** (2026-12-13)
- A clock to put in the player's window, with the songs you played.

**1.0.0** (2026-12-12)
- A small plugin to start from.

## Stream Deck plugin

### 1.11.0 (2026-12-30)
- New keys: Stop (shows “Stopped” when nothing is loaded), Endless Loop (∞ on or off; green while on, “Game” while Music for
  a game loops, “Loop 2” and so on while a song loops) and Mini Player (shows the mini player for a few seconds, set on the
  key from 2 to 60; it stays while the mouse is on it; press again to hide it). Needs player 1.30.0. - 1.11.0

### 1.10.2 (2026-12-28)
- The time on the Now Playing Dial and key no longer lags behind. The Stream Deck app keeps the plugin in a hidden page, where
  timers run at most once a second, so the time came about a second late and sometimes jumped two. Now the dial counts along
  from the player's last answer and redraws the moment the second changes, with a timer in a worker that isn't slowed down
  (a normal timer where a worker can't start). The player is still asked twice a second for pauses, seeks and skips. - 1.10.2

### 1.10.1 (2026-12-27)
- Fixed: the Now Playing Dial, the Volume Dial and the keys waited for a new album cover before drawing anything, without a
  time limit. They showed the old song after a skip, the progress froze and jumped, they only caught up when the dial was
  touched, and a cover that never came stopped every update for good. Now the new song shows at once, its cover follows
  (a cover that doesn't come in 2.5 s is tried again), and a check that hangs never holds up the next one. Needs player
  1.29.1 for the right cover while skipping fast. - 1.10.1

### 1.10 (2026-12-23)
- Reshuffle: a key that lets other songs of the list come next in shuffle. Up next (queued and requested songs) stays as it is.
  Dimmed while shuffle is off. Needs player 1.22.0. - 1.10

### 1.9 (2026-12-24)
- Only music: the keys Break, Sound Effect, Stop Sounds, Shield, Plugin Action, Skip What Is Read and Pause Everything are
  gone, and the Volume Dial is for the music only. They move to Stream Deck plugins of their own (Stream helper 1.6.0 has
  the stream keys, Break included; Sound effects 1.2.0 the sound keys and the volume dial). Keys of these kinds that are still on
  your Stream Deck stop working. - 1.9

### 1.8.1 (2026-12-24)
- Fixed: the settings of Plugin Action said “No plugin offers actions now” while Stream helper was on. - 1.8.1

### 1.8 (2026-12-23)
- Plugin Action: a key that does something a plugin offers. Stream helper offers your commands (such as !clip, as if you typed it
  in chat), Skip what is read, Stop all reading, Pause everything, Snooze the next ad and Shield. Needs Stream helper 1.2.0. - 1.8
- Skip What Is Read: skips the message that Stream helper reads aloud. It lights up while something is read, with how many wait. - 1.8
- Pause Everything: pauses Stream helper's commands, timers and rewards, and starts them again. Red while paused. - 1.8

### 1.7 (2026-12-21)
- Shield: a key that closes your Twitch chat when a raid goes wrong, and opens it again. It's red while it's on. Needs the
  plugin Stream helper 1.0.0. - 1.7

### 1.6 (2026-12-20)
- Sound Effect: a key that plays one of your sounds, or a random one of a group. It shows the name with the colour of its
  group, and lights up while it plays. Stop Sounds stops them all. Needs Music Player 1.20.0 and the plugin Sound
  effects. - 1.6
- The Volume Dial can be for the sound effects instead of the music; pressing it stops them. - 1.6

### 1.5 (2026-12-19)
- A key for a break: press it to start one, and again when you're back. It shows the time that's left. Choose how
  long in the key's settings, or leave it as in the player. Needs Music Player 1.19.16. - 1.5

### 1.4 (2026-12-15)
- Keys set to one of your own smart playlists show its name with a ✦, and the dial shows the ✦ too.
  Needs Music Player 1.19.11. - 1.4

### 1.3 (2026-12-13)
- The plugin is one file now (`com.musicplayer.remote.streamDeckPlugin`): double-click it to install
  it.

### 1.2 (2026-12-12)
- New actions: Next Album, Sleep Timer and Playlist Dial. - 1.2
- New action: Favourite. - 1.1
- The playlist keys can also play Favourites and the smart lists. - 1.1

### 1.0 (2026-12-11)
- Keys and dials to control the player, with the cover and song info.
