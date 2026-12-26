"""Styles to choose from: CSS for all pages together (the song, the countdown, the queue, the big screen and alerts). The user's own
CSS comes on top of it. They can keep theirs as a style too; those are files in the plugin's data folder.
"""

import json
import os
import re
import time

from .variations import clean

PARTS = ("song", "countdown", "queue", "big", "alert")
STYLE_OF = ("song_style", "countdown_style", "queue_style", "big_style", "chat_style", "alert_style", "events_style", "eventlist_style", "poll_style", "credits_style", "leaguealerts_style", "goal_style")      # the settings with a style for one part ("": as the rest)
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
# For alerts a style sets what every variation has: see the top of alert.html.
_ALERT = {
    "glass": """
body { --text: #fff; --soft: #ffffffd0; --fill: linear-gradient(135deg, rgb(255 255 255 / .28), rgb(255 255 255 / .12));
       --edge: .15rem solid var(--own); --round: 2.4rem; --shade: 0 .1rem .4rem rgb(0 0 0 / .45); --ink: #fff; --ink-soft: #ffffffd0; --name: #fff;
       --sign: rgb(255 255 255 / .25); }
body.rare { --name: #ffe08a; }
body.bubble #words::before { display: none; }
body.bubble #words { border-bottom-left-radius: .3rem; }
body.bubble.right #words { border-bottom-left-radius: calc(var(--round) * 1.5); border-bottom-right-radius: .3rem; }
""",
    "minimal": """
body { --fill: none; --edge: none; --round: 0; --sign-round: .2rem; --sign: var(--own); --shine: 0 0 #0000;
       --shade: 0 .1rem .3rem #000, 0 0 .8rem #000c; --ink: var(--text); --ink-soft: var(--soft); --name: var(--own); }
body.card { --text: #fff; --soft: #ffffffd0; }
body:not(.card) { --ink: #fff; --ink-soft: #ffffffd0; }
body.rare { --shine: 0 0 #0000; }
body.card #panel { border-left: .4rem solid var(--own); }
body.card.right #panel { border-left: none; border-right: .4rem solid var(--own); }
body.bubble #words { border-left: .4rem solid var(--own); }
body.bubble #words::before { display: none; }
body.banner #panel { border-top: .3rem solid var(--own); border-bottom: .3rem solid var(--own); }
body.banner { --sign: none; }
body.banner #picture { color: var(--own); }
""",
    "retro": """
body { font-family: "Lucida Console", "Courier New", monospace; --text: #fff; --soft: #c9d2ff; --accent: #ffd23f; --fill: #10183c;
       --edge: .5rem solid #fff; --round: .8rem; --sign-round: 0; --glow: 0 0 0 .4rem #10183c; --ink: #fff; --ink-soft: #c9d2ff;
       --name: color-mix(in srgb, var(--own) 70%, #fff); }
#title { font-size: 2.2rem; }
#text { font-size: 1.5rem; }
body.card #panel { padding: 1rem 2rem 1rem 1rem; }
body.unlocked #panel, body.unlocked #picture, body.bubble #picture { border-radius: 0; }
body.unlocked #panel { border: var(--edge); }
body.unlocked #picture { box-shadow: none; }
body.unlocked #label { font-size: 1.3rem; }
body.unlocked #text, body.banner #text { font-size: 1.5rem; }
body.bubble #title { font-size: 2.2rem; }
body.bubble #words { border-radius: 0; }
body.banner #title { font-size: 2.6rem; }
body.letters #title { font-size: calc(5rem * var(--fit, 1)); }
body.letters #text { font-size: calc(1.8rem * var(--fit, 1)); }
body.line #words, body.line #title, body.line #text { font-size: 1.9rem; }
html body.small #title { font-size: 1.6rem; }
html body.small #text { font-size: 1.3rem; }
html body.small.letters #title { font-size: calc(2.8rem * var(--fit, 1)); }
""",
    "neon": """
body { --text: #fff; --soft: #bfefff; --accent: #ff4fd8; --fill: rgb(10 6 24 / .93); --edge: .25rem solid #35e0ff; --round: 1.2rem;
       --glow: 0 0 1rem #35e0ffc0, inset 0 0 1.4rem #35e0ff40; --ink: #fff; --ink-soft: #bfefff; --sign: var(--own);
       --name: color-mix(in srgb, var(--own) 80%, #fff); }
#title { text-shadow: 0 0 .9rem var(--own); }
body.bubble #words::before { background: #0a0618; }
body.letters { --outline: #0a0618; }
body.letters #title { filter: drop-shadow(0 0 1rem var(--own)); color: #fff; }
body.banner { --sign: none; }
body.banner #picture { color: var(--own); }
""",
    "record": """
body { --accent: #e8b04a; --fill: rgb(24 20 18 / .95); --round: 8rem; --sign-round: 50%; --ink: #fff; --ink-soft: #ffffffb8;
       --name: color-mix(in srgb, var(--own) 80%, #fff); --sign: var(--own); }
#picture, body.unlocked #picture, body.bubble #picture, body.banner #picture { mask: radial-gradient(circle, #000 100%, #0000 0); }
body.bubble #words { border-radius: 3.2rem; }
body.bubble #words::before { background: #181412; }
body.bubble.shown:not(.rolling) #picture { animation: turn 4s linear infinite; }
body.banner { --edge: .4rem solid var(--own); }
body.banner #picture { border-radius: 50%; }
@keyframes turn { to { transform: rotate(1turn); } }
""",
    "comic": """
body { font-family: "Comic Sans MS", "Segoe UI", sans-serif; --accent: #e8402f; --ink: #16130c; --ink-soft: #16130cd0; --title: var(--ink);
       --fill: radial-gradient(circle, rgb(0 0 0 / .1) 22%, #0000 24%) 0 0 / 1.4rem 1.4rem, #fff2b8; --edge: .45rem solid #16130c;
       --round: .5rem; --sign-round: .3rem; --sign: var(--own); --glow: .8rem .8rem 0 #16130c; --outline: #16130c;
       --name: color-mix(in srgb, var(--own) 65%, #000); }
body.rare { --title: #a03c00; --shine: 0 0 2rem .8rem #e0b040b0; }
body.bubble { --fill: #fff; --round: 2rem; }
body.unlocked #picture { box-shadow: 0 0 0 .45rem #16130c; }
body.bubble #picture { border: .45rem solid #16130c; }
body.banner #panel, body.line #panel { box-shadow: none; }
body.banner { --sign: none; }
body.banner #picture { color: var(--own); -webkit-text-stroke: .15rem #16130c; }
body.line #panel { border-left: 1.2rem solid var(--own); }
html body.small { --glow: .4rem .4rem 0 #16130c; }
""",
    "handheld": """
body { font-family: "Consolas", "Lucida Console", monospace; --own: #306230 !important; --accent: #306230; --ink: #0f380f; --ink-soft: #306230;
       --title: #0f380f; --fill: #9bbc0f; --edge: .45rem solid #0f380f; --round: 0; --sign-round: 0; --sign: #306230; --name: #0f380f;
       --glow: inset 0 0 0 .45rem #8bac0f; --outline: #0f380f; }
body.rare { --title: #0f380f; --shine: 0 0 0 .4rem #9bbc0f; }
#picture { color: #9bbc0f; }
#picture.own img { filter: grayscale(1) sepia(1) hue-rotate(35deg) saturate(3); }
body.unlocked #panel, body.unlocked #picture, body.bubble #picture { border-radius: 0; }
body.unlocked #picture { box-shadow: none; }
body.bubble #words { border-radius: 0; }
body.banner { --sign: none; }
body.banner #picture { color: #0f380f; }
body.letters #title, body.letters #text, body.letters #text b { color: #9bbc0f; }
.spark { border-radius: 0; background: #0f380f; }
""",
    "sunset": """
body { --accent: #4fe3f0; --ink: #fff; --ink-soft: #ffffffd8; --fill: linear-gradient(100deg, #3b1466, #a1287c 60%, #f0793f); --round: 1.2rem;
       --sign-round: .8rem; --edge: none; --name: #fff; --sign: var(--own); --tail: #3b1466; --outline: #3b1466; }
#title { font-style: italic; letter-spacing: .02em; }
body.card #panel, body.bubble #words, body.banner #panel, body.line #panel { border-bottom: .5rem solid #4fe3f0; }
body.card #panel { padding: 1.2rem 2.8rem 1.2rem 1.2rem; }
body.unlocked #panel { box-shadow: 0 .5rem 0 #4fe3f0; }
body.unlocked #picture { box-shadow: 0 0 0 .4rem #4fe3f0; }
body.bubble.right { --tail: #f0793f; }
body.banner #panel { border-top: .5rem solid #4fe3f0; }
body.banner { --sign: none; }
body.banner #picture { color: #4fe3f0; }
body.letters #title { background: linear-gradient(#ffe36e, #f0793f 55%, #e0359a); -webkit-background-clip: text; color: #f6a04d; }
""",
    "cozy": """
body { font-family: "Segoe Print", "Segoe UI", sans-serif; --accent: #e79a86; --ink: #5a4036; --ink-soft: #5a4036cc; --title: var(--ink);
       --fill: #fdf3e7; --edge: none; --round: 3rem; --sign-round: 2.4rem; --glow: 0 .7rem 0 #e3c9b4; --outline: #5a4036;
       --sign: color-mix(in srgb, var(--own) 70%, #fdf3e7); --name: color-mix(in srgb, var(--own) 60%, #5a4036); }
body.rare { --title: #a8660c; }
#title { line-height: 1.4; }
#text { line-height: 1.5; }
body.bubble #words { padding: .8rem 2.4rem; border-radius: 3rem; }
body.unlocked #picture { box-shadow: 0 0 0 .5rem #f4dcc8; }
body.banner #panel { box-shadow: none; border-top: .5rem solid #e3c9b4; border-bottom: .5rem solid #e3c9b4; }
body.banner { --sign: none; }
body.banner #picture { color: var(--accent); }
body.letters #title { color: #fdf3e7; }
body.line #words { font-size: 2.1rem; }
""",
}

_COMIC = """
body { font-family: "Comic Sans MS", "Segoe UI", sans-serif; --text: #16130c; --soft: #16130cc8; --accent: #e8402f; }
#panel { background: radial-gradient(circle, rgb(0 0 0 / .1) 22%, #0000 24%) 0 0 / 1.2rem 1.2rem, #fff2b8; border: .45rem solid #16130c;
         border-radius: .5rem; box-shadow: .7rem .7rem 0 #16130c; text-shadow: none; }
body.bare #panel { text-shadow: none; }
#bar { height: .9rem; border: .2rem solid #16130c; border-radius: 0; background: #fff; }
#done { border-radius: 0; }
"""
_HANDHELD = """
body { font-family: "Consolas", "Lucida Console", monospace; --text: #0f380f; --soft: #306230; --accent: #306230; }
#panel { background: #9bbc0f; border: .45rem solid #0f380f; border-radius: 0; box-shadow: inset 0 0 0 .45rem #8bac0f; text-shadow: none; }
body.bare #panel { text-shadow: none; }
#bar { height: .8rem; border-radius: 0; background: #8bac0f; }
#done { border-radius: 0; background: #0f380f; }
"""
_GREEN = "filter: grayscale(1) sepia(1) hue-rotate(35deg) saturate(3) brightness(.95);"
_SUNSET = """
body { --text: #fff; --soft: #ffffffd0; --accent: #4fe3f0; }
#panel { background: linear-gradient(100deg, #3b1466, #a1287c 60%, #f0793f); border-radius: 1.2rem; border-bottom: .5rem solid #4fe3f0; }
#bar { background: rgb(255 255 255 / .28); }
"""
_COZY = """
body { font-family: "Segoe Print", "Segoe UI", sans-serif; --text: #5a4036; --soft: #5a4036c8; --accent: #e08a74; }
#panel { background: #fdf3e7; border-radius: 3rem; box-shadow: 0 .7rem 0 #e3c9b4; text-shadow: none; }
body.bare #panel { text-shadow: none; }
#bar { height: .7rem; background: #ecd9c8; }
"""
# Only text, without a background: light letters.
_WORDS = """
body.words { --text: #fff; --soft: #ffffffd8; }
body.words #panel { background: none; border: none; box-shadow: none; }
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
        "countdown": _GLASS + "body { --track: rgb(255 255 255 / .28); --leaf: rgb(255 255 255 / .24); --leaf-ink: #fff; }\n",
        "queue": _GLASS + ".cover { border-radius: 1rem; }\n",
        "alert": _ALERT["glass"],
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
        "countdown": _MINIMAL + "body.banner #panel { border: none; }\n#ring circle { stroke-width: 4; }\n",
        "queue": _MINIMAL + ".cover { border-radius: .1rem; }\n",
        "alert": _ALERT["minimal"],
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
        "countdown": _RETRO + "body { --track: #fff; --leaf: #10183c; --leaf-ink: #ffd23f; }\n#left { stroke-linecap: butt; }\n.leaf { border-radius: 0; box-shadow: 0 0 0 .3rem #fff; }\n"
                     "body.ring #panel { margin: 0; }\nbody.ring #time { font-size: 4.3rem; }\nbody.ring #label { font-size: 1.15rem; }\n"
                     "body.flip #time { gap: 1rem; font-size: 5.6rem; }\n#time { font-size: 6rem; }\n",
        "queue": _RETRO + "#panel { width: calc(100vw - 1.2rem); }\n.cover, .song { border-radius: 0; }\n"
                          "#title { font-size: 1.8rem; }\n.name { font-size: 1.5rem; }\n.who, #how, #more { font-size: 1.2rem; }\n",
        "alert": _ALERT["retro"],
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
        "countdown": _NEON + "body { --track: #35e0ff55; --leaf: #150b2e; --leaf-ink: #ff8fe6; }\n#left { filter: drop-shadow(0 0 .6rem #ff4fd8); }\n"
                     "#ring circle { stroke-width: 6; }\n.leaf { box-shadow: 0 0 1rem #35e0ffc0; }\nbody.flip #time { gap: .9rem; }\n#time { text-shadow: 0 0 1.6rem #ff4fd8; }\n",
        "queue": _NEON + "#title { text-shadow: 0 0 .9rem #ff4fd8; }\n",
        "alert": _ALERT["neon"],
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
        "countdown": "body { --accent: #e8b04a; --leaf: #181412; }\n#panel { background: rgb(24 20 18 / .95); border-radius: 9rem; "
                     "padding-left: 5rem; padding-right: 5rem; }\n",
        "queue": "body { --accent: #e8b04a; }\n#panel { background: rgb(24 20 18 / .95); border-radius: 3rem; }\n"
                 "body.line #panel { border-radius: 4rem; padding-left: 2.6rem; padding-right: 2.6rem; }\n"
                 ".cover, body.line .cover { border-radius: 50%; mask: radial-gradient(circle, #0000 8%, #000 9.5%); }\n",
        "alert": _ALERT["record"],
        "big": "body { --accent: #e8b04a; }\n" + _SPIN + """
#cover { box-shadow: none; }
"""}),
    "comic": ("Comic", "Thick lines, dots and a hard shadow", {
        "song": _COMIC + "#panel { margin: 1rem 1.6rem 1.6rem 1rem; }\n#cover { border: .35rem solid #16130c; border-radius: .2rem; }\n" + _WORDS,
        "countdown": _COMIC + "body { --track: #16130c; --leaf: #fff; --leaf-ink: #16130c; }\n.leaf { box-shadow: 0 0 0 .35rem #16130c, .7rem .7rem 0 #16130c; }\n"
                     "body.ring #panel { background: #fff2b8; box-shadow: .6rem .6rem 0 .5rem #16130c; }\nbody.flip #time { gap: 1rem; }\n#panel { margin: 1rem 1.6rem 1.6rem 1rem; }\n#time { font-weight: 800; }\n",
        "queue": _COMIC + "body { --bubble: #fff2b8; }\n#panel { margin: 1rem 1.6rem 1.6rem 1rem; width: calc(100vw - 2.6rem); }\n"
                          ".cover { border: .25rem solid #16130c; border-radius: .2rem; }\n.song { border-radius: 0; }\n",
        "big": """
body { font-family: "Comic Sans MS", "Segoe UI", sans-serif; --text: #16130c; --soft: #16130cc8; --accent: #e8402f; }
#back, body.color #back { background: radial-gradient(circle, rgb(0 0 0 / .12) 22%, #0000 24%) 0 0 / 4.4rem 4.4rem, #f7b733; }
#back div { display: none; }
#panel { inset: 14rem 11rem; padding: 0 8rem; background: #fff2b8; border: 1.2rem solid #16130c; border-radius: 1.4rem;
         box-shadow: 2.2rem 2.2rem 0 #16130c; }
body.none #panel { text-shadow: none; }
#cover { width: 56rem; height: 56rem; border: 1rem solid #16130c; border-radius: .6rem; box-shadow: none; }
#title { font-size: 5.6rem; }
#artist { font-size: 3.8rem; }
#time { font-size: 15rem; }
#bar { height: 2.2rem; border: .5rem solid #16130c; border-radius: 0; background: #fff; }
#done { border-radius: 0; }
""",
        "alert": _ALERT["comic"]}),
    "handheld": ("Handheld", "Four greens, like an old handheld", {
        "song": _HANDHELD + "body.record { --accent: #9bbc0f; }\n#cover { border-radius: 0; " + _GREEN + " }\n#title { font-size: 2.5rem; }\n#likes::before, #liker span::before { "
                            "color: #0f380f; }\n" + _WORDS + "body.words { --text: #c6de4a; --soft: #9bbc0f; --accent: #9bbc0f; }\n"
                            "body.words #likes::before, body.words #liker span::before { color: #9bbc0f; }\n"
                            "body.words #bar { background: #0f380f; }\nbody.words #done { background: #9bbc0f; }\n",
        "countdown": _HANDHELD + "body { --track: #8bac0f; --leaf: #9bbc0f; --leaf-ink: #0f380f; --led: #0f380f; --led-soft: #306230; }\n"
                     "body.thin #done { background: #9bbc0f; }\n#left { stroke: #0f380f; stroke-linecap: butt; }\n.leaf, .leaf .top, .leaf .low { border-radius: 0; }\nbody.ring #panel { box-shadow: none; }\n"
                     "body.digital #panel { background: #9bbc0f; border-color: #0f380f; border-radius: 0; box-shadow: none; }\n"
                     ".seg polygon { fill: #8bac0f; }\n.seg .on { fill: #0f380f; }\n.seg { filter: none; }\n",
        "queue": _HANDHELD + "body { --bubble: #9bbc0f; }\n.cover { border-radius: 0; " + _GREEN + " }\n.song { border-radius: 0; }\n",
        "big": """
body { font-family: "Consolas", "Lucida Console", monospace; --text: #0f380f; --soft: #306230; --accent: #306230; }
#back, body.color #back { background: #8bac0f; }
#back div { display: none; }
#panel { inset: 12rem 10rem; padding: 0 8rem; background: #9bbc0f; border: 1.2rem solid #0f380f; }
body.none #panel { text-shadow: none; }
#cover { width: 58rem; height: 58rem; border: 1rem solid #0f380f; border-radius: 0; box-shadow: none; """ + _GREEN + """ }
#title { font-size: 6rem; }
#time { font-size: 17rem; }
#bar { height: 2rem; border-radius: 0; background: #8bac0f; }
#done { border-radius: 0; background: #0f380f; }
""",
        "alert": _ALERT["handheld"]}),
    "sunset": ("Sunset", "Purple to orange, like the eighties", {
        "song": _SUNSET + "#title { font-style: italic; }\n" + _WORDS,
        "countdown": _SUNSET + "body { --track: rgb(255 255 255 / .28); --leaf: linear-gradient(#a1287c, #5c1d72); --leaf-ink: #fff; }\nbody.banner #panel { border: none; }\n#time { font-style: italic; }\n",
        "queue": _SUNSET + "#title { font-style: italic; }\n.who b, #how b { color: #8ff0f8; }\n",
        "big": """
body { --text: #fff; --soft: #ffffffd8; --accent: #4fe3f0; }
#back, body.color #back { background: linear-gradient(#1d0b45, #7a1f7d 45%, #f0793f 86%, #ffd27a); }
#back div { display: none; }
body.shown #back::after { content: ""; position: absolute; inset: 86% 0 0; border-top: .4rem solid #4fe3f0;
  background: linear-gradient(#1d0b45, #3b1466); }
#cover { border-radius: 1.2rem; box-shadow: 0 0 0 .8rem #4fe3f0, 0 3rem 8rem rgb(0 0 0 / .5); }
#title, #time { font-style: italic; text-shadow: 0 .6rem 0 #a1287c; }
#bar { background: rgb(255 255 255 / .3); }
""",
        "alert": _ALERT["sunset"]}),
    "cozy": ("Cozy", "Soft paper colours and round corners", {
        "song": _COZY + "#panel { margin: 1rem 1rem 1.7rem; }\n#cover { border-radius: 2.2rem; }\n#title, #artist { line-height: 1.5; }\n"
                        "#title { font-size: 2.3rem; }\n#artist { font-size: 1.6rem; }\n" + _WORDS,
        "countdown": _COZY + "body { --track: #ecd9c8; --leaf: #fdf3e7; --leaf-ink: #5a4036; }\n#ring circle { stroke-width: 9; }\n"
                     "body.digits #time, body.flip #time, body.ring #time, body.thin #time { line-height: 1.2; }\n#panel { margin: 1rem 1rem 1.7rem; }\n#time { line-height: 1.3; font-size: 6.2rem; }\n",
        "queue": _COZY + "body { --bubble: #fdf3e7; }\n#panel { margin: 1rem 1rem 1.7rem; }\n.cover { border-radius: 1.2rem; }\n.song { border-radius: 1.8rem; padding-top: .3rem; "
                         "padding-bottom: .3rem; }\n.name { font-size: 1.6rem; }\n.who { font-size: 1.2rem; }\n",
        "big": """
body { font-family: "Segoe Print", "Segoe UI", sans-serif; --text: #5a4036; --soft: #5a4036c8; --accent: #e08a74; }
#back, body.color #back { background: #f4dcc8; }
#back div { display: none; }
#panel { inset: 13rem 11rem; padding: 0 9rem; background: #fdf3e7; border-radius: 8rem; box-shadow: 0 2rem 0 #e3c9b4; }
body.none #panel { text-shadow: none; }
#cover { width: 56rem; height: 56rem; border-radius: 6rem; box-shadow: none; }
#title { font-size: 5.4rem; line-height: 1.4; }
#artist { font-size: 3.6rem; }
#time { font-size: 15rem; line-height: 1.25; }
#bar { height: 1.8rem; background: #ecd9c8; }
""",
        "alert": _ALERT["cozy"]}),
}


def with_own(style, own):
    """The CSS of a style with the user's on top. (@import only works at the very start.)"""
    first = _IMPORT.findall(own)
    return "\n".join([*first, style, _IMPORT.sub("", own) if first else own]).strip("\n") if style.strip() else own


class Styles:
    """The user's own ones: [{"file", "name", "made", "css": {part: css}, "source": {part: what they typed},
    "variations": [the user's variations of an alert that it has]}]."""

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
                "css": texts(data["css"]), "source": texts(data.get("source")), "variations": clean(data.get("variations"))}

    @property
    def all(self):
        """{id: name}"""
        return {**{style: name for style, (name, _about, _css) in READY.items()}, **{style: one["name"] for style, one in list(self.mine.items())}}

    def css(self, style, part):
        if style in self.mine:
            return self.mine[style]["css"].get(part, "")
        return READY.get(style, READY["standard"])[2].get(part, "")

    def name(self, style):
        return self.mine[style]["name"] if style in self.mine else READY.get(style, READY["standard"])[0]

    def variations(self, style):
        return self.mine[style]["variations"] if style in self.mine else []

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

    def keep(self, name, css, source, variations):
        return self.add({"name": name, "made": time.strftime("%Y-%m-%d"), "css": css, "source": source,
                         "variations": [dict(one) for one in variations]})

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
