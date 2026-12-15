"""The fonts of the main window (Settings › Layout). Widgets use them by name, so a change is visible
everywhere at once. The other windows keep the standard font: with an unreadable one, the way back
in Settings can still be read."""

from tkinter import font as tkfont

STANDARD = "Segoe UI"
SIZE = 10                       # points, of the songs; the other texts are larger or smaller along with it
SIZES = (8, 9, 10, 11, 12, 13, 14)
ROW = 32                        # pixels, of a song in the list
ROWS = {"Compact": 26, "Standard": ROW, "Roomy": 44, "Large": 60}
ROW_LIMITS = (20, 80)

LIST, LIST_BOLD, SMALL, TINY = "PlayerList", "PlayerListBold", "PlayerSmall", "PlayerTiny"
COLUMN, SIDE_HEAD, VIEW = "PlayerColumn", "PlayerSideHead", "PlayerView"
TITLE, SMALL_TITLE, NUMBER, LARGE_NUMBER = "PlayerTitle", "PlayerSmallTitle", "PlayerNumber", "PlayerLargeNumber"
_KINDS = {LIST: (10, "normal"), LIST_BOLD: (10, "bold"), SMALL: (9, "normal"), TINY: (8, "normal"),
          COLUMN: (9, "bold"), SIDE_HEAD: (8, "bold"), VIEW: (18, "bold"),
          TITLE: (15, "bold"), SMALL_TITLE: (11, "bold"), NUMBER: (16, "bold"), LARGE_NUMBER: (20, "bold")}


ALBUMS = {"names": "Covers with names", "wall": "Cover wall"}
ALBUM_COVERS = {"small": "Small", "normal": "Normal", "large": "Large"}
ARTISTS = {"round": "Round with names", "wall": "Cover wall", "four": "Cover wall, four covers"}


def clean(data):
    """What's chosen at the bottom of Settings › Layout; the standard where something's wrong."""
    font, size, row = data.get("font"), data.get("text_size"), data.get("row_height")
    number = lambda value: isinstance(value, int) and not isinstance(value, bool)
    return {"font": font if isinstance(font, str) and font.strip() else STANDARD,
            "text_size": size if number(size) and size in SIZES else SIZE,
            "row_height": max(ROW_LIMITS[0], min(ROW_LIMITS[1], row)) if number(row) else ROW,
            "albums": data.get("albums") if data.get("albums") in tuple(ALBUMS) else "names",
            "album_covers": data.get("album_covers") if data.get("album_covers") in tuple(ALBUM_COVERS) else "normal",
            "artists": data.get("artists") if data.get("artists") in tuple(ARTISTS) else "round"}


def short(text, font, width):
    """The text, ending with … if it's wider than this. font: a tkinter Font."""
    if font.measure(text) <= width:
        return text
    low, high = 0, len(text)            # how many letters fit
    while low < high:
        middle = (low + high + 1) // 2
        if font.measure(text[:middle] + "…") <= width:
            low = middle
        else:
            high = middle - 1
    return text[:low].rstrip() + "…"


class Fonts:
    def __init__(self, root):
        self.root = root
        self.size = SIZE
        self.by_name = {name: tkfont.Font(root, name=name, family=STANDARD, size=size, weight=weight)
                        for name, (size, weight) in _KINDS.items()}

    def families(self):
        """Every installed font, by name. (Those with an @ are for vertical text.)"""
        return sorted({name for name in tkfont.families(self.root) if not name.startswith("@")}, key=str.casefold)

    def use(self, family, size):
        """Returns the font that's used: the standard one if this one isn't installed."""
        found = {name.casefold(): name for name in self.families()}
        family = found.get(family.casefold(), STANDARD)
        self.size = size
        for name, (usual, weight) in _KINDS.items():
            self.by_name[name].configure(family=family, weight=weight, size=max(7, usual + size - SIZE))
        if family == STANDARD:          # (has a weight in between for this one)
            self.by_name[SMALL_TITLE].configure(family="Segoe UI Semibold", weight="normal")
        return family

    def height(self, name):
        return self.by_name[name].metrics("linespace")
