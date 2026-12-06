# Build:  .venv\Scripts\pyinstaller xiezitai.spec --noconfirm     ->  dist\XieZiTai\XieZiTai.exe
from PyInstaller.utils.hooks import collect_submodules

datas = [("web", "web"), ("fonts", "fonts"), ("xiezitai.ico", "."), ("machine.json", "."), ("profiles.json", ".")]
hidden = collect_submodules("uvicorn") + collect_submodules("serial") + ["xiezitai.app"]

a = Analysis(["run.py"], pathex=["."], datas=datas, hiddenimports=hidden, excludes=["pytest", "matplotlib", "scipy"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="XieZiTai", console=False, icon="xiezitai.ico")
coll = COLLECT(exe, a.binaries, a.datas, name="XieZiTai")
