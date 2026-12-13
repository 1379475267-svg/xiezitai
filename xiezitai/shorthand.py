"""数学模式: type homework the way you would say it, without $ or LaTeX.

    P(A)=1/5   int_0^2 2x dx   lim_{x->0} sin x/x   0<=x<1 => c=0.6   bar(ABC)

Everything that is not Chinese is set as math. Chinese stays ordinary handwriting, except inside brackets
(P(至少一人)) where it belongs to the formula. Two or more spaces, and each "=>", separate formulas so a long
line can wrap. A line ending in "{" opens a piecewise block closed by "}", and a line "表" starts a table
that ends at the next empty line. Positions refer to the typed text, so the preview can still be clicked.

Rule for "/": what is written without a space on each side goes on top and bottom. So 1/2x is one over 2x,
1/2 x is a half times x, and (1-a)/2 keeps its brackets only as grouping.
"""
from __future__ import annotations

import re

WORDS = {
    **{n: "\\" + n for n in ("sin cos tan cot sec csc arcsin arccos arctan ln log lg exp lim max min det "
                             "alpha beta gamma delta epsilon theta lambda mu pi rho sigma tau phi varphi psi omega "
                             "Gamma Delta Theta Lambda Sigma Phi Omega cdot times partial infty forall exists").split()},
    "oo": "\\infty", "inf": "\\infty", "int": "\\int", "iint": "\\iint", "sum": "\\sum", "prod": "\\prod",
    "Cov": "\\Cov", "Var": "\\Var",
}
WRAPPERS = {"sqrt": "\\sqrt", "bar": "\\overline", "hat": "\\hat", "vec": "\\vec", "tilde": "\\tilde"}
FUNCTIONS = {"sin", "cos", "tan", "cot", "sec", "csc", "arcsin", "arccos", "arctan", "ln", "log", "lg", "exp"}
SIGNS = [("<=>", "\\iff "), ("=>", "\\Rightarrow "), ("->", "\\to "), ("<=", "\\le "), (">=", "\\ge "), ("!=", "\\ne "),
         ("+-", "\\pm "), ("...", "\\cdots "), ("*", "\\cdot "), ("~", "\\sim "), ("%", "\\% "), ("#", "\\# "),
         ("$", "\\$ "), ("&", "\\& "), ("\\", "\\backslash ")]
OPENERS = {"(": ")", "[": "]", "{": "}", "（": "）"}
CLOSERS = set(OPENERS.values())

HAN = re.compile(r"[一-鿿]")
STOPS = "，。；：、？！“”‘’《》【】（）"                  # Chinese punctuation ends a formula
# A leading problem number stays ordinary text: 36.  (1)  （2）  3-1.  一、
NUMBER = re.compile(r"^\s*(?:\d+(?:-\d+)*[.、．](?!\d)|[(（]\d+[)）])\s*")
TOKEN = re.compile(r"\d+(?:\.\d+)?|[A-Za-z]+|<=>|=>|->|<=|>=|!=|\+-|\.\.\.|\s+|.", re.S)


# ---------------------------------------------------------------- one formula

class _Atom:
    def __init__(self, tex: str, kind: str = "ord", inner: str | None = None, glued: bool = False):
        self.tex = tex
        self.kind = kind          # ord | op | space
        self.inner = inner        # contents, when the atom is a bracketed group
        self.glued = glued        # written directly against the atom before it


def _close(tokens: list, i: int) -> int:
    """Index of the bracket that closes tokens[i], or -1."""
    depth = 0
    for j in range(i, len(tokens)):
        if tokens[j] in OPENERS:
            depth += 1
        elif tokens[j] in CLOSERS:
            depth -= 1
            if not depth:
                return j
    return -1


def _group(tokens: list, i: int) -> tuple[_Atom, int]:
    j = _close(tokens, i)
    opening, closing = tokens[i], tokens[j]
    inner = tokens[i + 1:j]
    body = _convert(inner, bars=opening == "{")
    left = {"(": "(", "（": "(", "[": "[", "{": "\\{"}[opening]
    right = {")": ")", "）": ")", "]": "]", "}": "\\}"}[closing]
    return _Atom(f"\\left{left} {body} \\right{right}", inner=body), j + 1


def _argument(tokens: list, i: int) -> tuple[str, int]:
    """What follows ^ or _ (or a root, a bar): a bracketed group without its brackets, a signed thing, or one token."""
    while i < len(tokens) and tokens[i].isspace():
        i += 1
    if i >= len(tokens):
        return "", i
    t = tokens[i]
    if t in OPENERS and _close(tokens, i) > 0:
        j = _close(tokens, i)
        return _convert(tokens[i + 1:j]), j + 1
    if t in "+-−":
        rest, j = _argument(tokens, i + 1)
        return ("-" if t in "-−" else "+") + rest, j
    if t.isalpha() and t not in WORDS and len(t) > 1 and t.isascii():
        tokens[i:i + 1] = list(t)                # x_ij keeps both letters; a single ^k takes one
        return "".join(tokens[i:i + len(t)]) if len(t) == 2 else tokens[i], i + (2 if len(t) == 2 else 1)
    return _word(t), i + 1


def _word(t: str) -> str:
    if t in WORDS:
        return WORDS[t] + " "
    for sign, tex in SIGNS:
        if t == sign:
            return tex
    return t


def _atoms(tokens: list, bars: bool) -> list:
    tokens = list(tokens)
    out: list[_Atom] = []
    i, spaced = 0, True
    bar_count = sum(1 for t in tokens if t == "|")
    while i < len(tokens):
        t = tokens[i]
        if t.isspace():
            spaced, i = True, i + 1
            continue
        glued, spaced = not spaced, False
        if t in OPENERS and _close(tokens, i) > 0:
            atom, i = _group(tokens, i)
        elif t in ("^", "_"):
            arg, i = _argument(tokens, i + 1)
            if not out:
                out.append(_Atom("{}"))
            out[-1].tex += f"{t}{{{arg}}}"
            out[-1].inner = None
            continue
        elif t == "'":
            if not out:
                out.append(_Atom("{}"))
            out[-1].tex += "'"
            i += 1
            continue
        elif t in WRAPPERS:
            arg, i = _argument(tokens, i + 1)
            atom = _Atom(f"{WRAPPERS[t]}{{{arg}}}")
        elif t in FUNCTIONS:
            atom, i = _Atom(WORDS[t] + " "), i + 1
            atom.kind = "func"
        elif HAN.match(t):
            j = i
            while j < len(tokens) and HAN.match(tokens[j]):
                j += 1
            atom, i = _Atom("\\text{" + "".join(tokens[i:j]) + "}"), j
        elif len(t) > 1 and t.isalpha() and t.isascii() and t not in WORDS:   # ABC is A B C
            if t[0] == "d" and len(t) == 2 and any(a.tex.startswith(("\\int", "\\iint")) for a in out):
                atom = _Atom("\\mathrm{d}" + t[1])          # dx, dy inside an integral
                i += 1
            else:
                tokens[i:i + 1] = list(t)
                spaced = not glued
                continue
        elif t in "+-−=<>≤≥≠,，;:" or t in [s for s, _ in SIGNS] or t in "×÷±→⇒∼≈":
            tex = "," if t == "，" else _word(t)
            atom, i = _Atom(tex, "op"), i + 1
        elif t == "|":
            tex = "\\middle|" if bars and bar_count == 1 else "|"
            atom, i = _Atom(tex, "op"), i + 1
        elif t == "/":
            atom, i = _Atom("/", "slash"), i + 1
        elif t == ".":                                   # a full stop, not part of the number before it
            atom, i = _Atom(".\\ ", "op"), i + 1
        elif t in "{}":
            atom, i = _Atom("\\" + t), i + 1
        else:
            atom, i = _Atom(_word(t)), i + 1
            if len(t) == 1 and t.isalpha() and t.isascii() and i < len(tokens) and tokens[i].isdigit():
                atom = _Atom(f"{t}_{{{tokens[i]}}}")       # H1 is H with a small 1
                i += 1
        atom.glued = glued
        out.append(atom)
    return out


def _fractions(atoms: list) -> str:
    """Join atoms, turning every "/" into a fraction of the glued runs on both sides."""
    out: list[_Atom] = []
    i = 0
    while i < len(atoms):
        a = atoms[i]
        if a.kind != "slash" or not out or i + 1 >= len(atoms) or out[-1].kind == "op":
            out.append(a)
            i += 1
            continue
        top = [out.pop()]
        while out and top[0].glued and out[-1].kind != "op":
            top.insert(0, out.pop())
        if out and out[-1].kind == "func":               # sin x/x: the function belongs on top
            top.insert(0, out.pop())
        first = atoms[i + 1]
        bottom = [first]
        j = i + 2
        if first.kind == "func" and j < len(atoms):
            bottom.append(atoms[j])
            j += 1
        while j < len(atoms) and atoms[j].glued and atoms[j].kind not in ("op", "slash"):
            bottom.append(atoms[j])
            j += 1

        def side(parts: list) -> str:
            if len(parts) == 1 and parts[0].inner is not None and parts[0].tex.startswith("\\left("):
                return parts[0].inner                    # brackets only grouped it
            return "".join(p.tex for p in parts)

        out.append(_Atom(f"\\frac{{{side(top)}}}{{{side(bottom)}}}", glued=top[0].glued))
        i = j
    return "".join(a.tex for a in out)


def _convert(tokens: list, bars: bool = False) -> str:
    return _fractions(_atoms(tokens, bars))


def to_latex(text: str) -> str:
    return _convert(TOKEN.findall(text))


# ---------------------------------------------------------------- finding formulas in a line

def spans(line: str) -> list[tuple[int, int, str]]:
    """(start, end, latex) for every formula in an ordinary line of math-mode text."""
    m = NUMBER.match(line)
    i = m.end() if m else 0
    out: list[tuple[int, int, str]] = []
    start, depth = None, 0

    def finish(end: int) -> None:
        nonlocal start
        if start is None:
            return
        chunk = line[start:end].rstrip()
        stop = start + len(chunk)
        lead = len(chunk) - len(chunk.lstrip())
        chunk = chunk.strip()
        while chunk[:1] in (",", ".", ";", ":"):          # punctuation left over from the Chinese before it
            rest = chunk[1:].lstrip()
            lead += len(chunk) - len(rest)
            chunk = rest
        while chunk.endswith(".") and not chunk.endswith("..."):
            chunk, stop = chunk[:-1].rstrip(), stop - 1
        if chunk and re.search(r"[A-Za-z0-9=<>+\-*/^_|()∑∫∞≤≥≠⇒→]", chunk):
            out.append((start + lead, stop, to_latex(chunk)))
        start = None

    while i < len(line):
        c = line[i]
        if c == "$":                                     # explicit $…$ is handled by the caller
            finish(i)
            j = line.find("$$" if line.startswith("$$", i) else "$", i + 2 if line.startswith("$$", i) else i + 1)
            if j > 0:
                i = j + (2 if line.startswith("$$", i) else 1)
                depth = 0
                continue
        if depth == 0 and (HAN.match(c) or c in STOPS):
            finish(i)
        elif depth == 0 and line.startswith("  ", i):
            finish(i)
        elif depth == 0 and line.startswith("=>", i) and start is not None and line[start:i].strip():
            finish(i)
            start = i                                    # the arrow begins the next piece
            i += 2
            continue
        elif start is None and not c.isspace():
            start = i
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth = max(0, depth - 1)
        i += 1
    finish(len(line))
    return out


# ---------------------------------------------------------------- multi-line blocks

def _cases(head: str, rows: list[str]) -> str:
    body = []
    for row in rows:
        parts = re.split(r"\s{2,}|\t|[:：]\s*", row.strip(), maxsplit=1)
        if len(parts) == 1:
            parts = row.strip().split(None, 1)
        body.append(" & ".join(to_latex(p.strip().rstrip(",，")) if p.strip() else "" for p in parts))
    prefix = to_latex(head) if head.strip() else ""
    return prefix + "\\begin{cases} " + " \\\\ ".join(body) + " \\end{cases}"


def _table(rows: list[str]) -> str:
    cells = [r.split() for r in rows]
    width = max(len(r) for r in cells)
    body = []
    for n, row in enumerate(cells):
        out = []
        for k, cell in enumerate(row):
            m = re.fullmatch(r"([A-Za-z]+)\\([A-Za-z]+)", cell)
            out.append(f"\\diagbox{{{m.group(1)}}}{{{m.group(2)}}}" if m and n == 0 and k == 0 else to_latex(cell))
        body.append(" & ".join(out))
    return "\\begin{array}{" + "c" * width + "} " + " \\\\ ".join(body) + " \\end{array}"


def block(lines: list[str], i: int) -> tuple[int, int, str, str] | None:
    """If a block starts at lines[i]: (number of lines it takes, column of the block in that line,
    leading problem number to keep as text, latex)."""
    line = lines[i]
    stripped = line.strip()
    m = NUMBER.match(line)
    head_at = m.end() if m else len(line) - len(line.lstrip())
    rest = line[head_at:].strip()
    if rest == "表":
        rows, j = [], i + 1
        while j < len(lines) and lines[j].strip():
            rows.append(lines[j])
            j += 1
        used = j - i + (1 if j < len(lines) else 0)      # the empty line that ends the table is not written
        return (used, head_at, line[:head_at].strip(), _table(rows)) if rows else None
    if stripped.endswith("{"):
        rows, j = [], i + 1
        while j < len(lines) and lines[j].strip() != "}":
            rows.append(lines[j])
            j += 1
        if j >= len(lines) or not [r for r in rows if r.strip()]:
            return None
        head = line[head_at:].rstrip()[:-1]
        return j - i + 1, head_at, line[:head_at].strip(), _cases(head, [r for r in rows if r.strip()])
    return None
