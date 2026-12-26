"""The moments of a stream for the remote control: “Starting soon…”, a break and the end of the music (the menu of the moon), for the
Break & countdown dock in OBS (the OBS overlay's /dock/break). The app's handle() hands these over:

  moments                         (GET) what runs, what was chosen last, and the lists to choose music from
  soon-start?minutes=N | at=20:00 [&source=<list id>]     Starting soon with what was chosen last, or this
  soon-more?minutes=N             the stream starts that much later (below 0: sooner, but not before a minute from now)
  soon-now                        the countdown is over now: the song that plays is the last one
  soon-stop                       no countdown any more
  soon-change                     open the window of Starting soon in the player (Change…)
  break-start?minutes=N [&text=…] [&list=<list id> | list=]   a break (list= without an id: go on with what plays)
  break-more?minutes=N            more (or below 0: less) time
  break-text?text=…               another text for the viewers, also while it runs
  break-stop                      the user is back
  ending?do=last|fade|keep        one last song, fade out now, or keep playing after all

A list id is the list as the state file has it (view_to_json), as a JSON text; "" is All music for Starting soon.
"""

import json
import time

from ..core.soon import starts_at
from ..ui.stream import LONGEST_TEXT, MOST

SONGS = 8           # songs of Starting soon that the dock gets
SOON_MOST = 360     # minutes


def _id(view):
    from ..app import view_to_json
    return json.dumps(view_to_json(view), separators=(",", ":"))


def _view(app, text):
    """The list of an id, or a reason it's not there: (view, error)."""
    from ..app import view_from_json
    try:
        view = view_from_json(json.loads(text))
    except (ValueError, TypeError):
        return None, "that list isn't there"
    if not app._view_there(view):
        return None, "that list isn't there any more"
    return view, None


def lists(app):
    """[{id, name}]: All music, the playlists, the smart playlists and the smart lists."""
    from ..app import FAVOURITES, LIBRARY, SMART_VIEWS
    views = [LIBRARY, *app.playlists, *(("smart", name) for name in app.smart), FAVOURITES, *SMART_VIEWS]
    return [{"id": _id(view), "name": app._view_name(view)} for view in views if app._view_there(view)]


def _song(app, path, start=None):
    meta = app.meta.get(path) or {}
    return {"title": meta.get("title") or "?", "artist": meta.get("artist") or "", "at": start}


def _soon(app):
    soon = app.soon
    if soon is None:
        return None
    found = {"left": round(soon.left), "end": soon.end, "at": time.strftime("%H:%M", time.localtime(soon.end)),
             "done": soon.done, "name": soon.name, "songs": []}
    current = app.player.current
    if current is not None and not soon.done:
        began = time.time() - (app.player.position or 0)
        found["songs"].append({**_song(app, current, began), "now": True})
    if not soon.done:
        free = app.soon_free()[0]
        for start, path in soon.over_at(free)[1][:SONGS]:
            found["songs"].append(_song(app, path, start))
    return found


def read(app):
    choice = app.soon_choice
    chosen = choice.get("time", 15)
    breaks, ending = app.breaks, app.ending
    found = {
        "ok": True, "scanning": bool(app.scanning), "playing": app.player.is_playing,
        "soon": _soon(app),
        "break": breaks.on and {"left": round(breaks.left), "end": breaks.on["end"], "text": breaks.on["text"],
                                "back": time.strftime("%H:%M", time.localtime(breaks.on["end"])),
                                "music": app._view_name(breaks.view) if breaks.view is not None else ""},
        "ending": None,
        "chosen": {"soon": {"minutes": chosen if not isinstance(chosen, str) else None, "at": chosen if isinstance(chosen, str) else "",
                            "source": _id(choice["source"]) if app._view_there(choice["source"]) else _id(None),
                            "name": app._view_name(choice["source"]) if app._view_there(choice["source"]) else "All music"},
                   "break": {"minutes": breaks.choice["minutes"], "text": breaks.choice["text"],
                             "list": _id(breaks.choice["list"][0]) if breaks.choice["list"] and app._view_there(breaks.choice["list"][0]) else "",
                             "name": app._view_name(breaks.choice["list"][0]) if breaks.choice["list"] and app._view_there(breaks.choice["list"][0]) else ""}},
        "lists": lists(app)}
    if ending.on is not None:
        left = ending.left
        found["ending"] = {"how": "fade" if ending.on["fade"] == 0 else "last", "song": _song(app, ending.on["path"]),
                           "left": None if left is None else round(left)}
    return found


def act(app, command, p):
    """Returns None when it's done (the caller answers with the state), or {"ok": False, "error"}."""
    def number(name):
        try:
            return float(p[name])
        except (KeyError, ValueError):
            return None

    def wrong(text):
        return {"ok": False, "error": text}

    if command == "soon-start":
        if app._soon_plays() or app.breaks.on:
            return wrong("one is on already")
        if app.scanning:
            return wrong("the library is still loading")
        if "source" in p:
            view, error = _view(app, p["source"] or "null")
            if error:
                return wrong(error)
            app.soon_choice["source"] = view
        minutes, at = number("minutes"), p.get("at", "").strip()
        if at:
            end = starts_at(at)
            if end is None:
                return wrong("that isn't a time")
            minutes = (end - time.time()) / 60
            if not 1 <= minutes <= SOON_MOST:
                return wrong("that's too far away")
            app.soon_choice["time"] = at
        elif minutes is not None:
            if not 1 <= minutes <= SOON_MOST:
                return wrong("how many minutes?")
            app.soon_choice["time"] = int(minutes) if minutes == int(minutes) else minutes
        app._save_state()
        if not app.soon_now(minutes):
            return wrong("there's no music to play for it")
    elif command == "soon-more":
        minutes = number("minutes")
        if not app._soon_plays():
            return wrong("Starting soon isn't on")
        if minutes is None or not -60 <= minutes <= 120:
            return wrong("how many minutes?")
        if minutes < 0:
            minutes = max(minutes, (time.time() + 60 - app.soon.end) / 60)
            if minutes >= 0:
                return wrong("it's less than a minute already")
        app.soon_later(minutes)
    elif command == "soon-now":
        if not app._soon_plays():
            return wrong("Starting soon isn't on")
        soon = app.soon
        soon.end = time.time()
        soon.plan = []
        soon.off = 0.0
        app._soon_changed()
    elif command == "soon-change":
        app.root.after(1, app.open_soon)          # (its window waits for the user: not while the dock waits for an answer)
    elif command == "soon-stop":
        if app.soon is None:
            return wrong("Starting soon isn't on")
        app.stop_soon()
    elif command == "break-start":
        breaks = app.breaks
        if breaks.on:
            return wrong("a break is on already")
        minutes = number("minutes")
        if minutes is not None:
            if not 0 < minutes <= MOST:
                return wrong("how many minutes?")
            breaks.choice["minutes"] = int(minutes) if minutes == int(minutes) else minutes
        if "text" in p:
            breaks.choice["text"] = p["text"].strip()[:LONGEST_TEXT] or breaks.choice["text"]
        if "list" in p:
            if p["list"]:
                view, error = _view(app, p["list"])
                if error:
                    return wrong(error)
                breaks.choice["list"] = (view,)
            else:
                breaks.choice["list"] = None
        app._save_state()
        if not breaks.start():
            return wrong("not while your “starting soon” music plays")
    elif command == "break-more":
        minutes = number("minutes")
        breaks = app.breaks
        if not breaks.on:
            return wrong("there's no break")
        if minutes is None or not -60 <= minutes <= 60:
            return wrong("how many minutes?")
        if minutes < 0:
            breaks.on["end"] = max(time.time(), breaks.on["end"] + 60 * minutes)
            breaks._changed()
        else:
            breaks.more(minutes)
    elif command == "break-text":
        text = p.get("text", "").strip()[:LONGEST_TEXT]
        if not text:
            return wrong("type a text")
        breaks = app.breaks
        breaks.choice["text"] = text
        if breaks.on:
            breaks.on["text"] = text
            breaks._changed()
        app._save_state()
    elif command == "break-stop":
        if not app.breaks.on:
            return wrong("there's no break")
        app.breaks.stop()
    elif command == "ending":
        what = p.get("do", "")
        if what == "last":
            if not app.ending.last_song():
                return wrong("nothing is playing")
        elif what == "fade":
            if not app.ending.fade_out(3):
                return wrong("nothing is playing")
        elif what == "keep":
            app.ending.cancel()
        else:
            return wrong("do: last, fade or keep")
    else:
        return wrong("unknown command")
    return None


COMMANDS = {"soon-start", "soon-more", "soon-now", "soon-stop", "soon-change", "break-start", "break-more", "break-text", "break-stop", "ending"}
