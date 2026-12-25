"""Effects in OBS for other plugins, such as Stream helper: show a source for a while, turn on a filter, go to a scene and back,
play a video, change a text or a picture, mute a microphone, save a replay, put a marker in the recording, take a screenshot,
move a source somewhere, change a number of a filter (bit by bit), and ready-made effects that move a source (shake, zoom, …).
Also the virtual camera, and whether OBS records. They get this object with api.shared("obs", "effects") (None while this plugin is off).

It uses the connection of scenes.py. What has to be put back after an effect is kept in the settings ("undo") until it is, so
if OBS or the player stops halfway, it's put back the next time OBS is there. Two effects on the same thing wait for each other.
"""

import math
import random
import time

# The kinds of actions, see do(). (Their names here are those of the actions in Stream helper.)
KINDS = ("effect", "source", "filter", "scene", "media", "text", "mute", "replay", "marker", "picture", "place", "strength", "screenshot")
READY = {"shake": "Shake", "zoom": "Zoom in", "flip": "Upside down", "gray": "Black and white", "spin": "Spin", "small": "Very small"}
STEP = 33                       # ms between two frames of a moving effect
EASE = 0.4                      # seconds to go there and back
LONGEST = 600                   # seconds an effect can last
MEDIA_LONGEST = 300             # seconds before a video is hidden, if OBS doesn't tell that it ended
SOURCE_NAMES = {"": "Song", "countdown": "Countdown", "big": "Big song", "queue": "Queue", "alert": "Alerts", "events": "Stream helper alerts",
                "leaguealerts": "League alerts", "eventlist": "Event list", "chat": "Chat", "chatone": "Chat, one at a time", "poll": "Polls",
                "wall": "Emote wall", "league": "League", "credits": "Credits", "slides": "Slideshow", "clips": "Clips"}
OPEN = 3.0                      # seconds: OBS asks for an open source a few times a second
GRAY = "Stream helper: black and white"     # the name of the filter that it adds for a while
TEXT_KINDS = ("text_gdiplus", "text_ft2_source")
PICTURE_KINDS = ("image_source",)
SLIDE = 50                      # ms between two steps of a filter's number going somewhere
MEDIA_KINDS = ("ffmpeg_source", "vlc_source")
AGAIN = 60                      # seconds between two looks at what OBS has, while someone uses effects
MOVED = ("positionX", "positionY", "rotation", "scaleX", "scaleY", "boundsWidth", "boundsHeight")


def turned(x, y, degrees):
    a = math.radians(degrees)
    return x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)


def eased(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


class Effects:
    kinds, ready_made = KINDS, READY

    def __init__(self, plugin):
        self.plugin, self.api = plugin, plugin.api
        self.wanted = set()             # the plugins that want the connection
        self.known = {"scenes": [], "items": {}, "inputs": {}, "filters": {}, "canvas": (1920, 1080)}
        self._waiting = {}              # id of a request -> done(ok, data)
        self._busy = {}                 # what an effect is busy with -> [what waits for it]
        self._ending = {}               # name of a video -> what to do when it ends
        self._number = 0
        self._looks = 0                 # (one round of looking at a time)
        self.listening = set()          # the plugins that want to know how loud a source is (see level)
        self.mutes = {}                 # name of a source -> is it muted? (as far as known)
        self._asked_mute = set()
        self.recording = None           # does OBS record? (None: not known)
        self.vcam_on = None             # is the virtual camera on? (None: not known)

    # ------------------------------------------------------------ for other plugins
    @property
    def connected(self):
        return self.plugin.scenes.state == "connected"

    def use(self, owner, wanted=True):
        """Does this plugin have effects in OBS? Then the connection is made, also if nothing else needs it."""
        (self.wanted.add if wanted else self.wanted.discard)(owner)
        self.plugin.scenes.update()

    def listen(self, owner, on=True):
        """Does this plugin want level()? (OBS then sends how loud the sources are, about 20 times a second.) It needs the connection
        too: see use()."""
        (self.listening.add if on else self.listening.discard)(owner)
        connection = self.plugin.scenes.connection
        if connection is not None:
            connection.meters(bool(self.listening))

    @property
    def scene(self):
        """The scene that's on in OBS, or None."""
        return self.plugin.scenes.now if self.connected else None

    def open_sources(self):
        """The sources of this plugin that OBS has open now (in a scene that's on, or kept open): {key: name}. A key is the page
        ("chat", "alert", …), with "#" and the box for the other boxes of alerts ("alert#2")."""
        now, found = time.monotonic(), {}
        for key, at in list(self.plugin.server.asked.items()):
            if now - at < OPEN:
                found[key] = self.source_name(key)
        return found

    def source_name(self, key):
        page, _, box = key.partition("#")
        name = SOURCE_NAMES.get(page, page)
        if box:
            named = (self.plugin.server.box_names.get(page) or {}).get(box)
            name += f" box {box}" + (f" · {named}" if named and named != box else "")
        return name

    def muted(self, name, done):
        """Ask OBS: is this source muted? done(True, False or None if it isn't known)."""
        self._ask("GetInputMute", lambda ok, answer: done(bool(answer["inputMuted"]) if ok else None), inputName=name)

    def mics(self):
        """The microphones in OBS (as known after look())."""
        return [name for name, kind in self.known["inputs"].items() if "input_capture" in kind]

    def sounds(self):
        """The sources in OBS that can be heard (microphones, desktop and app audio, and what OBS told the level of): for level()."""
        connection = self.plugin.scenes.connection
        heard = set(getattr(connection, "levels", None) or ())
        return [name for name, kind in self.known["inputs"].items()
                if kind.startswith(("wasapi_", "pulse_", "coreaudio_", "alsa_", "jack_")) or name in heard]

    def level(self, name):
        """(How loud this source is now, 0 to 1, or None if that isn't known; is it muted, None: not known yet.) Needs listen()."""
        connection = self.plugin.scenes.connection
        if connection is None or not self.connected or time.monotonic() - connection.levels_at > 1.0:
            return None, None
        if name not in self.mutes and name not in self._asked_mute:
            self._asked_mute.add(name)
            self._ask("GetInputMute", lambda ok, answer: ok and self.mutes.__setitem__(name, bool(answer["inputMuted"])), inputName=name)
        return connection.levels.get(name), self.mutes.get(name)

    def look(self, done=None):
        """Ask OBS what it has: then known is {"scenes": [names], "items": {scene: [(source, its kind)]}, "inputs": {name: kind},
        "filters": {source: [names]}, "canvas": (width, height)}, and done()."""
        if not self.connected:
            if done is not None:
                self.api.after(0, done)
            return
        found = {"scenes": list(self.plugin.scenes.names), "items": {}, "inputs": {}, "filters": {}, "canvas": self.known["canvas"]}
        left = [1]

        def one_less():
            left[0] -= 1
            if not left[0]:
                self.known = found
                if done is not None:
                    done()

        def asked(kind, data, then):
            left[0] += 1
            self._ask(kind, lambda ok, answer: (then(answer) if ok else None, one_less()), **data)

        def video(answer):
            found["canvas"] = (answer["baseWidth"], answer["baseHeight"])

        def inputs(answer):
            for one in answer["inputs"]:
                found["inputs"][one["inputName"]] = one.get("unversionedInputKind") or one.get("inputKind") or ""
                filters(one["inputName"])

        def filters(source):
            if source not in found["filters"]:
                found["filters"][source] = []
                asked("GetSourceFilterList", {"sourceName": source}, lambda answer: found["filters"][source].extend(
                    f["filterName"] for f in answer["filters"] if f["filterName"] != GRAY))

        def items(scene):
            def got(answer):
                found["items"][scene] = [(item["sourceName"], item.get("inputKind") or "") for item in answer["sceneItems"]][::-1]
                for item in answer["sceneItems"]:
                    filters(item["sourceName"])
            asked("GetSceneItemList", {"sceneName": scene}, got)
        asked("GetVideoSettings", {}, video)
        asked("GetInputList", {}, inputs)
        for scene in found["scenes"]:
            items(scene)
            filters(scene)
        one_less()

    def texts(self):
        return [name for name, kind in self.known["inputs"].items() if kind.startswith(TEXT_KINDS)]

    def pictures(self):
        return [name for name, kind in self.known["inputs"].items() if kind.startswith(PICTURE_KINDS)]

    def numbers(self, source, filter_, done):
        """done({name: what it is now}): the numbers in the settings of this filter (with those it has as standard), {} if
        it isn't there."""
        def got(ok, answer):
            if not ok:
                done({})
                return
            now = answer.get("filterSettings") or {}

            def standard(ok, defaults):
                found = {**((defaults or {}).get("defaultFilterSettings") or {} if ok else {}), **now}
                done({key: value for key, value in sorted(found.items()) if isinstance(value, (int, float)) and not isinstance(value, bool)})
            self._ask("GetSourceFilterDefaultSettings", standard, filterKind=answer.get("filterKind", ""))
        self._ask("GetSourceFilter", got, sourceName=source, filterName=filter_)

    def states(self, names, done):
        """Ask OBS whether these sources are muted (see mutes), and whether it records; then done()."""
        left = [2 + len(names)]          # each name, the recording, and the end of this

        def one_less(*_):
            left[0] -= 1
            if not left[0]:
                done()
        for name in names:
            self._ask("GetInputMute", lambda ok, answer, name=name: (ok and self.mutes.__setitem__(name, bool(answer["inputMuted"])),
                                                                     one_less()), inputName=name)
        self._ask("GetRecordStatus", lambda ok, answer: (ok and setattr(self, "recording", bool(answer["outputActive"])), one_less()))
        one_less()

    def add_source(self, name, kind, settings, transform=None, done=lambda problem: None):
        """Put a new source (hidden) in the scene that's on: kind such as "image_source" or "color_source_v3"; transform: where (see
        SetSceneItemTransform). done(problem): "" if it's there."""
        def scene(ok, answer):
            if not ok:
                done(str(answer))
                return
            where = answer["currentProgramSceneName"]

            def added(ok, answer):
                if not ok:
                    done(f"there's a source called “{name}” already" if "exist" in str(answer).lower() else str(answer))
                    return
                if transform:
                    self._ask("SetSceneItemTransform", sceneName=where, sceneItemId=answer["sceneItemId"], sceneItemTransform=transform)
                done("")
            self._ask("CreateInput", added, sceneName=where, inputName=name, inputKind=kind, inputSettings=settings, sceneItemEnabled=False)
        self._ask("GetCurrentProgramScene", scene)

    def vcam(self, how="toggle", done=lambda problem: None):
        """The virtual camera: how is "on", "off" or "toggle"."""
        kind = {"on": "StartVirtualCam", "off": "StopVirtualCam"}.get(how, "ToggleVirtualCam")

        def told(ok, answer):
            if ok and kind == "ToggleVirtualCam":
                self.vcam_on = bool(answer.get("outputActive"))
            done("" if ok else str(answer))
        self._ask(kind, told)

    def do(self, action, done=lambda problem: None):
        """action: {"do": one of KINDS, and what that needs (see below)}, with the {words} filled in already. done(problem) once it
        started, "" if it did.
            effect  look (of READY), scene, source, seconds
            source  scene, source, show (True: show it, False: hide it, "toggle": the other way round), seconds (0: it stays like that)
            filter  source, filter, on, seconds
            scene   scene, seconds (0: it stays)
            media   scene, source: play the video from the start, and hide it once it's over
            text    source, text, seconds
            mute    source, seconds
            replay  -
            marker  text
            picture source (an image source), file (its path), seconds
            place   scene, source, x, y (where its middle goes, 0 to 1 of the canvas), size (1: as it is), glide (or at once), seconds
            strength  source, filter, setting (a number in its settings), value, over (seconds to get there), seconds
            screenshot  source ("": the scene that's on), path (a PNG that OBS writes)"""
        if not self.connected:
            self.api.after(0, lambda: done("OBS isn't connected"))
            return
        getattr(self, "_" + action["do"])(action, done)

    def problem(self, action):
        """Why it can't be done, as far as known tells: something in it isn't in OBS (anymore). Or ""."""
        known = self.known
        if not known["scenes"]:
            return ""                   # (not read yet)
        names = {*known["inputs"], *known["scenes"], *(name for items in known["items"].values() for name, kind in items)}
        if action.get("scene") and action["scene"] not in known["scenes"]:
            return f"the scene {action['scene']} isn't in OBS"
        if action.get("source") and action["source"] not in names:
            return f"“{action['source']}” isn't in OBS"
        if action.get("filter") and action["filter"] not in known["filters"].get(action["source"], ()):
            return f"“{action['source']}” has no filter {action['filter']} in OBS"
        return ""

    def put_back(self):
        """Put back what effects that stopped halfway changed. Returns how many there were."""
        undo = list(self.plugin.settings["undo"])
        for one in undo:
            self._ask(one["kind"], **one["data"])
        self.plugin.change(undo=[])
        return len(undo)

    # ------------------------------------------------------------ talking to OBS
    def _ask(self, kind, done=None, **data):
        connection = self.plugin.scenes.connection
        if connection is None or not self.connected:
            if done is not None:
                self.api.after(0, lambda: done(False, "OBS isn't connected"))
            return
        number = connection.request(kind, data, done is not None)
        if done is not None:
            self._waiting[number] = done

    def answered(self, number, ok, data):
        """(From scenes.py.)"""
        done = self._waiting.pop(number, None)
        if done is not None:
            done(ok, data if ok else data or "OBS said no")

    def lost(self):
        for done in list(self._waiting.values()):
            done(False, "OBS isn't connected")
        self._waiting.clear()
        self._busy.clear()
        self.mutes.clear()
        self._asked_mute.clear()
        self.recording = self.vcam_on = None

    def found(self):
        """OBS is there (again)."""
        connection = self.plugin.scenes.connection
        if connection is not None:
            connection.meters(bool(self.listening))
        if self.plugin.settings["undo"]:
            self.api.log(f"OBS: put back {self.put_back()} effects that stopped halfway")
        self._looks += 1
        self._look_again(self._looks)
        self._ask("GetRecordStatus", lambda ok, answer: ok and setattr(self, "recording", bool(answer["outputActive"])))
        self._ask("GetVirtualCamStatus", lambda ok, answer: ok and setattr(self, "vcam_on", bool(answer["outputActive"])))

    def _look_again(self, round_):
        if round_ == self._looks and self.connected:
            if self.wanted:
                self.look()
            self.api.after(AGAIN * 1000, lambda: self._look_again(round_))

    def media_ended(self, name):
        then = self._ending.pop(name, None)
        if then is not None:
            then()

    # ------------------------------------------------------------ one at a time
    def _turn(self, what, start):
        """start(over) when nothing else is busy with what; over() when it's done."""
        if what in self._busy:
            self._busy[what].append(start)
            return
        self._busy[what] = []

        def over():
            waiting = self._busy.get(what)
            if waiting:
                waiting.pop(0)(over)
            else:
                self._busy.pop(what, None)
        start(over)

    def _remember(self, kind, data):
        """Something to put back. Returns its number, for _forget()."""
        self._number += 1
        self.plugin.change(undo=[*self.plugin.settings["undo"], {"n": f"{time.time()}-{self._number}", "kind": kind, "data": data}])
        return self.plugin.settings["undo"][-1]["n"]

    def _forget(self, n):
        self.plugin.change(undo=[one for one in self.plugin.settings["undo"] if one["n"] != n])

    def _undo(self, n):
        """Put it back now. (While OBS isn't there, it stays in the list: then it's put back once it is.)"""
        one = next((one for one in self.plugin.settings["undo"] if one["n"] == n), None)
        if one is not None and self.connected:
            self._ask(one["kind"], **one["data"])
            self._forget(n)

    def _back_later(self, seconds, kind, data, over=None):
        """After seconds, ask OBS for kind with data, which puts it back."""
        n = self._remember(kind, data)

        def back():
            self._undo(n)
            if over is not None:
                over()
        self.api.after(int(min(seconds, LONGEST) * 1000), back)

    def _item(self, action, then, done):
        """then(scene, id of the source in it)."""
        scene = action.get("scene") or self.plugin.scenes.now or ""

        def got(ok, answer):
            if ok:
                then(scene, answer["sceneItemId"])
            else:
                done(f"“{action['source']}” isn't in the scene {scene}")
        self._ask("GetSceneItemId", got, sceneName=scene, sourceName=action["source"])

    @staticmethod
    def _told(done):
        return lambda ok, answer: done("" if ok else str(answer))

    # ------------------------------------------------------------ the kinds
    def _source(self, action, done):
        def start(scene, item):
            def go(over):
                def was(ok, answer):
                    if not ok:
                        over()
                        done(str(answer))
                        return
                    data = {"sceneName": scene, "sceneItemId": item}
                    self._ask("SetSceneItemEnabled", self._told(done), **data, sceneItemEnabled=not answer["sceneItemEnabled"] if action["show"] == "toggle" else bool(action["show"]))
                    if action["seconds"]:
                        self._back_later(action["seconds"], "SetSceneItemEnabled", {**data, "sceneItemEnabled": answer["sceneItemEnabled"]}, over)
                    else:
                        over()
                self._ask("GetSceneItemEnabled", was, sceneName=scene, sceneItemId=item)
            self._turn(("item", scene, item), go)
        self._item(action, start, done)

    def _filter(self, action, done):
        data = {"sourceName": action["source"], "filterName": action["filter"]}

        def go(over):
            def was(ok, answer):
                if not ok:
                    over()
                    done(f"“{action['source']}” has no filter {action['filter']}")
                    return
                self._ask("SetSourceFilterEnabled", self._told(done), **data, filterEnabled=bool(action["on"]))
                if action["seconds"]:
                    self._back_later(action["seconds"], "SetSourceFilterEnabled", {**data, "filterEnabled": answer["filterEnabled"]}, over)
                else:
                    over()
            self._ask("GetSourceFilter", was, **data)
        self._turn(("filter", action["source"], action["filter"]), go)

    def _scene(self, action, done):
        scenes, name = self.plugin.scenes, action["scene"]

        def go(over):
            before = scenes.now
            scenes.quiet = name             # (the music stays as it is)
            self._ask("SetCurrentProgramScene", self._told(done), sceneName=name)
            if not action["seconds"] or not before or before == name:
                over()
                return

            def back():
                if scenes.now == name:      # (not if the user went somewhere else meanwhile)
                    scenes.quiet = before
                    self._ask("SetCurrentProgramScene", sceneName=before)
                over()
            self.api.after(int(min(action["seconds"], LONGEST) * 1000), back)
        self._turn(("scene",), go)

    def _media(self, action, done):
        def start(scene, item):
            def go(over):
                data = {"sceneName": scene, "sceneItemId": item}
                self._ask("SetSceneItemEnabled", **data, sceneItemEnabled=True)
                self._ask("TriggerMediaInputAction", self._told(done), inputName=action["source"],
                          mediaAction="OBS_WEBSOCKET_MEDIA_INPUT_ACTION_RESTART")
                n = self._remember("SetSceneItemEnabled", {**data, "sceneItemEnabled": False})
                once = []

                def hide():
                    if once:
                        return
                    once.append(1)
                    self._ending.pop(action["source"], None)
                    self._undo(n)
                    over()
                self._ending[action["source"]] = hide
                self.api.after(MEDIA_LONGEST * 1000, hide)
            self._turn(("item", scene, item), go)
        self._item(action, start, done)

    def _text(self, action, done):
        name = action["source"]

        def go(over):
            def was(ok, answer):
                if not ok:
                    over()
                    done(f"There's no text {name} in OBS")
                    return
                self._ask("SetInputSettings", self._told(done), inputName=name, inputSettings={"text": action["text"]})
                if action["seconds"]:
                    self._back_later(action["seconds"], "SetInputSettings", {"inputName": name, "inputSettings": {
                        "text": answer["inputSettings"].get("text", "")}}, over)
                else:
                    over()
            self._ask("GetInputSettings", was, inputName=name)
        self._turn(("input", name), go)

    def _mute(self, action, done):
        name = action["source"]

        def go(over):
            def was(ok, answer):
                if not ok:
                    over()
                    done(f"There's no sound {name} in OBS")
                    return
                self._ask("SetInputMute", self._told(done), inputName=name, inputMuted=True)
                self._back_later(action["seconds"] or 5, "SetInputMute", {"inputName": name, "inputMuted": answer["inputMuted"]}, over)
            self._ask("GetInputMute", was, inputName=name)
        self._turn(("mute", name), go)

    def _replay(self, action, done):
        self._ask("SaveReplayBuffer", lambda ok, answer: done("" if ok else "The replay buffer isn't on in OBS"))

    def _marker(self, action, done):
        self._ask("CreateRecordChapter", lambda ok, answer: done("" if ok else "OBS isn't recording, or not as Hybrid MP4 (OBS 30.2 or newer)"),
                  **({"chapterName": action["text"][:100]} if action.get("text") else {}))

    def _picture(self, action, done):
        name = action["source"]

        def go(over):
            def was(ok, answer):
                if not ok:
                    over()
                    done(f"There's no picture {name} in OBS")
                    return
                self._ask("SetInputSettings", self._told(done), inputName=name, inputSettings={"file": action["file"]})
                if action["seconds"]:
                    self._back_later(action["seconds"], "SetInputSettings", {"inputName": name, "inputSettings": {
                        "file": answer["inputSettings"].get("file", "")}}, over)
                else:
                    over()
            self._ask("GetInputSettings", was, inputName=name)
        self._turn(("input", name), go)

    def _screenshot(self, action, done):
        source = action.get("source") or self.plugin.scenes.now or ""
        if not source:
            self.api.after(0, lambda: done("OBS didn't say which scene is on"))
            return
        self._ask("SaveSourceScreenshot", lambda ok, answer: done("" if ok else f"no screenshot of {source}: {answer}"),
                  sourceName=source, imageFormat="png", imageFilePath=action["path"])

    def _strength(self, action, done):
        data = {"sourceName": action["source"], "filterName": action["filter"]}
        key, seconds = action["setting"], min(float(action["seconds"] or 0), LONGEST)
        over_time = max(0.0, min(float(action.get("over") or 0), 30.0))

        def go(over):
            def was(ok, answer):
                if not ok:
                    over()
                    done(f"“{action['source']}” has no filter {action['filter']}")
                    return
                now = answer.get("filterSettings") or {}

                def standard(ok, defaults):
                    first = now.get(key, ((defaults or {}).get("defaultFilterSettings") or {}).get(key) if ok else None)
                    if not isinstance(first, (int, float)) or isinstance(first, bool):
                        over()
                        done(f"the filter {action['filter']} has no number “{key}”")
                        return
                    whole = isinstance(first, int)

                    def put(value):
                        self._ask("SetSourceFilterSettings", **data, filterSettings={key: round(value) if whole else value}, overlay=True)
                    n = self._remember("SetSourceFilterSettings", {**data, "filterSettings": {key: first}, "overlay": True}) if seconds else None
                    done("")

                    def there():
                        if n is None:
                            over()
                            return

                        def back():
                            self._slide(put, float(action["value"]), first, over_time, lambda: (self._undo(n), over()))
                        self.api.after(int(seconds * 1000), back)
                    self._slide(put, first, float(action["value"]), over_time, there)
                self._ask("GetSourceFilterDefaultSettings", standard, filterKind=answer.get("filterKind", ""))
            self._ask("GetSourceFilter", was, **data)
        self._turn(("strength", action["source"], action["filter"]), go)

    def _slide(self, put, start, end, seconds, then):
        """put(value) from start to end, bit by bit in seconds, then then()."""
        if seconds <= 0:
            put(end)
            then()
            return
        began = time.monotonic()

        def step():
            t = (time.monotonic() - began) / seconds
            if not self.connected:
                then()
                return
            put(start + (end - start) * eased(t))
            if t >= 1:
                then()
            else:
                self.api.after(SLIDE, step)
        step()

    def _place(self, action, done):
        self._effect({**action, "look": "place"}, done)

    # ------------------------------------------------------------ ready-made effects
    def _effect(self, action, done):
        if action["look"] == "gray":
            self._gray(action, done)
            return

        def start(scene, item):
            def go(over):
                def was(ok, answer):
                    if not ok:
                        over()
                        done(str(answer))
                        return
                    first = answer["sceneItemTransform"]
                    data = {"sceneName": scene, "sceneItemId": item}
                    n = self._remember("SetSceneItemTransform", {**data, "sceneItemTransform": {k: first[k] for k in MOVED if k in first}})
                    done("")
                    self._move(action, first, data, n, over)
                self._ask("GetSceneItemTransform", was, sceneName=scene, sceneItemId=item)
            self._turn(("item", scene, item), go)
        self._item(action, start, done)

    def _move(self, action, first, data, n, over):
        """Frame after frame, and then back as it was."""
        look, seconds = action["look"], max(1.0, min(float(action["seconds"] or 3), LONGEST))
        stays = look == "place" and not action["seconds"]       # (it stays there: nothing to put back)
        glide = action.get("glide", True)
        bounds = first.get("boundsType", "OBS_BOUNDS_NONE") != "OBS_BOUNDS_NONE"
        wide, high = (first["boundsWidth"], first["boundsHeight"]) if bounds else (first["width"], first["height"])
        align, rotation = first.get("alignment", 5), first.get("rotation", 0.0)
        across = 0.0 if align & 1 else 1.0 if align & 2 else 0.5
        down = 0.0 if align & 4 else 1.0 if align & 8 else 0.5
        offset = ((0.5 - across) * wide, (0.5 - down) * high)          # from where it's placed to its middle
        dx, dy = turned(*offset, rotation)
        middle = (first["positionX"] + dx, first["positionY"] + dy)
        canvas = self.known["canvas"]
        began = time.monotonic()

        def frame(size=1.0, turn=0.0, to=None, shake=(0.0, 0.0)):
            centre = to or middle
            ox, oy = turned(offset[0] * size, offset[1] * size, rotation + turn)
            now = {"positionX": centre[0] - ox + shake[0], "positionY": centre[1] - oy + shake[1], "rotation": (rotation + turn) % 360}
            if bounds:
                now.update(boundsWidth=max(1.0, wide * size), boundsHeight=max(1.0, high * size))
            else:
                now.update(scaleX=first["scaleX"] * size, scaleY=first["scaleY"] * size)
            self._ask("SetSceneItemTransform", **data, sceneItemTransform=now)

        def step():
            if not self.connected:
                over()
                return
            t = time.monotonic() - began
            if look == "place":
                to = (canvas[0] * float(action["x"]), canvas[1] * float(action["y"]))
                size = max(0.05, min(float(action["size"]), 10.0))
                there = 1.0 if not glide or stays and t >= EASE else eased(t / EASE) * (1.0 if stays else eased((seconds - t) / EASE))
                if t < seconds:
                    frame(size=1 + (size - 1) * there, to=(middle[0] + (to[0] - middle[0]) * there, middle[1] + (to[1] - middle[1]) * there))
                if stays and (not glide or t >= EASE):
                    self._forget(n)
                    over()
                    return
                if t < seconds and (not glide or EASE <= t < seconds - EASE):       # (it stays there a while: OBS needn't hear it every frame)
                    self.api.after(max(STEP, int(((seconds if not glide else seconds - EASE) - t) * 1000)), step)
                    return
            if t >= seconds:
                self._undo(n)
                over()
                return
            there = eased(t / EASE) * eased((seconds - t) / EASE)      # 0 → 1, a while 1, → 0
            if look == "shake":
                strength = canvas[0] / 80 * min(1.0, (seconds - t) / EASE)
                frame(shake=(random.uniform(-strength, strength), random.uniform(-strength, strength)))
            elif look == "zoom":
                frame(size=1 + 0.6 * there)
            elif look == "flip":
                frame(turn=180 * there)
            elif look == "spin":
                frame(turn=360 * eased(t / seconds))
            elif look == "small":
                size = 1 - 0.7 * there
                corner = (canvas[0] - abs(wide) * 0.15 - canvas[0] / 40, canvas[1] - abs(high) * 0.15 - canvas[1] / 40)
                frame(size=size, to=(middle[0] + (corner[0] - middle[0]) * there, middle[1] + (corner[1] - middle[1]) * there))
            self.api.after(STEP, step)
        step()

    def _gray(self, action, done):
        source = action["source"]

        def go(over):
            def made(ok, answer):
                if not ok and "exists" not in str(answer).lower():
                    over()
                    done(str(answer))
                    return
                self._ask("SetSourceFilterEnabled", sourceName=source, filterName=GRAY, filterEnabled=True)
                done("")
                self._back_later(action["seconds"] or 3, "RemoveSourceFilter", {"sourceName": source, "filterName": GRAY}, over)
            self._ask("CreateSourceFilter", made, sourceName=source, filterName=GRAY, filterKind="color_filter_v2",
                      filterSettings={"saturation": -1.0})
        self._turn(("gray", source), go)
