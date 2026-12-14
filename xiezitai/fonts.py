"""Font library: a Chinese font plus a Latin font, picked per character.

Two kinds of font files:
- TTF/OTF outline fonts: rendered and thinned to single strokes by `skeleton.glyph`.
- SVG single-line fonts (Hershey / EMS / Relief SingleLine): already pen paths, used as-is.

Every glyph comes back in the same units as `skeleton.glyph` (1000 = font size, x 0..advance,
y down, 0 = the Chinese font's vertical centre), so `layout.lay_out` doesn't care where it came from.
Latin glyphs are scaled so capitals are CAP of the Chinese size and sit on the Chinese baseline.
"""
from __future__ import annotations

import html
import string
import threading
import json
import re
import xml.etree.ElementTree as ET
from functools import lru_cache
from pathlib import Path

from PIL import ImageFont

from . import skeleton as S

from .paths import DATA, ROOT
FONT_DIR = ROOT / "fonts"
CACHE_DIR = DATA / "glyphcache"
CACHE_VERSION = 1               # bump when skeleton.py changes how strokes come out
_cache_lock = threading.Lock()
CAP = 0.70                      # Latin capital height relative to the Chinese character size
FALLBACK_ZH = "wenkai"
# German low quotes etc. that the single-line fonts don't have: write a close look-alike instead
SUBSTITUTE = {"„": ",,", "‚": ",", "‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-", "…": "..."}


def catalog() -> dict:
    return json.loads((FONT_DIR / "fonts.json").read_text(encoding="utf-8"))


def _entry(kind: str, fid: str) -> dict:
    for e in catalog()[kind]:
        if e["id"] == fid:
            return e
    raise KeyError(f"没有这个字体：{fid}")


# Digits, ASCII punctuation, spaces and quotes belong to no language: they take the font of the text around them.
NEUTRAL = frozenset("0123456789" + string.punctuation + " 	 °±×÷‰‘’“”„‚–—…")


def script_of(ch: str) -> str:
    """Which font slot a character belongs to: ja (kana), ko (hangul), ru (cyrillic), latin, or zh (Han and CJK punctuation)."""
    o = ord(ch)
    if 0x3040 <= o <= 0x30FF or 0x31F0 <= o <= 0x31FF or 0xFF66 <= o <= 0xFF9F:
        return "ja"
    if 0xAC00 <= o <= 0xD7AF or 0x1100 <= o <= 0x11FF or 0x3130 <= o <= 0x318F:
        return "ko"
    if 0x0400 <= o <= 0x052F:
        return "ru"
    if o < 0x2E80:
        return "latin"
    return "zh"


# ---------------------------------------------------------------- outline fonts

# Number-set letters that most Chinese fonts do not carry.
DOUBLE_STRUCK = {"ℤ": "Z", "ℕ": "N", "ℝ": "R", "ℚ": "Q", "ℂ": "C", "ℙ": "P", "𝔼": "E", "𝔽": "F"}


class TTF:
    def __init__(self, path: Path):
        self.font = S.load_font(str(path))
        self.cache_file = CACHE_DIR / f"{path.stem}-v{CACHE_VERSION}.json"
        self._disk: dict[str, list] = {}
        self._dirty = False
        if self.cache_file.exists():
            try:
                self._disk = json.loads(self.cache_file.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                self._disk = {}
        asc, desc = self.font.getmetrics()
        self.baseline = (asc - desc) / 2 / self.font.size * S.EM   # baseline below the 'mm' centre
        self._notdef = self._sig("􏿽")
        box = self.font.getbbox("H")
        self.cap = (box[3] - box[1]) / self.font.size * S.EM if box else 700

    def _sig(self, ch):
        return bytes(self.font.getmask(ch)), self.font.getbbox(ch)

    @lru_cache(maxsize=None)
    def has(self, ch: str) -> bool:
        if ch.isspace():
            return True
        try:
            if self._sig(ch) != self._notdef:
                return True
        except Exception:  # noqa: BLE001
            return False
        return ch in DOUBLE_STRUCK and self.has(DOUBLE_STRUCK[ch])

    def _double_struck(self, ch: str) -> S.Glyph:
        """ℤ ℕ ℝ …: the plain letter with a second stroke, the way it is written by hand."""
        base = self.raw(DOUBLE_STRUCK[ch])
        xs = [x for st in base.strokes for x, _ in st]
        ys = [y for st in base.strokes for _, y in st]
        if not xs:
            return base
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        w, h = x1 - x0, y1 - y0
        if ch == "ℤ":                        # two bars and two diagonals, drawn outright
            strokes = [[(x0, y0), (x1, y0)], [(x0 + 0.72 * w, y0), (x0, y1)], [(x1, y0), (x0 + 0.28 * w, y1)], [(x0, y1), (x1, y1)]]
        else:
            inset, trim = (0.24, 0.1) if ch in "ℂℚ" else (0.22, 0.0)
            strokes = list(base.strokes) + [[(x0 + inset * w, y0 + trim * h), (x0 + inset * w, y1 - trim * h)]]
        return S.Glyph(ch, strokes, base.advance)

    def raw(self, ch: str) -> S.Glyph:
        """Thinning a glyph takes tens of milliseconds, so every result is kept on disk for next time."""
        if ch in DOUBLE_STRUCK and self._sig(ch) == self._notdef:
            return self._double_struck(ch)   # before the disk cache, which may hold the "missing" box
        hit = self._disk.get(ch)
        if hit is not None:
            return S.Glyph(ch, [[tuple(p) for p in st] for st in hit[1]], hit[0])
        g = S.glyph(self.font, ch)
        self._disk[ch] = [g.advance, g.strokes]
        self._dirty = True
        return g

    def flush(self) -> None:
        if not self._dirty:
            return
        with _cache_lock:
            CACHE_DIR.mkdir(exist_ok=True)
            tmp = self.cache_file.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._disk, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            tmp.replace(self.cache_file)
            self._dirty = False


# ---------------------------------------------------------------- single-line SVG fonts

_NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_CMD = re.compile(r"([MLCSQTHVZmlcsqthvz])([^MLCSQTHVZmlcsqthvz]*)")
_STEP = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2}


def _bez(p0, ctrl, end, n=8):
    out = []
    for j in range(1, n + 1):
        t = j / n
        u = 1 - t
        if len(ctrl) == 2:
            (x1, y1), (x2, y2) = ctrl
            out.append((u**3 * p0[0] + 3 * u * u * t * x1 + 3 * u * t * t * x2 + t**3 * end[0],
                        u**3 * p0[1] + 3 * u * u * t * y1 + 3 * u * t * t * y2 + t**3 * end[1]))
        else:
            (x1, y1), = ctrl
            out.append((u * u * p0[0] + 2 * u * t * x1 + t * t * end[0], u * u * p0[1] + 2 * u * t * y1 + t * t * end[1]))
    return out


def _path(d: str) -> list[list[tuple[float, float]]]:
    """SVG path -> polylines (font units, y up). M L H V C S Q T Z, absolute and relative."""
    out, cur = [], []
    x = y = sx = sy = 0.0
    lastc = lastq = None            # previous control point, for S / T reflection
    for cmd, args in _CMD.findall(d):
        v = [float(n) for n in _NUM.findall(args)]
        rel, c = cmd.islower(), cmd.upper()
        if c == "Z":
            if cur:
                cur.append((sx, sy))
            x, y = sx, sy
            lastc = lastq = None
            continue
        step = _STEP[c]
        for i in range(0, len(v) - step + 1, step):
            a = v[i:i + step]
            ox, oy = (x, y) if rel else (0.0, 0.0)
            pt = lambda k: (a[k] + ox, a[k + 1] + oy)  # noqa: E731
            nc = nq = None
            if c == "M" and i == 0:
                if len(cur) > 1:
                    out.append(cur)
                x, y = pt(0)
                sx, sy = x, y
                cur = [(x, y)]
            elif c in ("M", "L"):
                x, y = pt(0)
                cur.append((x, y))
            elif c == "H":
                x = a[0] + (x if rel else 0)
                cur.append((x, y))
            elif c == "V":
                y = a[0] + (y if rel else 0)
                cur.append((x, y))
            elif c in ("C", "S"):
                if c == "C":
                    c1, c2, end = pt(0), pt(2), pt(4)
                else:
                    c1 = (2 * x - lastc[0], 2 * y - lastc[1]) if lastc else (x, y)
                    c2, end = pt(0), pt(2)
                cur += _bez((x, y), (c1, c2), end)
                nc = c2
                x, y = end
            else:  # Q, T
                if c == "Q":
                    q, end = pt(0), pt(2)
                else:
                    q = (2 * x - lastq[0], 2 * y - lastq[1]) if lastq else (x, y)
                    end = pt(0)
                cur += _bez((x, y), (q,), end)
                nq = q
                x, y = end
            lastc, lastq = nc, nq
    if len(cur) > 1:
        out.append(cur)
    return out


class SVGFont:
    def __init__(self, path: Path):
        text = path.read_text(encoding="utf-8")
        root = ET.fromstring(text)
        ns = {"s": "http://www.w3.org/2000/svg"}
        font = root.find(".//s:font", ns)
        face = root.find(".//s:font-face", ns)
        self.upm = float(face.get("units-per-em", 1000))
        self.cap = float(face.get("cap-height") or 0.7 * self.upm) / self.upm * S.EM
        self.default_adv = float(font.get("horiz-adv-x", self.upm / 2))
        self.glyphs: dict[str, tuple[float, str]] = {}
        for g in font.findall("s:glyph", ns):
            u = g.get("unicode")
            if u is None:
                continue
            u = html.unescape(u)
            if len(u) == 1:
                self.glyphs[u] = (float(g.get("horiz-adv-x", self.default_adv)), g.get("d", ""))
        self.baseline = 0.0
        if "H" in self.glyphs:
            ys = [py for p in _path(self.glyphs["H"][1]) for _, py in p]
            if ys:
                self.cap = (max(ys) - min(0.0, min(ys))) / self.upm * S.EM

    def has(self, ch: str) -> bool:
        return ch in self.glyphs or ch.isspace() or all(c in self.glyphs for c in SUBSTITUTE.get(ch, "\0"))

    @lru_cache(maxsize=None)
    def raw(self, ch: str) -> S.Glyph:
        """Font units → EM units, y flipped to point down, baseline at 0."""
        k = S.EM / self.upm
        if ch in self.glyphs:
            parts = [ch]
        elif ch in SUBSTITUTE:
            parts = list(SUBSTITUTE[ch])
        else:
            return S.Glyph(ch, [], self.default_adv * k)
        strokes, x0 = [], 0.0
        for c in parts:
            adv, d = self.glyphs.get(c, (self.default_adv, ""))
            for p in _path(d):
                strokes.append([(round((x + x0) * k, 1), round(-y * k, 1)) for x, y in p])
            x0 += adv
        return S.Glyph(ch, strokes, x0 * k)


@lru_cache(maxsize=None)
def _load(kind: str, fid: str):
    e = _entry(kind, fid)
    path = FONT_DIR / e["file"]
    f = SVGFont(path) if path.suffix.lower() == ".svg" else TTF(path)
    f.scale = float(e.get("scale", 1.0))
    return f


# ---------------------------------------------------------------- the fonts used for a job

DE_WORDS = set("der die das und ist nicht ein eine mit auf für von zu den dem des im ich du er sie es wir ihr wird sind war haben auch aber oder wie wenn dass nach bei aus noch nur sehr schon über unter".split())
EN_WORDS = set("the and is are of to in that it for with as on was be this have not you but at by from or an they his her we will can all".split())


def is_german(para: str, doc_german: bool = False) -> bool:
    """Paragraph-level guess: umlauts / ß, or clearly more German than English common words.
    A short line with no clue of its own (a greeting, a heading) follows the language of the whole text."""
    if re.search("[äöüßÄÖÜ]", para):
        return True
    words = re.findall(r"[a-zäöüß]+", para.lower())
    de, en = sum(w in DE_WORDS for w in words), sum(w in EN_WORDS for w in words)
    if de >= 2 and de > en:
        return True
    return doc_german and en < 2


class FontSet:
    """`.get(ch, paragraph)` returns the glyph from the font chosen for that character's script.
    - Latin letters use the English or the German font, decided per paragraph by `is_german`.
    - Han characters follow the Chinese font, except inside a paragraph that contains kana: that is Japanese,
      so its kanji and CJK punctuation use the Japanese font."""

    def __init__(self, zh: str = FALLBACK_ZH, en: str = "same", de: str = "same", ja: str = "kleeone",
                 ko: str = "nanumpen", ru: str = "same"):
        self.zh = _load("zh", zh)
        self.fallback = _load("zh", FALLBACK_ZH)
        self.en = None if en == "same" else _load("latin", en)
        self.de = None if de == "same" else _load("latin", de)
        self.ja = _load("ja", ja)
        self.ko = _load("ko", ko)
        self.ru = None if ru == "same" else _load("ru", ru)
        self.ru_default = _load("ru", next(e["id"] for e in catalog()["ru"] if e["id"] != "same"))
        self.cache: dict[tuple, S.Glyph] = {}
        self.missing: set[str] = set()
        self._para = None
        self.doc_de = False          # the text as a whole is German: short ambiguous lines follow it
        self._flags = (False, False, False)
        self.on_new = None           # called once per newly computed glyph (progress bar)

    def _fit(self, g: S.Glyph, src, latin: bool) -> S.Glyph:
        """Rescale a glyph from `src` so it sits on the Chinese font's baseline.
        Latin / Cyrillic glyphs are scaled so capitals are CAP of the character size; wide scripts keep their size."""
        s = CAP * S.EM / src.cap * getattr(src, "scale", 1.0) if latin and src.cap else 1.0
        b_src, dy = src.baseline, self.zh.baseline
        strokes = [[(round(x * s, 1), round((y - b_src) * s + dy, 1)) for x, y in st] for st in g.strokes]
        return S.Glyph(g.ch, strokes, g.advance * s)

    def set_doc(self, text: str) -> None:
        de = is_german(text)
        if de != self.doc_de:
            self.doc_de, self._para = de, None

    def _flags_of(self, para: str) -> tuple[bool, bool, bool]:
        """(paragraph is Japanese, paragraph is German, paragraph has CJK text), computed once per paragraph."""
        if para is not self._para:
            self._para = para
            scripts = {script_of(c) for c in para if c not in NEUTRAL}
            self._flags = ("ja" in scripts, is_german(para, self.doc_de), bool(scripts & {"zh", "ja", "ko"}))
        return self._flags

    @staticmethod
    def _context(para: str, i: int) -> str:
        """Script of the nearest real letter to the left of position i, else to the right, else ''."""
        for rng in (range(i - 1, -1, -1), range(i + 1, len(para))):
            for k in rng:
                if para[k] not in NEUTRAL:
                    return script_of(para[k])
        return ""

    def _pick(self, ch: str, jp: bool, de: bool, sc: str):
        """(font, scale as latin?) for this character treated as script `sc`, or None when nothing has it."""
        if sc == "zh" and jp and self.ja.has(ch):
            return self.ja, False
        if sc == "ja":
            return (self.ja, False) if self.ja.has(ch) else None
        if sc == "ko":
            return (self.ko, False) if self.ko.has(ch) else None
        if sc == "ru":
            for f in (self.ru or self.en, self.ru_default):
                if f is not None and f.has(ch):
                    return f, True
            return None
        if sc == "latin":
            f = self.de if de else self.en
            if f is not None and f.has(ch):
                return f, True
            return (self.zh, False) if self.zh.has(ch) else None
        return (self.zh, False) if self.zh.has(ch) else None

    def get(self, ch: str, para: str = "", i: int | None = None) -> S.Glyph:
        # Full-width, non-breaking and other odd spaces are just gaps; some fonts would draw a "missing" box.
        if ch != " " and ch.isspace():
            return S.Glyph(ch, [], 1000 if ch == "　" else 500)
        jp, de, cjk = self._flags_of(para) if para else (False, False, False)
        sc = script_of(ch)
        if ch in NEUTRAL and sc == "latin":
            # a digit inside Chinese text is written in the Chinese font, inside English text in the English font
            sc = (self._context(para, i) if para and i is not None else "") or ("zh" if cjk else "latin")
        key = (ch, jp, de, sc)
        if key in self.cache:
            return self.cache[key]
        if self.on_new:
            self.on_new()
        pick = self._pick(ch, jp, de, sc)
        if pick is None and sc != "latin" and ch in NEUTRAL:
            pick = self._pick(ch, jp, de, "latin")
        if pick is not None:
            f, as_latin = pick
            g = f.raw(ch) if f is self.zh else self._fit(f.raw(ch), f, latin=as_latin)
        elif self.fallback.has(ch):
            self.missing.add(ch)
            g = self._fit(self.fallback.raw(ch), self.fallback, latin=False)
        else:
            self.missing.add(ch)
            g = self.zh.raw(ch)
        self.cache[key] = g
        return g

    def flush(self) -> None:
        """Write newly thinned glyphs to the disk cache."""
        for f in {id(f): f for f in (self.zh, self.fallback, self.en, self.de, self.ja, self.ko, self.ru, self.ru_default) if f is not None}.values():
            if hasattr(f, "flush"):
                f.flush()
