"""Lay text out on a page and give it a human hand.

Everything here is in millimetres on the paper, origin at the top-left corner, y down.
The randomness follows the same ideas the commercial writer software exposes
(size / spacing / rotation / scale jitter, baseline drift, ragged line starts),
but the implementation is our own.
"""
from __future__ import annotations

import math
import re
import random
from dataclasses import dataclass, field

from . import mathtex
from . import shorthand
from . import skeleton as S


@dataclass
class Page:
    width: float = 210.0
    height: float = 297.0
    left: float = 22.0
    right: float = 18.0
    top: float = 28.0
    bottom: float = 20.0
    line_pitch: float = 9.0        # distance between lines (ruled paper spacing)
    size: float = 6.2              # character height in mm
    indent: int = 2                # characters to indent each paragraph
    gap: float = 0.0               # extra space between characters in mm (negative = tighter)


@dataclass
class Hand:
    """How 'human' the writing looks. 0 everywhere gives a perfectly regular page."""
    size: float = 0.06            # ± relative character size
    spacing: float = 0.10         # ± relative gap between characters
    rotate: float = 2.5           # ± degrees per character
    xscale: float = 0.05          # ± horizontal squash/stretch
    baseline: float = 0.35        # ± mm each character sits above/below the line
    drift: float = 0.6            # mm the line wanders over its length
    line_start: float = 1.2       # mm the first character of a line moves left/right
    slant: float = 4.0            # degrees the whole hand leans to the right
    wobble: float = 0.12          # mm of tremor added along each stroke
    shrink: float = 0.0           # extra size jitter that only makes characters smaller, so they never leave their column
    seed: int | None = None


# Punctuation that must not start a line (it hangs on the previous one instead).
TAGS = re.compile(r"^(?:【(?:居中|右对齐|缩进\d+)】)+")
NO_LINE_START = set("，。、；：？！）》」』”’,.;:?!)")
# $formula$ sits in the line, $$formula$$ gets a centred line of its own. LaTeX syntax, see mathtex.py.
MATH = re.compile(r"\$\$(.+?)\$\$|\$([^$]+?)\$")
FORMULA = "∑"           # what a placed formula calls itself (preview click targets need a character)


def _math_glyphs(glyphs, para: str):
    """文楷 has every math symbol; handwriting fonts do not. Chinese stays in the customer's font."""
    base = getattr(glyphs, "fallback", None)

    def get(ch):
        if base is None or "\u4e00" <= ch <= "\u9fff":
            return glyphs.get(ch, para, 0)
        return base.raw(ch)

    return get


def _formula(latex: str, display: bool, glyphs, para: str, size: float, usable: float, pitch: float):
    """Typeset one formula, shrunk if it is wider than the line. None if it cannot be parsed."""
    try:
        box = mathtex.layout(latex, size, _math_glyphs(glyphs, para), display, pitch)
    except mathtex.MathError:
        return None
    return box.scaled(usable / box.w) if box.w > usable else box


@dataclass
class Placed:
    ch: str
    strokes: list = field(default_factory=list)   # polylines in mm
    # Where this came from, so the preview can be clicked and edited: src = index of the character in the
    # source text, par = index where its paragraph starts, (x, y, w) = its cell on the sheet in mm.
    src: int = -1
    par: int = -1
    x: float = 0.0
    y: float = 0.0
    w: float = 0.0
    row_w: float = 0.0   # for blank lines: how wide the clickable row is
    bad: bool = False    # part of a formula that could not be typeset (written out as typed)


class GlyphCache:
    def __init__(self, font_path: str):
        self.font = S.load_font(font_path)
        self.cache: dict[str, S.Glyph] = {}

    def get(self, ch: str) -> S.Glyph:
        if ch not in self.cache:
            self.cache[ch] = S.glyph(self.font, ch)
        return self.cache[ch]


def _tremor(pts, amount, rnd):
    if amount <= 0 or len(pts) < 2:
        return pts
    # Low-frequency wobble: random offsets at a few anchors, interpolated along the stroke.
    n = len(pts)
    anchors = max(2, n // 6)
    offs = [(rnd.gauss(0, amount), rnd.gauss(0, amount)) for _ in range(anchors + 1)]
    out = []
    for i, (x, y) in enumerate(pts):
        t = i / (n - 1) * anchors
        k = min(int(t), anchors - 1)
        f = t - k
        ox = offs[k][0] * (1 - f) + offs[k + 1][0] * f
        oy = offs[k][1] * (1 - f) + offs[k + 1][1] * f
        out.append((x + ox, y + oy))
    return out


def _dense(pts, step: float = 1.0):
    """Add points along long straight runs (fraction bars, brackets) so the tremor can bend them."""
    out = [pts[0]]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        n = max(1, int(math.hypot(x1 - x0, y1 - y0) / step))
        out += [(x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n) for k in range(1, n + 1)]
    return out


_UNIT_START = set("ΩμµΩ°℃%")


def _wordish(c: str) -> bool:
    return len(c) == 1 and ((c.isascii() and c.isalnum()) or c in _UNIT_START)


def _glued(prev: str, c: str, nxt: str) -> bool:
    """Is c part of an unbreakable run: letters/digits, a decimal point or separator between digits,
    or the space in "2.5 V" (digit, space, unit)?"""
    if _wordish(c):
        return True
    if c in ".,:" and prev.isdigit() and nxt.isdigit():
        return True
    return c == " " and prev.isdigit() and (nxt.isascii() and nxt.isalpha() or nxt in _UNIT_START)


def _glued_run(cur: list, ch: str, after: str) -> int:
    """Where to cut `cur` when `ch` no longer fits: len(cur) normally, earlier when ch would
    split a number, word or number+unit. Never empties the line (a run longer than a line is cut)."""
    chars = [c[0] if isinstance(c[0], str) and len(c[0]) == 1 else "" for c in cur]
    prev = chars[-1] if chars else ""
    if not _glued(prev, ch, after):
        return len(cur)
    k, nxt = len(cur), ch
    while k > 0:
        c = chars[k - 1]
        p = chars[k - 2] if k >= 2 else ""
        if not c or not _glued(p, c, nxt):
            break
        nxt = c
        k -= 1
    if k == len(cur) or not any(chars[:k]):          # nothing to carry, or the run fills the whole line
        return len(cur)
    return k


def lay_out(text: str, glyphs: GlyphCache, page: Page, hand: Hand, math_mode: bool = False) -> list[list[Placed]]:
    """Returns pages, each a list of placed characters with their strokes in mm."""
    rnd = random.Random(hand.seed)
    if hasattr(glyphs, "set_doc"):
        glyphs.set_doc(text)
    unit = page.size / S.EM                     # mm per glyph unit
    usable = page.width - page.left - page.right
    lines_per_page = int((page.height - page.top - page.bottom) // page.line_pitch) + 1

    # 1. break into lines of (char, advance_mm, glyph, source index). A paragraph may start with format
    #    tags typed by the preview toolbar: 【居中】 【右对齐】 【缩进N】 (N characters, 0 = none).
    lines: list[tuple[list, str, int]] = []      # (cells, alignment, paragraph start in text)
    offset = 0
    bad: set[int] = set()                        # source positions of formulas that could not be typeset
    raws = text.replace("\r", "").split("\n")
    n = 0
    eq_at: float | None = None                   # x (from the left margin) of the last line's first "="
    while n < len(raws):
        raw, start = raws[n], offset
        block = shorthand.block(raws, n) if math_mode else None
        if block:                                # 分段函数 / 表格 written over several lines
            used, column, number, latex = block
            box = _formula(latex, False, glyphs, raw, page.size, usable, page.line_pitch)
            if box is not None:
                cells, width = [], 0.0
                for i, ch in enumerate(number + " " if number else ""):
                    g = glyphs.get(ch, raw, i)
                    cells.append((ch, g.advance * unit + page.gap, g, start + i))
                    width += cells[-1][1]
                if width + box.w > usable:
                    box = box.scaled((usable - width) / box.w)
                cells.append((FORMULA, box.w, box, start + column))
                lines.append((cells, "", start))
                offset += sum(len(r) + 1 for r in raws[n:n + used])
                n += used
                continue
            bad.add(start + column)
        n += 1
        offset += len(raw) + 1
        lead = len(raw) - len(raw.lstrip())
        para = raw.strip()
        tags = TAGS.match(para)
        align, indent = "", 0 if math_mode else page.indent      # homework is written flush left
        base = start + lead
        if tags:
            for t in re.findall(r"【(.*?)】", tags.group(0)):
                if t == "居中":
                    align = "c"
                elif t == "右对齐":
                    align = "r"
                else:
                    indent = int(t[2:])
            cut = len(tags.group(0))
            rest = para[cut:]
            base += cut + (len(rest) - len(rest.lstrip()))
            para = rest.strip()
        if not para:
            lines.append(([], "", start))
            continue
        if align:
            indent = 0
        cur: list = [("", page.size * indent, None, -1)] if indent else []
        width = sum(c[1] for c in cur)
        # start -> (end, latex, on its own line)
        formulas = {m.start(): (m.end(), m.group(1) or m.group(2), m.group(1) is not None) for m in MATH.finditer(para)}
        cont = math_mode and para.startswith(("=", "⇒", "<=>"))      # "= …" lines up under the "=" above
        if math_mode:
            for a, z, latex in shorthand.spans(para):
                formulas.setdefault(a, (z, latex, False))
        if cont and eq_at:
            cur.append(("", eq_at, None, -1))
            width += eq_at
        first_eq = None
        skip = 0
        for i, ch in enumerate(para):
            if i < skip:
                continue
            m = formulas.get(i)
            if m:
                end, latex, display = m
                box = _formula(latex, display, glyphs, para, page.size, usable, page.line_pitch)
                if box is None:
                    bad.update(range(base + i, base + end))
                if box is not None:
                    skip = end
                    if not display and width + box.w > usable:      # too long for this line: cut at = and + −
                        parts = mathtex.pieces(latex, page.size, _math_glyphs(glyphs, para), page.line_pitch)
                        if len(parts) > 1:
                            for part, relation in parts:
                                if part.w > usable:
                                    part = part.scaled(usable / part.w)
                                if width + part.w > usable and any(c[0] for c in cur):
                                    lines.append((cur, align, start))
                                    near = first_eq is not None and first_eq <= usable * 0.3 and first_eq + part.w <= usable
                                    indent_to = first_eq if near else min(2 * page.size, max(0.0, usable - part.w))
                                    cur = [("", indent_to, None, -1)] if indent_to else []
                                    width = indent_to
                                if first_eq is None and part.eq is not None:
                                    first_eq = width + part.eq
                                adv = part.w + page.gap + page.size * 0.2
                                cur.append((FORMULA, adv, part, base + i))
                                width += adv
                            continue
                    adv = box.w + page.gap + page.size * 0.15
                    if display:
                        if any(c[0] for c in cur):
                            lines.append((cur, align, start))
                        if math_mode and box.w + 2 * page.size <= usable:
                            lines.append(([("", 2 * page.size, None, -1), (FORMULA, box.w, box, base + i)], "", start))
                        else:
                            lines.append(([(FORMULA, box.w, box, base + i)], "c", start))
                        cur, width = [], 0.0
                        continue
                    if width + adv > usable and cur:
                        lines.append((cur, align, start))
                        cur, width = [], 0.0
                    if first_eq is None and box.eq is not None:
                        first_eq = width + box.eq
                    cur.append((FORMULA, adv, box, base + i))
                    width += adv
                    continue
            g = glyphs.get(ch, para, i)          # also how a formula that does not parse shows up: as typed
            adv = g.advance * unit * (1 + rnd.uniform(-hand.spacing, hand.spacing) * 0.5) + page.gap
            if width + adv > usable and cur and ch not in NO_LINE_START:
                # don't cut a number, a Latin word or "2.5 V" in two: take the whole run to the next line
                k = _glued_run(cur, ch, para[i + 1] if i + 1 < len(para) else "")
                carry = cur[k:]
                lines.append((cur[:k], align, start))
                cur, width = carry, sum(c[1] for c in carry)
            cur.append((ch, adv, g, base + i))
            width += adv
        if cur:
            lines.append((cur, align, start))
        if not cont:
            eq_at = first_eq

    # 2. place each character with its own jitter
    pages: list[list[Placed]] = [[]]
    row = 0
    shear = math.tan(math.radians(hand.slant))
    low, low_tall = -1e9, False      # how far down the previous line reaches, and whether that was a formula
    for line, align, par in lines:
        # A tall formula (fraction, limits, cases) takes extra ruled lines above and below its own.
        boxes = [c[2] for c in line if isinstance(c[2], mathtex.Box)]
        room = page.line_pitch * 0.66      # how far a formula may reach before it takes another line
        top = min([b.top for b in boxes] + [-0.45 * page.size])
        bot = max([b.bot for b in boxes] + [0.42 * page.size])
        below = max([math.ceil((b.bot - room) / page.line_pitch) for b in boxes] + [0])
        if line:
            # not above the page's writing area, and not into the line before (only formulas are ever tall)
            while boxes and -top - row * page.line_pitch > room:
                row += 1
            while (boxes or low_tall) and page.top + row * page.line_pitch + top < low + 0.35:
                row += 1
            if row and row + below >= lines_per_page:
                pages.append([])
                row, low, low_tall = 0, -1e9, False
                while boxes and -top - row * page.line_pitch > room:
                    row += 1
            low, low_tall = page.top + row * page.line_pitch + bot, bool(boxes)
        elif row >= lines_per_page:
            pages.append([])
            row, low, low_tall = 0, -1e9, False
        base_y = page.top + row * page.line_pitch
        x = page.left + rnd.uniform(-hand.line_start, hand.line_start)
        if align:
            used = sum(c[1] for c in line)
            x += (usable - used) / (2 if align == "c" else 1)
        pages[-1].append(Placed("", [], src=par if not line else -1, par=par, x=page.left, y=base_y, w=0, row_w=usable))
        drift_end = rnd.uniform(-hand.drift, hand.drift)
        for ch, adv, g, src in line:
            if not ch:
                x += adv
                continue
            t = (x - page.left) / usable if usable else 0
            y = base_y + drift_end * t + rnd.uniform(-hand.baseline, hand.baseline)
            if isinstance(g, mathtex.Box):
                placed = Placed(ch, [], src=src, par=par, x=x, y=base_y, w=adv)
                placed.strokes = [_tremor(_dense([(x + px, y + py) for px, py in st]), hand.wobble * 0.6, rnd) for st in g.strokes]
                pages[-1].append(placed)
                x += adv
                continue
            k = unit * (1 + rnd.uniform(-hand.size, hand.size)) * (1 - rnd.uniform(0, hand.shrink))
            kx = k * (1 + rnd.uniform(-hand.xscale, hand.xscale))
            a = math.radians(rnd.uniform(-hand.rotate, hand.rotate))
            ca, sa = math.cos(a), math.sin(a)
            cx = g.advance / 2
            placed = Placed(ch, [], src=src, par=par, x=x, y=base_y, w=adv, bad=src in bad)
            for st in g.strokes:
                pts = []
                for gx, gy in st:
                    # rotate about the character centre, lean, then scale into mm
                    rx = (gx - cx) * ca - gy * sa
                    ry = (gx - cx) * sa + gy * ca
                    rx -= ry * shear
                    pts.append((x + adv / 2 + rx * kx, y + ry * k))
                placed.strokes.append(_tremor(pts, hand.wobble, rnd))
            pages[-1].append(placed)
            x += adv
        row += 1
    return pages
