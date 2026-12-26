# Music Player plugins

A plugin adds a feature to Music Player without changing the app itself. Each plugin is a
folder in this `plugins` folder. Turn plugins on and off in **Settings › Plugins**. Your own and
downloaded plugins are in the **Downloaded** tab there. New plugins start switched off.

Did you download a plugin as a zip file? Press **Add a plugin…** in that tab, or drop the file on it. A newer
version of a plugin you have goes the same way: its settings stay, and the old version goes to the Recycle Bin.
(You can also put a plugin's folder in this folder yourself. The player sees it when you open that tab.)

**A plugin can do anything you can do on your PC.** So the player asks you first when you turn on
one that doesn't come with it, and asks again when one of its files has changed. The player can't
check if a plugin is safe: only turn it on if you trust where you got it.

If a plugin breaks the player: close the player, and hold **Shift** while it starts, until its window
is there. That time no plugin runs, so you can turn it off in Settings › Plugins.

## What a plugin folder contains

```
plugins/
  my-plugin/
    plugin.json     what the plugin is
    plugin.py       its code: activate(api), and optionally deactivate(api)
    ...             any other files it needs (import them with: from . import helpers)
```

`plugin.json`:

```json
{
  "id": "my-plugin",
  "name": "My plugin",
  "version": "1.0.0",
  "description": "One short sentence, shown in Settings › Plugins.",
  "author": "You",
  "min_app_version": "1.1.0",
  "requires": ["yt_dlp"],
  "repository": "https://github.com/You/My-plugin"
}
```

- `id`: lowercase letters, digits, `-` and `_`. It must be different from every other plugin's id.
- `min_app_version`, `requires` and `repository` are optional. `requires` lists Python modules by their import
  name. If one is missing, Settings shows the `pip install` command for it, and the plugin
  can't be turned on until it's installed.
- `repository`: the plugin's public page on GitHub. The player looks there for new versions, see below.
- Don't save anything in the plugin's own folder: the player then sees it as changed, and asks the
  user again at the next start. Use `api.load_settings` and `api.save_settings`.

To share your plugin, make a zip file of its folder: that's what **Add a plugin…** takes (a zip file that GitHub
makes of your project works too). Use one plugin per zip file, and a higher `version` each time.

**Updates** (app 1.20.0 or newer): with a `repository` in `plugin.json`, the player reads the `plugin.json` on the main branch
there, at the top or in a folder with the plugin's id. When that has a higher `version`, the user gets a button to update to what's
on the main branch. So raise `version` only when it's ready to use. What's new comes from `CHANGELOG.md` at the top, if it's there:
start each version with a heading or bold text, such as `## 1.2.0` or `**1.2.0** (2026-12-20)`. Users can let a plugin update by
itself. That waits for their yes after all if the new version names another `repository`, or needs modules they don't have.

`plugin.py`:

```python
def activate(api):
    api.add_sidebar_item("My plugin", lambda: api.flash("Hello!"))

def deactivate(api):      # optional
    pass
```

## The `api` object

| What | Use |
|---|---|
| `api.add_sidebar_item(label, callback)` | Adds an item under **PLUGINS** in the sidebar. `callback()` runs on click. For settings, use `add_settings` instead. |
| `api.add_settings(pages, build, sidebar=False)` | Pages of the plugin in **Settings**, under Plugins, see [below](#pages-in-settings) (app 1.18.3 or newer). |
| `api.open_settings(index=0)` | Opens Settings on one of those pages (app 1.18.3 or newer). |
| `api.hide_pages(pages=())` | Doesn't show these pages of yours (their numbers, from 0), for when another plugin has what's on them; `()` shows them all again (app 1.21.1 or newer). |
| `api.add_tool(name, build)` | A tool of the plugin in the **Tools** panel, see [below](#tools) (app 1.18.3 or newer). With `key="…"` a plugin can have more of them (app 1.21.1 or newer). |
| `api.add_rule_field(label, test)` | Something the rules of smart playlists can look at, under OTHER LISTS: `test(path)` answers yes or no for a song, and has to be quick. While the plugin is off, the answer is no (app 1.19.1 or newer). |
| `api.add_artist_lookup(lookup)` | “Look up online…” in the window where the user edits an artist's info: `lookup(name, parent, use)` shows your own window over `parent` and returns it; call `use(picture=..., about=..., about_from=...)` with what the user picked (a PIL picture and/or a text). It's put in the edit window and saved when the user presses Save (app 1.19.13 or newer). |
| `api.open_tool()` | Opens the Tools panel on that tool. `api.tool()` is its host, or `None` (app 1.18.3 or newer). Both take the key, if it has one. |
| `api.add_song_menu_item(label, callback, when=None, albums=False)` | Adds an item when you right-click songs. `callback(paths)` gets the selected songs. `when(paths)` decides if the item is there for these songs, and `albums=True` also puts it in the menu of an album (both app 1.17.0 or newer). `albums="only"` puts it only in the menu of an album (app 1.19.14 or newer). |
| `api.add_song_menu(label, build)` | A menu inside the menu when you right-click songs, an album or an artist. `build(paths, kind, name)` returns what's in it: a list of `(text, ticked, callback)`, or an empty list for no menu. `kind` is `"songs"`, `"album"` or `"artist"`, and `name` is what that album or artist is called (app 1.18.1 or newer). |
| `api.add_block(id, title, build, place="side", height=120)` | A block in the main window itself, see [below](#blocks-in-the-main-window) (app 1.16.0 or newer). |
| `api.fonts()` | The names of the main window's fonts, for blocks: `normal`, `bold`, `small`, `tiny` and `large` (app 1.16.0 or newer). |
| `api.field_menu(box, words, changed)` | For a text with `{words}` that are filled in: a list of them opens when the user types `{` in this `tk.Text` or `tk.Entry`. `words` is `[(name, what it is)]`, or a function that returns that. `changed()` is called after the list put a word in (app 1.21.1 or newer). |
| `api.field_list(parent, words, target, columns, changed)` | The same words as a list on your page (pack or grid its `frame`; `set(words)` shows other ones). A click puts the word in the box that `target()` returns (app 1.21.1 or newer). |
| `api.open_window(title, size="640x480")` | Opens a window in the app's colours, closed automatically when the plugin is turned off. |
| `api.colors()` | The current theme's colours: `BG`, `PANEL`, `FG`, `MUTED`, `TRACK_BG`, `ACCENT`, … |
| `api.flash(text)` / `api.notify(title, text)` | Shows a short message in the sidebar, or a Windows notification. |
| `api.root` | The main Tk window, for dialogs. |
| `api.music_folders()` / `api.library()` | Returns the music folders, or every song's path. |
| `api.songs()` | Every song with its path, title, artist, album, album_artist (app 1.18.1 or newer) and length (app 1.2.3 or newer). |
| `api.artist_names(text)` | The separate artists in a song's artist: `"A, B feat. C"` is A, B and C (app 1.18.1 or newer). |
| `api.is_favourite(path)` / `api.plays(path)` | Whether a song is one of the user's favourites, and how often it was played. Also fine in `run_in_background` (app 1.18.0 or newer). |
| `api.artists()` | The names of all artists in the library (app 1.2.1 or newer). |
| `api.artist_list()` | Every artist with what's known about them: `[{"name", "key", "songs", "albums", "picture", "about"}]`; picture and about say whether they have one (app 1.19.13 or newer). |
| `api.artist_info(key)` | What the user gave an artist (key from `artist_list`, or a name): `{"name", "about", "about_from", "picture"}` (picture: a path, or "") (app 1.19.13 or newer). |
| `api.set_artist_info(key, picture=None, about=None, about_from="")` | Give an artist a picture (a PIL picture) and/or a text; the rest stays. Kept in the player's data, never in the music files. Returns True if it was saved (app 1.19.13 or newer). |
| `api.playlists()` | The names of the playlists (app 1.2.4 or newer). |
| `api.get_playlist(name)` / `api.save_playlist(name, paths)` | A playlist's song paths (`None`: no such playlist), or make or change one (app 1.2.2 or newer). |
| `api.add_songs(paths)` | Adds music files to the library, for example ones the plugin just downloaded. |
| `api.recycle_songs(paths)` | Moves the files of these songs to the Recycle Bin and takes them out of the library. Returns the paths that are gone; the song that's playing stays. Be careful with it (app 1.18.1 or newer). |
| `api.current_song()` / `api.play(path)` | Returns the song that's playing (a dict, also with `playing` and `position`, or `None`), or plays a song from the library. |
| `api.starting_soon` | While the music until the stream starts is on (“Starting soon…” in the menu of the moon): `{"left": seconds, "end": when, "began": when it was started}` (both `time.time()`); `left` is 0 for a second when the stream starts. Otherwise `None` (app 1.19.15 or newer). |
| `api.add_soon_choice(title, choices, now, note, chosen)` | A choice of your plugin in the window of “Starting soon…”. `choices`: `{value: text}`; `now()`: the value that's chosen when it opens; `note(value)`: `(a text under it, can the choice be used)`, asked every second; `chosen(value, how)`: called with `"start"` after the music for it started, `"change"` after the running one was changed, and `"keep"` when the window was closed after choosing something else (only for the next time) (app 1.19.17 or newer). |
| `api.on_break` | During a break (“Break…” in the menu of the moon): `{"left", "end", "began", "text", "music"}`, the text being the one for the viewers, and `music` whether it has its own list (app 1.19.17 or newer). `left` stays 0 until the user is back. Otherwise `None` (app 1.19.16 or newer). |
| `api.start_break(minutes=None)` / `api.end_break()` | Starts a break with the text and music that the user chose in “Break…”, for this many minutes (`None`: as chosen there), and ends it. `start_break` returns `False` if it can't now: a break is on already, or “Starting soon…” is (app 1.21.1 or newer). |
| `api.song_note(path, text="", short="")` | A few words about a song, shown in the player while it plays, such as “♥ 3 likes from chat”; `short` is for a small player. `""` takes it away (app 1.19.16 or newer). |
| `api.list_menu(win, use, menu=None)` / `api.list_name(id)` | A menu with every list in the player, over your window; `use(id)` gets the chosen one. That id can be kept in your settings. `list_name` is what it's called, or `None` if it's gone (app 1.19.16 or newer). |
| `api.choose_song(win, title)` | Asks the user for a song of the library: its path, or `None` (app 1.19.16 or newer). |
| `api.play_list(id)` / `api.playing_list` | Plays a list, after fading out the song that plays; and the id of the one that plays now (app 1.19.16 or newer). |
| `api.place()` / `api.go_back(place)` | Remembers where the music is, and goes on there later, at the same spot of the song (app 1.19.16 or newer). |
| `api.pause()` / `api.resume()` | Pauses the music (`False` if it didn't play), or goes on (app 1.19.16 or newer). |
| `api.volume` / `api.set_volume(percent)` | How loud the user has the music, 0 to 100, and changing that (app 1.21.1 or newer). |
| `api.play_sound(path, volume=50)` | A very short sound file (at most 5 seconds of it) over the music, on the same output, such as a ding (app 1.21.1 or newer). |
| `api.set_level(part, seconds=2)` | Makes the music softer, on top of the user's own volume: 0.4 is 40% of it, 1 is normal again. It goes back when the plugin is turned off, and adds up when more plugins do this (app 1.19.16 or newer). |
| `api.output` | The name of the output the music plays on, or `None` for the standard one of Windows (app 1.20.0 or newer). |
| `api.last_song(path=None, fade=8, done=None)` / `api.fade_out(seconds=3, done=None)` | Stops the music after one last song (`None`: the one that plays), or fades it out now. `done()` is only called when it stopped because of this, not when the user stops it or plays something else. `api.keep_playing()` calls it off, and `api.stops_after` is the last song or `None` (app 1.19.16 or newer). |
| `api.count_down(title, text, button, seconds, done, stopped=None)` / `api.stop_count()` | A small panel over the player that counts down before `done()`; its button stops it (app 1.19.16 or newer). |
| `api.listen(path, ended=None, seconds=30)` / `api.stop_listening()` | Plays a short sound file, such as a piece of a song to listen to before downloading it, on the player's output and at its volume, at most `seconds` long. The music pauses meanwhile and goes on after. `ended()` is called when it's over: played to the end, stopped, or the user pressed Play. Returns `False` if the file can't be played. One at a time (app 1.19.14 or newer). |
| `api.song(path)` / `api.next_song()` | One song from the library (a dict, or `None`), or skips to the next song (app 1.2.9 or newer). |
| `api.cover(path, size)` / `api.cover_color(image)` | A song's cover as a PIL image (or `None`), and a clear colour from it. Use these in `run_in_background` (app 1.2.10 or newer). |
| `api.albums()` / `api.loading` | Every album with its artist, songs and whether it has a cover; and if the player is still reading the library, so the list isn't complete yet (app 1.17.0 or newer). |
| `api.has_cover(path)` | Whether the album of a song has a cover (app 1.17.0 or newer). |
| `api.save_cover(paths, picture, progress, done)` | Puts a PIL image in songs that have no cover, a few at a time; `None` takes it out again. After putting a `cover.jpg` in a folder yourself: `api.folder_cover_changed(folder)` (app 1.17.0 or newer). |
| `api.up_next()` / `api.add_to_up_next(paths, at=None)` / `api.remove_from_up_next(paths)` | The songs waiting in Up next; adding some (at the end, or at place `at`); taking some out (app 1.2.8 or newer). |
| `api.play_up_next(path)` | Plays a song that waits in Up next now (it goes first, then Next); False if it isn't there (app 1.27.0 or newer). |
| `api.coming_up(count=5)` | What plays next, in order: every song in Up next, then from the list that's playing until there are `count`. Dicts as in `api.song`, with `"queued"`: whether it's from Up next (app 1.19.17 or newer). |
| `api.mark_requested({path: name}, logo=None)` | Shows which songs in Up next were requested, in an extra column: the logo (a square PIL image), with who requested it when the mouse is on it. Without a logo, the name is in the column. Replaces what the plugin showed before (app 1.6.1 or newer). |
| `api.on(event, callback)` | Events: `"song_started"` (`callback(song)`), `"song_skipped"` (`callback(song)`: the user went to the next song, and `song["heard"]` is after how many seconds; app 1.18.1 or newer), `"library_changed"`, `"songs_moved"` (`callback(moved)`: files got another name, `{old path: new path}`; keep what you saved about them under the new path; app 1.19.12 or newer), `"output_changing"` (right before the player closes its output and opens it again: that stops all of SDL's sound, so let go of your own output until `pygame.mixer.get_init()` gives something again; app 1.20.0 or newer), `"loop_changed"` (`callback(info)`: the endless loop went on or off, with what `api.loop_info()` gives; app 1.28.0 or newer), `"app_closing"`. |
| `api.measure_music(on)` / `api.music_levels()` / `api.loop_info()` | Has the player measure the music it plays (turning it on can open the output again for a moment; `False` if this output can't); then `music_levels()` gives 48 numbers from 0 to 1, lowest notes first, or `None`. `loop_info()`: the endless loop of the song that plays, `{"on", "pass" (the how-manieth time through, from 1), "most" ("forever", "2" or "10m"), "wanted" (∞ is on)}`. App 1.28.0 or newer. |
| `api.share(name, value)` / `api.shared(plugin_id, name, default=None)` | Lets other plugins read a value, and reads one that another plugin shares (`default` if that plugin is off). The Twitch plugin shares `"request"`: `{"path", "user", "picture"}` (the picture: PNG bytes or `None`) of the requested song that's playing, or `None`; and `"likes"`: `{"path", "count", "user", "at"}` of the song that's playing (the newest like: who, and when); and `"requests"`, a function that gives `{"songs": {path: who requested it, or "" for a blocked viewer}, "command": how to request a song now, or ""}`. The YouTube plugin (a download, it doesn't come with the player) shares `"ask"`, a function that gets the song behind a link. The Twitch plugin (1.7.0) also shares `"extras"`: rewards for channel points, Power-ups with Bits (1.8.0) and commands in chat for your plugin, see `twitch/extras.py`. The OBS overlay (1.5.0) shares `"alerts"`: shows an alert on the stream, see `obs/alerts.py`; and (1.6.0) `"effects"`: does things in OBS, such as showing a source for a while, and puts them back, see `obs/effects.py`. [Sound effects](https://github.com/Zerdardian/Music-App-SoundEffects) uses these two (see its `channel.py` and `alert.py`), and shares `"player"` (1.1.0) itself: plays its sounds for your plugin, see its `shared.py`. A plugin can also manage every command in chat and every reward, as Stream helper does: see `manages` in `twitch/extras.py` (app 1.2.11 or newer). |
| `api.add_secret(file, name, open_it=None)` | A confidential file of your plugin in `data_dir`: a login, a webhook link or a key. Give it the ending `.dat`, `.bin` or `.key` and it's never put in a backup (Music Player 1.26.0 or newer; those endings are always left out). After restoring a backup on a computer that doesn't have the file, the player lists `name` as something to fill in again, with a button that calls `open_it()` (to open your page). |
| `api.add_remote(read=None, act=None, state=None)` | Lets the Stream Deck, or another program on this PC, use the plugin through the player's remote control. `read(params)` answers `GET /api/read/<id>`, such as what there is to choose from. `act(params)` answers `POST /api/plugin/<id>`, and does something. `state()` is put in the player's state, as `state.plugins.<id>`. They return a dict (`act`: with `"ok": False` and `"error"` if it didn't work), and have to be quick (app 1.20.0 or newer). |
| `api.run_in_background(work, done)` | Runs slow `work()` on its own thread, then `done(result, error)` on the app's thread. |
| `api.after(ms, callback)` | Runs `callback()` later, on the app's thread. |
| `api.load_settings(default)` / `api.save_settings(dict)` | Loads or saves the plugin's own settings, in `data/plugins/<id>/`. |
| `api.data_dir` / `api.plugin_dir` | Where the plugin can keep files, and where its code is. |
| `api.log(text)` | Writes a line to today's file in `data/logs/plugins/`. |

## Pages in Settings

Settings is a tree: under **Plugins** is every plugin that has pages there, and a plugin with more pages
opens like a folder. That's the place for what the user sets up once and then leaves alone. A tool
that's used all the time, such as a search, is better in the [Tools panel](#tools).

```python
from tkinter import ttk

def activate(api):
    api.add_settings(["Messages", "Rules"], lambda host: Pages(api, host))

class Pages:
    def __init__(self, api, host):
        ttk.Label(host.frames[0], text="What to say").pack(anchor="w")
        ttk.Label(host.frames[1], text="Who can do what").pack(anchor="w")

    def shown(self, index):     # optional: that page is shown now
        pass

    def closed(self):           # optional: Settings was closed, so these pages are gone
        pass
```

- `build(host)` runs the first time Settings shows one of the pages, each time Settings is opened again.
  Put the contents in `host.frames`, one `ttk.Frame` for each page. Settings shows the title, and with
  one page that's the plugin's name.
- `host.win` is the Settings window (for dialogs and `after`), and `host.show(index)` goes to another
  of the pages.
- `sidebar=True` also puts an item with the plugin's name in the player's sidebar, which opens the pages.
  The user can turn that on or off on the pages themselves.

## Tools

The **Tools** button next to Settings opens a panel on top of the player's window, with a tab for each
tool. Nothing underneath moves, and a click outside the panel, Esc or ✕ closes it again. The button is
only there when a plugin has a tool. With many tools the row of tabs scrolls sideways; the tool itself
scrolls up and down where it needs to (a `ttk.Treeview` with a `ttk.Scrollbar`, for example).

```python
from tkinter import ttk

def activate(api):
    api.add_tool("Finder", lambda host: Finder(api, host))

class Finder:
    def __init__(self, api, host):
        self.host = host
        ttk.Label(host.frame, text="Look for something").pack(anchor="w")
        host.set_count(2)       # a number next to its name and on the Tools button; 0: none

    def shown(self):            # optional: it's on screen now
        pass

    def hidden(self):           # optional: the panel was closed, or another tool is shown
        pass

    def closed(self):           # optional: it's taken away, the plugin is turned off
        pass

    def drop_files(self, paths):    # optional: music files or folders from Explorer were dropped on it
        pass                        # (app 1.20.0 or newer; without it, they go to the library)
```

- The user can give each tool a window of its own, and put it back in the panel (app 1.20.0 or newer). The tool is
  moved as it is, so you don't have to do anything for that. `hidden` and `shown` are also called when that
  window is closed or minimised and when it's back.
- `build(host)` runs the first time the tool is shown. Put its contents in `host.frame`. It stays made
  while the panel is closed, so what the user typed or found is still there next time.
- The panel is narrower than a window: by default about two thirds of the player, and the user can
  drag its left edge. Let texts wrap, and give tables columns that can shrink.
- `host.show()` (or `api.open_tool()`) opens the panel on the tool, and `host.shown` tells if it's on
  screen now. `api.tool()` gives the host also before the tool is made, for `set_count`.
- Dialogs and windows of the tool don't close the panel when they're clicked.

## Blocks in the main window

A block shows something all the time: song requests, downloads, a clock. The user decides if it's
there and where, in **Settings › Layout › Edit layout**: below the playlists in the sidebar, below the
list of songs, or in a column next to it. So adding a block doesn't show anything yet.

```python
import tkinter as tk

def activate(api):
    api.add_block("now", "Now playing", lambda block: build(api, block), place="below", height=80)

def build(api, block):
    text = tk.Label(block.frame, bg=block.bg, fg=api.colors()["FG"], font=api.fonts()["normal"], anchor="w")
    text.pack(fill="x")
    show = lambda song: text.configure(text=f"{song['artist']} – {song['title']}" if song else "Nothing")
    show(api.current_song())
    block.on("song_started", show)
```

- `id`: like a plugin's id, and different for each of your blocks. Layouts remember it, so don't change it.
- `place` (`"sidebar"`, `"below"` or `"side"`) and `height` (60 to 400 pixels) are only how it starts.
  The user can move it and change its size. Blocks in the column share the height.
- `build(block)` runs each time the block appears: also when the user moves it, so make everything there.

| In a block | Use |
|---|---|
| `block.frame` | Put your widgets in here. The title above it is made by the player. |
| `block.place` | Where it is now, for example to show less in the sidebar. |
| `block.bg` | The colour behind your widgets. |
| `block.info(text)` | A short text at the right of the title, such as `"6 waiting"`. |
| `block.short(text, font, width)` | The text, ending with … if it doesn't fit in that many pixels. `font` is one of `api.fonts()` (app 1.18.0 or newer). |
| `block.scroll(changed)` | For a list that can be too long: makes a slim bar, and the mouse wheel works on the whole block. Keep what it returns, and each time you draw call its `fit(x, y, width, height, content, step)`: where the list is in `block.frame`, how high all rows are together, and how high one is. That returns the width left for the rows; `.offset` is how many pixels to move them up. `changed()` is called when it scrolled (app 1.18.0 or newer). |
| `block.on(event, callback)` / `block.after(ms, callback)` | Like `api.on` and `api.after`, but they stop when the block is gone. |
| `block.open` | `False` when the block is gone: check it in `done` of `api.run_in_background`. |

With ordinary `tk` widgets in colours from `api.colors()`, a block follows the theme by itself.

## Rules

- Only touch the window, `api.flash` and so on from the app's thread. In `work()`, just do
  the work, and update the window in `done`.
- If a plugin raises an error, it's stopped and the error goes to today's file in `data/logs/plugins/`.
  The app keeps running.
- When a plugin is turned off, its sidebar items, menu items, blocks, events and windows are removed
  automatically.

`example/` is a small working plugin that uses most of this, and a good place to start.
