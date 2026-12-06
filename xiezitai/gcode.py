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


def to_gcode(strokes: list[list[tuple[float, float]]], m: Machine, title: str = "") -> tuple[str, Stats]:
    """strokes: polylines in paper mm, already in writing order."""
    out: list[str] = []
    st = Stats()

    def pen_up():
        if m.pen == "servo":
            out.append(f"M3 S{m.servo_up}")
        else:
            out.append(f"G1 Z{_fmt(m.z_up)} F{_fmt(m.z_feed)}")
        if m.pen_up_delay > 0:
            out.append(f"G4 P{_fmt(m.pen_up_delay)}")
        st.seconds += m.pen_up_delay + _mt(abs(m.z_down - m.z_up), m.z_feed, m.accel_z)

    def pen_down():
        if m.pen == "servo":
            out.append(f"M3 S{m.servo_down}")
        else:
            out.append(f"G1 Z{_fmt(m.z_down)} F{_fmt(m.z_feed)}")
        if m.pen_down_delay > 0:
            out.append(f"G4 P{_fmt(m.pen_down_delay)}")
        st.seconds += m.pen_down_delay + _mt(abs(m.z_down - m.z_up), m.z_feed, m.accel_z)

    out.append(f"; 写字台 G-code{(' · ' + title) if title else ''}")
    out.append("G21 ; millimetres")
    out.append("G90 ; absolute positions")
    out.extend(m.start_gcode)
    pen_up()                            # lift first: the pen may still be resting on the paper
    if m.set_zero_at_start:
        # only X/Y: Z keeps the zero set at connect, so the touch height found by 笔高定位 stays valid
        out.append("G10 L20 P1 X0 Y0 ; here = top-left corner of the writing frame")

    pos = (0.0, 0.0)  # paper coords of the pen, assume we start at the paper origin
    down = False
    for raw in strokes:
        pts = _thin(raw, m.min_step, m.tolerance)
        if len(pts) < 2:
            if len(pts) == 1:          # a dot: touch down briefly
                pts = [pts[0], (pts[0][0] + 0.15, pts[0][1] + 0.15)]
            else:
                continue
        st.strokes += 1
        gap = math.dist(pos, pts[0])
        if down and gap <= m.join_gap:
            pass                        # continue the line without lifting
        else:
            if down:
                pen_up()
                st.lifts += 1
            x, y = m.xy(*pts[0])
            out.append(f"G1 X{_fmt(x)} Y{_fmt(y)} F{_fmt(m.travel_feed)}")
            st.travel_mm += gap
            st.seconds += _mt(gap, m.travel_feed, m.accel_xy)
            pen_down()
            down = True
            out.append(f"G1 F{_fmt(m.draw_feed)}")
        prev = pts[0]
        for p in pts[1:]:
            x, y = m.xy(*p)
            out.append(f"X{_fmt(x)}Y{_fmt(y)}")   # G1 and F are modal: short lines fit more moves in GRBL's buffer
            d = math.dist(prev, p)
            st.draw_mm += d
            st.seconds += _mt(d, m.draw_feed, m.accel_xy) * 0.5   # segments blend, so about half a full stop each
            prev = p
        pos = pts[-1]
    if down:
        pen_up()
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
