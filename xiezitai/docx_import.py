"""Read a .docx into the text box: paragraphs stay text, Word equations become $LaTeX$ (see mathtex.py).

Only equations made with Word's own equation editor (OMML) can be read. MathType / old "Equation 3.0" objects
and pictures are counted and reported so the user knows what to fill in by hand.
"""
from __future__ import annotations

import io
import re
import zipfile
from xml.etree import ElementTree as ET

from . import mathtex, shorthand

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
MAX_XML = 30 * 1024 * 1024

# Characters Word puts into equations that need a LaTeX spelling.
ESCAPE = {"\\": "\\backslash ", "{": "\\{", "}": "\\}", "%": "\\% ", "#": "\\# ", "&": "\\& ", "$": "\\$ ",
          "_": "\\_ ", "^": "\\hat{} ", "∣": "|"}
INVISIBLE = {"⁡", "⁢", "⁣", "⁤", "​", "﻿"}   # "function application" and friends
ACCENTS = {"̂": "hat", "̃": "tilde", "̄": "bar", "̅": "bar", "⃗": "vec", "̇": "dot", "¯": "bar", "→": "vec"}
BIG = {v: k for k, v in mathtex.BIG.items()}
BRACKETS = {"{": "\\{", "}": "\\}", "|": "|", "∣": "|", "❘": "|", "∥": "\\|", "‖": "\\|", "⟨": "⟨", "⟩": "⟩", "": "."}
TALL = re.compile(r"\\(frac|sum|prod|int|iint|sqrt|begin|left|overline|bigcup|bigcap|lim)\b")
HAN = re.compile(r"([一-鿿　-〿＀-￯]+)")


class DocxError(ValueError):
    pass


def _val(node, path: str, default: str | None = None):
    found = node.find(path) if node is not None else None
    if found is None:
        return default
    return found.get(M + "val", found.get(W + "val", ""))


def _literal(text: str) -> str:
    """Plain characters typed inside an equation."""
    text = "".join(c for c in text if c not in INVISIBLE).replace(" ", " ")
    out = []
    for i, part in enumerate(HAN.split(text)):
        if i % 2:
            out.append("\\text{" + part + "}")
        else:
            out.append("".join(ESCAPE.get(c, c) for c in part))
    return "".join(out)


class _Math:
    def __init__(self, notes: dict):
        self.notes = notes

    def children(self, node) -> str:
        return "" if node is None else "".join(self.one(c) for c in node)

    def arg(self, node, tag: str) -> str:
        return self.children(node.find(M + tag))

    def one(self, n) -> str:
        if not n.tag.startswith(M):
            # tracked changes and the like can wrap equation runs
            return self.children(n) if n.tag in (W + "ins", W + "smartTag", W + "sdt", W + "sdtContent") else ""
        tag = n.tag[len(M):]
        if tag == "r":
            text = "".join(t.text or "" for t in n.findall(M + "t"))
            bare = text.strip()
            if n.find(f"{M}rPr/{M}nor") is not None:        # ordinary text inside an equation: keep its spaces
                if not bare:
                    return "\\ " if text else ""
                lead = "\\ " if text[0].isspace() else ""
                return lead + _literal(bare) + ("\\ " if text[-1].isspace() else "")
            if bare in mathtex.FUNCTIONS:
                return "\\" + bare + " "
            return _literal(text)
        if tag == "f":
            num, den = self.arg(n, "num"), self.arg(n, "den")
            kind = _val(n, f"{M}fPr/{M}type", "bar")
            if kind == "lin":
                return f"{num}/{den}"
            if kind == "noBar":
                return f"\\begin{{matrix}} {num} \\\\ {den} \\end{{matrix}}"
            return f"\\frac{{{num}}}{{{den}}}"
        if tag == "sSup":
            return f"{{{self.arg(n, 'e')}}}^{{{self.arg(n, 'sup')}}}"
        if tag == "sSub":
            return f"{{{self.arg(n, 'e')}}}_{{{self.arg(n, 'sub')}}}"
        if tag == "sSubSup":
            return f"{{{self.arg(n, 'e')}}}_{{{self.arg(n, 'sub')}}}^{{{self.arg(n, 'sup')}}}"
        if tag == "sPre":
            return f"{{}}_{{{self.arg(n, 'sub')}}}^{{{self.arg(n, 'sup')}}}{{{self.arg(n, 'e')}}}"
        if tag == "rad":
            degree = self.arg(n, "deg")
            hide = _val(n, f"{M}radPr/{M}degHide", "0") in ("1", "on", "true", "")
            body = self.arg(n, "e")
            return f"\\sqrt{{{body}}}" if hide or not degree else f"\\sqrt[{degree}]{{{body}}}"
        if tag == "nary":
            sign = _val(n, f"{M}naryPr/{M}chr", "∫")
            out = "\\" + BIG[sign] if sign in BIG else _literal(sign)
            sub, sup = self.arg(n, "sub"), self.arg(n, "sup")
            if sub:
                out += f"_{{{sub}}}"
            if sup:
                out += f"^{{{sup}}}"
            return out + " " + self.arg(n, "e")
        if tag == "func":
            name = self.arg(n, "fName").strip()
            return f"{name} {self.arg(n, 'e')}"
        if tag in ("limLow", "limUpp"):
            base, lim = self.arg(n, "e").strip(), self.arg(n, "lim")
            if base.lstrip("\\") in mathtex.LIMIT_FUNCTIONS:
                base = "\\" + base.lstrip("\\")
            return f"{base}{'_' if tag == 'limLow' else '^'}{{{lim}}}"
        if tag == "d":
            return self.delimited(n)
        if tag == "eqArr":
            rows = [self.children(e) for e in n.findall(M + "e")]
            return "\\begin{aligned} " + " \\\\ ".join(rows) + " \\end{aligned}"
        if tag == "m":
            return "\\begin{matrix} " + self.matrix_rows(n) + " \\end{matrix}"
        if tag == "bar":
            body = self.arg(n, "e")
            return f"\\overline{{{body}}}" if _val(n, f"{M}barPr/{M}pos", "bot") == "top" else body
        if tag == "acc":
            mark = _val(n, f"{M}accPr/{M}chr", "̂")
            body = self.arg(n, "e")
            return f"\\{ACCENTS[mark]}{{{body}}}" if mark in ACCENTS else body
        if tag in ("box", "borderBox", "groupChr", "phant"):
            return self.arg(n, "e")
        if tag in ("oMath", "e", "num", "den", "sub", "sup", "deg", "lim", "fName", "oMathPara"):
            return self.children(n)
        if tag.endswith("Pr"):
            return ""
        self.notes["unknown"] = self.notes.get("unknown", 0) + 1
        return self.children(n)

    def matrix_rows(self, n) -> str:
        def cell(e) -> str:                                 # spaces typed at the edge of a cell are not a gap
            return re.sub(r"^(?:\\quad |\\ )+|(?:\\quad |\\ )+$", "", self.children(e))

        return " \\\\ ".join(" & ".join(cell(e) for e in row.findall(M + "e")) for row in n.findall(M + "mr"))

    def delimited(self, n) -> str:
        opening = _val(n, f"{M}dPr/{M}begChr", "(")
        closing = _val(n, f"{M}dPr/{M}endChr", ")")
        separator = _val(n, f"{M}dPr/{M}sepChr", "|")
        parts = n.findall(M + "e")
        # "{ with nothing on the right" around rows is a piecewise function
        if opening == "{" and not closing and len(parts) == 1:
            inside = [c for c in parts[0] if not c.tag.endswith("Pr")]
            if len(inside) == 1 and inside[0].tag == M + "eqArr":
                rows = [self.case_row(self.children(e)) for e in inside[0].findall(M + "e")]
                return "\\begin{cases} " + " \\\\ ".join(rows).replace("\\ ", "\\quad ") + " \\end{cases}"
            if len(inside) == 1 and inside[0].tag == M + "m":
                return "\\begin{cases} " + re.sub(r"(?<=[0-9a-z])\\ (?=[0-9a-z])", r"\\quad ", self.matrix_rows(inside[0])) + " \\end{cases}"
        if len(parts) == 1 and len(parts[0]) == 1 and parts[0][0].tag == M + "m" and opening in ("(", "[", "|"):
            env = {"(": "pmatrix", "[": "bmatrix", "|": "vmatrix"}[opening]
            return f"\\begin{{{env}}} {self.matrix_rows(parts[0][0])} \\end{{{env}}}"
        inside = [self.children(e) for e in parts]
        # Nothing tall inside: ordinary bracket characters do, and the text stays short enough to read.
        if len(inside) == 1 and opening and closing and opening in "([{" and closing in ")]}" and not TALL.search(inside[0]):
            return f"{BRACKETS.get(opening, opening)}{inside[0].strip()}{BRACKETS.get(closing, closing)}"
        if separator in ("|", "∣", "❘", "∥", "‖"):
            body = f" \\middle{BRACKETS.get(separator, separator)} ".join(inside)
        else:
            body = f" {_literal(separator)} ".join(inside)
        return f"\\left{BRACKETS.get(opening, opening)} {body} \\right{BRACKETS.get(closing, closing)}"

    @staticmethod
    def case_row(row: str) -> str:
        """Word rows are one run of text: split into value and condition."""
        if "\\& " in row:                                    # Word's alignment mark
            value, _, rest = row.partition("\\& ")
            return f"{value.strip()} & {rest.replace(chr(92) + '& ', '').strip()}"
        depth = 0
        for i, c in enumerate(row):                          # else at the first comma outside brackets
            depth += c in "([{"
            depth -= c in ")]}"
            if c in ",，" and depth == 0:
                return f"{row[:i + 1].strip()} & {row[i + 1:].strip()}"
        m = re.match(r"(.*?\S)\s{2,}(\S.*)", row)
        return f"{m.group(1)} & {m.group(2)}" if m else row.strip()


def _latex(node, notes: dict) -> str:
    latex = re.sub(r"\s+", " ", _Math(notes).one(node)).strip()
    if latex:
        notes["formulas"] = notes.get("formulas", 0) + 1
    return latex


# ---------------------------------------------------------------- document body

class _Numbering:
    """Word's automatic list numbers are not in the text, so count them ourselves."""

    def __init__(self, data: bytes | None):
        self.levels: dict[tuple, tuple] = {}
        self.count: dict[tuple, int] = {}
        if not data:
            return
        root = ET.fromstring(data)
        abstract = {a.get(W + "abstractNumId"): a for a in root.findall(W + "abstractNum")}
        for num in root.findall(W + "num"):
            a = abstract.get(_val(num, W + "abstractNumId"))
            if a is None:
                continue
            for lvl in a.findall(W + "lvl"):
                self.levels[(num.get(W + "numId"), lvl.get(W + "ilvl"))] = (
                    _val(lvl, W + "numFmt", "decimal"), _val(lvl, W + "lvlText", "%1."), int(_val(lvl, W + "start", "1") or 1))

    def prefix(self, p) -> str:
        num = p.find(f"{W}pPr/{W}numPr")
        if num is None:
            return ""
        key = (_val(num, W + "numId"), _val(num, W + "ilvl", "0"))
        if key not in self.levels:
            return ""
        fmt, text, start = self.levels[key]
        self.count[key] = self.count.get(key, start - 1) + 1
        for other in list(self.count):                       # deeper levels restart
            if other[0] == key[0] and int(other[1]) > int(key[1]):
                del self.count[other]
        if fmt == "bullet":
            return ""
        n = self.count[key]
        number = {"lowerLetter": chr(96 + min(n, 26)), "upperLetter": chr(64 + min(n, 26)),
                  "chineseCounting": "一二三四五六七八九十"[(n - 1) % 10], "chineseCountingThousand": "一二三四五六七八九十"[(n - 1) % 10]}.get(fmt, str(n))
        return re.sub(r"%\d", number, text) + " "


def _paragraph(p, notes: dict) -> str:
    out: list[str] = []

    def walk(node) -> None:
        for c in node:
            if c.tag == M + "oMathPara":
                for m in c.findall(M + "oMath"):
                    latex = _latex(m, notes)
                    if latex:
                        out.append(f"$${latex}$$")
            elif c.tag == M + "oMath":
                latex = _latex(c, notes)
                if latex:
                    out.append(f"${latex}$")
            elif c.tag == W + "t":
                out.append((c.text or "").replace("$", "＄"))
            elif c.tag == W + "tab":
                out.append("  ")
            elif c.tag in (W + "br", W + "cr"):
                if c.get(W + "type") != "page":
                    out.append("\n")
            elif c.tag == W + "sym":
                notes["symbols"] = notes.get("symbols", 0) + 1
            elif c.tag == W + "object":
                notes["objects"] = notes.get("objects", 0) + 1
            elif c.tag in (W + "drawing", W + "pict"):
                notes["pictures"] = notes.get("pictures", 0) + 1
            elif c.tag not in (W + "pPr", W + "rPr", W + "del", W + "instrText", W + "delText"):
                walk(c)

    walk(p)
    text = "".join(out).rstrip()
    # A display formula with other words on the same line has to go inline.
    if "$$" in text and not re.fullmatch(r"\$\$[^$]+\$\$", text.strip()):
        text = text.replace("$$", "$")
    return text


def _table(tbl, notes: dict, numbering: _Numbering) -> str:
    """A Word table becomes one ruled array formula."""
    rows = []
    for tr in tbl.findall(W + "tr"):
        cells = []
        for tc in tr.findall(W + "tc"):
            text = " ".join(_paragraph(p, notes) for p in tc.findall(W + "p")).strip().replace("$$", "$")
            corner = re.fullmatch(r"([A-Za-z]+)\\([A-Za-z]+)", text)
            if corner and not rows and not cells:            # "X\Y" in the first cell: the slanted header
                cells.append(f"\\diagbox{{{corner.group(1)}}}{{{corner.group(2)}}}")
                continue
            pieces = re.split(r"\$([^$]+)\$", text)        # typed cells: 1/4 is a fraction, as in math mode
            cells.append("".join(s if i % 2 else (f"\\text{{{s}}}" if HAN.search(s) else shorthand.to_latex(s))
                                 for i, s in enumerate(pieces)))
        rows.append(cells)
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    notes["tables"] = notes.get("tables", 0) + 1
    return "$$\\begin{array}{" + "c" * width + "} " + " \\\\ ".join(" & ".join(r) for r in rows) + " \\end{array}$$"


def read(data: bytes) -> tuple[str, dict]:
    """(text for the box, counts of what was read and what could not be)."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        if z.getinfo("word/document.xml").file_size > MAX_XML:
            raise DocxError("文档太大")
        body = ET.fromstring(z.read("word/document.xml")).find(W + "body")
        numbering = _Numbering(z.read("word/numbering.xml") if "word/numbering.xml" in z.namelist() else None)
    except (zipfile.BadZipFile, KeyError, ET.ParseError) as e:
        raise DocxError("打不开这个文件。请确认是 .docx（旧的 .doc 要先在 Word 里另存为 .docx）") from e
    if body is None:
        raise DocxError("文档是空的")

    notes: dict = {}
    lines: list[str] = []

    def walk(node) -> None:
        for c in node:
            if c.tag == W + "p":
                text = _paragraph(c, notes)
                prefix = numbering.prefix(c)
                lines.append(prefix + text if text else "")
            elif c.tag == W + "tbl":
                lines.append(_table(c, notes, numbering))
            elif c.tag in (W + "sdt", W + "sdtContent", W + "customXml", W + "ins"):
                walk(c)

    walk(body)
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip("\n")
    # Count formulas this program cannot draw, so the user is told before writing.
    for m in re.finditer(r"\$\$(.+?)\$\$|\$([^$]+?)\$", text):
        try:
            mathtex.Parser(m.group(1) or m.group(2)).seq()
        except (mathtex.MathError, IndexError):
            notes["failed"] = notes.get("failed", 0) + 1
    return text, notes
