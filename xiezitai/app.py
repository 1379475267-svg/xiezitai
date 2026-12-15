"""写字台 local app: open http://127.0.0.1:8790 after `python run.py`.

Only listens on this computer. Everything the page does goes through these endpoints:
preview (no machine needed), connect, jog, pen test, write / pause / resume / stop.
"""
from __future__ import annotations

import json
import re
import math
import time
from dataclasses import asdict
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import docx_import
from .gcode import Machine, nib_profile, order_strokes, to_gcode
from .fonts import FontSet, catalog
from .layout import Hand, Page, lay_out
from .fleet import WriterProxy, fleet
from .machine_io import ports

from .paths import DATA, ROOT
PRESETS_FILE = DATA / "presets.json"
FONT = ROOT / "fonts" / "LXGWWenKai-Regular.ttf"

async def pick_machine(request: Request) -> None:
    """Which machine is this request for? The page sends it in X-Machine (or ?m=)."""
    fleet.select(request.headers.get("x-machine") or request.query_params.get("m") or "")


app = FastAPI(title="写字台", dependencies=[Depends(pick_machine)])
app.mount("/static", StaticFiles(directory=ROOT / "web"), name="static")
_fontsets: dict[tuple, FontSet] = {}


def fontset(zh: str, en: str, de: str, ja: str, ko: str, ru: str) -> FontSet:
    key = (zh, en, de, ja, ko, ru)
    if key not in _fontsets:
        try:
            _fontsets[key] = FontSet(zh, en, de, ja, ko, ru)
        except KeyError as e:
            raise HTTPException(400, str(e))
    return _fontsets[key]
writer = WriterProxy()

DEFAULT_PRESETS = [
    {"name": "A4 横线纸", "width": 210, "height": 297, "left": 20, "right": 15, "top": 25, "bottom": 15, "pitch": 8, "size": 6},
    {"name": "B5 横线本", "width": 176, "height": 250, "left": 15, "right": 12, "top": 22, "bottom": 12, "pitch": 8, "size": 6},
]


def machine_file():
    return fleet.current().file


def machine() -> Machine:
    return Machine.load(machine_file())


def presets() -> list[dict]:
    if PRESETS_FILE.exists():
        return json.loads(PRESETS_FILE.read_text(encoding="utf-8"))
    return DEFAULT_PRESETS


# ---------------------------------------------------------------- models

class Job(BaseModel):
    text: str = Field(max_length=200000)     # a whole term's homework imported from Word runs past 20k
    width: float = Field(gt=20)
    height: float = Field(gt=20)
    left: float = Field(ge=0)
    right: float = Field(ge=0)
    top: float = Field(ge=0)
    bottom: float = Field(ge=0)
    pitch: float = Field(gt=2, le=40)
    size: float = Field(gt=1.5, le=30)
    indent: int = Field(default=2, ge=0, le=8)
    gap: float = Field(default=0.0, ge=-3, le=20)   # extra gap between characters, mm
    hand: float = Field(default=1.0, ge=0, le=2.5)   # 0 = perfectly regular, 1 = default, 2 = very loose
    mess: float = Field(default=1.0, ge=0, le=4)      # how loosely the characters sit in a line (height, size, tilt, gaps)
    mode: str = "text"      # "math": homework shorthand without $ (see shorthand.py)
    seed: int = 1
    page: int = Field(default=1, ge=1)
    req: str = Field(default="", max_length=40)   # preview request id, lets the page ask how far along it is
    font_zh: str = "wenkai"
    font_en: str = "same"
    font_de: str = "same"
    font_ja: str = "kleeone"
    font_ko: str = "nanumpen"
    font_ru: str = "same"


_progress: dict[str, dict] = {}


def job_fonts(job: Job):
    return job.font_zh, job.font_en, job.font_de, job.font_ja, job.font_ko, job.font_ru


def build(job: Job):
    m = machine()
    if job.width > m.travel_x or job.height > m.travel_y:
        raise HTTPException(400, f"纸张 {job.width:g}×{job.height:g} 毫米超出了机器行程 {m.travel_x:g}×{m.travel_y:g} 毫米")
    page = Page(width=job.width, height=job.height, left=job.left, right=job.right, top=job.top,
                bottom=job.bottom, line_pitch=max(job.pitch, job.size * 1.2), size=job.size, indent=job.indent, gap=job.gap)   # lines never overlap
    base = Hand()
    k = job.hand
    # "Messy" arrangement only moves characters up and down, tilts them a little and makes some smaller:
    # every character stays inside its own column, so nothing drifts sideways into its neighbour.
    over = max(0.0, job.mess - 1)
    # 笔迹 (hand) shapes each stroke; 排列 (mess) alone decides how far characters stray from a tidy line.
    m_ = job.mess
    side = min(m_, 1.0)       # sideways looseness stops at the default so characters never leave their column
    hand = Hand(size=base.size * side, spacing=base.spacing * side, rotate=min(base.rotate * m_, 6.0), xscale=base.xscale * k,
                baseline=base.baseline * (m_ if m_ <= 1 else 1 + 2 * over),
                drift=base.drift * m_, line_start=base.line_start * side, shrink=min(0.25, 0.08 * over),
                slant=base.slant * min(k, 1.5), wobble=base.wobble * k, seed=job.seed)
    fs = fontset(*job_fonts(job))
    prog = None
    if job.req:
        done_chars = {k[0] for k in fs.cache}
        need = len({c for c in job.text if not c.isspace() and c not in done_chars})
        prog = {"done": 0, "total": max(need, 1), "chars": need}
        _progress[job.req] = prog
        for k in list(_progress)[:-20]:          # keep the table small
            _progress.pop(k, None)
        fs.on_new = lambda: prog.update(done=min(prog["done"] + 1, prog["total"]))
    try:
        pages = lay_out(job.text, fs, page, hand, math_mode=job.mode == "math")
    finally:
        fs.on_new = None
        if prog:
            prog["done"] = prog["total"]
        fs.flush()
    return m, page, pages


def pen_origin(page: Page) -> tuple[float, float]:
    """Where the pen sits before a job: the top-left corner of the dashed writing frame in the preview."""
    return page.left, page.top - page.size * 0.6


def from_origin(strokes, page: Page):
    """Paper coordinates -> coordinates relative to the pen's starting corner (what the machine gets)."""
    ox, oy = pen_origin(page)
    return [[(x - ox, y - oy) for x, y in st] for st in strokes]


def ink_lines(stroke, m: Machine | None, idx: int, mark: str = "", ref: float | None = None) -> list[str]:
    """A stroke as SVG polylines. With 笔锋 on, the line gets thicker where the pen is pushed harder,
    using the same pressure curve the G-code gets."""
    pts = lambda seq: " ".join(f"{x:.2f},{y:.2f}" for x, y in seq)
    if not m or (m.nib <= 0 and not ref) or m.pen != "z" or m.press <= 0:
        return [f'<polyline{mark} points="{pts(stroke)}"/>']
    prof = nib_profile(stroke, m.press, m.nib, idx)
    out, run, cur = [], [], None
    for x, y, dep, _ in prof:
        w = round(0.42 * (0.55 + 0.45 * max(0.3, min(1.8, dep / (ref or m.press)))), 2)
        w = round(w / 0.03) * 0.03
        if cur is not None and abs(w - cur) > 1e-6 and len(run) > 1:
            out.append(f'<polyline{mark} style="stroke-width:{cur:.2f}" points="{pts(run)}"/>')
            run = [run[-1]]
        cur = w
        run.append((x, y))
    if len(run) > 1:
        out.append(f'<polyline{mark} style="stroke-width:{cur:.2f}" points="{pts(run)}"/>')
    return out


def svg_page(page: Page, chars, m: Machine | None = None) -> str:
    W, H = page.width, page.height
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W:g} {H:g}" class="paper">',
           f'<rect width="{W:g}" height="{H:g}" class="sheet"/>']
    y = page.top + page.size * 0.62
    while y < H - 1:
        out.append(f'<line x1="0" x2="{W:g}" y1="{y:.2f}" y2="{y:.2f}" class="rule"/>')
        y += page.line_pitch
    out.append(f'<rect x="{page.left:g}" y="{page.top - page.size * 0.6:.2f}" width="{W - page.left - page.right:g}" '
               f'height="{H - page.top - page.bottom + page.size * 0.6:.2f}" class="margin"/>')
    out.append('<g class="ink">')
    n = 0
    for ch in chars:
        mark = ' class="bad"' if ch.bad else ""
        for st in ch.strokes:
            if len(st) > 1:
                out.extend(ink_lines(st, m, n, mark))
                n += 1
    out.append("</g>")
    # Invisible click targets: one per row, then one per character on top, so the preview can be edited in place.
    out.append('<g class="hits">')
    top = page.size * 0.5
    for ch in chars:
        if ch.row_w:
            out.append(f'<rect class="hit row" x="{ch.x:.2f}" y="{ch.y - top:.2f}" width="{ch.row_w:.2f}" height="{page.line_pitch:g}" data-p="{ch.par}" data-s="{ch.src}"/>')
    for ch in chars:
        if ch.ch and ch.src >= 0:
            out.append(f'<rect class="hit" x="{ch.x:.2f}" y="{ch.y - top:.2f}" width="{ch.w:.2f}" height="{page.line_pitch:g}" data-p="{ch.par}" data-s="{ch.src}"/>')
    out.append("</g>")
    out.append(f'<circle cx="{pen_origin(page)[0]:.2f}" cy="{pen_origin(page)[1]:.2f}" r="2.2" class="origin"/>')
    out.append("</svg>")
    return "".join(out)


# ---------------------------------------------------------------- pages

@app.get("/")
def index():
    # always ask again, so an upgraded app is not shown through the previous version's cached page
    return FileResponse(ROOT / "web" / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/api/fonts")
def get_fonts():
    c = catalog()
    out = {k: [{"id": e["id"], "name": e["name"], "shop": e.get("shop", False)} for e in v] for k, v in c.items()}
    out["en"] = out["de"] = out["latin"]      # one Latin font list, offered separately for English and German
    return out


class CodeIn(BaseModel):
    code: str


@app.post("/api/import-docx")
async def import_docx(request: Request):
    """Raw .docx bytes in; the text for the box out, with Word equations written as $LaTeX$."""
    data = await request.body()
    if len(data) > 20 * 1024 * 1024:
        raise HTTPException(400, "文件超过 20 MB")
    try:
        text, notes = docx_import.read(data)
    except docx_import.DocxError as e:
        raise HTTPException(400, str(e)) from None
    if not text:
        raise HTTPException(400, "这个文档里没有读到文字")
    return {"text": text, "notes": notes}


@app.post("/api/import-code")
def import_code(c: CodeIn):
    """Unpack an order code copied from the 小抄铺 admin page (see xiaochaopu /api/admin/orders/<no>/code)."""
    import base64, zlib
    raw = re.sub(r"\s+", "", c.code)
    if not raw.startswith("XZT1:"):
        raise HTTPException(400, "这不是小抄铺的订单码（应该以 XZT1: 开头）")
    body = raw[5:]
    try:
        data = json.loads(zlib.decompress(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))).decode("utf-8"))
    except Exception:  # noqa: BLE001
        raise HTTPException(400, "订单码不完整，请重新复制一次")
    cat = catalog()
    ok = {k: {e["id"] for e in v} for k, v in cat.items()}
    for key, kind in (("font_zh", "zh"), ("font_en", "latin")):
        if data.get(key) not in ok[kind]:
            data[key] = ""        # unknown on this machine: leave the picker as it is
    extra = data.get("extra") or {}
    data["extra"] = {k: v for k, v in extra.items() if k in ("de", "ja", "ko", "ru") and v.get("font") in ok["latin" if k == "de" else k]}
    return data


SAMPLES = {"zh": "小抄铺 · 见字如面，一笔一画", "en": "Xiaochaopu · Your hand, stroke by stroke", "de": "Xiaochaopu · Deine Schrift, Strich für Strich", "ja": "小抄鋪 · 字は人を映す、一筆ずつ", "ko": "샤오차오푸 · 글씨는 얼굴, 한 획 한 획", "ru": "Сяочаопу · Почерк как лицо, штрих за штрихом"}
_previews: dict[tuple[str, str], str] = {}


def preview_svg(kind: str, fid: str) -> str:
    """What the machine would draw for a short sample in this font: its real pen strokes."""
    fs = FontSet(**{kind: fid})
    text = SAMPLES[kind]
    x, polys = 0.0, []
    for i, ch in enumerate(text):
        g = fs.get(ch, text, i)
        for st in g.strokes:
            if len(st) > 1:
                polys.append('<polyline points="' + " ".join(f"{x + px:.0f},{py:.0f}" for px, py in st) + '"/>')
        x += g.advance
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-40 -620 {x + 80:.0f} 1240" width="{(x + 80) / 1240 * 30:.0f}" height="30">'
            '<g fill="none" stroke="#222c5c" stroke-width="62" stroke-linecap="round" stroke-linejoin="round">'
            + "".join(polys) + "</g></svg>")


@app.get("/api/font-preview")
def font_preview(kind: str, id: str):
    from fastapi.responses import Response
    if kind not in SAMPLES:
        raise HTTPException(400, "不认识的字体类别")
    key = (kind, id)
    if key not in _previews:
        try:
            _previews[key] = preview_svg(kind, id)
        except KeyError as e:
            raise HTTPException(404, str(e))
    return Response(_previews[key], media_type="image/svg+xml", headers={"Cache-Control": "no-cache"})


@app.get("/api/presets")
def get_presets():
    return presets()


@app.post("/api/presets")
def save_presets(items: list[dict]):
    PRESETS_FILE.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True}


@app.get("/api/preview-progress")
def preview_progress(req: str):
    return _progress.get(req, {"done": 0, "total": 1, "chars": 0})


@app.post("/api/preview")
def preview(job: Job):
    m, page, pages = build(job)
    i = min(job.page, len(pages)) - 1
    strokes = from_origin(order_strokes(pages[i]), page)
    _, st = to_gcode(strokes, m)
    chars = sum(1 for c in pages[i] if c.strokes)
    fs = fontset(*job_fonts(job))
    missing = "".join(sorted(c for c in fs.missing if c in job.text))
    return {"svg": svg_page(page, pages[i], m), "pages": len(pages), "page": i + 1, "missing": missing,
            "chars": chars, "stats": st.text(), "seconds": st.seconds}


# ---------------------------------------------------------------- machine

@app.get("/api/state")
def state():
    j = dict(writer.job)
    if j["state"] in ("running", "paused") and j["done"]:
        el = time.time() - j["started"]
        j["eta"] = el / j["done"] * (j["total"] - j["done"])
    rig = fleet.current()
    return {"id": rig.id, "name": rig.name, "port": rig.port,
            "connected": writer.connected, "status": writer.status, "version": writer.version, "job": j}


def _job_view(w) -> dict:
    j = dict(w.job)
    if j["state"] in ("running", "paused") and j["done"]:
        j["eta"] = (time.time() - j["started"]) / j["done"] * (j["total"] - j["done"])
    return j


@app.get("/api/fleet")
def get_fleet():
    """Every machine at a glance: the page keeps its tab bar fresh from this."""
    return [{"id": r.id, "name": r.name, "port": r.port, "connected": r.writer.connected,
             "state": r.writer.status.get("state", ""), "job": _job_view(r.writer)} for r in fleet.rigs.values()]


class NewRig(BaseModel):
    name: str = Field(default="", max_length=20)


@app.post("/api/fleet/add")
def fleet_add(r: NewRig):
    return {"id": fleet.add(r.name.strip()).id, "fleet": get_fleet()}


class RigName(BaseModel):
    id: str
    name: str = Field(min_length=1, max_length=20)


@app.post("/api/fleet/rename")
def fleet_rename(r: RigName):
    fleet.rename(r.id, r.name.strip())
    return get_fleet()


class RigId(BaseModel):
    id: str


@app.post("/api/fleet/remove")
def fleet_remove(r: RigId):
    try:
        fleet.remove(r.id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return get_fleet()


@app.get("/api/ports")
def get_ports():
    return ports()


class Connect(BaseModel):
    port: str


@app.post("/api/connect")
def connect(c: Connect):
    try:
        if any(r.id != fleet.current().id and r.port == c.port and r.writer.connected for r in fleet.rigs.values()):
            raise HTTPException(400, f"{c.port} 已经被另一台机器连着了")
        writer.connect(c.port)
        fleet.set_port(fleet.current().id, c.port)
        # Pen is up at Z=0 after power-on: make that the work zero so pen commands are absolute.
        if abs(writer.status.get("z", 0)) < 0.01:
            writer.command("G10 L20 P1 Z0")
    except Exception as e:  # noqa: BLE001
        writer.disconnect()
        raise HTTPException(400, f"连接失败：{e}")
    return state()


@app.post("/api/disconnect")
def disconnect():
    writer.disconnect()
    return state()


class Jog(BaseModel):
    right: float = 0   # mm on the paper (+ = to the right)
    down: float = 0    # mm on the paper (+ = towards you / down the page)


@app.post("/api/jog")
def jog(j: Jog):
    m = machine()
    ox, oy = m.xy(0, 0)
    mx, my = m.xy(j.right, j.down)
    try:
        writer.jog(mx - ox, my - oy)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, str(e))
    return state()


class Pen(BaseModel):
    down: bool


@app.post("/api/pen")
def pen(p: Pen):
    m = machine()
    z = m.z_down if p.down else m.z_up
    if p.down and writer.status.get("state") != "Idle":
        raise HTTPException(400, "机器还在移动，等它停下再落笔")
    try:
        writer.command(f"G90 G1 Z{z:g} F{m.z_feed:g}")
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, str(e))
    return state()


class ZJog(BaseModel):
    down: float = Field(ge=-5, le=5)   # mm, + = pen towards the paper


@app.post("/api/zjog")
def zjog(j: ZJog):
    try:
        writer.jog_z(j.down)            # verified on the bench: Z+ lowers the pen
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, str(e))
    return state()


@app.post("/api/touch")
def touch():
    """The pen is just touching the paper: write down = here + press, up = a bit above."""
    if writer.status.get("state") != "Idle":
        raise HTTPException(400, "等机器停下再记录")
    try:
        z = writer.work_z()
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, str(e))
    if z <= 0.05:
        raise HTTPException(400, f"现在的笔高是 {z:.2f}，比抬笔位置还高，先把笔往下降到碰到纸")
    m = machine()
    m.set_heights(z)          # 落笔 = here + 力度, 抬笔 = above by 抬笔高度 (+ 跟随力度)
    m.save(machine_file())
    return {"touch": round(z, 2), **get_machine()}


@app.post("/api/write")
def write(job: Job):
    m, page, pages = build(job)
    i = min(job.page, len(pages)) - 1
    code, _ = to_gcode(from_origin(order_strokes(pages[i]), page), m, title=f"第 {i + 1}/{len(pages)} 页")
    try:
        writer.start(code.splitlines(), f"第 {i + 1}/{len(pages)} 页")
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, str(e))
    return state()


@app.post("/api/pause")
def pause():
    writer.pause()
    return state()


@app.post("/api/resume")
def resume():
    writer.resume()
    return state()


@app.post("/api/stop")
def stop():
    writer.stop(machine().z_up)
    return state()


# ---------------------------------------------------------------- GRBL motion settings

GRBL_KEYS = {"$11": "转角偏差 mm", "$110": "X 最高速度", "$111": "Y 最高速度", "$112": "Z 最高速度",
             "$120": "X 加速度", "$121": "Y 加速度", "$122": "Z 加速度"}
GRBL_LIMITS = {"$11": (0.002, 0.2), "$110": (1000, 20000), "$111": (1000, 20000), "$112": (1000, 20000),
               "$120": (500, 20000), "$121": (500, 20000), "$122": (500, 20000)}


def grbl_settings() -> dict:
    out = {}
    for line in writer.command("$$", timeout=3):
        k, _, v = line.partition("=")
        if k in GRBL_KEYS:
            out[k] = float(v.split()[0])
    return out


@app.get("/api/grbl")
def get_grbl():
    try:
        return grbl_settings()
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, str(e))


@app.post("/api/grbl")
def set_grbl(values: dict):
    """Write a few motion settings to the controller (stored in its flash). Old values are kept in grbl-backup.json."""
    backup = fleet.current().backup
    try:
        cur = grbl_settings()
        if not backup.exists():
            backup.write_text(json.dumps(cur, indent=2), encoding="utf-8")
        for k, v in values.items():
            lo, hi = GRBL_LIMITS.get(k, (None, None))
            if lo is None:
                raise HTTPException(400, f"{k} 不允许修改")
            v = float(v)
            if not lo <= v <= hi:
                raise HTTPException(400, f"{k} 要在 {lo:g} 到 {hi:g} 之间")
            writer.command(f"{k}={v:g}")
        new = grbl_settings()
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, str(e))
    m = machine()
    m.accel_xy = min(new.get("$120", m.accel_xy), new.get("$121", m.accel_xy))
    m.accel_z = new.get("$122", m.accel_z)
    m.save(machine_file())
    return new


# ---------------------------------------------------------------- machine modes (saved speed / smoothness settings)

PROFILES_FILE = DATA / "profiles.json"
PROFILE_KEYS = ["draw_feed", "travel_feed", "z_feed", "press", "lift", "lift_follow", "nib", "pen_down_delay", "pen_up_delay", "min_step", "tolerance"]
PROFILE_GRBL = ["$11", "$120", "$121", "$122"]


def read_profiles() -> list[dict]:
    return json.loads(PROFILES_FILE.read_text(encoding="utf-8")) if PROFILES_FILE.exists() else []


def write_profiles(items: list[dict]) -> None:
    PROFILES_FILE.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


@app.get("/api/profiles")
def get_profiles():
    return read_profiles()


class ProfileName(BaseModel):
    name: str = Field(min_length=1, max_length=30)


@app.post("/api/profiles/save")
def save_profile(p: ProfileName):
    """Store the machine's current mode. Z heights are not part of it: they depend on the pen-height
    calibration done after every power-on, so only 下压 / 抬笔离纸 are saved and applied relative to that."""
    if not writer.connected:
        raise HTTPException(400, "先连接机器：模式里包括机器里的加速度，要从机器读出来")
    try:
        g = grbl_settings()
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, str(e))
    d = asdict(machine())
    item = {"name": p.name, **{k: d[k] for k in PROFILE_KEYS}, "grbl": {k: g[k] for k in PROFILE_GRBL if k in g}}
    items = [x for x in read_profiles() if x["name"] != p.name] + [item]
    write_profiles(items)
    return items


@app.post("/api/profiles/apply")
def apply_profile(p: ProfileName):
    item = next((x for x in read_profiles() if x["name"] == p.name), None)
    if item is None:
        raise HTTPException(404, "没有这个模式")
    if writer.job["state"] in ("running", "paused"):
        raise HTTPException(400, "正在写字，写完再切换模式")
    if item.get("grbl"):
        if not writer.connected:
            raise HTTPException(400, "先连接机器：这个模式要把加速度写进机器")
        set_grbl(dict(item["grbl"]))
    m = machine()
    touch = m.touch                       # keep the pen-height calibration
    for k in PROFILE_KEYS:
        if k in item:
            setattr(m, k, float(item[k]))
    m.set_heights(touch)
    m.save(machine_file())
    return {"applied": p.name, **get_machine()}


@app.post("/api/profiles/delete")
def delete_profile(p: ProfileName):
    items = [x for x in read_profiles() if x["name"] != p.name]
    write_profiles(items)
    return items


# ---------------------------------------------------------------- settings

EDITABLE = ["z_up", "z_down", "press", "lift", "lift_follow", "nib", "z_feed", "min_step", "tolerance", "draw_feed", "travel_feed", "pen_down_delay", "pen_up_delay"]


@app.get("/api/machine")
def get_machine():
    m = machine()
    d = asdict(m)
    touch = m.touch
    want = touch - m.lift - m.lift_follow * m.press      # where 抬笔 would go if Z0 were not the top
    return {**{k: d[k] for k in EDITABLE}, "touch": round(touch, 2),
            "clearance": round(touch - m.z_up, 2), "capped": want < -0.005}


@app.post("/api/machine")
def set_machine(values: dict):
    m = machine()
    touch = m.touch
    old = (m.press, m.lift, m.lift_follow)
    for k in EDITABLE:
        if k in values:
            v = float(values[k])
            if not math.isfinite(v) or v < 0:
                raise HTTPException(400, f"{k} 不合法")
            setattr(m, k, v)
    m.nib = min(m.nib, 1.5)
    if (m.press, m.lift, m.lift_follow) != old:
        # 力度 / 抬笔高度 are relative to the touch height: keep that and recompute the two Z values
        m.set_heights(touch)
    m.save(machine_file())
    return get_machine()


# ---------------------------------------------------------------- 力度试写页 (pressure test sheet)

class ForceTest(BaseModel):
    presses: list[float] = Field(min_length=1, max_length=7)
    lifts: list[float] = Field(min_length=1, max_length=4)
    font_zh: str = "wenkai"
    text: str = Field(default="永和九年", max_length=6)


CELL_W, CELL_H, LABEL_W, HEAD_H, TEST_SIZE = 38.0, 15.0, 13.0, 9.0, 6.0


def force_test_sheet(t: ForceTest, m: Machine):
    """A small grid: one row per 力度, one column per 抬笔高度. Every cell writes a few characters and a row of
    short ticks 1.2 mm apart: if the pen does not clear the paper between ticks, they get joined by a line.
    Labels are written with the machine's own settings so they are always readable."""
    if not all(0.1 <= v <= 3.0 for v in t.presses) or not all(0.2 <= v <= 4.0 for v in t.lifts):
        raise HTTPException(400, "力度要在 0.1–3 毫米之间，抬笔高度在 0.2–4 毫米之间")
    fs = fontset(t.font_zh, "same", "same", "kleeone", "nanumpen", "same")

    def text_at(s, x, y, size=TEST_SIZE):
        u, out = size / 1000, []
        for i, ch in enumerate(s):
            if ch == " ":
                x += size * 0.4; continue
            g = fs.get(ch, s, i)
            out += [[(x + px * u, y + py * u) for px, py in st] for st in g.strokes if len(st) > 1]
            x += g.advance * u
        return out

    strokes, heights, cells = [], [], []
    for j, lf in enumerate(t.lifts):                       # column heads: 抬笔高度
        for st in text_at(f"{lf:g}", LABEL_W + j * CELL_W + 2, HEAD_H - 3, 4.0):
            strokes.append(st); heights.append(None)
    for i, pr in enumerate(t.presses):
        y0 = HEAD_H + i * CELL_H
        for st in text_at(f"{pr:g}", 0, y0 + CELL_H * 0.55, 4.0):   # row label: 力度
            strokes.append(st); heights.append(None)
        for j, lf in enumerate(t.lifts):
            x0 = LABEL_W + j * CELL_W
            for st in text_at(t.text, x0 + 2, y0 + 6.5):
                strokes.append(st); heights.append((pr, lf))
            for k in range(14):                             # lift test: short ticks close together
                x = x0 + 2.5 + k * 1.2
                strokes.append([(x, y0 + 9.5), (x + 0.25, y0 + 12.0)]); heights.append((pr, lf))
            cells.append({"press": pr, "lift": lf, "x": x0, "y": y0, "w": CELL_W, "h": CELL_H,
                          "z_down": round(m.touch + pr, 2), "z_up": m.up_for(pr, lf),
                          "capped": m.touch - lf - m.lift_follow * pr < -0.005})
    W = LABEL_W + len(t.lifts) * CELL_W
    H = HEAD_H + len(t.presses) * CELL_H
    return strokes, heights, cells, W, H


@app.post("/api/force-test")
def force_test_preview(t: ForceTest):
    m = machine()
    strokes, heights, cells, W, H = force_test_sheet(t, m)
    _, st = to_gcode(strokes, m, heights=heights)
    pad = 6
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{-pad} {-pad} {W + 2 * pad:g} {H + 2 * pad:g}" class="paper ftest">',
           f'<rect x="{-pad}" y="{-pad}" width="{W + 2 * pad:g}" height="{H + 2 * pad:g}" class="sheet"/>']
    for c in cells:
        out.append(f'<rect class="cell" x="{c["x"]:g}" y="{c["y"]:g}" width="{c["w"]:g}" height="{c["h"]:g}" '
                   f'data-press="{c["press"]:g}" data-lift="{c["lift"]:g}"/>')
    out.append(f'<text class="axis" x="-5" y="{HEAD_H - 3}">力度↓ 抬笔→</text>')
    out.append('<g class="ink">')
    n = 0
    for s_, h in zip(strokes, heights):
        if h is None:
            out.append('<polyline class="label" points="' + " ".join(f"{x:.2f},{y:.2f}" for x, y in s_) + '"/>')
            continue
        pr, lf = h
        mm = Machine(**{**asdict(m), "press": pr})
        out.extend(ink_lines(s_, mm, n, ref=m.press)); n += 1
    out.append("</g>")
    # cells whose lift is cut short because Z0 (the top of the Z axis) is reached
    for c in cells:
        if c["capped"]:
            out.append(f'<rect class="capped" x="{c["x"]:g}" y="{c["y"]:g}" width="{c["w"]:g}" height="{c["h"]:g}"/>')
    out.append(f'<circle cx="0" cy="0" r="1.6" class="origin"/></svg>')
    return {"svg": "".join(out), "cells": cells, "stats": st.text(), "width": W, "height": H, "touch": round(m.touch, 2)}


@app.post("/api/force-test/write")
def force_test_write(t: ForceTest):
    m = machine()
    strokes, heights, _, _, _ = force_test_sheet(t, m)
    code, _ = to_gcode(strokes, m, title="力度试写页", heights=heights)
    try:
        writer.start(code.splitlines(), "力度试写页")
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, str(e))
    return state()
