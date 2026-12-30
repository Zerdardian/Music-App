"""Draw the plugin's PNG icons (action list, default key images, plugin icon).

Run again after changing a glyph:  python streamdeck/make_icons.py
Uses Windows' own Segoe Fluent Icons font, the same one the plugin draws the live keys with.
"""

import os

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "com.musicplayer.remote.sdPlugin", "imgs")
FONTS = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
ICON_FONT = next(p for p in (os.path.join(FONTS, "SegoeIcons.ttf"), os.path.join(FONTS, "segmdl2.ttf"))
                 if os.path.exists(p))

BG, ACCENT, FG = "#181a20", "#1db954", "#ffffff"
LIST_GREY = "#d8d8d8"  # Stream Deck's action list uses light, single-colour icons

GLYPHS = {
    "play": "\uF5B0", "pause": "\uF8AE", "next": "\uF8AD", "previous": "\uF8AC",
    "shuffle": "\uE8B1", "repeat": "\uE8EE", "volume": "\uE995", "note": "\uEC4F",
    "playlist": "\uE142", "random": "\uF158", "speaker": "\uE7F5", "add": "\uE710",
    "heart": "\uEB51", "album": "\uE93C", "moon": "\uE708", "cup": "\uEC32",
    "refresh": "\uE72C", "bell": "\uEA8F", "stop": "\uE71A", "shield": "\uEA18", "bolt": "\uE945", "talk": "\uE8BD",
    "mini": "\uEE49",
}
TEXT_FONT = os.path.join(FONTS, "segoeui.ttf")
TEXT_SIGNS = {"loop": "\u221E"}   # drawn with the text font: the icon font has no ∞


def glyph_image(size, glyph, color, bg=None, scale=0.6, badge=None, text=False):
    image = Image.new("RGBA", (size, size), bg or (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(TEXT_FONT if text else ICON_FONT, max(8, round(size * scale * (1.3 if text else 1))))
    draw.text((size / 2, size / 2), glyph, font=font, fill=color, anchor="mm")
    if badge:
        r = size * 0.16
        cx, cy = size * 0.72, size * 0.7
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=color,
                     outline=bg or (0, 0, 0, 0), width=max(1, round(size * 0.03)))
        small = ImageFont.truetype(ICON_FONT, max(6, round(r * 1.1)))
        draw.text((cx, cy), badge, font=small, fill=bg or "#000000", anchor="mm")
    return image


def save_pair(name, make, size):
    """name.png at `size` and name@2x.png at double size."""
    make(size).save(os.path.join(OUT, f"{name}.png"))
    make(size * 2).save(os.path.join(OUT, f"{name}@2x.png"))


def main():
    os.makedirs(OUT, exist_ok=True)
    actions = {
        "playpause": ("play", None), "next": ("next", None), "previous": ("previous", None),
        "nowplaying": ("note", None), "shuffle": ("shuffle", None), "reshuffle": ("shuffle", "refresh"), "repeat": ("repeat", None),
        "volume": ("volume", None), "random": ("random", None), "playlist": ("playlist", None),
        "addtoplaylist": ("playlist", "add"), "output": ("speaker", None),
        "favourite": ("heart", None), "nextalbum": ("album", "next"), "sleep": ("moon", None),
        "stop": ("stop", None), "loop": ("loop", None), "mini": ("mini", None),
    }
    for action, (glyph, badge) in actions.items():
        t = glyph in TEXT_SIGNS
        g, b = TEXT_SIGNS.get(glyph) or GLYPHS[glyph], GLYPHS[badge] if badge else None
        # Action list icon: 20 px (40 px @2x), light grey on transparent.
        save_pair(f"action-{action}", lambda s, g=g, b=b, t=t: glyph_image(s, g, LIST_GREY, scale=0.8, badge=b, text=t), 20)
        # Key image shown before the plugin draws its live version: 72 px (144 px @2x).
        key = "play" if action == "playpause" else action
        save_pair(f"key-{key}", lambda s, g=g, b=b, t=t: glyph_image(s, g, FG, BG, scale=0.48, badge=b, text=t), 72)

    # Plugin icon (Stream Deck's plugin list) and category icon (action list header).
    def plugin_icon(size):
        image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((0, 0, size - 1, size - 1), radius=size * 0.2, fill=ACCENT)
        font = ImageFont.truetype(ICON_FONT, round(size * 0.58))
        draw.text((size / 2, size * 0.53), GLYPHS["note"], font=font, fill="#000000", anchor="mm")
        return image

    save_pair("plugin-icon", plugin_icon, 256)
    save_pair("category-icon", lambda s: glyph_image(s, GLYPHS["note"], LIST_GREY, scale=0.85), 28)
    print("Icons written to", OUT)


if __name__ == "__main__":
    main()
