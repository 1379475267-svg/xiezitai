"""Turn an outline font glyph into single-line pen strokes.

A pen plotter can only follow a centre line once, so each glyph is
1. rendered to a bitmap,
2. thinned to a 1-pixel skeleton (Zhang-Suen),
3. traced into polylines between end points and junctions,
4. cleaned up (short spurs removed, junction knots merged, lines smoothed),
5. ordered roughly the way a hand would write it.

Coordinates in the result are in a 1000 x 1000 em box, y pointing down.
Only numpy and Pillow are needed.
"""
from __future__ import annotations

import io
import math
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageDraw, ImageFont

GRID = 256          # bitmap size the glyph is rendered at
EM = 1000           # output coordinate box


# ---------------------------------------------------------------- render + thin

def render(font: ImageFont.FreeTypeFont, ch: str) -> np.ndarray:
    img = Image.new("L", (GRID, GRID), 0)
    d = ImageDraw.Draw(img)
    # Centre the glyph's ink box would distort spacing; keep the font's own metrics instead.
    d.text((GRID / 2, GRID / 2), ch, font=font, fill=255, anchor="mm")
    return (np.asarray(img) > 110)


def _neighbours(b: np.ndarray):
    p = np.pad(b, 1)
    # P2..P9 clockwise starting north, as in Zhang & Suen (1984)
    return [p[:-2, 1:-1], p[:-2, 2:], p[1:-1, 2:], p[2:, 2:], p[2:, 1:-1], p[2:, :-2], p[1:-1, :-2], p[:-2, :-2]]


def thin(b: np.ndarray) -> np.ndarray:
    b = b.copy().astype(np.uint8)
    while True:
        changed = False
        for step in (0, 1):
            n = _neighbours(b)
            cnt = sum(n)
            seq = n + [n[0]]
            trans = sum(((seq[i] == 0) & (seq[i + 1] == 1)).astype(np.uint8) for i in range(8))
            p2, p4, p6, p8 = n[0], n[2], n[4], n[6]
            if step == 0:
                c = (p2 * p4 * p6 == 0) & (p4 * p6 * p8 == 0)
            else:
                c = (p2 * p4 * p8 == 0) & (p2 * p6 * p8 == 0)
            kill = (b == 1) & (cnt >= 2) & (cnt <= 6) & (trans == 1) & c
            if kill.any():
                b[kill] = 0
                changed = True
        if not changed:
            return b.astype(bool)


# ---------------------------------------------------------------- trace graph

OFFS = [(-1, 0), (-1, 1), (0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1)]


def _on(sk, y, x):
    h, w = sk.shape
    return 0 <= y < h and 0 <= x < w and bool(sk[y, x])


def _nbrs(sk: np.ndarray, y: int, x: int):
    """m-adjacency: a diagonal neighbour counts only if no 4-neighbour already links the two pixels.
    This stops every step of a diagonal line from looking like a 3-way junction."""
    for dy, dx in OFFS:
        yy, xx = y + dy, x + dx
        if not _on(sk, yy, xx):
            continue
        if dy and dx and (_on(sk, y + dy, x) or _on(sk, y, x + dx)):
            continue
        yield yy, xx


def _prune_corners(sk: np.ndarray) -> np.ndarray:
    """Remove staircase pixels so diagonal lines don't look like junctions."""
    sk = sk.copy()
    ys, xs = np.nonzero(sk)
    for y, x in zip(ys, xs):
        n = list(_nbrs(sk, y, x))
        if len(n) != 2:
            continue
        (a, b), (c, d) = n
        if abs(a - c) == 1 and abs(b - d) == 1 and (a == y or b == x) and (c == y or d == x):
            sk[y, x] = False
    return sk


def trace(sk: np.ndarray) -> list[list[tuple[float, float]]]:
    sk = _prune_corners(sk)
    deg = {}
    ys, xs = np.nonzero(sk)
    for y, x in zip(ys, xs):
        deg[(y, x)] = sum(1 for _ in _nbrs(sk, y, x))
    nodes = {p for p, d in deg.items() if d != 2}
    seen_edges: set[frozenset] = set()
    paths = []

    def walk(start, nxt):
        path = [start, nxt]
        prev, cur = start, nxt
        while cur not in nodes:
            cand = [q for q in _nbrs(sk, *cur) if q != prev]
            if not cand:
                break
            prev, cur = cur, cand[0]
            if cur == start:
                path.append(cur)
                break
            path.append(cur)
        return path

    for n in nodes:
        for q in _nbrs(sk, *n):
            key = frozenset((n, q))
            if key in seen_edges:
                continue
            p = walk(n, q)
            for a, b in zip(p, p[1:]):
                seen_edges.add(frozenset((a, b)))
            paths.append(p)
    # closed loops with no node at all (e.g. 口 drawn perfectly round)
    visited = {pt for p in paths for pt in p}
    for pt in deg:
        if pt in visited:
            continue
        q = next(_nbrs(sk, *pt), None)
        if q is None:
            continue
        nodes.add(pt)
        p = walk(pt, q)
        nodes.discard(pt)
        visited.update(p)
        paths.append(p)
    return [[(float(x), float(y)) for y, x in p] for p in paths]


# ---------------------------------------------------------------- clean-up

def _length(p):
    return sum(math.dist(a, b) for a, b in zip(p, p[1:]))


def _rdp(pts, eps):
    if len(pts) < 3:
        return pts
    a, b = np.array(pts[0]), np.array(pts[-1])
    ab = b - a
    nrm = np.hypot(*ab)
    arr = np.array(pts[1:-1])
    if nrm == 0:
        d = np.hypot(*(arr - a).T)
    else:
        d = np.abs(ab[0] * (arr[:, 1] - a[1]) - ab[1] * (arr[:, 0] - a[0])) / nrm
    i = int(np.argmax(d))
    if d[i] > eps:
        return _rdp(pts[: i + 2], eps)[:-1] + _rdp(pts[i + 1:], eps)
    return [pts[0], pts[-1]]


def _chaikin(pts, rounds=2):
    for _ in range(rounds):
        if len(pts) < 3:
            return pts
        out = [pts[0]]
        for a, b in zip(pts, pts[1:]):
            out.append((0.75 * a[0] + 0.25 * b[0], 0.75 * a[1] + 0.25 * b[1]))
            out.append((0.25 * a[0] + 0.75 * b[0], 0.25 * a[1] + 0.75 * b[1]))
        out.append(pts[-1])
        pts = out
    return pts


def _endpoint_degree(paths):
    cnt: dict = {}
    for p in paths:
        for e in (p[0], p[-1]):
            k = (round(e[0]), round(e[1]))
            cnt[k] = cnt.get(k, 0) + 1
    return cnt


def _end_clusters(paths, snap):
    """Group path ends that touch (within `snap` px). Returns {cluster_id: [(path, at_start), ...]}."""
    ends = [(i, s, p[0] if s else p[-1]) for i, p in enumerate(paths) for s in (True, False)]
    parent = list(range(len(ends)))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for a in range(len(ends)):
        for b in range(a + 1, len(ends)):
            if math.dist(ends[a][2], ends[b][2]) <= snap:
                parent[find(a)] = find(b)
    groups: dict = {}
    for k, (i, s, _) in enumerate(ends):
        groups.setdefault(find(k), []).append((i, s))
    return groups


def _join_simple(paths, snap=2.2):
    """Where exactly two path ends meet and nothing else does, they are one line: join them."""
    while True:
        groups = _end_clusters(paths, snap)
        pair = next((g for g in groups.values() if len(g) == 2 and g[0][0] != g[1][0]), None)
        if not pair:
            return paths
        (i, si), (j, sj) = pair
        a = paths[i][::-1] if si else paths[i]
        b = paths[j] if sj else paths[j][::-1]
        paths = [p for k, p in enumerate(paths) if k not in (i, j)] + [a + b[1:]]


def cleanup(paths, stroke_w: float):
    """Join broken pieces, drop short spurs, then join paths that continue straight through a junction."""
    paths = _join_simple(paths)
    spur = stroke_w * 0.9
    for _ in range(3):
        cnt = _endpoint_degree(paths)
        keep = []
        for p in paths:
            ends = [cnt[(round(e[0]), round(e[1]))] for e in (p[0], p[-1])]
            free = sum(1 for e in ends if e == 1)
            if free == 1 and _length(p) < spur and len(paths) > 1:
                continue
            if free == 2 and _length(p) < stroke_w * 0.6:
                continue
            keep.append(p)
        if len(keep) == len(paths):
            break
        paths = _join_simple(keep)
    paths = _join_simple(paths, snap=stroke_w * 0.6)
    paths = _merge_through(paths, stroke_w)
    return paths


def _direction(p, at_start: bool, span: float):
    """Unit vector leaving the path from one end, measured over `span` pixels."""
    seq = p if at_start else p[::-1]
    a = seq[0]
    acc = 0.0
    b = seq[-1]
    for u, v in zip(seq, seq[1:]):
        acc += math.dist(u, v)
        if acc >= span:
            b = v
            break
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy) or 1.0
    return dx / n, dy / n


def _merge_through(paths, stroke_w):
    """At junctions, chain the two branches that continue most straight (a stroke crossing another)."""
    tol = stroke_w * 0.75
    changed = True
    while changed:
        changed = False
        ends = []
        for i, p in enumerate(paths):
            ends.append((i, True, p[0]))
            ends.append((i, False, p[-1]))
        best = None
        for a in range(len(ends)):
            for b in range(a + 1, len(ends)):
                i, si, pi = ends[a]
                j, sj, pj = ends[b]
                if i == j or math.dist(pi, pj) > tol:
                    continue
                di = _direction(paths[i], si, stroke_w * 1.5)
                dj = _direction(paths[j], sj, stroke_w * 1.5)
                straight = -(di[0] * dj[0] + di[1] * dj[1])  # 1 = perfectly continuing
                if straight > 0.82 and (best is None or straight > best[0]):
                    best = (straight, i, si, j, sj)
        if best:
            _, i, si, j, sj = best
            a = paths[i][::-1] if si else paths[i]           # ends at the junction
            b = paths[j] if sj else paths[j][::-1]           # starts at the junction
            merged = a + b[1:]
            paths = [p for k, p in enumerate(paths) if k not in (i, j)] + [merged]
            changed = True
    return paths


# ---------------------------------------------------------------- order like a hand

def orient(p):
    """Pick the writing direction: left-to-right for flat strokes, top-to-bottom otherwise."""
    a, b = p[0], p[-1]
    dx, dy = b[0] - a[0], b[1] - a[1]
    if abs(dx) > abs(dy) * 1.2:
        return p if dx >= 0 else p[::-1]
    return p if dy >= 0 else p[::-1]


def order(paths):
    paths = [orient(p) for p in paths]
    # Rough reading of Chinese stroke order: top before bottom, left before right.
    return sorted(paths, key=lambda p: (round(min(q[1] for q in p) / 24), min(q[0] for q in p)))


# ---------------------------------------------------------------- public API

@dataclass
class Glyph:
    ch: str
    strokes: list            # list of polylines in EM units
    advance: float           # horizontal advance in EM units


def stroke_width(bitmap: np.ndarray, sk: np.ndarray) -> float:
    ink = bitmap.sum()
    length = sk.sum()
    return float(ink / length) if length else 4.0


def glyph(font: ImageFont.FreeTypeFont, ch: str) -> Glyph:
    """Strokes in units where 1000 = the font size: x runs 0..advance, y is centred on 0 (down positive)."""
    bm = render(font, ch)
    adv_px = font.getlength(ch)
    adv = adv_px / font.size * EM
    if not bm.any():
        return Glyph(ch, [], adv)
    sk = thin(bm)
    w = stroke_width(bm, sk)
    paths = cleanup(trace(sk), w)
    paths += _lost_dots(bm, paths, w)
    s = EM / font.size
    x0 = GRID / 2 - adv_px / 2
    out = []
    for p in order(paths):
        p = _rdp(p, 1.1)
        p = _chaikin(p, 3)
        out.append([(round((x - x0) * s, 1), round((y - GRID / 2) * s, 1)) for x, y in p])
    return Glyph(ch, out, adv)


def _components(bm: np.ndarray):
    """Connected ink blobs (8-neighbour) as lists of (y, x)."""
    seen = np.zeros_like(bm, dtype=bool)
    out = []
    for y0, x0 in zip(*np.nonzero(bm)):
        if seen[y0, x0]:
            continue
        seen[y0, x0] = True
        stack, comp = [(y0, x0)], []
        while stack:
            y, x = stack.pop()
            comp.append((y, x))
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    ny, nx = y + dy, x + dx
                    if 0 <= ny < bm.shape[0] and 0 <= nx < bm.shape[1] and bm[ny, nx] and not seen[ny, nx]:
                        seen[ny, nx] = True
                        stack.append((ny, nx))
        out.append(comp)
    return out


def _lost_dots(bm: np.ndarray, paths, w: float):
    """Small blobs (the dots of ä ö ü i j ! ? and Chinese 点) thin down to nothing or get pruned as
    noise. Give every blob that ended up with no stroke a short dab so it is still written."""
    have = {(int(round(y)), int(round(x))) for p in paths for x, y in p}
    dots = []
    for comp in _components(bm):
        if len(comp) < 6 or any((y, x) in have for y, x in comp):
            continue
        ys = [c[0] for c in comp]
        xs = [c[1] for c in comp]
        cy, cx = sum(ys) / len(ys), sum(xs) / len(xs)
        r = max(1.0, min(max(xs) - min(xs), max(ys) - min(ys)) * 0.3)
        dots.append([(cx - r, cy - r * 0.4), (cx + r, cy + r * 0.4)])
    return dots


def load_font(path: str) -> ImageFont.FreeTypeFont:
    size = int(GRID * 0.82)
    font = ImageFont.truetype(path, size)
    try:
        font.getmask("一A")
        return font
    except OSError:
        # Some fonts (辰宇落雁) declare fewer hinting functions than they define, and FreeType refuses to
        # draw them. Raise the declared limit in the copy held in memory; the file itself is left as shipped.
        with open(path, "rb") as f:
            data = bytearray(f.read())
        for i in range(int.from_bytes(data[4:6], "big")):
            record = 12 + 16 * i
            if data[record:record + 4] == b"maxp":
                maxp = int.from_bytes(data[record + 8:record + 12], "big")
                data[maxp + 20:maxp + 22] = (0xFFFF).to_bytes(2, "big")
        return ImageFont.truetype(io.BytesIO(bytes(data)), size)
