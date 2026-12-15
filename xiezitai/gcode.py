"""Turn placed strokes (mm on the paper) into G-code for a GRBL pen writer.

Things we can't know until the machine is on the bench (pen servo vs Z axis, where the
origin is, which way the axes run) are all settings in `Machine`, so the bench test only
changes numbers here, not code. Defaults follow what the commercial software ships with
for a GRBL machine (servo pen, 115200 baud, 0.2 s pen settle time).
"""
from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class Machine:
    pen: str = "servo"            # "servo" (M3 S..) or "z" (Z axis stepper)
    servo_up: int = 50            # S value with the pen lifted
    servo_down: int = 0           # S value with the pen on the paper
    z_up: float = 0.0             # mm
    z_down: float = 3.0           # mm
    z_feed: float = 3000.0        # mm/min for Z moves
    draw_feed: float = 2500.0     # mm/min while writing
    travel_feed: float = 6000.0   # mm/min with the pen up (used as G1 so speed stays controlled)
    press: float = 0.5            # mm pushed past the touch height found by 笔高定位
    accel_xy: float = 3000.0      # mm/s², mirrors GRBL $120/$121 (only used for the time estimate)
    accel_z: float = 5000.0       # mm/s², GRBL $122
    lift: float = 1.0             # mm the pen rises above the touch height between strokes
    lift_follow: float = 0.0      # extra lift per mm of press: a pen pushed deep springs back slowly, so lift it higher too
    nib: float = 0.0              # 笔锋 0 = even pressure (looks printed) .. 1 = pressed start, lighter tail .. 1.5 = strong
    pen_down_delay: float = 0.15  # s to let the pen settle after touching down
    pen_up_delay: float = 0.10    # s to let the pen clear the paper
    join_gap: float = 0.3         # mm: next stroke starting this close is drawn without lifting
    min_step: float = 0.06        # mm: drop points closer than this (must stay small, or curves turn into polygons)
    tolerance: float = 0.012      # mm: how far the written polyline may stray from the smooth stroke
    # where the paper's top-left corner is in machine coordinates, and axis directions
    offset_x: float = 0.0
    offset_y: float = 0.0
    flip_x: bool = False
    flip_y: bool = True           # most GRBL machines have +Y pointing away from you (up the page)
    swap_xy: bool = False
    set_zero_at_start: bool = True  # treat wherever the pen is (pen up) as the paper's top-left corner
    travel_x: float = 220.0       # mm the carriage can reach left-right
    travel_y: float = 300.0       # mm front-back
    start_gcode: list[str] = field(default_factory=list)
    end_gcode: list[str] = field(default_factory=list)

    @classmethod
    def load(cls, path: str | Path) -> "Machine":
        return cls(**json.loads(Path(path).read_text(encoding="utf-8")))

    def save(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8")

    # ---- pen heights. Everything is relative to the touch height found by 笔高定位 (z_down - press).
    @property
    def touch(self) -> float:
        return self.z_down - self.press

    def up_for(self, press: float, lift: float, touch: float | None = None) -> float:
        t = self.touch if touch is None else touch
        return round(max(0.0, t - lift - self.lift_follow * press), 2)   # Z0 is the top: the pen can't go higher

    def set_heights(self, touch: float) -> None:
        """Recompute 落笔 Z / 抬笔 Z from the touch height and 力度 / 抬笔 / 跟随."""
        self.z_down = round(touch + self.press, 2)
        self.z_up = self.up_for(self.press, self.lift, touch)

    # paper mm -> machine mm
    def xy(self, x: float, y: float) -> tuple[float, float]:
        if self.swap_xy:
            x, y = y, x
        return (self.offset_x + (-x if self.flip_x else x), self.offset_y + (-y if self.flip_y else y))


def _simplify(pts, eps):
    """Ramer-Douglas-Peucker in mm: drop points that don't change the line by more than eps."""
    if len(pts) < 3:
        return list(pts)
    (ax, ay), (bx, by) = pts[0], pts[-1]
    dx, dy = bx - ax, by - ay
    n = math.hypot(dx, dy)
    best, idx = -1.0, 0
    for i in range(1, len(pts) - 1):
        px, py = pts[i]
        dist = abs(dx * (py - ay) - dy * (px - ax)) / n if n else math.hypot(px - ax, py - ay)
        if dist > best:
            best, idx = dist, i
    if best > eps:
        return _simplify(pts[: idx + 1], eps)[:-1] + _simplify(pts[idx:], eps)
    return [pts[0], pts[-1]]


def _thin(pts, min_step, tol=0.012):
    pts = _simplify(list(pts), tol)
    out = [pts[0]]
    for p in pts[1:-1]:
        if math.dist(p, out[-1]) >= min_step:
            out.append(p)
    if len(pts) > 1:
        out.append(pts[-1])
    return out


def _mt(dist: float, feed: float, accel: float) -> float:
    """Seconds for a start-stop move with trapezoidal acceleration (accel in mm/s², GRBL $120..)."""
    v = feed / 60
    if dist <= 0:
        return 0.0
    if dist < v * v / accel:
        return 2 * math.sqrt(dist / accel)
    return dist / v + v / accel


def _fmt(v: float) -> str:
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


@dataclass
class Stats:
    strokes: int = 0
    lifts: int = 0
    draw_mm: float = 0.0
    travel_mm: float = 0.0
    seconds: float = 0.0

    def text(self) -> str:
        m, s = divmod(int(self.seconds), 60)
        return (f"{self.strokes} 笔，抬笔 {self.lifts} 次，书写 {self.draw_mm / 1000:.1f} 米，"
                f"空走 {self.travel_mm / 1000:.1f} 米，预计 {m} 分 {s} 秒")


def _rand(i: int) -> float:
    """Repeatable -1..1 per stroke, so the same page always gets the same pressure."""
    x = (i * 2654435761 + 12345) & 0xFFFFFFFF
    x ^= x >> 15
    x = (x * 2246822519) & 0xFFFFFFFF
    x ^= x >> 13
    return (x / 0xFFFFFFFF) * 2 - 1


def _ease(t: float) -> float:
    return t * t * (3 - 2 * t)


def nib_profile(pts, press: float, nib: float, idx: int = 0):
    """How deep the pen is pushed along one pen-down run, the way a hand writes: press in a little harder
    where the stroke starts (顿笔), settle to the normal pressure, then ease off towards the end (收笔 / 出锋).
    Returns [(x, y, depth_mm, feed_factor)], with extra points where the pressure changes.
    nib = 0 gives the plain constant pressure, same points."""
    if nib <= 0 or len(pts) < 2:
        return [(x, y, press, 1.0) for x, y in pts]
    seg = [math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    L = sum(seg)
    base = press * (1 + 0.07 * nib * _rand(idx))          # no two strokes exactly alike
    top = base * (1 + 0.22 * nib)                          # start: pressed in
    low = max(0.15, base * (1 - 0.5 * min(nib, 1.4)))      # end: lighter, but still on the paper
    e = min(1.0, 0.25 * L)                                 # entry length
    x_len = min(2.2, 0.4 * L) if L >= 1.2 else 0.0         # exit length; dots and tiny marks just get the press

    def depth(s):
        if s < e:
            return top + (base - top) * _ease(s / e)
        if x_len and s > L - x_len:
            return base + (low - base) * _ease((s - (L - x_len)) / x_len)
        return base

    def feed(s):
        if s < e:
            return 1 - 0.3 * min(nib, 1.5) * (1 - s / e)   # slower into the stroke: more ink where it starts
        return 1.0

    # where the pressure changes, place points every 0.4 mm so the change is smooth
    marks = []
    k = 1
    while k * 0.4 < e:
        marks.append(k * 0.4); k += 1
    marks.append(e)
    if x_len:
        a = L - x_len
        marks.append(a)
        k = 1
        while a + k * 0.4 < L:
            marks.append(a + k * 0.4); k += 1
    marks = sorted(m for m in marks if 0 < m < L)
    out = [(pts[0][0], pts[0][1], depth(0), feed(0))]
    s0, mi = 0.0, 0
    for i, d in enumerate(seg):
        (ax, ay), (bx, by) = pts[i], pts[i + 1]
        while mi < len(marks) and marks[mi] < s0 + d - 1e-6:
            t = (marks[mi] - s0) / d if d else 0
            if marks[mi] > s0 + 1e-6:
                out.append((ax + (bx - ax) * t, ay + (by - ay) * t, depth(marks[mi]), feed(marks[mi])))
            mi += 1
        s0 += d
        out.append((bx, by, depth(s0), feed(s0)))
    return out


def to_gcode(strokes: list[list[tuple[float, float]]], m: Machine, title: str = "",
             heights: list | None = None) -> tuple[str, Stats]:
    """strokes: polylines in paper mm, already in writing order.
    heights: optional (press, lift) per stroke, overriding the machine's (the 力度试写页 uses this)."""
    out: list[str] = []
    st = Stats()
    touch = m.touch
    zpen = m.pen == "z"
    cur_up = m.z_up

    def pen_up(z_up: float, z_from: float):
        if m.pen == "servo":
            out.append(f"M3 S{m.servo_up}")
        else:
            out.append(f"G1 Z{_fmt(z_up)} F{_fmt(m.z_feed)}")
        if m.pen_up_delay > 0:
            out.append(f"G4 P{_fmt(m.pen_up_delay)}")
        st.seconds += m.pen_up_delay + _mt(abs(z_from - z_up), m.z_feed, m.accel_z)

    def pen_down(z: float, z_up: float):
        if m.pen == "servo":
            out.append(f"M3 S{m.servo_down}")
        else:
            out.append(f"G1 Z{_fmt(z)} F{_fmt(m.z_feed)}")
        if m.pen_down_delay > 0:
            out.append(f"G4 P{_fmt(m.pen_down_delay)}")
        st.seconds += m.pen_down_delay + _mt(abs(z - z_up), m.z_feed, m.accel_z)

    out.append(f"; 写字台 G-code{(' · ' + title) if title else ''}")
    out.append("G21 ; millimetres")
    out.append("G90 ; absolute positions")
    out.extend(m.start_gcode)
    pen_up(m.z_up, m.z_down)            # lift first: the pen may still be resting on the paper
    if m.set_zero_at_start:
        # only X/Y: Z keeps the zero set at connect, so the touch height found by 笔高定位 stays valid
        out.append("G10 L20 P1 X0 Y0 ; here = top-left corner of the writing frame")

    # 1. group strokes into pen-down runs: a stroke that starts right where the last one ended is drawn without lifting
    runs: list[dict] = []
    pos = (0.0, 0.0)
    for n, raw in enumerate(strokes):
        pts = _thin(raw, m.min_step, m.tolerance)
        if len(pts) < 2:
            if len(pts) == 1:          # a dot: touch down briefly
                pts = [pts[0], (pts[0][0] + 0.15, pts[0][1] + 0.15)]
            else:
                continue
        st.strokes += 1
        hp = heights[n] if heights else None
        press, lift = hp if hp else (m.press, m.lift)
        if runs and math.dist(pos, pts[0]) <= m.join_gap and runs[-1]["h"] == (press, lift):
            runs[-1]["pts"] += pts[1:]
        else:
            runs.append({"pts": list(pts), "h": (press, lift), "gap": math.dist(pos, pts[0]), "i": n})
        pos = pts[-1]

    # 2. write them
    pos = (0.0, 0.0)
    last_z = m.z_up
    for k, r in enumerate(runs):
        press, lift = r["h"]
        z_up = m.up_for(press, lift, touch) if r["h"] != (m.press, m.lift) else m.z_up
        prof = nib_profile(r["pts"], press, m.nib, r["i"]) if zpen else [(x, y, press, 1.0) for x, y in r["pts"]]
        if k:
            pen_up(cur_up, last_z)
            st.lifts += 1
        x, y = m.xy(*r["pts"][0])
        out.append(f"G1 X{_fmt(x)} Y{_fmt(y)} F{_fmt(m.travel_feed)}")
        st.travel_mm += r["gap"]
        st.seconds += _mt(r["gap"], m.travel_feed, m.accel_xy)
        z0 = round(touch + prof[0][2], 2)
        pen_down(z0 if prof[0][2] != m.press or r["h"] != (m.press, m.lift) else m.z_down, z_up)
        cur_up = z_up
        out.append(f"G1 F{_fmt(m.draw_feed)}")
        zprev, fprev = z0, 1.0
        prev = prof[0][:2]
        for px, py, dep, ff in prof[1:]:
            x, y = m.xy(px, py)
            line = f"X{_fmt(x)}Y{_fmt(y)}"     # G1 and F are modal: short lines fit more moves in GRBL's buffer
            z = round(touch + dep, 2)
            if z != zprev:
                line += f"Z{_fmt(z)}"
                zprev = z
            ff = round(ff, 1)
            if ff != fprev:
                line += f"F{_fmt(m.draw_feed * ff)}"
                fprev = ff
            out.append(line)
            d = math.dist(prev, (px, py))
            st.draw_mm += d
            st.seconds += _mt(d, m.draw_feed * ff, m.accel_xy) * 0.5   # segments blend, so about half a full stop each
            prev = (px, py)
        last_z = zprev
        pos = r["pts"][-1]
    if runs:
        pen_up(cur_up, last_z)
    x, y = m.xy(0, 0)
    out.append(f"G1 X{_fmt(x)} Y{_fmt(y)} F{_fmt(m.travel_feed)} ; back to the paper corner")
    st.travel_mm += math.dist(pos, (0, 0))
    st.seconds += _mt(math.dist(pos, (0, 0)), m.travel_feed, m.accel_xy)
    out.extend(m.end_gcode)
    # No M5 here on purpose: on some pen firmwares M5 drives the servo to S0, which may be "pen down".
    return "\n".join(out) + "\n", st


def order_strokes(placed_chars) -> list[list[tuple[float, float]]]:
    """Characters stay in reading order; inside a character, always go to the nearest unwritten stroke
    next, so the pen spends less time in the air. Stroke direction is kept as traced."""
    out: list = []
    pos = None
    for ch in placed_chars:
        left = [s for s in ch.strokes if s]
        while left:
            if pos is None:
                nxt = left[0]
            else:
                nxt = min(left, key=lambda s: math.dist(pos, s[0]))
            left.remove(nxt)
            out.append(nxt)
            pos = nxt[-1]
    return out
