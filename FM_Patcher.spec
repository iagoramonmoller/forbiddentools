# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller del aplicador de parches (patcher/, tkinter + biblioteca estándar; sin pywebview). Desde la raíz:
    python -m PyInstaller FM_Patcher.spec --noconfirm        (o tools/build_exe.ps1 -Patcher)
Salida: dist/FM_Patcher/FM_Patcher.exe (--onedir). Datos: locales (services/i18n.py), icono y licencias."""
import os

ROOT = os.path.abspath(SPECPATH)

datas = [
    (os.path.join(ROOT, "locales"), "locales"),
    (os.path.join(ROOT, "assets", "forbiddentools.ico"), "assets"),
    (os.path.join(ROOT, "LICENSE"), "licenses"),
    (os.path.join(ROOT, "THIRD_PARTY_NOTICES.md"), "licenses"),
]

a = Analysis(
    [os.path.join(ROOT, "patcher", "__main__.py")],
    pathex=[ROOT],
    binaries=[],
    datas=datas,
    hiddenimports=[],
    hookspath=[],
    runtime_hooks=[],
    excludes=["webview", "clr_loader", "pythonnet", "PIL", "core", "ui", "webui", "pytest", "unittest", "doctest", "pydoc", "test", "tests",
              "numpy", "scipy", "matplotlib", "PyQt5", "PyQt6", "PySide2", "PySide6", "gi", "cefpython3"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="FM_Patcher", debug=False, bootloader_ignore_signals=False, strip=False,
          upx=False, console=os.environ.get("FM_CONSOLE") == "1", disable_windowed_traceback=False, icon=os.path.join(ROOT, "assets", "forbiddentools.ico"))
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="FM_Patcher")
