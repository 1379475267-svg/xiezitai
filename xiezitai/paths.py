"""Where things live. Running from source: everything sits next to the code. Installed (PyInstaller):
read-only assets (web page, fonts) come from the bundle, and anything the app writes goes to the
user's own folder so it survives updates and works when installed under Program Files."""
import os
import shutil
import sys
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))
ROOT = Path(sys._MEIPASS) if FROZEN else Path(__file__).resolve().parents[1]       # read-only: web/, fonts/
DATA = (Path(os.environ.get("APPDATA", Path.home())) / "XieZiTai") if FROZEN else ROOT   # writable: settings, caches
DATA.mkdir(parents=True, exist_ok=True)

if FROZEN:  # first run: start from the factory settings that ship with the program
    for name in ("machine.json", "profiles.json", "presets.json"):
        if not (DATA / name).exists() and (ROOT / name).exists():
            shutil.copy2(ROOT / name, DATA / name)
