#!/usr/bin/env python3
"""The board behind the Esc menu's buttons, in the launcher's colours: game/menu/esc_panel.png.

Run it after a change here and commit the picture. Where the board and its
buttons stand on the screen is in game/esc_menu.py."""
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

DEV = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DEV / "game"))
from esc_menu import BOARD, BUTTONS, PLATE  # noqa: E402

FONT = DEV / "launcher_new" / "ui" / "fonts" / "Cinzel.ttf"
OUT = DEV / "game" / "menu" / "esc_panel.png"
INK, LIGHT, PARCHMENT, DARK = "#201C18", "#F7F1E3", "#EFE6D0", "#D9C8A9"
BRONZE, OLIVE, RED, SOFT = "#8C7A5B", "#665A44", "#9E4A37", "#C2B299"
SIZE, BIG = 1024, 2             # drawn twice as large, then made smaller: smooth edges
# one unit of the game's screen is 1920 across, 1440 up (a 16:9 screen is 1 x 0.75)
W, H = round(BOARD[2] * 1920) * BIG, round(BOARD[3] * 1440) * BIG


def up(y: float) -> int:
    """A height on the game's screen as a line of the picture."""
    return round((BOARD[1] + BOARD[3] - y) * 1440 * BIG)


def diamond(d: ImageDraw.ImageDraw, x: int, y: int, r: int, colour: str) -> None:
    d.polygon([(x, y - r), (x + r, y), (x, y + r), (x - r, y)], fill=colour)


def rule(d: ImageDraw.ImageDraw, y: int, half: int) -> None:
    d.line([(W // 2 - half, y), (W // 2 - 26, y)], fill=BRONZE, width=3)
    d.line([(W // 2 + 26, y), (W // 2 + half, y)], fill=BRONZE, width=3)
    diamond(d, W // 2, y, 13, RED)


def words(d: ImageDraw.ImageDraw, text: str, y: int, size: int, colour: str, apart: int) -> None:
    font = ImageFont.truetype(str(FONT), size)
    font.set_variation_by_axes([700])
    wide = sum(d.textlength(c, font=font) for c in text) + apart * (len(text) - 1)
    x = (W - wide) / 2
    for c in text:
        d.text((x, y), c, font=font, fill=colour, anchor="lm")
        x += d.textlength(c, font=font) + apart


def board() -> Image.Image:
    edge = 36                       # room for the shadow
    box = (edge, edge, W - edge, H - edge)
    shape = Image.new("L", (W, H))
    ImageDraw.Draw(shape).rounded_rectangle(box, 14, fill=255)
    out = Image.new("RGBA", (W, H), INK)
    out.putalpha(shape.filter(ImageFilter.GaussianBlur(14)).point(lambda a: a * 7 // 10))
    # parchment: light in the middle, darker to the edges, a little grain
    glow = Image.radial_gradient("L").resize((W, H))
    paper = Image.composite(Image.new("RGB", (W, H), DARK), Image.new("RGB", (W, H), LIGHT), glow.point(lambda a: a * 8 // 10))
    grain = Image.effect_noise((W // 2, H // 2), 9).resize((W, H)).convert("RGB")
    paper = ImageChops.overlay(paper, grain)
    out.paste(paper, (0, 0), shape)
    d = ImageDraw.Draw(out)
    d.rounded_rectangle(box, 14, outline=OLIVE, width=8)
    inner = tuple(v + s * 22 for v, s in zip(box, (1, 1, -1, -1)))
    d.rectangle(inner, outline=BRONZE, width=3)
    for x in (inner[0], inner[2]):
        for y in (inner[1], inner[3]):
            diamond(d, x, y, 15, PARCHMENT)
            diamond(d, x, y, 10, BRONZE)
    top = (BOARD[1] + BOARD[3] + BUTTONS["return"] + PLATE[1] / 2) / 2
    words(d, "MOUNT & BLADE", up(top + 0.040), 34, OLIVE, 9)
    words(d, "WAR OF REALMS", up(top + 0.004), 66, INK, 4)
    rule(d, up(top - 0.038), W // 3)
    half = round(PLATE[0] * 1920 * BIG / 2), round(PLATE[1] * 1440 * BIG / 2)
    for y in BUTTONS.values():
        plate = (W // 2 - half[0], up(y) - half[1], W // 2 + half[0], up(y) + half[1])
        d.rounded_rectangle(plate, 8, fill=PARCHMENT, outline=SOFT, width=4)
        d.line([(plate[0] + 10, plate[3] - 3), (plate[2] - 10, plate[3] - 3)], fill=BRONZE, width=3)
        for x in (plate[0] + 24, plate[2] - 24):
            diamond(d, x, up(y), 7, BRONZE)
    return out


if __name__ == "__main__":
    board().resize((SIZE, SIZE), Image.Resampling.LANCZOS).save(OUT, optimize=True)
    print(OUT)
