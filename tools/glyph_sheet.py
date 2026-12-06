"""Debug sheet: each character's outline in grey with the traced pen strokes on top.

    python tools/glyph_sheet.py fonts/LXGWWenKai-Regular.ttf "永字八法" out/sheet.png
"""
import colorsys
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PIL import Image, ImageDraw  # noqa: E402

from xiezitai import skeleton as S  # noqa: E402

font_path, text, out = sys.argv[1], sys.argv[2], sys.argv[3]
font = S.load_font(font_path)
cell, cols = 220, 8
chars = [c for c in text if not c.isspace()]
rows = (len(chars) + cols - 1) // cols
sheet = Image.new("RGB", (cols * cell, rows * cell), "white")
d = ImageDraw.Draw(sheet)
k = cell / S.EM * (S.load_font(font_path).size / S.GRID)
for i, ch in enumerate(chars):
    ox, oy = (i % cols) * cell, (i // cols) * cell
    bm = Image.fromarray((S.render(font, ch) * 255).astype("uint8")).resize((cell, cell))
    sheet.paste(Image.new("RGB", (cell, cell), (228, 228, 228)), (ox, oy), bm)
    g = S.glyph(font, ch)
    for j, st in enumerate(g.strokes):
        r, gg, b = colorsys.hsv_to_rgb((j * 0.13) % 1, 0.85, 0.75)
        col = (int(r * 255), int(gg * 255), int(b * 255))
        x0 = cell / 2 - g.advance * k / 2
        pts = [(ox + x0 + x * k, oy + cell / 2 + y * k) for x, y in st]
        d.line(pts, fill=col, width=2, joint="curve")
        d.ellipse([pts[0][0] - 3, pts[0][1] - 3, pts[0][0] + 3, pts[0][1] + 3], fill=col)
    d.text((ox + 4, oy + 4), f"{len(g.strokes)}", fill=(120, 120, 120))
    d.rectangle([ox, oy, ox + cell - 1, oy + cell - 1], outline=(235, 235, 235))
sheet.save(out)
print("saved", out)
