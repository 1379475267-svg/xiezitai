"""A small LaTeX-math typesetter that outputs pen strokes.

Covers what calculus and probability homework uses: sub/superscripts, fractions, roots, limits above and
below lim / sum / integrals, stretchy brackets, cases and matrices, Greek letters and the usual symbols.
Glyphs come from the caller (single-line strokes); fraction bars, roots and big brackets are drawn here so
they can be any size.

Coordinates are millimetres, y pointing down, y = 0 on the centre line of normal text (the same convention
as skeleton.glyph). For LXGW WenKai the baseline sits at +0.316 and the minus sign at +0.081 of the size.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from . import skeleton as S

BASELINE = 0.316
AXIS = 0.081
SCRIPT = 0.68          # size of sub/superscripts relative to their base
MIN_SIZE = 2.6         # mm; smaller than this the pen strokes run into each other

GREEK = dict(zip(
    "alpha beta gamma delta epsilon varepsilon zeta eta theta vartheta iota kappa lambda mu nu xi pi rho sigma "
    "tau upsilon phi varphi chi psi omega Gamma Delta Theta Lambda Xi Pi Sigma Phi Psi Omega".split(),
    "αβγδεεζηθθικλμνξπρστυφφχψωΓΔΘΛΞΠΣΦΨΩ",
))
SYMBOLS = {
    "infty": "∞", "to": "→", "rightarrow": "→", "Rightarrow": "⇒", "Leftrightarrow": "⇔", "leq": "≤", "le": "≤",
    "geq": "≥", "ge": "≥", "neq": "≠", "ne": "≠", "sim": "∼", "approx": "≈", "equiv": "≡", "in": "∈",
    "notin": "∉", "subset": "⊂", "cup": "∪", "cap": "∩", "cdot": "·", "times": "×", "div": "÷", "pm": "±",
    "mp": "∓", "partial": "∂", "nabla": "∇", "forall": "∀", "exists": "∃", "emptyset": "∅", "cdots": "⋯",
    "ldots": "…", "dots": "…", "vdots": "⋮", "mid": "|", "vert": "|", "lbrace": "{", "rbrace": "}",
    "{": "{", "}": "}", "|": "‖", "%": "%", "#": "#", "_": "_", "&": "&", "$": "$", "angle": "∠",
    "perp": "⊥", "parallel": "∥", "leqslant": "≤", "geqslant": "≥", "implies": "⇒",
    "Longrightarrow": "⇒", "iff": "⇔", "backslash": "\\", "circ": "°", "prime": "′", "therefore": "∴", "because": "∵", **GREEK,
}
FUNCTIONS = {"sin", "cos", "tan", "cot", "sec", "csc", "arcsin", "arccos", "arctan", "ln", "log", "lg", "exp",
             "lim", "max", "min", "sup", "inf", "det", "Cov", "Var"}
LIMIT_FUNCTIONS = {"lim", "max", "min", "sup", "inf"}
BIG = {"sum": "∑", "prod": "∏", "int": "∫", "iint": "∬", "iiint": "∭", "oint": "∮", "bigcup": "∪", "bigcap": "∩"}
SPACES = {",": 0.16, ":": 0.22, ";": 0.28, " ": 0.3, "quad": 1.0, "qquad": 2.0, "!": -0.1}
ACCENTS = {"bar", "overline", "hat", "widehat", "tilde", "vec", "dot"}
RELATIONS = set("=<>≤≥≠∼≈≡→⇒⇔∈∉⊂∴∵")
BINARIES = set("+−±∓×÷·∪∩")
MATRICES = {"matrix": ("", ""), "pmatrix": ("(", ")"), "bmatrix": ("[", "]"), "vmatrix": ("|", "|"),
            "Bmatrix": ("{", "}"), "cases": ("{", ""), "aligned": ("", ""), "array": ("", "")}


class MathError(ValueError):
    pass


@dataclass
class Box:
    w: float = 0.0
    top: float = 0.0       # highest point (negative is above the centre line)
    bot: float = 0.0       # lowest point
    strokes: list = field(default_factory=list)
    eq: float | None = None      # where the first "=" of a line starts, for lining up continuation lines

    def moved(self, dx: float, dy: float) -> "Box":
        return Box(self.w, self.top + dy, self.bot + dy, [[(x + dx, y + dy) for x, y in s] for s in self.strokes])

    def scaled(self, f: float) -> "Box":
        return Box(self.w * f, self.top * f, self.bot * f, [[(x * f, y * f) for x, y in s] for s in self.strokes])

    def add(self, other: "Box", dx: float = 0.0, dy: float = 0.0) -> None:
        m = other.moved(dx, dy)
        first = not self.strokes
        self.strokes += m.strokes
        self.top = m.top if first else min(self.top, m.top)
        self.bot = m.bot if first else max(self.bot, m.bot)

    def line(self, *pts) -> None:
        ys = [p[1] for p in pts]
        first = not self.strokes
        self.strokes.append(list(pts))
        self.top = min(ys) if first else min(self.top, *ys)
        self.bot = max(ys) if first else max(self.bot, *ys)


# ---------------------------------------------------------------- parsing

TOKEN = re.compile(r"\\[A-Za-z]+|\\.|[{}^_&']|\s+|.", re.S)


class Parser:
    def __init__(self, src: str):
        self.toks = TOKEN.findall(src)
        self.i = 0

    def peek(self):
        while self.i < len(self.toks) and self.toks[self.i].isspace():
            self.i += 1
        return self.toks[self.i] if self.i < len(self.toks) else None

    def take(self):
        t = self.peek()
        if t is None:
            raise MathError("公式不完整")
        self.i += 1
        return t

    def raw_group(self) -> str:
        """The literal text inside {...}, spaces kept (for \\text and \\begin)."""
        if self.take() != "{":
            raise MathError("缺少 {")
        depth, out = 1, []
        while self.i < len(self.toks):
            t = self.toks[self.i]
            self.i += 1
            depth += {"{": 1, "}": -1}.get(t, 0)
            if not depth:
                return "".join(out)
            out.append(t)
        raise MathError("缺少 }")

    def seq(self, stops: tuple = ()) -> list:
        nodes: list = []
        while True:
            t = self.peek()
            if t is None or t in stops:
                return nodes
            if t in ("^", "_"):
                self.i += 1
                base = nodes.pop() if nodes else ("group", [])
                if base[0] != "script":
                    base = ("script", base, None, None)
                arg = self.atom()
                _, b, sup, sub = base
                nodes.append(("script", b, arg, sub) if t == "^" else ("script", b, sup, arg))
                continue
            if t == "'":
                self.i += 1
                base = nodes.pop() if nodes else ("group", [])
                if base[0] != "script":
                    base = ("script", base, None, None)
                _, b, sup, sub = base
                prime = ("sym", "′")
                nodes.append(("script", b, ("group", [sup, prime]) if sup else prime, sub))
                continue
            nodes.append(self.atom())

    def atom(self):
        t = self.take()
        if t == "{":
            inner = self.seq(("}",))
            self.take()
            return ("group", inner)
        if t == "}":
            raise MathError("多了一个 }")
        if not t.startswith("\\"):
            return ("sym", "−" if t == "-" else t)
        name = t[1:]
        if name in ("frac", "dfrac", "tfrac"):
            return ("frac", self.atom(), self.atom())
        if name == "diagbox":
            return ("diagbox", self.atom(), self.atom())
        if name == "hline":
            return ("hline",)
        if name == "binom":
            return ("delim", "(", [("env", "matrix", [[[self.atom()]], [[self.atom()]]])], ")")
        if name == "sqrt":
            index = None
            if self.peek() == "[":
                self.i += 1
                index = ("group", self.seq(("]",)))
                self.take()
            return ("sqrt", self.atom(), index)
        if name in BIG:
            return ("big", BIG[name])
        if name in FUNCTIONS:
            return ("func", name)
        if name in ACCENTS:
            return ("accent", name, self.atom())
        if name in ("text", "mathrm", "textrm", "mbox", "operatorname"):
            return ("text", self.raw_group())
        if name in ("mathbf", "boldsymbol", "mathbb", "mathit", "mathcal"):
            return self.atom()
        if name in SPACES:
            return ("space", SPACES[name])
        if name in ("limits", "nolimits", "displaystyle"):
            return ("group", [])
        if name == "left":
            return self.delimited()
        if name == "mid":
            return ("group", [("space", 0.18), ("sym", "|"), ("space", 0.18)])
        if name == "middle":
            return ("middle", self.delim_name())
        if name == "begin":
            return self.environment()
        if name in SYMBOLS:
            return ("sym", SYMBOLS[name])
        if name == "\\":
            raise MathError("换行 \\\\ 只能用在 cases 或矩阵里")
        raise MathError(f"不认识的命令 \\{name}")

    def delim_name(self) -> str:
        t = self.take()
        if t.startswith("\\"):
            t = SYMBOLS.get(t[1:], t[1:])
        return "" if t == "." else t

    def delimited(self):
        opening = self.delim_name()
        inner = self.seq(("\\right",))
        if self.take() != "\\right":
            raise MathError("\\left 缺少配对的 \\right")
        return ("delim", opening, inner, self.delim_name())

    def environment(self):
        name = self.raw_group().strip()
        if name not in MATRICES:
            raise MathError(f"不支持的环境 {name}")
        spec = self.raw_group().replace(" ", "") if name == "array" else ""
        rows, row = [], []
        while True:
            row.append(self.seq(("&", "\\\\", "\\end")))
            t = self.take()
            if t == "&":
                continue
            rows.append(row)
            row = []
            if t == "\\end":
                self.raw_group()
                break
        if rows and len(rows[-1]) == 1 and not rows[-1][0]:
            rows.pop()
        return ("env", name, rows, spec)


# ---------------------------------------------------------------- layout

class Setter:
    def __init__(self, get_glyph, display: bool, pitch: float | None = None):
        self.get = get_glyph
        self.display = display
        self.pitch = pitch

    # -- glyphs

    def glyph(self, ch: str, size: float, italic: bool = False) -> Box:
        g = self.get(ch)
        k = size / S.EM
        lean = 0.18 if italic else 0.0
        base = BASELINE * size
        strokes = [[(x * k + (base - y * k) * lean, y * k) for x, y in s] for s in g.strokes if len(s) > 1]
        w = g.advance * k
        ys = [y for s in strokes for _, y in s]
        return Box(w, min(ys, default=0.0), max(ys, default=0.0), strokes)

    def word(self, text: str, size: float) -> Box:
        out = Box()
        for ch in text:
            if ch == " ":
                out.w += size * 0.3
                continue
            b = self.glyph(ch, size)
            out.add(b, out.w)
            out.w += b.w
        return out

    # -- sequences

    def row(self, nodes: list, size: float) -> Box:
        out = Box()
        prev = None          # class of the previous atom: None, "ord", "rel", "bin", "open", "punct"
        for node in nodes:
            kind, pad_l, pad_r = "ord", 0.0, 0.0
            sym = node[1] if node[0] == "sym" else None
            if sym is not None:
                if sym in RELATIONS:
                    kind, pad_l, pad_r = "rel", 0.2, 0.2
                elif sym in BINARIES:
                    if prev in (None, "rel", "bin", "open", "punct"):
                        kind = "open"            # a sign, not an operator: no space after it
                    else:
                        kind, pad_l, pad_r = "bin", 0.13, 0.13
                elif sym in "([{":
                    kind = "open"
                elif sym in ",;":
                    kind, pad_r = "punct", 0.18
                elif sym == "|":
                    pad_l = pad_r = 0.05
            box = self.node(node, size)
            if sym in ("=", "⇒") and out.eq is None:
                out.eq = out.w + pad_l * size
            if node[0] in ("func", "big") or (node[0] == "script" and node[1][0] in ("func", "big")):
                pad_l = 0.12 if prev == "ord" else 0.0
                pad_r = 0.14
                kind = "open"
            out.w += pad_l * size
            out.add(box, out.w)
            out.w += box.w + pad_r * size
            prev = kind
        return out

    def node(self, node, size: float) -> Box:
        kind = node[0]
        if kind == "sym":
            ch = node[1]
            italic = ch.isascii() and ch.isalpha() or "α" <= ch <= "ω"
            if ch in "{}":
                return self.bracket(ch, -0.45 * size, 0.45 * size, size)
            b = self.glyph(ch, size, italic)
            b.w += size * 0.04
            return b
        if kind == "group":
            return self.row(node[1], size)
        if kind == "space":
            return Box(node[1] * size)
        if kind == "text":
            return self.word(node[1], size)
        if kind == "func":
            return self.word(node[1], size)
        if kind == "big":
            return self.big(node[1], size)
        if kind == "script":
            return self.script(node[1], node[2], node[3], size)
        if kind == "frac":
            return self.frac(node[1], node[2], size)
        if kind == "sqrt":
            return self.sqrt(node[1], node[2], size)
        if kind == "accent":
            return self.accent(node[1], node[2], size)
        if kind == "delim":
            return self.delimited(node[1], node[2], node[3], size)
        if kind == "env":
            if node[1] == "array":
                return self.table(node[2], node[3], size)
            return self.environment(node[1], node[2], size)
        if kind == "diagbox":
            return self.diagbox(node[1], node[2], size)
        if kind == "hline":
            return Box()
        if kind == "middle":
            return self.glyph(node[1] or " ", size)
        raise MathError(f"无法排版 {kind}")

    def big(self, ch: str, size: float) -> Box:
        integral = ch in "∫∬∮"
        sx, sy = (1.25, 1.9) if integral else (1.45, 1.45)
        if not self.display:
            sx, sy = (1.0, 1.4) if integral else (1.1, 1.1)
        b = self.glyph(ch, size)
        mid = AXIS * size
        strokes = [[(x * sx, mid + (y - (b.top + b.bot) / 2) * sy) for x, y in s] for s in b.strokes]
        ys = [y for s in strokes for _, y in s]
        return Box(b.w * sx, min(ys, default=0.0), max(ys, default=0.0), strokes)

    def script(self, base_node, sup_node, sub_node, size: float) -> Box:
        base = self.node(base_node, size)
        small = max(MIN_SIZE, size * SCRIPT)
        sup = self.node(sup_node, small) if sup_node else None
        sub = self.node(sub_node, small) if sub_node else None
        stacked = (base_node[0] == "big" and base_node[1] not in "∫∬∮" and self.display) or (
            base_node[0] == "func" and base_node[1] in LIMIT_FUNCTIONS)
        out = Box()
        if stacked:                                   # limits below and above
            w = max(base.w, sup.w if sup else 0, sub.w if sub else 0)
            out.add(base, (w - base.w) / 2)
            if sup:
                out.add(sup, (w - sup.w) / 2, base.top - 0.14 * size - sup.bot)
            if sub:
                out.add(sub, (w - sub.w) / 2, base.bot + 0.14 * size - sub.top)
            out.w = w
            return out
        out.add(base)
        baseline = BASELINE * size
        integral = base_node[0] == "big" and base_node[1] in "∫∬∮"
        width = 0.0
        if sup:
            line = baseline - 0.45 * size
            if integral or base.top < -0.55 * size:
                line = base.top + 0.34 * size
            out.add(sup, base.w, line - BASELINE * small)
            width = sup.w
        if sub:
            line = baseline + 0.16 * size
            if integral or base.bot > 0.55 * size:
                line = base.bot + 0.08 * size
            dx = base.w - (0.25 * size if integral else 0.0)
            out.add(sub, dx, line - BASELINE * small)
            width = max(width, sub.w + dx - base.w)
        out.w = base.w + width + 0.04 * size
        return out

    def frac(self, num_node, den_node, size: float) -> Box:
        inner = size * 0.92 if self.display else max(MIN_SIZE, size * 0.8)
        was, self.display = self.display, False
        num, den = self.node(num_node, inner), self.node(den_node, inner)
        self.display = was
        w = max(num.w, den.w) + 0.24 * size
        axis, gap = AXIS * size, 0.13 * size
        out = Box()
        out.line((0.04 * size, axis), (w - 0.04 * size, axis))
        out.add(num, (w - num.w) / 2, axis - gap - num.bot)
        out.add(den, (w - den.w) / 2, axis + gap - den.top)
        out.w = w
        return out

    def sqrt(self, body_node, index_node, size: float) -> Box:
        body = self.node(body_node, size)
        top = min(body.top, -0.35 * size) - 0.16 * size
        bot = max(body.bot, 0.32 * size)
        lead = 0.55 * size
        out = Box()
        out.line((0.02 * size, AXIS * size + 0.05 * size), (0.14 * size, AXIS * size - 0.03 * size),
                 (0.28 * size, bot), (0.48 * size, top), (lead + body.w + 0.1 * size, top))
        out.add(body, lead)
        if index_node:
            index = self.node(index_node, max(MIN_SIZE, size * 0.5))
            out.add(index, 0.0, AXIS * size - 0.12 * size - index.bot)
        out.w = lead + body.w + 0.16 * size
        return out

    def accent(self, kind: str, body_node, size: float) -> Box:
        body = self.node(body_node, size)
        out = Box()
        out.add(body)
        y = body.top - 0.12 * size
        x0, x1, mid = 0.08 * size, max(body.w - 0.02 * size, 0.3 * size), body.w / 2 + 0.05 * size
        if kind in ("bar", "overline"):
            out.line((x0, y), (x1, y))
        elif kind in ("hat", "widehat"):
            out.line((mid - 0.18 * size, y), (mid, y - 0.14 * size), (mid + 0.18 * size, y))
        elif kind == "tilde":
            out.line(*[(mid - 0.2 * size + 0.4 * size * t / 8, y - 0.06 * size * math.sin(2 * math.pi * t / 8)) for t in range(9)])
        elif kind == "vec":
            out.line((x0, y), (x1, y))
            out.line((x1 - 0.14 * size, y - 0.08 * size), (x1, y), (x1 - 0.14 * size, y + 0.08 * size))
        else:
            out.line((mid, y), (mid + 0.05 * size, y + 0.01 * size))
        out.w = body.w
        return out

    def bracket(self, ch: str, top: float, bot: float, size: float) -> Box:
        h, mid = bot - top, (top + bot) / 2
        if ch in ("|", "‖"):
            out = Box()
            for i in range(2 if ch == "‖" else 1):
                x = 0.1 * size + i * 0.14 * size
                out.line((x, top), (x, bot))
            out.w = 0.2 * size + (0.14 * size if ch == "‖" else 0)
            return out
        if ch in ("[", "]"):
            w = 0.24 * size
            pts = [(w, top), (0, top), (0, bot), (w, bot)]
        elif ch in ("(", ")"):
            w = min(0.3 * size + h * 0.04, 0.6 * size)
            pts = [(w * (1 - 0.85 * math.sin(math.pi * t / 14)), top + h * t / 14) for t in range(15)]
        elif ch in ("{", "}"):
            w = min(0.36 * size + h * 0.03, 0.65 * size)
            e = min(0.3 * size, h * 0.12)
            pts = [(w, top), (w * 0.55, top + e * 0.4), (w * 0.5, top + e * 1.4), (w * 0.5, mid - e), (w * 0.4, mid - e * 0.35),
                   (0, mid), (w * 0.4, mid + e * 0.35), (w * 0.5, mid + e), (w * 0.5, bot - e * 1.4), (w * 0.55, bot - e * 0.4), (w, bot)]
        elif ch in ("⌊", "⌋", "⌈", "⌉"):            # floor and ceiling: a square bracket missing one foot
            w = 0.24 * size
            pts = [(0, top), (0, bot), (w, bot)] if ch in "⌊⌋" else [(w, top), (0, top), (0, bot)]
        elif ch in ("⟨", "⟩", "<", ">"):
            w = 0.3 * size
            pts = [(w, top), (0, mid), (w, bot)]
        else:
            raise MathError(f"不支持的括号 {ch}")
        if ch in (")", "]", "}", "⟩", ">", "⌋", "⌉"):
            pts = [(w - x, y) for x, y in pts]
        out = Box()
        out.line(*[(x + 0.04 * size, y) for x, y in pts])
        out.w = w + 0.1 * size
        return out

    def delimited(self, opening: str, inner: list, closing: str, size: float) -> Box:
        # \middle bars are as tall as whatever is around them, so lay the pieces out first.
        parts, bars, chunk = [], [], []
        for node in inner:
            if node[0] == "middle":
                parts.append(self.row(chunk, size))
                bars.append(node[1])
                chunk = []
            else:
                chunk.append(node)
        parts.append(self.row(chunk, size))
        top = min([p.top for p in parts] + [-0.38 * size]) - 0.06 * size
        bot = max([p.bot for p in parts] + [0.36 * size]) + 0.06 * size
        out = Box()

        def put(box: Box) -> None:
            out.add(box, out.w)
            out.w += box.w

        if opening:
            put(self.bracket(opening, top, bot, size))
        for i, part in enumerate(parts):
            put(part)
            if i < len(bars):
                out.w += 0.1 * size
                put(self.bracket(bars[i], top, bot, size) if bars[i] else Box())
                out.w += 0.1 * size
        if closing:
            put(self.bracket(closing, top, bot, size))
        return out

    def diagbox(self, low_node, high_node, size: float) -> Box:
        """The split corner cell of a distribution table: X below left, Y above right, a slash between."""
        low, high = self.node(low_node, size), self.node(high_node, size)
        out = Box()
        out.add(low, 0.0, 0.28 * size)
        out.add(high, low.w + 0.45 * size, -0.28 * size)
        out.line((0.15 * size, -0.55 * size), (low.w + high.w + 0.3 * size, 0.6 * size))
        out.w = low.w + high.w + 0.45 * size
        return out

    def table(self, rows: list, spec: str, size: float) -> Box:
        """array: rows exactly one ruled line apart, so a distribution table sits on the paper's lines.
        The column spec takes l / c / r and | for upright rules; \\hline draws a horizontal rule."""
        was, self.display = self.display, False
        lines, rules = [], []
        for row in rows:
            if row and row[0] and row[0][0][0] == "hline":
                rules.append(len(lines))
                row = [row[0][1:]] + row[1:]
                if len(row) == 1 and not row[0]:
                    continue
            lines.append([self.row(cell, size) for cell in row])
        self.display = was
        if not lines:
            return Box()
        aligns = [c for c in spec if c in "lcr"]
        bars, seen = set(), 0
        for c in spec:
            if c == "|":
                bars.add(seen)
            elif c in "lcr":
                seen += 1
        ncol = max(len(r) for r in lines)
        widths = [max((r[i].w for r in lines if i < len(r)), default=0.0) for i in range(ncol)]
        step = self.pitch or 1.45 * size
        first = -((len(lines) - 1) // 2) * step     # whole lines, so every row lands on a rule
        gap = 0.9 * size
        edges = [0.0]
        for wd in widths:
            edges.append(edges[-1] + wd + gap)
        out = Box()
        for n, row in enumerate(lines):
            for i, cell in enumerate(row):
                how = aligns[i] if i < len(aligns) else "c"
                spare = widths[i] - cell.w
                dx = edges[i] + gap / 2 + {"l": 0.0, "c": spare / 2, "r": spare}[how]
                out.add(cell, dx, first + n * step)
        top, bot = first - step / 2, first + (len(lines) - 0.5) * step
        for i in sorted(bars):
            out.line((edges[min(i, ncol)], top), (edges[min(i, ncol)], bot))
        for n in rules:
            out.line((0.0, first + (n - 0.5) * step), (edges[-1], first + (n - 0.5) * step))
        out.w = edges[-1]
        return out

    def environment(self, name: str, rows: list, size: float) -> Box:
        was, self.display = self.display, False
        cells = [[self.row(c, size) for c in r] for r in rows]
        self.display = was
        if not cells:
            return Box()
        ncol = max(len(r) for r in cells)
        widths = [max((r[c].w for r in cells if c < len(r)), default=0.0) for c in range(ncol)]
        gap_x = (0.9 if name in ("cases", "aligned") else 0.7) * size
        gap_y = 0.34 * size
        body = Box()
        y = 0.0
        # Piecewise functions of three rows or more are written one row to a ruled line, like a table.
        if name == "cases" and self.pitch and len(cells) >= 3:
            steps = [math.ceil((max([c.bot for c in r] + [0.34 * size]) - min([c.top for c in r] + [-0.36 * size])
                                + 0.12 * size) / self.pitch) for r in cells]
            at, ys = 0, []
            for k in steps:
                ys.append(at)
                at += max(1, k)
            middle = ys[(len(ys) - 1) // 2]
            for r, row_at in zip(cells, ys):
                x = 0.0
                for i, cell in enumerate(r):
                    body.add(cell, x, (row_at - middle) * self.pitch)
                    x += widths[i] + gap_x
            body.w = sum(widths) + gap_x * (ncol - 1)
            b = self.bracket("{", -middle * self.pitch - 0.45 * size, (ys[-1] - middle) * self.pitch + 0.45 * size, size)
            out = Box()
            out.add(b)
            out.w = b.w + 0.1 * size
            out.add(body, out.w)
            out.w += body.w
            return out
        for r in cells:
            top = min([c.top for c in r] + [-0.36 * size])
            bot = max([c.bot for c in r] + [0.34 * size])
            line = y - top
            x = 0.0
            for i, cell in enumerate(r):
                dx = x if name in ("cases", "aligned") else x + (widths[i] - cell.w) / 2
                body.add(cell, dx, line)
                x += widths[i] + gap_x
            y = line + bot + gap_y
        height = y - gap_y
        body = body.moved(0.0, AXIS * size - height / 2)
        body.w = sum(widths) + gap_x * (ncol - 1)
        opening, closing = MATRICES[name]
        if not opening and not closing:
            return body
        top, bot = AXIS * size - height / 2 - 0.05 * size, AXIS * size + height / 2 + 0.05 * size
        out = Box()
        if opening:
            b = self.bracket(opening, top, bot, size)
            out.add(b)
            out.w = b.w + 0.1 * size
        out.add(body, out.w)
        out.w += body.w
        if closing:
            b = self.bracket(closing, top, bot, size)
            out.add(b, out.w + 0.1 * size)
            out.w += b.w + 0.1 * size
        return out


def pieces(latex: str, size: float, get_glyph, pitch: float | None = None) -> list:
    """A long inline formula cut before its = / ⇒ signs (then + and −) so it can continue on the next line.
    Returns a list of (box, starts_with_relation); one element when there is nowhere to cut."""
    nodes = Parser(latex).seq()
    setter = Setter(get_glyph, False, pitch)
    cuts = [i for i, n in enumerate(nodes) if i and n[0] == "sym" and n[1] in "=⇒≈"]
    chunks = [nodes[a:z] for a, z in zip([0, *cuts], [*cuts, len(nodes)])]
    out = []
    for chunk in chunks:
        rel = chunk and chunk[0][0] == "sym" and chunk[0][1] in "=⇒≈"
        inner = [i for i, n in enumerate(chunk) if i > 1 and n[0] == "sym" and n[1] in "+−"]
        for k, (a, z) in enumerate(zip([0, *inner], [*inner, len(chunk)])):
            out.append((setter.row(chunk[a:z], size), bool(rel) and k == 0))
    return out


def layout(latex: str, size: float, get_glyph, display: bool = False, pitch: float | None = None) -> Box:
    """`get_glyph(ch)` -> skeleton.Glyph. Raises MathError on input it cannot typeset."""
    parser = Parser(latex)
    nodes = parser.seq()
    if parser.peek() is not None:
        raise MathError("公式里有多余的内容")
    return Setter(get_glyph, display, pitch).row(nodes, size)
