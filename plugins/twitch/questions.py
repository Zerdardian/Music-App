"""Questions in chat that get the answer of !song, such as "what song is this?".

Small differences don't matter: capitals, "what's" or "what is", "he" or "you", "track" or "song",
and a greeting before it or a smiley after it. So a few sentences cover most of what viewers type.
"""

import re

from .search import words

STANDARD = (
    "What song is this?", "What song is it?", "What is this song?", "What song this is", "What this song is",
    "What is the current song?", "What song is playing?", "What is playing?", "What song is he playing?",
    "What is he playing?", "What song is he listening to?", "What is he listening to?", "What is this song called?",
    "What this song is called", "Name of this song?", "Song name?",
    "Current song?", "What is the title of this song?", "What is the song title?", "Song title?", "Who sings this?",
    "Who sings this song?", "Who is this by?", "Who is this song by?", "Who made this song?", "Who is the artist?")
MOST = 100               # sentences of the user's own
LONGEST = 100            # characters in one of those

_SAME = {"what": "whats wats wat wut which wich", "who": "whos", "this": "dis that thats these",
         "they": "he hes she shes you youre u ya theyre we streamer", "is": "are r s",
         "song": "songs track tracks tune tunes music soundtrack", "called": "named"}
_SAME = {other: word for word, others in _SAME.items() for other in others.split()}
_SHORT = {"whats", "wats", "whos", "thats", "hes", "shes", "youre", "theyre"}       # these have an "is" in them
_LEFT_OUT = set("the a an right now rn atm currently just actually exactly please pls plz btw again tho though".split())
# What can be around a question. Before one about a "song" there can be anything.
_AROUND = set("""hey hi hello hallo yo bro bruh dude man mate guys chat sir lol lmao omg wow so and but ok okay um uh
    oh wait also quick question sorry does do anyone someone somebody know can could tell me they friend buddy haha
    kekw lul lulw pog poggers pogchamp kappa xd d p o ty thanks thank thx""".split())
_MENTION = re.compile(r"@\w+")
_EMOTE = re.compile(r"\b[a-zA-Z]*[a-z][A-Z]\w*\b")          # like catJAM or PogChamp
_PARTS = re.compile(r"[?!.,;\n…]+")


def _meaning(text, names=()):
    """The words that matter, with those that mean the same made the same."""
    found = []
    for word in words(text):
        if word in names:
            word = "they"
        if word not in _LEFT_OUT:
            word, short = _SAME.get(word, word), word in _SHORT
            if word == "song" and found and found[-1] == "this":
                found.pop()                 # "this song" is the same as "the song"
            found.append(word)
            if short:
                found.append("is")
    return found


def _asks(said, question):
    size = len(question)
    for start in range(len(said) - size + 1):
        if said[start:start + size] == question and all(word in _AROUND for word in said[start + size:]) and (
                size > 2 and "song" in question or all(word in _AROUND for word in said[:start])):
            return True
    return False


class Questions:
    def __init__(self, sentences):
        self._questions = [meaning for meaning in map(_meaning, sentences) if meaning]

    def asked(self, text, names=()):
        """Is this chat message one of the questions? names: those of the streamer, in small letters."""
        if text.startswith("!"):
            return False                # a command, of this plugin or another bot
        text = _EMOTE.sub(" ", _MENTION.sub(" ", text))
        for part in {text, *_PARTS.split(text)}:
            said = _meaning(part, names)
            if said and any(_asks(said, question) for question in self._questions):
                return True
        return False


def useful(sentence):
    """Is there anything left of it to listen for?"""
    return any(word not in _AROUND for word in _meaning(sentence))
