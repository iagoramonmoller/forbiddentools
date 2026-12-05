"""Arranque de la nueva interfaz (``python -m webui`` y el ejecutable empaquetado).

Antes de abrir la ventana comprueba el runtime WebView2 de Windows: si falta muestra un aviso claro (con la dirección de
descarga) en vez de fallar. Los errores no controlados quedan en ``error.log`` dentro de la carpeta de configuración del usuario
(nunca junto al ejecutable). ``--selftest <Vanilla.img> <carpeta>`` compila la build de referencia y compara su SHA-256."""
import ctypes
import os
import sys
import traceback
from typing import Callable, List, Optional

from services import i18n, prefs, runtime_check

MB_YESNO, MB_OK, MB_ICONWARNING, MB_ICONERROR, IDYES = 0x4, 0x0, 0x30, 0x10, 6


def message_box(title: str, body: str, *, ask: bool = False, error: bool = False) -> bool:
    """Cuadro nativo de Windows (sin Tk ni WebView2). Devuelve True si se pulsó «Sí»."""
    flags = (MB_YESNO if ask else MB_OK) | (MB_ICONERROR if error else MB_ICONWARNING)
    if sys.platform != "win32":
        print(f"{title}\n{body}", file=sys.stderr)
        return False
    return ctypes.windll.user32.MessageBoxW(0, body, title, flags) == IDYES


def log_path() -> str:
    return str(prefs.config_dir() / "error.log")


def _prepare_streams() -> None:
    """Sin consola (ejecutable de ventana) ``sys.stdout``/``sys.stderr`` son None: se envían al registro de errores."""
    if sys.stdout is None or sys.stderr is None:
        try:
            os.makedirs(prefs.config_dir(), exist_ok=True)
            fh = open(log_path(), "a", encoding="utf-8", buffering=1)
        except OSError:
            fh = open(os.devnull, "w")
        if sys.stdout is None:
            sys.stdout = fh
        if sys.stderr is None:
            sys.stderr = fh


def _crash(exc_type, exc, tb, show: Callable = message_box) -> None:
    text = "".join(traceback.format_exception(exc_type, exc, tb))
    try:
        os.makedirs(prefs.config_dir(), exist_ok=True)
        with open(log_path(), "a", encoding="utf-8") as fh:
            fh.write(text + "\n")
    except OSError:
        pass
    i18n.set_language(prefs.load_prefs()["language"])
    m = runtime_check.fatal_message(log_path())
    show(m["title"], m["body"], error=True)


def run(argv: Optional[List[str]] = None, *, check: Callable[[], bool] = runtime_check.webview2_ok, show: Callable = message_box,
        start: Optional[Callable[[bool], None]] = None, opener: Optional[Callable[[str], None]] = None) -> int:
    """Devuelve el código de salida. ``check``, ``show``, ``start`` y ``opener`` se inyectan en las pruebas."""
    argv = list(sys.argv[1:] if argv is None else argv)
    _prepare_streams()
    i18n.set_language(prefs.load_prefs()["language"])
    if "--selftest" in argv:
        return _selftest(argv, show)
    if sys.platform == "win32" and not check():
        m = runtime_check.missing_message()
        if show(m["title"], m["body"] + "\n\n" + m["ask"], ask=True):
            (opener or os.startfile)(m["url"])  # noqa: S606  - la página de descarga, solo si el usuario responde «Sí»
        return 2
    if start is None:
        from webui.app import main as start  # noqa: PLC0415
    try:
        start("--debug" in argv)
    except Exception:  # noqa: BLE001
        _crash(*sys.exc_info(), show=show)
        return 1
    return 0


def _selftest(argv: List[str], show: Callable) -> int:
    from services import selftest  # noqa: PLC0415
    rest = argv[argv.index("--selftest") + 1:]
    if len(rest) < 2:
        return 64
    result = selftest.run(rest[0], rest[1])
    report = "\n".join(result["lines"])
    try:
        os.makedirs(rest[1], exist_ok=True)
        with open(os.path.join(rest[1], "selftest.txt"), "w", encoding="utf-8") as fh:
            fh.write(report + "\n")
    except OSError:
        pass
    print(report)
    if "--quiet" not in argv:
        show("Forbidden Tools", report, error=not result["ok"])
    return 0 if result["ok"] else 1
