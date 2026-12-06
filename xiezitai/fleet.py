"""Several writing machines under one 写字台. Each machine has its own serial port, its own settings file
(pen heights, speeds ...) and its own job, so they can write at the same time. A request says which
machine it is for with the `X-Machine` header; `current()` is that machine for the rest of the request."""
import contextvars
import json
import shutil
import threading
from dataclasses import dataclass, field
from pathlib import Path

from .machine_io import Writer
from .paths import DATA

FILE = DATA / "machines.json"
_current: contextvars.ContextVar[str] = contextvars.ContextVar("machine_id", default="")


@dataclass
class Rig:
    id: str
    name: str
    port: str
    file: Path
    writer: Writer = field(default_factory=Writer)

    @property
    def backup(self) -> Path:
        return DATA / ("grbl-backup.json" if self.file.name == "machine.json" else f"grbl-backup-{self.id}.json")


class Fleet:
    def __init__(self):
        self.lock = threading.Lock()
        self.rigs: dict[str, Rig] = {}
        items = json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else []
        if not items:      # first start: the one machine that always existed keeps its machine.json
            items = [{"id": "m1", "name": "1 号机", "port": "", "file": "machine.json"}]
        for it in items:
            self.rigs[it["id"]] = Rig(it["id"], it["name"], it.get("port", ""), DATA / it["file"])
        self._save()

    def _save(self) -> None:
        FILE.write_text(json.dumps([{"id": r.id, "name": r.name, "port": r.port, "file": r.file.name}
                                    for r in self.rigs.values()], ensure_ascii=False, indent=2), encoding="utf-8")

    def first(self) -> Rig:
        return next(iter(self.rigs.values()))

    def get(self, mid: str) -> Rig:
        return self.rigs.get(mid) or self.first()

    def current(self) -> Rig:
        return self.get(_current.get())

    def select(self, mid: str) -> None:
        _current.set(mid)

    def add(self, name: str) -> Rig:
        with self.lock:
            n = 1
            while f"m{n}" in self.rigs:
                n += 1
            mid = f"m{n}"
            file = DATA / f"machine-{mid}.json"
            shutil.copy2(self.first().file, file)           # a new machine starts from the first one's settings
            rig = Rig(mid, name or f"{n} 号机", "", file)
            self.rigs[mid] = rig
            self._save()
            return rig

    def rename(self, mid: str, name: str) -> None:
        self.get(mid).name = name
        self._save()

    def set_port(self, mid: str, port: str) -> None:
        self.get(mid).port = port
        self._save()

    def remove(self, mid: str) -> None:
        with self.lock:
            rig = self.rigs.get(mid)
            if rig is None or len(self.rigs) == 1:
                raise ValueError("至少要留一台机器")
            if rig.writer.job["state"] in ("running", "paused"):
                raise ValueError("这台机器正在写字，先停下")
            rig.writer.disconnect()
            del self.rigs[mid]
            if rig.file.name != "machine.json":
                rig.file.unlink(missing_ok=True)
            self._save()

    def any_writing(self) -> bool:
        return any(r.writer.job["state"] in ("running", "paused") for r in self.rigs.values())

    def disconnect_all(self) -> None:
        for r in self.rigs.values():
            try:
                r.writer.disconnect()
            except Exception:  # noqa: BLE001
                pass


fleet = Fleet()


class WriterProxy:
    """`writer.xxx` always means the machine this request is about."""
    def __getattr__(self, name):
        return getattr(fleet.current().writer, name)
