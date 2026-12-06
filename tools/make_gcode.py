"""Text file -> one G-code file per page, plus a simulation picture read back from the G-code.

    python tools/make_gcode.py samples/lab-report.txt --out out/lab-report
        [--font fonts/LXGWWenKai-Regular.ttf] [--machine machine.json] [--seed 7] [--regular]
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from xiezitai.gcode import Machine, order_strokes, to_gcode  # noqa: E402
from xiezitai.layout import GlyphCache, Hand, Page, lay_out  # noqa: E402
from xiezitai.sim import simulate  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
ap = argparse.ArgumentParser()
ap.add_argument("text")
ap.add_argument("--out", required=True, help="output path prefix, e.g. out/report")
ap.add_argument("--font", default=str(ROOT / "fonts/LXGWWenKai-Regular.ttf"))
ap.add_argument("--machine", default=str(ROOT / "machine.json"))
ap.add_argument("--seed", type=int, default=None)
ap.add_argument("--regular", action="store_true")
ap.add_argument("--paper", default="210x297", help="measured paper size in mm, width x height, e.g. 185x260")
a = ap.parse_args()

m = Machine.load(a.machine)
pw, ph = (float(v) for v in a.paper.lower().split("x"))
if pw > m.travel_x or ph > m.travel_y:
    sys.exit(f"纸张 {pw:g}x{ph:g} 毫米超出了机器行程 {m.travel_x:g}x{m.travel_y:g} 毫米")
page = Page(width=pw, height=ph)
hand = Hand(seed=a.seed)
if a.regular:
    hand = Hand(size=0, spacing=0, rotate=0, xscale=0, baseline=0, drift=0, line_start=0, slant=0, wobble=0, seed=a.seed)
text = Path(a.text).read_text(encoding="utf-8")
pages = lay_out(text, GlyphCache(a.font), page, hand)
out = Path(a.out)
out.parent.mkdir(parents=True, exist_ok=True)
for i, chars in enumerate(pages, 1):
    code, st = to_gcode(order_strokes(chars), m, title=f"{Path(a.text).name} 第 {i}/{len(pages)} 页")
    gpath = out.with_name(f"{out.name}-p{i}.gcode")
    gpath.write_text(code, encoding="utf-8")
    simulate(code, m, (page.width, page.height)).save(out.with_name(f"{out.name}-p{i}-sim.png"))
    print(f"第 {i} 页 -> {gpath.name}（{len(code.splitlines())} 行）：{st.text()}")
