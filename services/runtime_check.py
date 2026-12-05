"""Requisitos de ejecución de la nueva interfaz (sin Tkinter): detecta el runtime WebView2 de Windows y arma el aviso claro
que se muestra si falta. No descarga ni instala nada: solo indica dónde obtenerlo."""
import os
import sys
from typing import Callable, Dict, Iterable, Optional

from services.i18n import msg

WEBVIEW2_URL = "https://developer.microsoft.com/microsoft-edge/webview2/"
CLIENT_KEY = r"SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
SIMULATE_ENV = "FM_SUITE_SIMULATE_NO_WEBVIEW2"   # para probar el aviso en un PC que sí lo tiene


def _registry_versions() -> Iterable[str]:
    """Versiones que figuran en el registro (instalación por equipo de 64 y 32 bits, y por usuario)."""
    import winreg
    for hive, key in ((winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node" + CLIENT_KEY[len("SOFTWARE"):]),
                      (winreg.HKEY_LOCAL_MACHINE, CLIENT_KEY), (winreg.HKEY_CURRENT_USER, CLIENT_KEY)):
        try:
            with winreg.OpenKey(hive, key) as k:
                yield str(winreg.QueryValueEx(k, "pv")[0])
        except OSError:
            continue


def webview2_version(reader: Optional[Callable[[], Iterable[str]]] = None, environ: Optional[Dict[str, str]] = None) -> str:
    """Versión del runtime WebView2 instalado; cadena vacía si no hay. Fuera de Windows no se necesita (devuelve ``n/a``)."""
    env = os.environ if environ is None else environ
    if env.get(SIMULATE_ENV):
        return ""
    if reader is None:
        if sys.platform != "win32":
            return "n/a"
        reader = _registry_versions
    for v in reader():
        v = (v or "").strip()
        if v and v != "0.0.0.0":
            return v
    return ""


def webview2_ok(reader: Optional[Callable[[], Iterable[str]]] = None, environ: Optional[Dict[str, str]] = None) -> bool:
    return bool(webview2_version(reader, environ))


def missing_message() -> Dict[str, str]:
    """Aviso de WebView2 ausente en el idioma activo: título, cuerpo con el enlace y la pregunta de abrir la página."""
    return {"title": str(msg("runtime.webview2_title")), "body": str(msg("runtime.webview2_body", url=WEBVIEW2_URL)),
            "ask": str(msg("runtime.webview2_ask")), "url": WEBVIEW2_URL}


def fatal_message(log_path: str) -> Dict[str, str]:
    return {"title": str(msg("runtime.fatal_title")), "body": str(msg("runtime.fatal_body", log=log_path))}
