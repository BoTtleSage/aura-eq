# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller ONE-FILE build for Aura EQ.

Everything lands in a single portable AuraEQ.exe. The trade is start-up:
the bundle is unpacked to a temp directory on every launch. Use the
one-dir build (AuraEQ.spec) when the app starts with Windows.

ORIGINAL NOTES ------------------------------------------------------

Three of the audio dependencies ship native DLLs that PyInstaller's
analysis does not follow on its own -- sounddevice and soundfile load
theirs through CFFI at import time, and PyAudioWPatch is a C extension
with a bundled runtime. They are collected explicitly below.

Built one-dir rather than one-file: a one-file build unpacks ~200 MB to
a temp directory on every launch, which is the wrong trade for an app
that starts with Windows.
"""
from pathlib import Path

from PyInstaller.utils.hooks import collect_dynamic_libs, collect_submodules

ROOT = Path(SPECPATH).parent

binaries = []
for package in ("sounddevice", "soundfile", "pyaudiowpatch", "_soundfile_data"):
    try:
        binaries += collect_dynamic_libs(package)
    except Exception:
        pass

hiddenimports = [
    "pyaudiowpatch",
    "sounddevice",
    "soundfile",
    "cffi",
    "_cffi_backend",
]
# scipy.signal reaches a lot of siblings lazily.
hiddenimports += collect_submodules("scipy.signal")
hiddenimports += ["scipy.special", "scipy.linalg", "scipy._lib"]

a = Analysis(
    [str(ROOT / "packaging" / "entry.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=[],
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=[
        # Qt modules the app never touches; each is tens of megabytes.
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineWidgets",
        "PySide6.Qt3DCore",
        "PySide6.QtQuick",
        "PySide6.QtQml",
        "PySide6.QtMultimedia",
        "PySide6.QtCharts",
        "PySide6.QtDataVisualization",
        "PySide6.QtPdf",
        "PySide6.QtDesigner",
        "PySide6.QtTest",
        # Build/dev-only packages.
        "PIL",
        "tkinter",
        "matplotlib",
        # NOTE: "unittest" must NOT be excluded -- scipy's array-API
        # shim imports numpy.testing, which imports it at module level.
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="AuraEQ",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,                 # no console window on launch
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "packaging" / "aura.ico"),
    version=str(ROOT / "packaging" / "version_info.txt"),
)
