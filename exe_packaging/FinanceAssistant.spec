# -*- mode: python ; coding: utf-8 -*-
import os
from pathlib import Path

from PyInstaller.utils.hooks import (
    collect_all,
    collect_dynamic_libs,
    collect_submodules,
)

ROOT = Path(SPECPATH).resolve().parent
ONE_FILE = os.environ.get("FINANCE_ONE_FILE") == "1"

datas = [
    (str(ROOT / "frontend" / "dist"), "frontend/dist"),
    (str(ROOT / "backend" / "static"), "backend/static"),
    (str(ROOT / "config" / "config.toml"), "config"),
    (str(ROOT / "config" / "column_mapping.yaml"), "config"),
    (str(ROOT / "config" / "secrets.env.example"), "config"),
]
binaries = []
hiddenimports = collect_submodules("uvicorn")

rapid_datas, rapid_binaries, rapid_hidden = collect_all("rapidocr_onnxruntime")
datas += rapid_datas
binaries += rapid_binaries
hiddenimports += rapid_hidden

binaries += collect_dynamic_libs("onnxruntime")

a = Analysis(
    [str(ROOT / "exe_packaging" / "entry.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)

if ONE_FILE:
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.datas,
        [],
        name="FinanceAssistant",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=True,
    )
else:
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name="FinanceAssistant",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=True,
    )
    coll = COLLECT(
        exe,
        a.binaries,
        a.datas,
        strip=False,
        upx=False,
        name="FinanceAssistant",
    )
