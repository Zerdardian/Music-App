// Music Player – Stream Deck plugin.
// Runs inside the Stream Deck app. It talks to the Music Player app through the
// app's local control server, and draws every key and touch-strip image itself.

const API = "http://127.0.0.1:8765/api/";
const PREFIX = "com.musicplayer.remote.";
const POLL_MS = 500;

const ACCENT = "#1db954", BG = "#181a20", PANEL = "#22252d", FG = "#ffffff",
      MUTED = "#8a8f9c", DIM = "#555a66", RED = "#ff6b6b";
// Favourites and the smart lists, as the app names them in its remote API.
const LISTS = {
  "smart:favourites": "Favourites", "smart:added": "Recently added", "smart:recent": "Recently played",
  "smart:most": "Most played", "smart:never": "Never played", "smart:rediscover": "Rediscover",
  "smart:forgotten": "Forgotten favourites",
};
// Shorter names where the full one doesn't fit on a key. "own:Name" is a smart playlist of your own.
const listName = (name) => ({ "smart:forgotten": "Forgotten favs" })[name] || LISTS[name]
  || (name.startsWith("own:") ? name.slice(4) : name);
// Is this list (a playlist or one of the above) the one playing?
const isPlaying = (name) => !!(state && state.loaded && name &&
  (state.source_id !== undefined ? state.source_id === name : state.source === name));
const ICON_FONT = '"Segoe Fluent Icons", "Segoe MDL2 Assets"';
const TEXT_FONT = '"Segoe UI", system-ui, sans-serif';
const G = {
  play: "", pause: "", next: "", previous: "",
  shuffle: "", repeatAll: "", repeatOne: "",
  volUp: "", volDown: "", mute: "", note: "",
  playlist: "", random: "", speaker: "", headphones: "",
  bolt: "\uE945", talk: "\uE8BD",
  heart: "\uEB51", heartFill: "\uEB52", album: "\uE93C", moon: "\uE708", cup: "\uEC32",
  recent: "\uE81C", smart: "\u2726", star: "\uE734", playOutline: "\uE768", refresh: "\uE72C",
  bell: "\uEA8F", stop: "\uE71A", shield: "\uEA18",
  add: "", check: "",
};

let ws = null;
const actions = new Map();  // context -> { kind, settings, controller, image, feedback, ... }
let state = null;           // last state from the app; null while it can't be reached
const cover = { id: "", wanted: "", image: null };
let pollTimer = null, polling = false;
const sounds = { list: null, wanted: null, items: {} };  // of the Sound effects plugin: "sound:id" or "group:name" -> { name, color }
// What the Sound effects plugin says in the state; null while it's off.
const effects = () => (state && state.plugins && state.plugins.soundeffects) || null;

// ------------------------------------------------------------ Stream Deck
function send(event, context, payload) {
  if (!ws || ws.readyState !== WebSocket.OPEN) return;
  const msg = { event };
  if (context) msg.context = context;
  if (payload !== undefined) msg.payload = payload;
  ws.send(JSON.stringify(msg));
}

function log(message) { send("logMessage", null, { message: "[Music Player] " + message }); }

// Called by the Stream Deck app when it loads the plugin.
function connectElgatoStreamDeckSocket(port, pluginUUID, registerEvent) {
  ws = new WebSocket("ws://127.0.0.1:" + port);
  ws.onopen = () => ws.send(JSON.stringify({ event: registerEvent, uuid: pluginUUID }));
  ws.onmessage = (e) => {
    try { onMessage(JSON.parse(e.data)); } catch (err) { log("error: " + err); }
  };
}

function onMessage({ event, action, context, payload }) {
  const a = actions.get(context);
  switch (event) {
    case "willAppear":
      actions.set(context, {
        kind: action.slice(PREFIX.length), settings: (payload && payload.settings) || {},
        controller: payload && payload.controller, image: null, feedback: null,
        queued: 0, inflight: 0, busy: false,
      });
      render(context);
      updatePolling();
      if (action.endsWith(".playlistdial")) loadItems(context);
      break;
    case "willDisappear":
      if (a) { stopHold(a); clearTimeout(a.snapTimer); }
      actions.delete(context);
      updatePolling();
      break;
    case "didReceiveSettings":
      if (a) {
        a.settings = payload.settings || {};
        a.image = a.feedback = null;  // redraw
        render(context);
      }
      break;
    case "keyDown": if (a) keyDown(context, a); break;
    case "keyUp": if (a) stopHold(a); break;
    case "dialRotate": if (a) dialRotate(context, a, payload.ticks); break;
    case "dialDown": if (a) dialPress(context, a); break;
    case "touchTap": if (a) touchTap(context, a, payload.hold); break;
  }
}

// ------------------------------------------------------------ the app
async function api(command, params, method = "POST") {
  const query = params ? "?" + new URLSearchParams(params) : "";
  const abort = new AbortController();
  const timer = setTimeout(() => abort.abort(), 2500);
  try {
    const r = await fetch(API + command + query, { method, signal: abort.signal, cache: "no-store" });
    const data = await r.json();
    return { ok: r.ok && data.ok !== false, data };
  } catch (err) {
    return { ok: false, offline: true };
  } finally {
    clearTimeout(timer);
  }
}

// Send a command; the answer carries the new state, so keys update at once.
async function run(context, command, params, confirm = false) {
  const r = await api(command, params);
  if (r.ok) {
    if (confirm) send("showOk", context);
    await applyState(r.data.state);
  } else {
    send("showAlert", context);
    if (r.offline) await applyState(null);
    else if (r.data && r.data.error) log(command + ": " + r.data.error);
  }
  return r;
}

async function poll() {
  if (polling) return;
  polling = true;
  try {
    const r = await api("state", null, "GET");
    await applyState(r.ok ? r.data.state : null);
  } finally {
    polling = false;
  }
}

function updatePolling() {
  if (actions.size && !pollTimer) {
    pollTimer = setInterval(poll, POLL_MS);
    poll();
  } else if (!actions.size && pollTimer) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
}

async function applyState(s) {
  state = s || null;
  loadSounds();
  const id = (s && s.cover_id) || "";
  if (id !== cover.wanted) {
    // Keep showing the old cover until the new one has downloaded.
    cover.wanted = id;
    const image = id ? await loadCover(id) : null;
    if (cover.wanted !== id) return;  // the song changed again meanwhile
    cover.id = id;
    cover.image = image;
  }
  for (const context of actions.keys()) render(context);
}

// The names and colours of the sounds, again when that list changes in the app.
async function loadSounds() {
  const now = effects();
  if (!now || now.list === sounds.wanted || ![...actions.values()].some((a) => a.kind === "sound")) return;
  const list = sounds.wanted = now.list;
  const r = await api("read/soundeffects", null, "GET");
  if (!r.ok) { if (sounds.wanted === list) sounds.wanted = null; return; }
  sounds.items = {};
  for (const s of r.data.sounds) sounds.items["sound:" + s.id] = s;
  for (const g of r.data.groups) sounds.items["group:" + g.name] = g;
  sounds.list = list;
  for (const context of actions.keys()) render(context);
}

async function loadCover(id) {
  try {
    const r = await fetch(`${API}cover?size=144&v=${id}`, { cache: "no-store" });
    if (r.status !== 200) return null;
    return await createImageBitmap(await r.blob());
  } catch (err) {
    return null;
  }
}

// ------------------------------------------------------------ input
function keyDown(context, a) {
  const s = a.settings;
  switch (a.kind) {
    case "playpause": return run(context, "play-pause");
    case "next": return run(context, "next");
    case "previous": return run(context, "previous");
    case "nowplaying": {
      const press = s.press || "play-pause";
      if (press !== "none") run(context, press);
      return;
    }
    case "shuffle": return run(context, "shuffle");
    case "repeat": return run(context, "repeat");
    case "volume": {
      const mode = s.mode || "up";
      if (mode === "mute") return run(context, "mute");
      const change = (mode === "down" ? -1 : 1) * step(s.step, 5);
      run(context, "volume", { change });
      // Hold the key to keep going.
      a.hold = setTimeout(() => {
        a.hold = setInterval(() => run(context, "volume", { change }), 150);
      }, 450);
      return;
    }
    case "random": return run(context, "random", { list: s.list || "current" });
    case "playlist":
      if (!s.name) return send("showAlert", context);
      return run(context, "play-playlist", { name: s.name });
    case "addtoplaylist":
      if (!s.name) return send("showAlert", context);
      return run(context, "add-current", { playlist: s.name }, true);
    case "output":
      return run(context, "output", { device: s.device || "default" }, true);
    case "favourite":
      if (!state || !state.loaded) return send("showAlert", context);
      return run(context, "favourite");
    case "nextalbum": return run(context, "next-album");
    case "sleep": {
      if (state && state.sleep && state.sleep !== "off") return run(context, "sleep", { mode: "off" });
      const timer = String(s.timer || "30");
      if ((timer === "song" || timer === "album") && !(state && state.loaded)) return send("showAlert", context);
      return run(context, "sleep", timer === "song" || timer === "album"
        ? { mode: timer } : { mode: "time", minutes: timer });
    }
    case "sound":
      if (!s.what) return send("showAlert", context);
      return run(context, "plugin/soundeffects", { do: "play", what: s.what });
    case "stopsounds": return run(context, "plugin/soundeffects", { do: "stop" });
    case "shield": return run(context, "plugin/streamhelper", { do: "shield" });
    case "pluginaction": {
      // The settings panel saves "plugin|what" (see read/<plugin>: its "keys").
      const [plugin, key] = String(s.key || "").split("|");
      if (!plugin || !key) return send("showAlert", context);
      return run(context, "plugin/" + plugin, { do: "key", key });
    }
    case "skipread": return run(context, "plugin/streamhelper", { do: "skipread" });
    case "pause": return run(context, "plugin/streamhelper", { do: "pause" });
    case "break": {
      const minutes = s.minutes || "last";  // "last": as it was chosen in the app
      const on = !(state && state.break != null);
      return run(context, "break", on && minutes !== "last" ? { on: 1, minutes } : { on: on ? 1 : 0 });
    }
  }
}

function stopHold(a) {
  if (a.hold) { clearTimeout(a.hold); clearInterval(a.hold); a.hold = null; }
}

function step(value, fallback) {
  const n = Number(value);
  return n > 0 ? n : fallback;
}

// Turning a dial fires many events: add them up and send them in as few
// requests as possible, showing the expected result straight away.
async function accumulate(context, a, amount, command, paramsFor) {
  a.queued += amount;
  render(context);
  if (a.busy) return;
  a.busy = true;
  try {
    while (a.queued) {
      const n = a.queued;
      a.queued = 0;
      a.inflight = n;
      const r = await api(command, paramsFor(n));
      a.inflight = 0;
      if (r.ok) await applyState(r.data.state);
      else { send("showAlert", context); if (r.offline) await applyState(null); }
    }
  } finally {
    a.busy = false;
    a.queued = a.inflight = 0;
    render(context);
  }
}

function dialRotate(context, a, ticks) {
  const s = a.settings;
  if (a.kind === "volumedial" && s.what === "sounds") {
    accumulate(context, a, ticks * step(s.step, 2), "plugin/soundeffects", (n) => ({ do: "volume", change: n }));
  } else if (a.kind === "volumedial") {
    accumulate(context, a, ticks * step(s.step, 2), "volume", (n) => ({ change: n }));
  } else if (a.kind === "playlistdial") {
    turnDial(context, a, ticks);
  } else if (a.kind === "nowplayingdial") {
    if ((s.rotate || "seek") === "skip") {
      if (a.busy) return;  // one song per click, however fast the dial turns
      a.busy = true;
      run(context, ticks > 0 ? "next" : "previous").finally(() => { a.busy = false; });
    } else {
      accumulate(context, a, ticks * step(s.seconds, 5), "seek", (n) => ({ change: n }));
    }
  }
}

function dialPress(context, a) {
  if (a.kind === "volumedial") pressVolume(context, a);
  else if (a.kind === "nowplayingdial") run(context, "play-pause");
  else if (a.kind === "playlistdial") playChosen(context, a, false);
}

// With the sounds on it, pressing the dial stops them.
function pressVolume(context, a) {
  if (a.settings.what === "sounds") run(context, "plugin/soundeffects", { do: "stop" });
  else run(context, "mute");
}

function touchTap(context, a, hold) {
  if (a.kind === "volumedial") pressVolume(context, a);
  else if (a.kind === "nowplayingdial") run(context, hold ? "next" : "play-pause");
  else if (a.kind === "playlistdial") playChosen(context, a, hold);
}

// ------------------------------------------------------------ playlist dial
// Scrolls through Favourites, the playlists and the smart lists; press to play one.
const BROWSE_MS = 6000;   // after this long without turning, it shows the list that's playing again

async function loadItems(context) {
  const a = actions.get(context);
  if (!a) return;
  a.itemsAt = Date.now();
  const r = await api("playlists", null, "GET");
  if (!actions.has(context)) return;
  a.items = r.ok && r.data.items ? r.data.items : null;
  render(context);
}

function dialItems(a) {
  const show = a.settings.show || "all";
  return (a.items || []).filter((it) =>
    show === "all" || (show === "playlists" ? it.kind === "playlist" || it.id === "smart:favourites"
                                            : it.kind !== "playlist"));
}

// The item the dial points at: the one it was turned to, or (when it's not
// being turned) the list that's playing.
function dialIndex(a, items) {
  if (!items.length) return -1;
  if (!(a.browsing && Date.now() - a.turnedAt < BROWSE_MS)) {
    a.browsing = false;
    const playing = items.findIndex((it) => isPlaying(it.id));
    if (playing >= 0) a.index = playing;
  }
  a.index = Math.max(0, Math.min(items.length - 1, a.index || 0));
  return a.index;
}

function turnDial(context, a, ticks) {
  const items = dialItems(a);
  if (Date.now() - (a.itemsAt || 0) > 10000) loadItems(context);  // pick up new playlists
  if (!items.length) return;
  const i = dialIndex(a, items);
  a.index = ((i + ticks) % items.length + items.length) % items.length;
  a.browsing = true;
  a.turnedAt = Date.now();
  clearTimeout(a.snapTimer);
  a.snapTimer = setTimeout(() => render(context), BROWSE_MS + 50);
  render(context);
}

async function playChosen(context, a, random) {
  const items = dialItems(a);
  const i = dialIndex(a, items);
  if (i < 0 || !items[i].count) return send("showAlert", context);
  const item = items[i];
  const r = await run(context, random ? "random" : "play-playlist",
                      random ? { list: item.id } : { name: item.id });
  if (r.ok) { a.browsing = false; a.index = i; }
  loadItems(context);  // song counts change as you listen
}

const KIND_GLYPH = {
  playlist: G.playlist, "smart:favourites": G.heartFill, "smart:added": G.add, "smart:recent": G.recent,
  "smart:most": G.star, "smart:never": G.playOutline, "smart:rediscover": G.refresh,
  "smart:forgotten": G.heart, "smart:own": G.smart,
};

// ------------------------------------------------------------ drawing
function render(context) {
  const a = actions.get(context);
  if (!a) return;
  const draw = DRAW[a.kind];
  if (draw) draw(context, a);
}

function setImage(context, a, url) {
  if (a.image === url) return;  // only send real changes to the device
  a.image = url;
  send("setImage", context, { image: url, target: 0 });
}

function setFeedback(context, a, payload) {
  const key = JSON.stringify(payload);
  if (a.feedback === key) return;
  a.feedback = key;
  send("setFeedback", context, payload);
}

function canvas(w, h = w) {
  const c = document.createElement("canvas");
  c.width = w;
  c.height = h;
  const g = c.getContext("2d");
  g.textAlign = "center";
  g.textBaseline = "middle";
  return [c, g];
}

function ellipsize(g, text, maxWidth) {
  if (g.measureText(text).width <= maxWidth) return text;
  while (text.length > 1 && g.measureText(text + "…").width > maxWidth) text = text.slice(0, -1);
  return text.trimEnd() + "…";
}

// Word-wrap into at most maxLines lines; the last one ends in "…" if it doesn't fit.
function wrap(g, text, maxWidth, maxLines) {
  const lines = [];
  let line = "";
  for (const word of String(text).split(/\s+/).filter(Boolean)) {
    const tryLine = line ? line + " " + word : word;
    if (!line || g.measureText(tryLine).width <= maxWidth) line = tryLine;
    else { lines.push(line); line = word; }
  }
  if (line) lines.push(line);
  if (lines.length > maxLines) lines.splice(maxLines - 1, lines.length, lines.slice(maxLines - 1).join(" "));
  return lines.map((l) => ellipsize(g, l, maxWidth));
}

// A standard key: one big icon, with an optional label underneath.
function drawKey({ glyph, color = FG, label, labelColor = MUTED, badge, badgeColor = ACCENT, bg = BG }) {
  const [c, g] = canvas(144);
  g.fillStyle = bg;
  g.fillRect(0, 0, 144, 144);
  const offline = !state;
  if (offline) { color = DIM; label = "App closed"; labelColor = MUTED; badge = null; }
  g.fillStyle = color;
  g.font = `${label ? 62 : 70}px ${ICON_FONT}`;
  const y = label ? 58 : 72;
  g.fillText(glyph, 72, y);
  if (badge) {  // a small round badge at the icon's lower right
    g.beginPath();
    g.arc(102, y + 26, 19, 0, Math.PI * 2);
    g.fillStyle = badgeColor;
    g.fill();
    g.lineWidth = 4;
    g.strokeStyle = bg;
    g.stroke();
    g.fillStyle = "#000000";
    g.font = `20px ${ICON_FONT}`;
    g.fillText(badge, 102, y + 27);
  }
  if (label) {
    // Shrink long labels a little before cutting them off.
    for (const size of [21, 19, 17]) {
      g.font = `600 ${size}px ${TEXT_FONT}`;
      if (g.measureText(label).width <= 134) break;
    }
    g.fillStyle = labelColor;
    g.fillText(ellipsize(g, label, 134), 72, 120);
  }
  return c.toDataURL("image/png");
}

function fmtTime(seconds) {
  seconds = Math.max(0, Math.floor(seconds || 0));
  const m = Math.floor(seconds / 60), s = seconds % 60;
  return m >= 60 ? `${Math.floor(m / 60)}:${String(m % 60).padStart(2, "0")}:${String(s).padStart(2, "0")}`
                 : `${m}:${String(s).padStart(2, "0")}`;
}

function shownVolume(a) {
  return Math.max(0, Math.min(100, state.volume + (a ? a.queued + a.inflight : 0)));
}

function drawCover(g, x, y, size) {
  if (cover.image) {
    g.drawImage(cover.image, x, y, size, size);
  } else {
    g.fillStyle = PANEL;
    g.fillRect(x, y, size, size);
    g.fillStyle = DIM;
    g.font = `${Math.round(size * 0.5)}px ${ICON_FONT}`;
    g.fillText(G.note, x + size / 2, y + size / 2);
  }
}

function drawPausedBadge(g, cx, cy, size) {
  g.fillStyle = "rgba(0, 0, 0, 0.55)";
  g.beginPath();
  g.arc(cx, cy, size * 0.62, 0, Math.PI * 2);
  g.fill();
  g.fillStyle = FG;
  g.font = `${Math.round(size * 0.55)}px ${ICON_FONT}`;
  g.fillText(G.pause, cx, cy + 1);
}

const DRAW = {
  playpause: (ctx, a) => setImage(ctx, a, drawKey({ glyph: state && state.playing ? G.pause : G.play })),
  next: (ctx, a) => setImage(ctx, a, drawKey({ glyph: G.next })),
  previous: (ctx, a) => setImage(ctx, a, drawKey({ glyph: G.previous })),

  shuffle: (ctx, a) => {
    const on = state && state.shuffle;
    setImage(ctx, a, drawKey({ glyph: G.shuffle, color: on ? ACCENT : FG,
                               label: on ? "On" : "Off", labelColor: on ? ACCENT : MUTED }));
  },

  repeat: (ctx, a) => {
    const mode = state ? state.repeat : "off";
    const on = mode !== "off";
    setImage(ctx, a, drawKey({ glyph: mode === "one" ? G.repeatOne : G.repeatAll, color: on ? ACCENT : FG,
                               label: { off: "Off", all: "All", one: "One" }[mode] || mode,
                               labelColor: on ? ACCENT : MUTED }));
  },

  volume: (ctx, a) => {
    const mode = a.settings.mode || "up";
    const muted = state && state.muted;
    const glyph = mode === "mute" ? (muted ? G.mute : G.volUp) : mode === "down" ? G.volDown : G.volUp;
    const label = state ? (muted ? "Muted" : `${shownVolume()}%`) : "";
    setImage(ctx, a, drawKey({ glyph, label, color: muted && mode === "mute" ? RED : FG,
                               labelColor: muted ? RED : MUTED }));
  },

  random: (ctx, a) => {
    const list = a.settings.list || "current";
    const label = { current: "Random", all: "All music", albums: "Random album" }[list] || listName(list);
    setImage(ctx, a, drawKey({ glyph: G.random, label }));
  },

  playlist: (ctx, a) => {
    const name = a.settings.name;
    const playing = isPlaying(name);
    const glyph = name === "smart:favourites" ? G.heartFill : name && name.startsWith("own:") ? G.smart : G.playlist;
    setImage(ctx, a, drawKey({ glyph, color: playing ? ACCENT : FG,
                               label: name ? listName(name) : "Pick one", labelColor: playing ? ACCENT : name ? MUTED : RED }));
  },

  addtoplaylist: (ctx, a) => {
    const name = a.settings.name;
    const inside = state && name && (state.in_playlists || []).includes(name);
    setImage(ctx, a, drawKey({ glyph: G.playlist, color: inside ? ACCENT : FG,
                               badge: state && state.loaded ? (inside ? G.check : G.add) : null,
                               badgeColor: inside ? ACCENT : FG,
                               label: name || "Pick one", labelColor: inside ? ACCENT : name ? MUTED : RED }));
  },

  favourite: (ctx, a) => {
    if (state && !state.loaded) {
      return setImage(ctx, a, drawKey({ glyph: G.heart, color: DIM, label: "Nothing playing" }));
    }
    const on = state && state.favourite;
    setImage(ctx, a, drawKey({ glyph: on ? G.heartFill : G.heart, color: on ? ACCENT : FG,
                               label: on ? "Favourite" : "Add", labelColor: on ? ACCENT : MUTED }));
  },

  nextalbum: (ctx, a) => setImage(ctx, a, drawKey({ glyph: G.album, badge: G.next, badgeColor: FG,
                                                      label: "Next album" })),

  sleep: (ctx, a) => {
    const mode = state ? state.sleep || "off" : "off";
    const on = mode !== "off";
    const timer = String(a.settings.timer || "30");
    let label;
    if (mode === "time") label = fmtTime(state.sleep_left);
    else if (mode === "song") label = "End of song";
    else if (mode === "album") label = "End of album";
    else label = timer === "song" ? "Song end" : timer === "album" ? "Album end" : `${timer} min`;
    setImage(ctx, a, drawKey({ glyph: G.moon, color: on ? ACCENT : FG, label,
                               labelColor: on ? ACCENT : MUTED }));
  },

  break: (ctx, a) => {
    const on = state && state.break != null;
    const minutes = a.settings.minutes && a.settings.minutes !== "last" ? a.settings.minutes
      : (state && state.break_minutes) || 5;
    setImage(ctx, a, drawKey({ glyph: G.cup, color: on ? ACCENT : FG,
                               label: on ? fmtTime(state.break) : `${minutes} min`,
                               labelColor: on ? ACCENT : MUTED }));
  },

  sound: (ctx, a) => {
    const what = a.settings.what, now = effects();
    if (state && !now) return setImage(ctx, a, drawKey({ glyph: G.bell, color: DIM, label: "Plugin is off" }));
    if (!what) return setImage(ctx, a, drawKey({ glyph: G.bell, label: "Pick one", labelColor: RED }));
    const random = !what.startsWith("sound:"), item = sounds.items[what];
    const label = what === "all" ? "Random sound" : item ? item.name : sounds.list === null ? "…" : "It's gone";
    const playing = now && !random && now.playing.includes(what.slice(6));
    if (!state || random) {
      return setImage(ctx, a, drawKey({ glyph: random ? G.random : G.bell, label, color: (item && item.color) || FG }));
    }
    // The name is what tells sounds apart: large, with the colour of its group at the side.
    const [c, g] = canvas(144);
    g.fillStyle = playing ? PANEL : BG;
    g.fillRect(0, 0, 144, 144);
    g.fillStyle = (item && item.color) || DIM;
    g.fillRect(0, 0, 8, 144);
    g.fillStyle = playing ? ACCENT : item ? MUTED : RED;
    g.font = `30px ${ICON_FONT}`;
    g.fillText(playing ? G.volUp : G.bell, 76, 30);
    let lines = [], size = 25;
    for (; size >= 17; size -= 2) {
      g.font = `600 ${size}px ${TEXT_FONT}`;
      lines = wrap(g, label, 122, 3);
      if (!lines.some((l) => l.endsWith("…"))) break;
    }
    g.fillStyle = playing ? ACCENT : FG;
    lines.forEach((line, i) => g.fillText(line, 76, 92 + (i - (lines.length - 1) / 2) * (size + 4)));
    setImage(ctx, a, c.toDataURL("image/png"));
  },

  stopsounds: (ctx, a) => {
    const now = effects();
    if (state && !now) return setImage(ctx, a, drawKey({ glyph: G.stop, color: DIM, label: "Plugin is off" }));
    const on = now && now.busy;
    setImage(ctx, a, drawKey({ glyph: G.stop, color: on ? RED : FG, labelColor: on ? FG : MUTED,
                               label: on && now.waiting ? `${now.waiting} waiting` : "Stop sounds" }));
  },

  pluginaction: (ctx, a) => {
    const plugin = String(a.settings.key || "").split("|")[0];
    const on = state && state.plugins && state.plugins[plugin];
    if (state && plugin && !on) return setImage(ctx, a, drawKey({ glyph: G.bolt, color: DIM, label: "Plugin is off" }));
    setImage(ctx, a, drawKey({ glyph: G.bolt, color: plugin ? FG : DIM, label: a.settings.name || "Choose an action" }));
  },

  skipread: (ctx, a) => {
    const now = state && state.plugins && state.plugins.streamhelper;
    if (state && !now) return setImage(ctx, a, drawKey({ glyph: G.talk, color: DIM, label: "Plugin is off" }));
    const reading = now && now.reading;
    const on = reading && reading.on;
    const label = on ? (reading.waiting ? `Skip · ${reading.waiting} wait` : `Skip ${reading.user || ""}`.trim()) : "Skip reading";
    setImage(ctx, a, drawKey({ glyph: G.talk, color: on ? ACCENT : FG, label, labelColor: on ? FG : MUTED }));
  },

  pause: (ctx, a) => {
    const now = state && state.plugins && state.plugins.streamhelper;
    if (state && !now) return setImage(ctx, a, drawKey({ glyph: G.pause, color: DIM, label: "Plugin is off" }));
    const on = now && now.paused;
    setImage(ctx, a, drawKey({ glyph: G.pause, color: on ? RED : FG, label: on ? "All paused" : "Pause all",
                               labelColor: on ? RED : MUTED }));
  },

  shield: (ctx, a) => {
    const now = state && state.plugins && state.plugins.streamhelper;
    if (state && !now) return setImage(ctx, a, drawKey({ glyph: G.shield, color: DIM, label: "Plugin is off" }));
    const on = now && now.shield;
    setImage(ctx, a, drawKey({ glyph: G.shield, color: on ? RED : FG, label: on ? "Chat is closed" : "Shield",
                               labelColor: on ? RED : MUTED }));
  },

  playlistdial: (ctx, a) => {
    const [c, g] = canvas(200, 100);
    g.fillStyle = BG;
    g.fillRect(0, 0, 200, 100);
    const items = state ? dialItems(a) : [];
    const i = dialIndex(a, items);
    const item = items[i];
    const playing = item && isPlaying(item.id);
    // Icon tile
    g.fillStyle = PANEL;
    g.beginPath();
    g.roundRect(6, 6, 88, 88, 10);
    g.fill();
    g.fillStyle = !item ? DIM : playing ? ACCENT : FG;
    g.font = `46px ${ICON_FONT}`;
    g.fillText(item ? KIND_GLYPH[item.kind] || G.playlist : G.playlist, 50, 51);
    const x = 104, w = 90;
    g.textAlign = "left";
    if (!item) {
      g.fillStyle = FG;
      g.font = `600 16px ${TEXT_FONT}`;
      g.fillText("Playlists", x, 38);
      g.fillStyle = MUTED;
      g.font = `14px ${TEXT_FONT}`;
      g.fillText(!state ? "App closed" : a.items ? "No playlists" : "Loading…", x, 60);
    } else {
      g.font = `600 16px ${TEXT_FONT}`;
      g.fillStyle = playing ? ACCENT : FG;
      const lines = wrap(g, item.name, w, 2);
      lines.forEach((line, n) => g.fillText(line, x, 16 + n * 19));
      g.font = `13px ${TEXT_FONT}`;
      g.fillStyle = MUTED;
      g.fillText(item.count === 1 ? "1 song" : `${item.count.toLocaleString("en")} songs`, x, 16 + lines.length * 19 + 1);
      g.font = `12px ${TEXT_FONT}`;
      g.fillStyle = playing ? ACCENT : MUTED;
      g.fillText(playing ? "Playing" : a.browsing ? "Press to play" : "Turn to choose", x, 76);
      // Where in the list: a small scrollbar.
      g.fillStyle = "rgba(255,255,255,0.18)";
      g.fillRect(x, 87, w, 4);
      g.fillStyle = playing ? ACCENT : FG;
      const seg = Math.max(6, w / items.length);
      g.fillRect(x + Math.round((w - seg) * (items.length > 1 ? i / (items.length - 1) : 0)), 87, Math.round(seg), 4);
    }
    setFeedback(ctx, a, { canvas: c.toDataURL("image/png") });
  },

  output: (ctx, a) => {
    const device = a.settings.device || "default";
    const name = device === "default" ? "System default" : device;
    const active = state && state.output === name;
    const headset = /head|hoofdtel|oortel|koptel|earbud|airpod|buds|hyperx|arctis/i.test(name);
    // "Speakers (Realtek Audio)" -> "Realtek Audio": the part in brackets tells devices apart.
    const short = device === "default" ? "Default" : (name.match(/\(([^)]+)\)\s*$/) || [])[1] || name;
    setImage(ctx, a, drawKey({ glyph: headset ? G.headphones : G.speaker, color: active ? ACCENT : FG,
                               label: short, labelColor: active ? ACCENT : MUTED }));
  },

  nowplaying: (ctx, a) => {
    if (!state || !state.loaded) {
      return setImage(ctx, a, drawKey({ glyph: G.note, color: DIM, label: "Nothing playing" }));
    }
    const [c, g] = canvas(144);
    g.fillStyle = BG;
    g.fillRect(0, 0, 144, 144);
    drawCover(g, 0, 0, 144);
    const showText = (a.settings.text || "show") !== "hide";
    if (showText) {
      const shade = g.createLinearGradient(0, 64, 0, 144);
      shade.addColorStop(0, "rgba(0,0,0,0)");
      shade.addColorStop(0.55, "rgba(0,0,0,0.78)");
      shade.addColorStop(1, "rgba(0,0,0,0.9)");
      g.fillStyle = shade;
      g.fillRect(0, 64, 144, 80);
      g.textAlign = "left";
      g.font = `600 19px ${TEXT_FONT}`;
      const lines = wrap(g, state.title || "Unknown", 132, 2);
      g.fillStyle = FG;
      if (lines.length === 2) {
        g.fillText(lines[0], 6, 104);
        g.fillText(lines[1], 6, 126);
      } else {
        g.fillText(lines[0], 6, 106);
        g.font = `15px ${TEXT_FONT}`;
        g.fillStyle = "#c8cad0";
        g.fillText(ellipsize(g, state.artist || "", 132), 6, 127);
      }
      g.textAlign = "center";
    }
    if (!state.playing) drawPausedBadge(g, 72, showText ? 50 : 72, 40);
    if (state.length) {
      g.fillStyle = "rgba(255,255,255,0.25)";
      g.fillRect(0, 140, 144, 4);
      g.fillStyle = ACCENT;
      g.fillRect(0, 140, Math.round(144 * Math.min(1, state.position / state.length)), 4);
    }
    setImage(ctx, a, c.toDataURL("image/png"));
  },

  volumedial: (ctx, a) => {
    const [c, g] = canvas(72);
    if (a.settings.what === "sounds") {
      const now = effects();
      g.fillStyle = now ? FG : DIM;
      g.font = `44px ${ICON_FONT}`;
      g.fillText(G.bell, 36, 37);
      const volume = now ? Math.max(0, Math.min(100, now.volume + a.queued + a.inflight)) : 0;
      return setFeedback(ctx, a, { title: "Sound effects", icon: c.toDataURL("image/png"), indicator: { value: volume },
                                   value: !state ? "App closed" : now ? `${volume}%` : "Off" });
    }
    const muted = state && state.muted;
    g.fillStyle = !state ? DIM : muted ? RED : FG;
    g.font = `44px ${ICON_FONT}`;
    g.fillText(muted ? G.mute : G.volUp, 36, 37);
    const volume = state ? shownVolume(a) : 0;
    setFeedback(ctx, a, {
      title: "Volume",
      icon: c.toDataURL("image/png"),
      value: !state ? "App closed" : muted ? "Muted" : `${volume}%`,
      indicator: { value: muted ? 0 : volume },
    });
  },

  nowplayingdial: (ctx, a) => {
    const [c, g] = canvas(200, 100);
    g.fillStyle = BG;
    g.fillRect(0, 0, 200, 100);
    drawCover(g, 6, 6, 88);
    const x = 104, w = 90;
    g.textAlign = "left";
    if (!state || !state.loaded) {
      g.fillStyle = FG;
      g.font = `600 16px ${TEXT_FONT}`;
      g.fillText("Music Player", x, 38);
      g.fillStyle = MUTED;
      g.font = `14px ${TEXT_FONT}`;
      g.fillText(state ? "Nothing playing" : "App closed", x, 60);
    } else {
      if (!state.playing) drawPausedBadge(g, 50, 50, 30);
      g.textAlign = "left";
      g.font = `600 16px ${TEXT_FONT}`;
      g.fillStyle = FG;
      const lines = wrap(g, state.title || "Unknown", w, 2);
      lines.forEach((line, i) => g.fillText(line, x, 16 + i * 19));
      g.font = `13px ${TEXT_FONT}`;
      g.fillStyle = MUTED;
      g.fillText(ellipsize(g, state.artist || "", w), x, 16 + lines.length * 19 + 1);
      // Time and progress; while the dial is turning, show where it will seek to.
      const pending = a.queued + a.inflight;
      const pos = Math.max(0, Math.min(state.length || 0, state.position + pending));
      g.fillStyle = pending ? ACCENT : MUTED;
      g.font = `12px ${TEXT_FONT}`;
      g.fillText(fmtTime(pos), x, 76);
      g.textAlign = "right";
      g.fillStyle = MUTED;
      g.fillText(fmtTime(state.length), x + w, 76);
      g.fillStyle = "rgba(255,255,255,0.18)";
      g.fillRect(x, 87, w, 4);
      g.fillStyle = ACCENT;
      if (state.length) g.fillRect(x, 87, Math.round(w * pos / state.length), 4);
    }
    setFeedback(ctx, a, { canvas: c.toDataURL("image/png") });
  },
};

// Make sure the icon font is ready before the first keys are drawn.
if (document.fonts && document.fonts.load) {
  document.fonts.load(`40px ${ICON_FONT}`, G.play).then(() => {
    for (const a of actions.values()) a.image = a.feedback = null;
    for (const context of actions.keys()) render(context);
  }).catch(() => {});
}
