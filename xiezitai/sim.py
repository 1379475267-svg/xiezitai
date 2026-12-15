"""Read G-code back and draw what the pen would do: ink where it is down, faint red where it travels.

This checks the file itself, not our internal data, so a bug in the generator shows up here.
"""
from __future__ import annotations

import re

from PIL import Image, ImageDraw

from .gcode import Machine

WORD = re.compile(r"([A-Z])(-?\d+(?:\.\d+)?)")


def simulate(gcode: str, m: Machine, paper=(210.0, 297.0), px_per_mm=7, show_travel=True) -> Image.Image:
    W, H = paper
    img = Image.new("RGB", (int(W * px_per_mm), int(H * px_per_mm)), (251, 249, 243))
    d = ImageDraw.Draw(img)

    def to_paper(x, y):
        # invert Machine.xy
        px = x - m.offset_x
        py = y - m.offset_y
        if m.flip_x:
            px = -px
        if m.flip_y:
            py = -py
        if m.swap_xy:
            px, py = py, px
        return px * px_per_mm, py * px_per_mm

    x = y = z = 0.0
    down = False
    pen_w = max(1, round(0.45 * px_per_mm))
    touch = m.z_down - m.press

    def width():
        # deeper = a little wider and darker, the way a real pen pushed harder looks
        if m.pen != "z" or m.press <= 0:
            return pen_w, (34, 44, 92)
        k = max(0.0, min(1.6, (z - touch) / m.press))
        w = max(1, round(0.45 * px_per_mm * (0.55 + 0.45 * k)))
        shade = int(40 * max(0.0, 1 - k))
        return w, (34 + shade * 2, 44 + shade * 2, 92 + shade)
    for raw in gcode.splitlines():
        line = raw.split(";", 1)[0].strip().upper()
        if not line:
            continue
        words = dict(WORD.findall(line))
        if line.startswith("M3") and "S" in words:
            down = float(words["S"]) == m.servo_down
            continue
        if line.startswith(("G0", "G1")) or line[0] in "XYZ":   # bare X..Y.. = modal G1
            if "Z" in words and m.pen == "z":
                z = float(words["Z"])
                down = z > touch + 0.01
            nx = float(words.get("X", x))
            ny = float(words.get("Y", y))
            if (nx, ny) != (x, y):
                a, b = to_paper(x, y), to_paper(nx, ny)
                if down:
                    w, c = width()
                    d.line([a, b], fill=c, width=w)
                    if w > 2:
                        r = w / 2 - .5
                        d.ellipse([b[0] - r, b[1] - r, b[0] + r, b[1] + r], fill=c)
                elif show_travel:
                    d.line([a, b], fill=(232, 120, 110), width=1)
            x, y = nx, ny
    return img
