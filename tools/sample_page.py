"""Render a sample page the way the machine would write it, on ruled paper.

    python tools/sample_page.py fonts/LXGWWenKai-Regular.ttf out/page.png [--regular] [--seed N]
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PIL import Image, ImageDraw  # noqa: E402

from xiezitai.layout import GlyphCache, Hand, Page, lay_out  # noqa: E402

TEXT = """实验目的
通过测量单摆在不同摆长下的周期，验证周期与摆长平方根成正比的关系，并由此求出当地的重力加速度。同时学习用逐差法处理数据，分析误差的主要来源。
实验原理
当摆角很小时，单摆的运动可以近似看作简谐振动，周期只与摆长和重力加速度有关，与摆球的质量无关。测出若干组摆长和对应的周期，作出周期平方与摆长的关系图，图线应为一条过原点的直线，由斜率即可算出重力加速度。
实验步骤
一、用米尺测量摆线长度，用游标卡尺测量摆球直径，两者相加得到摆长。
二、将摆球拉开一个小角度后释放，待摆动稳定后开始计时，记录连续三十次全振动所用的时间。
三、改变摆长，重复以上步骤，共测量六组数据，每组测量三次取平均值。
数据处理与结论
根据测得的数据作图，所得图线基本为一条直线，计算得到的重力加速度与标准值相差约百分之一，在误差允许范围内验证了单摆周期公式。误差主要来自计时时的反应时间和摆长的测量。"""

ap = argparse.ArgumentParser()
ap.add_argument("font")
ap.add_argument("out")
ap.add_argument("--regular", action="store_true", help="no hand jitter, for comparison")
ap.add_argument("--seed", type=int, default=7)
a = ap.parse_args()

page = Page()
hand = Hand(seed=a.seed)
if a.regular:
    hand = Hand(size=0, spacing=0, rotate=0, xscale=0, baseline=0, drift=0, line_start=0, slant=0, wobble=0, seed=a.seed)

pages = lay_out(TEXT, GlyphCache(a.font), page, hand)
PX = 14  # pixels per mm (drawn at 2x, downscaled for smooth edges)
img = Image.new("RGB", (int(page.width * PX), int(page.height * PX)), (251, 249, 243))
d = ImageDraw.Draw(img)
y = page.top + page.size * 0.62
while y < page.height - page.bottom + page.line_pitch:
    d.line([(10 * PX, y * PX), ((page.width - 10) * PX, y * PX)], fill=(196, 214, 232), width=2)
    y += page.line_pitch
d.line([(page.left - 4) * PX, 0, (page.left - 4) * PX, page.height * PX], fill=(236, 190, 190), width=2)
ink = (34, 44, 92)
pen = max(2, round(0.45 * PX))
for ch in pages[0]:
    for st in ch.strokes:
        pts = [(x * PX, y * PX) for x, y in st]
        if len(pts) > 1:
            d.line(pts, fill=ink, width=pen, joint="curve")
        for px, py in (pts[0], pts[-1]):
            r = pen / 2
            d.ellipse([px - r, py - r, px + r, py + r], fill=ink)
img = img.resize((img.width // 2, img.height // 2), Image.LANCZOS)
img.save(a.out)
print(f"saved {a.out}: {len(pages)} page(s), {sum(len(c.strokes) for c in pages[0])} strokes on page 1")
