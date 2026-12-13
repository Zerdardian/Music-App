"""The Twitch logo, drawn here so it's sharp at any size."""

from PIL import Image, ImageDraw

PURPLE, WHITE = "#9146ff", "#ffffff"
# On a square of 24 by 24
BODY = ((6, 0), (1.714, 4.286), (1.714, 19.714), (6.857, 19.714), (6.857, 24), (11.143, 19.714),
        (14.571, 19.714), (22.286, 12), (22.286, 0))
FACE = ((6.857, 1.714), (20.571, 1.714), (20.571, 11.143), (17.143, 14.571), (13.714, 14.571),
        (10.714, 17.571), (10.714, 14.571), (6.857, 14.571))
EYES = ((11.571, 4.714, 13.286, 9.857), (16.286, 4.714, 18, 9.857))


def logo(size=96):
    """A square picture with a see-through background."""
    scale = size * 4 / 24           # (drawn larger, then made smaller: smooth edges)
    image = Image.new("RGBA", (size * 4, size * 4), (145, 70, 255, 0))
    draw = ImageDraw.Draw(image)
    for shape, color in ((BODY, PURPLE), (FACE, WHITE)):
        draw.polygon([(x * scale, y * scale) for x, y in shape], fill=color)
    for eye in EYES:
        draw.rectangle([v * scale for v in eye], fill=PURPLE)
    return image.resize((size, size), Image.Resampling.LANCZOS)
