"""Render the app icon at each resolution required by iconutil."""

from __future__ import annotations

from pathlib import Path
import sys

from PIL import Image, ImageDraw

folder = Path(sys.argv[1])
folder.mkdir()
icon = Image.new("RGBA", (1024, 1024))
draw = ImageDraw.Draw(icon)
draw.rounded_rectangle((88, 88, 936, 936), 192, "#1d2029", outline="#414959", width=8)
draw.line(
    [(295, 717), (396, 518), (635, 316), (779, 481), (711, 587)],
    "#9af3ce",
    width=98,
    joint="curve",
)
for x, y, r in [(396, 518, 102), (635, 316, 58), (779, 481, 47)]:
    draw.ellipse((x - r, y - r, x + r, y + r), "#252d40", outline="#e7ecff", width=27)
draw.rounded_rectangle((217, 686, 507, 768), 34, "#eff4ff")
draw.rounded_rectangle((606, 637, 725, 756), 19, "#b9b1ff")
for size in (16, 32, 128, 256, 512):
    for scale, suffix in ((1, ""), (2, "@2x")):
        icon.resize((size * scale, size * scale), Image.Resampling.LANCZOS).save(
            folder / f"icon_{size}x{size}{suffix}.png"
        )
