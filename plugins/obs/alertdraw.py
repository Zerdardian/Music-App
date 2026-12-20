"""About how an alert looks, drawn for the pages in Settings. (The real one is alert.html, in a browser: with the style and the
user's CSS.)"""

import io

from PIL import Image, ImageDraw, ImageFont, ImageOps

BACK, INK = "#121419", "#ffffff"
GOLD = "#e0b040"
SIZE = (500, 160)               # it's drawn at this size times K, the way alert.html does, and then made smaller
K = 2


def _font(size, weight="b", text=""):
    """weight: "" normal, "b" bold, "l" very bold."""
    files = {"": "segoeui.ttf", "b": "segoeuib.ttf", "l": "seguibl.ttf"}
    for file in ([files[weight]] if all(ord(c) < 0x2000 or c in "“”‘’…–—" for c in text) else ["YuGothB.ttc", "seguisym.ttf"]):
        try:
            return ImageFont.truetype(file, round(size * K))
        except OSError:
            continue
    return ImageFont.load_default(round(size * K))


def _short(text, font, room):
    if font.getlength(text) <= room:
        return text
    while text and font.getlength(text + "…") > room:
        text = text[:-1]
    return text + "…"


def _mix(one, two, part):
    rgb = [[int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in (one, two)]
    return "#%02x%02x%02x" % tuple(round(a * part + b * (1 - part)) for a, b in zip(*rgb))


class _Paper:
    def __init__(self):
        size = (SIZE[0] * K, SIZE[1] * K)
        self.image = Image.composite(Image.new("RGB", size, "#97724f"), Image.new("RGB", size, "#35506b"),
                                     Image.linear_gradient("L").rotate(90).resize(size))
        self.pen = ImageDraw.Draw(self.image)

    def box(self, x, y, w, h, radius, fill, edge=None, width=0):
        self.pen.rounded_rectangle((x * K, y * K, (x + w) * K, (y + h) * K), radius * K, fill, edge, round(width * K))

    def text(self, x, y, text, font, fill, stroke=0):
        """With its middle at y. Returns how wide it is."""
        self.pen.text((x * K, y * K), text, font=font, fill=fill, anchor="lm", stroke_width=round(stroke * K), stroke_fill="#14121c")
        return font.getlength(text) / K

    def line(self, x, y, room, text, user, size, fill, name, stroke=0):
        """The text under the title, with the viewer's name in its own colour."""
        before, found, after = text.partition("{user}")
        for part, color, weight in ((before, fill, ""), (user if found else "", name, "b"), (after.replace("{user}", user), fill, "")):
            font = _font(size, "b" if stroke else weight, part)
            part = _short(part, font, max(0, room) * K) if part else ""
            if part:
                wide = self.text(x, y, part, font, color, stroke)
                x, room = x + wide, room - wide

    def sign(self, x, y, size, color, icon, picture, round_, back=True):
        if picture is not None:
            picture = ImageOps.contain(picture, (round(size * K), round(size * K)))
            at = (round(x * K + (size * K - picture.width) / 2), round(y * K + (size * K - picture.height) / 2))
            self.image.paste(picture, at, picture)
            return
        if back:
            self.box(x, y, size, size, round_, color)
        self.pen.text(((x + size / 2) * K, (y + size / 2) * K), icon, font=_font(size * .5, text="♪"), fill="#ffffff", anchor="mm")


def _wide(text, user, size):
    return _font(size, "b", text + user).getlength(text.replace("{user}", user)) / K


def draw(size, base="card", title="Sad trombone", text="for {user}", user="PixelFox", icon="♪", picture=None, color="", rare=False):
    """picture: the bytes of one, or None. Returns a PIL image that fits in this size."""
    if picture is not None:
        try:
            with Image.open(io.BytesIO(picture)) as image:
                picture = image.convert("RGBA")
        except Exception:               # (not a picture)
            picture = None
    paper, own = _Paper(), GOLD if rare else color or "#1db954"
    name = _mix("#ffd35a", INK, .6) if rare else INK
    width = min(330, max(_font(26, "b", title).getlength(title) / K, _wide(text, user, 18)))
    if base == "unlocked":
        wide = min(440, 100 + 22 + max(width, 150) + 34)
        x = (500 - wide) / 2
        paper.box(x, 30, wide, 100, 50, BACK)
        paper.box(x - 5, 25, 110, 110, 55, "#5b6068")
        paper.sign(x, 30, 100, own, icon, picture, 50)
        paper.text(x + 122, 52, "SOUND UNLOCKED", _font(14, ""), "#b4b6ba")
        paper.text(x + 122, 78, _short(title, _font(26, "b", title), width * K), _font(26, "b", title), name)
        paper.line(x + 122, 106, wide - 150, text, user, 17, "#c8c9cc", own)
    elif base == "bubble":
        wide = min(370, width * 1.08 + 48)
        x = (500 - 112 - wide) / 2
        paper.sign(x, 52, 88, own, icon, picture, 44)
        paper.box(x + 112, 30, wide, 90, 24, INK)
        paper.pen.polygon([(round(a * K), round(b * K)) for a, b in ((x + 114, 84), (x + 98, 112), (x + 130, 108))], fill=INK)
        font = _font(28, "b", title)
        paper.text(x + 136, 60, _short(title, font, (wide - 46) * K), font, "#8a6a1c" if rare else "#1b1b22")
        paper.line(x + 136, 94, wide - 46, text, user, 18, "#3d3d44", _mix(own, "#000000", .72))
    elif base == "banner":
        paper.box(-5, 23, 510, 114, 0, INK)
        paper.box(-5, 27, 510, 106, 0, own)
        font = _font(33, "b", title)
        shown = _short(title, font, 370 * K)
        wide = 76 + 24 + max(font.getlength(shown) / K, min(370, _wide(text, user, 20)))
        x = (500 - wide) / 2
        paper.sign(x, 42, 76, own, icon, picture, 0, back=False)
        paper.text(x + 100, 64, shown, font, INK)
        paper.line(x + 100, 100, 370, text, user, 20, "#f6f6f6", INK)
    elif base == "letters":
        size_ = 60 * min(1, 420 / max(1, _font(60, "l", title).getlength(title) / K))
        font = _font(size_, "l", title)
        wide, under = font.getlength(title) / K, min(440, _wide(text, user, 23))
        paper.text((500 - wide) / 2, 62, title, font, own, 3.5)
        paper.line((500 - under) / 2, 116, 440, text, user, 23, INK, INK, 2.5)
        back = _Paper()
        whole = paper.image.rotate(4, Image.BICUBIC)
        mask = Image.new("L", whole.size, 255).rotate(4)
        back.image.paste(whole, mask=mask)
        paper = back
    elif base == "line":
        paper.box(0, 52, 500, 56, 0, BACK)
        paper.box(0, 52, 12, 56, 0, own)
        x = 30 + paper.text(30, 80, "JUST IN", _font(23), INK) + 24
        while x < 500:
            x += paper.text(x, 80, title, _font(23, "b", title), name) + 9
            paper.line(x, 80, 600, text, user, 23, "#c8c9cc", own)
            x += _wide(text, user, 23) + 60
    else:
        wide = 12 + 76 + 16 + width + 24
        x = (500 - wide) / 2
        paper.box(x, 29, wide, 102, 16, BACK, own, 2.5)
        paper.sign(x + 13, 42, 76, own, icon, picture, 11)
        font = _font(26, "b", title)
        paper.text(x + 105, 66, _short(title, font, width * K), font, name)
        paper.line(x + 105, 97, width + 6, text, user, 18, "#c8c9cc", own)
    return ImageOps.fit(paper.image, size, Image.LANCZOS)
