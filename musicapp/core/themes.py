"""Themes: the app's colours (dark, black, light) and accent colours, including
an accent taken from the album cover of the song that's playing.

A palette is a dict of roles -> "#rrggbb". Every value in a palette is different,
so the app can recolour a running window by swapping old values for new ones.
"""

import ctypes
import math

THEMES = {
    "dark": {"name": "Dark", "dark": True, "BG": "#181a20", "PANEL": "#22252d", "FG": "#e8e8ec",
             "MUTED": "#8a8f9c", "TRACK_BG": "#3a3e49", "SOFT": "#c8cad0"},
    "black": {"name": "Black", "dark": True, "BG": "#0b0b0d", "PANEL": "#151518", "FG": "#ececf0",
              "MUTED": "#8b8e98", "TRACK_BG": "#2c2d33", "SOFT": "#c9cbd1"},
    "light": {"name": "Light", "dark": False, "BG": "#f3f4f7", "PANEL": "#ffffff", "FG": "#1d1f24",
              "MUTED": "#646a78", "TRACK_BG": "#dfe2e8", "SOFT": "#4a4f5a"},
}
DEFAULT_THEME = "dark"

# name -> (label, on dark themes, on the light theme). Each checked for contrast
# against its theme's backgrounds (at least 3:1), and in a matching lightness range.
ACCENTS = {
    "green": ("Green", "#1db954", "#13803a"),
    "blue": ("Blue", "#4c8dff", "#2563d9"),
    "purple": ("Purple", "#a777ff", "#7a45d6"),
    "pink": ("Pink", "#f6569a", "#c8336f"),
    "orange": ("Orange", "#e87522", "#b65a00"),
    "red": ("Red", "#ff5c5c", "#c92a2a"),
    "teal": ("Teal", "#00b1b1", "#009090"),
}
DEFAULT_ACCENT = "green"
ROLES = ("BG", "PANEL", "FG", "MUTED", "TRACK_BG", "SOFT", "ACCENT", "ACCENT_ACTIVE", "ON_ACCENT")


def palette(theme, accent, accent_hex=None, own=True):
    """The colours for a theme and an accent (accent_hex: e.g. from a cover). own: use the theme's
    own accent if it has one (only the user's themes can, see mythemes.py)."""
    t = THEMES.get(theme) or THEMES[DEFAULT_THEME]
    dark = t["dark"]
    if accent_hex is None and own:
        accent_hex = t.get("ACCENT")
    if accent_hex is None:
        a = ACCENTS.get(accent) or ACCENTS[DEFAULT_ACCENT]
        accent_hex = a[1] if dark else a[2]
    p = {role: t[role] for role in ("BG", "PANEL", "FG", "MUTED", "TRACK_BG", "SOFT")}
    p["ACCENT"] = accent_hex
    p["ACCENT_ACTIVE"] = mix(accent_hex, "#ffffff", 0.18) if dark else mix(accent_hex, "#000000", 0.14)
    # Text on the accent (the play button): black on bright accents, white on dark ones.
    p["ON_ACCENT"] = "#000000" if contrast("#000000", accent_hex) >= contrast("#ffffff", accent_hex) \
        else "#fcfcfd"
    _make_unique(p)
    return p


def _make_unique(p):
    """A cover colour could match another role exactly: nudge it by one step."""
    seen = set()
    for role in ROLES:
        value = p[role]
        while value in seen:
            r, g, b = _rgb(value)
            value = _hex((r + 1 if r < 255 else r - 1, g, b))
        p[role] = value
        seen.add(value)


# ------------------------------------------------------------------ colour maths
def _rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _hex(rgb):
    return "#" + "".join(f"{max(0, min(255, round(c))):02x}" for c in rgb)


def mix(a, b, t):
    ra, rb = _rgb(a), _rgb(b)
    return _hex(tuple(x + (y - x) * t for x, y in zip(ra, rb)))


def _lin(c):
    c /= 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _enc(x):
    x = max(0.0, min(1.0, x))
    return 255 * (12.92 * x if x <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055)


def luminance(h):
    r, g, b = (_lin(c) for c in _rgb(h))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def to_oklab(rgb):
    r, g, b = (_lin(c) for c in rgb)
    l = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    return (0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
            1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
            0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s)


def from_oklab(L, a, b):
    """Linear RGB (may be outside 0..1 if the colour can't be shown)."""
    l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3
    return (4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
            -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
            -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s)


def _oklch_hex(L, C, hue):
    """The colour at this lightness and hue, with as much of chroma C as fits on screen."""
    for _ in range(40):
        rgb = from_oklab(L, C * math.cos(hue), C * math.sin(hue))
        if all(-0.001 <= x <= 1.001 for x in rgb):
            return _hex(_enc(x) for x in rgb)
        C *= 0.93
    return _hex(_enc(x) for x in from_oklab(L, 0, 0))


# ------------------------------------------------------------------ cover accent
def accent_from_cover(image, theme):
    """An accent colour from an album cover (a PIL image), or None if the cover
    has no clear colour (black and white, greys)."""
    t = THEMES.get(theme) or THEMES[DEFAULT_THEME]
    small = image.convert("RGB").resize((48, 48))
    quantized = small.quantize(colors=8)
    pal = quantized.getpalette()
    counts = quantized.getcolors() or []
    total = sum(n for n, _ in counts) or 1
    best, best_score = None, 0.0
    for n, index in counts:
        if n / total < 0.03:
            continue                    # a speck, not the cover's colour
        rgb = pal[index * 3:index * 3 + 3]
        L, a, b = to_oklab(rgb)
        C = math.hypot(a, b)
        if C < 0.06 or L < 0.12:
            continue                    # grey or nearly black
        score = (n / total) ** 0.6 * C ** 1.5
        if score > best_score:
            best, best_score = (C, math.atan2(b, a)), score
    if best is None:
        return None
    C, hue = best
    C = max(0.11, min(0.19, C))
    # A lightness that reads well on the theme, then checked against its backgrounds.
    L = 0.70 if t["dark"] else 0.52
    step = 0.02 if t["dark"] else -0.02
    for _ in range(12):
        color = _oklch_hex(L, C, hue)
        if min(contrast(color, t["BG"]), contrast(color, t["PANEL"])) >= 3.2:
            return color
        L += step
    return None


# ------------------------------------------------------------------ title bar
def set_title_bar(window, dark):
    """Windows 10/11: a dark or light title bar to match the theme."""
    try:
        window.update_idletasks()
        hwnd = int(window.wm_frame(), 16)
        value = ctypes.c_int(1 if dark else 0)
        for attribute in (20, 19):      # DWMWA_USE_IMMERSIVE_DARK_MODE (19 on older Windows 10)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(value),
                                                         ctypes.sizeof(value)) == 0:
                break
        # Redraw the frame now (SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_FRAMECHANGED).
        ctypes.windll.user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x27)
    except Exception:
        pass
