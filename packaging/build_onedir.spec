# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
import maa
import MaaAgentBinary

project_root = Path(SPECPATH).resolve().parent
maa_dir = Path(maa.__file__).resolve().parent
mab_dir = Path(list(MaaAgentBinary.__path__)[0]).resolve()

datas = [
    (str(maa_dir / "bin"), "maa/bin"),
    (str(maa_dir / "agent"), "maa/agent"),
    (str(mab_dir), "MaaAgentBinary"),
    (str(project_root / "assets" / "templates"), "assets/templates"),
    (str(project_root / "assets" / "audio"), "assets/audio"),
    (str(project_root / "assets" / "samples"), "assets/samples"),
]

hiddenimports = [
    "maa",
    "maa.toolkit",
    "maa.controller",
    "maa.define",
    "maa.buffer",
    "maa.job",
    "maa.library",
    "cv2",
    "numpy",
    "pygame",
]

excludes = [
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtPdf",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.QtMultimedia",
]

a = Analysis(
    [str(project_root / "main.py")],
    pathex=[str(project_root)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ArknightsGuardPlugin",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="ArknightsGuardPlugin",
)
