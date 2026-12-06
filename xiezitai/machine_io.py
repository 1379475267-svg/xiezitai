"""Talk to the GRBL writer over the serial port.

One reader thread owns all incoming bytes: status reports (`<...>`) update `status`,
and `ok` / `error:n` replies go to a queue the job thread waits on. A poller asks `?`
twice a second. Jobs stream one line at a time and wait for `ok` (simple and safe for a
pen machine; the speed limit is the pen, not the link).
"""
from __future__ import annotations

import queue
import re
import threading
import time

import serial
from serial.tools import list_ports

STATUS = re.compile(r"<([^|>]+)\|MPos:([-\d.]+),([-\d.]+),([-\d.]+)")


def ports() -> list[dict]:
    out = []
    for p in list_ports.comports():
        out.append({"port": p.device, "name": p.description,
                    "likely": "CH340" in (p.description or "") or "USB" in (p.hwid or "")})
    return out


class Writer:
    def __init__(self):
        self.ser: serial.Serial | None = None
        self.lock = threading.Lock()
        self.replies: queue.Queue[str] = queue.Queue()
        self.status = {"state": "未连接", "x": 0.0, "y": 0.0, "z": 0.0}
        self.version = ""
        self.job = {"state": "idle", "done": 0, "total": 0, "title": "", "error": "", "started": 0.0}
        self._stop = threading.Event()
        self._pause = threading.Event()
        self._alive = False

    # ---------------------------------------------------------------- connection
    @property
    def connected(self) -> bool:
        return self.ser is not None and self.ser.is_open

    def connect(self, port: str) -> None:
        self.disconnect()
        # DTR/RTS low: don't reset the ESP32 just because we opened the port.
        s = serial.Serial()
        s.port, s.baudrate, s.timeout = port, 115200, 0.2
        s.dtr = False
        s.rts = False
        s.open()
        self.ser = s
        self._alive = True
        threading.Thread(target=self._read_loop, daemon=True).start()
        threading.Thread(target=self._poll_loop, daemon=True).start()
        time.sleep(0.3)
        self.version = ""
        try:
            for line in self.command("$I", timeout=2):
                if line.startswith("[VER:"):
                    self.version = line
        except Exception:
            pass

    def disconnect(self) -> None:
        self._alive = False
        self._stop.set()
        if self.job["state"] in ("running", "paused"):
            self.job["state"] = "stopped"
        if self.ser:
            try:
                self.ser.close()
            except Exception:
                pass
        self.ser = None
        self.status = {"state": "未连接", "x": 0.0, "y": 0.0, "z": 0.0}

    def _write(self, data: bytes) -> None:
        if not self.connected:
            raise RuntimeError("机器没有连接")
        with self.lock:
            self.ser.write(data)

    def _read_loop(self) -> None:
        buf = b""
        while self._alive and self.ser:
            try:
                # read what has arrived *now*: read(256) waited for 256 bytes or the 0.2 s timeout,
                # so every `ok` sat up to 0.2 s before the job thread saw it and the pen stuttered
                chunk = self.ser.read(max(1, self.ser.in_waiting))
            except Exception:
                self.status["state"] = "连接断开"
                self._alive = False
                break
            if not chunk:
                continue
            buf += chunk
            while b"\n" in buf:
                raw, buf = buf.split(b"\n", 1)
                line = raw.decode("utf-8", "replace").strip()
                if not line:
                    continue
                m = STATUS.match(line)
                if m:
                    self.status = {"state": m.group(1), "x": float(m.group(2)), "y": float(m.group(3)), "z": float(m.group(4))}
                elif line == "ok" or line.startswith("error") or line.startswith("ALARM"):
                    self.replies.put(line)
                else:
                    self.replies.put("#" + line)   # informational line, kept for command()

    def _poll_loop(self) -> None:
        while self._alive:
            try:
                self._write(b"?")
            except Exception:
                pass
            time.sleep(0.5)

    # ---------------------------------------------------------------- commands
    def _drain(self) -> None:
        while not self.replies.empty():
            self.replies.get_nowait()

    def command(self, line: str, timeout: float = 10) -> list[str]:
        """Send one line, wait for ok. Returns the informational lines before it."""
        if self.job["state"] in ("running", "paused"):
            raise RuntimeError("正在写字，先暂停或停止")
        self._drain()
        self._write((line + "\n").encode())
        info = []
        end = time.time() + timeout
        while time.time() < end:
            try:
                r = self.replies.get(timeout=0.2)
            except queue.Empty:
                continue
            if r == "ok":
                return info
            if r.startswith("#"):
                info.append(r[1:])
                continue
            raise RuntimeError(f"机器报错：{r}")
        raise RuntimeError("机器没有回应")

    def jog(self, dx: float, dy: float, feed: float = 3000) -> None:
        """Machine-axis jog (GRBL $J), interrupted safely if a new jog is sent."""
        parts = []
        if dx:
            parts.append(f"X{dx:.3f}")
        if dy:
            parts.append(f"Y{dy:.3f}")
        if parts:
            self.command(f"$J=G91 G21 {' '.join(parts)} F{feed:.0f}")

    def jog_z(self, dz: float, feed: float = 600) -> None:
        if dz:
            self.command(f"$J=G91 G21 Z{dz:.3f} F{feed:.0f}")

    def work_z(self) -> float:
        """Pen height in work coordinates (what the G-code's Z means)."""
        g54 = g92 = 0.0
        for line in self.command("$#", timeout=3):
            m = re.match(r"\[(G54|G92):([-\d.]+),([-\d.]+),([-\d.]+)", line)
            if m:
                v = float(m.group(4))
                if m.group(1) == "G54":
                    g54 = v
                else:
                    g92 = v
        return self.status["z"] - g54 - g92

    # ---------------------------------------------------------------- jobs
    def start(self, lines: list[str], title: str) -> None:
        if not self.connected:
            raise RuntimeError("机器没有连接")
        if self.job["state"] in ("running", "paused"):
            raise RuntimeError("已经在写了")
        code = [ln.split(";", 1)[0].strip() for ln in lines]
        code = [c for c in code if c]
        self._stop.clear()
        self._pause.clear()
        self.job = {"state": "running", "done": 0, "total": len(code), "title": title, "error": "", "started": time.time()}
        threading.Thread(target=self._run, args=(code,), daemon=True).start()

    RX_BUFFER = 120   # GRBL's serial buffer is 128 bytes on the classic build; keep a margin

    def _run(self, code: list[str]) -> None:
        """Character-counting stream: keep GRBL's receive buffer full so its planner never runs dry.
        Waiting for `ok` after every line starves the planner on short segments, and the pen
        stutters (that was the first version)."""
        self._drain()
        sent: list[tuple[int, str]] = []    # lines in GRBL's buffer, oldest first
        used = 0

        def take_reply(block: bool) -> bool:
            nonlocal used
            try:
                r = self.replies.get(timeout=0.5 if block else 0)
            except queue.Empty:
                return False
            if r.startswith("#"):
                return True
            n, c = sent.pop(0)
            used -= n
            if r != "ok":
                raise RuntimeError(f"第 {self.job['done'] + 1} 行 `{c}`：{r}")
            self.job["done"] += 1
            return True

        try:
            for c in code:
                data = (c + "\n").encode()
                while self._pause.is_set() and not self._stop.is_set():
                    time.sleep(0.1)
                while used + len(data) > self.RX_BUFFER and not self._stop.is_set():
                    take_reply(True)
                if self._stop.is_set():
                    return
                self._write(data)
                sent.append((len(data), c))
                used += len(data)
                while take_reply(False):
                    pass
            while sent and not self._stop.is_set():
                take_reply(True)
            if self._stop.is_set():
                return
            # wait until the machine has really finished moving
            while self.status["state"] not in ("Idle",) and not self._stop.is_set():
                time.sleep(0.2)
            self.job["state"] = "done"
        except Exception as e:  # noqa: BLE001
            self.job["state"] = "error"
            self.job["error"] = str(e)

    def pause(self) -> None:
        if self.job["state"] == "running":
            self._pause.set()
            self._write(b"!")          # feed hold: stop smoothly where we are
            self.job["state"] = "paused"

    def resume(self) -> None:
        if self.job["state"] == "paused":
            self._write(b"~")          # cycle start
            self._pause.clear()
            self.job["state"] = "running"

    def stop(self, pen_up_z: float) -> None:
        """Hold, reset, then lift the pen. Position is kept because we hold before resetting."""
        was = self.job["state"]
        self._stop.set()
        self._pause.clear()
        if not self.connected:
            return
        if was in ("running", "paused"):
            self._write(b"!")
            time.sleep(0.6)
        self._write(b"\x18")           # soft reset clears GRBL's buffer
        time.sleep(1.2)
        self.job["state"] = "stopped" if was in ("running", "paused") else self.job["state"]
        self._drain()
        for c in ("$X", "G90", f"G1 Z{pen_up_z:.2f} F3000"):
            try:
                self.command(c, timeout=5)
            except Exception:
                pass
