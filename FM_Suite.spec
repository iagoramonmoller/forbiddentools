# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller de la nueva interfaz (webui + pywebview/WebView2). Se ejecuta desde la raíz del repositorio:
    python -m PyInstaller FM_Suite.spec --noconfirm        (o tools/build_exe.ps1)

Modo --onedir (carpeta dist/FM_Suite/). Datos que el programa lee en tiempo de ejecución:
  webui/static    -> HTML, CSS, JS, fuente Inter, SVG (logo, iconos de navegación, banderas)  (webui/app.py: STATIC_DIR)
  locales         -> pt/en/es.json                                                           (services/i18n.py: LOCALES_DIR)
  services/core_patterns.json -> patrones de los avisos del núcleo                           (services/generation.py)
  licenses        -> avisos de terceros y licencia del proyecto
Las rutas salen de __file__, que bajo PyInstaller apunta dentro de _internal (sys._MEIPASS): no hace falta ningún ajuste."""
import os

ROOT = os.path.abspath(SPECPATH)

datas = [
    (os.path.join(ROOT, "webui", "static"), os.path.join("webui", "static")),
    (os.path.join(ROOT, "locales"), "locales"),
    (os.path.join(ROOT, "services", "core_patterns.json"), "services"),
    (os.path.join(ROOT, "LICENSE"), "licenses"),
    (os.path.join(ROOT, "THIRD_PARTY_NOTICES.md"), "licenses"),
    (os.path.join(ROOT, "webui", "static", "fonts", "OFL.txt"), os.path.join("licenses", "Inter")),
    (os.path.join(ROOT, "assets", "forbiddentools.ico"), "assets"),
]

a = Analysis(
    [os.path.join(ROOT, "webui", "__main__.py")],
    pathex=[ROOT],
    binaries=[],
    datas=datas,
    # pywebview carga su backend de Windows por nombre; el gancho de PyInstaller recoge las DLL de WebView2.
    hiddenimports=["webview.platforms.edgechromium", "webview.platforms.winforms", "clr_loader", "pythonnet"],
    hookspath=[],
    runtime_hooks=[],
    # La GUI Tk antigua no se empaqueta; tampoco las pruebas ni utilidades que no se usan en tiempo de ejecución.
    excludes=["tkinter", "_tkinter", "ui", "pytest", "unittest", "doctest", "pydoc", "test", "tests",
              "numpy", "scipy", "matplotlib", "PyQt5", "PyQt6", "PySide2", "PySide6", "gi", "cefpython3"],
    noarchive=False,
)
pyz = PYZ(a.pure)

import os
ONEFILE = os.environ.get("FM_ONEFILE") == "1"   # variante de prueba: un solo .exe (arranque más lento, ver docs/TESTE_PC_LIMPO.md)
_common = dict(debug=False, bootloader_ignore_signals=False, strip=False,
               upx=False,            # UPX aumenta los falsos positivos de antivirus
               console=False,        # ventana sin consola; los errores van a %APPDATA%\<carpeta de la suite>\error.log
               disable_windowed_traceback=False,
               icon=os.path.join(ROOT, "assets", "forbiddentools.ico"))   # generado por tools/make_ico.py
if ONEFILE:
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="FM_Suite_onefile", **_common)
else:
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="FM_Suite", **_common)
    coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="FM_Suite")
