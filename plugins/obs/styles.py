"""Styles to choose from: CSS for all pages together (the song, the countdown, the queue, the big screen and alerts). The user's own
CSS comes on top of it. They can keep theirs as a style too; those are files in the plugin's data folder.
"""

import json
import os
import re
import time

PARTS = ("song", "countdown", "queue", "big", "alert")
MOST = 300_000              # characters in the file of a style
KIND = "music-player-obs-style"
_IMPORT = re.compile(r"@import\s+(?:url\([^)]*\)|\"[^\"]*\"|'[^']*')[^;]*;")

_GLASS = """
body { --text: #fff; --soft: #ffffffd0; --accent: #fff; }
#panel { background: linear-gradient(135deg, rgb(255 255 255 / .28), rgb(255 255 255 / .12)); border: .15rem solid rgb(255 255 255 / .5);
         border-radius: 2.4rem; padding-top: 1rem; padding-bottom: 1rem; text-shadow: 0 .1rem .4rem rgb(0 0 0 / .45); }
#bar { background: rgb(255 255 255 / .28); }
"""
_MINIMAL = """
#panel { background: none; border-radius: 0; border-left: .4rem solid var(--accent); text-shadow: 0 .1rem .3rem #000, 0 0 .8rem #000c; }
body.right #panel { border-left: none; border-right: .4rem solid var(--accent); }
"""
_RETRO = """
body { font-family: "Lucida Console", "Courier New", monospace; --text: #fff; --soft: #c9d2ff; --accent: #ffd23f; }
#panel { background: #10183c; border: .5rem solid #fff; border-radius: .8rem; box-shadow: 0 0 0 .4rem #10183c; margin: .6rem; padding-top: .7rem; padding-bottom: .7rem; }
#bar, #done { border-radius: 0; }
"""
_NEON = """
body { --text: #fff; --soft: #bfefff; --accent: #ff4fd8; }
#panel { background: rgb(10 6 24 / .93); border: .25rem solid #35e0ff; border-radius: 1.2rem; padding-top: .9rem; padding-bottom: .9rem;
         box-shadow: 0 0 1rem #35e0ffc0, inset 0 0 1.4rem #35e0ff40; }
#done { box-shadow: 0 0 1rem var(--accent); }
"""
_SPIN = """
#cover { border-radius: 50%; animation: turn 9s linear infinite;
         mask: radial-gradient(circle, #0000 5.5%, #000 6.2%); }
body.paused #cover { animation-play-state: paused; }
@keyframes turn { to { transform: rotate(1turn); } }
"""

# id -> (name, about, {part: css})
READY = {
    "standard": ("Standard", "The look from before", {}),
    "glass": ("Glass", "See-through, with light edges", {
        "song": _GLASS + "#cover { border-radius: 1.4rem; }\nbody.words #panel { background: none; border: none; }\n",
        "countdown": _GLASS,
        "queue": _GLASS + ".cover { border-radius: 1rem; }\n",
        "alert": _GLASS + "#panel { border-color: var(--own); }\nbody:not(.rare) #text b { color: #fff; }\n",
        "big": """
body { --text: #fff; --soft: #ffffffd0; --accent: #fff; }
#back div { filter: blur(5rem) brightness(.6) saturate(1.3); }
#panel { inset: 14rem 11rem; padding: 0 9rem; border-radius: 5rem; border: .3rem solid rgb(255 255 255 / .4);
         background: linear-gradient(135deg, rgb(255 255 255 / .2), rgb(255 255 255 / .07)); }
#cover { width: 56rem; height: 56rem; }
#title { font-size: 6.4rem; }
"""}),
    "minimal": ("Minimal", "A line, no background", {
        "song": _MINIMAL + "#cover { border-radius: .2rem; }\nbody.words #panel { padding-left: 1.4rem; }\n"
                           "body.words.right #panel { padding-right: 1.4rem; }\n",
        "countdown": _MINIMAL,
        "queue": _MINIMAL + ".cover { border-radius: .1rem; }\n",
        "alert": "#panel { background: none; border: none; border-left: .4rem solid var(--own); border-radius: 0; "
                 "text-shadow: 0 .1rem .3rem #000, 0 0 .8rem #000c; }\n#picture { border-radius: .2rem; }\n"
                 "body.rare #panel { box-shadow: none; }\n",
        "big": """
#cover { border-radius: 0; box-shadow: none; width: 54rem; height: 54rem; }
#words { border-left: .8rem solid var(--accent); padding-left: 6rem; }
body.alone #words { border: none; }
#bar { height: .6rem; }
#time { font-weight: 300; }
"""}),
    "retro": ("Retro game", "Like the text box of an old RPG", {
        "song": _RETRO + "#cover { border-radius: 0; }\n#title { font-size: 2.3rem; }\n#artist { font-size: 1.6rem; }\n"
                         "body.words #panel { padding: 1rem 1.6rem; }\nbody.words #words { text-shadow: none; }\n",
        "countdown": _RETRO + "#time { font-size: 6rem; }\n",
        "queue": _RETRO + "#panel { width: calc(100vw - 1.2rem); }\n.cover, .song { border-radius: 0; }\n"
                          "#title { font-size: 1.8rem; }\n.name { font-size: 1.5rem; }\n.who, #how, #more { font-size: 1.2rem; }\n",
        "alert": _RETRO + "#panel { margin: 2rem; padding: 1rem 2rem 1rem 1rem; }\n#picture { border-radius: 0; }\n"
                          "#title { font-size: 2.2rem; }\n#text { font-size: 1.5rem; }\nbody.small #title { font-size: 1.6rem; }\n"
                          "body.small #text { font-size: 1.3rem; }\n",
        "big": """
body { font-family: "Lucida Console", "Courier New", monospace; --text: #fff; --soft: #c9d2ff; --accent: #ffd23f; }
#back, body.color #back { background: #060a1e; }
#back div { filter: brightness(.25) saturate(.8) blur(5rem); }
#panel { inset: 15rem 11rem; padding: 0 8rem; background: #10183c; border: 1.2rem solid #fff; border-radius: 1.6rem;
         box-shadow: 0 0 0 1rem #10183c; }
#cover { width: 54rem; height: 54rem; border-radius: 0; box-shadow: none; border: .6rem solid #fff; }
#title { font-size: 5.4rem; }
#artist { font-size: 3.4rem; }
#time { font-size: 15rem; }
#bar, #done { border-radius: 0; }
"""}),
    "neon": ("Neon", "Glowing edges and letters", {
        "song": _NEON + "#title { text-shadow: 0 0 .9rem #ff4fd8; }\nbody.words #panel { padding: .8rem 1.6rem; }\n",
        "countdown": _NEON + "#time { text-shadow: 0 0 1.6rem #ff4fd8; }\n",
        "queue": _NEON + "#title { text-shadow: 0 0 .9rem #ff4fd8; }\n",
        "alert": _NEON + "#title { text-shadow: 0 0 .9rem var(--own); }\n",
        "big": """
body { --text: #fff; --soft: #bfefff; --accent: #ff4fd8; }
#back, body.color #back { background: #0a0618; }
#back div { filter: blur(6rem) brightness(.3) saturate(1.6); }
#cover { border: .6rem solid #35e0ff; box-shadow: 0 0 6rem #35e0ffb0; }
#title { text-shadow: 0 0 3rem #ff4fd8; }
#time { text-shadow: 0 0 5rem #ff4fd8; }
#done { box-shadow: 0 0 3rem var(--accent); }
"""}),
    "record": ("Record", "The cover turns like a record", {
        "song": "body { --accent: #e8b04a; }\n#panel { background: rgb(24 20 18 / .95); border-radius: 8rem; padding-right: 4rem; }\n"
                "body.right #panel { padding: 1.2rem 1.2rem 1.2rem 4rem; }\nbody.card #panel { border-radius: 3rem; padding: 1.6rem; }\n"
                "body.words #panel { background: none; padding: 0 .8rem; }\n" + _SPIN,
        "countdown": "body { --accent: #e8b04a; }\n#panel { background: rgb(24 20 18 / .95); border-radius: 9rem; "
                     "padding-left: 5rem; padding-right: 5rem; }\n",
        "queue": "body { --accent: #e8b04a; }\n#panel { background: rgb(24 20 18 / .95); border-radius: 3rem; }\n"
                 "body.line #panel { border-radius: 4rem; padding-left: 2.6rem; padding-right: 2.6rem; }\n"
                 ".cover, body.line .cover { border-radius: 50%; mask: radial-gradient(circle, #0000 8%, #000 9.5%); }\n",
        "alert": "body { --accent: #e8b04a; }\n#panel { background: rgb(24 20 18 / .95); border-radius: 8rem; }\n"
                 "#picture { border-radius: 50%; }\n",
        "big": "body { --accent: #e8b04a; }\n" + _SPIN + """
#cover { box-shadow: none; }
"""}),
}


def with_own(style, own):
    """The CSS of a style with the user's on top. (@import only works at the very start.)"""
    first = _IMPORT.findall(own)
    return "\n".join([*first, style, _IMPORT.sub("", own) if first else own]).strip("\n") if style.strip() else own


class Styles:
    """The user's own ones: [{"file", "name", "made", "css": {part: css}, "source": {part: what they typed}}]."""

    def __init__(self, api):
        self.api = api
        self.folder = os.path.join(api.data_dir, "styles")
        self.mine = {}              # "my:file" -> one of those
        try:
            files = sorted(f for f in os.listdir(self.folder) if f.endswith(".json"))
        except OSError:
            files = []
        for file in files:
            try:
                self.mine["my:" + file] = self._read(os.path.join(self.folder, file))
            except (OSError, ValueError) as exc:
                self.api.log(f"can't read the style {file}: {exc}")

    @staticmethod
    def _read(path):
        with open(path, encoding="utf-8") as f:
            text = f.read(MOST + 1)
        if len(text) > MOST:
            raise ValueError("it's too large")
        data = json.loads(text)
        if not isinstance(data, dict) or data.get("kind") != KIND or not isinstance(data.get("css"), dict):
            raise ValueError("it isn't a style for the OBS overlay")
        texts = lambda d: {p: d[p] for p in PARTS if isinstance(d.get(p), str)} if isinstance(d, dict) else {}
        return {"name": " ".join(str(data.get("name") or "A style").split())[:40], "made": str(data.get("made") or "")[:20],
                "css": texts(data["css"]), "source": texts(data.get("source"))}

    def css(self, style, part):
        if style in self.mine:
            return self.mine[style]["css"].get(part, "")
        return READY.get(style, READY["standard"])[2].get(part, "")

    def name(self, style):
        return self.mine[style]["name"] if style in self.mine else READY.get(style, READY["standard"])[0]

    def _write(self, path, style):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".tmp", "w", encoding="utf-8", newline="\n") as f:
            json.dump({"kind": KIND, "version": 1, **style}, f, indent=1, ensure_ascii=False)
        os.replace(path + ".tmp", path)

    def add(self, style):
        """Keep it. Returns its id. Raises OSError."""
        base = re.sub(r"[^\w -]", "", style["name"]).strip()[:40] or "style"
        file, n = f"{base}.json", 2
        while os.path.exists(os.path.join(self.folder, file)):
            file, n = f"{base} ({n}).json", n + 1
        self._write(os.path.join(self.folder, file), style)
        self.mine["my:" + file] = style
        return "my:" + file

    def keep(self, name, css, source):
        return self.add({"name": name, "made": time.strftime("%Y-%m-%d"), "css": css, "source": source})

    def rename(self, style, name):
        self.mine[style]["name"] = name
        self._write(os.path.join(self.folder, style[3:]), self.mine[style])

    def delete(self, style):
        os.remove(os.path.join(self.folder, style[3:]))
        del self.mine[style]

    def export(self, style, path):
        self._write(path, self.mine[style])

    def open(self, path):
        """Add one from a file. Raises OSError or ValueError."""
        return self.add(self._read(path))
