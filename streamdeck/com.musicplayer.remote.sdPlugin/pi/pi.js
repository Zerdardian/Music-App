// Settings panel shown in the Stream Deck app when one of the plugin's keys or dials is selected.

const API = "http://127.0.0.1:8765/api/";
let ws = null, uuid = null, kind = "", settings = {};
let playlists = null, lists = null, outputs = null;  // lists from the app; null until loaded

const HELP = {
  playpause: "Plays or pauses the music. The key shows a pause sign while music plays.",
  next: "Skips to the next song. Songs in Up next go first.",
  previous: "Goes back a song, or restarts the song when it's more than 3 seconds in.",
  nowplaying: "Shows the album cover and title of the song that's playing.",
  shuffle: "Turns shuffle on or off. Green means on.",
  reshuffle: "Other songs of the list come next in shuffle. Up next (queued and requested songs) stays as it is. Only while shuffle is on.",
  repeat: "Switches between repeat off, all songs, and one song.",
  volume: "Hold the key to keep changing the volume.",
  random: "Plays a random song. Next and previous then carry on in that list.",
  playlist: "Starts the playlist, Favourites or a smart list (from a random song when shuffle is on).",
  addtoplaylist: "Adds the song that's playing to the playlist. A check mark means it's already in it.",
  nextalbum: "Skips to the next album: in a list, the next song from another album; playing an album, the album after it (with shuffle on, a random album).",
  sleep: "Press to start the sleep timer, press again to turn it off. The music fades out and pauses; Play carries on from there.",
  stop: "Stops the music. Play starts the song again from the beginning.",
  loop: "Turns the endless loop (∞) on or off: songs with a loop play it again and again, as long as chosen in the player. Green while it's on; “Game” when Music for a game loops.",
  mini: "Shows the mini player for a few seconds, without taking the keyboard from your game. It stays while the mouse is on it. Press again to hide it at once.",
  playlistdial: "Turn to scroll through your playlists, Favourites and smart lists. Press or tap: play it. Hold the screen: a random song from it.",
  favourite: "Adds the song that's playing to your Favourites, or takes it out again. A green heart means it's a favourite.",
  output: "Moves the music to this speaker or headset. Green means it's playing there.",
  volumedial: "Turn for volume. Press the dial or tap the screen to mute.",
  nowplayingdial: "Press or tap: play/pause. Hold the screen: next song.",
};

// Favourites and the smart lists (the app sends the same list; this one is for when it's closed).
const SMART = [
  ["smart:favourites", "Favourites"], ["smart:added", "Recently added"], ["smart:recent", "Recently played"],
  ["smart:most", "Most played"], ["smart:never", "Never played"], ["smart:rediscover", "Rediscover"],
  ["smart:forgotten", "Forgotten favourites"],
];

// Each action's settings. The defaults match the ones in plugin.js.
const FIELDS = {
  nowplaying: [
    { key: "press", label: "When pressed", def: "play-pause",
      options: [["play-pause", "Play / Pause"], ["next", "Next song"], ["none", "Do nothing"]] },
    { key: "text", label: "Show", def: "show",
      options: [["show", "Cover and title"], ["hide", "Cover only"]] },
  ],
  volume: [
    { key: "mode", label: "Button", def: "up",
      options: [["up", "Volume up"], ["down", "Volume down"], ["mute", "Mute / unmute"]] },
    { key: "step", label: "Step (%)", def: 5, number: [1, 25] },
  ],
  random: [
    { key: "list", label: "Play from", def: "current", lists: "playlists", smart: true,
      options: [["current", "The list that's playing"], ["all", "All music"], ["albums", "A random album"]] },
  ],
  playlist: [{ key: "name", label: "Playlist", lists: "playlists", smart: true, pick: "Choose a playlist…" }],
  addtoplaylist: [{ key: "name", label: "Playlist", lists: "playlists", pick: "Choose a playlist…" }],
  output: [{ key: "device", label: "Device", def: "default", lists: "outputs",
             options: [["default", "System default"]] }],
  sleep: [
    { key: "timer", label: "Pause after", def: "30",
      options: [["15", "15 minutes"], ["30", "30 minutes"], ["45", "45 minutes"], ["60", "1 hour"],
                ["90", "1 hour 30 minutes"], ["song", "The end of the song"], ["album", "The end of the album"]] },
  ],
  mini: [
    { key: "seconds", label: "Shows for (s)", def: 8, number: [2, 60] },
  ],
  playlistdial: [
    { key: "show", label: "Scroll through", def: "all",
      options: [["all", "Playlists and smart lists"], ["playlists", "Favourites and playlists"],
                ["smart", "Favourites and smart lists"]] },
  ],
  volumedial: [
    { key: "step", label: "Step per click", def: 2, number: [1, 10] },
  ],
  nowplayingdial: [
    { key: "rotate", label: "Turning", def: "seek",
      options: [["seek", "Seeks through the song"], ["skip", "Previous / next song"]] },
    { key: "seconds", label: "Seek step (s)", def: 5, number: [1, 60] },
  ],
};

// Called by the Stream Deck app when it opens this panel.
function connectElgatoStreamDeckSocket(port, inUUID, registerEvent, info, actionInfo) {
  uuid = inUUID;
  const action = JSON.parse(actionInfo);
  kind = action.action.split(".").pop();
  settings = (action.payload && action.payload.settings) || {};
  ws = new WebSocket("ws://127.0.0.1:" + port);
  ws.onopen = () => ws.send(JSON.stringify({ event: registerEvent, uuid }));
  ws.onmessage = (e) => {
    const msg = JSON.parse(e.data);
    if (msg.event === "didReceiveSettings") {
      settings = msg.payload.settings || {};
      build();
    }
  };
  document.getElementById("help").textContent = HELP[kind] || "";
  build();
  refresh();
}

function save() {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ event: "setSettings", context: uuid, payload: settings }));
  }
}

function build() {
  const box = document.getElementById("fields");
  box.textContent = "";
  for (const f of FIELDS[kind] || []) {
    const row = document.createElement("div");
    row.className = "item";
    const label = document.createElement("div");
    label.className = "label";
    label.textContent = f.label;
    const field = document.createElement("div");
    field.className = "field";
    row.append(label, field);
    const value = settings[f.key] ?? f.def ?? "";

    if (f.number) {
      const input = document.createElement("input");
      input.type = "number";
      [input.min, input.max] = f.number;
      input.value = value;
      input.onchange = () => {
        const n = Math.max(f.number[0], Math.min(f.number[1], Math.round(Number(input.value) || f.def)));
        input.value = n;
        settings[f.key] = n;
        save();
      };
      field.append(input);
    } else {
      const select = document.createElement("select");
      const add = (val, text) => {
        const o = document.createElement("option");
        o.value = val;
        o.textContent = text;
        select.append(o);
      };
      if (f.pick) add("", f.pick);
      for (const [val, text] of f.options || []) add(val, text);
      if (f.smart) {
        const group = document.createElement("optgroup");
        group.label = "Favourites and smart lists";
        for (const [val, text] of lists || SMART) {
          const o = document.createElement("option");
          o.value = val;
          o.textContent = text;
          group.append(o);
        }
        select.append(group);
      }
      const extra = f.lists === "playlists" ? playlists : f.lists === "outputs" ? outputs : null;
      if (extra && extra.length) {
        const group = document.createElement("optgroup");
        group.label = f.lists === "playlists" ? "Playlists" : "Devices";
        for (const name of extra) {
          const o = document.createElement("option");
          o.value = o.textContent = name;
          group.append(o);
        }
        select.append(group);
      }
      // Keep a saved choice even when the app is closed or the device is unplugged.
      if (value && ![...select.options].some((o) => o.value === value)) {
        add(value, f.lists === "outputs" ? `${value} (not plugged in)`
                   : value.startsWith("own:") ? value.slice(4) : value);  // a deleted playlist
      }
      select.value = value;
      select.onchange = () => {
        settings[f.key] = select.value;
        save();
      };
      field.append(select);
      if (f.lists) {
        const btn = document.createElement("button");
        btn.textContent = "↻";
        btn.title = "Reload the list from the app";
        btn.onclick = refresh;
        field.append(btn);
      }
    }
    box.append(row);
  }
}

async function get(command) {
  const r = await fetch(API + command, { cache: "no-store" });
  if (!r.ok) throw new Error(r.status);
  return r.json();
}

async function refresh() {
  const status = document.getElementById("status");
  try {
    const [pl, out] = await Promise.all([get("playlists"), get("outputs")]);
    playlists = pl.playlists;
    if (pl.lists) lists = pl.lists;
    outputs = out.outputs;
    status.className = "ok";
    status.textContent = "✓ Connected to Music Player";
  } catch (err) {
    status.className = "err";
    status.textContent = "Can't reach Music Player. Start the app and make sure "
      + "Settings › Allow Stream Deck control is on.";
  }
  build();
}
