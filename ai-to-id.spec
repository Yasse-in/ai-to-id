# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller one-folder build for ai-to-id (Windows desktop app).

Usage:
    python -m PyInstaller --noconfirm --clean ai-to-id.spec

The ExtendScript adapters and official icon/logo assets are bundled as data
files; app.paths.resource_root() resolves them inside the frozen application's
_internal directory. The user-writable workspace and config live outside the
bundle. The executable keeps its internal filename "AI2ID Studio.exe".
"""
from pathlib import Path

PROJECT = Path(SPECPATH).resolve()

datas = [
    (str(PROJECT / "adapters"), "adapters"),
    (str(PROJECT / "assets"), "assets"),
]

hiddenimports = [
    "win32com",
    "win32com.client",
    "pythoncom",
    "pywintypes",
    "win32timezone",
]

excludes = [
    "tests",
    "tools",
    "pytest",
    "pytest_asyncio",
    "tkinter",
    "matplotlib",
    "numpy",
    "pandas",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.QtMultimedia",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
]

a = Analysis(
    [str(PROJECT / "main.py")],
    pathex=[str(PROJECT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="AI2ID Studio",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    version=str(PROJECT / "version_info.txt"),
    icon=str(PROJECT / "assets" / "ai2id.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="AI2ID Studio",
)
